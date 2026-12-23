"""Earliest complete OKX prefix for the two already frozen M1-D admissions.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_edge_quarter.
The adjoining pre-existing June period verifies overlap only. It is neither
rescored nor appended to the separate three-month account. No candidate search.
"""

from __future__ import annotations

import gzip
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import m1d_clock_check as m

h, o, c, r = m.h, m.o, m.c, m.replay
ROOT = m.ROOT.parent / "exp-spike-m1d-edge-quarter-okx26-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_edge_quarter"
NAME = "m15_edge_reject"


def setup():
    cfg = json.loads((ROOT / "config.json").read_text())
    path = m.ROOT / "summary.json"
    assert cfg["parent_hash"] == o.sha(path) and cfg["source"] == o.sha(
        Path(m.__file__)
    )
    last = json.loads(path.read_text())
    assert cfg["arms"] == ["base", last["selected"]] == ["base", NAME]
    assert cfg["risk"] == last["risk"] and cfg["costs"] == m.config()["costs"]
    key = "okx26-clock-inputs.json.gz"
    return cfg, r.ctx.p.archive(m.ROOT / key, last["files"][key])


def periods(fw, cfg, doc):
    after = doc["periods"]
    end = after["second"]["windows"]["prior"][0]
    bound = datetime.fromtimestamp(end / 1000, timezone.utc).date().isoformat()
    proxy = SimpleNamespace(source=lambda: after["second"])
    out = r.scoped(h.frames, data=proxy)(
        fw, {"dates_utc_exclusive": [*cfg["window"], bound]}
    )
    for field in ("spans", "windows", "symbols", "risk", "costs", "versions", "first"):
        assert out["second"][field] == after["first"][field]
    return out


def costs(fresh, doc):
    attach = r.scoped(m.attach, prior=lambda _: doc)
    return r.scoped(h.costs, attach_rates=attach)(fresh)


def audit(prior, extra):
    """Compare admissions first, including signals skipped by portfolio limits."""
    a, b = [{v["event"] for v in part["independent"]} for part in (prior, extra)]
    assert b <= a
    if a == b:
        assert prior == extra
    return sorted(a - b)


def quarter_months(months):
    """A three-month prefix has no six-month minimum."""
    assert list(months) == ["2022-03", "2022-04", "2022-05"]
    return {
        "positive_months": sum(v > 0 for v in months.values()),
        "loss_months": sum(v < 0 for v in months.values()),
        "flat_months": sum(v == 0 for v in months.values()),
        "six_month_windows": 0,
        "six_month_positive": 0,
        "six_month_min": None,
    }


def settle(blob):
    import nautilus_trader
    import pandas as pd

    cfg, _ = setup()
    q = json.loads(
        gzip.decompress((ROOT / "okx26-quarter-inputs.json.gz").read_bytes())
    )["period"]
    assert q["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    assert q["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] == cfg["risk"]
    assert q["costs"] == [c.MAKER, c.TAKER, c.SLIP]
    packets = json.loads(
        gzip.decompress((ROOT / "okx26-quarter-signals.json.gz").read_bytes())
    )
    feed, removed = m.rule.parent.upper.quote.lb.executable(packets["first"])
    arrays = {
        s: np.asarray(x) for s, x in json.loads(gzip.decompress(blob))["first"].items()
    }
    path = ROOT / "okx26-quarter-orders.json.gz"
    if path.exists():
        old = json.loads(gzip.decompress(path.read_bytes()))
        book, changes = old["book"], old["corrections"]
        series, diff = h.actual_charges(q, book, arrays)
        assert not diff
    else:
        book = r.ledger(q, feed, arrays)
        series, changes = h.actual_charges(q, book, arrays)
    ref = h.exact_assessment(q, feed, book, arrays, series)
    h.save(
        path,
        {"book": book, "corrections": changes, "excluded": removed, "reference": ref},
    )
    frame = m.prepare_year(q, feed, book, arrays)
    proxy = SimpleNamespace(summarize=r.scoped(h.summarize, rolling=quarter_months))
    portfolio = r.scoped(m.portfolio, h=proxy)
    stats, record, groups, _ = portfolio({"quarter": frame}, tuple(cfg["arms"]))
    acc = record["accounts"]["quarter"]
    absent = audit(acc["base"], acc[NAME])
    for group in h.GROUPS:
        a, b = acc["base"][group], ref["far_room"]["accounts"][group]
        assert (a["trades"], a["win"]) == (b["trades"], b["win"])
        assert abs(a["end"] - b["end"]) < 1e-8
    h.save(ROOT / "okx26-quarter-accounts.json.gz", record)
    for tag in cfg["arms"]:
        # A short prefix is descriptive and cannot certify a full year.
        del stats[tag]["pass"]
        pick = SimpleNamespace(
            accepts=lambda row, gate=tag: gate in record["gates"].get(row["event"], [])
        )
        r.scoped(h.export, replay=pick)(
            ROOT / ("okx26-" + tag + ".csv"),
            ("quarter",),
            groups,
            {"quarter": {"far_room": acc[tag]}},
            stats[tag]["all"],
        )
    info = {
        "quarter": stats,
        "omitted": absent,
        "window": cfg["window"],
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "source": o.sha(Path(__file__)),
        "parent_hash": cfg["parent_hash"],
        "versions": q["versions"],
        "costs": q["costs"],
        "risk": q["risk"],
        "decisions": sum(z["decisions"] for z in feed["batches"]),
        "clips": sum("clipped" in z for z in feed["batches"]),
        "files": {
            f.name: o.sha(f)
            for f in [ROOT / "config.json", *sorted(ROOT.glob("okx26-*"))]
        },
        "production_eligible": False,
        "training_eligible": False,
    }
    info = json.loads(gzip.decompress(c.pack(info)))
    out = ROOT / "summary.json"
    if out.exists():
        prev = json.loads(out.read_text())
        assert all(prev[k] == v for k, v in info.items() if k != "code")
    else:
        out.write_text(json.dumps(info, indent=2, allow_nan=False) + "\n")


def run(cache=None, neighbor=None):
    cfg, doc = setup()
    build, desk, paper = o.load_adapter()
    qs = periods(desk, cfg, doc)
    q = qs["first"]
    fresh = {"first": q}
    assert paper.MIN_STOP_FRACTION == q["minimum_stop"]
    hashes = costs(fresh, doc)
    if cache is None:
        cache = h.load(fresh)
    if neighbor is None:
        neighbor = h.load({"first": qs["second"]})
    both = {
        **cache,
        **{("second", *key[1:]): v for key, v in neighbor.items() if key[0] == "first"},
    }
    markets = h.provenance(qs, both)
    for s, src in doc["periods"]["first"]["bars"].items():
        for k in h.data.STEPS:
            assert src[k]["sha256"] == qs["second"]["bars"][s][k]["sha256"]
    h.stamp(r.memory(desk, markets["first"]), q)
    h.save(ROOT / "okx26-quarter-inputs.json.gz", {"period": q, "archives": hashes})
    path = ROOT / "okx26-quarter-signals.json.gz"
    if path.exists():
        packets = json.loads(gzip.decompress(path.read_bytes()))
    else:
        packets = h.scan(fresh, markets, build, desk)
        h.save(path, packets)
    prices = m.prices(markets, fresh, packets)
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=c.pack(prices),
        check=True,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(sys.stdin.buffer.read())
    else:
        run()
