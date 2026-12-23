"""Descriptive linkage of two frozen ledgers, without re-ranking or new fills.

.venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_edge_link
Replay the marked equity of the existing tickets solely to obtain the exact
cross-boundary drawdown. The original three-month and yearly tests stand.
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

import numpy as np

from . import m1d_edge_quarter as q

m, h, o, r = q.m, q.h, q.o, q.r
ROOT = q.ROOT
MODULE = "yoyo.research_workspace.spike_goal.m1d_edge_link"


def archive(root, name):
    info = json.loads((root / "summary.json").read_text())
    return r.ctx.p.archive(root / name, info["files"][name])


def same(path, data):
    if path.exists():
        assert path.read_bytes() == data
    else:
        path.write_bytes(data)


def link(payload):
    _, year = q.setup()
    frozen = archive(ROOT, "okx26-quarter-accounts.json.gz")
    reference = archive(m.ROOT, "okx26-clock-accounts.json.gz")
    periods = year["periods"]
    inputs = archive(ROOT, "okx26-quarter-inputs.json.gz")["period"]
    pack = archive(m.ROOT, "okx26-clock-signals.json.gz")
    books = archive(m.ROOT, "okx26-clock-orders.json.gz")
    signals = archive(ROOT, "okx26-quarter-signals.json.gz")["first"]
    tickets = archive(ROOT, "okx26-quarter-orders.json.gz")["book"]

    def frame(n, meta, packet, book):
        feed, _ = m.rule.parent.upper.quote.lb.executable(packet)
        return m.prepare_year(
            meta, feed, book, {s: np.asarray(x) for s, x in payload[n].items()}
        )

    frames = {"quarter": frame("quarter", inputs, signals, tickets)}
    for k, n in zip(h.KEYS, m.NEW):
        frames[n] = frame(n, periods[k], pack[k], books[n]["book"])
    frames.update(m.earlier_inputs(payload["earlier"]))
    assert tuple(frames) == ("quarter", *m.NEW, *m.OLD)

    def frozen_only(facts):
        assert facts == {**frozen["facts"], **reference["facts"]}
        assert frozen["version"] == reference["version"]
        return frozen["version"], {**frozen["gates"], **reference["gates"]}

    portfolio = r.scoped(
        m.portfolio,
        rule=SimpleNamespace(parent=m.rule.parent, vector_masks=frozen_only),
    )
    arms = ("base", q.NAME)
    result, record, groups, curves = portfolio(frames, arms)
    assert record["accounts"] == {**frozen["accounts"], **reference["accounts"]}
    describe = r.scoped(h.summarize, ARMS=arms)
    earlier = describe(("quarter", *m.NEW), groups, record["accounts"], curves)
    summary = {"all": result, "outside_selection": earlier}
    for section in summary.values():
        for z in section.values():
            del z["pass"]
    # Only the new labels and continuous equity amounts differ from the period exports.
    kept = {n: {"far_room": a[q.NAME]} for n, a in record["accounts"].items()}

    def accepted(row):
        return q.NAME in record["gates"].get(row["event"], [])

    with TemporaryDirectory() as d:
        file = Path(d) / "rows.csv"
        r.scoped(h.export, replay=SimpleNamespace(accepts=accepted))(
            file, tuple(frames), groups, kept, result[q.NAME]["all"]
        )
        with file.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    assert rows[0][12] == "报价UTC"
    for row in rows[1:]:
        day = row[12][:10]
        row[0] = (
            "补查季度"
            if day < "2022-06-01"
            else "新增复核"
            if day < "2023-06-01"
            else "七段比较"
        )
    stream = io.StringIO()
    csv.writer(stream).writerows(rows)
    out = ROOT / "linked-fills.csv"
    same(out, stream.getvalue().encode("utf-8-sig"))
    summary.update(
        {
            "sources": [o.sha(path / "summary.json") for path in (ROOT, m.ROOT)],
            "method": "Descriptive only. Independent annual decision unchanged. No extra orders.",
            "source_hash": o.sha(Path(__file__)),
            "csv_sha256": o.sha(out),
            "training_eligible": False,
            "production_eligible": False,
        }
    )
    same(
        ROOT / "linked.json",
        (
            json.dumps(
                json.loads(gzip.decompress(m.c.pack(summary))),
                indent=2,
                allow_nan=False,
            )
            + "\n"
        ).encode(),
    )


def run(quarter=None, adjacent=None, earlier=None):
    _, year = q.setup()
    qp = {"first": archive(ROOT, "okx26-quarter-inputs.json.gz")["period"]}
    if quarter is None:
        quarter = h.load(qp)
    periods = year["periods"]
    if adjacent is None:
        adjacent = h.load(periods)
    if earlier is None:
        earlier = m.study_inputs()
    markets = h.provenance(periods, adjacent)
    x = m.prices(markets, periods, archive(m.ROOT, "okx26-clock-signals.json.gz"))
    single = {
        "first": r.normalized(
            {(s, k): value for (_, s, k, _, _), value in quarter.items()}
        )
    }
    first = m.prices(single, qp, archive(ROOT, "okx26-quarter-signals.json.gz"))
    payload = {
        "quarter": first["first"],
        "earlier": earlier,
        **dict(zip(m.NEW, (x[k] for k in h.KEYS))),
    }
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "link"],
        input=m.c.pack(payload),
        check=True,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["link"]:
        link(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        run()
