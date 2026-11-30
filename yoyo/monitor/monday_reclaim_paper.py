"""Paper trading of the Monday 1.618 limit-reclaim v2 rule (owner 2026-10-25).

Owner: monitor the strategy in the signal center as simulated live trading, a
60m confirmation track (recommended) and an isolated 5m research track, both
resting the limit at the 1.618. Rules follow the v2 description
(https://app.notion.com/p/4048856479af81d3bfc5c73c26ed7e35) and the backtests
in experiments/active/exp-monday-limit-reclaim-*:
  fill   = first live weekly-side touch of the 1.618 from MondayFibService
           (OKX USDT swaps, NY Monday range), at the level, maker fee;
  target = resting limit at the near Monday edge, maker fee;
  confirm= close of the m-minute candle after the touch candle (OKX REST bar):
           strictly back inside the 1.618 arms a stop at the entry, otherwise
           exit at that close (taker);
  score  = frozen logistic model (monday_reclaim_score.json, copied from
           exp-monday-limit-reclaim-recent-20261025-v1, fitted on fills before
           2025-01-01); only the top 40 percent (score >= threshold) enters the
           track account, every signal is still tracked as a shadow position;
  sizing = 1000 USDT per track, 10 percent of realized equity per trade, open
           notional <= 1x equity.
Features are scored at the touch 5m close as in the backtest (owner 2026-10-31,
below). Within one 1m update a stop beats a target; the fill minute can only
reach the target if it closes beyond it. Live features come from OKX, the model from Binance history, and
cluster24 counts OKX symbols, so the score is approximate. No account, key or
order endpoint is used.

Owner 2026-10-25: manual partial/full paper closes keep an immutable entry,
realize tranches at a fresh public quote and serialize with automatic exits.

Owner 2026-10-26: a separate v3 track (API key "v3", frozen in
monday_reclaim_v3.json) runs next to v2 with its own 1000 USDT: 60m
confirmation, entries only at score >= 0.5, target range 0.618 for scores
0.5-0.6 and the opposite 1.618 from 0.6, a resting -30 percent backstop from
the fill until the confirmation (a reclaim replaces it with the entry stop),
and notional linear in score. Lower scores are kept as v3 shadow rows with the
near target. Intrabar order as in the backtest: in any minute, the backstop or
breakeven stop beats a target, and the fill minute's extreme counts against the
backstop.

Owner 2026-10-26 (exp-monday-limit-be-scalein-compare-20261026-v1): every track
moves its breakeven to entry +0.17 percent (fees and slippage) for confirmations
decided from now on; a reclaim close that has not cleared that price exits at
the close ("reclaimed_inside_be"). A separate "v3add" account (own 1000 USDT)
runs v3 plus, for scores >= 0.6, an equal-notional add resting 5 percent beyond
the entry from the fill until the parent's confirmation close. The add shares
the parent's reclaim test (parent entry), breakeven price, backstop and target;
it is cancelled if the parent closes first, except when the parent's backstop
fires in the minute that also reaches the add (the add filled on the way).

Owner 2026-10-26 (booklet spike-HW v1, exp-monday-limit-spike-hw-20261026-v1): a fifth account "spike" (own
1000 USDT) takes score >= 0.6 touches whose 15m EMA order score is >= 3 (EMA 8/13/21/34/55, ewm adjust=False,
on 15m candles closed before the touch's 5m bar, side-aligned as in yoyo.data.indicators); near Monday edge
target, 60m confirmation, -18 percent backstop until the confirmation, breakeven +0.17 percent; 10 slots at 5x:
margin = realized equity / 10, notional = 5 x margin, at most 10 open, a loss never exceeds the margin (the stop
sits inside the 19 percent liquidation distance; liquidation itself is not simulated). Score >= 0.6 touches that
fail the order filter or find no free slot are kept as shadow rows. Every signal stores its EMA order score.

Owner 2026-10-27 (profit lock, exp-monday-limit-be-lock-compare-20261027-v1): a sixth account "v3lock" (own
1000 USDT) runs the v3 rule unchanged except that a reclaim moves its stop to entry +0.5 percent instead of
+0.17 percent; a reclaim close short of that price exits at the close. It runs next to v3 as a forward check:
in sample the lock raised the v3 win rate from 34-40 to 66-73 percent with the same mean.

Owner 2026-10-27 (high-payoff version, exp-monday-limit-langlang-20261027-v1 / exp-monday-limit-pyramid-20261027-v1):
a seventh account "allin3" takes score >= 0.6 touches with the opposite 1.618 target, 60m confirmation, a -30 percent
backstop until the confirmation and breakeven +0.17 percent, all-in at 3x: margin = realized equity, notional = 3 x
margin, one position at a time (later touches are "busy" shadow rows), a loss never exceeds the margin. As in the
sizing replay, a close that leaves the account below 100 USDT is a blow-up: the rest counts as lost, a new 1000 USDT
stake starts and the stake count rises; progress is equity / (1000 x stakes). A backstop at 3x already loses about 90
percent, so liquidation (about -33 percent) is not simulated separately.

Owner 2026-10-27 (exp-monday-limit-return-opt-20261027-v2, the fixed slot simulator): an eighth account "v3add20" runs the
v3add rule (v3 entries, targets, backstop and breakeven, plus the -5 percent add from score 0.6) with margin = realized
equity / 20 per leg at 3x: notional = 3 x margin, at most 20 funded legs open, margin in use <= equity, every fill
compounds. A leg that finds no slot or margin is a shadow row (parent) or a cancelled add; a loss never exceeds the margin.

Owner 2026-10-31: the paper accounts and every displayed score follow the original backtest, lookahead included. The
backtest ledger reads vol_ratio, liquidity and toward24 at the touch 5m bar itself (exp-monday-limit-score-leak-audit-
20261027-v1), so a live touch is stored as "pending_score" and scored once that bar has closed. The accounts then
open exactly as the backtest books them, filled at the 1.618 in the touch minute, and the completed 1m candles from
the touch to the scoring time are replayed before live quotes resume. These accounts are therefore not executable
orders: they forward-track the backtest. Rows scored before this change keep their pre-touch score (score_basis NULL).

Owner 2026-11-01 (exp-monday-limit-close-survivor-paths-20261101-v5 / -v6, "接入这两个 ... 能实盘的要用live-开头"):
two accounts "live-wick6x3" and "live-wick3x3" (own 1000 USDT each) enter at market at the touch 5m close, using only
facts known at that close: touch-close score >= 0.5, the bar closed still beyond the 1.618 (and short of the target),
having recovered < 0.6396 of the excursion past the level (side x (close - extreme) / side x (level - extreme) of the
5m bar), and less than 30 percent past the level. Near Monday edge target, stop 20 percent from the entry until the
60m confirmation, which compares the 1h close with the level (not the entry): back inside -> stop to the level
(no offset), else exit at that close. Margin = realized equity / 6 (or / 3) at 3x, at most 6 (3) open, margin in use
<= equity, a loss never exceeds the margin. Costs as the backtest: taker entry + 10bp, maker target, taker + 10bp on
other exits. "live-" names an executable rule; these are paper accounts and place no exchange orders.
Owner 2026-11-01 ("开一个观察账户", exp-monday-limit-close-score-boost-20261101-v1): a third account "live-wick6x3hi" is
live-wick6x3 except that a touch-close score >= 0.76 opens with 1.5 x the margin (still at most 6 open, margin in use
<= equity). The 0.76 line was read off 2025-2026 backtest trades (12 / 12 wins, none before 2025), so this account is a
forward observation of that sizing, not a validated rule.
Owner 2026-11-01 ("开观察账户", exp-monday-limit-close-beyond-filter-20261101-v1): a fourth account "live-wick3x3far" is
live-wick3x3 but only takes touches whose close is at least 1.5 percent past the level. The distance effect was noticed on
the backtest trades (post hoc), held in both periods and beat random same-size subsets; this account observes it forward.

Owner 2026-11-09 (exp-live-wick-shallow-midpoint-20261109-v1): a fifth account "live-wick6x3mid" (track 8260)
keeps the original score, E20 stop, survivor/reclaim rules, and 6 slots x 3 sizing. Its target is range_0.5 (the NY
Monday high-low midpoint) only when the touch close is strictly 0 < beyond_pct < 1.5, where beyond_pct retains the raw
1.618 level as its denominator; otherwise the target stays at the near Monday edge. The 1.5 boundary is inclusive on
the near-edge side. This post-hoc cut is a forward observation only, starts with 1000 USDT when enabled, and never
imports historical account equity or pre-activation touches.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
import json
from functools import wraps
import uuid
import math
from pathlib import Path
import queue
import sqlite3
import threading
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from yoyo.data.candle_hub import validate

MODEL = Path(__file__).with_name("monday_reclaim_score.json")
V3 = Path(__file__).with_name("monday_reclaim_v3.json")
TRACKS = (60, 5)
V3_TRACK = 1060  # internal id of the v3 rule; API key "v3"
V3ADD_TRACK, V3ADD_LEG = 2060, 2061  # v3 + scale-in account and its add legs; API key "v3add"
CONFIRM = {60: 60, 5: 5, V3_TRACK: 60, V3ADD_TRACK: 60, V3ADD_LEG: 60}
BE_OFFSET_BP = 17.0
ADD = dict(from_score=.6, drawdown_pct=5.)
ACCOUNT = {V3ADD_LEG: V3ADD_TRACK}
SPIKE_TRACK = 3060  # spike-HW v1 account; API key "spike"
CONFIRM[SPIKE_TRACK] = 60
SPIKE = dict(min_score=.6, min_order=3, backstop_pct=18., slots=10, leverage=5.)
V3LOCK_TRACK = 4060  # v3 with a +0.5 percent profit lock at the reclaim; API key "v3lock"
CONFIRM[V3LOCK_TRACK] = 60
V3LOCK = dict(breakeven_offset_bp=50.)
ALLIN3_TRACK = 5060  # all-in 3x high-payoff account; API key "allin3"
CONFIRM[ALLIN3_TRACK] = 60
ALLIN3 = dict(min_score=.6, backstop_pct=30., leverage=3., blowup_below=100.)
LIVE_ALLIN3_TRACK = 7060  # Separate pre-touch paper account; never exchange orders.
CONFIRM[LIVE_ALLIN3_TRACK] = 60
WICK6_TRACK, WICK3_TRACK = 8060, 9060  # touch-close market entries; API keys "live-wick6x3" / "live-wick3x3"
WICK6HI_TRACK = 8160  # live-wick6x3 with 1.5 x margin from score 0.76; API key "live-wick6x3hi"
WICK3FAR_TRACK = 9160  # live-wick3x3 only when the close is >= 1.5 percent past the level; API key "live-wick3x3far"
WICK6MID_TRACK = 8260  # live-wick6x3 with a midpoint target for shallow closes; API key "live-wick6x3mid"
WICK_TRACKS = (WICK6_TRACK, WICK3_TRACK, WICK6HI_TRACK, WICK3FAR_TRACK, WICK6MID_TRACK)
LIVE_TRACKS = (LIVE_ALLIN3_TRACK,)+WICK_TRACKS  # live- accounts named in TG / Bark notifications
CONFIRM[WICK6_TRACK] = CONFIRM[WICK3_TRACK] = CONFIRM[WICK6HI_TRACK] = CONFIRM[WICK3FAR_TRACK] = 60
CONFIRM[WICK6MID_TRACK] = 60
WICK = dict(min_score=.5, max_recovery=0.6395668107499273, max_beyond_pct=30., stop_pct=20., leverage=3.)
WICK_SLOTS = {WICK6_TRACK: 6, WICK3_TRACK: 3, WICK6HI_TRACK: 6, WICK3FAR_TRACK: 3, WICK6MID_TRACK: 6}
WICK_BOOST = {WICK6HI_TRACK: dict(boost_from_score=.76, boost=1.5), WICK3FAR_TRACK: dict(min_beyond_pct=1.5)}
WICK6MID_MIN_BEYOND_PCT, WICK6MID_MAX_BEYOND_PCT = 0., 1.5
WICK_MIDPOINT = {WICK6MID_TRACK: dict(midpoint_min_beyond_pct=WICK6MID_MIN_BEYOND_PCT,
                                      midpoint_max_beyond_pct=WICK6MID_MAX_BEYOND_PCT,
                                      target_rule="shallow_ny_monday_midpoint")}
V3ADD20_TRACK, V3ADD20_LEG = 6060, 6061  # v3add with margin = equity / 20 at 3x and its add legs; API key "v3add20"
CONFIRM[V3ADD20_TRACK] = CONFIRM[V3ADD20_LEG] = 60
ACCOUNT[V3ADD20_LEG] = V3ADD20_TRACK
V3ADD20 = dict(ADD, slots=20, leverage=3.)
LEGS = {V3ADD_TRACK: V3ADD_LEG, V3ADD20_TRACK: V3ADD20_LEG}
KEYS = {V3_TRACK: "v3", V3ADD_TRACK: "v3add", SPIKE_TRACK: "spike", V3LOCK_TRACK: "v3lock", ALLIN3_TRACK: "allin3",
        V3ADD20_TRACK: "v3add20", LIVE_ALLIN3_TRACK: "live-allin3", WICK6_TRACK: "live-wick6x3",
        WICK3_TRACK: "live-wick3x3", WICK6HI_TRACK: "live-wick6x3hi", WICK3FAR_TRACK: "live-wick3x3far",
        WICK6MID_TRACK: "live-wick6x3mid"}
POSITION_SCORES = ("CASE WHEN p.track=7060 THEN ls.score ELSE s.score END AS score, s.ema_order, "
                   "CASE WHEN p.track=7060 THEN 'pre_touch' ELSE s.score_basis END AS score_basis")
SCORE_JOIN = " LEFT JOIN signals s ON s.id=p.signal_id LEFT JOIN live_scores ls ON ls.signal_id=p.signal_id "
EMA_SPANS = (8, 13, 21, 34, 55)
MAKER_BP, TAKER_BP, SLIP_BP = 2.0, 5.0, 10.0
START_EQUITY, FRACTION, GROSS = 1000.0, 0.10, 1.0
EXCLUDE = {"BTC", "ETH", "XAU", "XAG", "PAXG", "XAUT"}
MANUAL_QUOTE_MAX_MS = 15_000
MIN5, HOUR, DAY = 300_000, 3_600_000, 86_400_000
SCORE_GRACE_MS, SCORE_GIVEUP_MS = 2_000, 30*60_000  # first try / give up, measured from the touch 5m close
SHANGHAI = ZoneInfo("Asia/Shanghai")
FUNDED_OPEN_SIGNAL = ("held.stage IN ('pending_confirm','breakeven') AND held.fill_ms>0 AND held.entry>0 "
                      "AND held.taken=1 AND held.notional>0 "
                      "AND COALESCE(held.remaining_notional,held.notional)>0")


def shanghai_day_start_ms(now_ms):
    """Return the start of the timestamp's calendar day in Asia/Shanghai."""
    local = datetime.fromtimestamp(now_ms / 1000, SHANGHAI)
    return int(local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()) * 1000


