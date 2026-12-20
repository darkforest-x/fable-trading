"""Mac V6.0. Size at visible quotes, never rank opportunities by future payout.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_risk <directory>
Add --cushion before the directory for the separately registered drawdown response.
Use --parity instead to remove the individual nominal cap.
Use --opening to halve the request only when no funded position remains.
Use --fractions for the pooled comparison across opening sizes in eighths.
Prepare the frozen native cashflows and run the parameter grid exclusively in
the isolated VectorBT environment. Lock selection before later account scans.
"""
import argparse
from collections import Counter
import gzip
import json
from math import fsum,log
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_seat_scan as src

c,o,p,chain = src.c,src.o,src.p,src.chain
rule,policy,frozen = src.rule,src.policy,src.frozen
RULE = Path(__file__).with_name("radar")/"MacV6Risk.swift"
SOURCE = p.ROOT/"exp-spike-mac-seat-scan-okx26-20261220-v1"/"okx26-mac-seat-scan.json.gz"
SHA = "7721dc513113ace5d43a06881376159fde09f667801518689e69a145a338bc32"
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_risk"
EARLIER = ("winter","summer","preceding")
LATER = ("primary","recent")
SCALES = tuple(range(1,21))
TARGET = 100000.
VARIANTS = {
    "risk":"fixed current equity",
    "cushion":"max(0, 2 * current equity - high water)",
    "parity":"initial stop risk, individual nominal cap disabled",
    "opening":"half request when there is no funded risk",
    "fractions":"first funded request from 1/8 to 8/8, later requests unchanged",
}
EIGHTHS = {f"{i}/8":i for i in range(1,9)}
FIXED_SHA = "3d485ed1ec59bb25175b5d75af1f3fd2ed864041be721f88ec4b57610c03f8dc"
CACHED = {
    "4/8":("opening","6b84d0f3cb64d0a017f6cc6adbae851c704bc9a9f3f6c635c8c77c83b36bf6e8"),
    "8/8":("risk",FIXED_SHA),
}


