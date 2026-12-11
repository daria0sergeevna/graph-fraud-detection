import collections
import csv
import hashlib
import json
import math
import platform
import random
import statistics
import time
from pathlib import Path


from fraud_detection.detector import RuleBasedDetector
from fraud_detection.factory import PredictorFactory
from fraud_detection.rules import (
    AMOUNT_THRESHOLD, CORE_RULES, MAX_CHAIN_AMOUNT_RATIO, RULES,
)


def transfer_ids_by_match(matches_by_rule):
    return {
        transfer_id
        for matches in matches_by_rule.values()
        for matched_ids in matches
        for transfer_id in matched_ids
    }


class Detector(RuleBasedDetector):


    def __init__(self, window=60, max_hops=3):
        super().__init__(window, ordered=True, enabled=CORE_RULES, max_hops=max_hops)


class GraphDetector(RuleBasedDetector):
    """Compatibility adapter for two-edge path search."""

    def __init__(self, window, ordered):
        super().__init__(window, ordered=ordered, enabled=CORE_RULES, max_hops=2)


class UnifiedDetector(RuleBasedDetector):


    def __init__(self, window, ordered=True, enabled=RULES):
        super().__init__(window, ordered=ordered, enabled=enabled, max_hops=2)


def make_predictor(mode, window, enabled=RULES):

    return PredictorFactory.create(mode, window, enabled)


def percentile(values, quantile):
    ordered_values = sorted(values)
    return ordered_values[max(0, math.ceil(len(ordered_values) * quantile) - 1)]


def metrics(events, predicted):
    positive_ids = {transfer["id"] for transfer in events if transfer["label"]}
    tp, fp, fn = (
        len(positive_ids & predicted),
        len(predicted - positive_ids),
        len(positive_ids - predicted),
    )
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        tn=len(events) - tp - fp - fn,
        precision=precision,
        recall=recall,
        f1=(2 * precision * recall / (precision + recall) if precision + recall else 0),
    )


def generate(seed, background_count):
    random_source = random.Random(seed)
    records = []
    for event_index in range(background_count):
        sender, recipient = random_source.sample(range(400), 2)
        records.append(
            (
                event_index * 2,
                sender,
                recipient,
                random_source.randint(10, 2000),
                0,
                "background",
            )
        )

    patterns = {
        "cycle": [(0, 1), (1, 2), (2, 0)],
        "chain": [(0, 1), (1, 2), (2, 3)],
        "group": [(0, 1), (0, 2), (0, 3), (1, 2), (2, 3), (3, 0)],
    }

    for pattern_index in range(90):
        rule_name = list(patterns)[pattern_index % 3]
        edges = list(patterns[rule_name])
        positive = pattern_index < 45
        scenario = (
            rule_name
            if positive
            else (
                "fast_legal"
                if pattern_index < 60
                else "slow_legal"
                if pattern_index < 75
                else "reversed_legal"
            )
        )
        interval_s = 3 if positive or pattern_index < 60 or pattern_index >= 75 else 90

        if pattern_index >= 75:
            edges.reverse()

        start = random_source.randrange(0, background_count * 2 - 500)
        first_account = 1000 + pattern_index * 10
        for edge_index, (sender, recipient) in enumerate(edges):
            records.append(
                (
                    start + edge_index * interval_s,
                    first_account + sender,
                    first_account + recipient,
                    900 + random_source.randint(-20, 20),
                    int(positive),
                    scenario,
                )
            )

    records.sort(key=lambda record: record[0])
    return [
        dict(
            id=event_index,
            t=record[0],
            src=record[1],
            dst=record[2],
            amount=record[3],
            label=record[4],
            scenario=record[5],
        )
        for event_index, record in enumerate(records)
    ]


def extended_events(seed):
    events = generate(seed, 10000)
    random_source = random.Random(seed + 100)

    for pattern_index in range(80):
        positive = pattern_index % 40 < 20
        slow = pattern_index % 40 >= 30
        rule_name = "split" if pattern_index < 40 else "collect"
        start = random_source.randrange(0, 19000)
        central_account = 10000 + pattern_index * 10

        for counterparty_index in range(3):
            src, dst = (
                (central_account, central_account + counterparty_index + 1)
                if rule_name == "split"
                else (central_account + counterparty_index + 1, central_account)
            )
            events.append(
                dict(
                    id=-1,
                    t=start + counterparty_index * (90 if slow else 3),
                    src=src,
                    dst=dst,
                    amount=random_source.randint(580, 620),
                    label=int(positive),
                    scenario=rule_name
                    + (
                        "_positive"
                        if positive
                        else "_slow_legal"
                        if slow
                        else "_fast_legal"
                    ),
                )
            )

    events.sort(key=lambda transfer: transfer["t"])
    return [
        dict(transfer, id=event_index) for event_index, transfer in enumerate(events)
    ]


def evaluate(events, mode, window, enabled=RULES):
    predict = make_predictor(mode, window, enabled)
    predicted_ids = set()
    latencies_ms = []
    first_detection_time = {}

    for transfer in events:
        started_ns = time.perf_counter_ns()

        flagged_ids = predict(transfer)

        latencies_ms.append((time.perf_counter_ns() - started_ns) / 1e6)
        predicted_ids.update(flagged_ids)

        for transfer_id in flagged_ids:
            first_detection_time.setdefault(transfer_id, transfer["t"])

    result = metrics(events, predicted_ids)
    delays = [
        first_detection_time[transfer["id"]] - transfer["t"]
        for transfer in events
        if transfer["label"] and transfer["id"] in first_detection_time
    ]

    result.update(
        mode=mode,
        window=window,
        enabled=list(enabled),
        events=len(events),
        p50_ms=statistics.median(latencies_ms),
        p95_ms=percentile(latencies_ms, 0.95),
        p99_ms=percentile(latencies_ms, 0.99),
        compute_events_s=len(events) / (sum(latencies_ms) / 1000),
        delay_median_s=statistics.median(delays) if delays else None,
    )

    result["scenarios"] = {
        scenario: dict(
            total=sum(transfer["scenario"] == scenario for transfer in events),
            flagged=sum(
                transfer["scenario"] == scenario and transfer["id"] in predicted_ids
                for transfer in events
            ),
        )
        for scenario in sorted({transfer["scenario"] for transfer in events})
    }
    return result


def main():
    output_dir = Path("unified_results")
    output_dir.mkdir(exist_ok=True)
    results = []

    for seed in (41, 42, 43):
        events = extended_events(seed)

        configurations = [("amount", 60, RULES)]
        configurations += [
            (mode, window_s, RULES)
            for mode in ("structural", "temporal")
            for window_s in (3, 60, 180, 600)
        ]
        configurations += [
            ("individual", window_s, (rule,))
            for rule in RULES
            for window_s in (3, 60, 180, 600)
        ]

        for mode, window_s, rules in configurations:
            evaluate(events[:200], mode, window_s, rules)
            results.append(
                dict(
                    evaluate(events, mode, window_s, rules),
                    seed=seed,
                )
            )

        if seed == 42:
            with (output_dir / "events.csv").open(
                "w", encoding="utf-8", newline=""
            ) as csv_file:
                writer = csv.DictWriter(csv_file, fieldnames=list(events[0]))
                writer.writeheader()
                writer.writerows(events)

    report = dict(
        environment=dict(
            python=platform.python_version(),
            platform=platform.platform(),
            processor=platform.processor(),
        ),
        code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        results=results,
    )

    (output_dir / "results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("Completed", len(results), "runs")


if __name__ == "__main__":
    main()
