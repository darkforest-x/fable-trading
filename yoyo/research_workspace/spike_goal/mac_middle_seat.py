"""Fund the fixed M4-A shadow-seat stream in the original Mac midpoint account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_middle_seat <directory>
Influence deletes original signal weeks from the allocation stage only. The
independent shadow observer and the original price feed stay unchanged.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_swing as mid
from . import mac_seat_at_close as shadow
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-seat-at-close-okx26-20261219-v1"/"okx26-mac-seat-at-close.json.gz"
DIGEST = "dce93eb6a2f096d088541db3e733386ca32885783c9f5bd39668b1af88510aef"
PREFIX = "Seat/"


def recover(book,proof):
    """Read only the verified shadow observer state as of each original confirmation."""
    tickets = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    keep = set()
    for k,v in proof.items():
        t = tickets[k]
        assert t["side"]==1 and t["model"]=="M4-A" and v["signal"]==t["time"]-o.FIVE
        held = v["held"]
        assert len(set(held))==len(held)<=c.SLOTS
        assert v["keep"]==(t["symbol"] not in held and len(held)<c.SLOTS)
        if v["keep"]:
            keep.add(k)
    return keep


def joined(base,broad,added):
    ids = {k[len(PREFIX):] for k in added if k.startswith(PREFIX)}
    assert len(ids)==len(added)
    result = {k:base[k]+[dict(t,event=PREFIX+t["event"]) for t in broad[k] if t["event"] in ids]
              for k in ("tickets","alternative")}
    assert not chain.cp.representatives(result["tickets"])
    return result


def evaluate(name,inputs,prior):
    base,_,broad,market,grid = inputs
    ids = recover(broad,prior["proof"])
    subset = mid.half.add.obs.pc.subset(broad,ids)
    chain.check_book(subset,prior["accounts"],market,grid)
    data = mid.extension(name,inputs,broad,ids,PREFIX)
    combined = joined(base,broad,data["added"])
    chain.check_book(combined,data["accounts"],market,grid)
    blocks = mid.cal.blocks(combined["tickets"])
    influence = {}
    for week,omit in sorted(blocks.items()):
        old = mid.cal.settle(base,omit,market,grid)
        new = mid.cal.settle(combined,omit,market,grid)
        delta = {k:v["end"]-old[k]["end"] for k,v in new.items()}
        influence[week] = dict(before=old,after=new,delta=delta,removed=len(omit))
    summary = {k:mid.cal.describe({w:d["delta"][k] for w,d in influence.items()}) for k in data["accounts"]}
    return dict(data,weeks=influence,summary=summary)


def main(root):
    out = root/"okx26-mac-middle-seat.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = mid.load()
    before = p.archive(SOURCE,DIGEST)
    assert all(result[k]==before[k] for k in ("versions","risk","costs"))
    assert shadow.DIGEST in before["inputs"] and before["sources"][shadow.RULE.name]==o.sha(shadow.RULE)
    assert before["sources"]["mac_seat_at_close.py"]==o.sha(Path(shadow.__file__))
    assert {k:tuple(v) for k,v in before["windows"].items()}==chain.WINDOWS
    result["inputs"].append(DIGEST)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,mid.__file__,shadow.__file__,
        shadow.RULE,mid.cal.__file__,chain.cap.__file__,chain.cc.__file__,chain.cp.__file__])})
    for name in chain.WINDOWS:
        result["periods"][name] = evaluate(name,start(name),before["periods"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
