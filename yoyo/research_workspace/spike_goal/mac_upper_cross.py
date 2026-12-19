"""Detect the first higher crossing of the visible single H1 extension on M15.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_upper_cross <directory>
Freeze the original chart range before the M15 wick. Keep the same packet
boundaries, original evaluation clocks, and clipped cache-off checks as the low.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import mac_cross_reclaim as lower
from . import mac_first_cross as low
from . import mac_half_follow as m
from . import observe as o
from . import peers as p


def source():
    text = low.source()
    for before,after in [('previous.close >= b.lower && bar.low < b.lower','previous.close <= b.upper && bar.high > b.upper'),
                         ('"low":bar.low, "line":b.lower','"high":bar.high, "line":b.upper'),
                         ('+ "/cross/" +','+ "/crossUp/" +')]:
        assert text.count(before)==1
        text = text.replace(before,after)
    return text


def check(r,start,cut):
    assert start<r["t"]<=cut and r["t"]%o.QUARTER==0
    assert r["ready"]<=r["t"]-o.QUARTER
    assert 0<r["previous"]<=r["line"]<r["high"]
    assert r["upper"]>r["bottom"] and r["line"]==r["upper"]+.618*(r["upper"]-r["bottom"])


def collect(exe,fw,symbols,b):
    scan = m.scoped(low.scan,check=check)
    return m.scoped(low.collect,scan=scan)(exe,fw,symbols,b)


def main(root):
    out = root/"okx26-mac-upper-cross.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(lower.ROOT/"okx26-mac-first-cross.json.gz",lower.FEED)
    pairs = list(low.inputs())
    unique = {b["feed_sha"]:b for _,packet in pairs for b in packet["batches"]}
    assert prior["symbols"]==pairs[0][0]["symbols"] and prior["native"]["engines"]==low.radar.ENGINES
    build,fw,_ = o.load_adapter()
    data = dict(inputs=[lower.FEED,*prior["inputs"]],symbols=prior["symbols"],windows=low.chain.WINDOWS,batches=[],
                sources={v.name:o.sha(v) for v in map(Path,[__file__,low.__file__,m.__file__,low.radar.__file__,
                                             low.packets.__file__,low.packets.fixed.__file__,low.mac.s.chart.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder/"main.swift"
        path.write_text(source())
        exe = low.radar.compile_native(build,folder,depth=True,bridge=path)
        data["native"] = dict(bridge=o.sha(path),generated=o.sha(folder/"Source.swift"),engines=low.radar.ENGINES,
                              desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        assert data["native"]["generated"]==prior["native"]["generated"]
        low.packets.fixed.run(list(unique.values()),data,exe,fw,fn=collect)
    assert len(unique)==len(prior["batches"])==len(data["batches"])
    for a,b in zip(prior["batches"],data["batches"]):
        assert all(a[k]==b[k] for k in ("feed_sha","decisions","known"))
        assert ("clipped" in a)==("clipped" in b)
    print(len(unique),sum(len(b["rows"]) for b in data["batches"]),
          {k:sum(b.get(k,0) for b in data["batches"]) for k in ("clipped","decisions","known")})
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))
