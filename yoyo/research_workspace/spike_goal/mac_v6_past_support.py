"""Test strictly past clock support without selecting by future match availability.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_past_support <directory>
Decision uses same-contract M5 closes through the delayed quote. Historical
controls inherit only that decision. Full clocks are used in a separate audit.
"""
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_match_coverage as coverage
from . import mac_v6_settlement_move as shared
from . import mac_v6_week_carry as weeks

m, h, panel = coverage.m, coverage.h, coverage.panel
RULE = m.RULE.with_name("MacPastSupport.swift")
SOURCE = m.p.ROOT/"exp-spike-mac-v6-match-coverage-okx26-20261220-v1"/"okx26-mac-v6-match-coverage.json.gz"
SHA = "265da59457bc25e8f643f07c4fd5964d36e58efec454317b48566e769d8522cb"
LOOKBACK, WARM = 8640, 289


def build(folder):
    exe = folder/"support"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def prior_matches(clock, i, span):
    """Local indices after 288 trailing returns. Require earlier horizon to end before i."""
    if i < WARM or len(clock) != i+1 or span <= 0 or clock[i, 2] < 0:
        raise ValueError("Require a complete, end-clipped clock and positive weekly horizon")
    start = max(WARM, i-LOOKBACK)
    past = np.flatnonzero((clock[start:i] == clock[i]).all(axis=1))+start
    return past[past+span < i].tolist()


def probe(times, prices, clock, i):
    """Recompute the 288-log-return RV buckets on a prefix, never a settlement or PnL."""
    if len(times) != len(prices) or len(prices) != len(clock) or i+1 != len(times):
        raise ValueError("Price and time prefixes must end at the quote")
    if i < WARM:
        raise ValueError("Unwarmed quote")
    stamp = int(times[i])
    expiry = weeks.week_window(int(times[i-1]))["expires"]
    span, remainder = divmod(expiry-stamp, m.o.FIVE)
    assert not remainder and span > 0
    start = max(WARM, i-LOOKBACK)
    first = start-288
    clipped = m.c.clock(times[first:], prices[first:])
    assert np.array_equal(clipped[288:], clock[start:])
    earlier = prior_matches(clock, i, span)
    options = np.flatnonzero((clipped[288:-1] == clipped[-1]).all(axis=1))+start
    assert earlier == [int(j) for j in options if int(times[j])+expiry-stamp < stamp]
    message = dict(quote=stamp, expiry=expiry, candidates=[int(times[j]) for j in options])
    return dict(i=i, clock=clock[-1].tolist(), time=stamp, span=span, expiry=expiry,
                count=len(earlier), last=earlier[-2:], cold=i-WARM < LOOKBACK,
                keep=len(earlier) >= 2), message


class Pool:
    """Capture the original full-clock option set. Do not draw any new controls."""

    def choice(self, options, size, replace):
        assert size == min(2, len(options)) and not replace
        self.options = options.tolist()
        return options[:size]


def diagnose(clock, i, span, decision, original):
    """Retrospective attribution only, after the independent historical decision is fixed."""
    pool = Pool()
    m.c.random_clocks(i, span, clock, pool)
    past = [j for j in pool.options if j < i]
    future = [j for j in pool.options if j > i]
    assert len(past)+len(future) == len(pool.options)
    assert span <= decision["span"] and decision["i"] == i and decision["count"] <= len(past)
    assert decision["count"] == len(past) or span < decision["span"]
    assert len(original) in (0, 2) and bool(original) == (len(pool.options) >= 2)
    assert all(j in pool.options for j in original)
    assert not decision["keep"] or len(original) == 2
    reason = ("supported" if decision["keep"] else "clipped" if len(past) >= 2
              else "later_needed" if original else "missing")
    return dict(past=len(past), later=len(future), nominal=decision["span"], observed=span,
                reason=reason, actual=original, scarce=pool.options if len(pool.options) < 2 else [])


