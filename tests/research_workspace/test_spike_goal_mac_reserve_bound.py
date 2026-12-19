from itertools import combinations
from math import isclose
import random

from yoyo.research_workspace.spike_goal.mac_reserve_bound import maximum


def _brute_force(rows, core):
    best = 0.0
    clocks = {clock for start, last, *_ in rows for clock in (start, last)}
    for size in range(len(rows) + 1):
        for selected in combinations(rows, size):
            valid = True
            for at in clocks:
                active = [row for row in selected if row[0] <= at < row[1]]
                if len(active) > 2:
                    valid = False
                    break
                if len(active) > 1:
                    if len({row[2] for row in active}) != len(active):
                        valid = False
                        break
                    if sum(row[3] not in core for row in active) > 1:
                        valid = False
                        break
            if valid:
                best = max(best, sum(row[4] for row in selected))
    return best


def test_small_schedules_match_exhaustive_subset_enumeration():
    rng = random.Random(143)
    for size in range(9):
        rows = []
        core = set()
        for event in range(size):
            start = rng.randrange(6)
            last = start + rng.randrange(1, 5)
            rows.append((start, last, rng.choice(("A", "B", "C")), event,
                         rng.randrange(8) / 10))
            if rng.randrange(2):
                core.add(event)
        assert isclose(maximum(rows, core), _brute_force(rows, core), abs_tol=1e-12)


def test_same_clock_exit_releases_slot_before_entry():
    rows = [(0, 2, "A", "first", 1.25), (2, 4, "A", "second", 0.75)]
    assert maximum(rows, set()) == 2.0


def test_nested_core_intervals_allow_best_pair_and_skip_outer_row():
    rows = [(0, 5, "A", "outer", 1.0), (1, 4, "B", "middle", 3.0),
            (2, 3, "C", "inner", 10.0)]
    assert maximum(rows, {"outer", "middle", "inner"}) == 13.0


def test_same_symbol_overlap_is_forbidden_even_for_core_rows():
    rows = [(0, 4, "A", "long", 2.0), (1, 2, "A", "short", 9.0)]
    assert maximum(rows, {"long", "short"}) == 9.0


def test_noncore_rows_cannot_overlap_but_one_can_share_with_core():
    noncore = [(0, 3, "A", "n1", 2.0), (1, 2, "B", "n2", 8.0)]
    assert maximum(noncore, set()) == 8.0

    rows = [(0, 4, "A", "core", 1.0), (1, 3, "B", "n1", 20.0),
            (2, 3, "C", "n2", 100.0)]
    assert maximum(rows, {"core"}) == 101.0


def test_empty_input_and_idle_gaps_accumulate_independent_rows():
    assert maximum([], set()) == 0.0
    rows = [(0, 1, "A", "early", 0.5), (5, 6, "A", "late", 1.25)]
    assert maximum(rows, set()) == 1.75
