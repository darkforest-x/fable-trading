"""Compare calendar capacity by VectorBT, reusing audited Nautilus receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_seat_scan <directory>
Only the loader uses the native environment. The isolated VectorBT subprocess
scans chronological account weights and risk on signed five-minute tapes.
No candles are matched, and no terminal return is used to choose a position.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_failed_anchor as rule

policy,chain,c,o,p = rule.policy,rule.chain,rule.c,rule.o,rule.p
frozen = rule.frozen
VBT = Path.home()/".local/bin/vectorbt-python"
MODULE = "yoyo.research_workspace.spike_goal.mac_seat_scan"
LIMITS = (2,4,6,10,0)
BUDGET = .02
MAX_DD = .501
EPS = 1.e-9
FIELDS = ("gross","fees","friction","funding","net")


def dollars(nav,used,exposure,price,distance):
    """Risk at the original stop of each still-open half, before the next fill."""
    assert nav>0 and price>0 and distance>0 and min(used,exposure)>=-EPS
    standalone = min(c.RISK,c.CAP*distance/price)
    requested = min(nav*standalone,max(0.,3.*nav-exposure)*distance/price)
    amount = min(requested,max(0.,BUDGET*nav-used))
    return (amount if amount>EPS else 0.),requested,standalone


def allocate(rows,tape,size,limit):
    """Scale signed native changes once per quote. Only index i is read for sizing.

    Each tape holds change in marked PnL per unit of base equity, gross notional
    per unit and outstanding fraction of original stop risk. Last exits release
    the symbol. A reservation skipped by the payer gate consumes no risk.
    """
    changes,used,gross,count = np.zeros((4,size))
    active,orders,states = {},[],{}
    peak_seats = 0
    for t in rows:
        i,k,s = t["i"],t["event"],t["symbol"]
        active = {coin:z for coin,z in active.items() if z>i}
        if s in active or (limit and len(active)>=limit):
            states[k] = "symbol" if s in active else "capacity"
            continue
        if t["payer"]:
            nav = c.CAPITAL+float(changes[:i+1].sum())
            risk,want,base = dollars(nav,used[i],gross[i],t["price"],t["risk"])
            if risk==0:
                states[k] = "risk" if BUDGET*nav-used[i]<=EPS else "margin"
                continue
            assert risk+used[i]<=BUDGET*nav+EPS
            orders.append(dict(event=k,i=i,nav=nav,risk=risk,wanted=want,
                               initial_share=(risk+used[i])/nav,units=risk/t["risk"]))
            path = tape[t["offset"]:t["offset"]+t["last"]-i+1]
            span = slice(i,t["last"]+1)
            changes[span] += (risk/base)*path[:,0]
            gross[span] += (risk/base)*path[:,1]
            used[span] += risk*path[:,2]
            count[i:t["last"]] += 1
            states[k] = "funded"
        else:
            states[k] = "virtual"
        active[s] = t["last"]
        peak_seats = max(peak_seats,len(active))
    return (c.CAPITAL+changes.cumsum(),used,gross,count),orders,states,peak_seats


def pack_rows(items,eligible,market,grid):
    """Transport standalone native valuation, never order selections or future rankings."""
    rows,arrays = [],[]
    offset = 0
    for t in sorted(items,key=frozen.exact.limit.order):
        row = {k:t[k] for k in ("i","last","symbol","event","price","risk","score","model")}
        assert t["time"]==grid[t["i"]] and len(t["legs"])==2
        paid = row["event"] in eligible
        rows.append(dict(row,payer=paid,offset=offset,
                         pnl={f:sum(leg[f] for leg in t["legs"])*.5 for f in FIELDS}))
        if not paid:
            continue
        marks = frozen.exact.limit.hull.signed(t,market,grid)
        exposure = frozen.exact.limit.rank.exposure(t,market)
        halves = np.zeros(len(marks))
        for leg in t["legs"]:
            halves[:leg["j"]-t["i"]] += .5
        assert halves[0]==1 and halves[-1]==0 and len(exposure)==len(marks)-1
        arrays.append(np.column_stack([np.diff(marks,prepend=0.),np.r_[exposure,0.],halves]))
        offset += len(marks)
    return rows,np.vstack(arrays)


def check_seats(rows,states,limit,exe):
    """Check funding shadow and chronological seat collisions with the Mac observer."""
    updates = []
    for r in rows:
        k = r["event"]
        if states[k] in ("risk","margin"):
            continue
        info = dict(event=k,symbol=r["symbol"])
        updates.extend([dict(info,time=r["i"],kind=1,score=r["score"]),
                        dict(info,time=r["last"],kind=0)])
    updates.sort(key=lambda t:(t["time"],t["kind"],-t.get("score",0),t["event"]))
    data = json.dumps(dict(slots=limit or len(rows),events=updates),allow_nan=False).encode()
    actual = json.loads(subprocess.check_output([exe],input=data))
    assert actual==[states[u["event"]] in ("funded","virtual") for u in updates if u["kind"]]


def prefix(rows,tape,grid,limit,full,orders,states):
    """Remove later quotes and clip all future PnL/size history, including open trades."""
    cut = len(grid)//2
    partial,paths,offset = [],[],0
    for t in rows:
        i=t["i"]
        if i>cut:
            continue
        z = min(t["last"],cut+1)
        partial.append(dict(t,last=z,offset=offset,pnl=None))
        if t["payer"]:
            piece = tape[t["offset"]:t["offset"]+min(z,cut)-i+1]
            if z>cut:
                piece = np.vstack([piece,np.zeros((1,3))])
            paths.append(piece)
            offset += len(piece)
    out,book,why,_ = allocate(partial,np.vstack(paths) if paths else np.zeros((0,3)),cut+2,limit)
    assert book==[t for t in orders if t["i"]<=cut]
    assert why=={t["event"]:states[t["event"]] for t in partial}
    for first,whole in zip(out,full):
        np.testing.assert_allclose(first[:cut+1],whole[:cut+1],atol=1.e-9,rtol=0)


def scan(rows,tape,grid,seat):
    import vectorbt as vbt
    import pandas as pd
    details = {}
    def evaluate(clock,slots):
        limit = int(slots)
        curves,orders,states,peak = allocate(rows,tape,len(clock),limit)
        assert limit not in details
        details[limit] = (orders,states,peak)
        return tuple(v[:,None] for v in curves)
    scan_grid = vbt.IndicatorFactory(input_names=["clock"],param_names=["slots"],
             output_names=["balance","initial","nominal","positions"]).from_apply_func(evaluate)
    result = scan_grid.run(pd.Series(grid),list(LIMITS))
    nav = result.balance
    assert tuple(nav.columns)==LIMITS
    returns = nav.vbt.to_returns().vbt.returns(freq="5min")
    drawdowns = -returns.max_drawdown()
    total = returns.total()
    index = {t["event"]:t for t in rows}
    accounts = {}
    for limit in LIMITS:
        key = str(limit) if limit else "unlimited"
        orders,states,seats = details[limit]
        curves = [v[limit].to_numpy() for v in (nav,result.initial,result.nominal,result.positions)]
        balance,risk,nominal,positions = curves
        assert balance[0]==c.CAPITAL and balance.min()>0 and risk[-1]==nominal[-1]==positions[-1]==0
        check_seats(rows,states,limit,seat)
        prefix(rows,tape,grid,limit,curves,orders,states)
        dd,high,low = c.drawdown(balance)
        assert abs(dd-drawdowns[limit])<1.e-9
        assert abs(balance[-1]/c.CAPITAL-1-total[limit])<1.e-9
        for t in orders:
            t["net"] = t["risk"]*index[t["event"]]["pnl"]["net"]
        components = {f:sum(v["risk"]*index[v["event"]]["pnl"][f] for v in orders) for f in FIELDS}
        assert abs(components["net"]-balance[-1]+c.CAPITAL)<1.e-6
        assert abs(components["net"]-components["gross"]+sum(components[k] for k in FIELDS[1:4]))<1.e-6
        accounts[key] = dict(end=float(balance[-1]),max_dd=dd,peak_at=int(grid[high]),trough_at=int(grid[low]),
              trades=len(orders),win=sum(q["net"]>0 for q in orders),components=components,
              max_paid=int(positions.max()),max_seats=seats,max_nominal=float((nominal/balance).max()),
              peak_risk_at_entry=max((q["initial_share"] for q in orders),default=0.),
              peak_marked_ratio=float((risk/balance).max()),clipped=sum(q["risk"]+EPS<q["wanted"] for q in orders),
              status=dict(Counter(states.values())),accepted=orders,decisions=states,
              eth=next((v for v in orders if v["event"]==rule.archive.ETH),None))
    return accounts


def vectorbt(root):
    import vectorbt as vbt
    import pandas as pd
    result = dict(runtime=[sys.version.split()[0],vbt.__version__,np.__version__,pd.__version__],periods={})
    for name in chain.WINDOWS:
        meta = json.loads((root/f"{name}.json").read_bytes())
        groups = {}
        with np.load(root/f"{name}.npz",allow_pickle=False) as tapes:
            for label,values in meta.items():
                groups[label] = scan(values,tapes[label],tapes["grid"],root/"seat")
        result["periods"][name] = groups
        print(name,[(k,round(v["end"],2),round(v["max_dd"]*100,2)) for k,v in groups["all"].items()],flush=True)
    (root/"scan.gz").write_bytes(c.pack(result))


def verify_original(rows,tape,grid,original):
    """Recompose original booked quantities before imposing the common cap."""
    marks = np.zeros(len(grid))
    index = {v["event"]:v for v in rows}
    for fill in original["accepted"]:
        t = index[fill["event"]]
        i,z,off = t["i"],t["last"],t["offset"]
        base = min(c.RISK,c.CAP*t["risk"]/t["price"])
        assert abs(fill["equity"]-c.CAPITAL-marks[:i+1].sum())<1.e-6
        marks[i:z+1] += tape[off:off+z-i+1,0]*fill["risk"]/base
    nav = c.CAPITAL+marks.cumsum()
    assert abs(nav[-1]-original["end"])<1.e-6 and abs(c.drawdown(nav)[0]-original["max_dd"])<1.e-9
    assert abs(nav.max()-original["highest"])<1.e-6


def prepare(folder,name,inputs,daily,labels,known,closed,obs,seat):
    raw,_,broad,market,grid = inputs
    book = policy.weeks.recover(raw,broad,daily["added"])
    _,before,groups,paid = rule.replay(book,labels,closed,market,grid,obs,seat)
    rule.source.early.paired(groups)
    rule.source.early.paired({k:[v for v in items if v["event"] in paid] for k,items in groups.items()})
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    data,tapes,refs = {},dict(grid=np.asarray(grid,dtype=np.int64)),{}
    for label,items in groups.items():
        ref = before[label]
        assert rule.prior.summary(ref)==known[label]["baseline"]
        assert len(ref["virtual"])==known[label]["virtual"]
        rows,tape = pack_rows(items,paid,market,grid)
        verify_original(rows,tape,grid,ref)
        refs[label] = dict(rule.prior.summary(ref),virtual=len(ref["virtual"]))
        data[label],tapes[label] = rows,tape
        adverse = chain.cap.downside(items,alt)
        if any(a is not b for a,b in zip(items,adverse)):
            data[label+"_adverse"],tapes[label+"_adverse"] = pack_rows(adverse,paid,market,grid)
    (folder/f"{name}.json").write_text(json.dumps(data,allow_nan=False,default=lambda x:x.item()))
    np.savez(folder/f"{name}.npz",**tapes)
    return dict(reference=refs,sources=len(labels),ranked=len(groups["all"]),eligible=len(paid))


def main(root):
    out = root/"okx26-mac-seat-scan.json.gz"
    if out.exists():
        raise FileExistsError(out)
    original = p.archive(rule.archive.SOURCE,rule.archive.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    assert result["risk"]==[1000.,2,.01,.75] and result["costs"]==[.0002,.0005,.0005]
    for doc in (original,fixed,daily,base):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for src in map(Path,[c.__file__,policy.shadow.seat.RULE,rule.clock.RULE,rule.prior.__file__,
                         frozen.exact.limit.hull.__file__]):
        assert original["sources"][src.name]==o.sha(src)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    result.update(windows=chain.WINDOWS,inputs=[*original["inputs"],rule.archive.SHA],
                  sources=dict(original["sources"]),risk_cap=BUDGET,limits=LIMITS,uncapped=0,
                  max_dd_exclusive=MAX_DD,reference_risk=result.pop("risk"))
    files = [__file__,rule.__file__,chain.cap.__file__,policy.shadow.seat.__file__,
             frozen.exact.limit.rank.__file__,chain.__file__]
    result["sources"].update({src.name:o.sha(src) for src in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs,seat = rule.clock.build(folder),policy.shadow.seat.build(folder)
        for name in chain.WINDOWS:
            item = prepare(folder,name,start(name),daily["periods"][name],base["periods"][name]["proof"],
                           original["periods"][name],closed,obs,seat)
            result["periods"][name] = item
            print(name,"original",item["reference"]["all"]["end"],flush=True)
        subprocess.run([VBT,"-m",MODULE,"--vectorbt",folder],check=True)
        import gzip
        output = json.loads(gzip.decompress((folder/"scan.gz").read_bytes()))
    result["scan_runtime"] = output["runtime"]
    for name,groups in output["periods"].items():
        period = result["periods"][name]
        period["accounts"] = {}
        for label in period["reference"]:
            accounts = groups[label]
            stress = groups.get(label+"_adverse",accounts)
            for key,a in accounts.items():
                a["stress"] = {f:stress[key][f] for f in ("trades","win","end","max_dd")}
            period["accounts"][label] = accounts
        eligible = {k:v["end"] for k,v in groups["all"].items() if v["max_dd"]<MAX_DD}
        period["winners"] = [k for k,v in eligible.items() if abs(v-max(eligible.values()))<1.e-7]
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    if sys.argv[1]=="--vectorbt":
        vectorbt(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))
