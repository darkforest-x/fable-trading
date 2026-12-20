"""Recheck the union of original and relative-break funded native plan IDs.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_v6_funded_prefix <directory>
This as-of audit never selects a plan from its net result. Read original
M5 closes through the decision, then reconcile the M5 delayed quote and
the fixed Nautilus contract. Keep any source or publication exceptions.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback

import numpy as np

from . import mac_v6_cross_boundary as boundary
from . import mac_v6_relative_break as rule

check, m, o, p, ref = boundary.check, boundary.m, boundary.o, boundary.p, boundary.ref
BREAK = "8b34110a97336c98c172790bd0b5a1a5c99959db299919359ab58d8d09981070"
NATIVE = "f1da9d8dc594d9faf85a2cc37d78836fdd2aabe97dbc91bc08c64facd50172a3"
RECOVERED = "b5684857859ba898770761048f2f7448a3d7a4fc9b7691891a920ab3eb3d5f85"
H4 = "4b96c455cd3e44186e722dd421671d1957a54acf419fa8a2775fd31d167f038b"
TAB_V6 = "1d39fc646564c619037ca01bf205d43fadd770f663e12943aa44e271131b788e"
TAB_DIFF = "5cb3eb7763254c9acaaca03c16535e732329d53b1325340c86ba1cbd84ae1d7c"


def original_chart(tab, pinned, diff):
    """Verify the original call site in a scratch copy, never edit the running app."""
    current = o.sha(tab)
    if current == pinned:
        return dict(chart=current, original=pinned)
    if current != TAB_V6:
        raise ValueError("Unexpected local chart revision")
    chunk, = (part for part in diff.read_bytes().split(b"\n--- a/")
              if part.splitlines()[0].endswith(b"/ChartTabState.swift"))
    patch = b"--- a/"+chunk+b"\n"
    if sha256(patch).hexdigest() != TAB_DIFF:
        raise ValueError("Unexpected V6 chart delta")
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp)/tab.name
        copy.write_bytes(tab.read_bytes())
        subprocess.run(["/usr/bin/patch", "-f", "-R", "-s", "-F", "0", tab.name],
                       cwd=tmp, input=patch, check=True)
        if o.sha(copy) != pinned or o.sha(tab) != current:
            raise ValueError("Chart provenance changed")
    return dict(chart=current, original=pinned, delta=TAB_DIFF)


def path(name):
    return p.ROOT/f"exp-spike-{name}-okx26-20261220-v1"/f"okx26-{name}.json.gz"


def previous_observer(code):
    """Undo only the two changes that introduced the boundary observer argument."""
    for new, old in (
        ("minimum, *, observer=observe):", "minimum):"),
        ("output, digest = observer(exe,", "output, digest = observe(exe,"),
    ):
        if code.count(new) != 1:
            raise ValueError("Unexpected observer signature or invocation")
        code = code.replace(new, old)
    return sha256(code.encode()).hexdigest()


def accounts(ledger, entry):
    """Union on window-qualified native IDs, before any net or win lookup."""
    before = {k for k, v in ledger["calendar"].items() if "4/8@2x7" in v["funded"]}
    after = {v["event"] for v in entry["chronological"]["orders"]}
    assert len(after) == entry["chronological"]["trades"]
    assert after-before == set(entry["delta"]["added"])
    assert before-after == set(entry["delta"]["removed"])
    return {k: ("displaced" if k not in after else "common" if k in before else
                "supplement" if k.startswith(rule.PREFIX) else "restored") for k in sorted(before | after)}


def route(n, key, receipt, feeds):
    """Standing calendar Weekly reads M15. Appended weekly plans use the union."""
    short = key.removeprefix(rule.PREFIX).removeprefix("D1Watch/").removeprefix("Seat/")
    symbol, _, _, side = receipt["contract"][:4]
    at = receipt["signal"]
    if short.startswith("H4Struct/"):
        group, event = ref.H4, short.split("/", 1)[1]
    else:
        group, event = check.branch(short)
    standing = key.startswith("Weekly/")
    clocks = ("reference",) if standing else ("reference", "rows") if group == ref.WEEK else ("rows",)
    candidates = [(group, clock, batch, row)
                  for batch in feeds[group]["batches"]
                  if batch["period"] == n and batch["start"] < at < batch["expires"]
                  for clock in clocks for row in batch[clock]
                  if row["event"] == event and row["t"] == at]
    if not candidates or len({c[1] for c in candidates}) != len(candidates):
        raise ValueError(f"Source count {len(candidates)} for {group} and {key}")
    task = min(candidates, key=lambda v: clocks.index(v[1]))
    _, _, batch, expected = task
    assert expected["symbol"] == symbol and expected["side"] == side and symbol not in batch["missing"]
    return task


def ratio(fw, offer):
    """Reread 289 local and BTC M5 closes only through the confirmation."""
    at, symbol, step = offer["signal"], offer["symbol"], o.FIVE
    first = at-rule.COUNT*step
    prices = []
    for s in (symbol, ref.BTC):
        with fw.connect(o.RUNTIME, s) as db:
            rows = fw._read(db, s, "5m", step, first, at)
        assert len(rows) == rule.COUNT and rows[-1][0]+step == at
        prices.append(np.array([v[4] for v in rows]))
    result, _ = rule.signal(np.arange(first+step, at+step, step), *prices, at, offer["side"])
    if not result["supplement"] or dict(result, symbol=symbol) != offer:
        raise ValueError("Ratio witness differs at confirmation")
    return result["digest"]


def validate(item, task, receipt, minimum):
    group, clock, batch, expected = task
    row, at = item["row"], receipt["signal"]
    assert (item["branch"], item["clock"]) == (group, clock)
    assert row == ref.h.four.trim(expected) and item["expires"] == expected["expires"]
    assert row["t"] == at and row["symbol"] == receipt["contract"][0]
    assert item["levels"] == expected["levels"] and item["price"] == expected["entry"]
    assert ref.radar.levels(row, item["price"], minimum) == item["levels"]
    assert len(item["digests"]) == 2 and all(len(v) == 64 for v in item["digests"])
    check.compare(item, receipt)


def rebuild(fw, exe, task, minimum, observe=check.observe):
    group, clock, batch, expected = task
    symbol, at = expected["symbol"], expected["t"]
    logs, digests = [], []
    if group == check.FIVE and at == batch["start"]+o.FIVE and batch.get("monday"):
        observe = boundary.observe
    for end in (at-o.FIVE, at):
        obs, digest = observe(exe, fw, group, batch, symbol, end)
        ref.check_history(obs, batch, group, symbol, end)
        logs.append(obs)
        digests.append(digest)
    row = ref.ref.first_publication(*logs, expected["event"], clock, at)
    assert row == ref.h.four.trim(expected)
    assert ref.radar.reason(dict(row, expires=expected["expires"]), minimum) is None
    with fw.connect(o.RUNTIME, symbol) as db:
        before, = fw._read(db, symbol, "5m", o.FIVE, at-o.FIVE, at)
        assert before[4] == row["close"]
        after, = fw._read(db, symbol, "5m", o.FIVE, at, at+o.FIVE)
    assert after[0] == at and at+o.FIVE == expected["entry_time"]
    return dict(branch=group, clock=clock, row=row, digests=digests, quote=at+o.FIVE, price=after[4],
                levels=ref.radar.levels(row, after[4], minimum), expires=expected["expires"])

def main(root):
    target = root/"okx26-mac-v6-funded-prefix.json.gz"
    if target.exists():
        raise FileExistsError(target)
    inputs = []

    def read(file, digest):
        if digest not in inputs:
            inputs.append(digest)
        return p.archive(file, digest)

    native = read(path("mac-v6-native-prefix"), NATIVE)
    prior = read(boundary.SOURCE, boundary.SHA)
    recovered = read(path("mac-v6-cross-boundary"), RECOVERED)
    raw = read(path("mac-v6-relative-break"), BREAK)
    identity = read(check.IDENTITY, check.DIGEST)
    assert raw["windows"] == identity["windows"] == prior["windows"] == recovered["windows"]
    assert raw["locked"] == "4/8@2x7" and native["window"] == raw["windows"]["recent"]
    build, fw, paper = o.load_adapter()
    minimum = paper.MIN_STOP_FRACTION
    swift = subprocess.check_output(["swiftc", "--version"], text=True)
    assert all(a["swift_version"] == swift for a in (native, prior, recovered, raw))
    assert all(a["engines"] == ref.radar.ENGINES for a in (native, prior, recovered))
    assert minimum == prior["minimum_stop"] == native["minimum_stop"] and prior["desk"] == native["desk"] == o.DESK
    tab = ref.half.mac.TAB
    chart = original_chart(tab, ref.half.mac.TAB_SHA, tab.parents[2]/"build/V6Review/Spike-V6-local.patch")
    assert prior["sources"][tab.name] == native["sources"][tab.name] == chart["original"]
    origins = check.feeds(read, minimum)
    # Early standing batches retain only V3. Use their registered full H4
    # companion for H4Struct, leaving the standing branch untouched.
    early = read(p.ROOT/"exp-spike-mac-four-structures-okx26-20261219-v1"/"okx26-mac-four-structures.json.gz", H4)
    assert early["native"] == origins[ref.H4]["native"]
    early_full = dict(origins, H4=dict(origins[ref.H4], batches=early["batches"]))
    early_names = {b["period"] for b in early["batches"]}
    files = [__file__, check.__file__, boundary.__file__, rule.__file__, rule.RULE,
             ref.__file__, ref.ref.__file__, ref.radar.__file__, ref.h.__file__, ref.h.four.__file__,
             ref.h.local.__file__, ref.half.mac.__file__, ref.half.mac.half.__file__, ref.hour.__file__,
             ref.two.ret.__file__, ref.two.ret.two.__file__, ref.chart.__file__, ref.ref.five.__file__,
             fw.__file__, ref.radar.BRIDGE, check.five.__file__, check.five.five.__file__, check.five.five.BRIDGE,
             check.context.__file__, check.boxes.__file__, ref.ref.week.first.__file__]
    sources = {f.name: o.sha(f) for f in map(Path, files)}
    version = previous_observer(Path(check.__file__).read_text())
    for src in (prior, native, raw, recovered):
        for k in src["sources"].keys() & sources.keys():
            digest = version if src is prior and k == "mac_v6_cross_prefix.py" else sources[k]
            assert src["sources"][k] == digest, k
    periods, jobs = {}, []
    for n in raw["windows"]:
        ledger = identity["periods"][n]
        roles = accounts(ledger, raw["periods"][n]["all"])
        if n == "recent":
            assert set(native["funded"]) == {k for k, s in roles.items() if s in ("common", "displaced")}
        periods[n] = dict(roles=roles, proof={}, failures={})
        jobs.extend((n, k) for k in roles)
    print(len(jobs), "fixed identities", flush=True)
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder = Path(tmp)

        def compile_one(k):
            if k != check.FIVE:
                return ref.compile_branch(build, folder, k, origins[k])
            meta = origins[k]["native"]
            assert meta["engines"] == ref.radar.ENGINES and meta["desk"] == o.DESK
            return ref.h.native(build, folder/k, check.five.five.source(), meta, False)

        exes = dict(zip(origins, pool.map(compile_one, origins)))
        print("compiled", sorted(exes), flush=True)

        def run(job):
            n, key = job
            added = key.startswith(rule.PREFIX)
            parent = key.removeprefix(rule.PREFIX)
            contract = identity["periods"][n]["broad" if added else "calendar"][parent]
            digest = None
            if added:
                offer = raw["invitations"][n]["evidence"][parent]
                assert offer["signal"] == contract["signal"] and offer["symbol"] == contract["contract"][0]
                assert offer["side"] == contract["contract"][3]
                digest = ratio(fw, offer)
            feeds = early_full if "/H4Struct/" in key and n in early_names else origins
            task = route(n, key, contract, feeds)
            group, clock, batch, expected = task
            old = native["proof"].get(key) if n == "recent" else None
            source = "native"
            if not old:
                alias = parent.removeprefix("D1Watch/").removeprefix("Seat/")
                for source, archive in (("cross", prior), ("boundary", recovered)):
                    archived = archive["periods"][n]["proof"].get(alias)
                    if archived and (archived["branch"], archived["clock"]) == (group, clock):
                        old = archived
                        break
            if not old:
                source = "rebuilt"
                old = rebuild(fw, exes[group], task, minimum)
            validate(old, task, contract, minimum)
            if group == ref.WEEK and not key.startswith("Weekly/"):
                picked, _ = check.weekly_choice(batch, expected, contract["signal"])
                assert picked == clock
            return dict(old, source=source, ratio_digest=digest)

        def capture(job):
            try:
                return run(job), None
            except (AssertionError, ValueError, IndexError, KeyError, subprocess.CalledProcessError) as err:
                frame = traceback.extract_tb(err.__traceback__)[-1]
                return None, dict(error=type(err).__name__, detail=str(err), line=frame.lineno,
                                  file=Path(frame.filename).name)

        for i, ((n, key), (record, failure)) in enumerate(zip(jobs, pool.map(capture, jobs)), 1):
            if failure:
                periods[n]["failures"][key] = failure
            else:
                periods[n]["proof"][key] = record
            if i % 50 == 0 or i == len(jobs):
                print(i, "checked", sum(len(v["failures"]) for v in periods.values()), "exceptions", flush=True)
    for entry in periods.values():
        assert entry["proof"].keys() | entry["failures"].keys() == entry["roles"].keys()
        entry["counts"] = dict(Counter(v["source"] for v in entry["proof"].values()))
    result = dict(inputs=inputs, sources=sources, chart=chart, original_observer=version,
                  engines=ref.radar.ENGINES, desk=o.DESK,
                  swift_version=swift, minimum_stop=minimum, windows=raw["windows"], periods=periods)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
