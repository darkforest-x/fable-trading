"""Verify the supplied ETH chart independently, outside the return sample.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1_five_example
Use the last closed M5 at the screenshot cutoff. Retain no raw candles.
"""

import gzip
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path

import requests

from .. import playbook_forward as fw
from . import observe as o
from . import radar, week_five
from .m1_five_fifteen import DIR, prior
from .m1a_check import local
from .m1a_replay import audit

D = 86400000
H = D // 24
start = o.millis("2026-12-21") + 5 * H
cut = o.millis("2026-12-23") + 4 * H + 40 * 60000
first = (start - 5 * D) // (4 * H) * (4 * H)


def prices(session, sym, name, lo, hi, step):
    ans = []
    cursor = hi
    while cursor > lo:
        for attempt in range(4):
            time.sleep(0.18)
            try:
                r = session.get(
                    audit.base.URL,
                    params={"instId": sym, "bar": name, "after": cursor, "limit": 300},
                    timeout=10,
                )
                r.raise_for_status()
                data = r.json()["data"]
                if data:
                    break
            except (KeyError, ValueError, requests.RequestException):
                pass
            time.sleep(2**attempt)
        else:
            raise ValueError((sym, name, cursor))
        assert int(data[-1][0]) < cursor
        ans.extend(
            (int(x[0]), *map(float, x[1:6]))
            for x in data
            if x[8] == "1" and int(x[0]) >= lo
        )
        cursor = int(data[-1][0])
    ans.reverse()
    assert [r[0] for r in ans] == list(range(lo, hi, step))
    return ans


def candles(rows):
    return [
        {
            "time": t // 1000,
            "open": op,
            "high": h,
            "low": l,
            "close": c,
            "volume": v,
            "confirmed": True,
            "first_week": False,
        }
        for t, op, h, l, c, v in rows
    ]


def get(session, sym):
    raw = prices(session, sym, "5m", first, cut, o.FIVE)
    mon = [x for x in raw if start <= x[0] < start + D]
    assert len(mon) == 288
    obj = {
        "high": max(x[2] for x in mon),
        "low": min(x[3] for x in mon),
        "bars": candles([x for x in raw if x[0] >= start - 5 * D]),
    }
    for k, step in fw.PERIODS.items():
        warm = start - (50 if k == "f" else 16) * D
        prior = (
            prices(
                session,
                sym,
                "4H" if k == "f" else "1H",
                (warm + step - 1) // step * step,
                first,
                step,
            )
            if k != "q"
            else []
        )
        for x in fw.aggregate_5m_candles(raw, step // o.FIVE):
            if (k != "q" or x["time"] >= start - 5 * D) and x["time"] + step <= cut:
                prior.append(
                    tuple(
                        x[f] for f in ("time", "open", "high", "low", "close", "volume")
                    )
                )
        assert prior[-1][0] + step == cut // step * step
        obj[k] = candles(prior)

    return obj


def probe(root, cfg):
    path = prior.DIR / cfg["m5"] / "okx26-week-five.json.gz"
    assert o.sha(path) == cfg["feed_sha256"]
    with gzip.open(path) as f:
        native = json.load(f)["native"]
    bridge = root / "main.swift"
    bridge.write_text(week_five.source())
    assert o.sha(bridge) == native["bridge"]
    exe = radar.compile_native(o.load_adapter()[0], root, depth=True, bridge=bridge)
    assert o.sha(root / "Source.swift") == native["generated"]
    return exe


def run():
    cfg = json.loads((DIR / "config.json").read_text())
    with tempfile.TemporaryDirectory() as tmp, requests.Session() as session:
        exe = probe(Path(tmp), cfg)
        symbol = "ETH-USDT-SWAP"
        book = {sym: get(session, sym) for sym in [symbol, "BTC-USDT-SWAP"]}
        payload = {
            "start": start // 1000,
            "expires": (start + 7 * D) // 1000,
            "cut": cut // 1000,
            "week": "2026-12-21",
            "book": book,
        }
        blob = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
        out = json.loads(subprocess.check_output([exe], input=blob))
    data = book[symbol]
    assert (data["high"], data["low"]) == (1525.36, 1457.12)
    result = {
        "source": audit.base.URL,
        "input_sha256": hashlib.sha256(blob).hexdigest(),
        "cut_ms": cut,
        "mon_high": data["high"],
        "mon_low": data["low"],
        "included_in_returns": False,
    }
    for group, label, series, step in [
        ("rows", "5m", "bars", o.FIVE),
        ("reference", "15m", "q", o.QUARTER),
    ]:
        (r,) = [x for x in out[group] if x["symbol"] == symbol and x["model"] == "M1-A"]
        assert r["msb"] <= r["plan_time"] == r["t"] - step
        values = {x["time"] * 1000: x for x in data[series]}
        sweep = values[r["origin"]]["low"]
        wick = min(values[t]["low"] for t in range(r["msb"], r["t"], step))
        assert (
            sweep * 0.9985 == r["stop"]
            and values[r["plan_time"]]["close"] == r["close"]
        )
        result[label] = {
            **r,
            "first_local": local(r["t"]),
            "sweep": sweep,
            "first_wick": wick,
            "triple": sweep < wick <= data["low"],
        }
    m, q = result["5m"], result["15m"]
    assert (
        m["origin"] // o.QUARTER == q["origin"] // o.QUARTER and m["stop"] == q["stop"]
    )
    decision = max(m["t"], q["t"])
    result["decision_local"] = local(decision)
    result["next_quote_local"] = local(decision + o.FIVE)
    (result["next_quote"],) = [
        x["close"] for x in data["bars"] if x["time"] * 1000 == decision
    ]
    (DIR / "eth_case.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    print(
        m["first_wick"], q["first_wick"], result["decision_local"], result["next_quote"]
    )


if __name__ == "__main__":
    run()