def observe(queries, market, grid, exe):
    """Source selections and Swift verification finish before accessing the recorded draws."""
    rows = {k: {field: r[field] for field in ("symbol", "i", "time")} for k, r in queries.items()}
    inputs, offsets, clocks = {}, {}, {}
    for symbol in sorted({v["symbol"] for v in rows.values()}):
        prices = market[symbol][0]
        first = offsets[symbol] = int(np.flatnonzero(np.isfinite(prices))[0])
        assert np.isfinite(prices[first:]).all() and min(prices[first:]) > 0
        inputs[symbol] = grid[first:], prices[first:]
        clocks[symbol] = m.c.clock(*inputs[symbol])
    decisions, messages = {}, []
    for k in sorted(rows, key=lambda x: (rows[x]["time"], x)):
        s = rows[k]["symbol"]
        times, values = inputs[s]
        i = rows[k]["i"]-offsets[s]
        assert times[i] == rows[k]["time"]
        decision, message = probe(times[:i+1], values[:i+1], clocks[s][:i+1], i)
        decisions[k] = dict(decision, symbol=s, offset=offsets[s])
        messages.append(message)
    expected = [q["count"] for q in decisions.values()]
    for size in (len(messages)//2, len(messages)):
        payload = json.dumps(messages[:size], allow_nan=False).encode()
        assert json.loads(subprocess.check_output([exe], input=payload)) == expected[:size]
    audit = {}
    for k, d in decisions.items():
        v = queries[k]
        assert v["expiry"] == min(d["expiry"], grid[-1])
        original = [(x-d["time"])//m.o.FIVE+d["i"] for x in v["controls"]]
        audit[k] = diagnose(clocks[d["symbol"]], d["i"], (v["expiry"]-v["time"])//m.o.FIVE, d, original)
    return decisions, audit


def prepare(folder, n, book, market, grid, cache, records, exe):
    assert m.ranges((None, None, None, market, grid), folder, n) == cache["stress_bars"][n]
    assert np.all(np.diff(grid) == m.o.FIVE)
    clocks = cache["selection"][n]["clocks"]
    assert records.keys() == clocks["all"]["proof"].keys()
    # Project only fields available at the quote, passing controls separately in the audit.
    decisions, audit = observe(records, market, grid, exe)
    enabled = {k for k, q in decisions.items() if q["keep"]}
    payers = set(clocks["all"]["paid"])
    assert payers == {k for k, v in records.items() if v["payer"]}
    selected = m.rule.source.pc.subset(book, set(records))
    groups = dict(m.chain.cc.groups(selected["tickets"]))
    h.prior.early.paired(groups)
    kept = {l: [t for t in group if t["event"] in enabled] for l, group in groups.items()}
    h.prior.early.paired(kept)
    assert kept["all"] == kept["matched"]
    alternatives = {m.chain.cap.key(t): t for t in selected["alternative"]}
    packed, arrays = {}, dict(grid=grid)
    for label, items in kept.items():
        assert len(items) == len(enabled)
        adverse = m.chain.cap.downside(items, alternatives)
        assert len(adverse) == len(items) and all(a is b for a, b in zip(items, adverse))
        rows, arrays[label] = m.src.pack_rows(items, payers, market, grid)
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[j["j"] for j in t["legs"]]) for t in items}
        packed[label] = dict(rows=rows, legs=legs, original=len(groups[label]), payers=len(enabled & payers))
    (folder/f"{n}.gz").write_bytes(m.c.pack(packed))
    np.savez(folder/f"{n}.npz", **arrays)
    return dict(proof=decisions, audit=audit, allowed=len(records), kept=len(enabled),
                eligible=len(enabled & payers), reasons=dict(Counter(v["reason"] for v in audit.values())))


def main(root):
    target = root/"okx26-mac-v6-past-support.json.gz"
    if target.exists():
        raise FileExistsError(target)
    coverage_log = m.p.archive(SOURCE, SHA)
    cache = m.p.archive(panel.SOURCE, panel.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == cache[k] == coverage_log[k] for k in ("risk", "costs", "versions"))
    assert cache["windows"] == coverage_log["windows"] and tuple(cache["keys"]) == shared.cover.KEYS
    assert cache["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(cache["sources"])
    for p in map(Path, (__file__, RULE, m.__file__, m.c.__file__, m.RULE, m.src.__file__, shared.__file__,
                        h.__file__, h.prior.source.__file__, weeks.__file__, weeks.core.shared.cloud.pace.__file__,
                        coverage.__file__, panel.__file__, shared.week.__file__, shared.week.prior.__file__)):
        assert sources.setdefault(p.name, m.o.sha(p)) == m.o.sha(p)
    result.update({k: cache[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*cache["inputs"], SHA, panel.SHA, m.policy.weeks.SHA])),
                  sources=sources, selection={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        exe = build(folder)
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
            assert [grid[288], grid[-1]] == result["windows"][n]
            records = coverage_log["periods"][n]["records"]
            info = prepare(folder, n, book, market, grid, cache, records, exe)
            result["selection"][n] = info
            print(n, info["reasons"], flush=True)
        subprocess.run([m.src.VBT, "-m", shared.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == cache["runtime"]
    for n, period in result["periods"].items():
        for label, data in period.items():
            for key, v in data["accounts"].items():
                assert v["base"] == cache["periods"][n][label]["accounts"][key]["base"]
                if label == "matched":
                    other = period["all"]["accounts"][key]
                    assert all(v[j] == other[j] for j in ("orders", "end", "max_dd", "components", "intrabar"))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
