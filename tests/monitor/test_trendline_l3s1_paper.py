"""Unit tests for V1.9 4H trendline L3/S1 forward paper accounts and booklet endpoints."""
from __future__ import annotations

import json
import sqlite3
import threading
import pytest

from yoyo.monitor import strategy_backtest, strategy_live_tl4h
from yoyo.monitor.trendline_break_feed import _pack as pack_bars
from yoyo.monitor.trendline_l3s1_paper import (
    COMBO_TRACK,
    H1_MS,
    H4_MS,
    ID_OFFSETS,
    L3_MAX_HOLD_MS,
    L3_TRACK,
    LEVERAGE,
    MAKER_BP,
    MAX_SLOT_NOTIONAL_X,
    MAX_SLOTS,
    RISK_PCT,
    S1_MAX_HOLD_MS,
    START_EQUITY,
    TAKER_BP,
    TrendlineL3S1Paper,
    _clamp_stop,
)


BASE_T = 1_760_000_000_000 - (1_760_000_000_000 % H4_MS)


def _trend_bars(start_ms: int, step_ms: int, count: int, start_px: float, delta: float) -> list[dict]:
    bars = []
    px = start_px
    for i in range(count):
        t = start_ms + i * step_ms
        nxt = max(0.01, px + delta)
        lo = min(px, nxt) * 0.995
        hi = max(px, nxt) * 1.005
        bars.append({"t": t, "o": px, "h": hi, "l": lo, "c": nxt})
        px = nxt
    return bars


def _write_break_events(runtime, events: list[dict]) -> None:
    db_path = runtime / "trendline-break-feed.sqlite3"
    conn = sqlite3.connect(str(db_path))
    with conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS events (event_id TEXT PRIMARY KEY, symbol TEXT, confirmed_ms INTEGER, payload TEXT)"
        )
        for ev in events:
            conn.execute(
                "INSERT OR REPLACE INTO events (event_id, symbol, confirmed_ms, payload) VALUES (?,?,?,?)",
                (ev["event_id"], ev["symbol"], ev["confirmed_ms"], json.dumps(ev)),
            )
    conn.close()


class _FakeClient:
    def __init__(self, clock_box: list[int], tickers: list[dict], bars_map: dict[tuple[str, str], list[dict]]):
        self._clock_box = clock_box
        self.tickers = tickers
        self.bars_map = bars_map

    def clock(self) -> int:
        return self._clock_box[0]

    def get(self, path: str, params=None):
        if path == "/api/v5/market/tickers":
            return self.tickers
        return []

    def candles(self, symbol: str, timeframe: str, limit: int = 180):
        rows = self.bars_map.get((symbol, timeframe), [])
        return rows[-limit:], 0


class _FakeFeed:
    def __init__(self, packed_bars: dict[str, dict[str, object]] | None = None):
        self.lock = threading.Lock()
        self._bars = packed_bars or {}


class _FakeResp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _make_break_event(sym: str, confirmed_ms: int, close: float, prebreak_low: float, a_ms=None, b_ms=None) -> dict:
    a_ms = a_ms or (confirmed_ms - 40 * H4_MS)
    b_ms = b_ms or (confirmed_ms - 10 * H4_MS)
    return {
        "event_id": f"{sym}|{confirmed_ms}",
        "kind": "break",
        "timeframe": "1H",
        "symbol": sym,
        "confirmed_ms": confirmed_ms,
        "candle_ms": confirmed_ms - H1_MS,
        "close": close,
        "prebreak_low": prebreak_low,
        "a_ms": a_ms,
        "a_price": close * 1.15,
        "b_ms": b_ms,
        "b_price": close * 1.05,
    }


def test_init_independent_1000u_and_ignores_stale_signals(tmp_path):
    now = BASE_T + 100 * H4_MS
    clock = [now]
    # Pre-existing break BEFORE engine started_ms must never be backfilled
    _write_break_events(tmp_path, [_make_break_event("SOL-USDT-SWAP", now - H1_MS, 150.0, 146.0)])

    btc_4h = _trend_bars(now - 90 * H4_MS, H4_MS, 90, 50000.0, 200.0)
    sol_1h = _trend_bars(now - 100 * H1_MS, H1_MS, 100, 120.0, 0.3)
    client = _FakeClient(
        clock,
        [{"instId": "SOL-USDT-SWAP", "last": "150", "volCcy24h": "100000"}],
        {("BTC-USDT-SWAP", "4H"): btc_4h, ("SOL-USDT-SWAP", "1H"): sol_1h},
    )
    paper = TrendlineL3S1Paper(tmp_path, client, clock=lambda: clock[0], telegram_creds=(), bark_key="")
    paper.step()

    for tk in (COMBO_TRACK, L3_TRACK):
        tr, cfg = paper.paper_track(tk)
        assert tr["equity"] == START_EQUITY
        assert tr["start_equity"] == START_EQUITY
        assert tr["open"] == []
        assert tr["closed"] == []
        assert cfg["signals"] == []


