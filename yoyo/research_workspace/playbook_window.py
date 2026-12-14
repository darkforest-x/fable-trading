"""Blind OKX5 NY weeks: offline Neon clock, Spike V3 and staged chart review.

Run from the repository root. The sampler uses only dates and bar coverage.
The live scanner sees one confirmed prefix at a time. The judge receives
masked data only, until every weekly decision log has been sealed.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import io
import json
import random
import secrets
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from tools import blind_replay as sandbox
from yoyo.research_workspace import playbook_blind as pb
from yoyo.research_workspace import playbook_judge as judge

DAY, Q = pb.DAY, 900_000
CORE = Path("yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core")
WORK = Path(__file__).parent
BRIDGE = WORK / "playbook_native/main.swift"
ASSETS = "ABCDEF"


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(dst):
    """Compile the checked-out native detector, omitting unrelated desktop UI."""

    def source(name):
        return (CORE / (name + ".swift")).read_text()

    code = "import Foundation\nimport SwiftUI\n"
    for name, kind, types in [
        ("MonitorModels", "enum", ["CandlePeriod"]),
        ("MonitorModels", "struct", ["Candle", "MonthFirstWeekRange"]),
        ("PlaybookModelEngine", "enum", ["PlaybookModelKind", "PlaybookLiveStage"]),
        ("IndicatorSettings", "struct", ["CloudV19Settings", "PlaybookV3Settings"]),
        ("IndicatorSettings", "enum", ["CloudPlanTimeframe", "V19MarkerBoundary"]),
    ]:
        body = source(name)
        for typ in types:
            i = body.index(kind + " " + typ + ":")
            code += body[i : body.index("\n}", i) + 2] + "\n"
    v = source("SpikeCloudV19Engine")
    code += (
        v[: v.index("    static func compute(")]
        + v[v.index("    private static let step4H:") :]
        + "\n"
    )
    code += source("PlaybookModelV3Engine")
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "Source.swift").write_text(code)
    subprocess.run(
        [
            "swiftc",
            "-O",
            str(dst / "Source.swift"),
            str(BRIDGE),
            "-o",
            str(dst / "observe"),
        ],
        check=True,
    )


def blocks(dates, excluded):
    """All consecutive 10-week windows. Avoid gaps and DST week length changes."""
    dates = set(dates) - set(excluded)
    return sorted(
        a for a in dates if all(a + dt.timedelta(weeks=j) in dates for j in range(10))
    )


def sample(base):
    if (base / "private.json").exists():
        raise ValueError("Already sampled")
    cfg = pb.read(base / "protocol.json")
    excluded = {dt.date.fromisoformat(s) for s in cfg["excluded"]}
    good = []
    day = dt.date.fromisoformat(cfg["first"])
    while day <= dt.date.fromisoformat(cfg["last"]):
        a = sandbox._ny_monday_start_ms(day.year, day.month, day.day)
        if sandbox._ny_week_end_ms(a) - a == 7 * DAY and day not in excluded:
            good.append(day)
        day += dt.timedelta(weeks=1)
    for sym in pb.POOL:
        db = sandbox.DEFAULT_RUNTIME_DIR / (sym + "-USDT-SWAP.sqlite3")
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
            for day in good.copy():
                a = sandbox._ny_monday_start_ms(day.year, day.month, day.day)
                (n,) = c.execute(
                    "SELECT count(distinct t) FROM candles WHERE period='5m' "
                    "AND t>=? AND t<? AND t%300000=0",
                    (a - 5 * DAY, a + 7 * DAY),
                ).fetchone()
                if n != 3456:
                    good.remove(day)
    pool = blocks(good, excluded)
    idx = secrets.randbelow(len(pool))
    dates = [str(pool[idx] + dt.timedelta(weeks=j)) for j in range(10)]
    keys = [secrets.randbits(64) for _ in dates]
    write(base / "private.json", {"dates": dates, "seeds": keys, "idx": idx})
    paths = [
        Path("tools/blind_replay.py"),
        Path("docs/playbook/data.js"),
        BRIDGE,
        *WORK.glob("playbook*.py"),
        base / "protocol.json",
        base / "build/Source.swift",
    ]
    write(
        base / "draw.json",
        {
            "pool": list(map(str, pool)),
            "size": len(pool),
            "commitment": sha(base / "private.json"),
            "versions": {str(f): sha(f) for f in sorted(paths)},
        },
    )
    print(
        "eligible consecutive blocks",
        len(pool),
        "sealed",
        sha(base / "private.json")[:16],
    )


def prepare(base):
    check(base)
    private = pb.read(base / "private.json")
    for i, (date, seed) in enumerate(zip(private["dates"], private["seeds"]), 1):
        root = base / f"week{i:02d}"
        if (root / "inputs.json").exists():
            continue
        root.mkdir(exist_ok=True)
        s = root / "session"
        if not (s / "state.json").exists():
            subprocess.run(
                [
                    sys.executable,
                    "tools/blind_replay.py",
                    "--session-dir",
                    str(s),
                    "init",
                    "--week-start",
                    date,
                    "--seed",
                    str(seed),
                    "--symbols",
                    ",".join(x + "-USDT-SWAP" for x in pb.POOL),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        with pb.market(root) as db:
            coverage = db.execute(
                "SELECT asset,count(distinct t),min(t),max(t) FROM bars "
                "WHERE period='5m' GROUP BY asset"
            ).fetchall()
        if len(coverage) != 6 or any(
            x[1:] != (3456, -5 * DAY, 7 * DAY - pb.STEP) for x in coverage
        ):
            raise ValueError("Missing candle data")
        names = pb.POOL.copy()
        random.Random(seed).shuffle(names)
        write(
            root / "inputs.json",
            {
                "benchmark": "ASSET_" + ASSETS[names.index("BTC")],
                "commitment": sha(s / "secret_map.json"),
                "coverage": coverage,
                "market": sha(s / "market.sqlite3"),
            },
        )
        shutil.copyfile(base / "protocol.json", root / "protocol.json")
    print("10 masked weeks complete")


def check(base):
    draw = pb.read(base / "draw.json")
    if sha(base / "private.json") != draw["commitment"] or any(
        sha(Path(k)) != v for k, v in draw["versions"].items()
    ):
        raise ValueError("Frozen input changed")


def add(series, bar, length):
    bar["end"] = bar["t"] + length
    for span in (20, 50):
        old = series[-1][span] if series else bar["c"]
        bar[span] = old + 2 / (span + 1) * (bar["c"] - old)
    total = sum(v["v"] for v in series[-20:])
    bar["rv"] = bar["v"] * 20 / total if total else 0
    series.append(bar)


class Feed:
    def __init__(self, db, x, offset):
        self.x, self.db, self.offset = x, db, offset
        self.a = "ASSET_" + x
        self.book = {}
        bars = sandbox._load_asset_5m(db, self.a, DAY)
        self.levels = sandbox.compute_monday_levels(bars, DAY, DAY)
        for period in ("15m", "1H", "4H"):
            warm = sandbox._load_asset_warmup(db, self.a, period, DAY)
            series = self.book[period] = []
            for u in sandbox.aggregate_causal_bars(bars, period, DAY, offset, warm):
                if u["confirmed"]:
                    add(series, u, sandbox.PERIOD_MS[period])
        self.last = DAY

    def advance(self, t):
        if t != self.last + Q:
            raise ValueError("Clock discontinuity")
        for period, series in self.book.items():
            length = sandbox.PERIOD_MS[period]
            if (t + self.offset) % length:
                continue
            rows = self.db.execute(
                "SELECT t,o,h,l,c,v FROM bars WHERE asset=? AND period='5m' "
                "AND t>=? AND t<? ORDER BY t",
                (self.a, t - length, t),
            ).fetchall()
            if len(rows) != length // pb.STEP:
                raise ValueError("Incomplete prefix")
            bar = sandbox.aggregate_causal_bars(rows, period, t, self.offset)[0]
            if (
                not bar["confirmed"]
                or bar["t"] + length != t
                or series[-1]["end"] != bar["t"]
            ):
                raise ValueError("Unclosed or noncontiguous bar")
            add(series, bar, length)
        self.last = t

    @property
    def series(self):
        return self.book["4H"], self.book["1H"], self.book["15m"]


def payload(feeds, t, start, btc):
    """No real date, identity or price is required for the all-major native pool."""
    book = {}
    aliases = iter(pb.POOL[1:])
    for x, f in feeds.items():
        a = {"low": f.levels["low"], "high": f.levels["high"], "name": x, "scale": 1.0}
        for k, rows in zip("fhq", f.series):
            src = rows if t == DAY + Q else rows[-1:] if rows[-1]["end"] == t else []
            a[k] = [
                {
                    "time": start + u["t"] // 1000,
                    "open": u["o"],
                    "high": u["h"],
                    "low": u["l"],
                    "close": u["c"],
                    "volume": u["v"],
                    "confirmed": True,
                    "first_week": False,
                }
                for u in src
            ]
        book[("BTC" if x == btc else next(aliases)) + "-USDT-SWAP"] = a
    return {"book": book, "start": start, "cut": start + t // 1000, "week": "masked"}


def chart(feed, file, alert):
    """Three compact price panels and volume at the exact decision cutoff."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (780, 390), "#101923")
    draw = ImageDraw.Draw(image)
    for panel, rows in enumerate(feed.series):
        rows = rows[-100:]
        top = panel * 130
        low, high = min(u["l"] for u in rows), max(u["h"] for u in rows)

        def y(v, top=top, low=low, high=high):
            return top + 99 - 84 * (v - low) / max(high - low, 1e-9)

        for i, u in enumerate(rows):
            x = 7 * i + 5
            shade = "#1d524b" if u[20] > u[50] else "#542733"
            a, b = sorted([max(top + 14, min(top + 100, y(u[k]))) for k in [20, 50]])
            draw.rectangle((x - 3, a, x + 3, b), fill=shade)
        peak = max(1, max(v["v"] for v in rows))
        for i, u in enumerate(rows):
            x = 7 * i + 5
            col = "#3ce0bc" if u["c"] > u["o"] else "#ec8392"
            draw.line((x, y(u["h"]), x, y(u["l"])), fill=col)
            a, b = sorted([y(u["o"]), y(u["c"])])
            draw.rectangle((x - 2, a, x + 2, b), fill=col)
            draw.rectangle(
                (x - 2, 127 + top - 22 * u["v"] / peak, x + 2, 127 + top), fill=col
            )
        native = alert.get("native", alert.get("evidence", {}).get("origin", {}))
        for name in ("line", "support"):
            if name not in native:
                continue
            a, b, c, d = native[name]
            last = None
            for j, row in enumerate(rows):
                time = row["t"] / 60000
                v = b + (d - b) * (time - a) / (c - a)
                point = (7 * j + 5, y(v)) if low <= v <= high and time >= a else None
                if point and last:
                    draw.line(
                        (last, point),
                        fill="#ffca54" if name == "line" else "#29ceee",
                        width=2,
                    )
                last = point
        for k, color in [("level", "#ffe5a0"), ("msb", "#9baffe"), ("stop", "#ff975f")]:
            v = alert.get(k, 0)
            if low <= v <= high:
                draw.line((0, y(v), 706, y(v)), fill=color)
        draw.text(
            (4, top),
            f"{feed.x} {['4H', '1H', '15m'][panel]}   H {high:.3f}   L {low:.3f}   EMA {u[20]:.3f} / {u[50]:.3f}   vol {u['rv']:.2f}x",
        )
        draw.text((708, y(u["c"]) - 5), f"{u['c']:.4f}")
    image.save(file)


