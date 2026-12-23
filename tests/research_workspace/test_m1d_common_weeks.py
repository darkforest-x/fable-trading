import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_common_weeks as m


def test_blocks_share_calendar_and_wrap_without_changing_length():
    cfg = m.config()
    n = len(m.calendar(cfg))
    assert n == 236
    x = m.resample(n, 4, 128, 9)
    assert x.shape == (128, n)
    assert np.all(np.diff(x.reshape(-1, 4), axis=1) % n == 1)
    assert np.array_equal(x, m.resample(n, 4, 128, 9))
    with pytest.raises(ValueError):
        m.resample(n, 0, 2, 9)


def test_joint_limits_preserve_duplicate_columns_and_ratio_of_totals():
    data = np.array(
        [[[[i % 2, 1 + i % 2], [i - 4, 1]]] for i in range(12)], dtype=float
    )
    idx = m.resample(len(data), 1, 1024, 73)
    a = m.limits(data, idx, 0.95)
    b = m.limits(np.repeat(data, 2, axis=1), idx, 0.95)
    assert a[1][0, 0] == pytest.approx(1 / 3)
    assert a[1][0, 1] == pytest.approx(1.5)
    assert a[0] == pytest.approx(b[0])
    assert np.allclose(a[2], b[2])
    assert (b[2] <= b[3] + 1e-12).all()
    with pytest.raises(ValueError):
        m.limits(data, np.zeros((3, len(data)), int), 0.95)


def test_all_frozen_arms_and_simultaneous_bounds_from_direct_week_draws():
    import gzip
    import json

    cfg = m.config()
    result = json.loads((m.ROOT / "summary.json").read_text())
    assert all(m.sha(m.ROOT / key) == z for key, z in result["files"].items())
    doc = json.loads(gzip.decompress((m.ROOT / "okx60-weekly.json.gz").read_bytes()))
    x = np.array(doc["sums_and_counts"])
    assert x.shape == (236, 16, 2, 2)
    assert doc["weeks"] == m.calendar(cfg) and doc["labels"] == cfg["arms"]
    assert (
        np.count_nonzero(x[:, :, :, 1].sum(axis=(1, 2)) == 0)
        == result["empty_weeks"]
        == 88
    )
    assert result["distinct_signal_sets"] == 14
    assert np.array_equal(x[:, 0], x[:, 2])
    assert np.array_equal(x[:, 7], x[:, 8])
    for block in cfg["blocks"]:
        stats = result["results"][str(block)]
        rng = np.random.default_rng(cfg["seed"])
        starts = rng.integers(236, size=(cfg["draws"], 236 // block))
        samples = np.stack([(starts + i) % 236 for i in range(block)], axis=-1).reshape(
            cfg["draws"], 236
        )
        total = x.sum(axis=0)
        means = total[..., 0] / total[..., 1]
        raw = np.concatenate(
            [x[chunk].sum(axis=1) for chunk in np.array_split(samples, 100)]
        )
        ratio = raw[..., 0] / raw[..., 1]
        std = ratio.std(axis=0, ddof=1)
        mx = ((ratio - means) / std).max(axis=(1, 2))
        crit = sorted(mx)[9500]
        assert crit == pytest.approx(stats["critical"])
        for j, label in enumerate(cfg["arms"]):
            for k, metric in enumerate(cfg["estimands"]):
                z = stats["measures"][label][metric]
                assert z["point"] == pytest.approx(means[j, k])
                assert z["joint_lower"] == pytest.approx(means[j, k] - crit * std[j, k])
                assert z["single_lower"] >= z["joint_lower"]
