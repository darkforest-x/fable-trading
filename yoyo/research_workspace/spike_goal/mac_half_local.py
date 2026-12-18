"""Replay the desktop M30 chart with only the fixed-hour option disabled.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_half_local <directory>
The live client supplies closed auxiliary M15 candles for this option. Validate
the unchanged V3 path and both V4 modes on the same archived calendar.
"""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import chart_mac_half as mac
from . import depth
from . import mac_add_half as fixed
from . import observe as o
from . import peers as p
from . import radar
from . import recent as u

BASE = p.ROOT/"exp-spike-mac-add-half-okx26-20261219-v1"
FEED = "0b61a83f1a91713bc0a0b919eb190c1b3c61625f4d79653d9dd07c46de0c27c3"


def source():
    body = mac.source()
    marker = "precondition(PlaybookV3RangeScope.structure.usesQuarterHourRetests(.m30))"
    settings = """var settings = StructureRangeSettings.default
settings.fixedH1OnLowerPeriods = false
precondition(settings.rangePeriod(for: .m30) == .m30 && settings.useLastTest)"""
    for a,b,n in ((marker,marker+"\n"+settings,1),
                  ("compute(candles: closed(a.h, 3600, at), period: .h1","compute(candles: bars, period: .m30",1),
                  ("rangePeriod: .h1","rangePeriod: .m30",2),
                  ("m15Candles: []","m15Candles: q",2)):
        assert body.count(a)==n
        body = body.replace(a,b)
    return body


def check(old,new):
    assert all(old[k]==new[k] for k in ("period","week","half_sha","decisions","evaluated","history_checks"))
    assert [r for r in old["rows"] if r["arm"]=="V3"]==[r for r in new["rows"] if r["arm"]=="V3"]


def inputs():
    first = p.archive(BASE/"okx26-mac-add-half.json.gz",FEED)
    last = p.archive(fixed.BASE/"okx26-chart-mac-half.json.gz",fixed.FEED)
    assert first["inputs"]==[fixed.early.FEED,fixed.FEED]
    assert all(first[k]==last[k] for k in ("native","symbols","first","minimum_stop","chart_tab","period"))
    assert first["native"]["engines"]==radar.ENGINES and first["chart_tab"]==o.sha(mac.TAB)==mac.TAB_SHA
    assert {k:tuple(v) for doc in (first,last) for k,v in doc["windows"].items()}==chain.WINDOWS
    return first,last


def main(root):
    out = root/"okx26-mac-half-local.json.gz"
    if out.exists():
        raise FileExistsError(out)
    first,last = inputs()
    build,fw,paper = o.load_adapter()
    assert first["minimum_stop"]==paper.MIN_STOP_FRACTION
    batches = first["batches"]+last["batches"]
    unique = {b["feed_sha"]:b for b in batches}
    data = {k:first[k] for k in ("symbols","first","minimum_stop","chart_tab","period")}
    data.update(inputs=[FEED,fixed.FEED],windows=chain.WINDOWS,batches=[],sources={v.name:o.sha(v) for v in map(Path,
                [__file__,fixed.__file__,mac.__file__,mac.half.__file__,radar.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=path)
        data["native"] = dict(bridge=o.sha(path),generated=o.sha(folder/"Source.swift"),engines=radar.ENGINES,
                              desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        assert data["native"]["generated"]==first["native"]["generated"]
        fixed.run(list(unique.values()),data,exe,fw)
    index = {b["feed_sha"]:b for b in data["batches"]}
    assert index.keys()==unique.keys()
    rebuilt = []
    for old in batches:
        new = deepcopy(index[old["feed_sha"]])
        new.update({k:old[k] for k in fixed.META if k in old})
        rebuilt.append(new)
    radar.decisions(rebuilt,fw,paper.MIN_STOP_FRACTION,chain.WINDOWS)
    for old,new in zip(batches,rebuilt):
        check(old,new)
    prior = {k:r for k,r in depth.index(rebuilt,"primary").items() if r["t"]>=u.START}
    now = {k:r for k,r in depth.index(rebuilt,"recent").items() if r["t"]<u.SPLIT}
    stats = dict(inputs=len(index),clips=sum("clipped" in b for b in index.values()),shared=len(prior),
                 extended=mac.h.mon.overlap(prior,now),
                 **{k:sum(v[k] for v in index.values()) for k in ("history_diffs","history_checks","decisions")})
    data.update(batches=rebuilt,validation=stats)
    print(stats,flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))