def test_liquidity_filter_and_btc_exclusion(tmp_path):
    start_ms = BASE_T + 100 * H4_MS
    clock = [start_ms]
    btc_4h = _trend_bars(start_ms - 90 * H4_MS, H4_MS, 95, 50000.0, 200.0)
    low_1h = _trend_bars(start_ms - 100 * H1_MS, H1_MS, 105, 10.0, 0.05)
    high_1h = _trend_bars(start_ms - 100 * H1_MS, H1_MS, 105, 100.0, 0.5)
    tickers = [
        {"instId": "BTC-USDT-SWAP", "last": "70000", "volCcy24h": "500000"},  # excluded BTC
        {"instId": "TINY-USDT-SWAP", "last": "10", "volCcy24h": "490000"},   # 4.9M < 5M
        {"instId": "GOOD-USDT-SWAP", "last": "150", "volCcy24h": "40000"},   # 6.0M >= 5M
    ]
    client = _FakeClient(
        clock,
        tickers,
        {("BTC-USDT-SWAP", "4H"): btc_4h, ("TINY-USDT-SWAP", "1H"): low_1h, ("GOOD-USDT-SWAP", "1H"): high_1h},
    )
    sent: list[dict] = []

    def fake_sender(url, json=None, timeout=10):
        sent.append({"url": url, "json": json})
        return _FakeResp(200, {"ok": True, "code": 200})

    paper = TrendlineL3S1Paper(
        tmp_path, client, clock=lambda: clock[0],
        telegram_creds=("tok", "chat"), bark_key="bkey", sender=fake_sender,
    )
    sig_ms = start_ms + H1_MS
    clock[0] = sig_ms + 10_000
    _write_break_events(tmp_path, [
        _make_break_event("BTC-USDT-SWAP", sig_ms, 70000.0, 68000.0),
        _make_break_event("TINY-USDT-SWAP", sig_ms, 15.0, 14.5),
        _make_break_event("GOOD-USDT-SWAP", sig_ms, 150.0, 145.5),
    ])
    paper.step()

    tr_combo, cfg_combo = paper.paper_track(COMBO_TRACK)
    tr_l3, _ = paper.paper_track(L3_TRACK)
    assert [p["symbol"] for p in tr_combo["open"]] == ["GOOD-USDT-SWAP"]
    assert [p["symbol"] for p in tr_l3["open"]] == ["GOOD-USDT-SWAP"]
    by_sym = {s["symbol"]: s for s in cfg_combo["signals"]}
    assert "BTC-USDT-SWAP" not in by_sym
    assert by_sym["TINY-USDT-SWAP"]["status"] == "low_liquidity"
    assert by_sym["GOOD-USDT-SWAP"]["status"] == "qualified"
    # Exactly one TG + one Bark for GOOD only (TINY filtered silently)
    assert len(sent) == 2


