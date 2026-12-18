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


def test_archived_inverse_prices_and_paired_null():
    import json
    from pathlib import Path

    folder = Path(__file__).resolve().parents[2] / "experiments/active/exp-playbook-v42-inverse-btceth-20261218-v1"
    result = json.loads((folder / "btceth-anchor-pairs.json").read_text())["symbols"]
    rows = sorted([r for group in result.values() for r in group["events"]], key=lambda r: r["ready"])
    valid = [r for r in rows if "error" in r]
    assert len(rows) == 1042 and len(valid) == 1041
    assert all(r["lo"] < r["close"] < r["hi"] for r in valid)
    outside = [r for r in valid if not r["implied"][0] < r["close"] < r["implied"][1]]
    assert len(outside) == 648 and sum(r["n"] > 0 for r in outside) == 611
    for r in valid:
        assert inv.projections(*r["implied"]) == pytest.approx(r["bounds"])
        for i, prefix in enumerate(["seed_", ""]):
            lines = inv.projections(r[prefix + "lo"], r[prefix + "hi"])
            assert np.abs(lines - r["bounds"]).mean() * 10000 / r["close"] == pytest.approx(r["error"][i])
    s = inv.summarize(rows)
    assert (s["changed"], s["seed_closer"], s["wick_closer"], s["matched"]) == (79, 62, 17, 73)
    assert s["paired_error"] == pytest.approx([321.41, 377.56], abs=.01)
    assert s["random_error"] == pytest.approx([302.19, 365.31], abs=.01)
    eth = result["ETH"]["events"][-1]
    assert [eth["seed_hi"], eth["hi"], eth["lo"], eth["close"]] == [1411.68, 1422.55, 1350.01, 1394.86]
    assert eth["bounds"] == [1302.47, 1410.48]
