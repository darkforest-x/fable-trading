"""Single-variable M2-A price precision audit. Same Swift signals and gates.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.precision <directory>
"""
import json
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from . import capacity as k
from . import observe as o
from . import peers as p


def native_prices(evidence, feed, pivots):
    """Replace only six-decimal price fields, preserving both RV columns and clocks."""
    h4, h, _ = feed.series
    by_minute = {r["t"]//60000:r for r in h}
    hours = [[t, *[by_minute[t][key] for key in ("o","h","l","c")], rv]
             for t,_,_,_,_,rv in evidence["hours"]]
    swings = {tag:[v for _,v,_ in pivots(h4,side)[-10:]] for tag,side in (("high",1),("low",-1))}
    assert evidence["swings"] == {tag:[round(x,6) for x in vals] for tag,vals in swings.items()}
    assert evidence["hours"] == [[t,round(a,6),round(b,6),round(l,6),round(c,6),rv]
                                  for t,a,b,l,c,rv in hours]
    return dict(evidence, hours=hours,swings=swings)


def audit_week(b, fw, paper, exe):
    prior = [r for r in b["rows"] if r["model"]=="M2-A"]
    if not prior:
        return []
    symbols = (fw.SYMBOLS[0], *sorted({r["symbol"] for r in prior}))
    scan, policy = k.adapter(fw,paper,symbols)
    raw = {}

    def observer(a, tracker, feed):
        ev = fw.judge.evidence(a,tracker,feed)
        if a["model"]=="M2-A":
            raw[(a["key"],feed.series[2][-1]["end"]+b["start"])] = native_prices(ev,feed,fw.judge._pivots)
        return ev

    scan.__globals__["judge"] = SimpleNamespace(**dict(vars(fw.judge),evidence=observer))
    start, end = o.PERIODS[b["period"]]
    batch = scan(o.RUNTIME,exe,b["cutoff"])
    reviews = [r for r in batch["reviews"] if r["model"]=="M2-A" and start<=r["observed"]<end]
    precise = [dict(a, evidence=raw[(a["key"],a["observed"])]) for a in reviews]
    old, new = [o.decisions(dict(batch,reviews=src),start,end,policy,fw) for src in (reviews,precise)]
    order = lambda x: (x["t"],x["event"])
    assert json.dumps(sorted(prior,key=order),sort_keys=True)==json.dumps(sorted(old,key=order),sort_keys=True)
    assert len(precise) == len(old) == len(new)
    output = []
    for a, exact, before, after in zip(reviews,precise,old,new):
        native = a["native"]
        assert a["evidence"]["volume"]==exact["evidence"]["volume"] and native["origin"] > 0
        anchor = int(a["key"].split("-")[-1])
        values = [{r[0]:r[4] for r in v["evidence"]["hours"]} for v in (a,exact)]
        assert anchor in values[0] and anchor in values[1]
        clock_ok = anchor < native["bar"] < native["confirmed"]-60 and native["confirmed"]==max(values[0])+60
        closes = [v[anchor] for v in values]
        extension = [(v/native["origin"]-1)*100 for v in closes]
        veto = [pct > paper.FIRST_LEG_MAX_PCT for pct in extension]
        assert before["event"] == after["event"] and before["t"] == after["t"]
        output.append(dict(period=b["period"],symbol=before["symbol"], key=before["event"],t=before["t"],
                           clock_ok=clock_ok,anchor=anchor,origin=native["origin"],retest=native["bar"],
                           confirmed=native["confirmed"],closes=closes,extension=extension,veto=veto,
                           volume=a["evidence"]["volume"],old=before,new=after))
    return output


def summarize(rows):
    return dict(reviews=len(rows),changed_veto=sum(v["veto"][0]!=v["veto"][1] for v in rows),
                changed_reason=sum(v["old"].get("skip")!=v["new"].get("skip") for v in rows),
                changed_plan=sum(v["old"].get("levels")!=v["new"].get("levels") for v in rows),
                failed_clock=sum(not v["clock_ok"] for v in rows),
                old=dict(Counter(v["old"].get("skip","eligible") for v in rows)),
                new=dict(Counter(v["new"].get("skip","eligible") for v in rows)))


def run():
    data = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    build,fw,paper = o.load_adapter()
    for path, digest in data["sources"].items():
        if path!="swift":
            assert o.sha(o.SOURCE/path)==digest
    with tempfile.TemporaryDirectory() as tmp:
        exe = build.build(Path(tmp))
        assert o.sha(exe.parent/"Source.swift")==data["sources"]["swift"]
        with ThreadPoolExecutor(max_workers=3) as pool:
            rows = [r for group in pool.map(lambda b: audit_week(b,fw,paper,exe),data["batches"]) for r in group]
    assert len(rows) == 238
    summary = {name:summarize([v for v in rows if v["period"]==name]) for name in o.PERIODS}
    print(summary)
    return dict(created=datetime.now(timezone.utc).isoformat(),sources=data["sources"],input=p.INPUTS["reviews"],
                windows=o.PERIODS,summary=summary,rows=rows)


if __name__ == "__main__":
    path = Path(sys.argv[1])/"okx26-m2a-precision.json.gz"
    if path.exists():
        raise FileExistsError(path)
    payload = k.c.pack(run())
    with path.open("xb") as f:
        f.write(payload)
