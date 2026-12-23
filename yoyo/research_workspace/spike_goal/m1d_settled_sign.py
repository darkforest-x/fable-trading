"""Test one unranked M1-D short filter using only prior settled OKX funding.

Reuse the nine paid books and original matched clocks, including delayed
funding timestamps. Never select the payment at or after confirmation.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import subprocess
import sys
from bisect import bisect_left
from math import isfinite
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from . import m1d_m5_paths as v

e, w, r, o = v.e, v.w, v.r, v.o
ROOT = v.ROOT.parent / "exp-spike-m1d-settled-sign-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_settled_sign"
CANDIDATES = ("positive",)
LABELS = (*e.q.ARMS, "unranked", *CANDIDATES)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    parent = v.config()
    assert cfg["parent"] == v.ROOT.name and cfg["summary"] == o.sha(
        v.ROOT / "summary.json"
    )
    for key in ("risk", "fixed", "costs", "gate", "controls", "dates_utc_exclusive"):
        assert cfg[key] == parent[key]
    assert tuple(cfg["arms"]) == LABELS
    return cfg


def pairs():
    return {
        **{"early_" + k: p for k, p in e.u.earlier().items()},
        **e.q.earlier(),
        **e.a.existing(),
    }


def previous(series, when):
    """Use actual print timestamp and realized rate on (-infinity, first M15 decision)."""
    paid = series.get("prints", series["ticks"])
    times = [t for t, _ in paid]
    if not times or any(times[i - 1] >= times[i] for i in range(1, len(times))):
        raise ValueError("Funding times must be strictly increasing")
    i = bisect_left(times, when)
    if i == 0:
        return None
    t, rate = paid[i - 1]
    if not isfinite(rate) or t >= when:
        raise ValueError("Invalid realized funding")
    return [t, rate]


def inputs(groups):
    data = {}
    for pair in groups.values():
        for _, (rows, _), rates, _ in pair:
            for row in rows:
                if not r.accepts(row):
                    continue
                key, symbol, t = row["event"], row["symbol"], row["t"]
                assert key not in data and row["entry_time"] == t + o.FIVE
                series = rates[symbol]
                paid = previous(series, t)
                ticks = series.get("prints", series["ticks"])
                assert ticks[-1][0] >= t
                data[key] = {
                    "symbol": symbol,
                    "t": t,
                    "prior": paid,
                    "equal_time_excluded": any(z == t for z, _ in ticks),
                    "clock": "prints" if "prints" in series else "ticks",
                }
    return data


def signs(high, close, edge, rate):
    """M15 high and close, H1 upper edge, most recent funding already settled beforehand."""
    return (high >= edge) & (close < edge) & (rate > 0)


def masks(paths, events, saved):
    source = w.feed.archived(v.ROOT, "okx60-accounts.json.gz")
    assert source["events"] == events and source["subbars"] == paths
    data = inputs(pairs())
    assert paths.keys() == data.keys() == saved.keys()
    values = []
    for key, p in paths.items():
        info = data[key]
        assert (info["symbol"], info["t"]) == (events[key]["symbol"], events[key]["t"])
        if info["prior"] is None:
            raise ValueError(("Missing prior print", key))
        values.append([max(p[:3]), p[5], p[6], info["prior"][1]])
    script = """
import sys,json,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_settled_sign import signs
x=np.asarray(json.load(sys.stdin),dtype=float)
f=vbt.IndicatorFactory(input_names=['hi','cl','edge','rate'],output_names=['ok'])
print(json.dumps([vbt.__version__,f.from_apply_func(signs).run(*x.T).ok.to_numpy().reshape(-1).tolist()]))
"""
    version, bits = json.loads(
        subprocess.check_output(
            [str(e.Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(values).encode(),
        )
    )
    assert bits == [signs(*x) for x in values]
    tags = {}
    for key, (high, close, edge, _), passed in zip(paths, values, bits):
        flags = [k for k in e.q.ARMS if k in saved[key]]
        eligible = high >= edge > close
        assert ("prior20" in flags) == (eligible and 1 <= events[key]["rank"] <= 20)
        if eligible:
            flags.append("unranked")
        if passed:
            assert eligible
            flags.append("positive")
        tags[key] = flags
    e.h.save(ROOT / "okx60-prints.json.gz", data)
    return version, tags, paths


def export(records, groups, results, tag, info, family):
    audit = json.loads(gzip.decompress((ROOT / "okx60-prints.json.gz").read_bytes()))
    with TemporaryDirectory() as folder:
        tmp = e.Path(folder)
        for label in ("unranked", "positive"):
            r.scoped(w.export, ROOT=tmp)(records, groups, results, label, info, family)
            name = f"okx60-{label}.csv"
            with (tmp / name).open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            rows[0].extend(["prior_payment_utc_ms", "realized_rate"])
            for row in rows[1:]:
                row.extend(audit[row[30]]["prior"])
            buf = io.StringIO()
            csv.writer(buf).writerows(rows)
            dst = ROOT / name
            raw = buf.getvalue().encode("utf-8-sig")
            if dst.exists():
                assert dst.read_bytes() == raw
            else:
                dst.write_bytes(raw)


def settle(payload):
    stages = r.scoped(
        v.stages,
        LABELS=LABELS,
        CANDIDATES=CANDIDATES,
        choose=r.scoped(v.choose, CANDIDATES=CANDIDATES),
        ROOT=ROOT,
        __file__=__file__,
    )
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


def pay(cache):
    r.scoped(e.z.pay, MODULE=MODULE)(cache)


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(w.feed.fetch_slices(pairs(), w.d.audit.base.History()))
