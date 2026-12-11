import json
from pathlib import Path

from unified_experiment import UnifiedDetector
from neo4j_stream_detector import Neo4jStreamDetector, RULES


def event(i, a, b, t, amount=600):
    return dict(
        id=i, src=a, dst=b, t=t,
        amount=amount, label=0, scenario='test'
    )


def main():
    cases = {
        'cycle_boundary': [
            event(0, 0, 1, 0),
            event(1, 1, 2, 30),
            event(2, 2, 0, 60)
        ],
        'cycle_expired': [
            event(0, 0, 1, 0),
            event(1, 1, 2, 30),
            event(2, 2, 0, 61)
        ],
        'chain': [
            event(0, 0, 1, 0),
            event(1, 1, 2, 3),
            event(2, 2, 3, 6)
        ],
        'reversed_chain': [
            event(0, 1, 2, 0),
            event(1, 0, 1, 3),
            event(2, 2, 3, 6)
        ],
        'group': [
            event(i, a, b, i * 3)
            for i, (a, b) in enumerate(
                [(0, 1), (0, 2), (0, 3), (1, 2), (2, 3), (3, 0)]
            )
        ],
        'split': [event(i, 0, i + 1, i * 3) for i in range(3)],
        'collect': [event(i, i + 1, 0, i * 3) for i in range(3)],
        'same_counterparty': [event(i, 0, 1, i * 3) for i in range(3)],
        'low_total': [event(i, 0, i + 1, i * 3, 100) for i in range(3)],
        'equal_times': [
            event(0, 0, 1, 0),
            event(1, 1, 2, 0),
            event(2, 2, 0, 0)
        ],
        'amount_boundary': [
            event(i, 0, i + 1, i * 3, 1500)
            for i in range(3)
        ],
    }

    checks = 0
    for name, events in cases.items():
        for window, ordered in [(3, True), (60, True), (60, False)]:
            refs = {
                r: UnifiedDetector(window, ordered, (r,))
                for r in RULES
            }
            with Neo4jStreamDetector(window, ordered) as db:
                for e in events:
                    found = db.push(e)
                    for r in RULES:
                        expected = refs[r].push(e)
                        assert found[r] == expected, (
                            name, window, ordered, e['id'],
                            r, found[r], expected
                        )
                        checks += 1
            print(name, window, ordered, 'OK', flush=True)

    result = dict(
        cases=len(cases) * 3,
        per_event_rule_comparisons=checks,
        passed=True
    )
    out = Path(__file__).resolve().parent / 'stream_results'
    out.mkdir(exist_ok=True)
    (out / 'verification.json').write_text(
        json.dumps(result, indent=2),
        encoding='utf-8'
    )
    print(result)


if __name__ == '__main__':
    main()