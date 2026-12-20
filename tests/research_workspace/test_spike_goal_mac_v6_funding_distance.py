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


def test_registered_bounds_recombine_in_reverse_and_match_the_full_clock():
    """Check every exact-cost value without invoking the builder's dynamic program."""
    import gzip
    import json

    import numpy as np

    source = distance.m.p.ROOT/"exp-spike-mac-v6-funding-distance-okx26-20261220-v1"
    study = json.loads(gzip.decompress((source/"okx26-mac-v6-funding-distance.json.gz").read_bytes()))
    original = distance.archive("peer-payer")
    assert study["hindsight_only"] and study["locked"] == "4/8@2x7"
    assert set(study["periods"]) == set(original["periods"])
    for name, group in study["periods"].items():
        assert set(group) == set(distance.cover.CLOCKS)
        for label, record in group.items():
            previous = original["periods"][name][label]
            held = {r["event"] for r in previous["base"]["orders"]}
            allowed = [k for block in record["blocks"] for k in block["events"]]
            assert len(set(allowed)) == len(allowed) == record["seats"]
            assert held <= set(allowed)
            wealth = np.array([1000.])
            for block in reversed(record["blocks"]):
                size = len(block["events"])
                assert len(block["factors"]) == block["outcomes"] == 2**size
                local = np.zeros(size+1)
                for mask, value in enumerate(block["factors"]):
                    cost = sum((key in held) != bool(mask & (1 << i))
                               for i, key in enumerate(block["events"]))
                    local[cost] = max(local[cost], value)
                combined = np.zeros(size+len(wealth))
                for i, factor in enumerate(local):
                    combined[i:i+len(wealth)] = np.maximum(combined[i:i+len(wealth)], factor*wealth)
                wealth = combined
            np.testing.assert_allclose(wealth, record["ends"], rtol=1e-11, atol=1e-8)
            assert wealth[0] == pytest.approx(previous["base"]["end"])
            assert wealth.argmax() == record["peak"]
            hits = np.flatnonzero(wealth > study["target"])
            assert (int(hits[0]) if hits.size else None) == record["first"]
            for cost, witness in record["witnesses"].items():
                assert witness["end"] == pytest.approx(wealth[int(cost)])
                assert witness["end"] == pytest.approx(1000. + witness["components"]["net"])
                assert int(cost) == witness["removed"] + witness["added"]
