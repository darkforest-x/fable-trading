"""Lower bound on rank displacements from archived, retired OKX instruments.

Only the universe used to rank previous-week turnover changes. No fills for
retired contracts, no presumption that missing or partial weeks traded zero.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import sys
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from pathlib import Path
from types import SimpleNamespace

from . import m1d_leave_one_out as j

g, e, w, o, r, h = j.g, j.e, j.w, j.o, j.r, j.h
ROOT = j.ROOT.parent / "exp-spike-m1d-retired-rank-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_retired_rank"
DAY = 86_400_000
ARMS = (*e.q.ARMS, "prior_partial", "held_partial")


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert (
        cfg["summary"] == o.sha(j.ROOT / "summary.json")
        and cfg["parent"] == j.ROOT.name
    )
    parent = j.config()
    for k in (
        "symbols",
        "risk",
        "fixed",
        "costs",
        "controls",
        "gate",
        "dates_utc_exclusive",
        "arms",
    ):
        assert parent[k] == cfg[k]
    return cfg


def stamp(t):
    return datetime.fromtimestamp(t / 1000, timezone.utc).date().isoformat()


def records():
    return w.feed.archived(g.ROOT, "okx60-accounts.json.gz")


def daily(body, symbol, month):
    """Sum only complete confirmed UTC days of exact minute vol_quote decimals."""
    import polars as pl

    with zipfile.ZipFile(body) as archive:
        files = [f for f in archive.namelist() if f.lower().endswith(".csv")]
        if len(files) != 1:
            raise ValueError("Unexpected CSV member count")
        fields = [
            "instrument_name",
            "open_time",
            "confirm",
            "vol_quote",
            "vol_ccy",
            "low",
            "high",
        ]
        with archive.open(files[0]) as f:
            data = pl.read_csv(
                f,
                columns=fields,
                infer_schema=False,
                n_threads=1,
                null_values=["None", "null", ""],
            )
    if data.is_empty():
        return {}, {"empty": 1}
    if data["instrument_name"].unique().to_list() != [symbol]:
        raise ValueError("Wrong instrument")
    if data["vol_quote"].null_count() == data.height:
        return {}, {"no_quote": data.height}
    t = pl.col("open_time")
    frame = data.filter(pl.col("confirm") == "1").with_columns(t.cast(pl.Int64))
    if frame.is_empty():
        return {}, {"unconfirmed": data.height}
    if (
        stamp(frame["open_time"].min() + 8 * 3600000)[:7] != month
        or stamp(frame["open_time"].max() + 8 * 3600000)[:7] != month
    ):
        raise ValueError("Wrong month")
    amount = pl.col("vol_quote")
    base = pl.col("vol_ccy").cast(pl.Float64)
    gross = amount.cast(pl.Float64)
    lower, upper = (pl.col(k).cast(pl.Float64) * base for k in ("low", "high"))
    ok = (
        (t % 60000 == 0)
        & (gross >= 0)
        & gross.is_finite()
        & (base >= 0)
        & (gross >= lower - 1e-7 - lower.abs() * 1e-10)
        & (gross <= upper + 1e-7 + upper.abs() * 1e-10)
        & (amount.str.contains(r"^[0-9]+(\.[0-9]{1,18})?$"))
    )
    groups = frame.group_by((t // DAY * DAY).alias("day")).agg(
        t.min().alias("start"),
        t.max().alias("last"),
        pl.len().alias("count"),
        t.n_unique().alias("distinct"),
        ok.fill_null(False).all().alias("valid"),
        amount.cast(pl.Decimal(38, 18)).sum().alias("quote"),
    )
    days = {
        int(day): [
            start,
            last + 60000,
            count == distinct and valid and last - start + 60000 == 60000 * count,
            str(total),
        ]
        for day, start, last, count, distinct, valid, total in groups.iter_rows()
    }
    return days, {
        "parts": len(days),
        "invalid": sum(not d[2] for d in days.values()),
        "unconfirmed": data.height - frame.height,
    }


def join(parts):
    """Monthly archives split at 16 UTC. Join adjacent pieces before testing days."""
    out = {}
    for day, items in parts.items():
        tick = day
        amount = Decimal(0)
        for left, right, valid, gross in sorted(items):
            if left != tick or not valid or right <= left:
                break
            tick = right
            amount += Decimal(gross)
        else:
            if tick == day + DAY:
                out[day] = str(amount)
    return out


def weekly(days, end):
    """Require exactly the preceding seven full UTC days, without the current Monday."""
    assert (
        datetime.fromtimestamp(end / 1000, timezone.utc).weekday() == 0
        and end % DAY == 0
    )
    dates = range(end - 7 * DAY, end, DAY)
    if not all(t in days for t in dates):
        return None
    with localcontext() as ctx:
        ctx.prec = 48
        return sum(Decimal(days[t]) for t in dates)


def calibrate():
    import requests

    cfg = config()
    chosen = set()
    checks = []
    for v in sorted(records()["events"].values(), key=lambda x: x["week"]):
        s, week = v["symbol"], v["week"]
        end = o.millis(week)
        month = stamp(end - 1)[:7]
        if (
            not (cfg["months"][0] <= month <= cfg["months"][1])
            or stamp(end - 7 * DAY)[:7] != month
        ):
            continue
        if s == "SOL-USDT-SWAP" and month.startswith("2024") and s not in chosen:
            chosen.add(s)
        elif s not in ("BTC-USDT-SWAP", "ETH-USDT-SWAP"):
            continue
        url = (
            cfg["source"]
            + "/"
            + month.replace("-", "")
            + "/"
            + s
            + "-candlesticks-"
            + month
            + ".zip"
        )
        for attempt in range(3):
            try:
                res = requests.get(url, timeout=25)
                res.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 2:
                    raise
        daily_values, stats = daily(io.BytesIO(res.content), s, month)
        with localcontext() as ctx:
            ctx.prec = 48
            actual = weekly(
                join({key: [part] for key, part in daily_values.items()}), end
            )
        checks.append(
            {
                "symbol": s,
                "week": week,
                "url": url,
                "original": v["amount"],
                "archived": str(actual),
                "equal": actual == Decimal(v["amount"]),
                "coverage": stats,
            }
        )
    return checks


def inventory(cfg):
    root = Path(cfg["archive"])
    assert (
        root.resolve(strict=True)
        == Path("/Volumes/Elements SE/MacData/zhangzc/fable-trading") / root
    )
    files = defaultdict(list)
    for row in map(json.loads, Path(cfg["inventory"]).read_text().splitlines()):
        path = Path(row["path"])
        if path.suffix != ".zip":
            continue
        symbol = path.parent.name
        month = path.stem[-7:]
        if cfg["months"][0] <= month <= cfg["months"][1]:
            assert path == Path("raw") / symbol / (
                symbol + "-candlesticks-" + month + ".zip"
            )
            files[symbol].append((month, root / path, row["bytes"]))
    assert set(files).isdisjoint(j.roster(cfg)) and len(files) == 142
    assert sum(map(len, files.values())) == 1935
    return files


def collect(item):
    import polars as pl

    symbol, manifest = item
    fragments = defaultdict(list)
    stats = {}
    for month, path, size in sorted(manifest):
        try:
            if path.stat().st_size != size:
                raise ValueError("Size differs from registered inventory")
            items, stats[month] = daily(path, symbol, month)
        except (
            OSError,
            ValueError,
            zipfile.BadZipFile,
            pl.exceptions.PolarsError,
        ) as exc:
            stats[month] = {"error": type(exc).__name__ + ": " + str(exc)[:115]}
            continue
        for day, part in items.items():
            fragments[day].append(part)
    with localcontext() as ctx:
        ctx.prec = 48
        days = join(fragments)
    return symbol, stats, days


def ingest():
    from concurrent.futures import ThreadPoolExecutor

    import polars

    cfg = config()
    refs = calibrate()
    if not refs or not all(x["equal"] or x["coverage"].get("no_quote") for x in refs):
        raise ValueError(("Missing or different reference weeks", refs))
    if len(refs) != 8 or sum(x["equal"] for x in refs) != 5:
        raise ValueError("No calibrated reference")
    policy = json.loads((ROOT / "coverage-lock.json").read_text())
    assert (
        min(x["week"] for x in refs if x["equal"]) == policy["first_eligible_ranking"]
    )
    files = inventory(cfg)
    weeks = sorted({x["week"] for x in records()["events"].values()})
    report = {week: {} for week in weeks}
    status = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for symbol, stats, days in pool.map(collect, sorted(files.items())):
            status[symbol] = {"months": stats, "complete_days": len(days)}
            for week in weeks:
                amount = weekly(days, o.millis(week))
                if amount is not None and week >= policy["first_eligible_ranking"]:
                    report[week][symbol] = str(amount)
    h.save(
        ROOT / "okx60-rank-input.json.gz",
        {
            "status": status,
            "totals": report,
            "references": refs,
            "polars": polars.__version__,
            "policy": o.sha(ROOT / "coverage-lock.json"),
        },
    )


def displaced(entry, others):
    """Rank changes only by verified outrankers at the same previous-week cutoff."""
    if entry["symbol"] in others:
        raise ValueError("Retired overlap with frozen universe")
    price = Decimal(entry["amount"])
    if not price.is_finite() or price < 0:
        raise ValueError("Unknown reference amount")
    above = []
    for symbol, value in sorted(others.items()):
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0:
            raise ValueError("Unknown competitor amount")
        if amount > price or (amount == price and symbol < entry["symbol"]):
            above.append(symbol)
    return entry["rank"] + len(above), above


def ranking():
    loc = ROOT / "okx60-rank-input.json.gz"
    if (ROOT / "summary.json").exists():
        return w.feed.archived(ROOT, loc.name)
    return json.loads(gzip.decompress(loc.read_bytes()))


def masks(paths, events, saved):
    raw = ranking()
    assert raw["policy"] == o.sha(ROOT / "coverage-lock.json")
    parent = records()
    assert parent["events"] == events and parent["subbars"] == paths
    assert set(raw["status"]).isdisjoint(j.roster(config()))
    assert set(raw["totals"]) == {v["week"] for v in events.values()}
    tags = {}
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(
        [
            "week",
            "symbol",
            "amount",
            "rank60",
            "complete_extra",
            "rank_lower_bound",
            "outrankers",
            "prior20",
            "held20",
            "certainly_displaced",
            "event",
        ]
    )
    for key, v in sorted(events.items(), key=lambda x: x[1]["t"]):
        original = [k for k in e.q.ARMS if k in saved[key]]
        assert original == [k for k in e.q.ARMS if k in parent["record"]["gates"][key]]
        if not original:
            tags[key] = []
            continue
        assert original[0] == "prior20" and v["rank"] <= 20
        values = raw["totals"][v["week"]]
        rank, extra = displaced(v, values)
        tags[key] = original + (
            [k[:-2] + "_partial" for k in original] if rank <= 20 else []
        )
        writer.writerow(
            [
                v["week"],
                v["symbol"],
                v["amount"],
                v["rank"],
                len(values),
                rank,
                " ".join(extra),
                1,
                int("held20" in original),
                int(rank > 20),
                key,
            ]
        )
    target = ROOT / "okx60-displacements.csv"
    body = text.getvalue().encode("utf-8-sig")
    if target.exists():
        assert target.read_bytes() == body
    else:
        target.write_bytes(body)
    return parent["record"]["version"], tags, paths


def settle(payload):
    def export(records, groups, results, tag, info, family):
        for name in ARMS[2:]:
            r.scoped(w.export, ROOT=ROOT)(records, groups, results, name, info, family)

    proxy = SimpleNamespace(**dict(vars(w), export=export))
    r.scoped(
        e.settle,
        ROOT=ROOT,
        config=config,
        masks=masks,
        w=proxy,
        ARMS=ARMS,
        __file__=__file__,
    )(payload)


def pay(cache):
    r.scoped(e.z.pay, MODULE=MODULE)(cache)


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        if not (ROOT / "okx60-rank-input.json.gz").exists():
            ingest()
        pay(w.feed.fetch_slices(j.pairs(), w.d.audit.base.History()))
