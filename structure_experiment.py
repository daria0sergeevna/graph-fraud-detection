import csv
import hashlib
import json
import math
import platform
import random
from pathlib import Path

from unified_experiment import (
    RULES,
    UnifiedDetector,
    extended_events,
    metrics,
    transfer_ids_by_match,
)


class StructureDetector:
    def __init__(self, window, ordered=True):
        self._detector = UnifiedDetector(window, ordered)

    def push(self, transfer):
        return self._detector.push_structures(transfer)


def annotate(events):
    return [
        dict(
            transfer,
            motif=(str(transfer["src"] // 10) if transfer["src"] >= 1000 else None),
        )
        for transfer in events
    ]


def classify(ids, by_id):
    transfers = [by_id[transfer_id] for transfer_id in ids]
    positive_transfers = [transfer for transfer in transfers if transfer["label"]]
    if not positive_transfers:
        return "negative"
    if (
        len(positive_transfers) == len(transfers)
        and len({transfer["motif"] for transfer in transfers}) == 1
        and transfers[0]["motif"] is not None
    ):
        return "confirmed"
    return "mixed"


def make_robust(seed, duration, noise):
    events = annotate(extended_events(seed))
    groups = {}
    for transfer in events:
        if transfer["motif"] is not None:
            groups.setdefault(transfer["motif"], []).append(transfer)
    noise_transfers = []
    for motif_id, motif_transfers in groups.items():
        motif_transfers.sort(key=lambda transfer: (transfer["t"], transfer["id"]))
        start = motif_transfers[0]["t"]
        for offset, transfer in enumerate(motif_transfers):
            transfer["t"] = start + round(
                offset * duration / (len(motif_transfers) - 1)
            )
        nodes = sorted(
            {
                transfer[endpoint_field]
                for transfer in motif_transfers
                for endpoint_field in ("src", "dst")
            }
        )
        rng = random.Random(seed * 100000 + int(motif_id))
        for node in nodes:
            for offset in range(3):
                partner = rng.randrange(400)
                outgoing = rng.randrange(2)
                event_time = start + rng.randrange(duration + 1)
                amount = rng.randint(10, 2000)
                if offset < noise:
                    sender, recipient = (node, partner) if outgoing else (partner, node)
                    noise_transfers.append(
                        dict(
                            id=-1,
                            t=event_time,
                            src=sender,
                            dst=recipient,
                            amount=amount,
                            label=0,
                            scenario="ordinary_shared",
                            motif=None,
                        )
                    )
    events += noise_transfers
    events.sort(key=lambda transfer: transfer["t"])
    return [
        dict(transfer, id=transfer_id) for transfer_id, transfer in enumerate(events)
    ]


def explain(rule, ids, by_id, window, trigger):
    transfers = [by_id[transfer_id] for transfer_id in ids]
    nodes = sorted(
        {
            transfer[endpoint_field]
            for transfer in transfers
            for endpoint_field in ("src", "dst")
        }
    )
    amounts = [transfer["amount"] for transfer in transfers]
    times = [transfer["t"] for transfer in transfers]
    detail = dict(
        rule=rule,
        trigger=trigger,
        ids=list(ids),
        accounts=nodes,
        window_s=window,
        span_s=max(times) - min(times),
        amount_min=min(amounts),
        amount_max=max(amounts),
        amount_sum=sum(amounts),
    )
    if rule == "cycle":
        reason = "Три разных счёта; замкнутый путь из трёх переводов; порядок времени согласован."
    elif rule == "chain":
        detail["amount_ratio"] = max(amounts) / min(amounts)
        reason = "Четыре разных счёта; путь из трёх переводов; порядок времени согласован; отношение сумм не больше 1,1."
    elif rule == "group":
        detail["directed_pairs"] = len(
            {(transfer["src"], transfer["dst"]) for transfer in transfers}
        )
        reason = "Локальное окружение состоит из четырёх счетов; внутри не менее шести различных направленных пар."
    else:
        counterparty_field = "dst" if rule == "split" else "src"
        detail["counterparties"] = len(
            {transfer[counterparty_field] for transfer in transfers}
        )
        reason = "Не менее трёх контрагентов; каждый перевод меньше 1500; сумма выбранных переводов не меньше 1500."
    detail["explanation"] = (
        reason + " Все выбранные переводы находятся в активном окне."
    )
    detail["notice"] = (
        "Сигнал для проверки; не доказательство и не индивидуальная вероятность мошенничества."
    )
    detail["cypher_template"] = (
        "MATCH p=()-[r:STREAM_HISTORY]->() WHERE r.run=$run_id AND r.id IN $ids RETURN p"
    )
    return detail


def evaluate(events, window, details=False):
    structure_detector = StructureDetector(window)
    transfer_detector = UnifiedDetector(window, True)
    transfers_by_id = {transfer["id"]: transfer for transfer in events}
    seen_matches = {rule: set() for rule in RULES}
    counts = {rule: dict(confirmed=0, negative=0, mixed=0, raw=0) for rule in RULES}
    predicted = set()
    cards = []
    motif_hits = set()
    for transfer in events:
        matches_by_rule = structure_detector.push(transfer)
        flagged_ids = transfer_ids_by_match(matches_by_rule)
        assert flagged_ids == transfer_detector.push(transfer), (
            "Reference mismatch",
            window,
            transfer["id"],
        )
        predicted.update(flagged_ids)
        for rule, motifs in matches_by_rule.items():
            counts[rule]["raw"] += len(motifs)
            for ids in sorted(motifs - seen_matches[rule]):
                status = classify(ids, transfers_by_id)
                counts[rule][status] += 1
                if status == "confirmed":
                    motif_hits.add(transfers_by_id[ids[0]]["motif"])
                if details:
                    card = explain(rule, ids, transfers_by_id, window, transfer["id"])
                    card["evaluation_only"] = status
                    cards.append(card)
            seen_matches[rule].update(motifs)
    totals = {
        rule: dict(**counts[rule], total=len(seen_matches[rule])) for rule in RULES
    }
    positive_motifs = {transfer["motif"] for transfer in events if transfer["label"]}
    return dict(
        events=len(events),
        transaction=metrics(events, predicted),
        rules=totals,
        positive_motifs=len(positive_motifs),
        confirmed_motif_hits=len(motif_hits),
        reference_checks=len(events),
    ), cards


def bootstrap(rows, repetitions=2000):
    rng = random.Random(20261116)
    sample_precisions = []
    for _ in range(repetitions):
        sample = rng.choices(rows, k=len(rows))
        sample_total = sum(row["total"] for row in sample)
        if sample_total:
            sample_precisions.append(
                sum(row["confirmed"] for row in sample) / sample_total
            )
    if not sample_precisions:
        return None
    sample_precisions.sort()
    return [
        sample_precisions[math.floor(0.025 * (len(sample_precisions) - 1))],
        sample_precisions[math.ceil(0.975 * (len(sample_precisions) - 1))],
    ]


def summarize(rows):
    result = []
    for phase in ("assessment", "validation", "control"):
        for window in (3, 60, 180, 600):
            for rule in RULES:
                group = [
                    row["rules"][rule]
                    for row in rows
                    if row["phase"] == phase and row["window"] == window
                ]
                total_matches = sum(row["total"] for row in group)
                confirmed_matches = sum(row["confirmed"] for row in group)
                result.append(
                    dict(
                        phase=phase,
                        window=window,
                        rule=rule,
                        total=total_matches,
                        confirmed=confirmed_matches,
                        mixed=sum(row["mixed"] for row in group),
                        negative=sum(row["negative"] for row in group),
                        precision=confirmed_matches / total_matches
                        if total_matches
                        else None,
                        ci95=bootstrap(group) if phase != "control" else None,
                    )
                )
    return result


def write_events(path, events, encoding="utf-8"):
    with path.open("w", encoding=encoding, newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(events[0]))
        writer.writeheader()
        writer.writerows(events)


def main():
    output_dir = Path(__file__).resolve().parent / "structure_results"
    output_dir.mkdir(exist_ok=True)
    baseline_results = []
    robustness_results = []
    for phase, seeds in [
        ("assessment", range(100, 130)),
        ("validation", range(200, 230)),
        ("control", [42]),
    ]:
        for seed in seeds:
            events = annotate(extended_events(seed))
            for window in (3, 60, 180, 600):
                result, cards = evaluate(
                    events, window, phase == "control" and window == 60
                )
                baseline_results.append(
                    dict(phase=phase, seed=seed, window=window, **result)
                )
                if cards:
                    (output_dir / "example_cards.json").write_text(
                        json.dumps(cards, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
            print(phase, seed, flush=True)
    for seed in range(301, 311):
        for duration in (6, 60, 180):
            for noise in (0, 1, 3):
                events = make_robust(seed, duration, noise)
                for window in (3, 60, 180, 600):
                    result, _ = evaluate(events, window)
                    robustness_results.append(
                        dict(
                            seed=seed,
                            duration=duration,
                            noise=noise,
                            window=window,
                            **result,
                        )
                    )
                if seed == 301:
                    write_events(
                        output_dir / f"events_d{duration}_n{noise}.csv", events
                    )
        print("robust", seed, flush=True)
    report = dict(
        environment=dict(
            python=platform.python_version(), platform=platform.platform()
        ),
        definition="Unique (rule, sorted edge ids). Confirmed: all edges belong to one positive planted scenario; fragments and cross-type signals allowed. Mixed signals count as unconfirmed.",
        uncertainty="Percentile bootstrap of 30 complete datasets, 2000 resamples; conditional on the fixed synthetic generator, no bank-population inference.",
        source_sha256={
            filename: hashlib.sha256(
                Path(__file__).with_name(filename).read_bytes()
            ).hexdigest()
            for filename in ("structure_experiment.py", "unified_experiment.py")
        },
        base=baseline_results,
        robust=robustness_results,
        summary=summarize(baseline_results),
    )
    (output_dir / "results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_events(output_dir / "summary.csv", report["summary"], encoding="utf-8-sig")
    print(
        "Completed",
        len(baseline_results),
        "base runs and",
        len(robustness_results),
        "robustness runs",
    )


if __name__ == "__main__":
    main()