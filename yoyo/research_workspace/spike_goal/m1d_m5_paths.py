"""One categorical M5 path screen on the existing native M1-D first signals.

Use only the first four historical halves for choosing a path. Persist that
choice before allocating the five later halves. All periods are reused.
"""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
from types import SimpleNamespace

import numpy as np

from . import m1d_early_touch as e

w, h, r, c, o = e.w, e.h, e.r, e.c, e.o
ROOT = e.ROOT.parent / "exp-spike-m1d-m5-paths-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_m5_paths"
CANDIDATES = ("lower_high", "lower_close", "two_inside")
ARMS = (*e.q.ARMS, *CANDIDATES)
LABELS = ARMS


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert (
        cfg["summary"] == o.sha(e.ROOT / "summary.json")
        and cfg["parent"] == e.ROOT.name
    )
    assert tuple(cfg["arms"]) == ARMS
    before = e.config()
    for k in ("costs", "risk", "controls", "fixed", "gate", "dates_utc_exclusive"):
        assert cfg[k] == before[k]
    return cfg


def path_gate(h1, h2, h3, c1, c2, c3, edge, rank, rule):
    """Only highs and closes in the initial completed M15, original edge and prior rank."""
    eligible = (
        (np.maximum(np.maximum(h1, h2), h3) >= edge)
        & (c3 < edge)
        & (rank > 0)
        & (rank <= 20)
    )
    choices = (
        h3 < np.maximum(h1, h2),
        c3 < c1,
        ((h1 >= edge) & (c1 < edge)) | ((np.maximum(h1, h2) >= edge) & (c2 < edge)),
    )
    return eligible & choices[rule]


def masks(paths, events, saved):
    script = """
import json,sys,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_m5_paths import path_gate,CANDIDATES
x=np.asarray(json.load(sys.stdin),dtype=float)
factory=vbt.IndicatorFactory(input_names=['h1','h2','h3','c1','c2','c3','edge','rank'],param_names=['rule'],output_names=['ok'])
passed=factory.from_apply_func(path_gate).run(*x.T,list(range(len(CANDIDATES)))).ok
print(json.dumps([vbt.__version__,passed.to_numpy().tolist()]))
"""
    values = [[*v, events[k]["rank"]] for k, v in paths.items()]
    ver, flags = json.loads(
        subprocess.check_output(
            [str(e.Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(values).encode(),
        )
    )
    assert len(paths) == len(flags) and events.keys() == paths.keys() == saved.keys()
    tags = {}
    for k, row, bits in zip(paths, values, flags):
        assert [bool(path_gate(*row, j)) for j in range(len(CANDIDATES))] == bits
        old = [v for v in e.q.ARMS if v in saved[k]]
        assert not any(bits) or "prior20" in old
        assert "held20" not in old or bits[-1]
        tags[k] = old + [n for n, b in zip(CANDIDATES, bits) if b]
    return ver, tags, paths


def choose(years, halves):
    """Exclude failed candidates; ties go to sample size, worst half, then listed order."""
    assert len(years) == 2 and len(halves) == 4
    eligible = [k for k in CANDIDATES if all(x[k]["pass"] for x in [*years, *halves])]

    def rank(k):
        return sum(x[k]["all"]["trades"] for x in halves), min(
            x[k]["all"]["net"] for x in halves
        )

    return max(eligible, key=rank, default=None)


def seal(dst, data):
    payload = json.dumps(data, indent=2, allow_nan=False) + "\n"
    if dst.exists():
        assert json.loads(dst.read_text()) == data
    else:
        with dst.open("x") as file:
            file.write(payload)


def stages(frames, gating):
    keys = tuple(frames)
    assert len(keys) == 9
    assert int(frames[keys[3]][2][-1]) == o.millis("2024-06-01")
    calc = r.scoped(h.summarize, ARMS=LABELS)
    results = {}
    groups = {}
    curves = {}
    version, gates, _ = gating
    record = {"accounts": {}, "gates": gates, "facts": {}, "version": version}
    for stage, subset in (("development", keys[:4]), ("later", keys[4:])):
        sliced = {n: frames[n] for n in subset}
        lookup = {k: gates[k] for *_, facts in sliced.values() for k in facts}
        performance, part, group, nav = r.scoped(w.evaluate, LABELS=LABELS)(
            sliced, (version, lookup, {})
        )
        assert record["facts"].keys().isdisjoint(part["facts"])
        record["facts"].update(part["facts"])
        record["accounts"].update(part["accounts"])
        groups.update(group)
        curves.update(nav)
        results[stage] = performance
        if stage == "development":
            years = [
                calc(subset[i : i + 2], group, part["accounts"], nav) for i in (0, 2)
            ]
            halves = [calc((n,), group, part["accounts"], nav) for n in subset]
            for window in halves:
                for item in window.values():
                    item["pass"] = w.half_pass(item)
            picked = choose(years, halves)
            data = {
                "selected": picked,
                "names": list(subset),
                "cutoff": int(sliced[subset[-1]][2][-1]),
                "config": o.sha(ROOT / "config.json"),
                "source": o.sha(e.Path(__file__)),
                "input": o.sha(e.Path(e.__file__)),
                "eligible": {
                    k: [bool(v[k]["pass"]) for v in [*years, *halves]]
                    for k in CANDIDATES
                },
            }
            seal(ROOT / "okx60-selection.json", data)
    assert record["facts"].keys() == gates.keys()
    h.save(ROOT / "okx60-phases.json.gz", results)
    return calc(keys, groups, record["accounts"], curves), record, groups, curves


def export(records, groups, results, tag, info, family):
    for label in CANDIDATES:
        r.scoped(w.export, ROOT=ROOT)(records, groups, results, label, info, family)


def settle(payload):
    proxy = SimpleNamespace(**dict(vars(w), evaluate=stages, export=export))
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
        pairs = {"early_" + k: v for k, v in e.u.earlier().items()}
        pairs.update(e.q.earlier())
        pairs.update(e.a.existing())
        pay(w.feed.fetch_slices(pairs, w.d.audit.base.History()))
