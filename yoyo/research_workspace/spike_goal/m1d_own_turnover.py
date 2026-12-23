"""Test the direction of each swap's own turnover before an M1-D rejection.

The two exact USDT amounts are consecutive completed UTC weeks. The
numerical screen never receives a ranking, a trade price or a future outcome.
Reuse the original NautilusTrader fills and independently allocate both draws.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from . import m1d_relative_btc as ref

s = ref.parent
e, w, r, o, v = s.e, s.w, s.r, s.o, s.v
ROOT = ref.ROOT.parent / "exp-spike-m1d-own-turnover-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_own_turnover"
CANDIDATES = ("rising", "falling")
LABELS = (*e.q.ARMS, "unranked", *CANDIDATES)
SOURCES = (
    (e.u.POOLED, "okx60-ranks.json.gz"),
    (e.q.ROOT, "okx60-ranks.json.gz"),
    (w.ROOT, "okx60-prior-ranks.json.gz"),
)
FILE = "okx60-closed-weeks.json.gz"


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    prior = ref.config()
    assert cfg["parent"] == ref.ROOT.name and cfg["summary"] == o.sha(
        ref.ROOT / "summary.json"
    )
    for k in (
        "fixed",
        "controls",
        "gate",
        "dates_utc_exclusive",
        "risk",
        "costs",
        "validation",
    ):
        assert cfg[k] == prior[k]
    assert tuple(cfg["arms"]) == LABELS and tuple(cfg["paths"]) == CANDIDATES
    return cfg


def past():
    weeks = {}
    proof = {}
    for loc, name in SOURCES:
        archive = w.feed.archived(loc, name)
        proof[str((loc / name).relative_to(ROOT.parent))] = o.sha(loc / name)
        for key, items in archive["weekly"].items():
            assert weeks.setdefault(key, items) == items
    keys = sorted(weeks)
    assert len(keys) == 237
    assert all(
        o.millis(k) == o.millis(keys[0]) + 7 * w.DAY * i for i, k in enumerate(keys)
    )
    return weeks, proof


def pair(info, weeks):
    """Use [Mon-14d,Mon-7d) and [Mon-7d,Mon), where Mon <= signal time in UTC."""
    symbol, week = info["symbol"], info["week"]
    end = o.millis(week)
    assert (
        end <= info["t"] < end + 8 * w.DAY and date.fromisoformat(week).weekday() == 0
    )
    previous = (date.fromisoformat(week) - timedelta(days=7)).isoformat()
    earlier = weeks[previous].get(symbol, [0, None])[1]
    latest = weeks[week].get(symbol, [0, None])[1]
    assert info["amount"] == latest
    sign = None
    if earlier is not None and latest is not None:
        left, right = Decimal(earlier), Decimal(latest)
        if not all(x.is_finite() and x >= 0 for x in (left, right)):
            raise ValueError("Invalid turnover")
        sign = int(right > left) - int(right < left)
    return {"previous": earlier, "latest": latest, "end": end, "sign": sign}


def rule(high, close, edge, sign, direction):
    """H1 box upper, last closed M15 high/close, sign of completed weekly change."""
    return (high >= edge) & (close < edge) & (sign == direction)


def masks(paths, events, saved):
    old = w.feed.archived(ref.ROOT, "okx60-accounts.json.gz")
    assert paths == old["subbars"] and events == old["events"]
    weeks, proof = past()
    data = {k: pair(v, weeks) for k, v in events.items()}
    values = [[max(p[:3]), p[5], p[6], data[k]["sign"] or 0] for k, p in paths.items()]
    script = """
import json,sys,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_own_turnover import rule
x=np.asarray(json.load(sys.stdin),dtype=float)
factory=vbt.IndicatorFactory(input_names=['high','close','edge','sign'],param_names=['direction'],output_names=['ok'])
out=factory.from_apply_func(rule).run(*x.T,direction=[1,-1]).ok
print(json.dumps([vbt.__version__,out.to_numpy().tolist()]))
"""
    version, passed = json.loads(
        subprocess.check_output(
            [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(values).encode(),
        )
    )
    assert len(passed) == len(paths) == len(data)
    tags = {}
    for k, row, bits in zip(paths, values, passed):
        assert [bool(rule(*row, d)) for d in (1, -1)] == bits
        tags[k] = [label for label in e.q.ARMS if label in saved[k]]
        hi, cl, edge, sign = row
        eligible = hi >= edge > cl
        assert eligible == ("unranked" in old["record"]["gates"][k])
        if eligible:
            tags[k].append("unranked")
        assert sum(bits) == int(eligible and sign != 0)
        tags[k].extend(label for label, ok in zip(CANDIDATES, bits) if ok)
    e.h.save(ROOT / FILE, {"proof": proof, "features": data})
    return version, tags, paths


def export(records, groups, results, tag, info, family):
    details = json.loads(gzip.decompress((ROOT / FILE).read_bytes()))["features"]
    with TemporaryDirectory() as folder:
        temp = Path(folder)
        for label in ("unranked", *CANDIDATES):
            r.scoped(w.export, ROOT=temp)(records, groups, results, label, info, family)
            name = f"okx60-{label}.csv"
            with (temp / name).open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            rows[0].extend(["preceding_week_usdt", "prior_change_sign"])
            for row in rows[1:]:
                item = details[row[30]]
                assert row[32] == item["latest"]
                row.extend([item["previous"], item["sign"]])
            buf = io.StringIO()
            csv.writer(buf).writerows(rows)
            dst = ROOT / name
            payload = buf.getvalue().encode("utf-8-sig")
            if dst.exists():
                assert dst.read_bytes() == payload
            else:
                dst.write_bytes(payload)


def stages(frames, gating):
    run = r.scoped(
        v.stages,
        LABELS=LABELS,
        CANDIDATES=CANDIDATES,
        choose=r.scoped(v.choose, CANDIDATES=CANDIDATES),
        ROOT=ROOT,
        __file__=__file__,
    )
    result = run(frames, gating)
    original = w.feed.archived(ref.ROOT, "okx60-accounts.json.gz")["record"]
    for n, row in result[1]["accounts"].items():
        assert row["unranked"] == original["accounts"][n]["unranked"]
    return result


def settle(payload):
    proxy = SimpleNamespace(**dict(vars(w), evaluate=stages, export=export))
    r.scoped(
        e.settle,
        ROOT=ROOT,
        config=config,
        masks=masks,
        w=proxy,
        ARMS=LABELS,
        __file__=__file__,
    )(payload)


pay = r.scoped(s.pay, MODULE=MODULE)


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(w.feed.fetch_slices(s.pairs(), w.d.audit.base.History()))
