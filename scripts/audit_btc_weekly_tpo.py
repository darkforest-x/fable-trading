"""Independently audit weekly TPO touch events against the configured OKX 1m archives.

The audit reads only the two inputs registered by this experiment and recomputes
NY-week profiles and event paths without importing the production evaluator.
"""

from __future__ import annotations

import argparse
import array
import csv
import json
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "experiments/active/exp-btc-weekly-tpo-magnet-20261214-v1"
REFERENCE_CONFIG = ROOT / "experiments/active/exp-btc-key-level-reactions-20261016-v1/config.json"
NY = ZoneInfo("America/New_York")
UTC = timezone.utc
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
MINUTE_MS = 60_000
TICK_SCALE = Decimal(10)
MAE_TOLERANCE_BP = Decimal("0.0000001")


@dataclass
class Week:
    start: datetime
    end: datetime
    expected_minutes: int
    lows: array.array = field(init=False)
    highs: array.array = field(init=False)
    seen: bytearray = field(init=False)
    seen_count: int = 0
    open_tick: int | None = None

    def __post_init__(self) -> None:
        self.lows = array.array("I", [0]) * self.expected_minutes
        self.highs = array.array("I", [0]) * self.expected_minutes
        self.seen = bytearray(self.expected_minutes)

    @property
    def complete(self) -> bool:
        return self.seen_count == self.expected_minutes


def week_bounds(ts: datetime) -> tuple[datetime, datetime, date]:
    local = ts.astimezone(NY)
    monday = local.date() - timedelta(days=local.weekday())
    start_local = datetime.combine(monday, time.min, NY)
    end_local = datetime.combine(monday + timedelta(days=7), time.min, NY)
    return start_local.astimezone(UTC), end_local.astimezone(UTC), monday


def minutes_between(start: datetime, end: datetime) -> int:
    delta = end - start
    if delta.seconds % 60 or delta.microseconds:
        raise ValueError(f"Week boundaries are not minute aligned: {start} to {end}")
    return delta.days * 1440 + delta.seconds // 60


def price_tick(raw: str, where: str) -> int:
    try:
        value = Decimal(raw) * TICK_SCALE
    except InvalidOperation as exc:
        raise ValueError(f"Invalid price {raw!r} at {where}") from exc
    if not value.is_finite() or value != value.to_integral_value() or value < 0:
        raise ValueError(f"Price is not a nonnegative 0.1 tick at {where}: {raw!r}")
    return int(value)


def load_configs() -> tuple[list[str], datetime, datetime, datetime]:
    config = json.loads((EXPERIMENT / "config.json").read_text())
    reference = json.loads(REFERENCE_CONFIG.read_text())
    paths = [item["path"] for item in config["inputs"]]
    reference_paths = [item["path"] for item in reference["inputs"]]
    if paths != reference_paths or len(paths) != 2:
        raise ValueError("Weekly TPO inputs differ from the two registered key-level archive paths")
    if config.get("timezone") != "America/New_York":
        raise ValueError("Experiment timezone must be America/New_York")
    start = datetime.fromisoformat(config["start"].replace("Z", "+00:00")).astimezone(UTC)
    split = datetime.fromisoformat(config["split"].replace("Z", "+00:00")).astimezone(UTC)
    end = datetime.fromisoformat(config["end"].replace("Z", "+00:00")).astimezone(UTC)
    if not start < split < end:
        raise ValueError("Invalid chronological boundaries")
    return paths, start, split, end


def allocate_weeks(start: datetime, end: datetime) -> tuple[list[Week], dict[datetime, int]]:
    first_start, _, _ = week_bounds(start)
    weeks: list[Week] = []
    index: dict[datetime, int] = {}
    cursor = first_start
    while cursor < end:
        local_date = cursor.astimezone(NY).date()
        next_local_date = local_date + timedelta(days=7)
        next_start = datetime.combine(next_local_date, time.min, NY).astimezone(UTC)
        index[cursor] = len(weeks)
        weeks.append(Week(cursor, next_start, minutes_between(cursor, next_start)))
        cursor = next_start
    return weeks, index


