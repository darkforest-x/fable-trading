from yoyo.research_workspace.spike_goal import m1d_turnover_joint as t


def test_appending_signs_keeps_calendar_family_and_draws():
    cfg = t.config()
    assert len(t.common.calendar(cfg)) == 236
    assert len(set(cfg["arms"])) == 18
    assert cfg["arms"][-2:] == ["rising", "falling"]
    assert cfg["blocks"] == [4, 1] and cfg["draws"] == 10000
    assert cfg["level"] == 0.95


def test_joint_limits_against_direct_week_draws():
    import json

    import numpy as np
    import pytest

    cfg = t.config()
    doc = t.rv.w.feed.archived(t.ROOT, "okx60-weekly.json.gz")
    report = json.loads((t.ROOT / "summary.json").read_text())
    assert len(doc["weeks"]) == 236 and report["distinct_signal_sets"] == 16
    x = np.array(doc["sums_and_counts"])
    assert x.shape == (236, 18, 2, 2)
    for b in cfg["blocks"]:
        samples = t.common.resample(len(x), b, cfg["draws"], cfg["seed"])
        mu = x.sum(axis=0)
        mu = mu[..., 0] / mu[..., 1]
        batches = np.concatenate(
            [x[sub].sum(axis=1) for sub in np.array_split(samples, 100)]
        )
        value = batches[..., 0] / batches[..., 1]
        dev = value.std(axis=0, ddof=1)
        high = sorted(((value - mu) / dev).max(axis=(1, 2)))[9500]
        rec = report["results"][str(b)]
        assert high == pytest.approx(rec["critical"])
        for i, tag in enumerate(cfg["arms"]):
            for j, metric in enumerate(cfg["estimands"]):
                assert rec["measures"][tag][metric]["joint_lower"] == pytest.approx(
                    mu[i, j] - high * dev[i, j]
                )
