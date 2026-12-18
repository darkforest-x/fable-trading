"""Audit M4-A repeated BTC lows across the existing Mac union on closed prices.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_smt_anchor <directory>
Preserve the true Mac clock, including a three-hour neighborhood on an inexact
BTC anchor and a two-bar neighborhood on an exact one. Never send a trade
receipt, quote or future range to the Swift observer.
"""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_goal_pace as pace
from . import observe as o
from . import peers as p
from . import radar

NATIVE = pace.payoff.q.SWIFT
RULE = Path(__file__).with_name("radar")/"MacSmtAnchor.swift"
BTC = "BTC-USDT-SWAP"
H = 3600000


def build(folder):
    assert o.sha(NATIVE)==radar.ENGINES["PlaybookModelV3Engine"]
    source = NATIVE.read_text()
    def section(head,last):
        a = source.index(head)
        return source[a:source.index(last,a)+len(last)]
    parts = ["import Foundation",section("struct PlaybookV3QualityScore:", "\n}"),"enum Native {",
             section("    static let top20MajorBases:", "return PlaybookV3QualityScore(score: clamped, grade: grade, reasons: reasons)\n    }"),
             section("    static func precomputeCausalSwings22(", "\n    }"),
             section("    private static func hasBullishSMT(", "\n    }").replace("private static","static"),
             """}
let payload = FileHandle.standardInput.readDataToEndOfFile()
let probes = try JSONDecoder().decode([MacSmtAnchor].self, from: payload)
FileHandle.standardOutput.write(try JSONEncoder().encode(probes.map { $0.observe() }))
"""]
    main = folder/"main.swift"
    main.write_text("\n".join(parts))
    exe = folder/"anchors"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def window(btc,time):
    """Minima of the closed H1 bars in the native window. Retain all equal-price witnesses."""
    if time in btc:
        stamps = list(btc)
        i = stamps.index(time)
        candidates = stamps[max(i-2,0):i+3]
    else:
        candidates = [t for t in btc if abs(t-time)<=10800]
    low = min((btc[t] for t in candidates),default=None)
    return low,[t for t in candidates if btc[t]==low]


def verify(q,r,answer):
    """Independently recover the first 2/2 bounce, then the lowest retest before the MSB close."""
    bars = q["bars"]
    step = q["step"]
    assert all(v["time"]==bars[0]["time"]+i*step for i,v in enumerate(bars))
    assert bars[-1]["time"]+step==q["signal"] and bars[-1]["close"]==r["close"]
    h = [v["high"] for v in bars]
    lows = [v["low"] for v in bars]
    pivot = next(i for i in range(2,len(h)-2) if h[i]>=1.018*lows[0] and
                 min(h[i-2:i])<h[i]>=max(h[i-2:i]) and h[i]>max(h[i+1:i+3]))
    a = pivot+1
    for j in range(pivot+1,len(bars)):
        assert lows[j]>lows[0]*1.001
        if lows[j]<lows[a]:
            a = j
        if j>a and lows[a]<=h[pivot]-.30*(h[pivot]-lows[0]) and bars[j]["close"]>h[pivot]:
            break
    else:
        raise AssertionError("No qualifying structural reversal")
    assert j==len(bars)-1 and lows[a]*.9985==r["stop"]
    assert all(z["time"]+3600<=q["signal"] for z in q["benchmark"])
    btc = {v["time"]:v["low"] for v in q["benchmark"]} if q["symbol"]!=BTC else {}
    first,x = window(btc,bars[0]["time"])
    second,y = window(btc,bars[a]["time"])
    smt = bool(x and y and second<=first*1.0015)
    assert answer==dict(higher=bars[a]["time"],score=r["score"],smt=smt,
                        shared=smt and bool(set(x)&set(y)),first=x,second=y)
    return dict(answer,signal=q["signal"],step=step,first_price=first,second_price=second)


