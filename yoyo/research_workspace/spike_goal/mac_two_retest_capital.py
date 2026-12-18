"""Settle the closed-quarter H2 replay on the same funding and execution paths.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_two_retest_capital <directory> <feed SHA>
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import four_retest_capital as earlier
from . import mac_two_hour_capital as ref
from . import mac_two_retest as signal
from . import observe as o
from . import peers as p

LEDGER = "4880571510ad0f50540b87ebc8cb6c2aeb26b439df0ad3cf71611b8beb9b3095"


def verify(old,actual,revised):
    earlier.verify(old,actual,revised)
    for arm,accounts in actual["accounts"].items():
        group = [t for t in actual["tickets"] if t["event"].startswith(arm+"/")]
        actual.setdefault("paired",{})[arm] = chain.study.paired_sample(dict(chain.cc.groups(group)))
        for label,v in accounts.items():
            assert v["prior"]["end"]==old["accounts"][arm][label]["end"]
            if not any(k.startswith(arm+"/") for k in revised):
                assert v["impact"]["delta"]==0


def main(root,digest):
    out = root/"okx26-mac-two-retest-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(root/"okx26-mac-two-retest.json.gz",digest)
    prior = p.archive(signal.BASE/"okx26-mac-two-hour-capital.json.gz",LEDGER)
    result,_,_,books,fees,rolling = ref.load(digest)
    assert all(prior[k]==result[k] for k in ("period","versions","costs","risk","seed"))
    assert data["input"]==signal.FEED and signal.FEED in prior["inputs"]
    assert data["period"]==result["period"] and data["native"]["engines"]==signal.two.radar.ENGINES
    assert {k:tuple(v) for k,v in data["windows"].items()}==result["windows"]
    assert prior["sources"]["nautilus_independent.py"]==result["sources"]["nautilus_independent.py"]
    result["inputs"].extend([signal.FEED,LEDGER])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,earlier.__file__])})
    feed,result["excluded"] = ref.lb.executable(data)
    assert not result["excluded"] and not prior["excluded"]
    engine = {k:v for k,v in result.items() if k!="periods"}
    caches = []
    for name in chain.x.WINDOWS:
        old = prior["periods"][name]
        before = ref.fw.identify(name,old,fees,rolling)
        rates,shared,common = fees,None,set()
        if name=="recent":
            rates = rolling["funding"]
            shared,common = ref.h.rolling_reuse(result["periods"]["primary"],feed,rolling,fees)
        keep = chain.rc.actuals(old,chain.rc.actuals(books["4H"][name],
                                  chain.rc.actuals(books["15m"][name],shared)))
        book,used = chain.cap.period(name,feed,rates,root,engine,arms=ref.h.chart.ARMS,
                         reuse=ref.h.same_cohort(old,keep),windows=chain.x.WINDOWS,partial=True,
                         tradables=feed["symbols"],binary_btc=True)
        assert common<=set(book["reused"])
        caches.extend(used)
        ref.check(book,[r for b in feed["batches"] if b["period"]==name for r in b["rows"]])
        ref.h.inspect(name,book,fees,rolling,before)
        verify(old,book,data["changes"][name])
        result["periods"][name] = book
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
