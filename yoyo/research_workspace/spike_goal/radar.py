"""First active Mac plans using the two native range definitions on identical H1 prefixes.

.venv/bin/python -m yoyo.research_workspace.spike_goal.radar <directory>
"""
import hashlib
import inspect
import json
import math
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import capital as c
from . import observe as o
from . import peers as p

HOUR = 3600000
BRIDGE = Path(__file__).with_name("radar") / "main.swift"
ENGINES = {
    "PlaybookModelV3Engine": "fa2188538b75d526d6978058cb754fdb6bfd668c93d9ce671ace48987ae9e6d7",
    "PlaybookModelV4Engine": "dcfa778bf942753c89bc7c929629bacc99c0d0bfe32c6bc93a5458f644758663",
    "StructureRangeEngine": "61b8c903c990df70b93d891e57599a5d62935cd6a212001087b8eeb805194494",
    "StructureRangeConfirmation": "ddcf94254600865721dbc76820e2b563f784fb69454b72e6491b1f93c4221ec3",
}


def retest_clock(body):
    """Let the M15 evaluator consume the observed prefix, keeping the H1 context unchanged."""
    for old, new in [
        ("return closeSec <= lastClosedCloseTime + 1.0",
         "return closeSec <= (cutoffTime ?? lastClosedCloseTime) + 1.0"),
        ("m15Candles.filter { $0.confirmed && $0.time + 900 <= end }",
         "m15Candles.filter { $0.confirmed && $0.time + 900 <= cutoffTime }"),
        ("settings: settings, isLastEvalBarLive: false, cutoffTime: end",
         "settings: settings, isLastEvalBarLive: false, cutoffTime: cutoffTime"),
    ]:
        if body.count(old) != 1:
            raise ValueError("Unexpected M15 cutoff in native source")
        body = body.replace(old, new)
    return body


def compile_native(build, root, depth=False, quarters=False, *, bridge=None, transform=None):
    for name, expected in ENGINES.items():
        if o.sha(build.CORE / (name + ".swift")) != expected:
            raise ValueError("Changed native source: " + name)
    source = inspect.getsource(build.build)
    left = source.index('    if "init(structure: StructureRange)" in v3:')
    right = source.index('    for name, kind, types in [')
    # Keep the structure initializer, include V4, and copy the chosen annotation for identity only.
    marker = '        return (emitted, chosenRadar)'
    probe = '        if isLiveRange, let first = radarCands.first { RadarProbe.latest = first.ann }\n'
    if depth:
        probe += ('        if isLiveRange { RadarProbe.tail = radarCands.dropFirst().map'
                  ' { ($0.ann, $0.radar!) } }\n')
    hook = ('    assert v3.count(marker) == 1\n'
            '    v3 = v3.replace(marker, probe + marker)\n'
            '    v3 += "\\n" + "\\n".join(source(name) for name in additions)\n')
    if quarters:
        hook += '    v3 = retest_clock(v3)\n'
    if transform is not None:
        hook += '    v3 = transform(v3)\n'
    namespace = dict(vars(build), BRIDGE=bridge or BRIDGE, probe=probe, marker=marker, retest_clock=retest_clock,
                     transform=transform,
                     additions=["StructureRangeEngine", "StructureRangeConfirmation", "PlaybookModelV4Engine"])
    exec(compile(source[:left] + hook + source[right:], "<native-radar>", "exec"), namespace)
    return namespace["build"](root)


def levels(row, price, minimum):
    side, stop, final = row["side"], row["stop"], row["target"]
    if row["model"].startswith("M1-"):
        first = row["mid"]
    elif row["model"] == "M2-A":
        first = price + 2 * (price - stop)
    elif row["model"] in ("M4-A", "M2-D"):
        first = final
    else:
        raise ValueError("Unknown native plan")
    if (not all(math.isfinite(x) and x > 0 for x in [price, stop, first, final])
            or side * (price - stop) / price < minimum or side * (first - price) <= 0
            or side * (final - first) < 0):
        return None
    return [stop, first, final]


def reason(row, minimum):
    if "plan_time" not in row:
        return "no_plan"
    if type(row.get("score")) is not int or not 0 <= row["score"] <= 100:
        return "no_score"
    if row["model"].startswith("M1-"):
        if not row["t"] - HOUR <= row["plan_time"] < row["t"]:
            return "stale_retest"
    elif row.get("msb") != row["t"]:
        return "stale_break"
    if row["t"] + o.FIVE >= row["expires"]:
        return "expired"
    if levels(row, row["close"], minimum) is None:
        return "insufficient_room"
    return None