def test_l3_cloud_gate_stop_clamp_equal_risk_and_slot_cap(tmp_path):
    # First check stop clamp boundaries
    stop_tight, risk_tight = _clamp_stop(100.0, 99.9, 1)
    assert pytest.approx(stop_tight) == 99.6 and pytest.approx(risk_tight) == 0.4
    stop_wide, risk_wide = _clamp_stop(100.0, 80.0, 1)
    assert pytest.approx(stop_wide) == 93.5 and pytest.approx(risk_wide) == 6.5

    start_ms = BASE_T + 100 * H4_MS
    clock = [start_ms]
    btc_bear = _trend_bars(start_ms - 90 * H4_MS, H4_MS, 95, 80000.0, -250.0)
    btc_bull = _trend_bars(start_ms - 90 * H4_MS, H4_MS, 95, 50000.0, 250.0)
    bars_map = {("BTC-USDT-SWAP", "4H"): btc_bear}
    tickers = []
    syms = [f"C{i}-USDT-SWAP" for i in range(1, 9)]
    for i, sym in enumerate(syms):
        tickers.append({"instId": sym, "last": "100", "volCcy24h": "100000"})
        # C8 has bearish 1H cloud
        bars_map[(sym, "1H")] = _trend_bars(
            start_ms - 100 * H1_MS, H1_MS, 105,
            200.0 if i == 7 else 80.0,
            -0.8 if i == 7 else 0.4,
        )

    client = _FakeClient(clock, tickers, bars_map)
    paper = TrendlineL3S1Paper(tmp_path, client, clock=lambda: clock[0], telegram_creds=(), bark_key="")

    # Step 1: BTC 4H bear -> C1 filtered as btc_4h_bear
    t1 = start_ms + H1_MS
    clock[0] = t1 + 5000
    _write_break_events(tmp_path, [_make_break_event("C1-USDT-SWAP", t1, 100.0, 97.0)])
    paper.step()
    tr, cfg = paper.paper_track(COMBO_TRACK)
    assert tr["open"] == []
    assert cfg["signals"][0]["status"] == "filtered" and cfg["signals"][0]["reason"] == "btc_4h_bear"

    # Step 2: Switch BTC 4H to bull at next 4H boundary, fire C1..C7 + duplicate C1 + bearish C8
    t2 = start_ms + H4_MS
    clock[0] = t2 + 5000
    bars_map[("BTC-USDT-SWAP", "4H")] = btc_bull
    events = [
        _make_break_event("C1-USDT-SWAP", t2, 100.0, 99.9),   # tight stop -> clamped 0.4%, hits 0.75x notional cap!
        _make_break_event("C2-USDT-SWAP", t2, 100.0, 97.0),   # 3.0% stop -> 1.5%/3% = 0.5x equity = 500U notional
        _make_break_event("C3-USDT-SWAP", t2, 100.0, 96.0),
        _make_break_event("C4-USDT-SWAP", t2, 100.0, 96.0),
        _make_break_event("C5-USDT-SWAP", t2, 100.0, 96.0),
        _make_break_event("C6-USDT-SWAP", t2, 100.0, 96.0),
        _make_break_event("C7-USDT-SWAP", t2, 100.0, 96.0),   # 7th coin -> slots_full
        _make_break_event("C8-USDT-SWAP", t2, 100.0, 96.0),   # own_1h_bear
    ]
    _write_break_events(tmp_path, events)
    paper.step()

    # Fire duplicate C1 one hour later (still open)
    t3 = t2 + H1_MS
    clock[0] = t3 + 5000
    events.append(_make_break_event("C1-USDT-SWAP", t3, 102.0, 99.0))
    _write_break_events(tmp_path, events)
    paper.step()

    tr_c, cfg_c = paper.paper_track(COMBO_TRACK)
    assert len(tr_c["open"]) == MAX_SLOTS
    by_open = {p["symbol"]: p for p in tr_c["open"]}
    # C1 stop clamped to 0.4% => raw notional = 1000*0.015/0.004 = 3750, capped at 0.75*1000 = 750
    assert pytest.approx(by_open["C1-USDT-SWAP"]["notional"]) == START_EQUITY * MAX_SLOT_NOTIONAL_X
    assert pytest.approx(by_open["C1-USDT-SWAP"]["margin_usdt"]) == (START_EQUITY * MAX_SLOT_NOTIONAL_X) / LEVERAGE
    # C2 stop is 3.0% => notional = 1000*0.015/0.03 = 500
    assert pytest.approx(by_open["C2-USDT-SWAP"]["notional"]) == (START_EQUITY * RISK_PCT) / 0.03

    with paper.db() as db:
        skips = {r["symbol"]: r["skip_reason"] for r in db.execute(
            "SELECT symbol, skip_reason FROM positions WHERE track=? AND stage='skipped'", (COMBO_TRACK,)
        )}
    assert skips["C7-USDT-SWAP"] == "slots_full"
    assert skips["C1-USDT-SWAP"] == "duplicate_symbol"
    c8_sig = next(s for s in cfg_c["signals"] if s["symbol"] == "C8-USDT-SWAP")
    assert c8_sig["status"] == "filtered" and c8_sig["reason"] == "own_1h_bear"


