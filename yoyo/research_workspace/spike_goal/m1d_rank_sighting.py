"""Bounded M1-D observation on public, confirmed OKX bars. No orders or P&L."""

from __future__ import annotations

import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import m1d_early_touch as e
from . import m1d_first_seen as f

o, h, w, r = e.o, e.h, e.w, e.r
ROOT = e.ROOT.parent / "exp-spike-m1d-rank-sighting-okx60-20261223-v1"
SIGNAL = ROOT / "first-seen.json"


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["summary"] == o.sha(e.ROOT / "summary.json")
    assert cfg["symbols"] == w.feed.config()["symbols"]
    assert cfg["arms"] == list(e.q.ARMS)
    cut = f.ms(cfg["observed_close_utc"])
    assert cut % o.QUARTER == 0 and f.ms(cfg["registered"]) < cut
    return cfg, cut


def ranks(client, symbols, week):
    """Use the seven confirmed UTC quote amounts strictly before this NY week."""
    end = o.millis(week)
    start = end - 7 * w.DAY
    assert end <= f.now()

    def load(s):
        bars = w.feed.history(client, s, "1Dutc", start, end)
        assert [int(b[0]) for b in bars] == list(range(start, end, w.DAY))
        return s, {int(b[0]): b[7] for b in bars}

    with ThreadPoolExecutor(4) as pool:
        raw = dict(pool.map(load, symbols))
    return raw, w.ranked(raw, week)


def labels(item, book, rank):
    """Evaluate at the first M15 close, with no access to the delayed quote."""
    if item["reason"]:
        return []
    row = item["review"]
    sym = row["symbol"]
    path = e.a.subbars(row["t"], book[sym, "5m"][0], item["features"])
    item.update(rank=rank[sym], subbars=path)
    if not item["passes"] or not 1 <= rank[sym][0] <= 20:
        return []
    assert max(path[:3]) >= path[6] > path[5]
    held = e.a.held(path[0], path[1], path[4], path[5], path[6])
    return ["prior20"] + (["held20"] if held else [])


def observe(exe, desk, book, week, clock, minimum):
    # Mirror both original Swift universes. BTC contextualizes both, but is tradable once.
    cfg = w.feed.config()
    panels = {}
    for name, keys in (("old", cfg["old"]), ("other", [w.d.REFERENCE, *cfg["other"]])):
        panel = f.observe(exe, desk, book, keys, week, clock, minimum)
        panel["new"] = [v for v in panel["new"] if v["review"]["symbol"] in cfg[name]]
        panels[name] = panel
    return panels


def once(cfg, cut, code):
    start = f.now()
    assert start < cut
    build, desk, paper = o.load_adapter()
    native = r.config()[1]["native"]
    symbols = cfg["symbols"]
    client = f.audit.base.History()
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(7) as pool:
        week = desk.week_window(cut)
        future = pool.submit(f.warm, client, pool, symbols, desk, cut)
        volumes = pool.submit(ranks, client, symbols, week["week"])
        folder = Path(tmp)
        bridge = folder / "main.swift"
        bridge.write_text(h.signal.source())
        assert o.sha(bridge) == native["bridge"]
        exe = h.signal.radar.compile_native(
            build, folder, depth=True, bridge=bridge, transform=h.signal.mirror
        )
        assert o.sha(folder / "Source.swift") == native["generated"]
        book, window, until = future.result()
        assert window == week
        raw, rank = volumes.result()
        assert set(rank) == set(symbols)
        print(
            "Prepared", len(book), "closed series, ranks", len(rank), until, flush=True
        )
        if until < cut - o.FIVE:
            f.wait_until(cut - o.FIVE + 1200)
            f.append(book, pool, client, symbols, until, cut - o.FIVE)
        if f.now() >= cut:
            raise ValueError("Pre-close window elapsed")
        pre = observe(exe, desk, book, week, cut - o.QUARTER, paper.MIN_STOP_FRACTION)
        prepared = f.now()
        assert prepared < cut
        f.write_once(
            ROOT / "before.json",
            {
                "code": code,
                "prepared": prepared,
                "cut": cut,
                "week": week["week"],
                "rank": rank,
                "daily": raw,
                "prefix": {k: v["prefixes"][-1] for k, v in pre.items()},
            },
        )
        print("Waiting for the registered close", cut, flush=True)
        f.wait_until(cut + 1200)
        times = f.append(book, pool, client, symbols, cut - o.FIVE, cut)
        result = observe(exe, desk, book, week, cut, paper.MIN_STOP_FRACTION)
        entries = []
        for k, v in result.items():
            assert v["truncated"] == pre[k]["prefixes"][-1]
            for item in v["new"]:
                assert item["review"]["t"] == cut
                item["arms"] = labels(item, book, rank)
                if item["arms"]:
                    entries.append(item["review"])
        captured = f.now()
        for t0, t1 in times.values():
            f.validate_clock(cut, t0, t1, captured, cut + paper.FRESH_MS)
        f.write_once(
            SIGNAL,
            {
                "panels": result,
                "requested_close": cut,
                "reads": times,
                "code": code,
                "observed": captured,
                "started": start,
                "native": native,
                "training_eligible": False,
                "production_eligible": False,
            },
        )
        committed = f.now()
        assert captured <= committed < cut + o.FIVE
        print("Recorded", len(entries), "eligible events", committed, flush=True)
        quotes = []
        for row in entries:
            f.wait_until(cut + o.FIVE + 1200)
            sym, x, t0, t1 = f.closed_update(client, row["symbol"], cut, cut + o.FIVE)
            f.validate_clock(cut + o.FIVE, t0, t1, f.now(), cut + paper.FRESH_MS)
            quotes.append(
                {
                    "symbol": sym,
                    "started": t0,
                    "received": t1,
                    "price": float(x[0, 4]),
                    "event": row["event"],
                }
            )
        return {
            "status": "observed",
            "markets": len(times),
            "decisions": sum(v["decisions"] for v in result.values()),
            "committed": committed,
            "new": sum(len(v["new"]) for v in result.values()),
            "eligible": len(entries),
            "quotes": quotes,
        }


def run():
    cfg, cut = config()
    out = ROOT / "summary.json"
    if f.now() >= cut or any(
        (ROOT / name).exists()
        for name in ("before.json", "first-seen.json", "summary.json", "started.json")
    ):
        raise ValueError("This recorded cut cannot be repeated")
    code = subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip()
    f.write_once(
        ROOT / "started.json",
        {"code": code, "time": f.now(), "config": o.sha(ROOT / "config.json")},
    )
    info = {"status": "missing_observation"}
    try:
        info = once(cfg, cut, code)
    except Exception as ex:
        info["error"] = type(ex).__name__
        raise
    finally:
        info.update(
            code=code,
            finished=f.now(),
            close=cut,
            orders=0,
            forward_adjudications=0,
            training_eligible=False,
            production_eligible=False,
            sources={
                p.name: o.sha(p)
                for p in map(Path, (__file__, f.__file__, w.__file__, e.a.__file__))
            },
            files={p.name: o.sha(p) for p in sorted(ROOT.glob("*.json")) if p != out},
        )
        f.write_once(out, info)


if __name__ == "__main__":
    run()
