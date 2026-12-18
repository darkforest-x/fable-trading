import pytest

from yoyo.research_workspace.spike_goal import peers as p


def test_listings_do_not_use_prehistory():
    t = p.obs.millis("2026-07-03")
    assert p.ready(t - p.obs.FIVE) == t + p.DAY
    assert p.ready(t) == t + 2 * p.DAY
    for sym in ("../X-USDT-SWAP", "X-USDT", "A?b-USDT-SWAP"):
        with pytest.raises(ValueError):
            p.f.load_span(sym, t, p.obs.PERIODS["primary"][1])


def test_archived_peers_and_controls():
    data = p.archive(p.REVIEWS, p.INPUTS["reviews"])
    original = p.archive(p.BASE / "okx5-capital.json.gz", p.INPUTS["capital"])
    for period in p.obs.PERIODS:
        summary = data["summary"][period]
        assert summary["baseline"]["distinct"] == original["periods"][period]["distinct"]
        assert summary["expanded"]["distinct"] == summary["shared"]["distinct"] + summary["added"]["distinct"]
        assert summary["expanded"]["full_fixed_coverage"]
        assert summary["expanded"]["fixed_far"] < 100


def test_price_precision_for_pepe():
    import numpy as np
    import pandas as pd
    rows = [dict(event="p", model="M1-A", symbol="PEPE-USDT-SWAP", score=50,
                 entry_time=300 * p.obs.FIVE, expires=310 * p.obs.FIVE, side=1, entry=.0000038031,
                 levels=[.0000037181, .0000038512, .0000039927])]
    times = np.arange(320) * p.obs.FIVE
    frame = pd.DataFrame({"close": np.full(len(times), rows[0]["entry"])})
    parents, _ = p.c.orders(rows, frame, times, np.random.default_rng(1), precision=10)
    assert parents["p/0"]["targets"] == rows[0]["levels"][1:]


def test_network_retries_discard_partial_responses(monkeypatch):
    import subprocess
    responses = iter([False, True])

    def fetch(args):
        if next(responses):
            return b"complete"
        raise subprocess.CalledProcessError(35, args, output=b"partial")

    monkeypatch.setattr(p.f.subprocess, "check_output", fetch)
    monkeypatch.setattr(p.f.time, "sleep", lambda _: None)
    assert p.f.get("mock") == b"complete"
