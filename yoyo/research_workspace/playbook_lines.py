"""Causal M2 trendline-break watch and retest detector.

The pattern sequence follows docs/playbook/data.js (M2-A/B/C) and the
2026-12-14 blind replay protocol. 4H anchors use the same confirmed 3/3 swing
logic as tools/blind_replay.py; all events are observations for manual review,
never orders or performance records. A 15m RV below 1 marks a low-volume
retest, and a launch must exceed both unit RV and the preceding base's mean RV.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import fmean
from typing import Any

FOUR_HOURS = 4 * 60 * 60_000
ONE_HOUR = 60 * 60_000
FIFTEEN_MINUTES = 15 * 60_000
FIRST_LEG_MAX_PCT = 8.0


def _price(line: dict[str, float | int], t: int) -> float | None:
    value = float(line["a_p"]) + float(line["slope"]) * (t - int(line["a_t"]))
    return value if math.isfinite(value) and value > 0 else None


def _pivots(bars: list[dict[str, Any]], side: int) -> list[tuple[int, float, int]]:
    """Return confirmed 3/3 swing highs (side=1) or lows (side=-1)."""
    points: list[tuple[int, float, int]] = []
    for i in range(3, len(bars) - 3):
        value = float(bars[i]["h"] if side > 0 else bars[i]["l"])
        left = [
            float(bars[i - j]["h"] if side > 0 else bars[i - j]["l"])
            for j in range(1, 4)
        ]
        right = [
            float(bars[i + j]["h"] if side > 0 else bars[i + j]["l"])
            for j in range(1, 4)
        ]
        # Match blind_replay's asymmetric tie handling to avoid duplicate pivots.
        if side > 0:
            valid = all(value >= v for v in left) and all(value > v for v in right)
        else:
            valid = all(value <= v for v in left) and all(value < v for v in right)
        if valid:
            points.append((int(bars[i]["t"]), value, i))
    return points


def _trendline(
    bars: list[dict[str, Any]], side: int, as_of: int
) -> dict[str, float | int] | None:
    """Find the freshest valid descending resistance (1) or rising support (-1)."""
    closed = [
        bar
        for bar in bars
        if int(bar["end"]) <= as_of and int(bar["t"]) + FOUR_HOURS <= as_of
    ]
    if len(closed) < 12:
        return None
    pivots = _pivots(closed, 1 if side > 0 else -1)
    if len(pivots) < 2:
        return None
    recent = pivots[-14:]
    for bi in range(len(recent) - 1, 0, -1):
        bt, bp, b_idx = recent[bi]
        for ai in range(bi - 1, -1, -1):
            at, ap, a_idx = recent[ai]
            if (b_idx - a_idx) < 4:
                continue
            if side > 0 and ap <= bp * 1.015:
                continue
            if side < 0 and bp <= ap * 1.015:
                continue
            slope = (bp - ap) / (bt - at)
            if (side > 0 and slope >= 0) or (side < 0 and slope <= 0):
                continue
            violated = False
            for k in range(a_idx + 1, b_idx):
                projected = ap + slope * (int(closed[k]["t"]) - at)
                close = float(closed[k]["c"])
                if (side > 0 and close > projected * 1.006) or (
                    side < 0 and close < projected * 0.994
                ):
                    violated = True
                    break
            if not violated:
                return {"a_t": at, "a_p": ap, "b_t": bt, "b_p": bp, "slope": slope}
    return None


def _validate_bars(name: str, bars: list[dict[str, Any]], period: int) -> None:
    required = ("t", "end", "o", "h", "l", "c", "v", "rv")
    previous_end: int | None = None
    for bar in bars:
        missing = [key for key in required if key not in bar]
        if missing:
            raise ValueError(f"{name} bar missing fields: {', '.join(missing)}")
        if not any(key in bar for key in (20, "20")) or not any(
            key in bar for key in (50, "50")
        ):
            raise ValueError(f"{name} bar missing EMA fields 20/50")
        start, end = int(bar["t"]), int(bar["end"])
        if end - start != period:
            raise ValueError(f"{name} bar must span exactly {period} ms")
        if previous_end is not None and end <= previous_end:
            raise ValueError(f"{name} bars must be strictly time ordered")
        previous_end = end
        values = [bar[k] for k in ("o", "h", "l", "c", "v")]
        values += [
            bar[20] if 20 in bar else bar["20"],
            bar[50] if 50 in bar else bar["50"],
        ]
        if any(not math.isfinite(float(value)) for value in values):
            raise ValueError(f"{name} bar has a non-finite OHLCV/EMA field")
        if float(bar["l"]) <= 0 or float(bar["h"]) < float(bar["l"]):
            raise ValueError(f"{name} bar has invalid prices")
        if bar["rv"] is not None and not math.isfinite(float(bar["rv"])):
            raise ValueError(f"{name} bar has invalid rv")


def _rv(bar: dict[str, Any]) -> float | None:
    value = bar.get("rv")
    return None if value is None else float(value)


@dataclass
class _Setup:
    model: str
    side: int
    key: str
    line: dict[str, float | int]
    breakout_end: int
    breakout_close: float
    target: float | None
    stage: str = "watch"
    retest_end: int | None = None
    base_high: float | None = None
    base_low: float | None = None
    base_rv: list[float] = field(default_factory=list)


class LineTracker:
    """Per-asset causal M2-A/B/C state machine; call once per closed 15m bar."""

    def __init__(self) -> None:
        self._last_q_end: int | None = None
        self._last_h4_end: int | None = None
        self._setups: dict[str, _Setup] = {}

    def step(
        self,
        h4: list[dict[str, Any]],
        h1: list[dict[str, Any]],
        q: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Consume closed 4H, 1H, and 15m histories and return new observations."""
        _validate_bars("4H", h4, FOUR_HOURS)
        _validate_bars("1H", h1, ONE_HOUR)
        _validate_bars("15m", q, FIFTEEN_MINUTES)
        if not q:
            return []
        now = int(q[-1]["end"])
        if self._last_q_end is not None and now <= self._last_q_end:
            return []
        if any(int(bar["end"]) > now for bar in (*h4, *h1)):
            raise ValueError(
                "higher-timeframe input extends beyond the closed 15m clock"
            )

        # The first invocation establishes a live baseline. Only a 4H bar that
        # closed in the just-finished 15m interval can be a new breakout; the
        # supplied q slice is likewise treated as one new bar, not history.
        if self._last_h4_end is None and h4:
            older_h4 = [
                int(bar["end"]) for bar in h4 if int(bar["end"]) < now - FIFTEEN_MINUTES
            ]
            if older_h4:
                self._last_h4_end = max(older_h4)
        events: list[dict[str, Any]] = []
        self._discover_breakouts(h4, now, events)
        new_q = (
            [bar for bar in q if int(bar["end"]) > self._last_q_end]
            if self._last_q_end is not None
            else q[-1:]
        )
        new_q = [bar for bar in new_q if int(bar["end"]) >= 0]
        for bar in new_q:
            for setup in self._setups.values():
                if (
                    setup.stage in {"cancel", "review"}
                    or int(bar["end"]) <= setup.breakout_end
                ):
                    continue
                event = self._advance(setup, bar)
                if event is not None:
                    events.append(event)
        self._last_q_end = now
        return sorted(
            events, key=lambda event: (event["end"], event["stage"] == "watch")
        )

    def _discover_breakouts(
        self, h4: list[dict[str, Any]], now: int, events: list[dict[str, Any]]
    ) -> None:
        for i, bar in enumerate(h4):
            end = int(bar["end"])
            if end <= (self._last_h4_end or -1) or end > now or end < 0 or i == 0:
                continue
            prefix, prior = h4[:i], h4[i - 1]
            for side in (1, -1):
                line = _trendline(prefix, side, int(bar["t"]))
                if line is None:
                    continue
                at_start = _price(line, int(prior["end"]))
                at_end = _price(line, end)
                if at_start is None or at_end is None:
                    continue
                broke = (
                    float(prior["c"]) <= at_start and float(bar["c"]) > at_end
                    if side > 0
                    else float(prior["c"]) >= at_start and float(bar["c"]) < at_end
                )
                if not broke:
                    continue
                extension = abs(float(bar["c"]) - at_end) / at_end * 100
                support = _trendline(prefix, -1, int(bar["t"])) if side > 0 else None
                model = (
                    "M2-C" if side < 0 else "M2-A" if support is not None else "M2-B"
                )
                key = f"{model}:{'support' if side < 0 else 'resistance'}:{line['a_t']}:{line['b_t']}:{end}"
                if key in self._setups:
                    continue
                target = _structural_target(prefix, side, float(bar["c"]))
                setup = _Setup(model, side, key, line, end, float(bar["c"]), target)
                self._setups[key] = setup
                if extension > FIRST_LEG_MAX_PCT:
                    setup.stage = "cancel"
                    events.append(
                        _event(
                            setup,
                            "cancel",
                            end,
                            f"First break closes {extension:.3f}% from 4H line {at_end:.8g}; exceeds 8% no-chase limit.",
                        )
                    )
                else:
                    events.append(
                        _event(
                            setup,
                            "watch",
                            end,
                            f"Confirmed 4H close {bar['c']:.8g} crossed the {('descending resistance' if side > 0 else 'rising support')} line at {at_end:.8g}; first-leg distance {extension:.3f}%, wait for a retest.",
                        )
                    )
            self._last_h4_end = end
        if h4:
            self._last_h4_end = max(
                self._last_h4_end or int(h4[0]["end"]), min(now, int(h4[-1]["end"]))
            )

    def _advance(self, setup: _Setup, bar: dict[str, Any]) -> dict[str, Any] | None:
        end = int(bar["end"])
        at_end = _price(setup.line, end)
        if at_end is None:
            return None
        close = float(bar["c"])
        rv = _rv(bar)
        if setup.stage == "watch":
            back_inside = close < at_end if setup.side > 0 else close > at_end
            if back_inside:
                setup.stage = "cancel"
                return _event(
                    setup,
                    "cancel",
                    end,
                    f"15m close {close:.8g} returned inside the broken 4H line {at_end:.8g}; fakeout invalidates the setup.",
                )
            touched = (
                float(bar["l"]) <= at_end
                if setup.side > 0
                else float(bar["h"]) >= at_end
            )
            if (
                touched
                and close * setup.side >= at_end * setup.side
                and rv is not None
                and rv < 1.0
            ):
                setup.stage = "retest"
                setup.retest_end = end
                setup.base_high, setup.base_low = float(bar["h"]), float(bar["l"])
                if rv is not None:
                    setup.base_rv.append(rv)
                return _event(
                    setup,
                    "retest",
                    end,
                    f"Low-volume 15m retest held the 4H line {at_end:.8g}; H/L {bar['h']:.8g}/{bar['l']:.8g}, close {close:.8g}, rv20 {rv:.3f}. Visual base quality remains for review.",
                )
            return None

        back_inside = close < at_end if setup.side > 0 else close > at_end
        if back_inside:
            setup.stage = "cancel"
            return _event(
                setup,
                "cancel",
                end,
                f"15m close {close:.8g} lost the held 4H line {at_end:.8g} after retest; setup invalidated.",
            )
        assert setup.base_high is not None and setup.base_low is not None
        threshold = setup.base_high if setup.side > 0 else setup.base_low
        mean_rv = fmean(setup.base_rv) if setup.base_rv else None
        expanded = rv is not None and rv > 1.0 and (mean_rv is None or rv > mean_rv)
        broke_base = close > threshold if setup.side > 0 else close < threshold
        if (
            end > (setup.retest_end or end)
            and broke_base
            and expanded
            and len(setup.base_rv) >= 2
        ):
            setup.stage = "review"
            stop = setup.base_low if setup.side > 0 else setup.base_high
            volume_note = (
                f"rv20 {rv:.3f} > base mean {mean_rv:.3f}"
                if mean_rv is not None
                else f"rv20 {rv:.3f} expanded"
            )
            return _event(
                setup,
                "review",
                end,
                f"Independent 15m close {close:.8g} broke the prior base extreme {threshold:.8g} on {volume_note}; retest structure stop {stop:.8g} and prior macro extreme {setup.target if setup.target is not None else 'unavailable'} are raw chart levels.",
                msb=threshold,
                stop=stop,
                target=setup.target,
            )
        setup.base_high = max(setup.base_high, float(bar["h"]))
        setup.base_low = min(setup.base_low, float(bar["l"]))
        if rv is not None:
            setup.base_rv.append(rv)
        return None


def _structural_target(
    bars: list[dict[str, Any]], side: int, entry: float
) -> float | None:
    values = [float(bar["h"] if side > 0 else bar["l"]) for bar in bars]
    eligible = (
        [value for value in values if value > entry]
        if side > 0
        else [value for value in values if value < entry]
    )
    return (max(eligible) if side > 0 else min(eligible)) if eligible else None


def _event(
    setup: _Setup, stage: str, end: int, reason: str, **levels: float | None
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "model": setup.model,
        "side": setup.side,
        "stage": stage,
        "key": setup.key,
        "reason": reason,
        "end": end,
    }
    event.update({name: value for name, value in levels.items() if value is not None})
    return event
