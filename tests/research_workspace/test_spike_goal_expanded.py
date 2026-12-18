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


def test_listing_offset_and_rates():
    import numpy as np
    from yoyo.research_workspace.spike_goal import expanded as e
    x = dict(i=301, end_i=390, last=361, legs=[dict(j=355), dict(j=361)])
    y = e.align(x, 288)
    assert y["i"] == 589 and y["last"] == y["legs"][1]["j"] == 649
    assert x["legs"][1]["j"] == 361
    times = np.arange(-288, 193) * p.obs.FIVE
    step = 28800000
    ticks = [(0, 0.), (step, -.0001), (step * 2, .0001)]
    assert e.rates_for(ticks, times)[384] == -.0001
    with pytest.raises(AssertionError):
        e.rates_for(ticks[::2], times)


def test_reuse_requires_the_same_signal_price_and_targets():
    from yoyo.research_workspace.spike_goal import expanded as e
    prior = p.archive(p.BASE / "okx5-capital.json.gz", p.INPUTS["capital"])["periods"]["primary"]
    t = next(r for r in prior["tickets"] if not r["draw"])
    r = dict(event=t["event"], model=t["model"], side=t["side"], score=t["score"], entry=t["price"],
             entry_time=t["time"], levels=[t["stop"], *t["targets"]], expires=123)
    args = t["symbol"], {t["end_i"]: 123}, prior["instruments"][t["symbol"]]["ohlc_sha256"]
    assert len(e.reuse(prior, [r], *args)) == 3
    with pytest.raises(AssertionError):
        e.reuse(prior, [dict(r, entry=r["entry"] * 2)], *args)


def test_archived_accounts_and_dual_touches():
    folder = p.ROOT / "exp-spike-m1m4-okx26-capital-20261219-v1"
    d = p.archive(folder / "okx26-capital.json.gz", "e5e836d0a7135ff2526580b12997d1787eeccf2063a2c902d91fbca6d1a026b5")
    seen = []
    for name, result in d["periods"].items():
        primary = name == "primary"
        account = result["accounts"]["all"]
        assert account["end"] == pytest.approx(823.931237 if primary else 918.15276, abs=.00001)
        assert account["max_dd"] == pytest.approx(.2223765 if primary else .1262772, abs=.000001)
        assert result["distinct"] == account["trades"] + len(account["skips"])
        for a in result["accounts"].values():
            assert not a["threshold"]
            assert a["end"] == pytest.approx(1000 + sum(t["net"] for t in a["accepted"]))
        for ticket in result["tickets"]:
            for leg in ticket["legs"]:
                if leg["ambiguous"]:
                    assert ticket["draw"] == 0
                    seen.append(ticket["event"])
                    for key in ("all", "matched"):
                        assert [ticket["event"],"capacity"] in result["accounts"][key]["skips"]
    assert seen == ["2025-12-22/YB-M1-C-3120"]
