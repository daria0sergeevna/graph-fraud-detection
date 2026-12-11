from structure_experiment import (
    StructureDetector, classify, bootstrap, annotate, make_robust
)
from unified_experiment import UnifiedDetector, RULES, extended_events


def event(i, a, b, t, label=0, motif=None):
    return dict(
        id=i, src=a, dst=b, t=t,
        amount=600, label=label, motif=motif
    )


def main():
    d = StructureDetector(60)
    for e in [
        event(0, 0, 1, 0),
        event(1, 1, 3, 1),
        event(2, 0, 2, 2),
        event(3, 2, 3, 3),
        event(4, 3, 0, 4)
    ]:
        f = d.push(e)
    assert f['cycle'] == {(0, 1, 4), (2, 3, 4)}

    d = StructureDetector(60)
    for e in [
        event(0, 0, 1, 0),
        event(1, 0, 2, 1),
        event(2, 0, 3, 2)
    ]:
        f = d.push(e)
    again = d.push(dict(event(3, 0, 4, 3), amount=2000))
    assert f['split'] == again['split'] == {(0, 1, 2)}

    truth = {
        0: event(0, 1, 2, 0, 1, 'a'),
        1: event(1, 2, 3, 1, 1, 'a'),
        2: event(2, 3, 4, 2),
        3: event(3, 4, 5, 3, 1, 'b')
    }
    assert classify((0, 1), truth) == 'confirmed'
    assert classify((2,), truth) == 'negative'
    assert classify((0, 2), truth) == classify((0, 3), truth) == 'mixed'
    assert bootstrap([dict(total=0, confirmed=0)]) is None

    comparisons = 0
    for window in (3, 60, 180, 600):
        d = StructureDetector(window)
        refs = {
            r: UnifiedDetector(window, True, (r,))
            for r in RULES
        }
        for e in extended_events(42):
            found = d.push(e)
            for r in RULES:
                assert {
                    i for ids in found[r] for i in ids
                } == refs[r].push(e)
                comparisons += 1

    a, b = StructureDetector(60), StructureDetector(60)
    for e in annotate(extended_events(42)):
        assert a.push(e) == b.push(
            dict(e, label=1 - e['label'], motif='changed')
        )

    for duration in (6, 60, 180):
        for noise in (0, 1, 3):
            es = make_robust(301, duration, noise)
            assert sum(e['label'] for e in es) == 300
            assert es == make_robust(301, duration, noise)
            assert all(
                es[i]['t'] <= es[i + 1]['t']
                for i in range(len(es) - 1)
            )
            groups = {
                e['motif'] for e in es if e['motif'] is not None
            }
            for key in groups:
                ts = [e['t'] for e in es if e['motif'] == key]
                assert max(ts) - min(ts) == duration

    print(
        'Grouping, deduplication, mixed labels, label independence '
        'and generator checks passed;',
        comparisons, 'per-rule comparisons passed'
    )


if __name__ == '__main__':
    main()