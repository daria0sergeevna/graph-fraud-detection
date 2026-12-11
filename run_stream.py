import argparse
import csv
import hashlib
import json
import math
import platform
import queue
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from unified_experiment import extended_events, metrics, UnifiedDetector
from neo4j_stream_detector import Neo4jStreamDetector, RULES

ROOT = Path(__file__).resolve().parent


def percentile(values, p):
    return sorted(values)[max(0, math.ceil(len(values) * p) - 1)] if values else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--rate', type=float, default=5)
    parser.add_argument('--count', type=int, default=200)
    parser.add_argument('--window', type=float, default=60)
    parser.add_argument('--deadline-ms', type=float, default=1000)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--history-count', type=int, default=100)
    parser.add_argument('--csv')
    parser.add_argument('--engine', choices=['optimized'], default='optimized')
    args = parser.parse_args()

    if not all(
        math.isfinite(x) and x > 0
        for x in (args.rate, args.window, args.deadline_ms)
    ) or args.count < 1:
        parser.error('Parameters must be positive and finite')
    if args.history_count < 0:
        parser.error('History count cannot be negative')

    if args.csv:
        with Path(args.csv).open(encoding='utf-8', newline='') as f:
            all_events = [
                dict(
                    id=int(r['id']), t=int(r['t']), src=int(r['src']),
                    dst=int(r['dst']), amount=float(r['amount']),
                    label=int(r['label']), scenario=r['scenario']
                )
                for r in csv.DictReader(f)
            ]
    else:
        all_events = extended_events(args.seed)

    if args.history_count + args.count > len(all_events):
        parser.error('History plus stream exceeds dataset size')

    history = all_events[:args.history_count]
    events = all_events[args.history_count:args.history_count + args.count]

    pending = queue.Queue(maxsize=len(events) + 1)
    stop = threading.Event()
    logs = []
    alarms = []
    predicted = set()
    first = {}
    producer_errors = []
    max_queue = [0]

    def waiting_events():
        with pending.mutex:
            return sum(item is not None for item in pending.queue)

    origin = time.perf_counter() + 0.2

    def produce():
        try:
            for i, e in enumerate(events):
                scheduled = origin + i / args.rate
                if stop.wait(max(0, scheduled - time.perf_counter())):
                    break
                arrived = time.perf_counter()
                pending.put((e, scheduled, arrived))
                max_queue[0] = max(max_queue[0], pending.qsize())
        except Exception as exc:
            producer_errors.append(repr(exc))
        finally:
            pending.put(None)

    detector_class = Neo4jStreamDetector
    detector_source = ROOT / 'neo4j_stream_detector.py'



    with detector_class(args.window) as detector:
        print(f'Loading initial history: {len(history)} events', flush=True)
        for e in history:
            detector.push(e)

        print(f'History ready; streaming {len(events)} new events', flush=True)
        origin = time.perf_counter() + 0.2
        producer = threading.Thread(target=produce, daemon=True)
        producer.start()
        started = time.perf_counter()
        status = 'completed'
        error = None

        try:
            while True:
                item = pending.get()
                if item is None:
                    break
                e, scheduled, arrived = item
                begin = time.perf_counter()
                found = detector.push(e)
                finished = time.perf_counter()

                ids = set().union(*found.values())
                predicted.update(ids)
                for i in ids:
                    first.setdefault(i, e['t'])

                for rule, marked in found.items():
                    if marked:
                        alarms.append(
                            dict(
                                trigger_id=e['id'],
                                event_t=e['t'],
                                rule=rule,
                                ids=sorted(marked)
                            )
                        )
                        print(
                            f"SIGNAL {rule}: trigger={e['id']}, "
                            f"transfers={sorted(marked)}",
                            flush=True
                        )

                logs.append(
                    dict(
                        id=e['id'],
                        event_t=e['t'],
                        arrival_s=arrived - origin,
                        producer_lag_ms=(arrived - scheduled) * 1000,
                        queue_ms=(begin - arrived) * 1000,
                        processing_ms=(finished - begin) * 1000,
                        e2e_ms=(finished - arrived) * 1000,
                        scheduled_e2e_ms=(finished - scheduled) * 1000,
                        queue_remaining=waiting_events()
                    )
                )
                if len(logs) % 50 == 0:
                    print(
                        f"Processed {len(logs)}/{len(events)}; "
                        f"delay={logs[-1]['e2e_ms']:.1f} ms; "
                        f"queue={logs[-1]['queue_remaining']}",
                        flush=True
                    )
        except Exception as exc:
            status = 'failed'
            error = repr(exc)
            stop.set()
        finally:
            producer.join()

        elapsed = time.perf_counter() - origin
        if producer_errors:
            status = 'failed'
            error = str(producer_errors)

        reference_checks = 0
        if status == 'completed':
            references = {
                r: UnifiedDetector(args.window, True, (r,))
                for r in RULES
            }
            for e in history:
                for reference in references.values():
                    reference.push(e)

            observed = {
                (a['trigger_id'], a['rule']): set(a['ids'])
                for a in alarms
            }
            for e in events:
                for rule, reference in references.items():
                    if reference.push(e) != observed.get((e['id'], rule), set()):
                        status = 'failed'
                        error = f'Reference mismatch: event={e["id"]},rule={rule}'
                    reference_checks += 1

        out = ROOT / 'stream_results' / detector.run_id
        out.mkdir(parents=True)

        with (out / 'events.csv').open(
            'w', encoding='utf-8', newline=''
        ) as f:
            w = csv.DictWriter(f, fieldnames=list(events[0]))
            w.writeheader()
            w.writerows(events)

        if history:
            with (out / 'history.csv').open(
                'w', encoding='utf-8', newline=''
            ) as f:
                w = csv.DictWriter(f, fieldnames=list(history[0]))
                w.writeheader()
                w.writerows(history)

        if logs:
            with (out / 'timings.csv').open(
                'w', encoding='utf-8', newline=''
            ) as f:
                w = csv.DictWriter(f, fieldnames=list(logs[0]))
                w.writeheader()
                w.writerows(logs)

        with (out / 'alarms.jsonl').open('w', encoding='utf-8') as f:
            for alarm in alarms:
                f.write(json.dumps(alarm) + '\n')

        latencies = [r['e2e_ms'] for r in logs]
        delays = [
            first[e['id']] - e['t']
            for e in events if e['label'] and e['id'] in first
        ]
        report = dict(
            status=status,
            error=error,
            run_id=detector.run_id,
            parameters=vars(args),
            date_utc=datetime.now(timezone.utc).isoformat(),
            python=platform.python_version(),
            platform=platform.platform(),
            offered=len(events),
            processed=len(logs),
            max_queue=max_queue[0],
            elapsed_s=elapsed,
            achieved_events_s=len(logs) / elapsed if elapsed > 0 else None,
            p95_e2e_ms=percentile(latencies, .95),
            p99_e2e_ms=percentile(latencies, .99),
            max_producer_lag_ms=max(
                (r['producer_lag_ms'] for r in logs),
                default=None
            ),
            p95_scheduled_e2e_ms=percentile(
                [r['scheduled_e2e_ms'] for r in logs], .95
            ),
            deadline_fraction=(
                sum(x <= args.deadline_ms for x in latencies) / len(logs)
                if logs else None
            ),
            quality=(
                metrics(events, predicted & {e['id'] for e in events})
                if status == 'completed' else None
            ),
            history_events=len(history),
            quality_scope='Only new stream events; earlier history ids are excluded from FP/TP counts',
            positive_events=sum(e['label'] for e in events),
            reference_checks=reference_checks,
            median_event_time_detection_delay_s=percentile(delays, .5),
            source_sha256={
                name: hashlib.sha256(
                    (
                        detector_source
                        if name == 'neo4j_stream_detector.py' else ROOT / name
                    ).read_bytes()
                ).hexdigest()
                for name in [
                    'neo4j_stream_detector.py',
                    'run_stream.py',
                    'unified_experiment.py'
                ]
            },
            limitations='Synthetic ordered replay. Event time differs from wall time. One producer and one consumer; cold start included. No durability/failure/late-event guarantees. No full-scale benchmark claim.'
        )
        (out / 'summary.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print('Results:', out)
        if status != 'completed':
            raise RuntimeError(error)


if __name__ == '__main__':
    main()
