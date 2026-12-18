"""First active recovery plans from the registered V4.2 15m chart on its H1 range.

.venv/bin/python -m yoyo.research_workspace.spike_goal.reclaim <directory>
The observed OHLCV and BTC prefixes, weekly warmup, and horizons are exactly those
of the frozen leaders. No old annotation, pivot label or future cutoff filters a plan.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import depth
from . import leaders as l
from . import observe as o
from . import peers as p
from . import quarter_capital as qc
from . import radar
from . import recent as u
from . import recent_capital as uc
from . import recent_occupied as wide

WINDOWS = {**o.PERIODS, **u.WINDOWS}
REFERENCE = p.ROOT / "exp-playbook-v4-v3-recovery-okx26-20261218-v1" / "okx26-events.json"
ARCHIVE = "2c7eb08a1be6c501b80c81ddca7351a6b2c9f8cb70713b8e53f9e0719eb1cee9"
BRIDGE = radar.BRIDGE.with_name("reclaim.swift.inc")


def native(build, root, body=BRIDGE):
    head, sep, _ = radar.BRIDGE.read_text().partition("let msg = try JSONDecoder()")
    assert sep and "struct Observer" in head
    bridge = root/"main.swift"
    bridge.write_text(head+body.read_text())
    exe = radar.compile_native(build, root, depth=True, bridge=bridge)
    return exe, dict(source=o.sha(root/"Source.swift"), bridge=o.sha(bridge), engines=radar.ENGINES,
                     desk=o.DESK, version=subprocess.check_output(["swiftc","--version"], text=True))


def check(t):
    assert t["model"] == "M1-C" and t["recovery"] and t["side"] == 1
    assert t["ready"] <= t["broken"] < t["msb"] <= t["t"]
    assert t["extreme"] < t["line"] < t["low"] < t["high"]
    if "plan_time" in t:
        assert t["plan_time"] + o.QUARTER <= t["t"]
        assert t["mid"] == (t["low"]+t["high"])/2 and t["target"] == t["high"]
        if t["plan_time"] + o.QUARTER == t["t"]:
            assert t["reference"] == t["close"]


def scan(exe, fw, symbols, batch, at, exhaustive=False, *, validate=check):
    raw, expires, n = radar.payload(fw, symbols, batch, at)
    cmd = [exe]+(["--exhaustive"] if exhaustive else [])
    result = json.loads(subprocess.check_output(cmd, input=raw))
    assert result["decisions"] == (n-1)*((at-batch["start"])//o.QUARTER-96)
    for t in result["rows"]:
        validate(t)
    result.update(feed_sha=hashlib.sha256(raw).hexdigest(), expires=expires)
    return result


def schedule(archives):
    distinct = {}
    order = []
    for data in archives:
        for batch in data["batches"]:
            b = {k:batch[k] for k in ("period","week","start","cutoff","prefix_check","missing","feed_sha")}
            key = b["feed_sha"]
            prior = distinct.setdefault(key, b)
            assert all(prior[k] == b[k] for k in ("week","start","cutoff","missing"))
            order.append((b["period"],key))
    return distinct, order


def review(data):
    assert o.sha(REFERENCE) == ARCHIVE
    known = json.loads(REFERENCE.read_text())
    audit = {}
    for name,(start, end) in WINDOWS.items():
        native_events = depth.index(data["batches"], name)
        actual = {(r["symbol"],r["t"]) for r in native_events.values()}
        source = {(r["symbol"]+"-USDT-SWAP",r["t4"]*1000) for r in known["events"]
                  if "t4" in r and start <= r["t4"]*1000 < end and r["symbol"] != "BTC"}
        audit[name] = dict(shared=sorted(source & actual), archive_only=sorted(source-actual),
                           weekly_only=sorted(actual-source), stages=dict(Counter(
                               t.get("skip","eligible") for t in native_events.values())))
        print(name,"identities",len(actual),len(source),len(source & actual),audit[name]["stages"])
    shared = {k:v for k,v in depth.index(data["batches"],"primary").items() if v["t"] >= u.START}
    assert shared == {k:v for k,v in depth.index(data["batches"],"recent").items() if v["t"] < u.SPLIT}
    return audit


def run(body=BRIDGE, *, validate=check):
    prior = p.archive(l.BASE/"okx26-quarter.json.gz", qc.FEED)
    recent = p.archive(wide.BASE/"okx26-recent.json.gz", uc.FEED)
    assert prior["symbols"] == recent["symbols"] and prior["first"] == recent["first"]
    build, fw, paper = o.load_adapter()
    tasks, order = schedule((prior,recent))
    with tempfile.TemporaryDirectory() as scratch:
        exe, sources = native(build, Path(scratch), body)

        def job(b):
            result = scan(exe,fw,prior["symbols"],b,b["cutoff"],validate=validate)
            assert result["feed_sha"] == b["feed_sha"]
            if b["prefix_check"]:
                at = b["prefix_check"]
                clip = scan(exe,fw,prior["symbols"],b,at,True,validate=validate)
                assert clip["rows"] == [r for r in result["rows"] if r["t"] <= at]
                assert clip["steps"] == [r for r in result["steps"] if r["t"] <= at]
                result["clip_sha"] = clip["feed_sha"]
            return dict(b, **result)

        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = {}
            for b in pool.map(job,tasks.values()):
                batches[b["feed_sha"]] = b
                print(b["week"],len(b["rows"]),b["evaluated"],flush=True)
    work = [dict(deepcopy(batches[key]),period=name) for name,key in order]
    radar.decisions(work,fw,paper.MIN_STOP_FRACTION,WINDOWS)
    return dict(windows=WINDOWS, inputs=[qc.FEED,uc.FEED], sources=sources, symbols=prior["symbols"],
                first=prior["first"], minimum_stop=paper.MIN_STOP_FRACTION, batches=work)


def main(root):
    out = root/"okx26-reclaim.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = run()
    data.update(audit=review(data), reference=ARCHIVE)
    payload = c.pack(data)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