def serialized(method):
    """Quote exits, confirmation and manual reductions share one writer lock."""
    @wraps(method)
    def call(self, *args, **kwargs):
        with self.write_lock:
            return method(self, *args, **kwargs)
    return call


def track_key(track):
    return KEYS.get(account(track), str(track))


def track_id(key):
    return {v: k for k, v in KEYS.items()}.get(str(key)) or int(key)


def ema_order(m15, side, candle_ms):
    """Side-aligned count of ordered EMA pairs on the last 15m candle closed before the touch's 5m bar."""
    touch_bar = candle_ms//MIN5*MIN5
    closes = [b[4] for b in m15 if b[0]+3*MIN5 <= touch_bar]
    if len(closes) < 200:
        raise ValueError("short_history")
    last = []
    for span in EMA_SPANS:
        a, e = 2/(span+1), closes[0]
        for c in closes[1:]:
            e += a*(c-e)
        last.append(e)
    return sum((last[i] >= last[i+1]) if side == 1 else (last[i] <= last[i+1]) for i in range(4))


def account(track):
    return ACCOUNT.get(track, track)


def members(acct):
    return (acct, LEGS[acct]) if acct in LEGS else (acct,)


class ScoreNotReady(Exception):
    """The touch 5m bar is not closed on OKX yet, or its candles could not be read; retried until SCORE_GIVEUP_MS."""


class PaperCloseError(ValueError):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


class CloseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    percentage: float = Field(gt=0, le=100, strict=True, allow_inf_nan=False)
    expected_revision: int = Field(ge=0, strict=True)
    request_id: uuid.UUID


class ScoreModel:
    def __init__(self, path=MODEL):
        spec = json.loads(Path(path).read_text())
        self.features, self.mean, self.scale = spec["features"], spec["mean"], spec["scale"]
        self.coef, self.intercept, self.threshold = spec["coef"], spec["intercept"], spec["top40_threshold"]
        self.trained_before = spec["trained_before"]

    def score(self, x):
        z = self.intercept + sum(c*(x[f]-m)/s for f, c, m, s in zip(self.features, self.coef, self.mean, self.scale))
        return 1/(1+math.exp(-z))


def bars(raw, bar, now):
    """Sorted (ts, open, high, low, close, quote volume) rows from an OKX candle payload."""
    rows = validate(raw, bar, now)
    return [(int(ts), *(float(v) for v in r[1:5]), float(r[7])) for ts, r in sorted(rows.items(), key=lambda kv: int(kv[0]))]


def features(five, hourly, side, levels, touch_ms, opp_first, cluster24, at_touch_close=False):
    """Entry-time features with the backtest definitions (monday_limit_reclaim_patterns{,3}).

    at_touch_close=True matches the backtest ledger: vol_ratio (last 12 5m bars, hourly median base shifted one
    hour), liquidity (7 days of quote volume) and toward24 (close vs 288 bars earlier) end at the touch 5m bar
    itself, which must be in ``five`` and closed. bucket, approach and the rest never read the touch bar.
    False reads only bars closed before the touch bar (the earlier pre-touch paper score).
    """
    touch_bar = touch_ms//MIN5*MIN5
    pre = [b for b in five if b[0] < touch_bar]
    end = touch_bar+MIN5 if at_touch_close else touch_bar
    upto = pre+[b for b in five if b[0] == touch_bar] if at_touch_close else pre
    hours = [b for b in hourly if b[0]+HOUR <= end]
    high, low = levels["high"], levels["low"]
    level = levels["lower"] if side == 1 else levels["upper"]
    if at_touch_close and len(upto) != len(pre)+1:
        raise ValueError("touch_bar_missing")
    if len(pre) < 289 or len(hours) < 169:
        raise ValueError("short_history")
    tr = [max(h-l, abs(h-pre[i-1][4]), abs(l-pre[i-1][4])) for i, (_, _, h, l, _, _) in enumerate(pre[-14:], len(pre)-14)]
    vol = sum(tr)/14/pre[-1][4]
    last_hour = sum(b[5] for b in upto[-12:])
    base = sorted(b[5] for b in hours[-169:-1])
    median = (base[83]+base[84])/2
    if at_touch_close:
        # Seven days ending at the touch close: whole hours before the touch hour, the touch hour's 5m bars so far,
        # minus the matching share of the oldest hour.
        start = touch_bar//HOUR*HOUR
        whole = [b for b in hourly if b[0]+HOUR <= start][-168:]
        if len(whole) < 168:
            raise ValueError("short_history")
        week_volume = sum(b[5] for b in whole)-(end-start)/HOUR*whole[0][5]+sum(b[5] for b in upto if b[0] >= start)
    else:
        week_volume = sum(b[5] for b in hours[-168:])
    edge = low if side == 1 else high
    crossed = [b[0] for b in hours if b[0] >= levels["end"] and b[0] < (five[0][0] if five else touch_bar)
               and (b[3] <= edge if side == 1 else b[2] >= edge)]
    crossed += [b[0] for b in five if levels["end"] <= b[0] <= touch_bar and (b[3] <= edge if side == 1 else b[2] >= edge)]
    if not crossed:
        raise ValueError("edge_cross_unknown")
    monday_close = next(b[4] for b in hourly if b[0] == levels["end"]-HOUR)
    pos = (monday_close-low)/(high-low)
    return dict(bucket=math.floor(math.log2(vol)*4), log_vol_ratio=math.log(max(last_hour/median, .05)) if median > 0 else math.log(.05),
                log_approach=math.log1p(max(0., (touch_bar-min(crossed))/60_000)), opp_first=int(opp_first),
                monday_close_side=(1-pos) if side == 1 else pos,
                log_liquidity=math.log10(max(week_volume/7, 1e4)),
                toward24=-side*100*(upto[-1][4]/upto[-289][4]-1), cluster24=float(cluster24), side=float(side),
                range_pct=100*(high-low)/level)


def settle(side, entry, exit_price, reason):
    gross = side*(exit_price-entry)/entry*1e4
    fee = MAKER_BP+(MAKER_BP if reason == "target" else TAKER_BP)
    return gross, fee, gross-fee, gross-fee-(0. if reason == "target" else SLIP_BP)


def settle_market(side, entry, exit_price, reason):
    """Market entry at the touch close: taker entry + 10bp, maker target, taker + 10bp otherwise (net = net_slip)."""
    gross = side*(exit_price-entry)/entry*1e4
    fee = TAKER_BP+(MAKER_BP if reason == "target" else TAKER_BP)
    net = gross-fee-SLIP_BP-(0. if reason == "target" else SLIP_BP)
    return gross, fee, net, net


def wick_entry(side, level, target, bar):
    """Touch 5m bar (open_ms, o, h, l, c) -> (close, recovery, beyond_pct) or the reason it is not an entry."""
    close = bar[4]
    extreme = bar[3] if side == 1 else bar[2]
    past = side*(level-extreme)
    if not past > 0:
        return None, "no_excursion"
    recovery = side*(close-extreme)/past
    beyond = 100*side*(level-close)/level
    if not side*(close-level) < 0:
        return None, "closed_inside"
    if not side*(target-close) > 0:
        return None, "target_passed"
    if not recovery < WICK["max_recovery"]:
        return None, "recovered"
    if not beyond < WICK["max_beyond_pct"]:
        return None, "collapse"
    return dict(close=close, recovery=recovery, beyond_pct=beyond), None


def shallow_wick_beyond(side, level, close):
    """Strict 0 < beyond < 1.5% using decimal prices and the raw 1.618 level denominator."""
    level, close = Decimal(str(level)), Decimal(str(close))
    if level <= 0:
        return False
    past = Decimal(str(side)) * (level-close)
    scaled_past = Decimal("100")*past
    return (scaled_past > Decimal(str(WICK6MID_MIN_BEYOND_PCT))*level
            and scaled_past < Decimal(str(WICK6MID_MAX_BEYOND_PCT))*level)


def wick_account_target(track, levels, side, level, close):
    """Return the account's target: shallow live-wick6x3mid entries use Monday range_0.5; others use the near edge."""
    near = levels["low"] if side == 1 else levels["high"]
    if track == WICK6MID_TRACK and shallow_wick_beyond(side, level, close):
        return levels["low"] + .5 * (levels["high"] - levels["low"])
    return near