def load_minutes(paths: list[str], start: datetime, end: datetime) -> tuple[list[Week], int]:
    first_start, _, _ = week_bounds(start)
    weeks, index = allocate_weeks(first_start, end)
    start_ms = int((first_start - EPOCH).total_seconds() * 1000)
    end_ms = int((end - EPOCH).total_seconds() * 1000)
    last_ts: int | None = None
    loaded = 0
    stop = False

    for relative in paths:
        path = ROOT / relative
        with path.open(newline="") as source:
            reader = csv.DictReader(source)
            required = {"ts", "open", "high", "low"}
            if reader.fieldnames is None or not required.issubset(reader.fieldnames):
                raise ValueError(f"Missing OHLC columns in {path}")
            for row_num, row in enumerate(reader, start=2):
                try:
                    ts = int(row["ts"])
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Invalid timestamp in {path}:{row_num}") from exc
                if ts < start_ms:
                    continue
                if ts >= end_ms:
                    stop = True
                    break
                if ts % MINUTE_MS:
                    raise ValueError(f"Timestamp is not on a 1m boundary in {path}:{row_num}")
                if last_ts is not None and ts <= last_ts:
                    raise ValueError(f"Input archives are duplicated or unsorted at {path}:{row_num}")
                last_ts = ts
                stamp = EPOCH + timedelta(milliseconds=ts)
                week_start, _, _ = week_bounds(stamp)
                week_idx = index.get(week_start)
                if week_idx is None:
                    raise ValueError(f"Timestamp outside allocated NY weeks: {stamp.isoformat()}")
                week = weeks[week_idx]
                elapsed = stamp - week.start
                minute_idx = elapsed.days * 1440 + elapsed.seconds // 60
                if not 0 <= minute_idx < week.expected_minutes or week.seen[minute_idx]:
                    raise ValueError(f"Duplicate or invalid minute index at {path}:{row_num}")
                where = f"{path}:{row_num}"
                open_value = price_tick(row["open"], where)
                high = price_tick(row["high"], where)
                low = price_tick(row["low"], where)
                if not low <= open_value <= high:
                    raise ValueError(f"Invalid OHLC bounds at {where}")
                week.seen[minute_idx] = 1
                week.seen_count += 1
                week.lows[minute_idx] = low
                week.highs[minute_idx] = high
                if minute_idx == 0:
                    week.open_tick = open_value
                loaded += 1
        if stop:
            break
    return weeks, loaded


