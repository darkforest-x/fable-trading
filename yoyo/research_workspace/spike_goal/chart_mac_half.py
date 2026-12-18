"""Verify the 30m desktop call site, including when the auxiliary 15m feed is absent.

.venv/bin/python -m yoyo.research_workspace.spike_goal.chart_mac_half <directory>
The unpinned range list is authoritative. Compare all ranked candidates with
the latest-box projection at the same cutoff, never use history annotations.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_cloud as cf
from . import chart_half as half
from . import chart_monday_capital as cm
from . import four_hour as h
from . import observe as o
from . import peers as p

BASE = p.ROOT/"exp-spike-chart-half-okx26-20261219-v1"
AUX = "f9cbd09200eb4b464521080c43e0834f71281d80e4c276c2c5d0101dfe38bf05"
TAB = o.ROOT/"yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Workspace/ChartTabState.swift"
TAB_SHA = "6fbdfd004bf274f5acb0557f80c1f5d7034628eae55ff43862198a628d0002d5"


def source():
    text = half.source()
    marker = "            let snapshot = PlaybookModelV4Engine.compute("
    begin = text.index(marker)
    end = text.index("            collect(",begin)
    call = text[begin:end]
    assert call.count("m15Candles: q")==1 and call.count("Array(ranges.suffix(1))")==1
    call = call.replace("m15Candles: q","m15Candles: []")
    app = call.replace("Array(ranges.suffix(1))","ranges")
    probe = call.replace("let snapshot =","let lastOnly =")
    comparison = probe+"""            let projected = RadarProbe.ranked(lastOnly.liveRadar).map { $0.1 }
            RadarProbe.reset()
"""+app+"""            historyChecks += 1
            if lastOnly.liveRadar != snapshot.liveRadar ||
                projected != RadarProbe.ranked(snapshot.liveRadar).map({ $0.1 }) {
                historyDiffs += 1
            }
"""
    text = text[:begin]+comparison+text[end:]
    text = text.replace("var decisions = 0","var decisions = 0\nvar historyChecks = 0\nvar historyDiffs = 0")
    return text.replace('["rows":observer.rows,','["history_checks":historyChecks,"history_diffs":historyDiffs,"rows":observer.rows,')


def compare(prior,current):
    assert len(prior)==len(current)
    checks = diffs = 0
    seen = set()
    for a,b in zip(prior,current):
        assert all(a[k]==b[k] for k in ("period","week","half_sha","decisions","evaluated"))
        assert [t for t in a["rows"] if t["arm"]=="V3"]==[t for t in b["rows"] if t["arm"]=="V3"]
        assert b["history_checks"]==2*b["decisions"]
        if b["half_sha"] not in seen:
            seen.add(b["half_sha"])
            checks += b["history_checks"]
            diffs += b["history_diffs"]
    return dict(checks=checks,differences=diffs)


def main(root):
    out = root/"okx26-chart-mac-half.json.gz"
    if out.exists():
        raise FileExistsError(out)
    assert o.sha(TAB)==TAB_SHA
    original = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    auxiliary = p.archive(BASE/"okx26-chart-half.json.gz",AUX)
    data = h.extract(original,*o.load_adapter(),bridge_source=source,scan_fn=half.scan)
    route = compare(auxiliary["batches"],data["batches"])
    print("Range history",route,flush=True)
    data.update(period="m30",generator=o.sha(Path(__file__)),driver=o.sha(Path(h.__file__)),
                routing=route,chart_tab=TAB_SHA,auxiliary=AUX,aggregator=o.sha(Path(half.__file__)))
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))
