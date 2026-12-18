"""Observe auxiliary M2-B/C watches without changing any native order or bar.

.venv/bin/python -m yoyo.research_workspace.spike_goal.lines <directory>
Inject the additional 4H line notices into a private copy of the pinned Swift
bridge. Only existing desk decisions go to plan(). Extra events are telemetry.
"""
import json
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import FunctionType, SimpleNamespace

from . import capacity as k
from . import observe as o
from . import peers as p

INC = Path(__file__).with_name("m2_observer.swift.inc")
KINDS = ("M2-B","M2-C")
FOUR = 14400000


def observer_source(support):
    code = INC.read_text()
    if support:
        before = "nativeH4Candles: Array(a.f.dropLast()), cutoffTime: last.time"
        after = "nativeH4Candles: Array(a.f.dropLast()), settings: CloudV19Settings(tlShowSupport: true), cutoffTime: last.time"
        assert code.count(before) == 1
        return code.replace(before, after)
    return code


def compile_shadow(build, root, support=False):
    signature = "      func uid(_ kind: String, _ t: Double) -> String {"
    body = build.BRIDGE.read_text()
    assert body.count(signature) == 1 and '"lineBreak"' not in body
    bridge = root/"main.swift"
    bridge.write_text(body.replace(signature, observer_source(support)+signature))
    f = build.build
    invoke = FunctionType(f.__code__, dict(f.__globals__, BRIDGE=bridge), f.__name__, f.__defaults__, f.__closure__)
    return invoke(root), o.sha(bridge)


def validate(e, t):
    assert e["type"] == "lineBreak" and e["model"] in KINDS
    side = 1 if e["model"] == "M2-B" else -1
    assert e["dir"] == ("long" if side > 0 else "short")
    assert t % FOUR == 0 and e["born"]*1000 + 2*FOUR <= t
    assert side*(e["prevClose"]-e["prevLevel"]) <= 0 < side*(e["ref"]-e["origin"])
    assert e["origin"] > 0 and e["line"][0] < e["line"][2]


def record(reader, fw, start):
    log = {}

    class Watch(fw.judge.NativeMonitor):
        def step(self,h4,h,q,btc,events):
            t = start+q[-1]["end"]
            observations = super().step(h4,h,q,btc,events)
            for e in events:
                if e["model"] in KINDS:
                    validate(e,t)
                    assert e["key"] not in log and e["line"][2]*60000 + start <= e["born"]*1000
                    log[e["key"]] = dict(t=t, raw=e, visible_end=e["displayEnd"]*1000 >= t-FOUR, history=[])
            for v in observations:
                if v["model"] not in KINDS:
                    continue
                seq = log[v["key"]]["history"]
                if seq:
                    assert seq[-1]["t"] < t
                row = dict(t=t, stage=v["stage"], close=q[-1]["c"], rv=q[-1]["rv"])
                if row["stage"] == "review":
                    row.update(msb=v["msb"], stop=v["stop"])
                seq.append(row)
            return observations

    reader.__globals__["judge"] = SimpleNamespace(**dict(vars(fw.judge), NativeMonitor=Watch))
    return log


def verdict(trace):
    seq = trace["history"]
    assert seq and seq[0]["t"] == trace["t"]
    stages = [v["stage"] for v in seq]
    if stages[-1] == "cancel":
        assert stages[:-1] in ([], ["watch"], ["watch","retest"])
        return "extended" if len(seq) == 1 else stages[-2] + "_failed"
    assert stages == ["watch","retest","review"][:len(seq)] and len(seq) <= 3
    if stages[-1] == "review":
        side = 1 if trace["raw"]["model"] == "M2-B" else -1
        assert seq[2]["t"] >= seq[1]["t"] + 2*o.QUARTER
        assert seq[1]["rv"] < 1 < seq[2]["rv"] and side*(seq[2]["close"] - seq[2]["msb"]) > 0
        return "review"
    return stages[-1] + "_cutoff"


