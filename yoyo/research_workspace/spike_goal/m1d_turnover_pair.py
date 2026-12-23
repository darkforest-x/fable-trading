"""Separate complementary M1-D confirmations from overlapping signals.

Only combine already frozen rank and change flags. Every portfolio starts
from the same initial capital, including each disjoint attribution group.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from . import m1d_own_turnover as rv

e, w, r, o = rv.e, rv.w, rv.r, rv.o
ROOT = rv.ROOT.parent / "exp-spike-m1d-turnover-pair-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_turnover_pair"
CANDIDATES = ("either", "both")
EXTRA = (*CANDIDATES, "only_rank", "only_rising")
LABELS = (*rv.LABELS, *EXTRA)
pay = r.scoped(rv.s.pay, MODULE=MODULE)


def config():
    prior = rv.config()
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent"] == rv.ROOT.name and cfg["summary"] == o.sha(
        rv.ROOT / "summary.json"
    )
    for k in (
        "fixed",
        "risk",
        "gate",
        "costs",
        "controls",
        "dates_utc_exclusive",
        "cuts",
        "validation",
    ):
        assert cfg[k] == prior[k]
    assert tuple(cfg["arms"]) == LABELS and tuple(cfg["paths"]) == CANDIDATES
    return cfg


def combine(rank, rising, both):
    """Boolean flags from completed UTC weeks and the first confirmed M15 close."""
    return rank & rising if both else rank | rising


def labels(left, right):
    return [
        name
        for name, ok in zip(
            EXTRA,
            (left or right, left and right, left and not right, right and not left),
        )
        if ok
    ]


def masks(paths, events, saved):
    old = w.feed.archived(rv.ROOT, "okx60-accounts.json.gz")
    assert old["subbars"] == paths and old["events"] == events
    data = w.feed.archived(rv.ROOT, rv.FILE)["features"]
    prior = old["record"]["gates"]
    weeks, _ = rv.past()
    values = []
    for k, v in paths.items():
        rank = events[k]["rank"]
        assert data[k] == rv.pair(events[k], weeks)
        active = max(v[:3]) >= v[6] > v[5]
        left = bool(active and rank and 1 <= rank <= 20)
        right = active and data[k]["sign"] == 1
        assert left == ("prior20" in prior[k]) == ("prior20" in saved[k])
        assert right == ("rising" in prior[k])
        values.append([left, right])
    script = """
import json,sys,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_turnover_pair import combine
x=np.asarray(json.load(sys.stdin),dtype=bool)
factory=vbt.IndicatorFactory(input_names=['rank','rising'],param_names=['both'],output_names=['gate'])
out=factory.from_apply_func(combine).run(*x.T,both=[False,True]).gate
print(json.dumps([vbt.__version__,out.to_numpy().tolist()]))
"""
    version, bits = json.loads(
        subprocess.check_output(
            [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(values).encode(),
        )
    )
    assert len(paths) == len(bits) and version == old["record"]["version"]
    tags = {}
    for k, (lft, right), ok in zip(paths, values, bits):
        extra = labels(lft, right)
        assert ok == [arm in extra for arm in CANDIDATES]
        tags[k] = prior[k] + extra
    return version, tags, paths


def stages(frames, gating):
    calc = r.scoped(
        rv.v.stages,
        LABELS=LABELS,
        CANDIDATES=CANDIDATES,
        choose=r.scoped(rv.v.choose, CANDIDATES=CANDIDATES),
        ROOT=ROOT,
        __file__=__file__,
    )
    result = calc(frames, gating)
    old = w.feed.archived(rv.ROOT, "okx60-accounts.json.gz")["record"]
    for n, row in result[1]["accounts"].items():
        for label in rv.LABELS:
            assert row[label] == old["accounts"][n][label]
    return result


def export(records, groups, results, tag, info, family):
    data = w.feed.archived(rv.ROOT, rv.FILE)["features"]
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        for arm in EXTRA:
            r.scoped(w.export, ROOT=tmp)(records, groups, results, arm, info, family)
            name = f"okx60-{arm}.csv"
            with (tmp / name).open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            rows[0].extend(["preceding_week_usdt", "rising", "membership"])
            for row in rows[1:]:
                key = row[30]
                gate = records["gates"][key]
                (membership,) = [s for s in EXTRA[1:] if s in gate]
                assert int(row[35]) == int("prior20" in gate)
                row.extend([data[key]["previous"], int("rising" in gate), membership])
            buf = io.StringIO()
            csv.writer(buf).writerows(rows)
            path = ROOT / name
            out = buf.getvalue().encode("utf-8-sig")
            if path.exists():
                assert out == path.read_bytes()
            else:
                path.write_bytes(out)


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


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(w.feed.fetch_slices(rv.s.pairs(), w.d.audit.base.History()))
