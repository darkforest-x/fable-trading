"""Reuse all original December M1-D and matched tickets on later calendar days.

The short interval was already inspected. It cannot validate or select a rule.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from . import m1d_december as dec
from . import m1d_turnover_pair as base
from . import m1d_weekly_market as mk

ROOT = base.ROOT.parent / "exp-spike-m1d-turnover-december-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_turnover_december"
rv, r, o, w = base.rv, base.r, base.o, base.w
pay = r.scoped(dec.pay, MODULE=MODULE)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    parent, prior = base.config(), dec.config()
    assert cfg["parent"] == base.ROOT.name and cfg["summary"] == o.sha(
        base.ROOT / "summary.json"
    )
    assert cfg["december"] == o.sha(dec.ROOT / "summary.json")
    for key in ("risk", "fixed", "controls", "costs", "gate"):
        assert cfg[key] == parent[key] == prior[key]
    assert cfg["arms"] == parent["arms"] == list(base.LABELS)
    assert cfg["symbols"] == prior["symbols"]
    assert cfg["dates_utc_exclusive"] == prior["dates_utc_exclusive"]
    assert cfg["dates_utc_exclusive"][0] == parent["dates_utc_exclusive"][-1]
    for name, digest in json.loads((dec.ROOT / "summary.json").read_text())[
        "files"
    ].items():
        assert o.sha(dec.ROOT / name) == digest
    return cfg


def prices():
    out = {}
    client = w.d.audit.base.History()
    packets = dec.read("okx60-December-native.json.gz")
    for n, q in dec.read("okx60-December-inputs.json.gz")["periods"].items():
        out[n] = {}
        left, end = q["windows"]["prior"]
        rows = dec.m.rule.parent.sample("prior", packets[n]["batches"], -1)
        for s in sorted({v["symbol"] for v in rows}):
            x = mk.local_or_native(client, s, "5m", left - 289 * o.FIVE, end)[0][:, :5]
            assert (
                hashlib.sha256(x.astype("<f8").tobytes()).hexdigest()
                == q["bars"][s]["ohlc_sha256"]
            )
            out[n][s] = x.tolist()
    return out


def weeks():
    previous, _ = rv.past()
    latest = dec.read("okx60-December-inputs.json.gz")["rank"]["weekly"]
    k = max(previous)
    assert k == min(latest) == "2026-11-30" and previous[k] == latest[k]
    return {**previous, **latest}


def masks(paths, baseline):
    doc = dec.read("okx60-December-accounts.json.gz")
    assert paths == doc["subbars"]
    periods = weeks()
    features = {k: rv.pair(v, periods) for k, v in doc["events"].items()}
    values = [
        [
            max(p[:3]),
            p[5],
            p[6],
            features[k]["sign"] or 0,
            "prior20" in doc["record"]["gates"][k],
        ]
        for k, p in paths.items()
    ]
    script = """
import json,sys,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_own_turnover import rule
from yoyo.research_workspace.spike_goal.m1d_turnover_pair import combine
x=np.asarray(json.load(sys.stdin),dtype=float)
make=vbt.IndicatorFactory
cond=make(input_names=['high','close','edge','sign'],param_names=['direction'],output_names=['ok'])
signs=cond.from_apply_func(rule).run(*x.T[:4],direction=[1,-1]).ok.to_numpy()
merge=make(input_names=['rank','rising'],param_names=['both'],output_names=['ok'])
bits=merge.from_apply_func(combine).run(x[:,4].astype(bool),signs[:,0],both=[False,True]).ok.to_numpy()
print(json.dumps([vbt.__version__,signs.tolist(),bits.tolist()]))
"""
    version, signs, bits = json.loads(
        subprocess.check_output(
            [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(values).encode(),
        )
    )
    v, prior, _ = dec.a.masks(paths, baseline)
    assert v == version == doc["record"]["version"]
    assert prior == doc["record"]["gates"]
    assert len(signs) == len(bits) == len(features) == len(paths)
    tags = {}
    for k, row, ok, pair in zip(paths, values, signs, bits):
        high, close, edge, _, rank = row
        assert [bool(rv.rule(*row[:4], d)) for d in (1, -1)] == ok
        extra = base.labels(rank, ok[0])
        assert pair == [arm in extra for arm in base.CANDIDATES]
        tags[k] = [*prior[k]]
        if high >= edge > close:
            tags[k].append("unranked")
        tags[k].extend(tag for tag, b in zip(rv.CANDIDATES, ok) if b)
        tags[k].extend(extra)
    dec.h.save(ROOT / "okx60-closed-weeks.json.gz", {"features": features})
    return version, tags, paths


def settle(payload):
    engine = SimpleNamespace(**dict(vars(dec.a), masks=masks))
    run = r.scoped(
        dec.settle,
        ROOT=ROOT,
        config=config,
        a=engine,
        partial_evaluation=r.scoped(dec.partial_evaluation, ARMS=base.LABELS),
        short_export=r.scoped(dec.short_export, ROOT=ROOT),
        __file__=__file__,
    )
    run(payload)
    old = json.loads((dec.ROOT / "summary.json").read_text())
    fresh = json.loads((ROOT / "summary.json").read_text())
    assert old["checks"] == fresh["checks"]
    assert set(fresh["total"]) == set(base.LABELS)
    for label in dec.ARMS:
        assert old["total"][label] == fresh["total"][label]
        assert (ROOT / f"okx60-{label}.csv").read_bytes() == (
            dec.ROOT / f"okx60-{label}.csv"
        ).read_bytes()


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(prices())
