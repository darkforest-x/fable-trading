"""Audit all pre-rotation calendar signals, without placing or replaying orders.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_v6_calendar_prefix <directory>
Verify the selected native clock, then the target and stop at the delayed quote.
Neither ranking nor funding is used to choose the IDs to check.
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

from . import mac_v6_chart as chart
from . import mac_v6_funded_prefix as prior

check, ref, p, o = prior.check, prior.ref, prior.p, prior.o
FUNDED = "da74670f62b6a3f02ec528dc7bb1feab8016ed6faac3def75cb2f8d30c2704d9"
RESOURCE = "bc23bdd8e8beac351c592da4145b836318b39d5d1ed4c67aefafb842d5437ff2"
LOCKED = "4/8@2x7"


def projection(calendar, window):
    """Reconstruct the ordered chart resource from identity records, retaining ties."""
    items = []
    for k, r in sorted(calendar.items(), key=lambda t: (t[1]["contract"][1], t[0])):
        if not r["ranked"]:
            continue
        symbol, quote, _, side, price = r["contract"][:5]
        assert window[0] <= r["signal"] < quote == r["signal"]+o.FIVE < window[1]
        assert quote % 1000 == 0 and side in (-1, 1)
        items.append(dict(symbol=symbol, model=r["model"], long=side == 1,
                          time=quote//1000, price=price, funded=LOCKED in r["funded"]))
    return dict(start=window[0]//1000, end=window[1]//1000, orders=items)


def resource(calendar, window, tab):
    expected = projection(calendar, window)
    assert chart.project() == expected
    raw = (json.dumps(expected, separators=(",", ":"), allow_nan=False)+"\n").encode()
    assert sha256(raw).hexdigest() == RESOURCE
    for file in (tab.parents[1]/"Core/MacV6Quotes.json",
                 tab.parents[2]/"build/Release/SPIKE.app/Contents/Resources/MacV6Quotes.json"):
        assert file.read_bytes() == raw
    return dict(sha256=RESOURCE, size=len(raw), quotes=len(expected["orders"]),
                funded=sum(row["funded"] for row in expected["orders"]))


def resolve(n, key, receipt, task, minimum, proof, rebuild):
    """Reused evidence is never rescued by rebuilding if it fails reconciliation."""
    group, clock, batch, row = task
    item = proof.get(key)
    source = "cached" if item else "rebuilt"
    if not item:
        item = rebuild()
    prior.validate(item, task, receipt, minimum)
    if group == ref.WEEK and not key.startswith("Weekly/"):
        chosen, _ = check.weekly_choice(batch, row, receipt["signal"])
        assert chosen == clock
    assert batch["period"] == n and batch["start"] < receipt["signal"] < batch["expires"]
    assert item["row"]["arm"] in ("V3", "V4.2", "V4.2-both")
    at_signal = ref.radar.levels(item["row"], item["row"]["close"], minimum)
    assert len(at_signal) == len(item["levels"]) == 3
    changed = [i for i, (a, b) in enumerate(zip(at_signal, item["levels"])) if a != b]
    return dict(branch=group, clock=clock, source=source, row=item["row"], digests=item["digests"],
                price=item["price"], quote=item["quote"], expires=item["expires"], levels=item["levels"],
                at_signal=at_signal, changed=changed, ranked=receipt["ranked"], payer=receipt["payer"],
                funded=LOCKED in receipt["funded"])


def overlap(left, right):
    """Expose origin, timing and geometry drift without equating rolling-window expiry."""
    keys = sorted(left.keys() & right.keys())
    fields = ("branch", "clock", "quote", "price", "levels", "expires", "funded", "ranked")
    changes = {f: [k for k in keys if left[k][f] != right[k][f]] for f in fields}
    for f in ("arm", "t", "model", "score", "msb", "origin", "close", "reference"):
        changes[f] = [k for k in keys if left[k]["row"].get(f) != right[k]["row"].get(f)]
    return dict(count=len(keys), changes=changes)


def main(root):
    target = root/"okx26-mac-v6-calendar-prefix.json.gz"
    if target.exists():
        raise FileExistsError(target)
    inputs = []

    def read(path, digest):
        if digest not in inputs:
            inputs.append(digest)
        return p.archive(path, digest)

    identity = read(check.IDENTITY, check.DIGEST)
    native = read(prior.path("mac-v6-native-prefix"), prior.NATIVE)
    funded = read(prior.path("mac-v6-funded-prefix"), FUNDED)
    assert identity["windows"] == funded["windows"] and native["window"] == identity["windows"]["recent"]
    jobs = [(n, k) for n, value in identity["periods"].items() for k in value["calendar"]]
    assert len(jobs) == len(set(jobs)) and all(not v["failures"] for v in funded["periods"].values())
    assert not native["failures"]
    build, fw, paper = o.load_adapter()
    minimum = paper.MIN_STOP_FRACTION
    assert minimum == native["minimum_stop"] == funded["minimum_stop"]
    assert funded["engines"] == native["engines"] == ref.radar.ENGINES
    assert funded["desk"] == native["desk"] == o.DESK
    assert native["swift_version"] == funded["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    tab = ref.half.mac.TAB
    chart_check = prior.original_chart(tab, ref.half.mac.TAB_SHA, tab.parents[2]/"build/V6Review/Spike-V6-local.patch")
    assert chart_check == funded["chart"]
    quotes = resource(identity["periods"]["recent"]["calendar"], native["window"], tab)
    inputs.extend(d for d in chart.INPUTS.values() if d not in inputs)
    sources = dict(funded["sources"])
    for f in map(Path, (__file__, chart.__file__, prior.__file__, check.__file__, prior.boundary.__file__,
                       ref.__file__, ref.ref.__file__, ref.radar.__file__, ref.h.__file__, ref.h.four.__file__,
                       ref.h.local.__file__, ref.half.mac.__file__, ref.half.mac.half.__file__, ref.hour.__file__,
                       ref.two.ret.__file__, ref.two.ret.two.__file__, ref.chart.__file__, ref.ref.five.__file__,
                       fw.__file__, ref.radar.BRIDGE, check.five.__file__, check.five.five.__file__, check.five.five.BRIDGE,
                       check.context.__file__, check.boxes.__file__, ref.ref.week.first.__file__)):
        assert sources.setdefault(f.name, o.sha(f)) == o.sha(f), f
    origins = check.feeds(read, minimum)
    earlier = read(p.ROOT/"exp-spike-mac-four-structures-okx26-20261219-v1"/"okx26-mac-four-structures.json.gz", prior.H4)
    assert earlier["native"] == origins[ref.H4]["native"]
    early = dict(origins, H4=dict(origins[ref.H4], batches=earlier["batches"]))
    early_names = {v["period"] for v in earlier["batches"]}
    cache, periods = {}, {}
    for n, group in identity["periods"].items():
        calendar = group["calendar"]
        known = {k: v for k, v in funded["periods"][n]["proof"].items() if k in calendar}
        if n == "recent":
            assert native["proof"].keys() == {k for k, t in calendar.items() if t["ranked"]}
            for k in known.keys() & native["proof"].keys():
                assert all(known[k][f] == native["proof"][k][f] for f in ("branch", "clock", "row", "digests", "levels"))
            known.update(native["proof"])
        cache[n] = known
        periods[n] = dict(proof={}, failures={}, candidates=len(calendar))
    print(len(jobs), "pre-rotation plans,", sum(map(len, cache.values())), "cached", flush=True)
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder = Path(tmp)

        def compile_one(group):
            if group != check.FIVE:
                return ref.compile_branch(build, folder, group, origins[group])
            meta = origins[group]["native"]
            assert meta["engines"] == ref.radar.ENGINES and meta["desk"] == o.DESK
            return ref.h.native(build, folder/group, check.five.five.source(), meta, False)

        exes = dict(zip(origins, pool.map(compile_one, origins)))
        print("compiled", sorted(exes), flush=True)

        def capture(job):
            n, key = job
            receipt = identity["periods"][n]["calendar"][key]
            try:
                feeds = early if "/H4Struct/" in key and n in early_names else origins
                task = prior.route(n, key, receipt, feeds)
                return resolve(n, key, receipt, task, minimum, cache[n],
                               lambda: prior.rebuild(fw, exes[task[0]], task, minimum)), None
            except (AssertionError, ValueError, IndexError, KeyError, subprocess.CalledProcessError) as err:
                frame = traceback.extract_tb(err.__traceback__)[-1]
                return None, dict(error=type(err).__name__, detail=str(err), line=frame.lineno,
                                  file=Path(frame.filename).name, cached=key in cache[n])

        for i, ((n, key), (item, failure)) in enumerate(zip(jobs, pool.map(capture, jobs)), 1):
            if failure is not None:
                periods[n]["failures"][key] = failure
            else:
                periods[n]["proof"][key] = item
            if i % 100 == 0 or i == len(jobs):
                print(i, "checked", sum(len(v["failures"]) for v in periods.values()), "exceptions", flush=True)
    for n, period in periods.items():
        ok, failed = period["proof"], period["failures"]
        assert not ok.keys() & failed.keys()
        assert ok.keys() | failed.keys() == identity["periods"][n]["calendar"].keys()
        period["counts"] = dict(Counter(v["source"] for v in ok.values()))
        period["changed"] = dict(Counter(v["row"]["model"] for v in ok.values() if v["changed"]))
    shared = overlap(periods["primary"]["proof"], periods["recent"]["proof"])
    result = dict(inputs=inputs, sources=sources, chart=chart_check, resource=quotes,
                  engines=ref.radar.ENGINES, desk=o.DESK, minimum_stop=minimum,
                  swift_version=native["swift_version"], windows=identity["windows"],
                  locked=LOCKED, overlap=shared, periods=periods)
    with target.open("xb") as stream:
        stream.write(prior.m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