def test_l3_exits_sl_cloud_and_time240h(tmp_path):
    start_ms = BASE_T + 100 * H4_MS
    clock = [start_ms]
    bars_map: dict[tuple[str, str], list[dict]] = {}
    client = _FakeClient(clock, [], bars_map)
    paper = TrendlineL3S1Paper(tmp_path, client, clock=lambda: clock[0], telegram_creds=(), bark_key="")

    # Admit 3 L3 positions directly for deterministic exit verification
    for sym, entry, stop in [
        ("SL-USDT-SWAP", 100.0, 96.0),
        ("CLD-USDT-SWAP", 100.0, 94.0),
        ("T240-USDT-SWAP", 100.0, 94.0),
    ]:
        paper._admit_candidate({
            "signal_key": f"L3|{sym}|1|2|{start_ms}",
            "tag": "L3", "side": 1, "symbol": sym,
            "confirmed_ms": start_ms, "candle_ms": start_ms - H1_MS,
            "entry": entry, "stop": stop, "target": None, "risk": entry - stop,
            "vol24h_usdt": 10_000_000.0, "btc_bull": True, "own_bull": True,
            "a_ms": start_ms - 20 * H4_MS, "a_price": 120.0, "b_ms": start_ms - 5 * H4_MS, "b_price": 105.0,
        })

    # 1) SL-USDT-SWAP hits stop on first post-entry 1H bar
    sl_bars = _trend_bars(start_ms - 60 * H1_MS, H1_MS, 60, 90.0, 0.2)
    sl_bars.append({"t": start_ms, "o": 100.0, "h": 100.5, "l": 95.5, "c": 97.0})
    bars_map[("SL-USDT-SWAP", "1H")] = sl_bars

    # 2) CLD-USDT-SWAP stays above stop (94) while drifting down enough to turn 1H EMA20 < EMA50
    cld_bars = _trend_bars(start_ms - 60 * H1_MS, H1_MS, 60, 95.0, 0.1)
    for k in range(30):
        c_px = 99.8 - 0.12 * k  # drifts to ~96.3, always > 94.0 stop, crosses EMA20 < EMA50
        cld_bars.append({"t": start_ms + k * H1_MS, "o": c_px + 0.05, "h": c_px + 0.1, "l": c_px - 0.1, "c": c_px})
    bars_map[("CLD-USDT-SWAP", "1H")] = cld_bars

    # 3) T240-USDT-SWAP trends steadily upward past 240h
    t240_bars = _trend_bars(start_ms - 60 * H1_MS, H1_MS, 60 + 245, 90.0, 0.15)
    bars_map[("T240-USDT-SWAP", "1H")] = t240_bars

    clock[0] = start_ms + L3_MAX_HOLD_MS + 2 * H1_MS
    paper._advance_open_positions(clock[0])

    tr_c, _ = paper.paper_track(COMBO_TRACK)
    tr_l3, _ = paper.paper_track(L3_TRACK)
    assert tr_c["open"] == [] and tr_l3["open"] == []
    by_sym = {p["symbol"]: p for p in tr_c["closed"]}
    assert by_sym["SL-USDT-SWAP"]["reason"] == "sl"
    assert by_sym["SL-USDT-SWAP"]["exit_price"] == 96.0
    assert by_sym["SL-USDT-SWAP"]["fee_bp"] == 2 * TAKER_BP
    assert by_sym["CLD-USDT-SWAP"]["reason"] == "h1_cloud"
    assert by_sym["CLD-USDT-SWAP"]["fee_bp"] == 2 * TAKER_BP
    assert by_sym["T240-USDT-SWAP"]["reason"] == "time_240h"
    assert by_sym["T240-USDT-SWAP"]["exit_ms"] == start_ms + L3_MAX_HOLD_MS
    # Combo and L3 received identical L3 trades => exact equity match
    assert pytest.approx(tr_c["equity"]) == tr_l3["equity"]
    assert pytest.approx(tr_c["equity"]) == START_EQUITY + sum(p["pnl"] for p in tr_c["closed"])