def swift(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacV6Risk].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.budget }))
""")
    path = folder/"risk"
    subprocess.run(["swiftc","-O",RULE,bridge,"-o",path],check=True)
    return path


def identifier(slots,scale):
    return f"{slots or 'unlimited'}x{scale}"


def pick(earlier):
    """Only use full completed prior halves. No overlapping window may enter."""
    assert set(earlier)==set(EARLIER)
    groups = [earlier[n]["all"] for n in EARLIER]
    assert all(g.keys()==groups[0].keys() for g in groups)
    scores = {}
    for k,v in groups[0].items():
        if all(g[k]["end"]>0 and g[k]["max_dd"]<src.MAX_DD for g in groups):
            scores[k] = (fsum(log(g[k]["end"]/c.CAPITAL) for g in groups)/len(groups),
                         -v["scale"],-(v["slots"] or sys.maxsize),
                         -EIGHTHS.get(k.partition("@")[0],8))
    return max(scores,key=scores.get) if scores else None


def weights(rows,tape,n,slots,scale,observer=None,variant="risk",*,second_eligible=None,no_relay=False):
    """Apply one scale to all four V5.0 constraints. Only current marks size entries."""
    assert variant in EIGHTHS or (variant in VARIANTS and variant!="fractions")
    eighths = EIGHTHS.get(variant,4 if variant=="opening" else None)
    cushion = variant=="cushion"
    assert scale in SCALES and slots in src.LIMITS
    if no_relay and (slots!=2 or second_eligible is not None):
        raise ValueError("No-relay requires two seats and excludes other admission gates")
    cash,used,nominal = np.zeros((3,n))
    second_until = -1
    active,status,fills = {},{},[]
    peak,prior,first = c.CAPITAL,c.CAPITAL,0
    for row in rows:
        key,s,i = row["event"],row["symbol"],row["i"]
        active = {k:z for k,z in active.items() if z>i}
        if s in active or (slots and len(active)>=slots):
            status[key] = "symbol" if s in active else "capacity"
            continue
        concurrent = used[i]>src.EPS
        if not row["payer"] or i<second_until or (second_eligible is not None and concurrent
                                                 and not second_eligible[key]):
            status[key] = "virtual"
            active[s] = row["last"]
            continue
        if cushion:
            # Finalize only earlier closes. Same-batch entries may change cash[i].
            if first<i:
                past = prior+np.cumsum(cash[first:i])
                peak,prior,first = max(peak,float(past.max())),float(past[-1]),i
            equity = prior+float(cash[i])
            peak = max(peak,equity)
        else:
            equity = c.CAPITAL+float(cash[:i+1].sum())
        if equity<=0:
            break
        price,distance = row["price"],row["risk"]
        sizing = max(0.,2.*equity-peak) if cushion else equity
        if sizing>0:
            basis = sizing*scale
            risk,_,base = src.dollars(basis,used[i],nominal[i],price,distance)
            if variant=="parity":
                # Keep the immutable unit tape denominator even for tight stops.
                requested = min(c.RISK*basis,max(0.,3.*basis-nominal[i])*distance/price)
                amount = min(requested,max(0.,src.BUDGET*basis-used[i]))
                risk = amount if amount>src.EPS else 0.
            elif eighths and used[i]<=src.EPS:
                risk *= eighths/8.
                if risk<=src.EPS:
                    risk = 0.
        else:
            risk = 0.
        if observer is not None:
            observer.append((dict(scale=scale,equity=equity,reserved=float(used[i]),
                             nominal=float(nominal[i]),price=price,stopDistance=distance,
                             highWater=peak if cushion else None,parity=variant=="parity",
                             openingEighths=eighths),risk))
        if not risk:
            status[key] = "budget"
            continue
        assert used[i]+risk<=equity*src.BUDGET*scale+1.e-7
        assert risk<=equity*c.RISK*scale+1.e-7
        z,off = row["last"],row["offset"]
        if no_relay and concurrent:
            # Like symbol occupancy, only the arrival of a final exit releases this role.
            second_until = z
        path = tape[off:off+z-i+1]
        segment = slice(i,z+1)
        cash[segment] += (risk/base)*path[:,0]
        nominal[segment] += (risk/base)*path[:,1]
        used[segment] += risk*path[:,2]
        status[key] = "funded"
        active[s] = z
        fills.append(dict(event=key,i=i,equity=equity,risk=risk,units=risk/distance))
    balance = c.CAPITAL+cash.cumsum()
    failed = np.flatnonzero(balance<=0)
    if len(failed):
        j = int(failed[0])
        balance[j:] = 0.
        fills = [f for f in fills if f["i"]<=j]
    return balance,nominal,fills,status


def metrics(rows,nav,nominal,fills,status,slots,scale):
    lookup = {r["event"]:r for r in rows}
    assert len(lookup)==len(rows) and nav[0]==c.CAPITAL
    alive = nav>0
    leverage = float(np.max(nominal[alive]/nav[alive]))
    dd,high,low = c.drawdown(nav)
    out = dict(slots=slots,scale=scale,end=float(nav[-1]),max_dd=dd,high=high,low=low,
               maximum_nominal=leverage,trades=len(fills),insolvent=not bool(alive.all()),
               status=dict(Counter(status.values())))
    if out["insolvent"]:
        assert dd==1 and not nav[-1]
        return out
    pnl = {f:fsum(t["risk"]*lookup[t["event"]]["pnl"][f] for t in fills) for f in src.FIELDS}
    assert abs(pnl["net"]+c.CAPITAL-nav[-1])<max(1.e-5,nav[-1]*1.e-9)
    assert abs(pnl["gross"]-pnl["fees"]-pnl["friction"]-pnl["funding"]-pnl["net"])<max(1.e-5,nav[-1]*1.e-9)
    return dict(out,components=pnl,win=sum(lookup[v["event"]]["pnl"]["net"]>0 for v in fills),
                turnover=fsum(v["units"]*lookup[v["event"]]["price"] for v in fills))


def scan(rows,tape,grid,reference,details,variant="risk"):
    import vectorbt as vbt
    import pandas as pd
    stats = {}
    for limit in src.LIMITS:
        def apply(clock,multiple):
            scale = int(multiple)
            key = identifier(limit,scale)
            nav,nominal,fills,status = weights(rows,tape,len(clock),limit,scale,variant=variant)
            stats[key] = metrics(rows,nav,nominal,fills,status,limit,scale)
            if details is not None:
                details[key] = fills
            if scale==1 and variant=="risk":
                ref = reference[str(limit or "unlimited")]
                assert abs(stats[key]["end"]-ref["end"])<1.e-6
                assert abs(stats[key]["max_dd"]-ref["max_dd"])<1.e-9
                assert len(fills)==ref["trades"]
                if "accepted" in ref:
                    assert [(v["event"],v["risk"]) for v in fills]==[
                        (v["event"],v["risk"]) for v in ref["accepted"]]
            return nav[:,None]
        scan_grid = vbt.IndicatorFactory(input_names=["clock"],param_names=["scale"],
                           output_names=["balance"]).from_apply_func(apply)
        nav = scan_grid.run(pd.Series(grid),list(SCALES)).balance
        assert tuple(nav.columns)==SCALES
        good = nav.columns[(nav>0).all(axis=0)]
        returns = nav[good].vbt.to_returns().vbt.returns(freq="5min")
        ratios,drawdowns = returns.total(),-returns.max_drawdown()
        for mult in good:
            result = stats[identifier(limit,mult)]
            assert abs(drawdowns[mult]-result["max_dd"])<1.e-8
            assert abs(ratios[mult]+1-result["end"]/c.CAPITAL)<max(1.e-7,abs(ratios[mult])*1.e-9)
    return stats


def audit(rows,tape,grid,key,expected,exe,seat,variant="risk",*,second_eligible=None,no_relay=False):
    """Physically remove future quotes and marks, then verify Swift sizing."""
    slots,number = key.split("x")
    limit = int(slots) if slots!="unlimited" else 0
    scale = int(number)
    checks = []
    nav,_,fills,status = weights(rows,tape,len(grid),limit,scale,checks,variant,
                                 second_eligible=second_eligible,no_relay=no_relay)
    assert fills==expected and nav[-1]>0
    src.check_seats(rows,{k:("risk" if v=="budget" else v) for k,v in status.items()},limit,seat)
    values = json.loads(subprocess.check_output([exe],input=json.dumps([x for x,_ in checks]).encode()))
    np.testing.assert_allclose(values,[v for _,v in checks],atol=1.e-8,rtol=1.e-11)
    cut = len(grid)//2
    past,clips,offset = [],[],0
    for t in rows:
        i = t["i"]
        if i>cut:
            continue
        z = min(t["last"],cut+1)
        past.append(dict(t,last=z,offset=offset,pnl=None))
        if t["payer"]:
            piece = tape[t["offset"]:t["offset"]+min(z,cut)-i+1]
            if z>cut:
                piece = np.vstack([piece,np.zeros((1,3))])
            clips.append(piece)
            offset += len(piece)
    prefix = None if second_eligible is None else {r["event"]:second_eligible[r["event"]] for r in past}
    early,_,book,states = weights(past,np.vstack(clips),cut+2,limit,scale,variant=variant,
                                   second_eligible=prefix,no_relay=no_relay)
    assert states=={r["event"]:status[r["event"]] for r in past}
    assert book==[v for v in fills if v["i"]<=cut]
    np.testing.assert_allclose(early[:cut+1],nav[:cut+1],atol=1.e-9,rtol=0)
    return dict(prefix=len(book),swift=len(checks))


def best(group):
    viable = [k for k,a in group.items() if a["max_dd"]<src.MAX_DD and not a["insolvent"]]
    return max(viable,key=lambda k:group[k]["end"]) if viable else None


def pooled_scan(rows,tape,grid,initial,details):
    """Scan new fractions only, with separate equity and reservations per column."""
    combined = {}
    for fraction in EIGHTHS:
        if fraction in CACHED:
            continue
        fills = {} if details is not None else None
        stats = scan(rows,tape,grid,initial,fills,fraction)
        combined.update({fraction+"@"+k:v for k,v in stats.items()})
        if fills is not None:
            details.update({fraction+"@"+k:v for k,v in fills.items()})
    return combined


def merge_cached(outputs,cached,name):
    """Read the current period only. Keep controls independent of the primary clock."""
    for fraction,x in cached.items():
        ref = x["periods"][name]
        assert ref.keys()==outputs.keys()
        for label,group in outputs.items():
            for k,v in ref[label].items():
                key = fraction+"@"+k
                assert key not in group
                group[key] = {f:a for f,a in v.items() if f!="intrabar"}


def vectorbt(root,variant="risk"):
    import vectorbt as vbt
    import pandas as pd
    base = p.archive(SOURCE,SHA)
    cached = {}
    if variant=="fractions":
        for fraction,(kind,digest) in CACHED.items():
            folder = p.ROOT/f"exp-spike-mac-v6-{kind}-okx26-20261220-v1"
            ref = p.archive(folder/f"okx26-mac-v6-{kind}.json.gz",digest)
            assert SHA in ref["inputs"] and tuple(ref["scales"])==SCALES
            assert tuple(ref["slots"])==src.LIMITS and ref["max_dd"]==src.MAX_DD
            assert all(base[k]==ref[k] for k in ("costs","versions","reference_risk","windows"))
            cached[fraction] = ref
    result = dict(runtime=[sys.version.split()[0],vbt.__version__,np.__version__,pd.__version__],
                  periods={},checks={},receipts={})
    for name in EARLIER+LATER:
        if name==LATER[0]:
            result["locked"] = pick(result["periods"])
            print("locked using three earlier periods",result["locked"],flush=True)
        ref = base["periods"][name]["accounts"]
        data = json.loads((root/f"{name}.json").read_bytes())
        outputs,details = {},{}
        with np.load(root/f"{name}.npz",allow_pickle=False) as tapes:
            grid = tapes["grid"]
            for label,rows in data.items():
                adverse = label.endswith("_adverse")
                initial = ref[label.removesuffix("_adverse")]
                if adverse:
                    initial = {k:v["stress"] for k,v in initial.items()}
                args = (rows,tapes[label],grid,initial,details if label=="all" else None)
                outputs[label] = pooled_scan(*args) if cached else scan(*args,variant)
            for label in ref:
                normal,adverse = outputs[label],outputs.pop(label+"_adverse",outputs[label])
                for key,r in normal.items():
                    r["stress"] = {f:adverse[key][f] for f in ("end","max_dd","trades")}
            if cached:
                merge_cached(outputs,cached,name)
                assert all(len(g)==len(EIGHTHS)*len(src.LIMITS)*len(SCALES) for g in outputs.values())
            winner = best(outputs["all"])
            keys = {winner,result.get("locked")}-{None}
            if name in LATER:
                keys.update(k for k,a in outputs["all"].items()
                            if a["end"]>TARGET and a["max_dd"]<src.MAX_DD)
            checks,receipts = {},{}
            lookup = {r["event"]:r for r in data["all"]}
            for key in sorted(keys):
                if outputs["all"][key]["insolvent"]:
                    continue
                mode,config = key.split("@") if cached else (variant,key)
                if key not in details:
                    assert mode in cached
                    a = outputs["all"][key]
                    nav,_,book,_ = weights(data["all"],tapes["all"],len(grid),a["slots"],a["scale"],variant=mode)
                    assert abs(nav[-1]-a["end"])<1.e-6 and len(book)==a["trades"]
                    assert abs(c.drawdown(nav)[0]-a["max_dd"])<1.e-9
                    details[key] = book
                checks[key] = audit(data["all"],tapes["all"],grid,config,details[key],root/"risk",root/"seat",mode)
                receipts[key] = [dict(v,symbol=lookup[v["event"]]["symbol"],
                    net=v["risk"]*lookup[v["event"]]["pnl"]["net"]) for v in details[key]]
            result["checks"][name],result["receipts"][name] = checks,receipts
        result["periods"][name] = outputs
        print(name,winner,round(outputs["all"][winner]["end"],2),flush=True)
    (root/"result.gz").write_bytes(c.pack(result))


def ranges(inputs,root,name):
    """Post-scan stress inputs only. Recheck every close against the native market."""
    _,_,_,market,grid = inputs
    series,hashes = {},{}
    for s,(price,rates) in market.items():
        offset = int(np.flatnonzero(np.isfinite(price))[0])
        start = int(grid[offset])+288*o.FIVE
        frame,digest = c.bars(s,start,int(grid[-1]))
        assert np.array_equal(frame.close.values,price[offset:])
        assert np.array_equal(frame.index.as_unit("ms").asi8,grid[offset:])
        series[s] = np.column_stack([np.pad(frame.low.values,(offset,0),constant_values=np.nan),
                                      np.pad(frame.high.values,(offset,0),constant_values=np.nan),price,rates])
        hashes[s] = digest
    np.savez(root/f"{name}-stress.npz",**series)
    return hashes


def intrabar(nav,receipts,lookup,ohlc):
    """Stress positions open before each M5 bar against both extrema, even on exit.

    Combine all coins' adverse wicks. Charge possible funding debits and allow
    favorable funding credits. Overlay the actual post-exit and entry NAV.
    This is deliberately pessimistic, not a reconstruction of mark prices.
    """
    low,high = np.zeros((2,len(nav)))
    for order in receipts:
        t = lookup[order["event"]]
        s,i = t["symbol"],t["i"]
        for z in t["release"]:
            if z<=i:
                continue
            span = slice(i+1,z+1)
            data = ohlc[s]
            start = data[i:z,2]
            a,b,close,rate = data[span].T
            assert np.isfinite(data[i:z+1]).all()
            side = t["side"]
            unit = order["units"]*.5
            shock = unit*side*((a if side>0 else b)-start)
            rally = unit*side*((b if side>0 else a)-start)
            flow = unit*side*close*rate
            low[span] += np.minimum(0.,shock)-np.maximum(0.,flow)
            high[span] += np.maximum(0.,rally)-np.minimum(0.,flow)
    start = np.r_[c.CAPITAL,nav[:-1]]
    floor = np.minimum(nav,start+low)
    ceiling = np.maximum(nav,start+high)
    worst = 1.-floor/np.maximum.accumulate(ceiling)
    return dict(wick_dd=float(worst.max()),minimum=float(floor.min()),trough=int(worst.argmax()))


def main(root,variant="risk"):
    if variant not in VARIANTS:
        raise ValueError("Unknown sizing experiment")
    out = root/f"okx26-mac-v6-{variant}.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(SOURCE,SHA)
    assert prior["sources"][Path(src.__file__).name]==o.sha(Path(src.__file__))
    original = p.archive(rule.archive.SOURCE,rule.archive.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    assert result["risk"]==prior["reference_risk"]
    assert all(result[k]==prior[k] for k in ("versions","costs"))
    assert max(chain.WINDOWS[k][1] for k in EARLIER)<=min(chain.WINDOWS[k][0] for k in LATER)
    result.update(windows=chain.WINDOWS,inputs=[*prior["inputs"],SHA],sources=dict(prior["sources"]),
                  scales=SCALES,slots=src.LIMITS,max_dd=src.MAX_DD,target=TARGET,stress_bars={},
                  reference_risk=result.pop("risk"))
    result["sources"].update({v.name:o.sha(v) for v in (RULE,Path(__file__))})
    if variant!="risk":
        baseline = FIXED_SHA
        old = p.archive(p.ROOT/"exp-spike-mac-v6-risk-okx26-20261220-v1"/"okx26-mac-v6-risk.json.gz",baseline)
        assert all(tuple(old[k])==tuple(result[k]) for k in ("scales","slots","costs","versions","reference_risk"))
        result["inputs"].append(baseline)
        result["sizing"] = VARIANTS[variant]
        if variant=="fractions":
            result["inputs"].append(CACHED["4/8"][1])
            result["eighths"] = EIGHTHS
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs,seat = rule.clock.build(folder),policy.shadow.seat.build(folder)
        swift(folder)
        for name in EARLIER+LATER:
            inputs = start(name)
            prep = src.prepare(folder,name,inputs,daily["periods"][name],base["periods"][name]["proof"],
                               original["periods"][name],closed,obs,seat)
            assert prep["reference"]==prior["periods"][name]["reference"]
            if name in LATER:
                result["stress_bars"][name] = ranges(inputs,folder,name)
                raw,_,broad,_,_ = inputs
                book = policy.weeks.recover(raw,broad,daily["periods"][name]["added"])
                info = {v["event"]:dict(i=v["i"],symbol=v["symbol"],side=v["side"],
                        release=[leg["j"] for leg in v["legs"]]) for v in book["tickets"] if not v["draw"]}
                (folder/f"{name}-legs.json.gz").write_bytes(c.pack(info))
            print("checked V5",name,flush=True)
        subprocess.run([src.VBT,"-m",MODULE,"--vectorbt",folder]+([] if variant=="risk" else ["--"+variant]),check=True)
        result.update(json.loads(gzip.decompress((folder/"result.gz").read_bytes())))
        for name in LATER:
            lookup = json.loads(gzip.decompress((folder/f"{name}-legs.json.gz").read_bytes()))
            with np.load(folder/f"{name}-stress.npz",allow_pickle=False) as payload:
                bars = dict(payload)
            groups = json.loads((folder/f"{name}.json").read_bytes())
            with np.load(folder/f"{name}.npz",allow_pickle=False) as data:
                grid,tape = data["grid"],data["all"]
            for key,orders in result["receipts"][name].items():
                a = result["periods"][name]["all"][key]
                nav = np.full(len(grid),0.)
                rows = {t["event"]:t for t in groups["all"]}
                for v in orders:
                    t = rows[v["event"]]
                    i,z,off = t["i"],t["last"],t["offset"]
                    coeff = min(c.RISK,c.CAP*t["risk"]/t["price"])
                    nav[i:z+1] += tape[off:off+z-i+1,0]*(v["risk"]/coeff)
                nav = c.CAPITAL+nav.cumsum()
                assert abs(nav[-1]-a["end"])<1.e-6
                a["intrabar"] = intrabar(nav,orders,lookup,bars)
                assert a["intrabar"]["wick_dd"]>=a["max_dd"]-1.e-9
    with out.open("xb") as stream:
        stream.write(c.pack(result))


def parse_args(args):
    parser = argparse.ArgumentParser()
    parser.add_argument("--vectorbt",action="store_true",help=argparse.SUPPRESS)
    group = parser.add_mutually_exclusive_group()
    for name,description in VARIANTS.items():
        group.add_argument("--"+name,dest="variant",action="store_const",const=name,help=description)
    parser.set_defaults(variant="risk")
    parser.add_argument("directory",type=Path)
    return parser.parse_args(args)


if __name__=="__main__":
    args = parse_args(sys.argv[1:])
    runner = vectorbt if args.vectorbt else main
    runner(args.directory,args.variant)