def review(root, seq, alert, feed, feeds, benchmark, t):
    """Stop the clock at each candidate. Only accept a current, documented plan."""
    ticket = f"{root.name}-{seq:03d}"
    file = root / (ticket + ".png")
    if not file.exists():
        chart(feed, file, alert)
    _h4, _h, q = feed.series
    m = feed.levels

    def fmt(v):
        return round(v, 5)

    msg = {
        "id": ticket,
        "at": sandbox.fmt_rel_ny(t),
        "coin": feed.x,
        "signal": alert,
        "monday": [fmt(m[k]) for k in ["l1618", "low", "mid", "high", "u1618"]],
        "last": [fmt(q[-1][k]) for k in "ohlc"],
        "btc": benchmark,
    }
    if alert["model"].startswith("M4"):
        msg["peers"] = {
            a: [
                round(100 * (f.series[1][-1]["c"] / f.series[1][-25]["c"] - 1), 2),
                f.series[1][-1]["c"] > max(f.series[1][-1][20], f.series[1][-1][50]),
            ]
            for a, f in feeds.items()
        }
    write(root / (ticket + ".prompt"), msg)
    print(json.dumps(msg, ensure_ascii=False), flush=True)
    answer = root / (ticket + ".json")
    while not answer.exists():
        import time

        time.sleep(0.2)
    reply = pb.read(answer)
    if reply.get("class") not in {"invalid", "wait", "observation", "standard", "veto"}:
        raise ValueError("Invalid classification")
    if not reply.get("reason") or reply["id"] != ticket:
        raise ValueError("Review reason or id missing")
    judge.validate(alert, reply, q[-1]["c"])
    args = []
    if reply["class"] == "veto" and "shadow" not in reply:
        raise ValueError("A discretionary veto needs its predeclared plan")
    if (reply["class"] == "standard") != ("plan" in reply):
        raise ValueError("Missing decision plan")
    if "plan" in reply:
        if t >= 7 * DAY or reply["class"] != "standard":
            raise ValueError("Nonstandard plan")
        args = [
            feed.x,
            "long" if alert["side"] > 0 else "short",
            alert["model"],
            *reply["plan"],
        ]
    with contextlib.redirect_stdout(io.StringIO()):
        pb.record(root, ticket + " " + reply["class"] + " " + reply["reason"], *args)
    return bool(args) or reply["class"] in ("observation", "veto", "invalid")


