"""Ex-post opportunity envelopes for the fixed Mac daily-watch payer entries.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_watch_excursion <directory>
Only aggregate inequalities on already funded entries. No new fills, forecast,
trailing decision, exit price, or executable timing is constructed or exported.
"""
from math import exp, fsum, log1p
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_preserve_watch as history
from . import mac_runner_cost as cost
from . import mac_watch_payer as policy
from . import observe as o
from . import peers as p

FIELDS = ("held","second_to_expiry","both_to_expiry")


def series(name,meta,symbols,market,grid):
    """Restore exactly the prices used by native fills, including intrabar extremes."""
    start,end = chain.WINDOWS[name]
    result = {}
    for s in sorted(symbols):
        info = meta[s]
        frame,digest = c.bars(s,info["start"],end)
        off = (info["start"]-start)//o.FIVE
        assert digest==info["ohlc_sha256"] and np.array_equal(frame.index.as_unit("ms").asi8,grid[off:])
        assert np.array_equal(frame.close.values,market[s][0][off:])
        result[s] = tuple(np.pad(frame[k].values,(off,0),constant_values=np.nan) for k in ("high","low"))
    return result


def envelopes(t,prices,rates,high,low):
    """Grant every leg the best raw excursion and all favorable credits independently.

    Include the whole exit bar even when the extreme followed settlement, but
    never the bar before the entry close. Keep known opening costs and bound
    other nonnegative costs by zero. Include actual gross in case of rounding.
    """
    i,end = t["i"],t["end_i"]
    side,entry = t["side"],t["price"]
    assert side in (-1,1) and prices[i]==entry and 0<=i<t["last"]<=end<len(prices)
    legs = sorted(t["legs"],key=lambda v:v["key"].rsplit("/",1)[1])
    assert len(legs)==2 and i<legs[0]["j"]<=legs[1]["j"]==t["last"]
    size = min(c.RISK/t["risk"],c.CAP/entry)
    path = slice(i+1,end+1)
    moves = side*((high if side==1 else low)[path]-entry)
    credits = -side*prices[path]*rates[path]
    assert np.isfinite(moves).all() and np.isfinite(credits).all()
    opening = (c.TAKER+c.SLIP)*entry
    def limit(leg,through):
        length = through-i
        mark = max(0.,float(moves[:length].max()),t["risk"]*leg["gross"])
        pos = fsum(np.maximum(credits[:length],0.))
        assert pos+1.e-10*entry>=-leg["funding"]*t["risk"]
        upper = max(0.,mark+pos-opening,leg["net"]*t["risk"])
        return 0.5*size*upper
    a,b = legs
    x,y = limit(a,a["j"]),limit(b,b["j"])
    u,v = limit(a,end),limit(b,end)
    assert x<=u and y<=v
    return (x+y,x+v,u+v)


def compound(bounds):
    """If equity at entry j is at most B, its contribution never exceeds B times r_j.

    Grant that entire nonnegative contribution immediately, even for overlapping
    positions. Induction bounds any simultaneous mark by the product below.
    """
    assert all(v>=0. for v in bounds)
    return c.CAPITAL*exp(fsum(log1p(v) for v in bounds))


def inspect(items,ref,market,grid,ohlc):
    paid = {v["event"] for v in ref["accepted"]}
    funded = [t for t in items if t["event"] in paid]
    account = c.allocate(funded,market,grid,sample_at=slice(None))
    assert account["accepted"]==ref["accepted"] and not account["skips"]
    cost.check(account["end"],ref["end"])
    assert len(funded)==ref["trades"]==len(paid)
    parts = cost.audit(funded,ref)
    rows = []
    for t in funded:
        s = t["symbol"]
        limits = envelopes(t,*market[s],*ohlc[s])
        marks = history.exact.limit.hull.signed(t,market,grid)
        assert max(marks)<=limits[0]+1.e-8
        rows.append(limits)
    bounds = {key:compound([v[i] for v in rows]) for i,key in enumerate(FIELDS)}
    assert max(account["sampled_equity"])<=bounds["held"]+1.e-5
    assert bounds["held"]<=bounds["second_to_expiry"]<=bounds["both_to_expiry"]
    return dict(n=len(paid),end=account["end"],max_dd=account["max_dd"],actual_peak=ref["highest"],
                costs=account["components"],components=parts["full"],bounds=bounds)


def main(root):
    out = root/"okx26-mac-watch-excursion.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = policy.weeks.watch.prior
    result,start = prior.baseline()
    paid = p.archive(history.SOURCE,history.SHA)
    watch = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    assert paid["sources"]["mac_watch_payer.py"]==o.sha(Path(policy.__file__))
    for doc in (paid,watch):
        assert all(doc[k]==result[k] for k in ("risk","costs","versions"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    old,_,past,_,_ = chain.d.load()
    early = p.archive(prior.day.pace.diag.SOURCE,prior.day.pace.SOURCE)["early"]
    result["inputs"].extend([history.SHA,policy.weeks.SHA,prior.day.pace.SOURCE,*old["inputs"]])
    result.update(hindsight_only=True)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,policy.__file__,history.__file__,
        policy.weeks.__file__,cost.__file__,history.exact.limit.hull.__file__,chain.d.__file__,c.__file__])})
    for name in chain.WINDOWS:
        base,_,broad,market,grid = start(name)
        rec = paid["periods"][name]
        doc = watch["periods"][name]
        book = policy.weeks.recover(base,broad,doc["added"])
        chain.check_book(book,doc["accounts"],market,grid)
        symbols = {r["symbol"] for r in book["tickets"]}
        meta = (early if name in early else past["4H"])[name]["instruments"]
        ohlc = series(name,meta,symbols,market,grid)
        groups = {k:inspect(items,rec["accounts"][k],market,grid,ohlc) for k,items in chain.cc.groups(book["tickets"])}
        result["periods"][name] = dict(accounts=groups,ohlc={s:meta[s]["ohlc_sha256"] for s in sorted(symbols)})
        print(name,groups["all"]["bounds"],flush=True)
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
