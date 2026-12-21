"""Replay archived M1-A/B radar signals and attach causal three-tap inputs.

The native annotation supplies the entry class and frozen MSB geometry. Volatility
uses only the same read-only OKX 5m store through the MSB confirmation close.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import math
from pathlib import Path
from statistics import fmean
import platform
import subprocess
import tempfile

from . import m1b_earlier, m1b_room, observe, peers, radar

HOUR = 3_600_000
FIVE = 300_000
EXPECTED_ROWS = 477
EXPECTED_OTE = 18
LABELS = {"Retest", "Deep", "OTE"}
NATIVE_FIELDS = {
    "label", "msb_price", "msb_start_time", "origin_price", "zone_low",
    "zone_high", "retest_extreme_price", "retest_extreme_time",
}


def _capture_native_geometry(source):
    """Add read-only annotation details immediately before the original row append."""
    marker = "        rows.append(row)"
    if source.count(marker) != 1:
        raise ValueError("Unexpected radar row capture point")
    capture = '''        if r.kind.rawValue == "M1-A" || r.kind.rawValue == "M1-B" {
            if let word = a.entryLabel?.split(whereSeparator: { $0.isWhitespace }).first {
                row["label"] = String(word)
            }
            if let value = a.msbPrice { row["msb_price"] = value }
            if let value = a.msbStartTime { row["msb_start_time"] = Int(value) * 1000 }
            row["origin_price"] = a.originPrice
            if let value = a.zoneLow { row["zone_low"] = value }
            if let value = a.zoneHigh { row["zone_high"] = value }
            if let value = a.retestExtremePrice { row["retest_extreme_price"] = value }
            if let value = a.retestExtremeTime { row["retest_extreme_time"] = Int(value) * 1000 }
        }
        rows.append(row)'''
    return source.replace(marker, capture)


def _signal_fields(row):
    """Strip observation-only geometry and quote decisions before parity checks."""
    base = {key: value for key, value in row.items() if key not in NATIVE_FIELDS}
    return m1b_earlier.signal_fields(base)


def _hourly_context(hourly, confirmed_ms):
    """Return confirmation close and mean TR of the fourteen prior closed H1 bars.

    `hourly` must contain one warm-up close, fourteen pre-confirmation bars, and
    the confirmation bar. The final bar's TR is deliberately excluded.
    """
    if type(confirmed_ms) is not int or confirmed_ms <= 0 or confirmed_ms % HOUR:
        raise ValueError("MSB confirmation time is not an aligned H1 close")
    if len(hourly) != 16:
        raise ValueError("Expected one prior close, fourteen prior H1 bars, and confirmation H1")
    first = confirmed_ms - 16 * HOUR
    expected_times = [first + index * HOUR for index in range(16)]
    if [bar.get("time") for bar in hourly] != expected_times:
        raise ValueError("Misaligned or incomplete H1 context")

    true_ranges = []
    for index in range(1, 15):
        bar, previous = hourly[index], hourly[index - 1]
        high, low, previous_close = float(bar["high"]), float(bar["low"]), float(previous["close"])
        if not all(map(math.isfinite, (high, low, previous_close))) or high < low:
            raise ValueError("Invalid H1 OHLC in prior TR window")
        true_ranges.append(max(high, previous_close) - min(low, previous_close))
    prior_tr = fmean(true_ranges)
    close = float(hourly[-1]["close"])
    if not math.isfinite(close) or prior_tr <= 0:
        raise ValueError("Missing confirmation close or nonpositive prior TR")
    return close, prior_tr


def _read_hourly_context(fw, runtime, symbol, confirmed_ms):
    """Read the exclusive pre-MSB 5m prefix and aggregate exact H1 bars."""
    if type(confirmed_ms) is not int or confirmed_ms <= 0 or confirmed_ms % HOUR:
        raise ValueError("MSB confirmation time is not an aligned H1 close")
    start, end = confirmed_ms - 16 * HOUR, confirmed_ms
    with fw.connect(runtime, symbol) as db:
        five = fw._read(db, symbol, "5m", FIVE, start, end)
    if len(five) != 16 * 12 or five[-1][0] + FIVE != end:
        raise ValueError("Incomplete or future 5m MSB context")
    hourly = fw.aggregate_5m_candles(five, 12)
    return _hourly_context(hourly, confirmed_ms)


def _enrich(signal, native, period, context):
    """Use only the MSB pivot and confirmation close, scaled by the prior 14 H1 true ranges."""
    label = native.get("label")
    if label not in LABELS:
        raise ValueError(f"Unknown or missing entry label for {signal['event']}")
    side = signal.get("side")
    msb_price = native.get("msb_price")
    if side not in (-1, 1) or msb_price is None:
        raise ValueError(f"Missing MSB geometry for {signal['event']}")
    msb_close, prior_tr = context
    row = dict(signal)
    row.update(period=period, label=label, msb_price=float(msb_price),
               msb_close=float(msb_close), prior_tr=float(prior_tr),
               strength=side * (float(msb_close) - float(msb_price)) / float(prior_tr))
    for key in ("msb_start_time", "origin_price", "zone_low", "zone_high",
                "retest_extreme_price", "retest_extreme_time"):
        if key in native:
            row[key] = native[key]
    return row


def collect():
    """Return JSON-serializable `(rows, audit)` for the archived 477 M1 plans."""
    input_name, input_digest = next(iter(m1b_room.INPUTS.items()))
    archive_path = peers.ROOT / input_name
    reference = peers.archive(archive_path, input_digest)
    build, fw, _paper = observe.load_adapter()
    bridge_rel = radar.BRIDGE.relative_to(observe.ROOT)

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        bridge = root / "main.swift"
        bridge.write_bytes(subprocess.check_output(
            ["git", "show", f"{m1b_earlier.BRIDGE_COMMIT}:{bridge_rel}"],
            cwd=observe.ROOT,
        ))
        if observe.sha(bridge) != reference["sources"]["bridge"]:
            raise ValueError("Original radar bridge does not match archived source")
        bridge.write_text(_capture_native_geometry(bridge.read_text()))
        capture_digest = observe.sha(bridge)
        executable = radar.compile_native(build, root, bridge=bridge)
        generated_digest = observe.sha(root / "Source.swift")
        if generated_digest != reference["sources"]["generated"]:
            raise ValueError("Generated original radar source does not match archive")

        rows = []
        compared_batches = 0
        compared_rows = 0
        context_cache = {}

        def replay_batch(batch):
            replay = radar.scan(executable, fw, reference["symbols"], batch, batch["cutoff"])
            if replay["feed_sha"] != batch["feed_sha"] or replay["expires"] != batch["expires"]:
                raise ValueError(f"Radar input mismatch: {batch['period']} {batch['week']}")
            if [_signal_fields(row) for row in replay["rows"]] != [
                _signal_fields(row) for row in batch["rows"]
            ]:
                raise ValueError(f"Original radar signal mismatch: {batch['period']} {batch['week']}")
            return batch, replay["rows"]

        with ThreadPoolExecutor(max_workers=3) as pool:
            for batch, replayed in pool.map(replay_batch, reference["batches"]):
                compared_batches += 1
                compared_rows += len(replayed)
                native_by_event = {row["event"]: row for row in replayed}
                if len(native_by_event) != len(replayed):
                    raise ValueError("Duplicate native radar event in a batch")
                for original in batch["rows"]:
                    if original.get("model") not in {"M1-A", "M1-B"} or "levels" not in original:
                        continue
                    native = native_by_event[original["event"]]
                    confirmation = original["msb"]
                    if not (native["msb_start_time"] < original["origin"] < confirmation
                            <= native["retest_extreme_time"] <= original["plan_time"] < original["t"]):
                        raise ValueError(f"Invalid event chronology: {original['event']}")
                    side = original["side"]
                    edge = native["zone_high"] if side == 1 else native["zone_low"]
                    touched = side * (native["retest_extreme_price"] - edge) <= 0
                    if touched != (native["label"] != "OTE"):
                        raise ValueError(f"Zone and entry label disagree: {original['event']}")
                    key = (original["symbol"], confirmation)
                    if key not in context_cache:
                        context_cache[key] = _read_hourly_context(
                            fw, observe.RUNTIME, original["symbol"], confirmation)
                    rows.append(_enrich(original, native, batch["period"], context_cache[key]))

    labels = Counter(row["label"] for row in rows)
    if len(rows) != EXPECTED_ROWS or labels["OTE"] != EXPECTED_OTE:
        raise ValueError(f"Unexpected M1-A/B population: {len(rows)} rows, {labels['OTE']} OTE")
    audit = {
        "version": 1,
        "inputs": {input_name: input_digest},
        "missing_slices": sum(len(b["missing"]) for b in reference["batches"]),
        "capture_digest": capture_digest,
        "bridge_commit": m1b_earlier.BRIDGE_COMMIT,
        "sources": {"bridge": reference["sources"]["bridge"], "generated": generated_digest},
        "python": platform.python_version(),
        "batches": compared_batches,
        "signal_rows_compared": compared_rows,
        "selected_rows": len(rows),
        "labels": {label: labels[label] for label in sorted(LABELS)},
        "context_reads": len(context_cache),
        "context_end_exclusive": True,
    }
    return rows, audit