class ReclaimPaper:
    def __init__(self, runtime, fib, model_path=MODEL, v3_path=V3, enable_v3=True, enable_v3add=True, enable_spike=True,
                 enable_v3lock=True, enable_allin3=True, enable_v3add20=True, score_basis="touch_close",
                 enable_live_allin3=False, enable_live_wick=False):
        if score_basis not in ("touch_close", "pre_touch"):
            raise ValueError("score_basis must be 'touch_close' or 'pre_touch'")
        self.score_basis = score_basis
        self.write_lock = threading.RLock()
        self.fib, self.client, self.model = fib, fib.client, ScoreModel(model_path)
        # Owner 2026-11-08: separately booked accounts shown on the same page (live-breadth). Each provides
        # paper_track / paper_analytics / paper_history; this engine never writes their ledgers.
        self.extra_accounts = {}
        self.v3 = json.loads(Path(v3_path).read_text()) if enable_v3 else None
        self.add = dict(ADD) if self.v3 and enable_v3add else None
        self.spike = dict(SPIKE) if enable_spike else None
        self.v3lock = dict(V3LOCK) if self.v3 and enable_v3lock else None
        self.allin = dict(ALLIN3) if enable_allin3 else None
        self.live_allin = dict(ALLIN3, score_basis="pre_touch", slippage_bp=SLIP_BP) if enable_live_allin3 else None
        self.add20 = dict(V3ADD20) if self.v3 and enable_v3add20 else None
        self.wick = {t: dict(WICK, slots=WICK_SLOTS[t], **WICK_BOOST.get(t, {}), **WICK_MIDPOINT.get(t, {}))
                     for t in WICK_TRACKS} if enable_live_wick else {}
        self.path = Path(runtime)/"monday-reclaim-paper.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.events = queue.Queue(maxsize=200_000)
        self.stop = threading.Event()
        self.thread = None
        self.watch = frozenset()
        self.error = None
        with self.db() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS signals (
                    id INTEGER PRIMARY KEY, week TEXT, symbol TEXT, side INTEGER, level REAL, target REAL,
                    high REAL, low REAL, candle_ms INTEGER, observed_ms INTEGER, status TEXT, score REAL,
                    taken INTEGER, features TEXT, error TEXT, UNIQUE(week, symbol, side));
                CREATE TABLE IF NOT EXISTS positions (
                    id INTEGER PRIMARY KEY, signal_id INTEGER, track INTEGER, symbol TEXT, side INTEGER,
                    entry REAL, target REAL, fill_ms INTEGER, decision_ms INTEGER, stage TEXT, be_from_ms INTEGER,
                    taken INTEGER, notional REAL, last_seen_ms INTEGER, exit_ms INTEGER, exit_price REAL,
                    reason TEXT, gross_bp REAL, fee_bp REAL, net_bp REAL, net_slip_bp REAL, pnl REAL,
                    note TEXT, UNIQUE(signal_id, track));
                CREATE TABLE IF NOT EXISTS exits (
                    id INTEGER PRIMARY KEY, position_id INTEGER NOT NULL, notional REAL NOT NULL,
                    exit_ms INTEGER NOT NULL, price REAL NOT NULL, reason TEXT NOT NULL,
                    gross_bp REAL, fee_bp REAL, net_bp REAL, net_slip_bp REAL, pnl REAL);
                CREATE TABLE IF NOT EXISTS manual_requests (
                    request_id TEXT PRIMARY KEY, position_id INTEGER, percentage REAL,
                    expected_revision INTEGER, response TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS tracks (track INTEGER PRIMARY KEY, equity REAL, started_ms INTEGER);
                CREATE TABLE IF NOT EXISTS refills (
                    id INTEGER PRIMARY KEY, track INTEGER NOT NULL, ms INTEGER NOT NULL, position_id INTEGER,
                    equity_before REAL NOT NULL, equity_after REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS live_scores (
                    signal_id INTEGER PRIMARY KEY, status TEXT, score REAL, features TEXT, error TEXT, scored_ms INTEGER);
            """)
            if "stakes" not in {r["name"] for r in db.execute("PRAGMA table_info(tracks)")}:
                db.execute("ALTER TABLE tracks ADD COLUMN stakes INTEGER NOT NULL DEFAULT 1")
            columns = {r["name"] for r in db.execute("PRAGMA table_info(positions)")}
            for name, spec in {"remaining_notional": "REAL", "realized_pnl": "REAL NOT NULL DEFAULT 0",
                               "close_revision": "INTEGER NOT NULL DEFAULT 0", "manual_exit_ms": "INTEGER",
                               "backstop": "REAL", "be_price": "REAL", "parent_id": "INTEGER", "reclaim_ref": "REAL"}.items():
                if name not in columns:
                    db.execute(f"ALTER TABLE positions ADD COLUMN {name} {spec}")
            signal_columns = {r["name"] for r in db.execute("PRAGMA table_info(signals)")}
            for name, spec in {"ema_order": "INTEGER", "score_basis": "TEXT", "levels": "TEXT", "scored_ms": "INTEGER"}.items():
                if name not in signal_columns:
                    db.execute(f"ALTER TABLE signals ADD COLUMN {name} {spec}")
            db.executescript("""
                CREATE INDEX IF NOT EXISTS positions_track_stage_exit ON positions(track,stage,exit_ms DESC);
                CREATE INDEX IF NOT EXISTS positions_track_fill ON positions(track,fill_ms DESC,id DESC);
                CREATE INDEX IF NOT EXISTS exits_position_time ON exits(position_id,exit_ms,id);
                CREATE INDEX IF NOT EXISTS signals_candle ON signals(candle_ms DESC);
            """)
            db.execute("UPDATE positions SET remaining_notional=CASE WHEN stage='closed' THEN 0 ELSE notional END "
                       "WHERE remaining_notional IS NULL")
            if "realized_pnl" not in columns:
                db.execute("UPDATE positions SET realized_pnl=COALESCE(pnl,0) WHERE stage='closed'")
            for m in (TRACKS+((V3_TRACK,) if self.v3 else ())+((V3ADD_TRACK,) if self.add else ())+((SPIKE_TRACK,) if self.spike else ())
                      +((V3LOCK_TRACK,) if self.v3lock else ())+((ALLIN3_TRACK,) if self.allin else ())
                      +((V3ADD20_TRACK,) if self.add20 else ())+((LIVE_ALLIN3_TRACK,) if self.live_allin else ())
                      +tuple(self.wick)):
                db.execute("INSERT OR IGNORE INTO tracks (track,equity,started_ms) VALUES (?,?,?)", (m, START_EQUITY, self.client.clock()))
        self._refresh_watch()

    @contextmanager
    def db(self):
        db = sqlite3.connect(str(self.path), timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    # Listener interface used by MondayFibService: enqueue only, never block the stream.
    def on_touch(self, levels, symbol, side, price, observed_ms, candle_ms, source):
        if source == "live":
            self._put(("touch", dict(levels), symbol, side, price, observed_ms, candle_ms))

    def on_quote(self, symbol, quote):
        if symbol in self.watch:
            self._put(("quote", symbol, dict(quote)))

    def _put(self, item):
        try:
            self.events.put_nowait(item)
        except queue.Full:
            self.error = "event_queue_full"

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="reclaim-paper", daemon=True)
            self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=3)

    def _run(self):
        last_tick = last_catch = 0
        self._catch_up()
        while not self.stop.is_set():
            try:
                item = self.events.get(timeout=1)
                if item[0] == "touch":
                    self.handle_touch(*item[1:])
                else:
                    self.handle_quote(*item[1:])
            except queue.Empty:
                pass
            except Exception as err:
                self.error = f"{type(err).__name__}"
            now = self.client.clock()
            if now-last_tick >= 5000:
                last_tick = now
                try:
                    self.score_due(now)
                    self.decide(now)
                    if now-last_catch >= 120_000:
                        last_catch = now
                        self._catch_up()
                except Exception as err:
                    self.error = f"{type(err).__name__}"

    def _refresh_watch(self):
        with self.db() as db:
            self.watch = frozenset(r["symbol"] for r in db.execute("SELECT DISTINCT symbol FROM positions WHERE stage<>'closed'"))

    def _context(self, levels, symbol, side_text, candle_ms):
        other = "upper" if side_text == "lower" else "lower"
        with self.fib.book.db() as db:
            opp = db.execute("SELECT candle_ms FROM touches WHERE week=? AND symbol=? AND side=?",
                             (levels["week"], symbol, other)).fetchone()
            cluster = db.execute("SELECT COUNT(DISTINCT symbol) n FROM touches WHERE side=? AND symbol<>? "
                                 "AND candle_ms>=? AND candle_ms<?", (side_text, symbol, candle_ms-DAY, candle_ms)).fetchone()["n"]
        return bool(opp and opp["candle_ms"] < candle_ms), cluster

    def _score(self, levels, symbol, side_text, candle_ms, at_touch_close):
        """Frozen-model score and 15m EMA order of one touch: (status, score, taken, features, error, order).

        at_touch_close reads the touch 5m bar as the backtest does. It raises ScoreNotReady while OKX has not marked
        that bar closed or a candle read fails, so the caller retries; feature errors stay terminal.
        """
        side = 1 if side_text == "lower" else -1
        status, score, taken, feats, error, order = "scored", None, 0, None, None, None
        now = self.client.clock()

        def read(bar, **extra):
            try:
                raw = self.client.get("/api/v5/market/candles", {"instId": symbol, "bar": bar, "limit": "300", **extra})
                return raw, bars(raw, bar, now)
            except Exception as err:
                if at_touch_close:
                    raise ScoreNotReady(f"candles_unavailable: {type(err).__name__}") from err
                raise
        try:
            if at_touch_close:
                touch_bar = candle_ms//MIN5*MIN5
                raw, five = read("5m", after=str(touch_bar+MIN5))  # bars up to and including the touch bar
                if (validate(raw, "5m", now).get(touch_bar) or ["0"])[-1] != "1":
                    raise ScoreNotReady("touch_bar_unconfirmed")
            else:
                _, five = read("5m")
            _, hourly = read("1H")
            opp, cluster = self._context(levels, symbol, side_text, candle_ms)
            feats = features(five, hourly, side, levels, candle_ms, opp, cluster, at_touch_close)
            score = self.model.score(feats)
            taken = int(score >= self.model.threshold)
        except ScoreNotReady:
            raise
        except Exception as err:
            status, error = "feature_error", f"{type(err).__name__}: {err}"[:200]
        try:
            order = ema_order(read("15m")[1], side, candle_ms)
        except ScoreNotReady:
            raise
        except Exception:
            order = None
        return status, score, taken, feats, error, order

    @serialized
    def handle_touch(self, levels, symbol, side_text, price, observed_ms, candle_ms):
        side = 1 if side_text == "lower" else -1
        level = levels[side_text]
        target = levels["low"] if side == 1 else levels["high"]
        excluded = symbol.split("-")[0] in EXCLUDE
        if self.score_basis == "touch_close" and not excluded:
            # Scored by score_due once the touch 5m bar has closed, as the backtest scores it.
            with self.db() as db:
                cur = db.execute("INSERT OR IGNORE INTO signals (week,symbol,side,level,target,high,low,candle_ms,observed_ms,"
                           "status,taken,score_basis,levels) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (levels["week"], symbol, side, level, target, levels["high"], levels["low"], candle_ms,
                            observed_ms, "pending_score", 0, self.score_basis, json.dumps(levels)))
                sid = cur.lastrowid if cur.rowcount == 1 else None
            if sid is not None:
                self._open_live_touch(sid, levels, symbol, side_text, candle_ms)
            return
        status, score, taken, feats, error, order = (("excluded", None, 0, None, None, None) if excluded else
                                                     self._score(levels, symbol, side_text, candle_ms, False))
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute("INSERT OR IGNORE INTO signals (week,symbol,side,level,target,high,low,candle_ms,observed_ms,"
                             "status,score,taken,features,error,ema_order,score_basis,scored_ms) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (levels["week"], symbol, side, level, target, levels["high"], levels["low"], candle_ms,
                              observed_ms, status, score, taken, json.dumps(feats) if feats else None, error, order,
                              self.score_basis, self.client.clock()))
            if cur.rowcount != 1 or status == "excluded":
                return
            self._open_accounts(db, cur.lastrowid, levels, symbol, side, level, target, candle_ms, score, taken, order)
            sid = cur.lastrowid
        self._open_live_touch(sid, levels, symbol, side_text, candle_ms)
        self._refresh_watch()

    def _open_live_touch(self, sid, levels, symbol, side_text, candle_ms):
        """Freeze only pre-touch closed 5m/1h features; persist independently of the later touch-close score.

        Uses the frozen model and existing features(..., at_touch_close=False).
        No historical signals are backfilled when enabling this forward account.
        """
        if not self.live_allin:
            return
        status, score, _, feats, error, _ = self._score(levels, symbol, side_text, candle_ms, False)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute("INSERT OR IGNORE INTO live_scores VALUES (?,?,?,?,?,?)",
                             (sid, status, score, json.dumps(feats) if feats else None, error, self.client.clock()))
            if cur.rowcount == 1 and status == "scored" and score is not None and score >= self.live_allin["min_score"]:
                self._open_allin(db, sid, levels, symbol, 1 if side_text == "lower" else -1,
                                 levels[side_text], candle_ms, LIVE_ALLIN3_TRACK)
        self._refresh_watch()

    @serialized
    def score_due(self, now=None):
        """Score pending touches after their 5m bar closes, open the accounts at the touch, replay the gap.

        The 1m candles are read before the accounts open, so a failed read retries the whole step instead of letting
        a live quote advance past unreplayed minutes. After SCORE_GIVEUP_MS the touch is settled as a feature error or
        opened without the replay (_catch_up then replays from the touch minute).
        """
        now = self.client.clock() if now is None else now
        with self.db() as db:
            due = [dict(r) for r in db.execute("SELECT * FROM signals WHERE status='pending_score' AND candle_ms/?*?+?<=? "
                                               "ORDER BY candle_ms,id", (MIN5, MIN5, MIN5+SCORE_GRACE_MS, now))]
        for s in due:
            levels, symbol, candle_ms = json.loads(s["levels"]), s["symbol"], s["candle_ms"]
            late = self.client.clock() >= candle_ms//MIN5*MIN5+MIN5+SCORE_GIVEUP_MS
            try:
                result = self._score(levels, symbol, "lower" if s["side"] == 1 else "upper", candle_ms, True)
            except ScoreNotReady as err:
                if not late:
                    continue
                result = ("feature_error", None, 0, None, str(err), None)
            start = candle_ms//60_000*60_000
            try:
                at = self.client.clock()
                minutes = [b for b in bars(self.client.get("/api/v5/market/candles", {
                    "instId": symbol, "bar": "1m", "limit": str(min(300, (at-start)//60_000+2))}), "1m", at)
                    if b[0] >= start and b[0]+60_000 <= at]
            except Exception:
                if not late:
                    continue
                minutes = []
            touch_bar = self._touch_bar(symbol, candle_ms) if self.wick else None
            status, score, taken, feats, error, order = result
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                cur = db.execute("UPDATE signals SET status=?,score=?,taken=?,features=?,error=?,ema_order=?,scored_ms=? "
                                 "WHERE id=? AND status='pending_score'",
                                 (status, score, taken, json.dumps(feats) if feats else None, error, order,
                                  self.client.clock(), s["id"]))
                if cur.rowcount != 1:
                    continue
                self._open_accounts(db, s["id"], levels, symbol, s["side"], s["level"], s["target"], candle_ms, score, taken, order)
                if status == "scored":
                    self._open_wick(db, s["id"], levels, symbol, s["side"], s["level"], candle_ms, score, touch_bar)
            for ts, _, h, l, c, _ in minutes:
                self.decide(ts, symbol)  # confirmations due before this minute, as in _catch_up
                self.handle_quote(symbol, {"candle_ms": ts, "high": h, "low": l, "price": c},
                                  skip_live=True)
        self._refresh_watch()

    def _open_accounts(self, db, sid, levels, symbol, side, level, target, candle_ms, score, taken, order):
        """Book one scored touch in every account, filled at the 1.618 in the touch minute."""
        for m in TRACKS:
            step = m*60_000
            decision = candle_ms//step*step+2*step
            notional, note = 0., None
            if taken:
                equity = db.execute("SELECT equity FROM tracks WHERE track=?", (m,)).fetchone()["equity"]
                opened = db.execute("SELECT COALESCE(SUM(COALESCE(remaining_notional,notional)),0) s FROM positions WHERE track=? AND stage<>'closed' "
                                    "AND taken=1", (m,)).fetchone()["s"]
                notional = max(0., min(FRACTION*equity, GROSS*equity-opened))
                if notional <= 0:
                    note = "no_capacity"
            db.execute("INSERT INTO positions (signal_id,track,symbol,side,entry,target,fill_ms,decision_ms,stage,"
                       "taken,notional,last_seen_ms,note,remaining_notional) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (sid, m, symbol, side, level, target, candle_ms, decision, "pending_confirm",
                        int(taken and notional > 0), notional, candle_ms, note, notional))
        if self.v3:
            self._open_v3(db, sid, levels, symbol, side, level, candle_ms, score)
        for acct, add in ((V3ADD_TRACK, self.add), (V3ADD20_TRACK, self.add20)):
            if not add:
                continue
            pid, notional, target3, decision3, backstop3 = self._open_v3(db, sid, levels, symbol, side, level, candle_ms, score, acct)
            if notional > 0 and score is not None and score >= add["from_score"]:
                db.execute("INSERT INTO positions (signal_id,track,symbol,side,entry,target,fill_ms,decision_ms,stage,taken,"
                           "notional,last_seen_ms,note,remaining_notional,backstop,parent_id,reclaim_ref) "
                           "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (sid, LEGS[acct], symbol, side, level*(1-side*add["drawdown_pct"]/100), target3, candle_ms,
                            decision3, "pending_fill", 0, 0., candle_ms, "add_pending", 0., backstop3, pid, level))
        if self.v3lock:
            self._open_v3(db, sid, levels, symbol, side, level, candle_ms, score, V3LOCK_TRACK)
        if self.spike and score is not None and score >= self.spike["min_score"]:
            self._open_spike(db, sid, symbol, side, level, target, candle_ms, order)
        if self.allin and score is not None and score >= self.allin["min_score"]:
            self._open_allin(db, sid, levels, symbol, side, level, candle_ms)

    def touch_scores_for_week(self, week):
        """Index persisted market-event scores by the original FibBook identity."""
        with self.db() as db:
            return {(r["symbol"], "lower" if r["side"] == 1 else "upper", r["candle_ms"], r["observed_ms"]):
                    (r["score"], r["score_basis"] or "pre_touch") for r in db.execute(
                        "SELECT symbol,side,candle_ms,observed_ms,score,score_basis FROM signals "
                        "WHERE week=? AND status='scored'", (week,))}

    def event_processing(self, event):
        """Return saved primary entry decisions for one exact touch, across paper accounts."""
        side = 1 if event["side"] == "lower" else -1
        with self.db() as db:
            db.execute("BEGIN")
            signal = db.execute(
                "SELECT s.id,s.status,s.score,s.score_basis,s.observed_ms,s.candle_ms,"
                "ls.score AS pre_score FROM signals s LEFT JOIN live_scores ls "
                "ON ls.signal_id=s.id AND ls.status='scored' WHERE s.week=? AND s.symbol=? AND s.side=?",
                (event["week"], event["symbol"], side)).fetchone()
            status = signal["status"] if signal else "no_record"
            if signal and any(signal[k] != event[k] for k in ("candle_ms", "observed_ms")):
                signal = None
                status = "identity_mismatch"
            entries = db.execute(
                "SELECT t.track,p.id,p.stage,p.taken,p.notional,p.note FROM tracks t "
                "LEFT JOIN positions p ON p.track=t.track AND p.signal_id=? ORDER BY t.track",
                (signal["id"] if signal else None,)).fetchall()
        accounts = []
        for row in entries:
            outcome = "no_record"
            if row["id"] is not None:
                if row["stage"] == "pending_fill":
                    outcome = "pending_fill"
                else:
                    outcome = "funded" if row["taken"] and (row["notional"] or 0) > 0 else "shadow"
            accounts.append(dict(track=track_key(row["track"]), status=outcome,
                                 position_id=row["id"], stage=row["stage"], note=row["note"]))
        return dict(status="recorded" if status == "scored" else status,
                    score=signal["score"] if signal else None,
                    score_basis=(signal["score_basis"] or "pre_touch") if signal else None,
                    pre_touch_score=signal["pre_score"] if signal else None, accounts=accounts)

    def saved_position(self, track, position_id):
        """Fetch one exact simulated position, including closes outside the recent page."""
        if track in self.extra_accounts and hasattr(self.extra_accounts[track], "saved_position"):
            return self.extra_accounts[track].saved_position(position_id)
        if track not in {"5", "60", *KEYS.values()}:
            return None
        with self.db() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT p.*, " + POSITION_SCORES +
                             ", CASE WHEN p.track=7060 THEN ls.features ELSE s.features END AS _features"
                             " FROM positions p" + SCORE_JOIN + " WHERE p.id=?", (position_id,)).fetchone()
            if row is None or track_key(row["track"]) != track:
                return None
            position = dict(row)
            features = position.pop("_features")
            position["features"] = json.loads(features) if features else None
            position["exits"] = [dict(leg) for leg in db.execute(
                "SELECT * FROM exits WHERE position_id=? ORDER BY exit_ms,id", (position_id,))]
            return position

    def notification_score(self, event):
        """Read the persisted score for this exact FibBook touch identity.

        Identity is the NY week, symbol, side, candle timestamp, and observation
        timestamp. A missing signal row, or a ``pending_score`` row whose touch
        5m bar has not been scored yet, returns ``None``. A row with mismatched timestamps is
        terminal as ``identity_mismatch``; stored ``feature_error`` and
        ``excluded`` statuses are returned as terminal rows with their raw
        score (normally ``None``). This method never recomputes a score or
        mutates the paper ledger.
        """
        if not isinstance(event, dict):
            raise ValueError("event must be a FibBook touch dictionary")
        side_text = event.get("side")
        if side_text not in ("lower", "upper"):
            raise ValueError("side must be 'lower' or 'upper'")
        try:
            week = event["week"]
            symbol = event["symbol"]
            candle_ms = event["candle_ms"]
            observed_ms = event["observed_ms"]
        except KeyError as err:
            raise ValueError(f"missing touch identity field: {err.args[0]}") from err

        side = 1 if side_text == "lower" else -1
        with self.db() as db:
            row = db.execute(
                "SELECT id,status,score,candle_ms,observed_ms FROM signals "
                "WHERE week=? AND symbol=? AND side=?",
                (week, symbol, side),
            ).fetchone()
            live = db.execute("SELECT status,score FROM live_scores WHERE signal_id=?", (row["id"],)).fetchone() if row else None
            # live- accounts booked on this touch (live-allin3 at the touch, live-wick at its 5m close, same transaction
            # as the score), so one notification can name them all.
            entries = db.execute(f"SELECT track,taken,note FROM positions WHERE signal_id=? AND track IN ({','.join('?'*len(LIVE_TRACKS))})",
                                 (row["id"], *LIVE_TRACKS)).fetchall() if row else []
        if row is None or row["status"] == "pending_score" and row["candle_ms"] == candle_ms:
            return None
        if row["candle_ms"] != candle_ms or row["observed_ms"] != observed_ms:
            return {"status": "identity_mismatch", "score": None}
        result = {"status": row["status"], "score": row["score"]}
        if live and live["status"] == "scored":
            result["live_allin3_score"] = live["score"]
        thresholds = {}
        if self.live_allin:
            thresholds["live-allin3"] = self.live_allin["min_score"]
        if self.wick:
            thresholds["live-wick"] = WICK["min_score"]
        if thresholds:
            result["live_thresholds"] = thresholds
        if entries or thresholds:
            result["live_entries"] = [dict(name=KEYS[r["track"]], taken=bool(r["taken"]), note=r["note"])
                                      for r in sorted(entries, key=lambda r: LIVE_TRACKS.index(r["track"]))]
        return result

    def _open_allin(self, db, sid, levels, symbol, side, level, candle_ms, track=ALLIN3_TRACK):
        """allin3 row: opposite 1.618 target, -30 percent backstop, notional = 3 x realized equity, one at a time."""
        a = self.live_allin if track == LIVE_ALLIN3_TRACK else self.allin
        target = levels["upper"] if side == 1 else levels["lower"]
        notional, note = 0., None
        if db.execute("SELECT COUNT(*) n FROM positions WHERE track=? AND stage<>'closed' AND taken=1", (track,)).fetchone()["n"]:
            note = "busy"
        else:
            equity = db.execute("SELECT equity FROM tracks WHERE track=?", (track,)).fetchone()["equity"]
            notional = max(0., equity*a["leverage"])
        decision = candle_ms//HOUR*HOUR+2*HOUR
        backstop = level*(1-side*a["backstop_pct"]/100)
        db.execute("INSERT INTO positions (signal_id,track,symbol,side,entry,target,fill_ms,decision_ms,stage,"
                   "taken,notional,last_seen_ms,note,remaining_notional,backstop) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (sid, track, symbol, side, level, target, candle_ms, decision, "pending_confirm",
                    int(notional > 0), notional, candle_ms, note, notional, backstop))

    def _refill(self, db, position_id, ms, track=ALLIN3_TRACK):
        """Below the blow-up line the rest counts as lost and a new 1000 USDT stake starts (as in the sizing replay)."""
        equity = db.execute("SELECT equity FROM tracks WHERE track=?", (track,)).fetchone()["equity"]
        config = self.live_allin if track == LIVE_ALLIN3_TRACK else self.allin
        if equity < config["blowup_below"]:
            db.execute("INSERT INTO refills (track,ms,position_id,equity_before,equity_after) VALUES (?,?,?,?,?)",
                       (track, ms, position_id, equity, START_EQUITY))
            db.execute("UPDATE tracks SET equity=?,stakes=stakes+1 WHERE track=?", (START_EQUITY, track))

    def _leverage(self, track):
        """Margin leverage of a slot whose loss is capped at its margin, else None."""
        if track == SPIKE_TRACK and self.spike:
            return self.spike["leverage"]
        if track == ALLIN3_TRACK and self.allin:
            return self.allin["leverage"]
        if track == LIVE_ALLIN3_TRACK and self.live_allin:
            return self.live_allin["leverage"]
        if track in self.wick:
            return self.wick[track]["leverage"]
        if account(track) == V3ADD20_TRACK and self.add20:
            return self.add20["leverage"]
        return None

    def _slot_notional(self, db, acct):
        """v3add20 leg size: margin = realized equity / slots at the leverage, if a slot and the margin are free."""
        a, tracks = self.add20, members(acct)
        equity = db.execute("SELECT equity FROM tracks WHERE track=?", (acct,)).fetchone()["equity"]
        row = db.execute(f"SELECT COUNT(*) n, COALESCE(SUM(COALESCE(remaining_notional,notional)),0) s FROM positions WHERE track IN "
                         f"({','.join('?'*len(tracks))}) AND stage<>'closed' AND taken=1", tracks).fetchone()
        margin = equity/a["slots"]
        if row["n"] >= a["slots"]:
            return 0., "no_slot"
        if margin <= 0 or row["s"]/a["leverage"]+margin > equity+1e-9:
            return 0., "no_capacity"
        return margin*a["leverage"], None

    def _touch_bar(self, symbol, candle_ms):
        """The completed OKX 5m candle holding the touch, as the backtest's touch bar; None if it cannot be read."""
        start, now = candle_ms//MIN5*MIN5, self.client.clock()
        try:
            rows = bars(self.client.get("/api/v5/market/candles", {"instId": symbol, "bar": "5m",
                                                                  "limit": str(min(300, (now-start)//MIN5+2))}), "5m", now)
        except Exception:
            return None
        hit = [b for b in rows if b[0] == start and b[0]+MIN5 <= now]
        return hit[0] if hit else None

    def _open_wick(self, db, sid, levels, symbol, side, level, candle_ms, score, bar):
        """live-wick rows: market entry at the touch 5m close when it is a survivor (see the module docstring)."""
        if not self.wick or score is None or score < WICK["min_score"]:
            return
        target = levels["low"] if side == 1 else levels["high"]
        facts, why = (None, "bar_missing") if bar is None else wick_entry(side, level, target, bar)
        if facts is None:
            return
        fill = candle_ms//MIN5*MIN5+MIN5
        decision = candle_ms//HOUR*HOUR+2*HOUR
        entry = facts["close"]
        backstop = entry*(1-side*WICK["stop_pct"]/100)
        for track, w in self.wick.items():
            if facts["beyond_pct"] < w.get("min_beyond_pct", 0.):
                continue
            # A newly enabled account starts at its own activation time and cannot
            # acquire pending touches observed before that point after a restart.
            if track == WICK6MID_TRACK:
                signal = db.execute("SELECT observed_ms FROM signals WHERE id=?", (sid,)).fetchone()
                started = db.execute("SELECT started_ms FROM tracks WHERE track=?", (track,)).fetchone()
                if signal is None or started is None or signal["observed_ms"] < started["started_ms"]:
                    continue
            account_target = wick_account_target(track, levels, side, level, facts["close"])
            notional, note = 0., None
            equity = db.execute("SELECT equity FROM tracks WHERE track=?", (track,)).fetchone()["equity"]
            row = db.execute("SELECT COUNT(*) n, COALESCE(SUM(COALESCE(remaining_notional,notional)),0) s FROM positions "
                             "WHERE track=? AND stage<>'closed' AND taken=1", (track,)).fetchone()
            margin = equity/w["slots"]*(w["boost"] if score >= w.get("boost_from_score", math.inf) else 1.)
            if row["n"] >= w["slots"]:
                note = "no_slot"
            elif margin <= 0 or row["s"]/w["leverage"]+margin > equity+1e-9:
                note = "no_capacity"
            else:
                notional = margin*w["leverage"]
            db.execute("INSERT INTO positions (signal_id,track,symbol,side,entry,target,fill_ms,decision_ms,stage,taken,notional,"
                       "last_seen_ms,note,remaining_notional,backstop,reclaim_ref) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (sid, track, symbol, side, entry, account_target, fill, decision, "pending_confirm", int(notional > 0), notional,
                        fill, note, notional, backstop, level))

    def _open_spike(self, db, sid, symbol, side, level, target, candle_ms, order):
        """spike-HW v1 row: near target, -18 percent backstop, margin = equity / slots at the given leverage."""
        sp = self.spike
        notional, note = 0., None
        if order is None:
            note = "order_missing"
        elif order < sp["min_order"]:
            note = f"order_{order}"
        else:
            busy = db.execute("SELECT COUNT(*) n FROM positions WHERE track=? AND stage<>'closed' AND taken=1", (SPIKE_TRACK,)).fetchone()["n"]
            if busy >= sp["slots"]:
                note = "no_slot"
            else:
                equity = db.execute("SELECT equity FROM tracks WHERE track=?", (SPIKE_TRACK,)).fetchone()["equity"]
                notional = max(0., equity/sp["slots"]*sp["leverage"])
        decision = candle_ms//HOUR*HOUR+2*HOUR
        backstop = level*(1-side*sp["backstop_pct"]/100)
        db.execute("INSERT INTO positions (signal_id,track,symbol,side,entry,target,fill_ms,decision_ms,stage,"
                   "taken,notional,last_seen_ms,note,remaining_notional,backstop) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (sid, SPIKE_TRACK, symbol, side, level, target, candle_ms, decision, "pending_confirm",
                    int(notional > 0), notional, candle_ms, note, notional, backstop))

    def _open_v3(self, db, sid, levels, symbol, side, level, candle_ms, score, track=V3_TRACK):
        """v3 row: score-dependent target, -30 percent backstop, notional linear in score."""
        v3, width = self.v3, levels["high"]-levels["low"]
        if score is not None and score >= v3["far_score"]:
            target = levels["upper"] if side == 1 else levels["lower"]
        elif score is not None and score >= v3["min_score"]:
            target = levels["low"]+.618*width if side == 1 else levels["high"]-.618*width
        else:
            target = levels["low"] if side == 1 else levels["high"]
        step = v3["confirm_minutes"]*60_000
        decision = candle_ms//step*step+2*step
        notional, note = 0., None
        if score is not None and score >= v3["min_score"] and track == V3ADD20_TRACK:
            notional, note = self._slot_notional(db, track)
        elif score is not None and score >= v3["min_score"]:
            sz = v3["sizing"]
            k = min(sz["fraction"]*(score-sz["cut"])/sz["mean_excess"], sz["cap"])
            equity = db.execute("SELECT equity FROM tracks WHERE track=?", (track,)).fetchone()["equity"]
            notional = max(0., min(k*equity, GROSS*equity-self._opened(db, track)))
            if notional <= 0:
                note = "no_capacity"
        backstop = level*(1-side*v3["backstop_pct"]/100)
        cur = db.execute("INSERT INTO positions (signal_id,track,symbol,side,entry,target,fill_ms,decision_ms,stage,"
                         "taken,notional,last_seen_ms,note,remaining_notional,backstop) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (sid, track, symbol, side, level, target, candle_ms, decision, "pending_confirm",
                          int(notional > 0), notional, candle_ms, note, notional, backstop))
        return cur.lastrowid, notional, target, decision, backstop

    def _opened(self, db, acct):
        tracks = members(acct)
        return db.execute(f"SELECT COALESCE(SUM(COALESCE(remaining_notional,notional)),0) s FROM positions WHERE track IN "
                          f"({','.join('?'*len(tracks))}) AND stage<>'closed' AND taken=1", tracks).fetchone()["s"]

    def _cancel_add(self, db, p, ms, reason):
        db.execute("UPDATE positions SET stage='closed',exit_ms=?,reason=?,taken=0,notional=0,remaining_notional=0,pnl=0 "
                   "WHERE id=? AND stage='pending_fill'", (ms, reason, p["id"]))

    def _try_fill_add(self, db, p, q):
        """Fill a resting add leg from one 1m update, or cancel it; returns the live row or None."""
        parent = db.execute("SELECT * FROM positions WHERE id=?", (p["parent_id"],)).fetchone()
        s = p["side"]
        reached = (q["low"] <= p["entry"]) if s == 1 else (q["high"] >= p["entry"])
        if q["candle_ms"] < p["fill_ms"]//60_000*60_000:
            return None
        if parent is None or parent["stage"] == "closed":
            # The parent's backstop lies beyond the add: in that minute the add filled on the way down.
            if not (parent is not None and parent["reason"] == "backstop" and parent["exit_ms"] == q["candle_ms"] and reached):
                self._cancel_add(db, p, q["candle_ms"], "add_cancelled")
                return None
        elif q["candle_ms"] >= p["decision_ms"]:
            self._cancel_add(db, p, q["candle_ms"], "add_expired")
            return None
        if not reached:
            db.execute("UPDATE positions SET last_seen_ms=MAX(last_seen_ms,?) WHERE id=?", (q["candle_ms"], p["id"]))
            return None
        if account(p["track"]) == V3ADD20_TRACK:
            notional, note = self._slot_notional(db, V3ADD20_TRACK)
        else:
            equity = db.execute("SELECT equity FROM tracks WHERE track=?", (account(p["track"]),)).fetchone()["equity"]
            notional = max(0., min(parent["notional"], GROSS*equity-self._opened(db, account(p["track"]))))
            note = "no_capacity"
        if notional <= 0:
            self._cancel_add(db, p, q["candle_ms"], f"add_{note}")
            return None
        db.execute("UPDATE positions SET stage='pending_confirm',taken=1,notional=?,remaining_notional=?,fill_ms=?,last_seen_ms=?,"
                   "note=NULL WHERE id=?", (notional, notional, q["candle_ms"], q["candle_ms"], p["id"]))
        return db.execute("SELECT * FROM positions WHERE id=?", (p["id"],)).fetchone()

    def _record_exit(self, db, p, amount, exit_ms, price, reason):
        """Allocate original entry cost once across each realized tranche."""
        gross, fee, net, net_slip = (settle_market if p["track"] in WICK_TRACKS else settle)(p["side"], p["entry"], price, reason)
        if p["track"] == LIVE_ALLIN3_TRACK:
            net = net_slip  # The saved pre-touch account deducts the 10bp non-target scenario.
        pnl = amount*net/1e4
        lev = self._leverage(p["track"])
        if lev:
            pnl = max(pnl, -amount/lev)  # a leveraged slot cannot lose more than its margin
        cur = db.execute("INSERT INTO exits (position_id,notional,exit_ms,price,reason,gross_bp,fee_bp,net_bp,net_slip_bp,pnl) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?)", (p["id"], amount, exit_ms, price, reason, gross, fee, net, net_slip, pnl))
        remaining = max(0., p["remaining_notional"]-amount)
        db.execute("UPDATE positions SET remaining_notional=?,realized_pnl=realized_pnl+?,close_revision=close_revision+1 "
                   "WHERE id=?", (remaining, pnl, p["id"]))
        db.execute("UPDATE tracks SET equity=equity+? WHERE track=?", (pnl, account(p["track"])))
        if remaining == 0:
            totals = db.execute("SELECT SUM(notional*gross_bp)/? gross,SUM(notional*fee_bp)/? fee,"
                                "SUM(notional*net_bp)/? net,SUM(notional*net_slip_bp)/? slip,SUM(pnl) pnl "
                                "FROM exits WHERE position_id=?", (p["notional"],)*4+(p["id"],)).fetchone()
            db.execute("UPDATE positions SET stage='closed',exit_ms=?,exit_price=?,reason=?,gross_bp=?,fee_bp=?,net_bp=?,"
                       "net_slip_bp=?,pnl=? WHERE id=?", (exit_ms, price, reason, totals["gross"], totals["fee"],
                       totals["net"], totals["slip"], totals["pnl"], p["id"]))
            if p["track"] == ALLIN3_TRACK and self.allin:
                self._refill(db, p["id"], exit_ms)
            if p["track"] == LIVE_ALLIN3_TRACK and self.live_allin:
                self._refill(db, p["id"], exit_ms, LIVE_ALLIN3_TRACK)
        return dict(exit_id=cur.lastrowid, position_id=p["id"], symbol=p["symbol"], track=p["track"],
                    closed_notional=amount, closed_quantity=amount/p["entry"], price=price, exit_ms=exit_ms,
                    fee=amount*fee/1e4, pnl=pnl, remaining_notional=remaining, remaining_quantity=remaining/p["entry"],
                    revision=p["close_revision"]+1, fully_closed=remaining == 0, paper_only=True)

    def _close(self, db, p, exit_ms, price, reason):
        # Re-read under the writer lock, never settle a stale selected row twice.
        p = db.execute("SELECT * FROM positions WHERE id=?", (p["id"],)).fetchone()
        if p["stage"] == "closed":
            return
        if p["taken"] and p["notional"] > 0:
            self._record_exit(db, p, p["remaining_notional"], exit_ms, price, reason)
        else:
            gross, fee, net, net_slip = (settle_market if p["track"] in WICK_TRACKS else settle)(p["side"], p["entry"], price, reason)
            if p["track"] == LIVE_ALLIN3_TRACK:
                net = net_slip
            db.execute("UPDATE positions SET stage='closed',exit_ms=?,exit_price=?,reason=?,gross_bp=?,fee_bp=?,net_bp=?,"
                       "net_slip_bp=?,pnl=0,remaining_notional=0 WHERE id=?", (exit_ms, price, reason, gross, fee, net, net_slip, p["id"]))

    @serialized
    def close_position(self, position_id, percentage, expected_revision, request_id):
        """Paper-only reduction at a fresh public quote; no exchange order IO.

        Percentage applies to remaining entry notional. Maker entry cost is
        allocated pro rata; manual exits use the existing taker/slippage model.
        Durable request IDs make uncertain retries safe across process restarts.
        """
        if (isinstance(percentage, bool) or not isinstance(percentage, (float, int))
                or not math.isfinite(percentage) or not 0 < percentage <= 100
                or type(expected_revision) is not int or expected_revision < 0):
            raise PaperCloseError("平仓比例或仓位版本无效", 422)
        try:
            request_id = str(uuid.UUID(str(request_id)))
        except ValueError:
            raise PaperCloseError("平仓请求标识无效", 422)
        with self.db() as db:
            previous = db.execute("SELECT * FROM manual_requests WHERE request_id=?", (request_id,)).fetchone()
            if previous:
                if (previous["position_id"], previous["percentage"], previous["expected_revision"]) != (position_id, percentage, expected_revision):
                    raise PaperCloseError("该请求标识已用于另一笔平仓")
                return json.loads(previous["response"])
            p = db.execute("SELECT * FROM positions WHERE id=?", (position_id,)).fetchone()
        if not p:
            raise PaperCloseError("模拟持仓不存在", 404)
        if p["stage"] == "closed" or not p["taken"] or not p["remaining_notional"]:
            raise PaperCloseError("该记录已平仓或未分配模拟资金")
        if p["close_revision"] != expected_revision:
            raise PaperCloseError("仓位已变化，请刷新后重新选择平仓比例")
        now = self.client.clock()
        with self.fib.lock:
            q = dict(self.fib.quotes.get(p["symbol"], {}))
            connected = self.fib.connected
        if (not connected or not isinstance(q.get("price"), (int, float)) or not math.isfinite(q["price"])
                or q["price"] <= 0 or not 0 <= now-q.get("received_ms", 0) <= MANUAL_QUOTE_MAX_MS
                or not 0 <= now-q.get("candle_ms", 0) < 120_000):
            raise PaperCloseError("行情未连接或报价过期，暂不能模拟平仓")
        # Existing automatic exits have priority over a later manual request.
        self.decide(now, p["symbol"])
        self.handle_quote(p["symbol"], q)
        now = self.client.clock()
        if now-q["received_ms"] > MANUAL_QUOTE_MAX_MS:
            raise PaperCloseError("报价已过期，请重试")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            p = db.execute("SELECT * FROM positions WHERE id=?", (position_id,)).fetchone()
            if p["stage"] == "closed" or p["close_revision"] != expected_revision:
                raise PaperCloseError("仓位已自动退出或发生变化，请刷新持仓")
            if p["stage"] == "pending_confirm" and p["decision_ms"]+3000 <= now:
                raise PaperCloseError("此前的确认结算尚未完成，请稍后重试")
            amount = p["remaining_notional"] if percentage == 100 else p["remaining_notional"]*percentage/100
            if (amount <= 0 or p["remaining_notional"]-amount == p["remaining_notional"]
                    or amount == p["remaining_notional"] and percentage != 100):
                raise PaperCloseError("平仓比例过小或精度不足", 422)
            result = self._record_exit(db, p, amount, now, q["price"], "manual")
            db.execute("UPDATE positions SET manual_exit_ms=? WHERE id=?", (now, position_id))
            db.execute("INSERT INTO manual_requests VALUES (?,?,?,?,?)", (request_id, position_id, percentage, expected_revision, json.dumps(result)))
        self._refresh_watch()
        return result

    @serialized
    def handle_quote(self, symbol, q, skip_live=False):
        """One 1m candle update (cumulative minute high/low, latest close)."""
        with self.db() as db:
            for p in db.execute("SELECT * FROM positions WHERE symbol=? AND stage<>'closed' ORDER BY (parent_id IS NOT NULL), id",
                                (symbol,)).fetchall():
                if skip_live and p["track"] == LIVE_ALLIN3_TRACK:
                    continue
                if p["stage"] == "pending_fill":
                    p = self._try_fill_add(db, p, q)
                    if p is None:
                        continue
                if p["manual_exit_ms"] and (q["candle_ms"] < p["manual_exit_ms"]//60_000*60_000
                        or q.get("received_ms", p["manual_exit_ms"]) < p["manual_exit_ms"]):
                    continue
                minute = p["fill_ms"]//60_000*60_000
                if q["candle_ms"] < minute:
                    continue
                s, entry, target = p["side"], p["entry"], p["target"]
                after_fill = q["candle_ms"] > minute
                reached = (q["high"] >= target) if s == 1 else (q["low"] <= target)
                closes_beyond = (q["price"] >= target) if s == 1 else (q["price"] <= target)
                be = p["be_price"] if p["be_price"] is not None else entry
                stop = (p["stage"] == "breakeven" and q["candle_ms"] >= p["be_from_ms"]
                        and ((q["low"] <= be) if s == 1 else (q["high"] >= be)))
                bs = p["backstop"]
                backstop = (bs is not None and p["stage"] == "pending_confirm"
                            and ((q["low"] <= bs) if s == 1 else (q["high"] >= bs)))
                exit_ms = q["candle_ms"]
                if p["manual_exit_ms"] and exit_ms <= p["manual_exit_ms"]:
                    # A same-minute automatic fill cannot predate a partial fill.
                    exit_ms = max(p["manual_exit_ms"], q.get("received_ms", exit_ms+60_000))
                if stop:
                    self._close(db, p, exit_ms, be, "breakeven")
                elif backstop:
                    self._close(db, p, exit_ms, bs, "backstop")
                elif reached and (after_fill or closes_beyond):
                    self._close(db, p, exit_ms, target, "target")
                else:
                    db.execute("UPDATE positions SET last_seen_ms=MAX(last_seen_ms,?) WHERE id=?", (q["candle_ms"], p["id"]))
        self._refresh_watch()

    @serialized
    def decide(self, due_by, symbol=None):
        """Confirmation at the close of the m-minute candle after the touch candle."""
        now = self.client.clock()
        with self.db() as db:
            due = db.execute("SELECT * FROM positions WHERE stage='pending_confirm' AND decision_ms+3000<=? "
                             "AND (? IS NULL OR symbol=?)", (due_by, symbol, symbol)).fetchall()
        for p in due:
            step = CONFIRM[p["track"]]*60_000
            bar = "1H" if CONFIRM[p["track"]] == 60 else "5m"
            limit = str(min(300, (now-p["decision_ms"])//step+3))
            try:
                rows = bars(self.client.get("/api/v5/market/candles", {"instId": p["symbol"], "bar": bar, "limit": limit}), bar, now)
            except Exception:
                continue
            window = [b for b in rows if b[0] == p["decision_ms"]-step]
            if not window:
                continue
            close = window[0][4]
            ref = p["reclaim_ref"] if p["reclaim_ref"] is not None else p["entry"]
            offset = (self.v3lock["breakeven_offset_bp"] if p["track"] == V3LOCK_TRACK and self.v3lock else
                      0. if p["track"] in WICK_TRACKS else BE_OFFSET_BP)
            be = ref*(1+p["side"]*offset/1e4)
            inside = close > ref if p["side"] == 1 else close < ref
            beyond_be = close > be if p["side"] == 1 else close < be
            with self.db() as db:
                cur = db.execute("SELECT * FROM positions WHERE id=?", (p["id"],)).fetchone()
                if cur["stage"] != "pending_confirm":
                    continue
                if inside and beyond_be:
                    db.execute("UPDATE positions SET stage='breakeven',be_from_ms=?,be_price=? WHERE id=?", (p["decision_ms"], be, p["id"]))
                elif inside:
                    self._close(db, cur, p["decision_ms"], close, "reclaimed_inside_be")
                else:
                    self._close(db, cur, p["decision_ms"], close, "failed_reclaim")
        with self.db() as db:
            for p in db.execute("SELECT * FROM positions WHERE stage='pending_fill' AND decision_ms+3000<=? AND (? IS NULL OR symbol=?)",
                                (due_by, symbol, symbol)).fetchall():
                self._cancel_add(db, p, p["decision_ms"], "add_expired")
        self._refresh_watch()

    @serialized
    def _catch_up(self):
        """Replay completed 1m candles missed while the stream or process was down."""
        now = self.client.clock()
        with self.db() as db:
            stale = db.execute("SELECT symbol, MIN(last_seen_ms) seen FROM positions WHERE stage<>'closed' "
                               "GROUP BY symbol HAVING seen<?", (now-3*60_000,)).fetchall()
        for row in stale:
            try:
                rows = bars(self.client.get("/api/v5/market/candles", {"instId": row["symbol"], "bar": "1m", "limit": "300"}), "1m", now)
            except Exception:
                continue
            for ts, o, h, l, c, _ in rows:
                if ts >= row["seen"] and ts+60_000 <= now:
                    self.decide(ts, row["symbol"])  # arm or fail confirmations due before this minute
                    self.handle_quote(row["symbol"], {"candle_ms": ts, "high": h, "low": l, "price": c})

    def analytics(self, track=60, days=0):
        from .reclaim_analytics import build_analytics, paired_wick_payoff
        if track in ("breadth-ema20", "live-cloud-v17"):
            with self.fib.lock:
                quotes, connected = dict(self.fib.quotes), self.fib.connected
            return self._static_forward_analytics(str(track), quotes, self.client.clock(), days, connected)
        if track in self.extra_accounts:
            with self.fib.lock:
                quotes, connected = dict(self.fib.quotes), self.fib.connected
            return self.extra_accounts[track].paper_analytics(quotes, self.client.clock(), days, connected)
        track = track_id(track)
        tracks = members(track); marks = ",".join("?"*len(tracks))
        now_ms = self.client.clock()
        with self.fib.lock:
            quotes, connected = dict(self.fib.quotes), self.fib.connected
        with self.db() as db:
            db.execute("BEGIN")
            acct = dict(db.execute("SELECT * FROM tracks WHERE track=?", (track,)).fetchone())
            positions = [dict(r, track=track) for r in db.execute(f"SELECT * FROM positions WHERE track IN ({marks})", tracks)]
            exits = [dict(r) for r in db.execute(f"SELECT e.* FROM exits e JOIN positions p ON p.id=e.position_id WHERE p.track IN ({marks})", tracks)]
            acct["refills"] = [dict(r) for r in db.execute("SELECT ms time_ms, equity_after-equity_before amount FROM refills "
                                                           "WHERE track=? ORDER BY ms,id", (track,))]
            paired = (paired_wick_payoff(db, WICK6_TRACK, WICK6MID_TRACK, now_ms, days)
                      if track in (WICK6_TRACK, WICK6MID_TRACK) else None)
        acct["start_equity"] = START_EQUITY
        result = build_analytics(positions, exits, acct, quotes, now_ms, days, connected)
        if paired is not None:
            result["paired_wick"] = paired
        return result

    def _static_forward_analytics(self, track_name, quotes, now_ms, days, connected):
        from pathlib import Path
        from .reclaim_analytics import build_analytics
        static_dir = Path(__file__).resolve().parent / "static" / "strategy-booklet"
        if track_name == "breadth-ema20":
            raw = json.loads((static_dir / "breadth-ema20-forward.json").read_text(encoding="utf-8"))
            acct_raw = raw.get("account") or {}
            start_eq = float(acct_raw.get("start_equity") or 1000.0)
            eq = float(acct_raw.get("equity") or start_eq)
            started_ms = int(acct_raw.get("started_ms") or raw.get("process_started_ms") or (now_ms - 86_400_000))
            recent = acct_raw.get("recent_positions") or []
            closed_raw = [p for p in recent if isinstance(p, dict) and p.get("exit_ms") is not None]
            open_raw = [p for p in recent if isinstance(p, dict) and p.get("exit_ms") is None]
            total_pnl = eq - start_eq
            per_closed_pnl = (total_pnl / len(closed_raw)) if closed_raw else 0.0
            positions, exits = [], []
            for idx, item in enumerate(closed_raw, 1):
                sym = str(item.get("symbol") or "").removesuffix("USDT") + "-USDT-SWAP"
                notional = 500.0 if str(item.get("branch") or "").startswith("BTC") else 25.0
                exit_ms = int(item["exit_ms"])
                pnl_val = float(item["pnl"]) if item.get("pnl") is not None else per_closed_pnl
                positions.append({
                    "id": idx, "track": track_name, "symbol": sym, "side": 1, "taken": 1,
                    "stage": "closed", "notional": notional, "remaining_notional": 0.0,
                    "entry": float(item.get("entry") or 1.0), "exit_ms": exit_ms,
                    "pnl": pnl_val, "fee_bp": 10.0, "reason": "time_6h",
                })
                exits.append({
                    "position_id": idx, "exit_ms": exit_ms, "notional": notional,
                    "pnl": pnl_val, "fee_bp": 10.0, "reason": "time_6h",
                })
            for idx, item in enumerate(open_raw, len(positions) + 1):
                sym = str(item.get("symbol") or "").removesuffix("USDT") + "-USDT-SWAP"
                notional = 500.0 if str(item.get("branch") or "").startswith("BTC") else 25.0
                positions.append({
                    "id": idx, "track": track_name, "symbol": sym, "side": 1, "taken": 1,
                    "stage": "open", "notional": notional, "remaining_notional": notional,
                    "entry": float(item.get("entry") or 1.0),
                })
            acct = {"track": track_name, "started_ms": started_ms, "start_equity": start_eq, "equity": eq, "refills": []}
            return build_analytics(positions, exits, acct, quotes, now_ms, days, connected)

        raw = json.loads((static_dir / "live-cloud-v17-forward.json").read_text(encoding="utf-8"))
        acct_raw = raw.get("account") or {}
        start_eq = float(acct_raw.get("start_equity") or 1000.0)
        realized = float(acct_raw.get("realized_pnl") or 0.0)
        eq = start_eq + realized
        started_ms = int(raw.get("started_ms") or (now_ms - 86_400_000))
        positions, exits = [], []
        seen_closed = set()
        idx = 0
        for item in (raw.get("recent_trades") or []):
            if not isinstance(item, dict) or item.get("status") != "closed":
                continue
            key = item.get("event_id") or f"{item.get('symbol')}-{item.get('entry_ms')}-{item.get('exit_ms')}"
            if key in seen_closed:
                continue
            seen_closed.add(key)
            idx += 1
            notional = float(item.get("initial_notional_usdt") or 0.0)
            pnl_val = float(item.get("realized_pnl") or 0.0)
            exit_ms = int(item.get("exit_ms") or now_ms)
            reason = str(item.get("exit_reason") or "other")
            positions.append({
                "id": idx, "track": track_name, "symbol": str(item.get("symbol") or ""),
                "side": int(item.get("side") or 1), "taken": 1, "stage": "closed",
                "notional": notional, "remaining_notional": 0.0,
                "entry": float(item.get("entry_price") or 1.0), "exit_ms": exit_ms,
                "pnl": pnl_val, "fee_bp": 10.0, "reason": reason,
            })
            exits.append({
                "position_id": idx, "exit_ms": exit_ms, "notional": notional,
                "pnl": pnl_val, "fee_bp": 10.0, "reason": reason,
            })
        for item in (raw.get("positions") or []):
            if not isinstance(item, dict) or item.get("status") == "closed":
                continue
            idx += 1
            notional = float(item.get("initial_notional_usdt") or 0.0)
            positions.append({
                "id": idx, "track": track_name, "symbol": str(item.get("symbol") or ""),
                "side": int(item.get("side") or 1), "taken": 1, "stage": "open",
                "notional": notional, "remaining_notional": notional,
                "entry": float(item.get("entry_price") or 1.0),
            })
        acct = {"track": track_name, "started_ms": started_ms, "start_equity": start_eq, "equity": eq, "refills": []}
        return build_analytics(positions, exits, acct, quotes, now_ms, days, connected)

    def snapshot(self, list_period="recent", track=None, compact=False):
        """Return every account's summary, open positions and pending adds.

        ``track`` (owner 2026-11-06 performance pass) limits the closed-trade
        page and the today record list to the one account the page shows; the
        other accounts report ``closed=[]``/``record_closed=[]`` with
        ``detail_omitted`` set. ``compact=True`` drops unused signal ``features``,
        ``levels`` and unselected-track ``live_*`` duplicates for workspace UI
        polling. Without those flags the full snapshot is unchanged.
        """
        if list_period not in ("recent", "today"):
            raise ValueError("list_period must be 'recent' or 'today'")
        today = list_period == "today"
        now_ms = self.client.clock() if today else None
        day_start_ms = shanghai_day_start_ms(now_ms) if today else None
        with self.fib.lock:
            quotes = dict(self.fib.quotes)
        with self.db() as db:
            db.execute("BEGIN")
            tracks = {}
            rows = db.execute("SELECT * FROM tracks ORDER BY track DESC").fetchall()
            if track is not None and track not in {track_key(t["track"]) for t in rows} | set(self.extra_accounts):
                track = None  # Unknown account: keep the previous full snapshot.
            for t in rows:
                m = t["track"]
                detail = track is None or track_key(m) == track
                tr = members(m); marks = ",".join("?"*len(tr))
                # Read original entry and EMA order scores even after the signal has left the
                # recent-touch page. LEFT JOIN preserves legacy position records.
                # Add legs that never filled are bookkeeping only and are left out.
                closed_where = f"p.track IN ({marks}) AND p.stage='closed' AND NOT (p.parent_id IS NOT NULL AND p.taken=0)"
                joined = "SELECT p.*, " + POSITION_SCORES + " FROM positions p" + SCORE_JOIN + "WHERE "
                closed = [dict(r) for r in db.execute(
                    joined + closed_where + " ORDER BY p.exit_ms DESC, p.id DESC LIMIT 100", tr)] if detail else []
                # Separate funded closed page for recent snapshots so shadow observations never evict real funded
                # trades while preserving the exact contract of `closed` and `today` detail-omission snapshots.
                funded_closed = [dict(r) for r in db.execute(
                    joined + closed_where + " AND p.taken=1 AND p.notional>0 ORDER BY p.exit_ms DESC, p.id DESC LIMIT 200", tr)] if (detail and not today) else []
                record_closed = ([dict(r) for r in db.execute(
                    joined + closed_where + " AND p.exit_ms>=? AND p.exit_ms<? ORDER BY p.exit_ms DESC, p.id DESC",
                    (*tr, day_start_ms, day_start_ms+DAY))] if today and detail else [])
                # Full-ledger statistics are independent of the bounded display page.
                stats = dict(db.execute("SELECT COUNT(*) shadow_closed, AVG(p.net_bp) shadow_mean_net_bp, "
                    "COUNT(CASE WHEN p.taken THEN 1 END) taken_closed, "
                    "COUNT(CASE WHEN p.taken AND p.net_bp>0 THEN 1 END) wins, "
                    "AVG(CASE WHEN p.taken THEN p.net_bp END) mean_net_bp FROM positions p WHERE " + closed_where, tr).fetchone())
                latest_closed = db.execute(joined + closed_where + " AND p.taken=1 AND p.notional>0 "
                                          "ORDER BY p.fill_ms DESC,p.id DESC LIMIT 1", tr).fetchone()
                latest_closed = dict(latest_closed) if latest_closed else None
                open_rows, pending_adds = [], []
                for r in db.execute(joined + f"p.track IN ({marks}) AND p.stage<>'closed' ORDER BY p.fill_ms DESC", tr):
                    r = dict(r); q = quotes.get(r["symbol"], {})
                    if r["stage"] == "pending_fill":  # resting add order, not a position yet
                        pending_adds.append(r)
                        continue
                    r["mark"] = q.get("price")
                    r["quote_ms"] = q.get("received_ms")
                    r["unrealized_bp"] = r["side"]*(q["price"]-r["entry"])/r["entry"]*1e4 if q.get("price") else None
                    open_rows.append(r)
                latest_funded = max((r for r in open_rows + ([latest_closed] if latest_closed else [])
                                     if r["taken"] == 1 and r["notional"] > 0),
                                    key=lambda r: (r["fill_ms"], r["id"]), default=None)
                # Fetch legs only for rows returned to the browser, not all history.
                visible = open_rows + closed + funded_closed + record_closed + ([latest_funded] if latest_funded else [])
                ids = sorted({r["id"] for r in visible})
                exits = {}
                for start in range(0, len(ids), 500):
                    chunk = ids[start:start+500]
                    for row in db.execute("SELECT * FROM exits WHERE position_id IN (" + ",".join("?"*len(chunk)) + ") ORDER BY exit_ms,id", chunk):
                        exits.setdefault(row["position_id"], []).append(dict(row))
                for row in visible:
                    row["exits"] = exits.get(row["id"], [])
                if m in (ALLIN3_TRACK, LIVE_ALLIN3_TRACK):
                    extra = dict(stakes=t["stakes"], injected=START_EQUITY*t["stakes"], multiple=t["equity"]/(START_EQUITY*t["stakes"]),
                                 refills=[dict(r) for r in db.execute("SELECT * FROM refills WHERE track=? ORDER BY ms,id", (m,))])
                else:
                    extra = {}
                track_snapshot = dict(confirm_minutes=CONFIRM.get(m, m), rule=KEYS.get(m, "v2"), **extra,
                    equity=t["equity"], start_equity=START_EQUITY, started_ms=t["started_ms"],
                    open=open_rows, closed=closed, pending_adds=pending_adds,
                    # Latest fill is independent of the exit-ordered history page.
                    latest_funded=latest_funded, stats=stats)
                if detail and not today:
                    track_snapshot["funded_closed"] = funded_closed
                if today:
                    track_snapshot["record_closed"] = record_closed
                if not detail:
                    track_snapshot["detail_omitted"] = True
                tracks[track_key(m)] = track_snapshot
            extra_configs = {}
            for key, extra in self.extra_accounts.items():
                try:
                    tracks[key], extra_configs[key] = extra.paper_track(quotes=quotes, detail=track is None or track == key,
                                                                        today=today, day_start_ms=day_start_ms)
                except Exception as err:  # a separate ledger must never break the reclaim snapshot
                    extra_configs[key] = dict(error=f"{type(err).__name__}: {err}")
            need_live = (not compact) or track in (None, "live-allin3")
            signal_cols = ("s.id,s.week,s.symbol,s.side,s.level,s.target,s.high,s.low,"
                           "s.candle_ms,s.observed_ms,s.status,s.score,s.taken,s.error,"
                           "s.ema_order,s.score_basis,s.scored_ms" if compact else "s.*")
            live_cols = ("signal_id,status,score,error,scored_ms" if compact else "*")
            record_signals = []
            if today:
                record_signals = [dict(r) for r in db.execute(
                    "SELECT " + signal_cols + " FROM signals s WHERE (s.candle_ms>=? AND s.candle_ms<?) OR "
                    "(s.candle_ms<? AND EXISTS (SELECT 1 FROM positions held WHERE held.signal_id=s.id AND " +
                    FUNDED_OPEN_SIGNAL + ")) ORDER BY s.candle_ms DESC,s.id DESC",
                    (day_start_ms, day_start_ms+DAY, day_start_ms))]
            signals = [dict(r) for r in db.execute(
                "SELECT " + signal_cols + " FROM signals s ORDER BY s.candle_ms DESC LIMIT 100")]
            live_scores = ({r["signal_id"]: dict(r) for r in db.execute(f"SELECT {live_cols} FROM live_scores")}
                           if need_live else {})
        if not compact:
            for s in signals:
                s["features"] = json.loads(s["features"]) if s["features"] else None
            for s in record_signals:
                s["features"] = json.loads(s["features"]) if s["features"] else None
        result = dict(now_ms=now_ms if today else self.client.clock(), strategy="monday_1618_limit_reclaim_v2", paper_only=True,
                    model=dict(threshold=self.model.threshold, trained_before=self.model.trained_before, features=self.model.features),
                    sizing=dict(start_equity=START_EQUITY, fraction=FRACTION, gross=GROSS), v3=self.v3, v3add=self.add, spike=self.spike,
                    v3lock=self.v3lock, allin3=self.allin, v3add20=self.add20,
                    breakeven_offset_bp=BE_OFFSET_BP,
                    fees_bp=dict(maker=MAKER_BP, taker=TAKER_BP, report_slippage=SLIP_BP),
                    worker=dict(alive=bool(self.thread and self.thread.is_alive()), queue=self.events.qsize(), error=self.error),
                    tracks=tracks, signals=signals)
        if track is not None:
            result["detail_track"] = track
        result["live-allin3"] = self.live_allin
        result.update(extra_configs)
        for t, config in self.wick.items():
            result[KEYS[t]] = config
        if need_live:
            result["live_signals"] = [self._live_signal(s, live_scores[s["id"]], compact=compact)
                                      for s in signals if s["id"] in live_scores]
        if today:
            result["record_day_start_ms"] = day_start_ms
            result["record_signals"] = record_signals
            if need_live:
                result["live_record_signals"] = [self._live_signal(s, live_scores[s["id"]], compact=compact)
                                                 for s in record_signals if s["id"] in live_scores]
        return result

    @staticmethod
    def _live_signal(signal, score, compact=False):
        out = dict(signal, status=score["status"], score=score["score"], error=score["error"],
                   scored_ms=score["scored_ms"], score_basis="pre_touch",
                   taken=int(score["score"] is not None and score["score"] >= ALLIN3["min_score"]))
        if not compact:
            out["features"] = json.loads(score["features"]) if score.get("features") else None
        return out

    @staticmethod
    def _history_order_by(tab, sort):
        """Return a fixed SQL order for a history tab and its requested sort."""
        clauses = {
            ("events", "score"): "(s.score IS NULL),s.score DESC,(s.candle_ms IS NULL),s.candle_ms DESC,s.id DESC",
            ("events", "time_desc"): "(s.candle_ms IS NULL),s.candle_ms DESC,s.id DESC",
            ("events", "time_asc"): "(s.candle_ms IS NULL),s.candle_ms ASC,s.id ASC",
            ("closed", "score"): "(s.score IS NULL),s.score DESC,(p.exit_ms IS NULL),p.exit_ms DESC,p.id DESC",
            ("closed", "time_desc"): "(p.exit_ms IS NULL),p.exit_ms DESC,p.id DESC",
            ("closed", "time_asc"): "(p.exit_ms IS NULL),p.exit_ms ASC,p.id ASC",
        }
        try:
            return clauses[(tab, sort)]
        except KeyError as exc:
            raise ValueError("unsupported history tab or sort") from exc

    def record_history(self, track="60", tab="events", scope="funded", q="", offset=0, limit=50,
                       sort="score"):
        """Read a bounded page of older touch events or closed records, without ledger writes."""
        if tab not in ("events", "closed"):
            raise ValueError("tab must be 'events' or 'closed'")
        if sort not in ("score", "time_desc", "time_asc"):
            raise ValueError("sort must be 'score', 'time_desc', or 'time_asc'")
        if scope not in ("funded", "shadow", "all"):
            raise ValueError("scope must be 'funded', 'shadow', or 'all'")
        if not isinstance(offset, int) or offset < 0:
            raise ValueError("offset must be a non-negative integer")
        if not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        if not isinstance(q, str) or len(q) > 100:
            raise ValueError("q must be a string of at most 100 characters")

        now_ms = self.client.clock()
        day_start_ms = shanghai_day_start_ms(now_ms)
        if track in self.extra_accounts:
            return self.extra_accounts[track].paper_history(tab, scope, q, offset, limit, sort, day_start_ms)
        search = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        if tab == "events":
            order_by = self._history_order_by(tab, sort)
            signal_source = "signals s"
            if track == "live-allin3":
                # Project the selected score before filtering/sorting/pagination, never after LIMIT.
                signal_source = ("(SELECT s.id,s.week,s.symbol,s.side,s.level,s.target,s.high,s.low,s.candle_ms,s.observed_ms,"
                                 "ls.status,ls.score,(ls.score>=0.6) taken,ls.features,ls.error,s.ema_order,"
                                 "'pre_touch' score_basis,ls.scored_ms FROM signals s JOIN live_scores ls ON ls.signal_id=s.id) s")
            where = "s.candle_ms<? AND NOT EXISTS (SELECT 1 FROM positions held " \
                    "WHERE held.signal_id=s.id AND " + FUNDED_OPEN_SIGNAL + ") " \
                    "AND (?='' OR LOWER(s.symbol) LIKE LOWER(?) ESCAPE '\\')"
            params = (day_start_ms, q, search)
            count_sql = "SELECT COUNT(*) n FROM " + signal_source + " WHERE " + where
            rows_sql = "SELECT s.* FROM " + signal_source + " WHERE " + where + \
                       " ORDER BY " + order_by + " LIMIT ? OFFSET ?"
            with self.db() as db:
                db.execute("BEGIN")
                total = db.execute(count_sql, params).fetchone()["n"]
                rows = [dict(r) for r in db.execute(rows_sql, (*params, limit, offset))]
            for row in rows:
                row["features"] = json.loads(row["features"]) if row["features"] else None
        else:
            order_by = self._history_order_by(tab, sort)
            if track == "live-allin3":
                order_by = order_by.replace("s.score", "ls.score")
            track_id_value = track_id(track)
            tracks = members(track_id_value)
            marks = ",".join("?" for _ in tracks)
            where = (f"p.track IN ({marks}) AND p.stage='closed' AND p.exit_ms<? "
                     "AND NOT (p.parent_id IS NOT NULL AND p.taken=0)")
            scope_sql = {
                "funded": " AND p.taken=1 AND p.notional>0",
                "shadow": " AND NOT (p.taken=1 AND p.notional>0)",
                "all": "",
            }[scope]
            where += scope_sql + " AND (?='' OR LOWER(p.symbol) LIKE LOWER(?) ESCAPE '\\')"
            params = (*tracks, day_start_ms, q, search)
            join = " FROM positions p" + SCORE_JOIN + "WHERE "
            count_sql = "SELECT COUNT(*) n" + join + where
            features_column = "ls.features" if track == "live-allin3" else "s.features"
            rows_sql = ("SELECT p.*, " + POSITION_SCORES + "," + features_column + " AS _features" + join + where +
                        " ORDER BY " + order_by + " LIMIT ? OFFSET ?")
            with self.db() as db:
                db.execute("BEGIN")
                total = db.execute(count_sql, params).fetchone()["n"]
                rows = [dict(r) for r in db.execute(rows_sql, (*params, limit, offset))]
                ids = [row["id"] for row in rows]
                exits = {}
                for start in range(0, len(ids), 500):
                    chunk = ids[start:start+500]
                    for leg in db.execute("SELECT * FROM exits WHERE position_id IN (" + ",".join("?"*len(chunk)) +
                                          ") ORDER BY exit_ms,id", chunk):
                        exits.setdefault(leg["position_id"], []).append(dict(leg))
            for row in rows:
                features_json = row.pop("_features")
                row["features"] = json.loads(features_json) if features_json else None
                row["exits"] = exits.get(row["id"], [])

        return dict(rows=rows, total=total, has_more=offset+len(rows)<total,
                    now_ms=now_ms, day_start_ms=day_start_ms)


def install(app, engine):
    app.state.monday_reclaim_paper = engine

    @app.get("/api/monday-reclaim-paper/analytics")
    def analytics(track: Literal["60", "5", "v3", "v3add", "spike", "v3lock", "allin3", "v3add20", "live-allin3",
                                  "live-wick6x3", "live-wick3x3",
                                  "live-wick6x3hi", "live-wick3x3far", "live-wick6x3mid", "live-breadth",
                                  "live-tl4h-combo", "live-tl4h-l3", "live-tl4h-b3",
                                  "breadth-ema20", "live-cloud-v17"] = "60",
                  days: Literal["0", "7", "30"] = "0"):
        return engine.analytics(track, int(days))

    @app.get("/api/monday-reclaim-paper/history")
    def record_history(track: Literal["60", "5", "v3", "v3add", "spike", "v3lock", "allin3", "v3add20", "live-allin3",
                                  "live-wick6x3", "live-wick3x3",
                                  "live-wick6x3hi", "live-wick3x3far", "live-wick6x3mid", "live-breadth",
                                  "live-tl4h-combo", "live-tl4h-l3", "live-tl4h-b3"] = "60",
                       tab: Literal["events", "closed"] = "events",
                       scope: Literal["funded", "shadow", "all"] = "funded",
                       q: str = Query("", max_length=100), offset: int = Query(0, ge=0),
                       limit: int = Query(50, ge=1, le=100),
                       sort: Literal["score", "time_desc", "time_asc"] = "score"):
        return JSONResponse(engine.record_history(track, tab, scope, q, offset, limit, sort))

    @app.get("/api/monday-reclaim-paper/positions/{position_id}")
    def saved_position(position_id: int, track: str = Query(max_length=40)):
        if not 0 < position_id < 2**63:
            raise HTTPException(404, "未找到模拟记录")
        row = engine.saved_position(track, position_id)
        if row is None:
            raise HTTPException(404, "未找到该账户的模拟记录")
        return dict(track=track, position=row, paper_only=True)

    @app.post("/api/monday-reclaim-paper/positions/{position_id}/close")
    def close_position(position_id: int, payload: CloseRequest, request: Request):
        if (request.headers.get("origin") != f"{request.url.scheme}://{request.url.netloc}"
                or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
                or request.headers.get("x-spike-action") != "close-reclaim-paper"):
            raise HTTPException(403, "请从模拟盘页面提交平仓")
        try:
            return engine.close_position(position_id, payload.percentage, payload.expected_revision, str(payload.request_id))
        except PaperCloseError as err:
            raise HTTPException(err.status, str(err)) from err

    @app.get("/api/monday-reclaim-paper")
    def snapshot(list_period: Literal["recent", "today"] = "recent",
                 track: str = Query(None, pattern=r"^[0-9a-z-]{1,32}$"),
                 compact: bool = False):
        # SQLite primitives and parsed JSON already satisfy the response contract.
        # Avoid FastAPI walking the complete multi-account ledger a second time.
        return JSONResponse(engine.snapshot(list_period=list_period, track=track, compact=compact))
