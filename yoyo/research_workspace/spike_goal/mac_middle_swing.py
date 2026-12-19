"""Admit the frozen visible-swing stream alongside the original midpoint portfolio.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_middle_swing <directory>
Restore all four actual and control accounts for each source. Preserve older
representatives at exact contract equality, never deduplicate by origin alone.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_middle_month as mixed
from . import mac_reclaim_calendar as cal
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import mac_visible_swing as swing
from . import observe as o
from . import peers as p

FILE = p.ROOT/"exp-spike-mac-visible-swing-okx26-20261219-v1"/"okx26-mac-visible-swing.json.gz"
SHA = "a57f7470f421e5efdc3db5d6ad6c48c155c372805dff81db78f95b3fb4268f58"
PREFIX = "Swing/"


def load():
    result,complete,_ = m.restore(pool.LEDGER)
    small,opening,_ = cal.mid.mac.load(cal.mid.union.ROOT,cal.mid.union.SHA)
    old = p.archive(cal.INPUT,cal.DIGEST)
    assert all(result[k]==small[k]==old[k] for k in ("costs","risk","versions"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    assert old["sources"]["mac_reclaim_middle.py"]==o.sha(Path(cal.mid.__file__))
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([cal.DIGEST,cal.mid.union.SHA])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,mixed.__file__,cal.__file__,
        cal.mid.__file__,cal.mid.mac.__file__,m.__file__,pool.__file__,half.__file__,half.add.__file__,
        half.pool.__file__,half.add.obs.__file__,half.add.union.prior.__file__,m.five.stats.__file__,
        chain.__file__,chain.fv.__file__,c.__file__])})

    def start(name):
        raw,_,_,_,_,times,weekly = opening(name)[:7]
        broad,_,market,grid = complete(name)
        assert (times==grid).all()
        ref = old["periods"][name]
        base,copies = chain.extend(raw,weekly,ref["parents"])
        assert copies==ref["copies"]
        chain.check_book(base,ref["accounts"],market,grid)
        return base,ref["accounts"],broad,market,grid
    return result,start


def extension(name,inputs,source,ids,prefix):
    """Use the original priority and fixed fill universe. Deduplicate only after membership."""
    base,prior,_,market,grid = inputs
    feed = dict(half.add.obs.pc.subset(source,ids),accounts={})
    assert ids=={t["event"] for t in feed["tickets"] if not t["draw"]}
    half.pool.verify_marks(feed,market,grid)
    differences = {}
    def audit(*args):
        differences.update(half.audit(*args))
    data = half.add.compare(name,base,prior,feed,market,grid,lambda t:True,prefix=prefix,verify=audit)
    added = {v[len(prefix):] for v in data["added"]}
    assert added<=ids and len(added)+len(data["copies"])+len(data["aliases"])==len(ids)
    data.update(increment=m.five.stats.cell(feed["tickets"],added),btc_roundoff=differences)
    for label,a in data["accounts"].items():
        a["prior_bound"] = prior[label]["bound"]["peak"]
        assert a["bound"]["peak"]>=a["prior_bound"]-1.e-5
    if name=="recent":
        before = half.add.obs.disposition(prior["all"],mixed.ETH)
        assert "net" in before
        record = data["accounts"]["all"]
        others = {k:half.add.obs.disposition(record,k) for k in data["added"]
                  if "ETH-USDT-SWAP/2026-12-14/M2-A/" in k}
        data["eth"] = dict(before=before,after=half.add.obs.disposition(record,mixed.ETH),extra=others)
    return data


def admitted(feed,proof):
    """Map actual decision IDs and both matched draws back to the preregistered gate."""
    actual = {t["event"]:t for t in feed["tickets"] if not t["draw"]}
    assert proof.keys()<=actual.keys()
    for k,v in proof.items():
        assert v["signal"]==actual[k]["time"]-o.FIVE and v["side"]==actual[k]["side"]
        assert v["keep"]==(v["side"]*v["finish"]*v["close"]>=v["side"]*v["start"]*v["target"])
    return {k for k,v in proof.items() if v["keep"]}


def main(root):
    out = root/"okx26-mac-middle-swing.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = load()
    data = p.archive(FILE,SHA)
    assert all(data[k]==result[k] for k in ("versions","risk","costs"))
    assert swing.DIGEST in data["inputs"] and data["sources"]["mac_visible_swing.py"]==o.sha(Path(swing.__file__))
    result["inputs"].append(SHA)
    result["sources"]["mac_visible_swing.py"] = o.sha(Path(swing.__file__))
    for name in chain.WINDOWS:
        inputs = start(name)
        _,_,broad,market,grid = inputs
        prior = data["periods"][name]
        ids = admitted(broad,prior["proof"])
        chain.check_book(half.add.obs.pc.subset(broad,ids),prior["accounts"],market,grid)
        result["periods"][name] = extension(name,inputs,broad,ids,PREFIX)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
