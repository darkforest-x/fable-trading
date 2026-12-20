"""Recheck only first-M5 Mac invitations that failed before a Monday range existed.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_v6_cross_boundary <directory>
The structure bridge takes closed M5, H1 and H4 bars, never Monday high/low.
The first M5 publication must match the original packet byte for byte.
"""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_v6_cross_prefix as check

m, o, p, ref = check.m, check.o, check.p, check.ref
SOURCE = p.ROOT/"exp-spike-mac-v6-cross-prefix-okx26-20261220-v1"/"okx26-mac-v6-cross-prefix.json.gz"
SHA = "c85b7c0567a908de8b0d468f7b8811b16c8da2cca68229854d1e805f39539435"


def candle(t, a, h, low, close, vol):
    return dict(time=t//1000, open=a, high=h, low=low, close=close, volume=vol, confirmed=True, first_week=False)


def series(fw, symbol, start, end):
    """Same UTC warmup and constituents as Prefix, without evaluating an empty daily range."""
    if end not in (start, start+o.FIVE):
        raise ValueError("Expected the week boundary or the first close")
    left = start-5*p.DAY
    first = left//fw.PERIODS["f"]*fw.PERIODS["f"]
    result = dict(name=symbol.split("-")[0])
    with fw.connect(o.RUNTIME, symbol) as db:
        raw = fw._read(db, symbol, "5m", o.FIVE, first, end)
        for k, days, name in (("f", 50, "4H"), ("h", 16, "1H")):
            step = fw.PERIODS[k]
            warm = (start-days*p.DAY+step-1)//step*step
            rows = fw._read(db, symbol, name, step, warm, first)
            complete = fw.aggregate_5m_candles(raw, step//o.FIVE)
            values = [candle(*r) for r in rows]
            values.extend(candle(*(r[f] for f in ("time", "open", "high", "low", "close", "volume")))
                          for r in complete)
            result[k] = values
        result["q"] = [candle(*r) for r in raw if r[0] >= left]
    for k, seconds in (("q", 300), ("h", 3600), ("f", 14400)):
        ref.ref.closed(result[k], seconds, end//1000)
    return result


def observe(exe, fw, target, batch, symbol, end):
    start = batch["start"]
    assert target == check.FIVE and batch["monday"] and fw.week_window(end)["start"] == start
    names = list(dict.fromkeys((ref.BTC, symbol)))
    book = {s: series(fw, s, start, end) for s in names}
    msg = dict(book=book, week=batch["week"], expires=batch["expires"]//1000, cut=end//1000, start=start//1000)
    blob = json.dumps(msg, allow_nan=False, separators=(",", ":")).encode()
    data = json.loads(subprocess.check_output([exe, "--monday"], input=blob))
    assert data["decisions"] == len(names)*((end-start)//o.FIVE)
    pair = dict(rows=[r for r in data["rows"] if r["symbol"] == symbol]), sha256(blob).hexdigest()
    if end == start:
        assert not data["rows"] and not data["evaluated"]
    else:
        assert pair == check.observe(exe, fw, target, batch, symbol, end)
    return pair


def reconcile(archive, raw, resolved):
    combined = {}
    for n, before in archive["periods"].items():
        assert before["failures"].keys() == resolved[n].keys()
        assert not before["proof"].keys() & resolved[n].keys()
        all_keys = before["proof"].keys() | resolved[n].keys()
        assert all_keys == {k for k, v in raw["invitations"][n]["evidence"].items() if v["supplement"]}
        prefix = check.cross.PREFIX
        copies = {k.removeprefix(prefix) for k in before["copies"]}
        orders = raw["periods"][n]["all"]["chronological"]["orders"]
        funded = {t["event"].removeprefix(prefix) for t in orders if t["event"].startswith(prefix)}
        assert copies <= all_keys and funded <= all_keys-copies
        combined[n] = dict(proof=resolved[n], reused=len(before["proof"]), total=len(all_keys),
                           copies=len(copies), funded=len(funded), recovered_funded=sorted(funded & resolved[n].keys()))
    return combined


def main(root):
    target = root/"okx26-mac-v6-cross-boundary.json.gz"
    if target.exists():
        raise FileExistsError(target)
    archive = p.archive(SOURCE, SHA)
    raw = p.archive(check.paid.SOURCE, check.paid.SHA)
    identity = p.archive(check.IDENTITY, check.DIGEST)
    assert archive["windows"] == raw["windows"] == identity["windows"]
    build, fw, paper = o.load_adapter()
    assert archive["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    assert archive["minimum_stop"] == paper.MIN_STOP_FRACTION
    assert archive["engines"] == ref.radar.ENGINES and archive["desk"] == o.DESK
    assert archive["sources"][Path(fw.__file__).name] == o.sha(Path(fw.__file__))
    inputs = [SHA, check.paid.SHA, check.DIGEST]

    def read(path, digest):
        assert digest in archive["inputs"]
        inputs.append(digest)
        return p.archive(path, digest)

    jobs = [job for job in check.snapshot(raw) if job[1] in archive["periods"][job[0]]["failures"]]
    assert len(jobs) == 4
    data = check.feeds(read, paper.MIN_STOP_FRACTION)
    meta = data[check.FIVE]["native"]
    assert meta["engines"] == ref.radar.ENGINES and meta["desk"] == o.DESK
    resolved = {n: {} for n in archive["windows"]}
    with tempfile.TemporaryDirectory() as tmp:
        exe = ref.h.native(build, Path(tmp)/"Mac5", check.five.five.source(), meta, False)
        for job in jobs:
            n, k, evidence = job
            error = archive["periods"][n]["failures"][k]
            assert error["branch"] == check.FIVE and error["file"] == "playbook_forward.py"
            assert evidence["signal"] == evidence["boundary"]+o.FIVE
            routed = check.route(job, data)
            result = check.verify(fw, exe, routed, evidence, paper.MIN_STOP_FRACTION, observer=observe)
            check.compare(result, identity["periods"][n]["broad"][k])
            resolved[n][k] = result
            print(n, k, result["published"], flush=True)
    periods = reconcile(archive, raw, resolved)
    sources = {f.name: o.sha(f) for f in map(Path, (__file__, check.__file__, fw.__file__,
                                                     check.five.five.__file__, check.five.five.BRIDGE))}
    result = dict(sources=sources, inputs=list(dict.fromkeys(inputs)), periods=periods,
                  windows=archive["windows"], swift_version=archive["swift_version"], engines=archive["engines"])
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
