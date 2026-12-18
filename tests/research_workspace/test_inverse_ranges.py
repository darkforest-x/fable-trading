"""Check inverse geometry and price-label clock separation."""
import numpy as np
import pytest

from yoyo.research_workspace.playbook_recovery import inverse_ranges as inv


def sample(n=160):
    return np.column_stack([np.arange(n) * 3600, np.tile([100., 103., 97., 100., 1.], (n, 1))])


def test_inverse_solves_both_endpoints_without_claiming_an_existing_box():
    assert inv.inverse(*inv.projections(1350.01, 1422.55)) == pytest.approx([1350.01, 1422.55])
    assert inv.inverse(1302.47, 1508.70) == pytest.approx([1359.469168, 1451.700832])


def test_confirmation_and_hour_25_excluded_and_no_hit_retained():
    h = sample()
    h[[70, 95], 2] = 200
    h[71, 3] = 95
    h[94, 2] = 104
    guesses = np.array([[.94, 1.06], [.91, 1.09]])
    bounds, errors = inv.label(h, 70, guesses)
    assert bounds == [95, 104]
    assert errors == pytest.approx([150, 450])
    h[:, 1:5] *= 2
    assert inv.label(h, 70, guesses)[1] == pytest.approx(errors)
    with pytest.raises(ValueError):
        inv.label(h, len(h) - 24, guesses)


def test_clocks_must_match_and_not_overlap_or_cross_a_split():
    h = sample()
    keys = np.zeros((len(h), 3))
    keys[35:38] = np.eye(3)
    other = inv.controls(h, keys, 70, 11 * 3600, 141 * 3600)
    assert 10 in other and 116 in other
    assert 46 in other and 94 in other
    assert not set(other).intersection({9, 35, 36, 37, 47, 93, 117})


def test_future_changes_do_not_affect_current_rv_rank():
    h = sample(1000)
    h[:, 4] += np.sin(np.arange(len(h)))
    original = inv.keys_at_close(h)
    h[801:, 4] *= 1.5
    assert original[800, 2] >= 0
    assert np.array_equal(original[:801], inv.keys_at_close(h)[:801])


def test_summary_keeps_ties_and_unmatched_separate():
    rows = [dict(error=[3., 1.], random=[2., 2.], ready=1, n=4, changed=True),
            dict(error=[2., 3.], ready=60, n=0, changed=True),
            dict(error=[1., 1.], ready=80, n=0, changed=False), dict(skip="split")]
    s = inv.summarize(rows)
    assert [s[k] for k in ("total", "complete", "changed", "matched", "adjacent_overlaps")] == [4, 3, 2, 1, 1]
    assert s["wick_closer"] == s["seed_closer"] == 1
    assert s["paired_error"] == [3., 1.] and s["random_error"] == [2., 2.]
