import shutil

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_relative_break as study


def packet():
    return np.arange(1, 290)*study.m.o.FIVE, np.full(289, 2.0), np.full(289, 4.0)


@pytest.mark.parametrize("side,asset,btc,reason", [
    (1, 2, 3, "break"), (1, 3, 6, "tie"), (1, 3, 8, "inside"),
    (-1, 2, 5, "break"), (-1, 1, 2, "tie"), (-1, 1, 1, "inside")])
def test_side_uses_ratio_not_raw_local_change(side, asset, btc, reason):
    t, x, y = packet()
    x[-1], y[-1] = asset, btc
    d, _ = study.signal(t, x, y, int(t[-1]), side)
    assert d["reason"] == reason and d["supplement"] == (reason == "break")
    assert d["reference"] == t[0]


def test_includes_oldest_close_and_ignores_quote_or_future_changes():
    t, x, y = packet()
    x[-1], x[0] = 3, 4
    d, _ = study.signal(t, x, y, int(t[-1]), 1)
    assert not d["supplement"]
    x[0] = 2
    d, _ = study.signal(t, x, y, int(t[-1]), 1)
    assert d["supplement"]
    with pytest.raises(ValueError):
        study.signal(t, x, y, int(t[-2]), 1)


def test_short_or_missing_prefix_never_fills_and_invalid_time_fails():
    t, x, y = packet()
    y[0] = np.nan
    for start in (0, 1):
        d, req = study.signal(t[start:], x[start:], y[start:], int(t[-1]), -1)
        assert req is None and d["reason"] == "incomplete" and not d["supplement"]
    t[30] += 1
    with pytest.raises(ValueError):
        study.signal(t, x, y, int(t[-1]), 1)
    t[30] -= 1
    y[-1] = np.nan
    with pytest.raises(ValueError):
        study.signal(t, x, y, int(t[-1]), 1)


def test_observation_sees_no_quote_even_if_future_input_mutates(monkeypatch):
    t, x, y = packet()
    x[-1] = 3
    step = study.m.o.FIVE
    grid = np.r_[t, t[-1]+step, t[-1]+2*step]
    sym = "ETH-USDT-SWAP"
    ticket = dict(i=289, symbol=sym, time=int(grid[289]), draw=0, side=1)
    book = dict(tickets=[dict(ticket, event=k) for k in ("a", "b")])
    gates = {k: dict(signal=int(t[-1]), symbol=sym, side=1) for k in ("a", "b")}
    calls = []
    monkeypatch.setattr(study, "check", lambda _, rows: calls.append(len(rows)))
    outputs = []
    for tail in (1., 1e9):
        market = {sym: [np.r_[x, tail, tail]], study.BTC: [np.r_[y, 1/tail, 1/tail]]}
        bars = {s: np.column_stack([w[0]]*3) for s, w in market.items()}
        outputs.append(study.observe((None, book, market, grid, None, gates, None), bars, None))
    assert outputs[0] == outputs[1]
    assert outputs[0][0]["a"]["supplement"] and outputs[0][1]["unique"] == 1
    assert calls == [1, 1]


@pytest.mark.skipif(not shutil.which("swiftc"), reason="macOS Swift compiler required")
def test_native_compares_wide_products_and_exact_ties(tmp_path):
    exe = study.build(tmp_path)
    requests = []
    for side in (1, -1):
        for tick in (-1, 0, 1):
            t, x, y = packet()
            x[:] = 100000.00001
            y[:] = 300000.00003
            x[-1] = 200000.00002+tick*0.00001
            y[-1] = 600000.00006
            d, req = study.signal(t, x, y, int(t[-1]), side)
            assert req["local"][0]*req["btc"][-1] > 2**64
            assert d["supplement"] == (tick*side > 0)
            requests.append((req, d["supplement"]))
    study.check(exe, requests)
