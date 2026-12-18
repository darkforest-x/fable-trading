"""Account for changed four-hour M1 decisions, preserving all unchanged controls.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.four_retest_capital <directory>
"""
from pathlib import Path
import sys

from . import capital as c
from . import four_hour_capital as h
from . import four_retest as f
from . import peers as p
from . import radar_capital as cap
from . import reclaim_capital as rc

FEED = "bc71464c6f107b829f513a2ea4f3667707b315200e63640f15097d7fbb18dbdf"
ORIGINAL = "16381871d57bd770276a6a2aba4c55570bb10d33e0beee68659178809be9f3c3"


def verify(earlier,now,changes):
    """Cross-check both controls and ambiguous parents outside the changed cases."""
    for part in ("tickets","alternative"):
        def index(book):
            return {cap.key(t):t for t in book[part] if t["event"] not in changes}
        assert index(earlier)==index(now)
    before = {t["event"]:t for t in earlier["tickets"] if not t["draw"]}
    after = {t["event"]:t for t in now["tickets"] if not t["draw"]}
    assert before.keys()-changes.keys()==after.keys()-changes.keys()
    for event,meta in changes.items():
        assert (event in before)==(meta["previous"]=="eligible")
        assert (event in after)==(meta["outcome"]=="eligible")
        if event in after:
            assert after[event]["time"]==meta["now"]+f.o.FIVE
            if event in before:
                assert before[event]["time"]>after[event]["time"]
    for arm,accounts in now["accounts"].items():
        for label,account in accounts.items():
            baseline = earlier["accounts"][arm][label]
            impact = rc.delta(baseline,account,set(changes))
            revised = [t for t in baseline["accepted"] if t["event"] in changes]
            impact.update(previous_n=len(revised),previous_net=sum(t["net"] for t in revised))
            account["impact"] = impact


def main(root):
    out = root/"okx26-four-retest-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-four-retest.json.gz",FEED)
    old = p.archive(f.BASE/"okx26-four-hour-capital.json.gz",ORIGINAL)
    assert feed["input"]==h.FEED
    result,caches = h.run(root,feed,FEED,__file__,old,ORIGINAL)
    for name,book in result["periods"].items():
        verify(old["periods"][name],book,feed["changes"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))