def run_week(root):

    session = root / "session"
    inp = pb.read(root / "inputs.json")
    if sha(session / "market.sqlite3") != inp["market"]:
        raise ValueError("Source changed")
    btc = inp["benchmark"][-1]
    state = sandbox._load_state(session)
    if state["current_rel_ms"] != DAY:
        raise ValueError("Use only an unstarted week")
    db = pb.market(root)
    offset = state["base_utc_offset_ms"]
    start = 1704067200 + offset // 1000
    feeds = {x: Feed(db, x, offset) for x in ASSETS}
    active = {x: judge.NativeMonitor(f.levels) for x, f in feeds.items() if x != btc}
    first = {x: f.levels for x, f in feeds.items()}
    if not pb.read(root / "protocol.json").get("native_first"):
        raise ValueError("Use the registered generator commit for legacy runs")
    with contextlib.redirect_stdout(io.StringIO()):
        pb.record(root, "Monday lock " + json.dumps(first, sort_keys=True))
    seq = 0
    exe = (root.parent / "build/observe").resolve()
    with (
        subprocess.Popen(
            [str(exe)],
            cwd=session,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc,
        (root / "ticks.jsonl").open("x") as log,
    ):
        for t in range(DAY + Q, 7 * DAY + 1, Q):
            for feed in feeds.values():
                feed.advance(t)
            print(
                json.dumps(payload(feeds, t, start, btc)), file=proc.stdin, flush=True
            )
            native = json.loads(proc.stdout.readline())
            tracked = []
            for x, tracker in active.items():
                rows = feeds[x].series
                alerts = tracker.step(
                    *rows, feeds[btc].series[1], [a for a in native if a["x"] == x]
                )
                tracked.extend(dict(v, x=x) for v in alerts)
            reviews = judge.tickets(native, tracked)
            judge.coverage(native, reviews)
            for a in reviews:
                x = a["x"]
                a["evidence"] = judge.evidence(a, active[x], feeds[x])
            log.write(
                json.dumps(
                    {
                        "t": t,
                        "native": native,
                        "events": tracked,
                        "reviews": [
                            {k: a[k] for k in ("x", "key", "model", "follow")}
                            for a in reviews
                        ],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            for a in reviews:
                x = a["x"]
                log.flush()
                state["current_rel_ms"] = t
                sandbox._save_state(session, state)
                seq += 1
                if review(root, seq, a, feeds[x], feeds, btc, t):
                    active[x].accepted(a["key"])
        proc.stdin.close()
        if proc.wait() != 0:
            raise ValueError("Monitor failed")
    db.close()
    state.update(current_rel_ms=7 * DAY, finished=True)
    sandbox._save_state(session, state)
    with contextlib.redirect_stdout(io.StringIO()):
        pb.record(root, "Sealed 576 closes; no retrospective fills")
    pb.ledger(root, state)
    files = ["decisions.jsonl", "ticks.jsonl", "inputs.json", "protocol.json"]
    files.extend(p.name for p in root.glob("week*.*"))
    write(root / "seal.json", {f: sha(root / f) for f in files})
    print(root.name, "sealed", seq, flush=True)


def run(base):
    check(base)
    for i in range(1, 11):
        root = base / f"week{i:02d}"
        if not (root / "seal.json").exists():
            run_week(root)
    print("ALL SEALED", flush=True)


if __name__ == "__main__":
    {"sample": sample, "prepare": prepare, "run": run, "build": build}[sys.argv[1]](
        Path(sys.argv[2])
    )
