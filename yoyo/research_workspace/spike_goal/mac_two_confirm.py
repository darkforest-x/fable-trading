"""Remove H2 M1 admissions only. Diagnose occupied slots after allocation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_two_confirm <directory>
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_two as add
from . import observe as o
from . import peers as p

H2 = "24e24270b7d65e6cf2fb6280b262cded5f4a58d23c9af7adba5f0d1bf97c83cf"
PREVIOUS = p.ROOT/"exp-spike-mac-add-two-okx26-20261219-v1"/"okx26-mac-add-two.json.gz"
DIGEST = "76aa38a8eaae69f92dba441abdb9fbe1263d6b95ab02d5c20499f032b715fbfc"


def confirm(t):
    return add.admission(t) and t["model"]=="M2-A"


def rank(t):
    return t["i"],-t["score"],t["event"]


def inspect(book,account,keys,grid):
    """Join the already settled order log to actual simultaneous occupants. No trading decisions."""
    orders = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    funded = {t["event"]:t["net"] for t in account["accepted"]}
    skipped = dict(account["skips"])
    assert not funded.keys()&skipped.keys() and orders.keys()==funded.keys()|skipped.keys()
    records = {}
    for k in sorted(keys):
        pivot = orders[k]
        active = [orders[j] for j in funded if rank(orders[j])<rank(pivot) and orders[j]["last"]>pivot["i"]]
        actual = skipped.get(k,"funded")
        same = any(t["symbol"]==pivot["symbol"] for t in active)
        assert len(active)<=c.SLOTS
        assert actual==("busy" if same else "capacity" if len(active)==c.SLOTS else "funded")
        records[k] = dict(status=actual,net=funded.get(k),time=int(grid[pivot["i"]]),price=pivot["price"],
                          occupied=[dict(event=t["event"],start=int(grid[t["i"]]),end=int(grid[t["last"]]))
                                    for t in active])
    return records


def evaluate(name,inputs,ref,source,prior):
    base,market,grid,chart = add.start(inputs,ref)
    assert chain.mix.data_keys(source).items()<=chain.mix.data_keys(chart).items()
    combined,meta = add.merge(base,source)
    assert all(prior[k]==v for k,v in meta.items())
    chain.check_book(combined,prior["accounts"],market,grid)
    data = add.compare(name,base,ref["accounts"],source,market,grid,confirm)
    chosen,current = add.merge(base,source,confirm)
    assert set(current["models"])<={"M2-A"}
    keys = {ref["copies"].get(k,chain.PREFIX+k) for k in ref["parents"]}
    variants = (("standing",base,ref),("all_h2",combined,prior),("confirmations",chosen,data))
    trace = {label:inspect(b,r["accounts"]["all"],keys,grid) for label,b,r in variants}
    for label,a in data["accounts"].items():
        before = prior["accounts"][label]
        a["previous"] = dict(end=before["end"],max_dd=before["max_dd"],change=a["end"]-before["end"])
    return dict(data,weekly=trace)


def main(root):
    out = root/"okx26-mac-two-confirm.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,_ = add.mac.load(add.union.ROOT,add.union.SHA)
    ref = p.archive(add.mac.PRIOR,add.mac.MAC)["periods"]
    prior = p.archive(PREVIOUS,DIGEST)
    books = add.load(result,H2)
    assert all(prior[k]==result[k] for k in ("versions","inputs","costs","risk"))
    result["inputs"].append(DIGEST)
    result["sources"][Path(__file__).name] = o.sha(Path(__file__))
    for name in chain.x.WINDOWS:
        result["periods"][name] = evaluate(name,opening(name),ref[name],books[name],prior["periods"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