def week(prior, full, fw, paper, exe):
    name, start, cut = prior["period"],prior["start"],prior["cutoff"]
    left, right = o.PERIODS[name]
    symbols = tuple(s for s in full if s not in prior["missing"])

    def scan(end):
        reader, policy = k.adapter(fw,paper,symbols)
        log = record(reader,fw,start)
        batch = reader(o.RUNTIME,exe,end)
        assert batch["week"] == prior["week"] and batch["close_ms"] == end
        return batch, log, policy

    batch, log, policy = scan(cut)
    check = prior["prefix_check"]
    if check:
        short, early, _ = scan(check)
        assert short["reviews"] == [v for v in batch["reviews"] if v["observed"] <= check]
        assert early == {key:dict(x,history=[h for h in x["history"] if h["t"]<=check])
                         for key,x in log.items() if x["t"]<=check}
    extras = {r["key"]:r for r in batch["reviews"] if r["model"] in KINDS}
    assert len(extras) == sum(r["model"] in KINDS for r in batch["reviews"])
    baseline = dict(batch, reviews=[r for r in batch["reviews"] if r["model"] not in KINDS])
    original = o.decisions(baseline,left,right,policy,fw)
    assert json.dumps(original,sort_keys=True) == json.dumps(prior["rows"],sort_keys=True)
    saved = []
    for key,x in log.items():
        x["state"] = verdict(x)
        assert (x["state"]=="review") == (key in extras)
        if key in extras:
            a = extras[key]
            assert a["follow"] and a["score"] is None and x["history"][-1]["t"] == a["observed"]
            assert a["evidence"]["origin"] == x["raw"] and not a["evidence"]["blocked"]
        if x["t"] >= left or (key in extras and extras[key]["observed"]>=left):
            saved.append(dict(x, carried=x["t"]<left))
    return dict(week=prior["week"],period=name,start=start,cutoff=cut,checked=len(original),
                prefix_check=check,events=saved)


def run(support=False):
    frozen = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    build, fw, paper = o.load_adapter()
    for path, digest in frozen["sources"].items():
        if path!="swift":
            assert o.sha(o.SOURCE/path)==digest
    with tempfile.TemporaryDirectory() as tmp:
        exe, bridge_hash = compile_shadow(build,Path(tmp),support)
        assert o.sha(exe.parent/"Source.swift")==frozen["sources"]["swift"]
        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = []
            for b in pool.map(lambda v: week(v,frozen["symbols"],fw,paper,exe),frozen["batches"]):
                batches.append(b)
                if len(batches)%10 == 0:
                    print(len(batches), b["week"], flush=True)
    summary = {}
    for name in o.PERIODS:
        selected = [b for b in batches if b["period"]==name]
        entries = [v for b in selected for v in b["events"]]
        summary[name] = dict(checked=sum(b["checked"] for b in selected), carried=sum(t["carried"] for t in entries),
                             display_current=sum(v["visible_end"] for v in entries),
                             states=dict(Counter(v["raw"]["model"]+"/"+v["state"] for v in entries)))
        print(name,summary[name],flush=True)
    return dict(created=datetime.now(timezone.utc).isoformat(),windows=o.PERIODS,input=p.INPUTS["reviews"],
                sources=frozen["sources"], observer=o.sha(INC), compiled_bridge=bridge_hash,
                summary=summary,batches=batches)


def with_support():
    baseline = p.ROOT / "exp-spike-m2-lines-okx26-20261219-v1/okx26-m2-lines.json.gz"
    digest = "421975668dcf2074b97eb2cd3c4ce3014c2fa8bcac16f660fd6479e8dd87a96d"
    before = p.archive(baseline,digest)
    current = run(support=True)
    assert len(before["batches"]) == len(current["batches"])
    for old, new in zip(before["batches"],current["batches"]):
        control = [v for v in new["events"] if v["raw"]["model"] == "M2-B"]
        assert old == dict(new,events=control)
    return dict(current,control=digest,observer_support=True)


if __name__ == "__main__":
    if sys.argv[2:] not in ([],["--support"]):
        raise ValueError("Expected <output directory> [--support]")
    include = bool(sys.argv[2:])
    path = Path(sys.argv[1])/("okx26-m2-support.json.gz" if include else "okx26-m2-lines.json.gz")
    if path.exists():
        raise FileExistsError(path)
    payload = k.c.pack(with_support() if include else run())
    with path.open("xb") as f:
        f.write(payload)
