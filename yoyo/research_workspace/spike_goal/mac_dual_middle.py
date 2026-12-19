"""Observe lower 1.618 crossings on the dual-confirmed Mac H1 structure.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_dual_middle <directory>
Change only the confirmation mode, on exactly the archived single-mode packets.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_cross_reclaim as lower
from . import mac_first_cross as single
from . import observe as o
from . import peers as p
from . import radar


def source():
    raw = single.source()
    key = "useLastTest:true,confirmationMode: .singleSide"
    assert raw.count(key)==1
    return raw.replace(key,key.replace(".singleSide",".bothSides"))


def main(root):
    path = root/"okx26-mac-dual-middle.json.gz"
    if path.exists():
        raise FileExistsError(path)
    control = p.archive(lower.ROOT/"okx26-mac-first-cross.json.gz",lower.FEED)
    assert control["sources"][Path(single.__file__).name]==o.sha(Path(single.__file__))
    pairs = list(single.inputs())
    unique = {b["feed_sha"]:b for _,doc in pairs for b in doc["batches"]}
    assert list(unique)==[b["feed_sha"] for b in control["batches"]]
    assert control["symbols"]==pairs[0][0]["symbols"]
    assert {k:tuple(v) for k,v in control["windows"].items()}==chain.WINDOWS
    data = dict(inputs=[lower.FEED,*control["inputs"]],batches=[],windows=chain.WINDOWS,
                confirmation="bothSides",symbols=control["symbols"],sources=dict(control["sources"]))
    data["sources"][Path(__file__).name] = o.sha(Path(__file__))
    build,fw,_ = o.load_adapter()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        bridge = folder/"main.swift"
        bridge.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=bridge)
        native = dict(bridge=o.sha(bridge),generated=o.sha(folder/"Source.swift"),engines=radar.ENGINES,
                      desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        assert dict(native,bridge=control["native"]["bridge"])==control["native"]
        assert native["bridge"]!=control["native"]["bridge"]
        data["native"] = native
        single.packets.fixed.run(list(unique.values()),data,exe,fw,fn=single.collect)
    assert len(data["batches"])==len(unique)
    for b,ref in zip(data["batches"],control["batches"]):
        assert all(b[k]==ref[k] for k in ("feed_sha","decisions"))
        assert ("clipped" in b)==("clipped" in ref)
    print({k:sum(b.get(k,0) for b in data["batches"]) for k in ("clipped","decisions","known")})
    with path.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))