def test_s1_short_only_on_combo_and_exits_sl_priority_and_tp5r_maker_fee(tmp_path):
    start_ms = BASE_T + 100 * H4_MS
    clock = [start_ms]
    bars_map: dict[tuple[str, str], list[dict]] = {}
    client = _FakeClient(clock, [], bars_map)
    paper = TrendlineL3S1Paper(tmp_path, client, clock=lambda: clock[0], telegram_creds=(), bark_key="")

    # Admit 3 S1 shorts: ambiguous SL+TP bar, clean 5R TP, and 336h time exit
    for sym, entry, stop in [
        ("AMBIG-USDT-SWAP", 100.0, 102.0),  # 5R TP = 90.0
        ("TP5R-USDT-SWAP", 100.0, 102.0),   # 5R TP = 90.0
        ("T336-USDT-SWAP", 100.0, 104.0),   # 5R TP = 80.0
    ]:
        risk = stop - entry
        paper._admit_candidate({
            "signal_key": f"S1|{sym}|1|2|{start_ms}",
            "tag": "S1", "side": -1, "symbol": sym,
            "confirmed_ms": start_ms, "candle_ms": start_ms - H4_MS,
            "entry": entry, "stop": stop, "target": entry - 5.0 * risk, "risk": risk,
            "vol24h_usdt": 12_000_000.0, "btc_bull": None, "own_bull": None,
            "a_ms": start_ms - 40 * H4_MS, "a_price": 115.0, "b_ms": start_ms - 12 * H4_MS, "b_price": 103.0,
        })

    # Verify S1 opened ONLY on combo, NEVER on l3!
    assert len(paper.paper_track(COMBO_TRACK)[0]["open"]) == 3
    assert len(paper.paper_track(L3_TRACK)[0]["open"]) == 0
    assert paper.paper_track(L3_TRACK)[1]["signals"] == []

    # 1) Same 1H bar hits both stop (102) and 5R target (90) -> stop MUST win
    bars_map[("AMBIG-USDT-SWAP", "1H")] = [
        {"t": start_ms, "o": 100.0, "h": 103.0, "l": 88.0, "c": 91.0},
    ]
    # 2) Clean 5R limit TP hit without touching stop
    bars_map[("TP5R-USDT-SWAP", "1H")] = [
        {"t": start_ms, "o": 100.0, "h": 101.0, "l": 95.0, "c": 96.0},
        {"t": start_ms + H1_MS, "o": 96.0, "h": 97.0, "l": 89.5, "c": 91.0},
    ]
    # 3) Flat oscillation for 336h -> time_336h exit
    bars_map[("T336-USDT-SWAP", "1H")] = [
        {"t": start_ms + k * H1_MS, "o": 99.0, "h": 101.0, "l": 97.0, "c": 98.5}
        for k in range(340)
    ]

    clock[0] = start_ms + S1_MAX_HOLD_MS + 2 * H1_MS
    paper._advance_open_positions(clock[0])

    tr_c, _ = paper.paper_track(COMBO_TRACK)
    by_sym = {p["symbol"]: p for p in tr_c["closed"]}
    assert by_sym["AMBIG-USDT-SWAP"]["reason"] == "sl"
    assert by_sym["AMBIG-USDT-SWAP"]["fee_bp"] == 2 * TAKER_BP
    assert by_sym["TP5R-USDT-SWAP"]["reason"] == "tp_5r"
    assert by_sym["TP5R-USDT-SWAP"]["exit_price"] == 90.0
    assert by_sym["TP5R-USDT-SWAP"]["fee_bp"] == TAKER_BP + MAKER_BP  # 5bp + 2bp = 7bp!
    assert pytest.approx(by_sym["TP5R-USDT-SWAP"]["gross_bp"]) == 1000.0
    assert pytest.approx(by_sym["TP5R-USDT-SWAP"]["net_bp"]) == 993.0
    assert by_sym["T336-USDT-SWAP"]["reason"] == "time_336h"
    assert by_sym["T336-USDT-SWAP"]["exit_ms"] == start_ms + S1_MAX_HOLD_MS


def test_notifications_single_attempt_and_unknown_never_retried(tmp_path):
    start_ms = BASE_T + 100 * H4_MS
    clock = [start_ms]
    client = _FakeClient(clock, [], {})
    calls: list[str] = []

    def flaky_sender(url, json=None, timeout=10):
        calls.append(url)
        if "telegram" in url:
            return _FakeResp(200, {"ok": True})
        raise TimeoutError("bark network timeout")

    paper = TrendlineL3S1Paper(
        tmp_path, client, clock=lambda: clock[0],
        telegram_creds=("tok", "cid"), bark_key="bkey", sender=flaky_sender,
    )
    paper._admit_candidate({
        "signal_key": f"L3|SOL-USDT-SWAP|1|2|{start_ms}",
        "tag": "L3", "side": 1, "symbol": "SOL-USDT-SWAP",
        "confirmed_ms": start_ms, "candle_ms": start_ms - H1_MS,
        "entry": 150.0, "stop": 144.0, "target": None, "risk": 6.0,
        "vol24h_usdt": 80_000_000.0, "btc_bull": True, "own_bull": True,
        "a_ms": start_ms - 20 * H4_MS, "a_price": 170.0, "b_ms": start_ms - 5 * H4_MS, "b_price": 155.0,
    })
    paper.flush_notices()
    assert len(calls) == 2

    # Second flush MUST NOT retry either sent telegram or unknown bark
    paper.flush_notices()
    assert len(calls) == 2

    with paper.db() as db:
        n = dict(db.execute("SELECT * FROM notices").fetchone())
    assert n["telegram"] == "sent"
    assert n["bark"] == "unknown"


