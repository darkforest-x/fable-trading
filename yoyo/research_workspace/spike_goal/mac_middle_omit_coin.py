"""Test single-coin dependence of the Mac midpoint plus shadow M4-A candidate.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_middle_omit_coin <directory>
Withdraw one symbol from final funding only. Neither Swift market context
nor the original shadow-account clock changes. Never feed omissions into a policy.
"""
from collections import defaultdict
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_native_traps_capital as prior
from . import observe as o
from . import peers as p


def partition(items):
    """A source and both its random clocks must belong to exactly the same coin."""
    groups = defaultdict(set)
    index = {v["event"]:v["symbol"] for v in items if not v["draw"]}
    for t in items:
        assert t["symbol"]==index[t["event"]]
        groups[t["symbol"]].add(t["event"])
    assert sum(map(len,groups.values()))==len(index)
    return groups


def compare(before,after,removed):
    """Keep the direct loss separate from displaced orders and quantity changes."""
    effects = chain.effect(before,after,set())
    prior_net = {v["event"]:v["net"] for v in before["accepted"]}
    excluded = removed & prior_net.keys()
    assert excluded<=set(effects["displaced"])
    assert removed.isdisjoint(v["event"] for v in after["accepted"])
    direct = sum(prior_net[k] for k in sorted(excluded))
    other = effects["lost"]-direct
    assert abs(effects["delta"]+direct+other-effects["freed"]-effects["resized"])<1.e-6
    if not excluded:
        assert before["accepted"]==after["accepted"] and before["end"]==after["end"]
    return dict(omitted_fills=len(excluded),omitted_net=direct,other_lost=other,**effects)


def stats(values):
    """Dependent stress cases. Never pool the omissions as independent observations."""
    assert values
    low = min(values,key=values.get)
    high = max(values,key=values.get)
    return dict(n=len(values),minimum=values[low],maximum=values[high],worst_omission=low,
                highest_omission=high,profitable=sum(v>c.CAPITAL for v in values.values()))


def evaluate(inputs,universe):
    book,ref,_,market,grid = inputs
    by_coin = partition(book["tickets"])
    assert set(by_coin)<=set(universe)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    cases = {}
    for symbol,remove in sorted(by_coin.items()):
        pool = [v for v in book["tickets"] if v["event"] not in remove]
        accounts = {}
        for label,items in chain.cc.groups(pool):
            if label=="matched":
                paired = {v["event"] for v in items}
            elif label.startswith("random"):
                assert {v["event"] for v in items}==paired
            now = chain.fv.value(items,alt,market,grid)
            before = ref[label]
            effect = compare(before,now,remove)
            assert abs(effect["omitted_net"]-before["attribution"]["symbol"].get(symbol,0.))<1.e-6
            assert now["highest"]<=before["bound"]["peak"]+1.e-5
            accounts[label] = dict(effect=effect,**{k:v for k,v in now.items() if k not in ("accepted","skips")})
        cases[symbol] = dict(removed=len(remove),accounts=accounts)
    summary = {k:stats({s:v["accounts"][k]["end"] for s,v in cases.items()}) for k in ref}
    original = {k:{j:a[j] for j in ("trades","end","win","max_dd","components","highest","stress","candidates")}
                for k,a in ref.items()}
    return dict(original=original,summary=summary,cases=cases,inactive=sorted(set(universe)-by_coin.keys()))


def main(root):
    out = root/"okx26-mac-middle-omit-coin.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = prior.baseline()
    signal = prior.day.m.five.signal
    assert signal.FEED in result["inputs"]
    universe = p.archive(signal.LATE/"okx26-structure-five.json.gz",signal.FEED)["symbols"]
    assert len(set(universe))==len(universe)==26
    result.update(symbols=universe,influence_only=True)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,prior.__file__,chain.__file__,
                       chain.rc.__file__,chain.cc.__file__,chain.fv.__file__,c.__file__,signal.__file__])})
    for name in chain.WINDOWS:
        r = evaluate(start(name),universe)
        result["periods"][name] = r
        print(name,r["summary"]["all"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
