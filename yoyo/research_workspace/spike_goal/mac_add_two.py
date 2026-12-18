"""Admit existing H2 V3 setups on their own clock into the Mac confirmation ledger.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_add_two <directory> <H2 capital SHA>
The older source keeps priority only when execution terms are identical.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_fund_observer as obs
from . import mac_two_retest_capital as ret
from . import mac_union as union
from . import observe as o
from . import peers as p

H2 = p.ROOT/"exp-spike-mac-two-retest-okx26-20261219-v1"/"okx26-mac-two-retest-capital.json.gz"
PREFIX = "H2/"


def start(inputs,ref):
    a,_,_,_,market,grid,chart,source,watch,_,_ = inputs
    parents,aliases = mac.old.cohort(watch,chart)
    assert parents==ref["parents"] and aliases==ref["aliases"]
    base,copies = chain.extend(a,chart,parents)
    assert copies==ref["copies"]
    chain.check_book(base,ref["accounts"],market,grid)
    return base,market,grid,source


def admission(t):
    """Require the same V3 model list as the standing higher-period source."""
    return t["event"].startswith("V3/") and (t["model"].startswith("M1-") or t["model"]=="M2-A")


def merge(base,extra,gate=admission,*,prefix=PREFIX,verify=union.prior.verify_aliases):
    ids = {t["event"] for t in extra["tickets"] if not t["draw"] and gate(t)}
    assert prefix and not any(t["event"].startswith(prefix) for t in base["tickets"])
    stream = {k:[dict(t,event=prefix+t["event"]) for t in extra[k] if t["event"] in ids]
              for k in ("tickets","alternative")}
    picks,aliases = union.prior.plan(stream)
    book,copies,_ = obs.routed(base,stream,set(picks))
    verify(base,stream,aliases,copies)
    added = picks.keys()-copies.keys()
    models = Counter(t["model"] for t in stream["tickets"] if t["event"] in added and not t["draw"])
    assert len(added)==len(ids)-len(aliases)-len(copies)==sum(models.values())
    return book,dict(added=sorted(added),copies=copies,aliases=aliases,models=dict(models))


def compare(name,base,ref,extra,market,grid,gate=admission,*,prefix=PREFIX,verify=union.prior.verify_aliases):
    for arm in extra["accounts"]:
        ids = {t["event"] for t in extra["tickets"] if t["event"].startswith(arm+"/")}
        chain.check_book(obs.pc.subset(extra,ids),extra["accounts"][arm],market,grid)
    book,metadata = merge(base,extra,gate,prefix=prefix,verify=verify)
    data = chain.measure(name,book,market,grid)
    for label,account in data["accounts"].items():
        prior = ref[label]
        impact = chain.effect(prior,account,set(metadata["added"]))
        account.update(prior_end=prior["end"],prior_dd=prior["max_dd"],impact=impact)
    a = data["accounts"]["all"]
    assert a["candidates"]==ref["all"]["candidates"]+len(metadata["added"])
    print(name,metadata["models"],len(metadata["copies"]),[round(v["end"],2) for v in data["accounts"].values()],
          a["trades"],a["win"],round(a["max_dd"]*100,2),round(a["bound"]["peak"],2),flush=True)
    return dict(data,**metadata)


def load(result,digest):
    source = p.archive(H2,digest)
    assert all(result[k]==source[k] for k in ("risk","costs","versions"))
    assert ret.LEDGER in source["inputs"] and source["period"]=="2H"
    assert {k:tuple(v) for k,v in source["windows"].items()}==chain.x.WINDOWS
    result.update(windows=chain.x.WINDOWS)
    result["inputs"].append(digest)
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,obs.__file__,ret.__file__,
                                                           union.__file__,union.prior.__file__])})
    return source["periods"]


def main(root,digest):
    out = root/"okx26-mac-add-two.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,_ = mac.load(union.ROOT,union.SHA)
    ref = p.archive(mac.PRIOR,mac.MAC)["periods"]
    books = load(result,digest)
    for name in chain.x.WINDOWS:
        base,market,grid,source = start(opening(name),ref[name])
        assert chain.mix.data_keys(books[name]).items()<=chain.mix.data_keys(source).items()
        result["periods"][name] = compare(name,base,ref[name]["accounts"],books[name],market,grid)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
