"""Apply the original M3 follow-up only to existing native H1 contexts.

.venv/bin/python -m yoyo.research_workspace.spike_goal.hour_cloud <directory>
Match the separate V3 annotation trace only at identical origin and observation
clocks. Never import an annotation retrospectively into the radar ledger.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_cloud as cloud
from . import observe as o
from . import peers as p
from . import reclaim as x

TRACE = p.ROOT/"exp-spike-m3-trace-okx26-20261219-v1"/"okx26-m3-trace.json.gz"
DIGEST = "c08978fd66cf16d54d8436b3c3ded4cb552eb47f97c50dff974b39d08da96c96"


def audit(seq, original):
    """Only matching symbol, origin, side, confirmation and first visibility are comparable."""
    a = {(v["symbol"],v["model"],v["key"],v["t"],v["confirmed"]):v for v in original}
    b = {(v["symbol"],v["model"],v["key"],v["t"],v["confirmed"]):v for v in seq}
    assert len(a) == len(original) and len(b) == len(seq)
    for k in a.keys() & b.keys():
        left,right = a[k],b[k]
        assert left["level"] == right["level"] and left["impulse"] == right["impulse"]
        assert len(left["stages"]) == len(right["stages"])
        for old,new in zip(left["stages"],right["stages"]):
            assert old["kind"] == new["model"]
            for field in ("t","stage","reason","cloud1","cloud4","close","q_rv","h_rv","stop","target","msb","cause"):
                assert old.get(field) == new.get(field), (k,field,old,new)
    return dict(common=len(a.keys() & b.keys()),annotation_only=sorted(a.keys()-b.keys()),
                radar_only=sorted(b.keys()-a.keys()))


def link(item,start):
    coin = item["symbol"].split("-")[0]
    origin = int(item["event"].split("/")[-1])*1000
    assert origin % cloud.k.H == 0 and item["t"] % cloud.k.H == 0
    key = f'{coin}-{item["model"]}-{(origin-start)//60000}'
    return dict(item,key=key,symbol=coin,level=item["box"]["high" if item["side"]>0 else "low"],
                impulse=item["volume"]["impulse"])


def main(root):
    out = root/"okx26-hour-cloud.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(x.l.BASE/"okx26-quarter.json.gz",x.qc.FEED)
    recent = p.archive(x.wide.BASE/"okx26-recent.json.gz",x.uc.FEED)
    trace = p.archive(TRACE,DIGEST)
    assert all(prior[k] == recent[k] for k in ("first","symbols"))
    data = dict(prior,batches=prior["batches"]+recent["batches"],windows=x.WINDOWS)
    starts = {b["week"]:b["start"] for b in data["batches"]}
    for b in data["batches"]:
        for r in b["rows"]:
            if r["model"].startswith("M3"):
                assert r["t"]%cloud.k.H == 0 and r["origin"]%cloud.k.H == 0
                r.update(hour_chart=True)
    result = cloud.run(data,[x.qc.FEED,x.uc.FEED,DIGEST])
    verified = {}
    for name in o.PERIODS:
        seq = [link(v,starts[b["week"]]) for b in result["batches"] if b["period"]==name
               for v in b["watches"] if v["arm"]=="V3"]
        old = [r for b in trace["batches"] if b["period"]==name for r in b["contexts"]]
        matches = audit(seq,old)
        assert matches["common"]>0
        verified[name] = matches
        print(name,"same",matches["common"],"annotation only",len(matches["annotation_only"]),
              "radar only",len(matches["radar_only"]),flush=True)
    result.update(verified=verified,tracker=o.sha(Path(cloud.__file__)))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
