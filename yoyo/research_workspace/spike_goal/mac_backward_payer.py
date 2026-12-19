"""Replay the fixed daily payer policy, first on known winter then on the earlier half.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_backward_payer <directory> [receipt SHA]
No receipt digest runs the reference audit only. All fills come from registered
NautilusTrader books. Only the calendar and corresponding market inputs change.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from . import after_m1 as chain
from . import capital as c
from . import mac_backward_receipts as rec
from . import mac_cross_reclaim as cross
from . import mac_m2_echo as echo
from . import mac_middle_seat as middle
from . import mac_native_traps_capital as baseline
from . import mac_peer_majority as peers
from . import mac_preserve_watch as frozen
from . import mac_prior_funding as funds
from . import mac_prior_payer as payer
from . import mac_reclaim_calendar as calendar
from . import mac_relative_day as relative
from . import mac_seat_at_close as seat
from . import mac_slow_charts as slow
from . import mac_watch_payer as policy
from . import mac_watch_weeks as weeks
from . import observe as o
from . import peers as p

CONTEXT = "6840a1abfcdb2c76d46325219fff32a43920bc788788b86c9272ab534c32465c"
SOURCE = p.ROOT/"exp-spike-mac-backward-receipts-okx26-20261219-v1"/"okx26-mac-backward-receipts.json.gz"
REFERENCE = "winter"
RULES = dict(cross=cross,mid=calendar.mid,peers=peers,seat=seat,funding=funds,payer=payer)
WINDOWS = {REFERENCE:chain.WINDOWS[REFERENCE],**rec.BASE.WINDOWS}


def compile_rules(root):
    out = {}
    for key,module in RULES.items():
        folder = root/key
        folder.mkdir()
        out[key] = module.build(folder)
    return SimpleNamespace(**out)


def midpoint(name,fixed,rows,sweeps,grid,exe):
    """Use the latest strictly earlier single H1 crossing within the same expiry."""
    chart = echo.weekly(fixed)
    run = rec.BASE.scope.scoped(cross.cross.watches,chain=SimpleNamespace(WINDOWS=WINDOWS))
    watches = run(name,rows,{b["feed_sha"]:b for b in sweeps},grid)
    linked,aliases = cross.cross.earlier.links(watches,chart)
    actual = {t["event"]:t for t in chart["tickets"] if not t["draw"]}
    asks = {}
    for b in rows:
        if b["period"]!=name:
            continue
        for r in b["rows"]:
            k = r["event"]
            if k not in linked or "levels" not in r:
                continue
            assert k not in asks and r["t"]+o.FIVE==actual[k]["time"]
            w = watches[linked[k]]
            asks[k] = dict(cross.query(r,w),upper=w["upper"])
    assert asks.keys()==linked.keys()
    low = peers.old.invoke(exe.cross,list(asks.values()))
    high = peers.old.invoke(exe.mid,list(asks.values()))
    parents = {}
    for (k,q),bottom,mid in zip(asks.items(),low,high):
        assert bottom==(q["close"]>=q["bottom"])
        assert mid==(q["close"]>=(q["bottom"]+q["upper"])*.5)
        if bottom and mid:
            parents[k] = linked[k]
    return chart,dict(parents=parents,aliases=aliases,linked=linked,events=len(watches),queries=asks)


def votes(broad,packets,market,grid,exe):
    """Reproduce peer M3 majority and the unfiltered shadow book at the signal close."""
    queries,proof = [],{}
    for t in broad["tickets"]:
        if not t["draw"]:
            stamp = int(grid[t["i"]-1])
            assert stamp==t["time"]-o.FIVE
            q,v = peers.query(t["symbol"],t["side"],stamp,packets)
            queries.append(q)
            proof[t["event"]] = v
    assert peers.old.invoke(exe.peers,queries)==[v["keep"] for v in proof.values()]
    aligned,ids = seat.prior.select(broad,proof)
    selected = [t for t in broad["tickets"] if not t["draw"] and t["event"] in aligned]
    shadow = c.allocate(selected,market,grid)
    events = seat.messages(selected,ids,grid)
    status = seat.check(events,shadow,exe.seat)
    cut = int(grid[len(grid)//2])
    assert seat.check([e for e in events if e["time"]<=cut],shadow,exe.seat)=={
        k:v for k,v in status.items() if v["signal"]<=cut}
    assert ids==status.keys()
    return middle.recover(broad,status),dict(aligned=len(aligned),proof=status)


def append(base,broad,ids,prefix):
    def accept(t):
        return t["event"] in ids
    book,record = rec.half.add.merge(base,broad,accept,prefix=prefix,verify=rec.half.audit)
    assert len(ids)==len(record["aliases"])+len(record["copies"])+len(record["added"])
    return book,record


def settle(book,market,grid,rates,exe):
    """Keep all original virtual seats, assigning capital only after the prior-rate gate."""
    tape = funds.timeline(book["tickets"],market,grid,rates,int(grid[288]))
    proof = {k:payer.project(v) for k,v in funds.replay(tape,exe.funding).items()}
    assert peers.old.invoke(exe.payer,list(proof.values()))==[v["keep"] for v in proof.values()]
    eligible = policy.shadow.labels(book,proof)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    accounts = {}
    for label,items in chain.cc.groups(book["tickets"]):
        ref = chain.fv.value(items,alt,market,grid)
        paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in items}
        ref["bound"] = chain.mk.compute(items,paths)
        accounts[label] = policy.finance(items,eligible,ref,alt,market,grid,exe.seat)
    return dict(accounts=accounts,proof=proof,eligible=sorted(eligible))


def run(name,books,rows,sweeps,packets,daily,rates,exe):
    broad = None
    assert list(books)==["standing","weekly","fixed",*rec.PREFIXES]
    for kind in books:
        broad,_ = rec.merge(books,kind,broad)
    market_for = rec.BASE.scope.scoped(chain.old.market_for,h=SimpleNamespace(WINDOWS=WINDOWS))
    market,grid = market_for(name,dict(instruments=chain.instruments(*books.values())),rates)
    assert grid[288]==WINDOWS[name][0] and grid[-1]==WINDOWS[name][1]
    rec.half.pool.verify_marks(broad,market,grid)
    chart,mid = midpoint(name,books["fixed"],rows,sweeps,grid,exe)
    core,mid["copies"] = chain.extend(books["standing"],chart,mid["parents"])
    m4,peer = votes(broad,packets,market,grid,exe)
    core,peer["selection"] = append(core,broad,m4,middle.PREFIX)
    assert middle.joined(chain.extend(books["standing"],chart,mid["parents"])[0],broad,
                         peer["selection"]["added"])==core
    lookup = weeks.watch.calendar(daily)
    proof = weeks.watch.qualify(broad["tickets"],lookup,grid)
    full,additions = append(core,broad,set(proof),weeks.watch.PREFIX)
    assert full==weeks.recover(core,broad,additions["added"])
    result = settle(full,market,grid,rates,exe)
    return dict(result,mid=mid,peer=peer,daily=dict(additions,proof=proof))


def known(exe):
    """Reconstruct every historical decision path from receipts, before reading prior returns."""
    inputs = []
    def archive(path,sha):
        inputs.append(sha)
        return p.archive(path,sha)
    name = REFERENCE
    books = {}
    for kind,path,sha in [
        ("standing",chain.early.EARLY/"okx26-early-history-capital.json.gz",chain.early.LEDGER),
        ("weekly",chain.HIST/"okx26-early-week-capital.json.gz",rec.fixed.mid.EARLY),
        ("fixed",rec.union.ROOT/"okx26-early-mac.json.gz",rec.union.SHA),
        ("two",rec.half.summer.SOURCE,rec.half.POOL),
        ("half",rec.hour.pace.diag.SOURCE,rec.hour.pace.SOURCE),
        ("four",rec.hour.H4,rec.hour.LEDGER),("hour",slow.INPUT,slow.DIGEST),
        ("five",relative.m.M5,relative.LEDGER)]:
        data = archive(path,sha)
        books[kind] = data["early" if kind in rec.PREFIXES else "periods"][name]
    rates = archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    rows = archive(rec.fixed.FOLDER/"okx26-early-single.json.gz",rec.fixed.FEED)["batches"]
    sweeps = archive(cross.ROOT/"okx26-mac-first-cross.json.gz",cross.FEED)["batches"]
    votes = archive(peers.old.old.BASE/"okx26-peer-cloud.json.gz",peers.old.old.VOTES)
    packets = {k:votes["packets"][v] for k,v in votes["windows"][name].items()}
    watch = archive(weeks.SOURCE,weeks.SHA)
    current = run(name,books,rows,sweeps,packets,watch["daily"]["watch"],rates,exe)
    assert current["mid"]["parents"]==archive(calendar.INPUT,calendar.DIGEST)["periods"][name]["parents"]
    assert current["peer"]["proof"]==archive(middle.SOURCE,middle.DIGEST)["periods"][name]["proof"]
    assert current["peer"]["selection"]["added"]==archive(baseline.SOURCE,baseline.DIGEST)["periods"][name]["added"]
    assert all(current["daily"][k]==watch["periods"][name][k] for k in ("proof","added","aliases","copies"))
    target = archive(frozen.SOURCE,frozen.SHA)["periods"][name]
    assert all(current[k]==target[k] for k in ("eligible","proof"))
    assert current["accounts"].keys()==target["accounts"].keys()
    summary = {}
    for k,value in current["accounts"].items():
        ref = target["accounts"][k]
        for field in value:
            if field=="impact":
                # Sums over unordered sets are not bitwise portable across Python processes.
                assert all(abs(v-ref[field][key])<1.e-8 if isinstance(v,float) else v==ref[field][key]
                           for key,v in value[field].items())
            else:
                assert value[field]==ref[field],(k,field)
        summary[k] = {field:value[field] for field in ("end","trades","max_dd","win")}
    print("verified archived decisions",len(current["proof"]),summary,flush=True)
    return inputs,dict(accounts=summary,events=len(current["proof"]),eligible=len(current["eligible"]))


def main(root,digest=None):
    out = root/"okx26-mac-backward-payer.json.gz"
    if out.exists():
        raise FileExistsError(out)
    with tempfile.TemporaryDirectory() as directory:
        exe = compile_rules(Path(directory))
        inputs,verified = known(exe)
        if digest is None:
            return
        prior,ledger,engine = rec.inputs()
        context = p.archive(rec.SOURCE,CONTEXT)
        receipts = p.archive(SOURCE,digest)
        assert receipts["inputs"]==engine["inputs"]+[CONTEXT]
        assert all(receipts[k]==engine[k] for k in ("sources","versions","risk","costs","seed","windows"))
        packets = {b["week"]:b for b in context["peers"]["batches"]}
        assert len(packets)==len(context["peers"]["batches"])
        value = run(rec.NAME,receipts["books"],context["fixed"]["batches"],context["cross"]["batches"],
                    packets,ledger["daily"]["watch"],prior["funding"],exe)
    files = [__file__,rec.__file__,policy.__file__,weeks.__file__,weeks.watch.__file__,echo.__file__,
             policy.shadow.__file__,baseline.__file__,middle.__file__,chain.__file__,chain.cap.__file__,
             chain.fv.__file__,chain.old.__file__,chain.cc.__file__,chain.mk.__file__,c.__file__,cross.cross.__file__,
             cross.cross.earlier.__file__,peers.old.__file__,seat.prior.__file__,peers.old.peer.__file__]
    for module in RULES.values():
        files.extend((module.__file__,module.RULE))
    sources = {f.name:o.sha(f) for f in map(Path,files)}
    assert all(sources[k]==prior["policy_sources"][k] for k in sources.keys() & prior["policy_sources"].keys())
    record = dict(engine,inputs=receipts["inputs"]+[digest]+inputs,sources=sources,reference=verified,
                  reference_window=WINDOWS[REFERENCE],periods={rec.NAME:value},
                  swift=subprocess.check_output(["swiftc","--version"],text=True))
    with out.open("xb") as stream:
        stream.write(c.pack(record))
    for k,a in value["accounts"].items():
        print(k,a["trades"],a["win"],round(a["end"],2),round(100*a["max_dd"],2),flush=True)


if __name__=="__main__":
    main(Path(sys.argv[1]),*sys.argv[2:])
