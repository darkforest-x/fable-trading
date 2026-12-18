"""Admit the archived fixed-reference Mac M15 source into local-weekly.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_union <directory>
Keep original funded terms and control provenance for identical contracts.
Different native evaluation clocks can share an origin without sharing terms.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as earlier
from . import local_access as access
from . import local_weekly as prior
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p

ROOT = p.ROOT/"exp-spike-early-mac-okx26-20261219-v1"
SHA = "4fb1f4b860014bb27b10ce704271959729acb280c5e28c5f77bf7c9b1a4215d9"
LEDGER = "8b0c83d9a764e7e54d07a83bf7f61bfa6dea210d796bb0c3810f32d3c181387c"
PREFIX = "Mac15/"


def streams(a,b,ref):
    chosen,aliases = prior.plan(b)
    assert chosen==ref["parents"] and aliases==ref["weekly_aliases"]
    start,copies = chain.extend(a,b,chosen)
    assert copies==ref["copies"]
    prior.checks(a,b,aliases,ref)
    return start


def merge(start,extra):
    """Use score and event ties within the added feed. Prior orders retain their draws."""
    source = {k:[t for t in extra[k] if t["model"]!="M2-D"] for k in ("tickets","alternative")}
    chosen,aliases = prior.plan(source)
    known = {chain.cc.contract(t):t["event"] for t in start["tickets"] if not t["draw"]}
    copies = {t["event"]:known[chain.cc.contract(t)] for t in source["tickets"]
              if not t["draw"] and t["event"] in chosen and chain.cc.contract(t) in known}
    keep = chosen.keys()-copies.keys()
    book = {k:start[k]+[dict(t,event=PREFIX+t["event"]) for t in source[k] if t["event"] in keep] for k in source}
    assert not prior.cp.representatives(book["tickets"])
    assert len(book["tickets"])==len({chain.cap.key(t) for t in book["tickets"]})
    prior.verify_aliases(start,source,aliases,copies)
    groups = dict(chain.cc.groups(book["tickets"]))
    assert all({t["event"] for t in groups["matched"]}=={t["event"] for t in groups[k]}
               for k in ("random1","random2"))
    return book,dict(added=sorted(PREFIX+k for k in keep),copies=copies,aliases=aliases,
                     models=dict(Counter(t["model"] for t in source["tickets"] if not t["draw"] and t["event"] in keep)))


def load():
    result,opening,_ = earlier.load(ROOT,SHA)
    base = p.archive(access.INPUT,access.DIGEST)
    old = p.archive(ROOT/"okx26-early-mac-capital.json.gz",LEDGER)
    actual = p.archive(earlier.mac.lr.WARNING,earlier.mac.lr.DIGEST)
    assert SHA in old["inputs"]
    assert all(result[k]==base[k]==old[k]==actual[k] for k in ("risk","costs","versions"))
    result["inputs"].extend([access.DIGEST,LEDGER,earlier.mac.lr.DIGEST])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,earlier.__file__,prior.__file__,access.__file__])})

    def rebuild(name):
        a,b,_,_,market,grid,chart,source,watch,_,_ = opening(name)
        if name in old["periods"]:
            ref = old["periods"][name]
            parents,aliases = earlier.old.cohort(watch,chart)
            assert (parents,aliases)==(ref["parents"],ref["aliases"])
            subset,copies = chain.extend(a,chart,parents)
            assert copies==ref["copies"]
            chain.check_book(subset,ref["accounts"],market,grid)
        else:
            for arm in ("V3","V4.2","V4.2-both"):
                ids = {t["event"] for t in source["tickets"] if t["event"].startswith(arm+"/") and t["model"]!="M2-D"}
                refs = {label:v[arm]["account"] for label,v in actual["periods"][name].items()}
                chain.check_book(pc.subset(source,ids),refs,market,grid)
        ref = base["periods"][name]
        start = streams(a,b,ref)
        chain.check_book(start,ref["accounts"],market,grid)
        book,info = merge(start,source)
        return book,info,ref["accounts"],market,grid
    return result,rebuild


def main(root):
    out = root/"okx26-mac-union.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = load()
    for name in chain.WINDOWS:
        book,info,before,market,grid = opening(name)
        added = set(info["added"])
        value = chain.measure(name,book,market,grid)
        for label,v in value["accounts"].items():
            ref = before[label]
            v.update(prior_end=ref["end"],impact=chain.effect(ref,v,added),prior_peak=ref["bound"]["peak"])
        a = value["accounts"]["all"]
        assert a["candidates"]==len(added)+before["all"]["candidates"]
        result["periods"][name] = dict(value,**info)
        print(name,len(added),len(info["aliases"]),len(info["copies"]),a["candidates"],a["trades"],a["win"],
              round(100*a["max_dd"],2),[round(v["end"],2) for v in value["accounts"].values()],
              round(a["bound"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
