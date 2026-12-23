"""Vary only the trailing rejection high window at a fixed native decision."""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

from . import m1d_m5_paths as v

e, w, r, o = v.e, v.w, v.r, v.o
ROOT = v.ROOT.parent / "exp-spike-m1d-rejection-width-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_rejection_width"
CANDIDATES = ("last05", "last30", "last60")
LABELS = (*e.q.ARMS, *CANDIDATES)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent"] == v.ROOT.name and cfg["summary"] == o.sha(
        v.ROOT / "summary.json"
    )
    parent = v.config()
    for key in (
        "risk",
        "costs",
        "controls",
        "selection",
        "validation",
        "gate",
        "dates_utc_exclusive",
    ):
        assert cfg[key] == parent[key]
    assert tuple(cfg["arms"]) == LABELS
    return cfg


def highs(when, bars):
    """M5 open times and highs on [when-60m, when), latest 1, 3, 6 or 12 closes."""
    start = when - 12 * o.FIVE
    left, right = bars[:, 0].searchsorted([start, when])
    prefix = bars[left:right]
    if when % o.QUARTER or not np.array_equal(
        prefix[:, 0], np.arange(start, when, o.FIVE)
    ):
        raise ValueError("Expected twelve consecutive closed M5 bars before a quarter")
    if not np.isfinite(prefix[:, 2]).all():
        raise ValueError("Non-finite high")
    return [float(prefix[-i:, 2].max()) for i in (1, 3, 6, 12)]


def width_gate(m5, m15, m30, hour, close, edge, rank, choice):
    return (
        ((m5, m15, m30, hour)[choice] >= edge)
        & (close < edge)
        & (rank > 0)
        & (rank <= 20)
    )


def masks_from_cache(cache):
    def masks(paths, events, saved):
        source = w.feed.archived(v.ROOT, "okx60-accounts.json.gz")
        assert source["events"] == events and source["subbars"] == paths
        windows = {}
        for batch in (e.u.earlier(), e.q.earlier(), e.a.existing()):
            for pair in batch.values():
                for _, (rows, tickets), _, _ in pair:
                    times = {row["event"]: row["t"] for row in rows}
                    for ticket in tickets:
                        k = ticket["event"]
                        if ticket["draw"] or k not in paths:
                            continue
                        assert k not in windows and times[k] + o.FIVE == ticket["time"]
                        window = highs(times[k], cache[e.m.rule.window(ticket)])
                        assert window[0] == paths[k][2] and window[1] == max(
                            paths[k][:3]
                        )
                        windows[k] = window
        assert windows.keys() == paths.keys() == events.keys() == saved.keys()
        data = [
            windows[k] + [paths[k][5], paths[k][6], events[k]["rank"]] for k in paths
        ]
        script = """
import json,sys,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_rejection_width import width_gate
x=np.asarray(json.load(sys.stdin),dtype=float)
f=vbt.IndicatorFactory(input_names=['m5','m15','m30','hour','close','edge','rank'],param_names=['choice'],output_names=['ok'])
passed=f.from_apply_func(width_gate).run(*x.T,[0,1,2,3]).ok
print(json.dumps([vbt.__version__,passed.to_numpy().tolist()]))
"""
        version, bits = json.loads(
            subprocess.check_output(
                [str(e.Path.home() / ".local/bin/vectorbt-python"), "-c", script],
                input=json.dumps(data).encode(),
            )
        )
        assert len(bits) == len(data)
        tags = {}
        for k, values, flags in zip(paths, data, bits):
            assert [bool(width_gate(*values, i)) for i in range(4)] == flags
            assert flags == sorted(flags)
            earlier = [a for a in e.q.ARMS if a in saved[k]]
            assert flags[1] == ("prior20" in earlier)
            tags[k] = earlier + [a for a, i in zip(CANDIDATES, (0, 2, 3)) if flags[i]]
        e.h.save(ROOT / "okx60-windows.json.gz", windows)
        return version, tags, paths

    return masks


def export(records, groups, results, tag, info, family):
    """Keep prior20 membership separate from the rank itself."""
    with TemporaryDirectory() as folder:
        for label in CANDIDATES:
            tmp = e.Path(folder)
            r.scoped(w.export, ROOT=tmp)(records, groups, results, label, info, family)
            filename = "okx60-" + label + ".csv"
            raw = (
                (tmp / filename)
                .read_bytes()
                .replace("入选前20".encode(), "原版M15且前20".encode(), 1)
            )
            dst = ROOT / filename
            if dst.exists():
                assert dst.read_bytes() == raw
            else:
                dst.write_bytes(raw)


def settle(payload):
    cache = {(s, i, j): np.asarray(bars) for s, i, j, _, bars in payload}
    choose = r.scoped(v.choose, CANDIDATES=CANDIDATES)
    stages = r.scoped(
        v.stages,
        LABELS=LABELS,
        CANDIDATES=CANDIDATES,
        choose=choose,
        ROOT=ROOT,
        __file__=__file__,
    )
    proxy = SimpleNamespace(**dict(vars(w), evaluate=stages, export=export))
    r.scoped(
        e.settle,
        ROOT=ROOT,
        config=config,
        masks=masks_from_cache(cache),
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
        pairs = {"early_" + k: v for k, v in e.u.earlier().items()}
        pairs.update(e.q.earlier())
        pairs.update(e.a.existing())
        pay(w.feed.fetch_slices(pairs, w.d.audit.base.History()))
