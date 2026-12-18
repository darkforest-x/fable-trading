"""Test first visible contacts and post-contact reversal clocks."""
import numpy as np

from yoyo.research_workspace.playbook_recovery import eth_extensions as ext

B = dict(low=100, high=110, mid=105, lower=93.82, upper=116.18, ready=3600, invalidated=7200)


def bars():
    return np.column_stack([np.arange(360) * 300, np.tile([104., 106., 102., 105., 1.], (360, 1))])


def test_ready_replacement_and_expired_lines():
    x = bars()
    x[[11, 24, 26, 35, 36], 3] = 92
    x[36, 2] = 120
    second = dict(B, ready=10800)
    assert [(j, side) for j, _, side, _ in ext.contacts(x, [B, second])] == [
        (24, "lower"), (36, "lower"), (36, "upper")]


def test_touch_bar_high_does_not_prove_a_reversal():
    m = bars()
    m[12:15, 1:5] = [94, 96, 90, 94]
    m[12, 2] = 108
    m[14, 3] = 87
    result = ext.outcome(m, ext.aggregate(m, 12), 12, B, "lower")
    assert result["edge"] == result["mid"] == 4500
    assert result["extreme"] == 87 and result["inside"] == 7200
    assert result["until"] == 3900 + 86400


def test_upper_touch_and_return_in_same_close():
    m = bars()
    m[23, 2] = 118
    m[24, 2] = 129
    result = ext.outcome(m, ext.aggregate(m, 12), 23, B, "upper")
    assert result["edge"] == result["inside"] == 7200
    assert result["extreme"] == 118


def test_boundary_revisit_is_not_inside_close():
    m = bars()
    m[:, 1:5] = [120, 122, 114, 118]
    m[16, 3] = 110
    result = ext.outcome(m, ext.aggregate(m, 12), 12, B, "upper")
    assert result["edge"] == 4800 and result["inside"] is None and result["mid"] is None


def test_control_exclusions():
    m = np.tile(bars(), (4, 1))
    m[:, 0] = ext.START + np.arange(len(m)) * 300
    keys = np.zeros((len(m), 4))
    keys[100:104, :] = np.eye(4)
    eligible = ext.matches(m, keys, 500)
    assert 99 in eligible and 100 not in eligible and 103 not in eligible
    assert 212 not in eligible and 788 not in eligible and 789 in eligible


def test_eth_archive_both_sides_and_unfinished_horizon():
    import json
    from pathlib import Path

    folder = Path(__file__).resolve().parents[2] / "experiments/active"
    archive = folder / "exp-playbook-v42-1618-eth1h-20261218-v1/eth1h-first-touches.json"
    rows = json.loads(archive.read_text())["events"]
    assert len({(r["ready"], r["side"]) for r in rows}) == len(rows) == 504
    recent = [r for r in rows if r["stratum"] == "recent" and r["complete"]]
    assert len(recent) == 19
    assert [sum(r[k] is not None for r in recent) for k in ext.METRICS] == [12, 10, 6]
    lower, upper = rows[-2:]
    assert lower["ready"] == upper["ready"] and lower["expired"] and upper["expired"]
    assert lower["extreme"] == 1302.47 and upper["extreme"] == 1508.7
    assert lower["inside"] == 1797451200 and upper["inside"] == 1797562800
    assert lower["complete"] and not upper["complete"] and "random" not in upper