def test_account_view_and_snapshot_contract(tmp_path):
    start_ms = BASE_T + 100 * H4_MS
    clock = [start_ms]
    client = _FakeClient(clock, [], {})
    paper = TrendlineL3S1Paper(tmp_path, client, clock=lambda: clock[0], telegram_creds=(), bark_key="")
    paper._admit_candidate({
        "signal_key": f"L3|ETH-USDT-SWAP|1|2|{start_ms}",
        "tag": "L3", "side": 1, "symbol": "ETH-USDT-SWAP",
        "confirmed_ms": start_ms, "candle_ms": start_ms - H1_MS,
        "entry": 3000.0, "stop": 2910.0, "target": None, "risk": 90.0,
        "vol24h_usdt": 500_000_000.0, "btc_bull": True, "own_bull": True,
        "a_ms": start_ms - 20 * H4_MS, "a_price": 3400.0, "b_ms": start_ms - 5 * H4_MS, "b_price": 3100.0,
    })

    quotes = {"ETH-USDT-SWAP": {"price": 3090.0, "received_ms": start_ms + 5000}}
    view = paper.view(COMBO_TRACK)
    tr, cfg = view.paper_track(quotes=quotes, detail=True, today=True, day_start_ms=start_ms)
    assert len(tr["open"]) == 1
    pos = tr["open"][0]
    assert pos["tl4h"] is True
    assert pos["id"] > ID_OFFSETS[COMBO_TRACK]
    assert pytest.approx(pos["unrealized_bp"]) == 300.0
    assert pos["unrealized_pnl"] > 0
    assert cfg["signals"][0]["btc_bull"] is True and cfg["signals"][0]["own_bull"] is True

    saved = view.saved_position(pos["id"])
    assert saved is not None and saved["symbol"] == "ETH-USDT-SWAP"

    analytics = view.paper_analytics(quotes, start_ms + 5000, 0, True)
    assert analytics["summary"]["current_realized_equity"] == START_EQUITY

    hist = view.paper_history("events", "funded", "", 0, 50, "time_desc", start_ms + H4_MS)
    assert hist["total"] == 1 and hist["rows"][0]["symbol"] == "ETH-USDT-SWAP"

    snap = paper.snapshot()
    assert snap["paper_only"] is True
    assert set(snap["tracks"].keys()) == {COMBO_TRACK, L3_TRACK}


def test_strategy_live_tl4h_booklet_and_candles_contract():
    for tk in (COMBO_TRACK, L3_TRACK):
        data = strategy_live_tl4h.ledger(tk)
        assert data["meta"]["track"] == tk
        assert len(data["rows"]) >= 400
        sample = data["rows"][-1]
        for period in ("1H", "4H"):
            frame = strategy_live_tl4h.candles(tk, sample["id"], period)
            assert frame["schema"] == 1
            assert frame["track"] == tk
            assert frame["source"] == "OKX"
            assert frame["bar"] == period
            assert frame["levels"] == []
            assert len(frame["candles"]) >= 10
            assert "a_ms" in frame["trendline"] and "stop_price" in frame["trendline"]
            assert any(c.get("ema_ready") and c.get("ema20") is not None for c in frame["candles"])

    # Also verify day_page through strategy_backtest router
    combo = strategy_live_tl4h.ledger(COMBO_TRACK)
    first_row = combo["rows"][0]
    from datetime import datetime, timezone
    day_str = datetime.fromtimestamp(first_row["exit_ms"] / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
    page = strategy_backtest.day_page(COMBO_TRACK, day_str, offset=0, limit=50)
    assert page["track"] == COMBO_TRACK and page["total"] >= 1
