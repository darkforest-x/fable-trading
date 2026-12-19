"""Require a larger hourly share of realized variance than a strict peer majority.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_relative_variance <directory>
Use only 289 completed five-minute closes through the original confirmation.
Reuse the weekly warm roster, Swift majority comparison, native costed receipts
and two independently allocated matched clocks. No fitting or parameter scan.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_half_follow as scope
from . import mac_opposing_stop as tags
from . import mac_relative_day as pool
from . import observe as o
from . import peers as p


def observe(t,peers,prices,grid):
    """Sum squared log returns over 12 and 288 M5 bars, omitting self from the vote."""
    i,s = t["i"]-1,t["symbol"]
    assert i>=288 and grid[i]==t["time"]-o.FIVE and np.all(np.diff(grid[i-288:i+1])==o.FIVE)
    assert len(peers)>1 and len(peers)==len(set(peers)) and s in peers
    data = np.stack([prices[v][i-288:i+1] for v in peers])
    assert data.shape==(len(peers),289) and np.isfinite(data).all() and data.min()>0
    sq = np.log(data[:,1:]/data[:,:-1])**2
    hour,day = sq[:,-12:].sum(axis=1),sq.sum(axis=1)
    assert (day>0).all()
    shares = hour/day
    j = peers.index(s)
    own = float(shares[j])
    others = np.delete(shares,j)
    wins = int((others<own).sum())
    # A common positive shift allows a zero hourly share in the Swift ratio comparator.
    # Confirm the shift does not erase any comparison through rounding.
    assert np.array_equal(others<own,(others+1.)<(1.+own))
    q = dict(own=1.+own,peers=(1.+others).tolist(),side=1)
    return q,dict(symbol=s,signal=int(grid[i]),hour=float(hour[j]),day=float(day[j]),share=own,
                  peers=len(others),wins=wins,keep=2*wins>len(others))


def evaluate(name,inputs,source,exe):
    book,ref,market,grid = inputs
    clipped = []
    def checked(t,peers,prices,clock):
        q,v = observe(t,peers,prices,clock)
        if t["i"]<=len(clock)//2:
            prefix = {s:prices[s][:t["i"]] for s in peers}
            assert observe(t,peers,prefix,clock[:t["i"]])==(q,v)
            clipped.append((q,v["keep"]))
        return q,v
    vote = scope.scoped(pool.vote,observe=checked)
    proof,extra = vote(name,book["tickets"],market,grid,source,exe)
    assert pool.native.invoke(exe,[q for q,_ in clipped])==[ok for _,ok in clipped]
    keep = {k for k,r in proof.items() if r["keep"]}
    row = pool.q.audit(name,book,ref,market,grid,keep)
    tags.classify(book,ref,row)
    actual = {v["event"]:v for v in row["accounts"]["all"]["accepted"]}
    group = {k for k,v in proof.items() if v["symbol"]=="VVV-USDT-SWAP"}
    vvv = [r for k,r in actual.items() if k in group]
    row.update(proof=proof,clipped=len(clipped),extra=extra,
               vvv=dict(total=len(group),passed=len(group&keep),trades=len(vvv),
                        win=sum(v["net"]>0 for v in vvv),net=sum(v["net"] for v in vvv)))
    if name=="recent":
        eth = [k for k,v in proof.items() if v["signal"]==1797469500000 and v["symbol"]=="ETH-USDT-SWAP"
               and "/M2-A/" in k]
        assert eth
        skipped = dict(row["accounts"]["all"]["skips"])
        row["eth"] = {k:dict(proof[k],paid=k in actual,skip=skipped.get(k)) for k in eth}
    return row


def main(root):
    out = root/"okx26-mac-relative-variance.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,source = pool.m.restore(pool.LEDGER)
    files = [__file__,scope.__file__,tags.__file__,tags.blocks.__file__,tags.peer.__file__,pool.__file__,
             pool.RULE,pool.native.__file__,pool.q.__file__,pool.capacity.__file__,chain.__file__,
             chain.cc.__file__,chain.mk.__file__,chain.fv.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    result.update(windows=chain.WINDOWS,swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    with tempfile.TemporaryDirectory() as tmp:
        exe = pool.build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),source,exe)
    result["shared"] = tags.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
