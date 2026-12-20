"""Reobserve every archived broad-book weekly cross on two physical Swift prefixes.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_v6_cross_prefix <directory>
Freeze invitations before contract deduplication or account selection. This audit
tests the listed positives, not whether the original search omitted any plans.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback

import numpy as np

from . import local_boxes_capital as boxes
from . import mac_backward_context as context
from . import mac_five_pool as five
from . import mac_v6_native_prefix as ref
from . import mac_v6_week_cross_paid as paid

m, cross, o, p = paid.m, paid.cross, ref.o, ref.p
FIVE = "Mac5"
EARLY = {ref.H4: ("early-history", five.e.SOURCE), ref.WEEK: ("early-week", context.single.SHA),
         "Mac15": ("early-single", ref.half.early.FEED),
         "M30": ("mac-add-half", "0b61a83f1a91713bc0a0b919eb190c1b3c61625f4d79653d9dd07c46de0c27c3"),
         "H2": ("mac-two-pool", "4a1ed0e73c32c2533a1e8595a34a5ddd4473f7729f1ba2b7af3d8fb4da7f2f68"),
         "H1": ("mac-hour-pool", "c8b72e42c28616896950a9261bbe641aa5299a24a8b9a2164b6db8cd5458d4a4"),
         FIVE: ("mac-five-pool", "663aebc18cdd6401ad977c1bd2a3e4e12619de877ae7741d9764224cd7109ed7")}
PRIOR = {"Mac15": "fixed", "M30": "half", "H2": "two", "H1": "hour", FIVE: "five"}
IDENTITY = p.ROOT/"exp-spike-mac-v6-window-identity-okx26-20261220-v1"/"okx26-mac-v6-window-identity.json.gz"
DIGEST = "2a6c0e4a42061099d8d64b1b41f7b42bf0bcc43d279dd66f955136aca9e7a91c"


def snapshot(raw):
    """Only invitation identity and the closed price evidence are exposed."""
    return [(n, k, v) for n, inv in raw["invitations"].items()
            for k, v in inv["evidence"].items() if v["supplement"]]


def branch(key):
    tag, rest = key.split("/", 1)
    if tag == "V3":
        return ref.H4, key
    if tag == "V4.2-both":
        return ref.LOCAL, key
    if tag not in {*PRIOR, ref.WEEK}:
        raise ValueError(key)
    return tag, rest


def auxiliary(batches):
    pairs = {(b["period"], b["feed_sha"]): b["rows"] for b in batches if not b.get("monday")}
    assert len(pairs) == sum(not b.get("monday") for b in batches)
    return pairs


def feeds(read, minimum):
    out, _ = ref.sources(read)
    out[FIVE] = read(five.LATE/"okx26-structure-five.json.gz", five.FEED)
    # Overlapping windows can share the payload but have different execution cutoffs.
    aux = auxiliary(out["Mac15"]["batches"])
    for b in out[ref.WEEK]["batches"]:
        b["reference"] = aux[b["period"], b["feed_sha"]]
    first = read(ref.hour.x.l.BASE/"okx26-quarter.json.gz", ref.hour.x.qc.FEED)
    assert first["sources"] == out["H1"]["sources"]
    out["H1"]["batches"].extend(first["batches"])
    initial = read(context.SOURCE, context.SHA)
    audit = cross.core.shared.watch.source.audit
    prev = read(audit.rec.SOURCE, audit.CONTEXT)
    old = {k: read(p.ROOT/f"exp-spike-{s}-okx26-20261219-v1"/f"okx26-{s}.json.gz", sha)
           for k, (s, sha) in EARLY.items()}
    assert all(v["minimum_stop"] == minimum for v in [initial, prev, first, *out.values(), *old.values()])
    for k, tag in PRIOR.items():
        out[k]["batches"].extend(old[k]["batches"]+prev[tag]["batches"])
    for k, arm in ((ref.LOCAL, "V4.2-both"), (ref.H4, "V3")):
        # Earlier standing archives retain just this arm per native source.
        for b in old[ref.H4]["batches"]+initial["batches"]:
            rows = [r for r in b["rows"] if r["arm"] == arm]
            out[k]["batches"].append(dict(b, rows=rows, slim=arm))
    for b in old[ref.WEEK]["batches"]+initial["weekly"]["batches"]:
        out[ref.WEEK]["batches"].append(dict(b, rows=b["m5"], reference=b["m15"]))
    return out


def route(job, data):
    n, key, evidence = job
    target, event = branch(key)
    symbol, at = evidence["symbol"], evidence["signal"]
    options = []
    for b in data[target]["batches"]:
        if b["period"] != n or not b["start"] < at < b["expires"]:
            continue
        for clock in (("reference", "rows") if target == ref.WEEK else ("rows",)):
            for r in b[clock]:
                if r["t"] == at and r["event"] == event:
                    options.append((clock, b, r))
    assert options, (n, key, at)
    if target == ref.WEEK:
        assert len(options) == len({v[0] for v in options})
        options.sort(key=lambda v: v[0] == "rows")
    else:
        assert len(options) == 1
    clock, batch, expected = options[0]
    assert expected["symbol"] == symbol and expected["side"] == evidence["side"] and symbol not in batch["missing"]
    return target, clock, batch, expected


def observe(exe, fw, target, batch, symbol, end):
    if target != FIVE:
        out, digest = ref.observe(exe, fw, target, batch, symbol, end)
        if "slim" in batch:
            out["rows"] = [r for r in out["rows"] if r["arm"] == batch["slim"]]
        return out, digest
    names = list(dict.fromkeys((ref.BTC, symbol)))
    blob, expiry, count = ref.radar.payload(fw, names, batch, end)
    assert expiry == batch["expires"] and count == len(names)
    flags = ["--monday"] if batch.get("monday") else []
    msg = json.loads(ref.h.mon.strip_prices(blob) if flags else blob)
    assert msg["cut"]*1000 == end
    for coin, row in msg["book"].items():
        with fw.connect(o.RUNTIME, coin) as db:
            candles = fw._read(db, coin, "5m", o.FIVE, batch["start"]-5*p.DAY, end)
        row["q"] = five.five.constituents(fw, candles, row["q"])
        for k, step in (("q", 300), ("h", 3600), ("f", 14400)):
            ref.ref.closed(row[k], step, end//1000)
        row.pop("low", None)
        row.pop("high", None)
    packet = json.dumps(msg, allow_nan=False, separators=(",", ":")).encode()
    run = subprocess.run([exe, *flags], input=packet, capture_output=True, check=True)
    out = json.loads(run.stdout)
    return dict(rows=[r for r in out["rows"] if r["symbol"] == symbol]), sha256(packet).hexdigest()

def weekly_choice(batch, expected, at):
    """At the delayed quote, compare each already priced V3 alias in the same origin quarter."""
    first = ref.ref.week.first
    arrival = at+o.FIVE
    key = first.key(dict(expected, time=arrival))
    streams = []
    for clock in ("reference", "rows"):
        sub = [r for r in batch[clock] if r["t"] <= at and r["arm"] == "V3" and r["symbol"] == expected["symbol"]]
        prepared, _ = boxes.executable(dict(batches=[dict(batch, rows=sub)]))
        orders = [dict(r, time=r["entry_time"], draw=0) for r in prepared["batches"][0]["rows"]]
        assert all(t["time"] == t["t"]+o.FIVE <= arrival for t in orders)
        streams.append([t for t in orders if first.key(t) == key])
    pick = first.select(*streams)[key]
    assert pick[0] == arrival and pick[2] == expected["event"]
    return ("reference", "rows")[pick[1]], sum(map(len, streams))


def verify(fw, exe, routed, evidence, minimum, *, observer=observe):
    target, clock, batch, expected = routed
    symbol, at = evidence["symbol"], evidence["signal"]
    observations, digests = [], []
    for end in (at-o.FIVE, at):
        output, digest = observer(exe, fw, target, batch, symbol, end)
        ref.check_history(output, batch, target, symbol, end)
        observations.append(output)
        digests.append(digest)
    row = ref.ref.first_publication(*observations, expected["event"], clock, at)
    assert row == ref.h.four.trim(expected)
    assert ref.radar.reason(dict(row, expires=expected["expires"]), minimum) is None
    boundary = fw.week_window(at)["start"]
    assert boundary == batch["start"] == evidence["boundary"] and boundary < at
    with fw.connect(o.RUNTIME, symbol) as db:
        start, = fw._read(db, symbol, "5m", o.FIVE, boundary-o.FIVE, boundary)
        previous, current = fw._read(db, symbol, "5m", o.FIVE, at-2*o.FIVE, at)
    assert (previous[0], current[0]) == (at-2*o.FIVE, at-o.FIVE)
    assert start[0] == boundary-o.FIVE and current[4] == row["close"]
    series = sorted({boundary, at-o.FIVE, at})
    values = {boundary: start[4], at-o.FIVE: previous[4], at: current[4]}
    proof = cross.signal(np.asarray(series), np.asarray([values[t] for t in series]), at, row["side"])
    assert dict(proof, symbol=symbol) == evidence
    # The first read beyond the signal cutoff is the delayed quote.
    with fw.connect(o.RUNTIME, symbol) as db:
        after, = fw._read(db, symbol, "5m", o.FIVE, at, at+o.FIVE)
    assert after[0] == at and after[4] == expected["entry"] and at+o.FIVE == expected["entry_time"]
    levels = ref.radar.levels(row, after[4], minimum)
    assert levels and levels == expected["levels"]
    rivals = None
    if target == ref.WEEK:
        chosen, rivals = weekly_choice(batch, expected, at)
        assert chosen == clock
    return dict(branch=target, clock=clock, row=row, digests=digests, price=after[4], quote=at+o.FIVE,
                expires=expected["expires"], levels=levels, crossing=proof, rivals=rivals,
                at_signal=ref.radar.levels(row, current[4], minimum),
                published=[{k: len(v) for k, v in obs.items()} for obs in observations])


def compare(item, receipt):
    row, at, price = item["row"], item["quote"], item["price"]
    assert receipt["signal"] == row["t"] == at-o.FIVE
    assert receipt["score"] == row["score"] and receipt["model"] == row["model"]
    digits = 10 if row["symbol"] == "PEPE-USDT-SWAP" else 7
    rounded = [round(x*price/price, digits) for x in item["levels"]]
    assert receipt["contract"] == [row["symbol"], at, item["expires"], row["side"], price, *rounded]


def main(root):
    target = root/"okx26-mac-v6-cross-prefix.json.gz"
    if target.exists():
        raise FileExistsError(target)
    inputs = []

    def read(path, digest):
        if digest not in inputs:
            inputs.append(digest)
        return p.archive(path, digest)

    raw = read(paid.SOURCE, paid.SHA)
    jobs = snapshot(raw)
    assert len(jobs) == len({(n, k) for n, k, _ in jobs}) == 503
    build, fw, paper = o.load_adapter()
    assert o.sha(ref.half.mac.TAB) == ref.half.mac.TAB_SHA
    origins = feeds(read, paper.MIN_STOP_FRACTION)
    tasks = [route(job, origins) for job in jobs]
    swift = subprocess.check_output(["swiftc", "--version"], text=True)
    assert swift == raw["swift_version"]
    sources = dict(raw["sources"])
    files = [__file__, ref.__file__, ref.ref.__file__, ref.radar.__file__, ref.h.__file__, ref.h.four.__file__,
             ref.h.local.__file__, ref.half.mac.__file__, ref.half.mac.half.__file__, ref.hour.__file__,
             ref.two.ret.__file__, ref.two.ret.two.__file__, ref.chart.__file__, ref.ref.five.__file__,
             fw.__file__, ref.half.mac.TAB, ref.radar.BRIDGE, five.__file__, five.five.__file__, five.five.BRIDGE,
             context.__file__, boxes.__file__, ref.ref.week.first.__file__, cross.__file__, cross.RULE]
    for f in map(Path, files):
        assert sources.setdefault(f.name, o.sha(f)) == o.sha(f)
    periods = {n: dict(proof={}, failures={}) for n in raw["windows"]}
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder = Path(tmp)

        def compile_one(k):
            if k != FIVE:
                return ref.compile_branch(build, folder, k, origins[k])
            meta = origins[k]["native"]
            assert meta["engines"] == ref.radar.ENGINES and meta["desk"] == o.DESK
            return ref.h.native(build, folder/k, five.five.source(), meta, False)

        exes = dict(zip(origins, pool.map(compile_one, origins)))
        print("compiled", sorted(exes), flush=True)

        def run(i):
            task = tasks[i]
            try:
                return verify(fw, exes[task[0]], task, jobs[i][2], paper.MIN_STOP_FRACTION), None
            except (AssertionError, ValueError, KeyError, subprocess.CalledProcessError) as err:
                last = traceback.extract_tb(err.__traceback__)[-1]
                return None, dict(branch=task[0], clock=task[1], error=type(err).__name__, detail=str(err),
                                  line=last.lineno, file=Path(last.filename).name)

        for i, (job, (proof, failure)) in enumerate(zip(jobs, pool.map(run, range(len(tasks)))), 1):
            n, k, _ = job
            if failure:
                periods[n]["failures"][k] = failure
            else:
                periods[n]["proof"][k] = proof
            if i % 50 == 0 or i == len(tasks):
                print(i, "checked", sum(len(v["failures"]) for v in periods.values()), "exceptions", flush=True)
    identity = read(IDENTITY, DIGEST)
    assert identity["windows"] == raw["windows"]
    for n, result in periods.items():
        for key, item in result["proof"].items():
            compare(item, identity["periods"][n]["broad"][key])
        result["counts"] = dict(Counter(item["branch"] for item in result["proof"].values()))
        invite = raw["invitations"][n]
        copies = invite["route"]["copies"]
        result["copies"] = sorted(copies)
        assert len(copies)+len(invite["route"]["added"]) == invite["invited"]
        assert len(result["proof"])+len(result["failures"]) == invite["invited"]
    result = dict(engines=ref.radar.ENGINES, desk=o.DESK, minimum_stop=paper.MIN_STOP_FRACTION,
                  inputs=inputs, sources=sources, swift_version=swift, windows=raw["windows"], periods=periods)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
