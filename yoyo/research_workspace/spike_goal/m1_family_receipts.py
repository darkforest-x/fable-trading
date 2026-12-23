"""Extract the frozen native V3 M1 family receipts for the 15m/H1 comparison.

This reuses the hash-pinned feeds, native NautilusTrader capital receipts, common
calendar, risk, exits, and control draws from ``m1a_missed``. It changes the
reporting unit from M1-A alone to M1-A/B/C/D and matches counterpart signals by
symbol, NY week, hourly origin bucket, direction, exact sweep extreme, and model.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from . import m1a_missed as original
from .observe import FIVE, PERIODS

MODELS = ("M1-A", "M1-B", "M1-C", "M1-D")
SIDES = {"M1-A": 1, "M1-B": -1, "M1-C": 1, "M1-D": -1}
HOUR = 4 * original.QUARTER


def _events(feed, clock):
    """Keep every in-window V3 M1 signal, including rows without a fill plan."""
    seen_events = set()
    rows = []
    for batch in feed["batches"]:
        if batch["period"] not in PERIODS:
            continue
        missing = set(batch["missing"])
        for source in batch["rows"]:
            if (
                source.get("arm") != "V3"
                or source.get("model") not in MODELS
                or source.get("skip") == "outside_period"
            ):
                continue
            row = dict(
                source,
                period=batch["period"],
                week_start=batch["start"],
                week_end=batch["expires"],
                clock=clock,
            )
            assert row["event"] not in seen_events, row["event"]
            assert row["symbol"] not in missing
            assert row["side"] == SIDES[row["model"]]
            assert row["week"] == batch["week"]
            assert (
                row["origin"]
                < row["msb"]
                <= row["plan_time"]
                < row["t"]
                <= batch["cutoff"]
            )
            seen_events.add(row["event"])
            rows.append(row)
    return rows


def _occurrence_key(row):
    """Identify the exact same-direction sweep across the two chart clocks."""
    return (
        row["symbol"],
        row["week"],
        row["origin"] // HOUR,
        row["side"],
        row["stop"],
    )


def _match_key(row):
    return (*_occurrence_key(row), row["model"])


def _unique_index(rows, key, label):
    result = {}
    for row in rows:
        value = key(row)
        assert value not in result, f"duplicate {label} key {value!r}"
        result[value] = row
    return result


def _partition(q, h):
    """Attach symmetric period-match facts without dropping any events."""
    q_by_match = _unique_index(q, _match_key, "15m M1 subtype")
    h_by_match = _unique_index(h, _match_key, "1h M1 subtype")
    q_by_occurrence = defaultdict(list)
    h_by_occurrence = defaultdict(list)
    for row in q:
        q_by_occurrence[_occurrence_key(row)].append(row)
    for row in h:
        h_by_occurrence[_occurrence_key(row)].append(row)

    q_weeks = {(r["symbol"], r["week"], r["model"]) for r in q}
    h_weeks = {(r["symbol"], r["week"], r["model"]) for r in h}
    for own, counterpart, other_weeks, other_occurrences in (
        (q, h_by_match, h_weeks, h_by_occurrence),
        (h, q_by_match, q_weeks, q_by_occurrence),
    ):
        for row in own:
            key = _match_key(row)
            hit = counterpart.get(key)
            candidates = sorted(
                match["model"]
                for match in other_occurrences.get(_occurrence_key(row), ())
            )
            # Keep all observed labels explicit if one exact sweep has more than
            # one subtype in the other clock; never silently choose one.
            other_model = "|".join(candidates)
            row.update(
                missed=hit is None,
                week_missed=(row["symbol"], row["week"], row["model"])
                not in other_weeks,
                other_event=hit["event"] if hit else "",
                other_time=hit["t"] if hit else None,
                other_model=other_model,
                other_filled=bool(hit and "levels" in hit),
                # Retain the original M1-A partition columns for direct parity
                # checks and consumers that still read the original result.
                hour_c="M1-C" in candidates,
                hour_event=hit["event"] if hit else "",
                hour_time=hit["t"] if hit else None,
                hour_filled=bool(hit and "levels" in hit),
            )


def _economics(ticket):
    """Convert exact half-leg R receipts to percent of starting notional."""
    assert ticket["side"] in (-1, 1)
    assert len(ticket["legs"]) == 2 and ticket["risk"] > 0
    scale = 100 * ticket["risk"] / ticket["price"]
    values = {
        key: sum(leg[key] for leg in ticket["legs"]) / 2
        for key in ("gross", "fees", "friction", "funding", "net")
    }
    assert abs(values["net"] - ticket["net_r"]) < 1e-10
    assert (
        abs(
            values["gross"]
            - values["fees"]
            - values["friction"]
            - values["funding"]
            - values["net"]
        )
        < 1e-8
    )
    for leg in ticket["legs"]:
        assert (
            ticket["time"]
            <= leg["exit_time"]
            <= ticket["time"] + FIVE * (ticket["end_i"] - ticket["i"])
        )
        fee = (
            ticket["price"] * 0.0005
            + leg["exit_price"] * (0.0002 if leg["reason"] == 4 else 0.0005)
        ) / ticket["risk"]
        assert abs(fee - leg["fees"]) < 1e-5
    return dict(
        **{key + "_pct": value * scale for key, value in values.items()},
        net_r=values["net"],
        win=int(values["net"] > 0),
        ambiguous=int(any(leg["ambiguous"] for leg in ticket["legs"])),
        legs_at_expiry=sum(leg["reason"] == 0 for leg in ticket["legs"]),
        first_paid=int(
            any(
                leg["key"].endswith("/0") and leg["reason"] == 4
                for leg in ticket["legs"]
            )
        ),
        final_paid=int(
            any(
                leg["key"].endswith("/1") and leg["reason"] == 4
                for leg in ticket["legs"]
            )
        ),
    )


def _attach(rows, capital):
    tickets = defaultdict(list)
    alternatives = {}
    for period in PERIODS:
        receipt = capital["periods"][period]
        for ticket in receipt["tickets"]:
            if ticket["event"].startswith("V3/") and ticket["model"] in MODELS:
                tickets[ticket["event"]].append(ticket)
        for ticket in receipt["alternative"]:
            key = (ticket["event"], ticket["draw"])
            assert key not in alternatives, f"duplicate alternative receipt {key!r}"
            alternatives[key] = ticket

    eligible = {row["event"] for row in rows if "levels" in row}
    assert len(eligible) == sum("levels" in row for row in rows)
    assert set(tickets) == eligible
    for row in rows:
        if "levels" not in row:
            continue
        draws = sorted(tickets[row["event"]], key=lambda ticket: ticket["draw"])
        actual = draws[0]
        assert [ticket["draw"] for ticket in draws] == list(
            range(actual["matches"] + 1)
        )
        assert (
            actual["price"] == row["entry"]
            and actual["time"] == row["entry_time"] == row["t"] + FIVE
            and actual["side"] == row["side"]
            and actual["model"] == row["model"]
        )
        data = []
        for ticket in draws:
            assert (
                ticket["symbol"] == row["symbol"]
                and ticket["side"] == row["side"]
                and ticket["model"] == row["model"]
                and (ticket["end_i"] - ticket["i"]) * FIVE
                == row["expires"] - row["entry_time"]
            )
            if ticket["draw"]:
                assert (
                    row["expires"] - row["entry_time"]
                    < abs(ticket["time"] - row["entry_time"])
                    <= 30 * original.replay.DAY
                )
            precision = capital["periods"][row["period"]]["instruments"][
                ticket["symbol"]
            ]["digits"]
            assert [ticket["stop"]] + ticket["targets"] == [
                round(level * ticket["price"] / row["entry"], precision)
                for level in row["levels"]
            ]
            obs = _economics(ticket)
            control = alternatives.get((ticket["event"], ticket["draw"]))
            assert bool(obs["ambiguous"]) == bool(control)
            obs.update(
                worst_path_r=min(ticket["net_r"], control["net_r"])
                if control
                else ticket["net_r"]
            )
            data.append(obs)
        row.update(
            data[0],
            matches=len(draws) - 1,
            controls=[ticket["time"] for ticket in draws[1:]],
            control={
                key: sum(obs[key] for obs in data[1:]) / (len(draws) - 1)
                for key in data[0]
            }
            if len(draws) > 1
            else {},
            exits=[
                (leg["exit_time"], leg["exit_price"], leg["reason"])
                for leg in actual["legs"]
            ],
        )


def study():
    """Return (15m receipts, 1h receipts, JSON-safe source and coverage metadata)."""
    quarter, quarter_capital = original.get("15m")
    hourly, hourly_capital = original.get("1h")
    assert quarter["symbols"] == hourly["symbols"]
    assert quarter["symbols"][0] == "BTC-USDT-SWAP"
    assert original.calendar(quarter) == original.calendar(hourly)
    assert quarter_capital["risk"] == hourly_capital["risk"]
    for period in PERIODS:
        hashes = [
            {
                symbol: values["ohlc_sha256"]
                for symbol, values in book["periods"][period]["instruments"].items()
            }
            for book in (quarter_capital, hourly_capital)
        ]
        assert hashes[0] == hashes[1]

    q = _events(quarter, "15m")
    h = _events(hourly, "1h")
    assert not any(row["symbol"] == quarter["symbols"][0] for row in q + h)
    _partition(q, h)
    _attach(q, quarter_capital)
    _attach(h, hourly_capital)

    calendar = original.calendar(quarter)
    missing = Counter(symbol for batch in calendar for symbol in batch[5])

    def source_metadata(clock):
        name, tag, feed_sha, capital_sha = original.PATHS[clock]
        root = f"experiments/active/exp-spike-{name}-okx26-20261219-v1"
        return {
            "directory": root,
            "feed_file": f"okx26-{tag}.json.gz",
            "capital_file": f"okx26-{tag}-capital.json.gz",
            "feed_sha256": feed_sha,
            "capital_sha256": capital_sha,
        }

    metadata = {
        "inputs": {clock: source_metadata(clock) for clock in ("15m", "1h")},
        "symbols": list(quarter["symbols"][1:]),
        "windows": {name: list(bounds) for name, bounds in PERIODS.items()},
        "minimum_stop": quarter["minimum_stop"],
        "risk": quarter_capital["risk"],
        "costs": list(quarter_capital["costs"]),
        "skipped_symbol_batches": dict(sorted(missing.items())),
        "feed_batches": len(calendar),
        "versions": list(quarter_capital["engine"]["versions"]),
        "signal_counts": {
            clock: dict(sorted(Counter(row["model"] for row in rows).items()))
            for clock, rows in (("15m", q), ("1h", h))
        },
        "skip_counts": {
            clock: dict(
                sorted(
                    Counter(
                        row.get("skip", "eligible")
                        for row in rows
                        if "levels" not in row
                    ).items()
                )
            )
            for clock, rows in (("15m", q), ("1h", h))
        },
        "eligible_receipt_counts": {
            clock: sum("levels" in row for row in rows)
            for clock, rows in (("15m", q), ("1h", h))
        },
        "matches_by_model": {
            model: sum(not row["missed"] for row in q if row["model"] == model)
            for model in MODELS
        },
    }
    return q, h, metadata
