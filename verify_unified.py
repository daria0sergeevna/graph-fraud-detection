from unified_experiment import UnifiedDetector, extended_events, RULES


def event(i, a, b, t, amount=600):
    return dict(
        id=i, src=a, dst=b, t=t, amount=amount,
        label=1, scenario='test'
    )


def replay(es, rule, window=60, ordered=True):
    d = UnifiedDetector(window, ordered, (rule,))
    return [d.push(e) for e in es]


cycle = [
    event(0, 0, 1, 0),
    event(1, 1, 2, 30),
    event(2, 2, 0, 60)
]
assert replay(cycle, 'cycle') == [set(), set(), {0, 1, 2}]
assert replay(
    cycle[:-1] + [dict(cycle[-1], t=61)], 'cycle'
)[-1] == set()

chain = [
    event(0, 0, 1, 0),
    event(1, 1, 2, 3),
    event(2, 2, 3, 6)
]
assert replay(chain, 'chain')[-1] == {0, 1, 2}

reversed_path = [
    event(0, 1, 2, 0),
    event(1, 0, 1, 3),
    event(2, 2, 3, 6)
]
assert replay(reversed_path, 'chain')[-1] == set()
assert replay(reversed_path, 'chain', ordered=False)[-1] == {0, 1, 2}

group = [
    event(i, a, b, i * 3)
    for i, (a, b) in enumerate(
        [(0, 1), (0, 2), (0, 3), (1, 2), (2, 3), (3, 0)]
    )
]
assert replay(group, 'group')[-1] == set(range(6))

split = [event(i, 0, i + 1, i * 3) for i in range(3)]
collect = [event(i, i + 1, 0, i * 3) for i in range(3)]
assert replay(split, 'split') == [set(), set(), {0, 1, 2}]
assert replay(collect, 'collect')[-1] == {0, 1, 2}

assert replay(
    [dict(e, dst=1) for e in split], 'split'
)[-1] == set()
assert replay(
    [dict(e, amount=100) for e in split], 'split'
)[-1] == set()

assert replay(
    [dict(e, label=0, scenario='legal') for e in split], 'split'
) == replay(split, 'split')

assert replay(split, 'split', window=3)[-1] == set()
assert extended_events(42) == extended_events(42)

es = extended_events(42)
assert len(es) == 10600
assert sum(e['label'] for e in es) == 300
print('14 checks passed')