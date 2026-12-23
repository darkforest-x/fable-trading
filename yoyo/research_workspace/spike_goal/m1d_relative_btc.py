"""M1-D upper rejection with one causal relative return comparison.

Use the last completed UTC bar of each clock on both symbols. Reuse the
frozen OKX allocations, actual costs and the two original random clocks.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

from . import m1d_btc_hour as hour
from . import m1d_settled_sign as parent

e, v, w, r, o = parent.e, parent.v, parent.w, parent.r, parent.o
ROOT = parent.ROOT.parent / "exp-spike-m1d-relative-btc-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_relative_btc"
BTC = w.d.REFERENCE
STEPS = (1, 3, 12, 48)
CANDIDATES = ("vs05", "vs15", "vs60", "vs240")
LABELS = (*e.q.ARMS, "unranked", "ex_btc", *CANDIDATES)
INPUTS = "okx60-clocks.json.gz"


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    prior = parent.config()
    assert cfg["parent"] == parent.ROOT.name and cfg["summary"] == o.sha(
        parent.ROOT / "summary.json"
    )
    assert tuple(cfg["arms"]) == LABELS
    for k in ("risk", "fixed", "costs", "controls", "gate", "dates_utc_exclusive"):
        assert cfg[k] == prior[k]
    return cfg


def originals(groups):
    ids = {
        row["event"]
        for pair in groups.values()
        for _, (rows, _), _, _ in pair
        for row in rows
        if r.accepts(row)
    }
    tickets = {
        t["event"]: t
        for pair in groups.values()
        for _, (_, items), _, _ in pair
        for t in items
        if t["event"] in ids and not t["draw"]
    }
    assert tickets.keys() == ids
    return tickets


def request(t):
    return BTC, e.m.rule.window(t)[1], t["time"] - o.FIVE


def reference(tickets):
    from . import m1_five_fifteen as direct

    wanted = sorted(set(map(request, tickets.values())))
    return direct.load(
        [(None, {"symbol": s, "origin": a, "t": b}, None, None) for s, a, b in wanted]
    )


def closed(bars, when, steps):
    """M5 UTC opens and closes on [floor(when/width)*width-width, floor(when/width)*width)."""
    from . import m1_five_fifteen as direct

    width = steps * o.FIVE
    end = when // width * width
    start = end - width
    i, j = bars[:, 0].searchsorted([start, end])
    sub = bars[i:j]
    if not direct.valid(sub, start, end):
        raise ValueError("Missing closed bar")
    return [start, end, float(sub[0, 1]), float(sub[-1, 4])]


def features(tickets, cache, benchmark):
    from . import m1_five_fifteen as direct

    doc = w.feed.archived(parent.ROOT, "okx60-accounts.json.gz")
    assert tickets.keys() == doc["events"].keys()
    proof = []
    for (s, a, b), (src, x) in sorted(benchmark.items()):
        assert s == BTC and direct.valid(x, a, b)
        proof.append(
            [s, a, b, src, hashlib.sha256(x.astype("<f8").tobytes()).hexdigest()]
        )
    data = {}
    for key, t in tickets.items():
        s, a, end = e.m.rule.window(t)
        raw = cache[s, a, end][1]
        ref = benchmark[request(t)][1]
        when = t["time"] - o.FIVE
        assert when == doc["events"][key]["t"]
        assert np.array_equal(raw[raw[:, 0] < when, 0], ref[:, 0])
        if s == BTC:
            assert np.array_equal(raw[: len(ref)], ref)
        clocks = []
        for steps in STEPS:
            local = closed(raw, when, steps)
            market = closed(ref, when, steps)
            assert local[:2] == market[:2] and local[1] <= when
            clocks.append(local + market[2:])
        assert clocks[1][3] == doc["subbars"][key][5]
        data[key] = clocks
    comparisons = {}
    for n in ("earlier", "inspected"):
        check = w.feed.archived(hour.ROOT, f"okx34-{n}-hour.json.gz")["events"]
        for k, (t, a, b, op, cl) in check.items():
            assert doc["events"][k]["t"] == t
            assert data[k][2][:2] + data[k][2][4:] == [a, b, op, cl]
        comparisons[n] = len(check)
    body = {
        "reference": proof,
        "events": data,
        "checks": comparisons,
        "btc_parent": o.sha(hour.ROOT / "summary.json"),
    }
    e.h.save(ROOT / INPUTS, body)
    return body


def weak(accepted, local_open, local_close, btc_open, btc_close):
    """Strict cross-product comparison, using only completed opens/closes on the same clock."""
    return (accepted > 0) & (local_close * btc_open < btc_close * local_open)


def masks(paths, events, saved):
    old = w.feed.archived(parent.ROOT, "okx60-accounts.json.gz")
    assert paths == old["subbars"] and events == old["events"]
    data = json.loads(gzip.decompress((ROOT / INPUTS).read_bytes()))["events"]
    assert data.keys() == paths.keys() == saved.keys()
    values = []
    tags = {}
    for k, p in paths.items():
        earlier = [a for a in e.q.ARMS if a in saved[k]]
        if max(p[:3]) >= p[6] > p[5]:
            earlier.append("unranked")
            if events[k]["symbol"] != BTC:
                earlier.append("ex_btc")
        assert ("unranked" in earlier) == ("unranked" in old["record"]["gates"][k])
        values.extend([[int("unranked" in earlier), *u[2:]] for u in data[k]])
        tags[k] = earlier
    script = """
import sys,json,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_relative_btc import weak
x=np.asarray(json.load(sys.stdin),dtype=float)
f=vbt.IndicatorFactory(input_names=['edge','op','cl','bo','bc'],output_names=['ok'])
print(json.dumps([vbt.__version__,f.from_apply_func(weak).run(*x.T).ok.to_numpy().reshape(-1,4).tolist()]))
"""
    version, bits = json.loads(
        subprocess.check_output(
            [str(e.Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(values).encode(),
        )
    )
    assert [b for row in bits for b in row] == [weak(*v) for v in values]
    for k, flags in zip(paths, bits):
        assert not any(flags) or "ex_btc" in tags[k]
        tags[k].extend(n for n, yes in zip(CANDIDATES, flags) if yes)
    return version, tags, paths


def export(records, groups, results, tag, info, family):
    prior = w.feed.archived(parent.ROOT, "okx60-accounts.json.gz")["record"]
    for name, book in records["accounts"].items():
        assert book["unranked"] == prior["accounts"][name]["unranked"]
    data = json.loads(gzip.decompress((ROOT / INPUTS).read_bytes()))["events"]
    with TemporaryDirectory() as folder:
        tmp = e.Path(folder)
        for j, label in enumerate(CANDIDATES):
            r.scoped(w.export, ROOT=tmp)(records, groups, results, label, info, family)
            name = f"okx60-{label}.csv"
            with (tmp / name).open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            rows[0].extend(
                [
                    "bar_start_utc_ms",
                    "bar_end_utc_ms",
                    "symbol_open",
                    "symbol_close",
                    "btc_open",
                    "btc_close",
                ]
            )
            for row in rows[1:]:
                row.extend(data[row[30]][j])
            out = io.StringIO()
            csv.writer(out).writerows(rows)
            raw = out.getvalue().encode("utf-8-sig")
            dst = ROOT / name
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
        groups = parent.pairs()
        book = originals(groups)
        marks = w.feed.fetch_slices(groups, w.d.audit.base.History())
        features(book, marks, reference(book))
        pay(marks)
