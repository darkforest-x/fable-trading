import itertools
from math import prod

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_funding_distance as distance


def test_exact_costs_match_unsegmented_search_and_both_one_sided_limits():
    blocks = [dict(events=["a", "b"], factors=[1., .9, 1.3, 1.1]),
              dict(events=["c", "d", "e"], factors=[1., 1.2, .8, 1., .7, 1.3, 1.1, .9])]
    initial = {"a", "c", "e"}
    costs, drop, add = distance.merge(blocks, initial)
    outcomes = []
    for path in itertools.product(range(4), range(8)):
        selected = {k for b, mask in zip(blocks, path)
                    for i, k in enumerate(b["events"]) if mask & (1 << i)}
        amount = 1000*prod(b["factors"][mask] for b, mask in zip(blocks, path))
        outcomes.append((selected, amount))
    assert drop == pytest.approx(max(v for s, v in outcomes if s <= initial))
    assert add == pytest.approx(max(v for s, v in outcomes if s >= initial))
    assert set(costs) == set(range(6))
    for n, (amount, path) in costs.items():
        assert amount == pytest.approx(max(v for s, v in outcomes if len(s ^ initial) == n))
        assert amount == pytest.approx(1000*prod(b["factors"][mask] for b, mask in zip(blocks, path)))
    assert costs[2][0] > max(drop, add)


def test_incomplete_or_nonpositive_blocks_fail_closed():
    for factors in ([1.], [1., 0.]):
        with pytest.raises(AssertionError):
            distance.merge([dict(events=["a"], factors=factors)], set())
