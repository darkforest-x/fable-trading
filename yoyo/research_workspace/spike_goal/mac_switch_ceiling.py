"""Bound switching between 27 frozen Mac receipt accounts, with perfect foresight.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_switch_ceiling <directory>
Each policy maintains independent reservations continuously. Rotate cash only
when both paid books are flat, either at contractual week boundaries or on
any close after releases. Preserve signed marks, costs and native quantities.
The interval optimum is diagnostic only. Never persist its trading path.
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import fsum, isclose, prod
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_anchor_miss as saved
from . import mac_version_access as access
from . import observe as o
from . import peers as p

rule,policy = saved.rule,saved.policy
PINS = {
    "relative-day": "dd079eba1e2132e5e1483fcc8458fd86b12d437776f920f7431656fc40b30995",
    "relative-fade": "cedcdc32000e5f7ec3606dac5cdc221db6e6708d7422f28ec14ccb43be4799f1",
    "relative-variance": "6b67cfc20b8dc9d8ce0b00a7afdc2feb1f4ab1418c3506ce6bcb0acafd3ae6bb",
    "rank-change": "66f2793b8398c947702b17d4a9ec4ab252efa3749f7f9e86f39d4989d4a37825",
    "swing-pool": "dafacb3596903397801bda43811bf170f5db3ffcd819fe1c8edbf35836e7e41e",
    "open-votes": "ca62e6a877e7bf44fe96cb1135c0f517a153a59991933fe01b741ba6382f9ea9",
    "marked-votes": "9b8d5bc8e02099e6d41df775c5fdb0d71b23b37d5b3c07c5a676cf1b24057292",
    "room-votes": "d813b83bbc7da29a99f4ca4b4b4d2d1df2208710d2401933f18c49c363787253",
    "peer-first-exit": "04f5620798aea6814afec8d9a1213396a5f35fa2369a95d95052087277ad8e12",
    "opposing-stop": "435277d2fcbd649bc07a1439e230b3bcc3e1d69c2f32e81428884a3346fcbefc",
    "live-runner": "d12beca0c9a185d30a21b4e566ef4d42af7475afbfedc8422368e69bcbec3df4",
    "settled-peers": "1d6d51d4abee9320f131b65cf66af04b4f8eb803e0b466f6eb524f1e4abb6cea",
    "busy-peers": "a82a74428d29a0891e8a8216fb642eb3bfa6cead30dc7982ec43213bd3c5db77",
    "binding-limit": "34d96f4cc3549ee18adc11af972c687e030568daeae8e217d14d79007fab31c0",
    "peer-majority": "4146e215b764c51ff5a8fb82aa763ad06568cb1292f98866160f8faedc86ca78",
    "prior-funding": "1d2a37a675bd8bf14161adaa7fc0378553b3666e57bf07d597b6d439b0179e1d",
    "prior-payer": "5371e6989982976c14225f6b4dc2d102b3ff84f849d7c7d4a1eb0d239597b1b0",
    "payer-shadow": "1f90da7ea032bf3657d3d62caf32c5dabc3614036ca5a432d8cbe289ec50571a",
    "daily-watch": "5c7e3d99636761fa514eab07786b9e80d3bf001a781a035fbc7f0475f40da9f2",
    "watch-payer": "61970e44f959c56c348a778ac75bb7e04f547c3e91165886bcde162ae333dda1",
    "failed-anchor": "c87357811bc6f28c01779d9448ae2b5789bf645ee231948a7979b3e5cf9886cc",
    "watch-coin": "b839aae2f8e2a8a41a67e18f433edfd578fe6d0b5bcf4239781f8ed5b429c827",
}
WIDE = tuple("relative-day relative-fade relative-variance rank-change swing-pool open-votes marked-votes room-votes peer-first-exit opposing-stop live-runner settled-peers busy-peers binding-limit peer-majority".split())
FUNDING = ("prior-funding","prior-payer","payer-shadow")
CLOCKS = ("all","matched","random1","random2")


@dataclass(frozen=True)
class Block:
    lo: int
    hi: int
    end: float
    peak: float
    rows: tuple


def intervals(rows,cuts):
    """Cover each paid [entry, last release) by whole allowed switch periods.

    A cross-week control fill locks adjacent weeks together. Strict overlap
    also locks staggered pairs even when one seat releases in the middle.
    """
    groups = []
    for t in rows:
        lo,hi = t["i"],t["last"]
        assert lo<hi
        if cuts:
            assert cuts[0]<=lo<hi<=cuts[-1]
            lo,hi = cuts[bisect_right(cuts,lo)-1],cuts[bisect_left(cuts,hi)]
        if groups and groups[-1][1]>lo:
            group = groups[-1]
            assert group[0]<=lo
            group[1] = max(group[1],hi)
            group[2].append(t)
        else:
            groups.append([lo,hi,[t]])
    return groups


def verify(value,expected):
    assert isclose(value,expected,rel_tol=1.e-9,abs_tol=1.e-6),(value,expected)


def segments(rows,account,cuts):
    """Use actual pre-entry equity and all subsequent marked closes until flat."""
    marks = account["sampled_equity"]
    receipts = {r["event"]:r for r in account["accepted"]}
    assert len(receipts)==len(rows) and (marks>0).all()
    prior = c.CAPITAL
    blocks = []
    for lo,hi,group in intervals(rows,cuts):
        a = receipts[group[0]["event"]]["equity"]
        verify(a,prior)
        b = a+fsum(receipts[t["event"]]["net"] for t in group)
        # The last release can coincide with the next entry. The latter's
        # fee is charged only in the next block. Sitting out is always legal.
        i,j = group[0]["i"],max(t["last"] for t in group)
        assert lo<=i<j<=hi
        high = max(a,b,float(marks[i:j].max()))
        blocks.append(Block(lo,hi,b/a,high/a,tuple(group)))
        prior = b
    verify(prior,account["end"])
    verify(c.CAPITAL*prod(t.end for t in blocks),account["end"])
    return blocks


def choose(blocks):
    """Weighted interval scheduling on positive wealth multiples with cash allowed.

    A terminal optimum up to the start of an interval maximizes both its
    ending and interim wealth. The peak branch never compounds an open gain.
    """
    ordered = sorted(blocks,key=lambda t:t.hi)
    ends = [v.hi for v in ordered]
    best,path = [1.],[None]
    peak,high_path = 1.,None
    for i,t in enumerate(ordered):
        assert t.lo<t.hi and 0<t.end<=t.peak and t.peak>=1.
        j = bisect_right(ends,t.lo,0,i)
        if best[j]*t.peak>peak:
            peak,high_path = best[j]*t.peak,(path[j],t)
        if best[j]*t.end>best[-1]:
            best.append(best[j]*t.end)
            path.append((path[j],t))
        else:
            best.append(best[-1])
            path.append(path[-1])
    def trace(link):
        result = []
        while link:
            link,t = link
            result.append(t)
        return result[::-1]
    return (best[-1],trace(path[-1])),(peak,trace(high_path))


def bound(blocks,market,grid):
    """Revalue the two chosen receipt sequences independently. No export of their order IDs."""
    record = dict(blocks=len(blocks))
    for label,(multiple,path) in zip(("end","peak"),choose(blocks)):
        assert all(a.hi<=b.lo for a,b in zip(path,path[1:]))
        rows = [t for v in path for t in v.rows]
        actual = c.allocate(rows,market,grid,sample_at=slice(None))
        assert not actual["skips"] and actual["trades"]==len(rows)
        measured = actual["end"] if label=="end" else max(c.CAPITAL,float(actual["sampled_equity"].max()))
        verify(measured,c.CAPITAL*multiple)
        record[label] = measured
        if label=="end":
            record["terminal_path"] = {k:actual[k] for k in ("trades","win","components","max_dd")}
        record[label+"_blocks"] = len(path)
    assert record["end"]<=record["peak"]+1.e-6
    return record


def paid(items,ref,market,grid):
    index = {t["event"]:t for t in items}
    assert len(index)==len(items)
    rows = [index[v["event"]] for v in ref["accepted"]]
    account = c.allocate(rows,market,grid,sample_at=slice(None))
    assert not account["skips"]
    for key in ("accepted","end","max_dd","trades","win","components"):
        assert account[key]==ref[key],key
    return rows,account


def policies(inputs,docs,broad_ref,closed,obs,seat):
    core,raw,broad,market,grid = inputs
    daily,watch,larger = (docs[k] for k in ("daily-watch","watch-payer","failed-anchor"))
    base = policy.weeks.recover(core,broad,daily["added"])
    keep = {k for k,v in larger["opposite"].items() if v["keep"]}
    extra,route = rule.source.audit.append(base,broad,keep,rule.PREFIX)
    assert route==larger["route"]
    _,calendar,_,_ = rule.replay(base,watch["proof"],closed,market,grid,obs,seat)
    for k,v in calendar.items():
        assert rule.prior.summary(v)==larger["accounts"][k]["baseline"]
    bank = dict(core=(core,raw),broad=(broad,broad_ref),calendar=(base,calendar),
                expanded=(extra,larger["accounts"]),daily=(base,daily["accounts"]),
                daily_payer=(base,watch["accounts"]))
    for key in FUNDING:
        for stage,book in (("core",core),("full",broad)):
            bank[key+"_"+stage] = book,docs[key][stage]["accounts"]
    for key in WIDE:
        bank[key] = broad,docs[key]["accounts"]
    assert len(bank)==27
    lookup = {id(book):dict(chain.cc.groups(book["tickets"])) for book in (core,broad,base,extra)}
    return {k:(lookup[id(book)],accounts) for k,(book,accounts) in bank.items()}


def evaluate(inputs,docs,broad_ref,closed,obs,seat):
    bank = policies(inputs,docs,broad_ref,closed,obs,seat)
    market,grid = inputs[-2:]
    actual = bank["broad"][0]["all"]
    ends = [int(end) for end,_ in access.blocks(actual)]
    cuts = sorted({0,*ends,len(grid)-1})
    results = {}
    for label in CLOCKS:
        weekly,flat,baseline = [],[],{}
        for key,(groups,accounts) in bank.items():
            rows,account = paid(groups[label],accounts[label],market,grid)
            blocks = segments(rows,account,cuts)
            if label in ("all","matched"):
                assert all(cuts[bisect_right(cuts,v.lo)]==v.hi for v in blocks)
            weekly.extend(blocks)
            flat.extend(segments(rows,account,None))
            baseline[key] = dict(end=account["end"],trades=account["trades"],
                                 peak=float(account["sampled_equity"].max()),max_dd=account["max_dd"])
        w = bound(weekly,market,grid)
        f = bound(flat,market,grid)
        for field in ("end","peak"):
            assert max(v[field] for v in baseline.values())<=w[field]+1.e-6
            assert w[field]<=f[field]+1.e-6
        results[label] = dict(fixed=baseline,weekly=w,flat=f)
    return dict(accounts=results,expiries=len(ends))


def main(root):
    out = root/"okx26-mac-switch-ceiling.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = policy.weeks.watch.prior.baseline()
    day = policy.shadow.payer.source.day
    original = p.archive(day.m.M5,day.pool.LEDGER)
    assert all(result[k]==original[k] for k in ("versions","costs","risk"))
    docs = {}
    for k,sha in PINS.items():
        path = p.ROOT/f"exp-spike-mac-{k}-okx26-20261219-v1"/f"okx26-mac-{k}.json.gz"
        raw = p.archive(path,sha)
        assert all(result[f]==raw[f] for f in ("versions","costs","risk"))
        docs[k] = raw["periods"] if k not in WIDE else {
            n:dict(accounts=v["accounts"]) for n,v in raw["periods"].items()}
    fixed = docs["watch-coin"]
    closed = {n:(end,fixed[n]["contributions"]) for n,(_,end) in rule.source.WINDOWS.items() if n!="recent"}
    result["inputs"] = list(dict.fromkeys([*result["inputs"],day.pool.LEDGER,*PINS.values()]))
    files = [__file__,access.__file__,chain.__file__,chain.cc.__file__,c.__file__,rule.__file__,
             rule.clock.__file__,rule.clock.RULE,policy.shadow.seat.__file__,policy.shadow.seat.RULE,
             policy.weeks.__file__,rule.source.audit.__file__,rule.prior.__file__]
    result["sources"].update({f.name:o.sha(f) for f in map(Path,files)})
    result.update(windows=chain.WINDOWS,hindsight_only=True)
    with tempfile.TemporaryDirectory() as tmp:
        obs,seat = rule.clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            data = {k:v[name] for k,v in docs.items()}
            row = evaluate(start(name),data,original["periods"][name]["accounts"],closed,obs,seat)
            result["periods"][name] = row
            print(name,[(k,round(v["weekly"]["peak"],2),round(v["flat"]["peak"],2))
                        for k,v in row["accounts"].items()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
