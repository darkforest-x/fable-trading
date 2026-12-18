"""Check midpoint room on the original closed M1 observation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_payoff <directory>
The comparison uses equal units at the signal close. It is neither an order
price nor an assumption about which target fills. All exits stay unchanged.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac as mac
from . import mac_quality as q
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p
from . import week_lower as lower


def coverage(close,side,stop,mid):
    """Native M1 close, original stop and midpoint from the same closed prefix only."""
    assert side in (-1,1) and min(close,stop,mid)>0
    market = c.TAKER+c.SLIP
    reward = side*(mid-close)-close*market-mid*c.MAKER
    risk = side*(close-stop)+(close+stop)*market
    valid = side*(close-stop)>0
    return dict(close=close,stop=stop,mid=mid,side=side,reward=reward,risk=risk,
                valid=valid,keep=valid and reward>=risk)


def archives(result):
    h = chain.early.history
    def raw(path,digest):
        result["inputs"].append(digest)
        return p.archive(path,digest)

    standing = raw(chain.early.EARLY/"okx26-early-history.json.gz",chain.early.SOURCE)["batches"]
    for arm,slug,digest in ((chain.cal.ARM,"local-quarter",h.LOCAL),("V3","four-retest",h.fc.FEED)):
        data = raw(p.ROOT/f"exp-spike-{slug}-okx26-20261219-v1"/f"okx26-{slug}.json.gz",digest)
        standing.extend(dict(period=b["period"],rows=[r for r in b["rows"] if r["arm"]==arm])
                        for b in data["batches"])
    older = raw(mac.FOLDER/"okx26-early-single.json.gz",mac.FEED)["batches"]
    clocks = raw(mac.s.WEEK,mac.s.SHA)["batches"]
    later = lower.sources(result)
    chart = older+later[0]
    weekly = [[dict(period=b["period"],rows=b[key]) for b in clocks]+blocks
              for key,blocks in zip(chain.early.CLOCKS,later)]
    first = raw(chain.HIST/"okx26-early-week-capital.json.gz",q.union.earlier.mid.EARLY)
    second = raw(chain.study.BASE,chain.study.PRIOR)
    picks = {k:v["picks"] for entry in (first,second) for k,v in entry["periods"].items()}
    assert picks.keys()==chain.WINDOWS.keys()
    return standing,chart,weekly,picks


def reference(name,feeds,wanted):
    """Resolve each source clock before comparing its already frozen next quote."""
    standing,chart,weekly,picks = feeds
    selected = {}
    for prefix,j,blocks in [("",None,standing),(q.union.PREFIX,None,chart),
                            *((chain.PREFIX,i,rows) for i,rows in enumerate(weekly))]:
        for b in blocks:
            if b["period"]!=name:
                continue
            for r in b["rows"]:
                if "levels" not in r:
                    continue
                k = prefix+r["event"]
                if k not in wanted or (j is not None and picks[name][r["event"]]!=j):
                    continue
                assert k not in selected and r["model"].startswith("M1-")
                selected[k] = r
    assert selected.keys()==wanted
    return selected


def decisions(name,book,market,grid,feeds):
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    wanted = {k for k,t in actual.items() if t["model"].startswith("M1-")}
    rows = reference(name,feeds,wanted)
    gates = {}
    for k,r in rows.items():
        t = actual[k]
        assert all(t[f]==r[f] for f in ("model","symbol","score","side"))
        assert t["i"]>0 and r["t"]==grid[t["i"]-1] and r["close"]==market[r["symbol"]][0][t["i"]-1]
        gate = coverage(r["close"],r["side"],r["stop"],r["mid"])
        gates[k] = dict(gate,signal=r["t"])
        assert r["levels"]==[r["stop"],r["mid"],r["target"]]
        assert t["time"]==r["entry_time"]==r["t"]+o.FIVE and t["price"]==r["entry"]
        digits = 10 if r["symbol"]=="PEPE-USDT-SWAP" else 7
        assert [t["stop"],*t["targets"]]==[round(x*r["entry"]/r["entry"],digits) for x in r["levels"]]
    return gates,actual.keys()-wanted


def main(root):
    out = root/"okx26-mac-payoff.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = q.load()
    feeds = archives(result)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,q.__file__,mac.__file__])})
    assert result["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    for name in chain.WINDOWS:
        book,ref,market,grid = opening(name)
        gates,other = decisions(name,book,market,grid,feeds)
        passed = {k for k,v in gates.items() if v["keep"]}
        record = q.audit(name,book,ref,market,grid,other|passed)
        samples = {}
        for label,group in (("keep",passed),("drop",gates.keys()-passed)):
            items = pc.subset(book,group)["tickets"]
            samples[label] = chain.study.paired_sample(dict(chain.cc.groups(items)))
        result["periods"][name] = dict(record,gates=gates,other=len(other),samples=samples)
        print("M1",name,len(gates),len(passed),sum(not v["valid"] for v in gates.values()),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
