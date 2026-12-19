"""Keep every paid daily-watch order, grant clairvoyant spare-slot selection.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_preserve_watch <directory>
Compare the same union without compulsory orders. Optimize terminal equity
only, omitting the drawdown test. Do not persist any hindsight trade lists.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_preserve_core as exact
from . import mac_watch_payer as study
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-watch-payer-okx26-20261219-v1"/"okx26-mac-watch-payer.json.gz"
SHA = "61970e44f959c56c348a778ac75bb7e04f547c3e91165886bcde162ae333dda1"


def resolve(items,prior,market,grid):
    """Use only the contractual identity of a paid order. Quantities change with equity."""
    kept = {t["event"] for t in prior["accepted"]}
    must = {j for j,t in enumerate(items) if t["event"] in kept}
    assert len(kept)==len(must)==prior["trades"]
    core = c.allocate([items[j] for j in sorted(must)],market,grid)
    assert core["accepted"]==prior["accepted"] and not core["skips"]
    exact.cost.check(core["end"],prior["end"])
    paths = [exact.limit.hull.signed(t,market,grid) for t in items]
    sizes = [exact.limit.rank.exposure(t,market) for t in items]
    def best(required):
        terminal,ids,checks = exact.solve(items,paths,sizes,required)
        assert required<=set(ids)
        paid = c.allocate([items[j] for j in ids],market,grid)
        assert not paid["skips"] and len(ids)==paid["trades"]
        exact.cost.check(terminal,paid["end"])
        return dict(terminal=terminal,checked=checks,retained=len(must.intersection(ids)),
                    **{k:paid[k] for k in ("trades","win","max_dd","components")})
    fixed = best(must)
    free = best(set())
    assert free["terminal"]>=fixed["terminal"]-1.e-5 and fixed["terminal"]>=prior["end"]-1.e-5
    return dict(plans=len(items),required=len(must),original=prior["end"],fixed=fixed,free=free)


def align(core,extra,mapping):
    """Keep existing source representatives even if a matched clock is unavailable."""
    assert set(mapping)=={r["event"] for r in core if not r["draw"]}
    assert len(set(mapping.values()))==len(mapping)
    assert set(mapping.values())<={r["event"] for r in extra if not r["draw"]}
    joint,collisions = exact.combine(core,extra,set(mapping.values()))
    assert len({chain.cc.contract(t) for t in joint if not t["draw"]})==sum(not t["draw"] for t in joint)
    return joint,collisions


def evaluate(inputs,watch,prior,receipts):
    base,_,broad,market,grid = inputs
    book = study.weeks.recover(base,broad,watch["added"])
    chain.check_book(book,watch["accounts"],market,grid)
    core = set(prior["eligible"])
    full = study.shadow.labels(broad,receipts)
    assert study.shadow.labels(book,prior["proof"])==core
    subset = study.shadow.payer.source.day.peer.q.pc.subset
    small,wide = subset(book,core),subset(broad,full)
    links = exact.reserve.match.links(small,wide)
    assert not links["absent"]
    mapping = links["mapping"]
    for k,v in mapping.items():
        assert prior["proof"][k]==receipts[v]
    funded = dict(chain.cc.groups(small["tickets"]))
    pool = dict(chain.cc.groups(wide["tickets"]))
    joined,clashes = align(funded["all"],pool["all"],mapping)
    groups = {"all":joined}
    collisions = {"all":clashes}
    for label in ("matched","random1","random2"):
        items,n = exact.combine(funded[label],pool[label],set(mapping.values()))
        groups[label],collisions[label] = items,n
    matched = {t["event"] for t in groups["matched"]}
    assert all({t["event"] for t in groups[k]}==matched for k in ("random1","random2"))
    accounts = {k:resolve(items,prior["accounts"][k],market,grid) for k,items in groups.items()}
    return dict(accounts=accounts,collisions=collisions,roundoff=len(links["roundoff"]),core=len(core))


def main(root):
    out = root/"okx26-mac-preserve-watch.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = study.weeks.watch.prior.baseline()
    watch = p.archive(study.weeks.SOURCE,study.weeks.SHA)
    paid = p.archive(SOURCE,SHA)
    source = p.archive(study.shadow.SOURCE,study.shadow.SHA)
    assert paid["sources"]["mac_watch_payer.py"]==o.sha(Path(study.__file__))
    for doc in (watch,paid,source):
        assert all(doc[k]==result[k] for k in ("risk","costs","versions"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    assert {study.weeks.SHA,study.shadow.SHA}<=set(paid["inputs"])
    result["inputs"].extend([SHA,study.weeks.SHA,study.shadow.SHA])
    result.update(hindsight_only=True)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,exact.__file__,study.__file__,
        study.weeks.__file__,study.shadow.__file__,exact.reserve.match.__file__,exact.limit.hull.__file__,
        exact.limit.__file__,exact.limit.rank.__file__,exact.cost.__file__,c.__file__])})
    for name in chain.WINDOWS:
        data = evaluate(start(name),watch["periods"][name],paid["periods"][name],
                        source["periods"][name]["full"]["proof"])
        result["periods"][name] = data
        a = data["accounts"]["all"]
        print(name,a["plans"],a["required"],round(a["fixed"]["terminal"],2),round(a["free"]["terminal"],2),flush=True)
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