def packet(fw,r,benchmark):
    """Native chart lows, highs and closes from the flush through MSB, no next quote."""
    step = r["t"]-r["plan_time"]
    assert step in (o.FIVE,o.QUARTER,2*o.QUARTER,2*H,4*H)
    at,end = r["origin"],r["t"]
    assert at%step==end%step==0 and r["msb"]==end
    with fw.connect(o.RUNTIME,r["symbol"]) as db:
        raw = fw._read(db,r["symbol"],"5m",o.FIVE,at,end)
    bars = fw.aggregate_5m_candles(raw,step//o.FIVE)
    def bar(v,stamp):
        return dict(time=stamp,high=v["high"],low=v["low"],close=v["close"])
    btc = [bar(b,b["time"]) for b in benchmark if at//1000-10800<=b["time"]<=end//1000-3600]
    return dict(symbol=r["symbol"],step=step//1000,signal=end//1000,
                bars=[bar(v,v["time"]//1000) for v in bars],benchmark=btc)


def packets(observed):
    """Run the pinned read-only desk adapter in its original environment."""
    _,fw,_ = o.load_adapter()
    grouped = defaultdict(list)
    for k,r in observed.items():
        if r["model"]=="M4-A":
            grouped[pace.week_window(r["t"])["start"]].append(k)
    queries = {}
    for start,keys in sorted(grouped.items()):
        cut = max(observed[k]["t"] for k in keys)
        btc = fw.Prefix(o.RUNTIME,BTC,start,cut).advance(cut)["h"]
        assert all(b["time"]-a["time"]==3600 for a,b in zip(btc,btc[1:]))
        for k in keys:
            queries[k] = packet(fw,observed[k],btc)
    return queries


def audit(observed,exe):
    selected = {k:{field:r[field] for field in ("model","symbol","t","msb","origin","plan_time")}
                for k,r in observed.items() if r["model"]=="M4-A"}
    wire = subprocess.check_output([o.ROOT/".venv/bin/python","-m",__spec__.name,"--packets"],
                                  input=json.dumps(selected,allow_nan=False).encode())
    queries = json.loads(wire)
    assert queries.keys()==selected.keys()
    payload = json.dumps(list(queries.values()),allow_nan=False,separators=(",",":")).encode()
    answers = json.loads(subprocess.check_output([exe],input=payload))
    assert len(answers)==len(queries)
    proofs = {k:verify(queries[k],observed[k],a) for k,a in zip(queries,answers)}
    return proofs,hashlib.sha256(payload).hexdigest()


def cell(tickets,keys):
    return {label:dict(n=len(group),win=sum(t["net_r"]>0 for t in group),net_r=sum(t["net_r"] for t in group))
            for label,group in chain.cc.groups([t for t in tickets if t["event"] in keys])}


def main(root):
    out = root/"okx26-mac-smt-anchor.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = pace.load()
    sources = pace.feeds(result)
    fw = o.SOURCE/"playbook_forward.py"
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,NATIVE,pace.__file__,pace.payoff.q.__file__,
                              chain.__file__,chain.cc.__file__,c.__file__,fw,o.ROOT/"yoyo/monitor/full_history_store.py"])})
    with tempfile.TemporaryDirectory() as directory:
        exe = build(Path(directory))
        for name in chain.WINDOWS:
            book,prior,market,grid = start(name)
            actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
            observed = pace.rows(name,sources,actual.keys())
            proofs,digest = audit(observed,exe)
            pace.reconcile(name,actual,observed,grid,market)
            shared = {k for k,v in proofs.items() if v["shared"]}
            distinct = {k for k,v in proofs.items() if v["smt"] and not v["shared"]}
            outlier = proofs.keys()-shared-distinct
            record = pace.payoff.q.audit(name,book,prior,market,grid,actual.keys()-shared)
            record.update(proofs=proofs,query_sha=digest,counts=dict(Counter(v["step"] for v in proofs.values())),
                          cells={k:cell(book["tickets"],items) for k,items in
                                 (("shared",shared),("distinct",distinct),("no_smt",outlier))})
            result["periods"][name] = record
            print(name,len(proofs),len(shared),len(distinct),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__" and sys.argv[1:]==["--packets"]:
    json.dump(packets(json.load(sys.stdin)),sys.stdout,allow_nan=False,separators=(",",":"))
elif __name__=="__main__":
    main(Path(sys.argv[1]))
