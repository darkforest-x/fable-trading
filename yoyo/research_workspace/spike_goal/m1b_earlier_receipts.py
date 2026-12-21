"""Price the fixed earlier H1 M1-B sample using only the original Nautilus policy.

Reuse identical parent executions. Each draw is tied to the original signal
geometry rather than classified using its own subsequent outcome.
"""
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import platform
from statistics import fmean
import subprocess
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import m1b_earlier as past
from . import m1b_room as study
from . import observe as o
from . import peers
from . import radar_capital as cap
from . import reclaim_capital as rc


def outcome(ticket):
    factor = ticket["risk"]/ticket["price"]
    assert len(ticket["legs"]) == 2
    for leg in ticket["legs"]:
        assert abs(leg["gross"]-leg["fees"]-leg["friction"]-leg["funding"]-leg["net"]) < 1e-5
    gross = fmean(l["gross"] for l in ticket["legs"])*factor
    net = fmean(l["net"] for l in ticket["legs"])*factor
    assert abs(net-ticket["net_r"]*factor) < 1e-12
    return gross, net


def attribute(signal, draws):
    ratio, covers = study.room(signal)
    ticket = draws[0]
    assert ticket["model"] == signal["model"] == "M1-B" and ticket["side"] == -1
    assert ticket["time"] == signal["entry_time"] == signal["t"]+o.FIVE
    assert ticket["price"] == signal["entry"] and signal["plan_time"] < signal["t"]
    assert signal["levels"] == [signal["stop"], signal["mid"], signal["target"]]
    np.testing.assert_allclose([ticket["stop"], *ticket["targets"]], signal["levels"],
                               atol=1e-7, rtol=1e-9)
    assert set(draws) == set(range(1+ticket["matches"]))
    for d in draws.values():
        assert d["symbol"] == signal["symbol"] and d["side"] == -1
        assert d["event"] == signal["event"] and d["end_i"]-d["i"] == ticket["end_i"]-ticket["i"]
    gross, net = outcome(ticket)
    controls = [outcome(draws[k])[1] for k in sorted(draws) if k]
    control = fmean(controls) if len(controls) == 2 else None
    return dict(event=signal["event"], symbol=signal["symbol"], week=signal["week"],
                t=signal["t"], arm=signal["arm"], covers=covers, ratio=ratio,
                gross=gross, net=net, controls=controls, control=control,
                edge=None if control is None else net-control)


def summarize(feed, books):
    rows, groups = [], defaultdict(list)
    for name, book in books.items():
        signals = {s["event"]: s for b in feed["batches"] if b["period"]==name
                   for s in b["rows"] if "levels" in s}
        grouped = defaultdict(dict)
        for t in book["tickets"]:
            assert t["draw"] not in grouped[t["event"]]
            grouped[t["event"]][t["draw"]] = t
        assert signals.keys() == grouped.keys()
        for key, draws in grouped.items():
            r = dict(attribute(signals[key], draws), period=name)
            rows.append(r)
            for window in ("year", name):
                groups[r["arm"]+"/"+window].append(r)
    output = {}
    for key, subset in groups.items():
        pairs = [r for r in subset if r["control"] is not None]
        overall = {name:study.stats(v) if v else None for name,v in (
            ("covers", [r["net"] for r in subset if r["covers"]]),
            ("shortfall", [r["net"] for r in subset if not r["covers"]]))}
        output[key] = dict(unmatched=len(subset)-len(pairs), overall=overall,
                           paired=study.compare(pairs) if pairs else None)
    return dict(rows=rows, groups=output)


def main(root, digest):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    dest = root / past.TRADES
    if dest.exists():
        raise FileExistsError(dest)
    feed = peers.archive(root/past.FEED, digest)
    prior = peers.archive(peers.ROOT/(past.OLDER+"-capital.json.gz"), past.PAID)
    fees = peers.archive(peers.ROOT/past.RATES, past.FEES)
    versions = [platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__]
    sources = {p.name:o.sha(p) for p in map(Path, [__file__, study.__file__, cap.__file__,
                                                   c.__file__, rc.__file__, nt.__file__])}
    assert prior["versions"] == versions
    assert prior["engine"]["sources"]["nautilus_independent.py"] == sources["nautilus_independent.py"]
    assert prior["costs"] == [c.MAKER, c.TAKER, c.SLIP] == [.0002, .0005, .0005]
    engine = dict(versions=versions, sources=sources, inputs=[digest, past.FEES, past.PAID])
    books, caches = {}, []
    for name, window in feed["windows"].items():
        old = prior["early"][name]
        assert old["window"] == window
        book, used = cap.period(name, feed, fees["funding"], root, engine, arms=(),
                                windows=feed["windows"], reuse=rc.actuals(old), partial=True)
        books[name] = book
        caches.extend(used)
        print(name, len(book["tickets"]), len(book["reused"]), flush=True)
    result = summarize(feed, books)
    result.update(engine=engine, costs=prior["costs"], windows=feed["windows"], seed=20261219,
                  created=datetime.now(timezone.utc).isoformat(), periods=books,
                  commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip())
    with dest.open("xb") as f:
        f.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
