"""Replay only the archived H1 radar definition on two earlier historical intervals.

The older hourly archive supplies input timestamps and checksums, never its
expanded or quarter-hour decisions. Use the original Nautilus desk for receipts.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital, m1b_room, observe, peers, radar

BRIDGE_COMMIT = "b2cc2552a046b5f8f58b739dc4477cd8c36ca654"
OLDER = "exp-spike-mac-hour-pool-okx26-20261219-v1/okx26-mac-hour-pool"
RATES = "exp-spike-early-history-okx26-20261219-v1/okx26-early-rates.json.gz"
RAW = "c8b72e42c28616896950a9261bbe641aa5299a24a8b9a2164b6db8cd5458d4a4"
PAID = "ab5a00b9ad81f8d0b292b521f49a1a0842ef0a90eb1a85cbbd1fdca9818afc7f"
FEES = "9b3f1161305e89d3b46895fd6893475f2f4dadc2a9b8063b2b7b46f99520d8ba"
FEED = "okx26-m1b-earlier-signals.json.gz"
TRADES = "okx26-m1b-earlier-receipts.json.gz"


def compare_prefix(full, clipped, cut):
    assert [r for r in full if r["t"] <= cut] == clipped


def signal_fields(r):
    return {k:v for k,v in r.items() if k not in {"week","expires","skip","entry_time","entry","levels"}}


def collect():
    build, fw, paper = observe.load_adapter()
    ref = peers.archive(peers.ROOT/next(iter(m1b_room.INPUTS)), radar_hash())
    old = peers.archive(peers.ROOT/(OLDER+".json.gz"), RAW)
    assert old["minimum_stop"] == ref["minimum_stop"] == paper.MIN_STOP_FRACTION
    assert old["first"] == ref["first"] and old["symbols"] == ref["symbols"]
    symbols, windows = old["symbols"], old["windows"]
    assert windows["winter"][1] == windows["summer"][0]
    assert windows["summer"][1] == ref["windows"]["preceding"][0]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bridge = root/"main.swift"
        bridge.write_bytes(subprocess.check_output(["git","show", BRIDGE_COMMIT+":"+str(
            radar.BRIDGE.relative_to(observe.ROOT))]))
        assert observe.sha(bridge) == ref["sources"]["bridge"]
        exe = radar.compile_native(build, root, bridge=bridge)
        assert observe.sha(root/"Source.swift") == ref["sources"]["generated"]

        def run(b):
            full = radar.scan(exe, fw, symbols, b, b["cutoff"])
            assert full["feed_sha"] == b["feed_sha"] and full["expires"] == b["expires"]
            if b.get("prefix_check") is not None:
                clip = radar.scan(exe, fw, symbols, b, b["prefix_check"])
                assert clip["feed_sha"] == b["clip_sha"]
                compare_prefix(full["rows"], clip["rows"], b["prefix_check"])
            meta = ("week","period","start","cutoff","missing")
            return dict({k:b[k] for k in meta}, prefix_check=b.get("prefix_check"), **full)

        for name in ref["windows"]:
            sample = next(b for b in ref["batches"] if b["period"]==name
                          and b["prefix_check"] is None and any(r["model"]=="M1-B" for r in b["rows"]))
            check = run(sample)
            assert check["rows"] == [signal_fields(r) for r in sample["rows"]]
            print("Reproduced", name, sample["week"], len(check["rows"]), flush=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = []
            for b in pool.map(run, old["batches"]):
                batches.append(b)
                print(b["period"], b["week"], len(b["rows"]), flush=True)
    radar.decisions(batches, fw, paper.MIN_STOP_FRACTION, windows)
    for b in batches:
        b["rows"] = [r for r in b["rows"] if r["model"] == "M1-B"]
    return dict(windows=windows, batches=batches, symbols=symbols, first=old["first"],
                minimum_stop=old["minimum_stop"], bridge=BRIDGE_COMMIT, sources=ref["sources"],
                inputs=[RAW, radar_hash()], script=observe.sha(Path(__file__)),
                commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip())


def radar_hash():
    return next(iter(m1b_room.INPUTS.values()))


def main(root):
    out = root/FEED
    if out.exists():
        raise FileExistsError(out)
    feed = collect()
    print(Counter((r["arm"],r.get("skip","priced")) for b in feed["batches"] for r in b["rows"]))
    with out.open("xb") as f:
        f.write(capital.pack(feed))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
