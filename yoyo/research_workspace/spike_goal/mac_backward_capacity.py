"""Diagnose the earlier six-clock pool with and without the published payer filter.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_backward_capacity <directory>
Use frozen Nautilus receipts only. Actual admissions use no terminal outcomes.
The separate hindsight audit can skip any order and omits drawdown constraints.
Neither its event choices nor future-derived labels are exported.
"""
from collections import Counter
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

from . import after_m1 as chain
from . import capital as c
from . import mac_backward_payer as audit
from . import mac_version_access as access
from . import observe as o
from . import peers as p

rec = audit.rec
exact = access.exact
SHA = "374eff6b727a2df2e99cbf687fd544ee958053f3bda3adc837b83a0ed5410aac"
PREVIOUS = p.ROOT/"exp-spike-mac-backward-payer-okx26-20261219-v1"/"okx26-mac-backward-payer.json.gz"
VERIFIED = "87196e5bc6c696fbf1401f8b239e600263420250b13d5d9498a57275a5769d3f"


def load():
    prior,_,engine = rec.inputs()
    data = p.archive(audit.SOURCE,SHA)
    check = p.archive(PREVIOUS,VERIFIED)
    assert check["sources"]["mac_backward_payer.py"]==o.sha(Path(audit.__file__))
    assert data["inputs"]==engine["inputs"]+[audit.CONTEXT] and SHA in check["inputs"]
    assert all(data[k]==check[k]==engine[k] for k in ("versions","costs","risk","windows"))
    assert data["sources"]==engine["sources"]
    books,broad = data["books"],None
    assert list(books)==["standing","weekly","fixed",*rec.PREFIXES]
    for kind in books:
        broad,info = rec.merge(books,kind,broad)
        assert info==data["audits"][kind]
    assert {k:len(g) for k,g in chain.cc.groups(broad["tickets"])}==data["counts"]
    read = rec.BASE.scope.scoped(chain.old.market_for,h=SimpleNamespace(WINDOWS=rec.BASE.WINDOWS))
    rates = prior["funding"]
    market,grid = read(rec.NAME,dict(instruments=chain.instruments(*books.values())),rates)
    rec.half.pool.verify_marks(broad,market,grid)
    return engine,broad,market,grid,rates,check["periods"][rec.NAME]


def payment(book,market,grid,rates,ref):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        events = audit.funds.timeline(book["tickets"],market,grid,rates,rec.BASE.START)
        facts = audit.funds.replay(events,audit.funds.build(folder))
        proof = {k:audit.payer.project(v) for k,v in facts.items()}
        assert audit.peers.old.invoke(audit.payer.build(folder),list(proof.values()))==[v["keep"] for v in proof.values()]
    known = {(v["symbol"],v["signal"],v["side"]):v for v in proof.values()}
    assert all(known[v["symbol"],v["signal"],v["side"]]==v for v in ref["proof"].values())
    return access.gate.labels(book,proof)


def paired(groups):
    ids = {t["event"] for t in groups["matched"]}
    assert len(ids)==len(groups["matched"]) and ids<={t["event"] for t in groups["all"]}
    for label in ("random1","random2"):
        assert ids=={t["event"] for t in groups[label]} and len(ids)==len(groups[label])


def summary(value):
    return {k:value[k] for k in ("candidates","trades","win","components","end","max_dd","highest","ambiguous","stress")}


def compare(items,keep,alt,market,grid,actual):
    sets = {"pool":items,"payer":[t for t in items if t["event"] in keep]}
    real = {k:summary(chain.fv.value(rows,alt,market,grid)) for k,rows in sets.items()}
    paths = {t["event"]:(exact.limit.hull.signed(t,market,grid),exact.limit.rank.exposure(t,market)) for t in items}
    assert len(paths)==len(items)
    upper = {}
    for k,rows in sets.items():
        best = access.terminal(rows,paths,market,grid,actual)
        # Store no per-expiry membership or orders in the hindsight arm.
        best.pop("weekly",None)
        assert best["end"]>=max(real[k]["end"],c.CAPITAL)-1.e-5
        upper[k] = best
    assert upper["payer"]["end"]<=upper["pool"]["end"]+1.e-5
    return dict(chronological=real,hindsight_terminal_only=upper)


def main(root):
    out = root/"okx26-mac-backward-capacity.json.gz"
    if out.exists():
        raise FileExistsError(out)
    engine,book,market,grid,rates,ref = load()
    keep = payment(book,market,grid,rates,ref)
    groups = dict(chain.cc.groups(book["tickets"]))
    paired(groups)
    paired({k:[t for t in v if t["event"] in keep] for k,v in groups.items()})
    assert keep<={t["event"] for t in groups["all"]}
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    accounts = {}
    for label,items in groups.items():
        result = compare(items,keep,alt,market,grid,label in ("all","matched"))
        accounts[label] = result
        for k,v in result["chronological"].items():
            high = result["hindsight_terminal_only"][k]
            print(label,k,v["candidates"],v["trades"],round(v["end"],2),round(v["max_dd"]*100,2),
                  round(high["end"],2),high["trades"],high["win"],flush=True)
    files = [__file__,audit.__file__,rec.__file__,audit.payer.__file__,audit.payer.RULE,audit.funds.__file__,
             audit.funds.RULE,access.__file__,access.gate.__file__,exact.__file__,exact.limit.__file__,
             exact.limit.hull.__file__,exact.limit.rank.__file__,exact.cost.__file__,chain.fv.__file__,
             chain.cc.__file__,chain.old.__file__,c.__file__]
    data = dict(engine,inputs=[SHA,VERIFIED,*engine["inputs"]],accounts=accounts,
                sources={f.name:o.sha(f) for f in map(Path,files)},
                models=dict(Counter(t["model"] for t in groups["all"])))
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))