def payload(fw, symbols, batch, cut):
    start = batch["start"]
    book = {s: fw.Prefix(o.RUNTIME, s, start, cut).advance(cut)
            for s in symbols if s not in batch["missing"]}
    expires = fw.week_window(cut)["expires"]
    feed = dict(book=book, week=batch["week"], expires=expires // 1000,
                cut=cut // 1000, start=start // 1000)
    blob = json.dumps(feed, allow_nan=False, separators=(",", ":")).encode()
    return blob, expires, len(book)


def scan(exe, fw, symbols, batch, cut, compare=False, traps=False, depth=False, quarters=False):
    blob, expires, count = payload(fw, symbols, batch, cut)
    args = [exe] + (["--compare"] if compare else []) + (["--traps"] if traps else [])
    if depth:
        args += ["--depth"]
    if quarters:
        assert depth
        args += ["--quarters"]
    run = subprocess.run(args, input=blob, stdout=subprocess.PIPE, check=True)
    result = json.loads(run.stdout)
    result.update(expires=expires, feed_sha=hashlib.sha256(blob).hexdigest())
    expected = (count - 1) * ((cut - batch["start"]) // HOUR - 24)
    for arm in (("V3", "V4.2", "V4.2-both") if compare else ("V3", "V4.2")):
        assert sum(n for k, n in result["clocks"].items() if k.startswith(arm+"/")) == expected
    return result


def decisions(batches, fw, minimum, windows=None):
    seen = set()
    for batch in batches:
        start, end = (windows or o.PERIODS)[batch["period"]]
        for row in batch["rows"]:
            t = row["t"]
            row.update(week=batch["week"], expires=min(batch["expires"], end))
            if not start <= t < end:
                row["skip"] = "outside_period"
                continue
            key = (batch["period"], row["event"])
            if key in seen:
                row["skip"] = "repeat"
                continue
            seen.add(key)
            why = reason(row, minimum)
            if why:
                row["skip"] = why
                continue
            sym = row["symbol"]
            with fw.connect(o.RUNTIME, sym) as db:
                before, after = fw._read(db, sym, "5m", o.FIVE, t - o.FIVE, t + o.FIVE)
            if before[4] != row["close"] or after[0] != t:
                raise ValueError("Noncausal quote")
            row.update(entry_time=t + o.FIVE, entry=after[4])
            plan = levels(row, after[4], minimum)
            if plan is None:
                row["skip"] = "next_quote/insufficient_room"
            else:
                row["levels"] = plan


def run(compare=False, traps=False, depth=False, quarters=False, *, schedule=None, windows=None):
    data = p.archive(p.REVIEWS, p.INPUTS["reviews"])
    build, fw, paper = o.load_adapter()
    assert {k: tuple(v) for k, v in data["windows"].items()} == o.PERIODS
    assert (schedule is None) == (windows is None)
    windows = windows or o.PERIODS
    with tempfile.TemporaryDirectory() as root:
        exe = compile_native(build, Path(root), depth, quarters)
        sources = dict(engines=ENGINES, bridge=o.sha(BRIDGE), generated=o.sha(exe.parent / "Source.swift"),
                       desk=o.DESK, schedule=p.INPUTS["reviews"], version=subprocess.check_output(
                           ["swiftc", "--version"], text=True))

        def job(prior):
            result = scan(exe, fw, data["symbols"], prior, prior["cutoff"], compare, traps, depth, quarters)
            at = prior["prefix_check"]
            if at is not None:
                earlier = scan(exe, fw, data["symbols"], prior, at, compare, traps, depth, quarters)
                assert earlier["rows"] == [r for r in result["rows"] if r["t"] <= at]
                if depth:
                    assert earlier["expanded"] == [r for r in result["expanded"] if r["t"] <= at]
                if quarters:
                    assert earlier["early"] == [r for r in result["early"] if r["t"] <= at]
                result["prefix_sha"] = earlier["feed_sha"]
            return dict({k: v for k, v in prior.items() if k != "rows"}, **result)

        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = []
            for batch in pool.map(job, schedule if schedule is not None else data["batches"]):
                batches.append(batch)
                print(batch["period"], batch["week"], len(batch["rows"]), flush=True)
    decisions(batches, fw, paper.MIN_STOP_FRACTION, windows)
    for name in windows:
        for arm in (("V3", "V4.2", "V4.2-both") if compare else ("V3", "V4.2")):
            rows = [r for b in batches if b["period"] == name for r in b["rows"] if r["arm"] == arm]
            print(name, arm, Counter(r.get("skip", "selected") for r in rows),
                  Counter(r["model"] for r in rows if "levels" in r))
    return dict(windows=windows, symbols=data["symbols"], first=data["first"], sources=sources,
                minimum_stop=paper.MIN_STOP_FRACTION, batches=batches)


if __name__ == "__main__":
    out = Path(sys.argv[1]) / "okx26-radar.json.gz"
    if out.exists():
        raise FileExistsError(out)
    payload = c.pack(run())
    with out.open("xb") as stream:
        stream.write(payload)
