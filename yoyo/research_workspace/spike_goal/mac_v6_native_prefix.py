"""Physically rebuild each of the 410 recent calendar candidates on its native clock.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_v6_native_prefix <directory>
Freeze event IDs, clock attribution and decision times before consulting funding
or performance. Only compare the chosen source, not completeness of the search.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import chart_demand as chart
from . import early_history as h
from . import mac_add_half as half
from . import mac_hour_pool as hour
from . import mac_relay_prefix as ref
from . import mac_two_pool as two
from . import mac_v6_virtual_ceiling as cap

p, o, radar, m = ref.p, ref.o, ref.radar, cap.m
BTC = ref.BTC
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_native_prefix"
H4, LOCAL, WEEK = "H4", "local15", "Weekly"


def route(event, picks):
    """Standing Weekly orders use the original M15 chart, not the later weekly union."""
    key = event.removeprefix("D1Watch/").removeprefix("Seat/")
    group, signal = key.split("/", 1)
    if group in ("V3", "V4.2-both"):
        return (H4 if group == "V3" else LOCAL), key, "rows"
    if group == WEEK:
        clock = 0 if event.startswith("Weekly/") else picks[signal]
        assert clock in (0, 1)
        return WEEK, signal, ("reference", "rows")[clock]
    assert group in ("H4Struct", "M30", "H2", "H1", "Mac15")
    return H4 if group == "H4Struct" else group, signal, "rows"


def sources(read):
    """Recover the registered bridges and the original ex-BTC and BTC M15 rows."""
    feeds = {
        H4: read(p.ROOT/"exp-spike-four-retest-okx26-20261219-v1"/"okx26-four-retest.json.gz", h.fc.FEED),
        LOCAL: read(p.ROOT/"exp-spike-local-quarter-okx26-20261219-v1"/"okx26-local-quarter.json.gz", h.LOCAL),
        "M30": read(half.BASE/"okx26-chart-mac-half.json.gz", half.FEED),
        "H1": read(hour.x.wide.BASE/"okx26-recent.json.gz", hour.x.uc.FEED),
        "H2": read(two.BASE/"okx26-mac-two-retest.json.gz", two.SOURCE),
        WEEK: read(ref.FIVE, ref.week.first.SIGNALS),
    }
    mac = chart.merge(read(chart.cf.BASE/"okx26-chart-monday.json.gz", chart.cm.FEED),
                      read(chart.mk.BASE/"okx26-chart-btc.json.gz", chart.bc.FEED))
    feeds["Mac15"] = dict(mac, native=read(half.early.FOLDER/"okx26-early-single.json.gz",
                                           half.early.FEED)["native"])
    aux = {b["feed_sha"]: b["rows"] for b in mac["batches"] if not b.get("monday")}
    picks = read(ref.week.BASE, ref.week.PRIOR)["periods"]["recent"]["picks"]
    for batch in feeds[WEEK]["batches"]:
        batch["reference"] = aux[batch["feed_sha"]]
    return feeds, picks


def compile_branch(build, folder, branch, feed):
    meta = feed["sources" if branch == "H1" else "native"]
    assert meta["engines"] == radar.ENGINES and meta["desk"] == o.DESK
    body = {LOCAL: lambda: h.local.source("m15"), H4: h.four.source, WEEK: ref.five.source,
            "Mac15": chart.source, "H1": radar.BRIDGE.read_text, "M30": half.mac.source,
            "H2": two.ret.source}[branch]()
    return h.native(build, folder/branch, body, meta, branch in (H4, "H2", "H1"))


def jobs(quotes, labels, feeds, picks):
    """Resolve one source observation per ID from identity and current time, not its PnL."""
    for key, quote in quotes.items():
        branch, signal, clock = route(key, picks)
        label = labels[key]
        at = label["signal"]
        assert quote["symbol"] == label["symbol"]
        matches = [(b, r) for b in feeds[branch]["batches"] if b["period"] == "recent"
                   for r in b[clock] if r["event"] == signal and r["t"] == at]
        (batch, expected), = matches
        assert expected["score"] == quote["score"] and expected["side"] == label["side"]
        assert expected["symbol"] == quote["symbol"] and expected["symbol"] not in batch["missing"]
        assert at % o.FIVE == 0 and batch["start"] < at < batch["expires"]
        yield key, branch, clock, batch, expected


def observe(exe, fw, branch, batch, symbol, end):
    """Build only completed candles for this instrument and BTC, with a hard database cutoff."""
    if branch == WEEK:
        packet = ref.weekly_packet(fw, symbol, batch, end)
    else:
        names = list(dict.fromkeys((BTC, symbol)))
        blob, expires, count = radar.payload(fw, names, batch, end)
        assert expires == batch["expires"] and count == len(names)
        packet = json.loads(h.mon.strip_prices(blob) if batch.get("monday") else blob)
        for row in packet["book"].values():
            for field, step in (("q", 900), ("h", 3600), ("f", 14400)):
                ref.closed(row[field], step, end//1000)
            if branch == "M30":
                row["bars"] = half.mac.half.bars(row["q"])
                ref.closed(row["bars"], 1800, end//1000)
            if branch == "H2":
                two.ret.two.validate(row, end)
                ref.closed(row["bars"], 7200, end//1000)
    assert packet["cut"]*1000 == end
    flags = ["--monday"] if batch.get("monday") else []
    if branch == "H1":
        assert not flags and symbol != BTC
        flags = ["--compare", "--traps", "--depth", "--quarters"]
    blob = json.dumps(packet, allow_nan=False, separators=(",", ":")).encode()
    run = subprocess.run([exe, *flags], input=blob, capture_output=True, check=True)
    out = json.loads(run.stdout)
    if branch == "H1":
        out["rows"] = hour.quarter.merge(out["expanded"], out["early"])
    if branch in (H4, "H2"):
        out["rows"] += out["early"]
    names = ("reference", "rows") if branch == WEEK else ("rows",)
    return {k: [r for r in out[k] if r["symbol"] == symbol] for k in names}, hashlib.sha256(blob).hexdigest()


def check_history(output, batch, branch, symbol, end):
    """Require all published rows through the cutoff, including plans never traded."""
    def order(r):
        return r["t"], r["event"]
    for clock, rows in output.items():
        expected = [h.four.trim(r) for r in batch[clock] if r["symbol"] == symbol and r["t"] <= end
                    and (branch != WEEK or r["arm"] == "V3")]
        if sorted(rows, key=order) != sorted(expected, key=order):
            raise ValueError((branch, symbol, clock, end, len(rows), len(expected), "publication mismatch"))


def check_signal(job, exe, fw, minimum):
    key, branch, clock, batch, expected = job
    symbol, at = expected["symbol"], expected["t"]
    output, hashes = [], []
    for end in (at-o.FIVE, at):
        obs, digest = observe(exe, fw, branch, batch, symbol, end)
        check_history(obs, batch, branch, symbol, end)
        output.append(obs)
        hashes.append(digest)
    row = ref.first_publication(*output, expected["event"], clock, at)
    assert row == h.four.trim(expected) and radar.reason(dict(row, expires=expected["expires"]), minimum) is None
    # Access the quote only after both independent prefix observations are complete.
    with fw.connect(o.RUNTIME, symbol) as db:
        before, after = fw._read(db, symbol, "5m", o.FIVE, at-o.FIVE, at+o.FIVE)
    assert before[4] == row["close"] and after[0] == at and after[4] == expected["entry"]
    levels = radar.levels(row, after[4], minimum)
    assert levels and levels == expected["levels"] and at+o.FIVE == expected["entry_time"]
    return dict(branch=branch, clock=clock, row=row, digests=hashes, quote=at+o.FIVE, price=after[4],
                levels=levels, at_signal=radar.levels(row, row["close"], minimum), expires=expected["expires"])


def check_days(workers, folder, build, fw, read, proof):
    daily = read(ref.watch.SOURCE, ref.watch.native.DIGEST)
    history = read(ref.weeks.SOURCE, ref.weeks.SHA)
    plans = history["periods"]["recent"]
    relevant = {k: plans["proof"][k.removeprefix(ref.watch.PREFIX)]
                for k in proof if k.startswith(ref.watch.PREFIX)}
    assert relevant.keys() <= set(plans["added"])
    days = sorted({(v["symbol"], v["day"]) for v in relevant.values()})
    exe = ref.compile_observer(build, folder/"daily", ref.watch.source(), history["daily"]["bridge"],
                               daily["native"])

    def check(pair):
        return ref.verify_day(exe, fw, *pair, daily, history["daily"]["watch"])

    packets = dict(zip(days, workers.map(check, days)))
    for key, plan in relevant.items():
        row = proof[key]["row"]
        sym = row["symbol"]
        lookup = ref.watch.calendar({sym: packets[sym, plan["day"]]["observed"]})
        raw = key.removeprefix(ref.watch.PREFIX)
        ticket = dict(row, event=raw, time=proof[key]["quote"], draw=0, i=1)
        assert ref.watch.qualify([ticket], lookup, [row["t"]]) == {raw: plan}
    return dict(plans=relevant, observations=[dict(v, symbol=s, day=t) for (s, t), v in packets.items()])


def reconcile(folder):
    """Compare original native execution terms only after signal verification, with no new fills."""
    data = json.loads((folder/"verified.json").read_bytes())
    _, start = m.policy.weeks.watch.prior.baseline()
    raw, _, broad, market, grid = start("recent")
    day = m.p.archive(ref.weeks.SOURCE, ref.weeks.SHA)["periods"]["recent"]
    book = m.policy.weeks.recover(raw, broad, day["added"])
    tickets = {t["event"]: t for t in book["tickets"] if not t["draw"]}
    for k, item in data.items():
        t, row = tickets[k], item["row"]
        assert all(row[f] == t[f] for f in ("model", "score", "symbol", "side"))
        assert grid[t["i"]-1] == row["t"] and row["close"] == market[t["symbol"]][0][t["i"]-1]
        assert item["quote"] == t["time"] == grid[t["i"]] and item["price"] == t["price"]
        assert grid[t["end_i"]] == item["expires"]
        digits = 10 if t["symbol"] == "PEPE-USDT-SWAP" else 7
        assert [t["stop"], *t["targets"]] == [round(x*t["price"]/t["price"], digits) for x in item["levels"]]
    print("Reconciled", len(data), "native contract terms", flush=True)


def main(root):
    out = root/"okx26-mac-v6-native-prefix.json.gz"
    if out.exists():
        raise FileExistsError(out)
    inputs = []

    def read(path, digest):
        inputs.append(digest)
        return p.archive(path, digest)

    build, fw, paper = o.load_adapter()
    assert o.sha(half.mac.TAB) == half.mac.TAB_SHA
    feeds, picks = sources(read)
    calendar = read(cap.REFERENCE, cap.DIGEST)
    timeline = calendar["periods"]["recent"]["all"]
    quotes = {t["event"]: t for t in timeline["events"] if t["kind"]}
    labels = read(m.frozen.extra.frozen.SOURCE, m.frozen.extra.frozen.SHA)["periods"]["recent"]["proof"]
    assert len(quotes) == 410 and len(labels) == 427
    tasks = list(jobs(quotes, labels, feeds, picks))
    proof, failures = {}, {}
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as workers:
        folder = Path(tmp)

        def compile_one(k):
            assert feeds[k]["minimum_stop"] == paper.MIN_STOP_FRACTION
            return compile_branch(build, folder, k, feeds[k])

        exes = dict(zip(feeds, workers.map(compile_one, feeds)))
        print("Native bridges verified", sorted(exes), flush=True)

        def run(job):
            try:
                return check_signal(job, exes[job[1]], fw, paper.MIN_STOP_FRACTION), None
            except (AssertionError, ValueError) as error:
                import traceback
                frame = traceback.extract_tb(error.__traceback__)[-1]
                return None, dict(error=type(error).__name__, detail=str(error), line=frame.lineno,
                                  file=Path(frame.filename).name, branch=job[1])

        for i, (job, (observed, failure)) in enumerate(zip(tasks, workers.map(run, tasks)), 1):
            if failure:
                failures[job[0]] = failure
            else:
                proof[job[0]] = observed
            if i % 50 == 0 or i == len(tasks):
                print(i, "checked", len(failures), "exceptions", flush=True)
        days = check_days(workers, folder, build, fw, read, proof)
        (folder/"verified.json").write_text(json.dumps(proof, allow_nan=False))
        subprocess.run([Path.home()/".local/bin/nautilus-python", "-m", MODULE, "--reconcile", folder], check=True)
    seat = read(m.SOURCE, m.SHA)["periods"]["recent"]["accounts"]["all"]["2"]["accepted"]
    funded = [r["event"] for r in seat]
    scan = read(cap.cover.verify.FILE, cap.cover.verify.DIGEST)
    assert len(funded) == 122 and set(funded) <= quotes.keys()
    assert all([r["event"] for r in rows] == funded for rows in scan["receipts"]["recent"].values())
    assert proof.keys() | failures.keys() == quotes.keys() and not proof.keys() & failures.keys()
    files = [__file__, ref.__file__, radar.__file__, h.__file__, h.four.__file__, h.local.__file__,
             half.mac.__file__, half.mac.half.__file__, hour.__file__, two.ret.__file__, two.ret.two.__file__,
             chart.__file__, ref.watch.__file__, ref.five.__file__, fw.__file__, half.mac.TAB, radar.BRIDGE]
    result = dict(engines=radar.ENGINES, desk=o.DESK, minimum_stop=paper.MIN_STOP_FRACTION,
                  inputs=inputs, sources={f.name: o.sha(f) for f in map(Path, files)},
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True),
                  window=calendar["windows"]["recent"], proof=proof, failures=failures, daily=days, funded=funded,
                  counts=dict(Counter(v["branch"] for v in proof.values())))
    print(result["counts"], "daily", len(days["plans"]), "paid", len(set(funded) & proof.keys()), flush=True)
    with out.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--reconcile"]:
        reconcile(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))