def weekly_poc(week: Week) -> int:
    if not week.complete:
        raise ValueError("Cannot form a profile from an incomplete week")
    low = min(week.lows)
    high = max(week.highs)
    block_count = week.expected_minutes // 30
    if week.expected_minutes % 30:
        raise ValueError("NY week does not contain complete 30-minute blocks")
    block_lows = [2**32 - 1] * block_count
    block_highs = [0] * block_count
    for minute_idx in range(week.expected_minutes):
        block_idx = minute_idx // 30
        block_lows[block_idx] = min(block_lows[block_idx], week.lows[minute_idx])
        block_highs[block_idx] = max(block_highs[block_idx], week.highs[minute_idx])

    counts = [0] * 80
    span = high - low
    if span < 80:
        raise ValueError("Too few distinct ticks for 80 rows")
    for block_low, block_high in zip(block_lows, block_highs):
        first = min(79, ((block_low - low) * 80) // span)
        last = 79 if block_high == high else min(79, ((block_high - low) * 80) // span)
        for row in range(first, last + 1):
            counts[row] += 1
    best_row = min(range(80), key=lambda row: (-counts[row], abs(2 * row - 79), row))
    # Row center in 0.1 ticks is [160*low + (2*row+1)*span] / 160.
    numerator = 160 * low + (2 * best_row + 1) * span
    rounded, remainder = divmod(numerator, 160)
    return rounded + (2 * remainder >= 160)


def decimal_price(ticks: int) -> Decimal:
    return Decimal(ticks) / TICK_SCALE


def mae_bp(adverse_ticks: int, open_tick: int) -> Decimal:
    if open_tick <= 0:
        raise ValueError("Weekly open must be positive for basis-point MAE")
    return Decimal(adverse_ticks * 10_000) / Decimal(open_tick)


def audit_week(week: Week, prior_poc: int, period: str) -> dict[str, object]:
    if not week.complete or week.open_tick is None:
        raise ValueError("Cannot audit an incomplete observation week")
    opening = week.open_tick
    opposite = 2 * opening - prior_poc
    direction = (prior_poc > opening) - (prior_poc < opening)
    max_adverse = 0
    hit = opposite_hit = -1
    pre_adverse = upper_adverse = 0
    for minute in range(week.expected_minutes):
        lo, hi = week.lows[minute], week.highs[minute]
        adverse = max(0, opening - lo) if direction > 0 else max(0, hi - opening) if direction < 0 else 0
        if hit < 0 and lo <= prior_poc <= hi:
            hit = minute
            pre_adverse = max_adverse
            upper_adverse = max(max_adverse, adverse)
        if opposite_hit < 0 and lo <= opposite <= hi:
            opposite_hit = minute
        max_adverse = max(max_adverse, adverse)
    if hit < 0:
        pre_adverse = upper_adverse = max_adverse
    monday = week.start.astimezone(NY).date()
    return {
        "week": monday.isoformat(),
        "period": period,
        "open": decimal_price(opening),
        "poc": decimal_price(prior_poc),
        "hit_min": hit,
        "opposite_min": opposite_hit,
        "pre_mae_bp": mae_bp(pre_adverse, opening),
        "upper_mae_bp": mae_bp(upper_adverse, opening),
    }


def period_for(week: Week, start: datetime, split: datetime, end: datetime) -> str | None:
    if week.start >= start and week.end <= split:
        return "early"
    if week.start >= split and week.end <= end:
        return "late"
    return None


def expected_events(
    weeks: list[Week], start: datetime, split: datetime, end: datetime
) -> tuple[dict[str, dict[str, object]], dict[str, int]]:
    expected: dict[str, dict[str, object]] = {}
    stats = {
        "segment_weeks": 0,
        "excluded_current_incomplete": 0,
        "excluded_previous_incomplete": 0,
    }
    for idx, week in enumerate(weeks):
        period = period_for(week, start, split, end)
        if period is None:
            continue
        stats["segment_weeks"] += 1
        if not week.complete:
            stats["excluded_current_incomplete"] += 1
            continue
        if idx == 0 or not weeks[idx - 1].complete:
            stats["excluded_previous_incomplete"] += 1
            continue
        expected[week.start.astimezone(NY).date().isoformat()] = audit_week(
            week, weekly_poc(weeks[idx - 1]), period
        )
    return expected, stats


def resolve_events_path(output: Path | None) -> Path:
    if output is None:
        return EXPERIMENT / "results_okx_btc/events.csv"
    path = output if output.is_absolute() else ROOT / output
    candidates = [path / "events.csv", path / "results_okx_btc/events.csv"]
    existing = [candidate for candidate in candidates if candidate.is_file()]
    if len(existing) > 1:
        raise ValueError(f"Ambiguous --output; both event files exist under {path}")
    return existing[0] if existing else candidates[0]


def parse_decimal(row: dict[str, str], field_name: str, week: str) -> Decimal:
    try:
        value = Decimal(row[field_name])
    except (KeyError, InvalidOperation) as exc:
        raise ValueError(f"Invalid {field_name} for {week}") from exc
    if not value.is_finite():
        raise ValueError(f"Non-finite {field_name} for {week}")
    return value


def parse_integer(row: dict[str, str], field_name: str, week: str) -> int:
    value = parse_decimal(row, field_name, week)
    if value != value.to_integral_value():
        raise ValueError(f"Non-integer {field_name} for {week}: {value}")
    return int(value)


def validate_events(path: Path, expected: dict[str, dict[str, object]]) -> dict[str, int]:
    fields = {"week", "period", "open", "poc", "hit_min", "opposite_min", "pre_mae_bp", "upper_mae_bp"}
    with path.open(newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None or not fields.issubset(reader.fieldnames):
            raise ValueError(f"events.csv must contain fields: {', '.join(sorted(fields))}")
        actual: dict[str, dict[str, str]] = {}
        for row_num, row in enumerate(reader, start=2):
            week = row.get("week", "")
            try:
                parsed_week = date.fromisoformat(week)
            except ValueError as exc:
                raise ValueError(f"Invalid week at {path}:{row_num}: {week!r}") from exc
            if parsed_week.isoformat() != week:
                raise ValueError(f"Week must be canonical YYYY-MM-DD at {path}:{row_num}")
            if week in actual:
                raise ValueError(f"Duplicate event week {week}")
            actual[week] = row

    missing = sorted(expected.keys() - actual.keys())
    extra = sorted(actual.keys() - expected.keys())
    if missing or extra:
        raise AssertionError(f"Weekly event coverage mismatch; missing={missing[:12]}, extra={extra[:12]}")

    for week, want in expected.items():
        got = actual[week]
        if got["period"] != want["period"]:
            raise AssertionError(f"period mismatch for {week}: {got['period']} != {want['period']}")
        for field_name in ("open", "poc"):
            value = parse_decimal(got, field_name, week)
            if abs(value - want[field_name]) > Decimal("0.00000001"):
                raise AssertionError(f"{field_name} mismatch for {week}: {value} != {want[field_name]}")
        for field_name in ("hit_min", "opposite_min"):
            value = parse_integer(got, field_name, week)
            if value != want[field_name]:
                raise AssertionError(f"{field_name} mismatch for {week}: {value} != {want[field_name]}")
        for field_name in ("pre_mae_bp", "upper_mae_bp"):
            value = parse_decimal(got, field_name, week)
            if abs(value - want[field_name]) > MAE_TOLERANCE_BP:
                raise AssertionError(f"{field_name} mismatch for {week}: {value} != {want[field_name]}")

    races = {"poc_first": 0, "opposite_first": 0, "same_minute": 0, "neither": 0}
    for row in expected.values():
        hit, opposite = row["hit_min"], row["opposite_min"]
        if hit < 0 and opposite < 0:
            races["neither"] += 1
        elif opposite < 0 or (hit >= 0 and hit < opposite):
            races["poc_first"] += 1
        elif hit < 0 or opposite < hit:
            races["opposite_first"] += 1
        else:
            races["same_minute"] += 1
    return races


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        help="results directory containing events.csv; defaults to the experiment's results_okx_btc directory",
    )
    args = parser.parse_args()

    paths, start, split, end = load_configs()
    weeks, loaded = load_minutes(paths, start, end)
    expected, coverage = expected_events(weeks, start, split, end)
    events_path = resolve_events_path(args.output)
    if not events_path.is_file():
        raise FileNotFoundError(f"Missing weekly events file: {events_path}")
    races = validate_events(events_path, expected)
    period_counts = {
        name: sum(row["period"] == name for row in expected.values()) for name in ("early", "late")
    }
    print(
        json.dumps(
            {
                "status": "ok",
                "events_file": str(
                    events_path.relative_to(ROOT) if events_path.is_relative_to(ROOT) else events_path
                ),
                "source_minutes_loaded": loaded,
                "segment_weeks": coverage["segment_weeks"],
                "audited_weeks": len(expected),
                "periods": period_counts,
                "excluded_current_incomplete": coverage["excluded_current_incomplete"],
                "excluded_previous_incomplete": coverage["excluded_previous_incomplete"],
                "race": races,
                "mae_tolerance_bp": str(MAE_TOLERANCE_BP),
            },
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
