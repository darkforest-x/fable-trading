"""Weekly level/notification lifecycle tests; no live Telegram requests."""
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import math

from yoyo.monitor.monday_fib import FibBook, baseline, deliver_once, week_window, HOUR, MINUTE, FRESH_MS
from yoyo.monitor.monday_fib_service import MondayFibService, install


def ms(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=ZoneInfo("America/New_York")).timestamp() * 1000)


NOW = ms("2026-10-21T12:30:00")
READY = NOW + 5 * MINUTE  # touch 5m close: the backtest score exists from here (owner 2026-10-31)
SYMBOL = "BTC-USDT-SWAP"


def candle(t, high=110, low=100, close=105, confirmed="1"):
    return [str(t), "105", str(high), str(low), str(close), "1", "1", "105", confirmed]


def history(now=NOW):
    start = week_window(now)["start"]
    return [candle(t, confirmed="0" if t == now // HOUR * HOUR else "1")
            for t in range(start, now // HOUR * HOUR + 1, HOUR)]


def ready_service(tmp_path):
    service = MondayFibService(tmp_path)
    service.symbols = (SYMBOL,)
    service.connected = True
    levels = baseline(history(), NOW)
    service.levels[SYMBOL] = {**levels, "epoch": 0}
    service.client.clock = lambda: NOW
    return service, levels


def test_ny_week_and_dst_do_not_reuse_previous_monday():
    winter = week_window(ms("2026-11-04T12:00:00"))
    summer = week_window(NOW)
    assert (winter["start"] // HOUR) % 24 == 5
    assert (summer["start"] // HOUR) % 24 == 4
    before_fall = week_window(ms("2026-10-30T12:00:00"))
    assert before_fall["expires"] - before_fall["start"] == 169 * HOUR
    monday = ms("2026-10-26T12:00:00")
    assert baseline(history(), monday)["state"] == "developing"


def test_levels_only_use_closed_monday_and_require_complete_history():
    rows = history()
    levels = baseline(rows, NOW)
    assert levels["state"] == "ready"
    assert levels["upper"] == pytest.approx(116.18)
    assert levels["lower"] == pytest.approx(93.82)
    rows[-1] = candle(int(rows[-1][0]), high=125, low=90, confirmed="0")
    changed = baseline(rows, NOW)
    assert changed["high"] == 110 and changed["low"] == 100
    assert set(changed["historical_touches"]) == {"upper", "lower"}
    assert baseline(rows[1:], NOW)["state"] == "missing_monday"
    assert baseline(rows[:-1], NOW)["state"] == "missing_history"
    rows[0][-1] = "0"
    assert baseline(rows, NOW)["state"] == "missing_monday"


def test_intraminute_wick_consumes_once_and_restart_preserves_dedup(tmp_path):
    service, levels = ready_service(tmp_path)
    service.book.set_enabled(True, NOW - MINUTE)
    service.on_candle(SYMBOL, candle(NOW, high=120, close=105, confirmed="0"), NOW + 1)
    service.on_candle(SYMBOL, candle(NOW, high=121, close=105, confirmed="0"), NOW + 2)
    assert len(service.book.records()) == 1
    assert service.book.records()[0]["status"] == "pending"
    assert service.book.records()[0]["price"] == 105  # close is inside, wick still touches
    assert not FibBook(tmp_path).touch(levels, SYMBOL, "upper", 119, NOW + 3, NOW, "live")
    service.on_candle(SYMBOL, candle(NOW, high=121, low=90, confirmed="0"), NOW + 3)
    assert len(service.book.records()) == 2


def test_off_default_and_enable_never_replays_history(tmp_path):
    book = FibBook(tmp_path)
    levels = baseline(history(), NOW)
    assert book.subscription()["enabled"] is False
    book.touch(levels, SYMBOL, "upper", 120, NOW, NOW, "history")
    book.set_enabled(True, NOW + 1)
    assert book.claim(NOW + 2) is None
    assert not book.touch(levels, SYMBOL, "upper", 120, NOW + MINUTE, NOW + MINUTE, "live")
    # A first snapshot of the already-open activation candle is ambiguous.
    book.touch(levels, SYMBOL, "lower", 90, NOW + 10, NOW, "live")
    assert book.claim(NOW + 11) is None


def test_continuous_observation_can_alert_within_activation_minute(tmp_path):
    service, _ = ready_service(tmp_path)
    service.book.set_enabled(True, NOW + 5)
    service.on_candle(SYMBOL, candle(NOW, confirmed="0"), NOW + 10)
    service.on_candle(SYMBOL, candle(NOW, high=120, confirmed="0"), NOW + 20)
    assert service.book.records()[0]["status"] == "pending"


def test_reenable_disables_old_pending_and_unknown_not_retried(tmp_path):
    book = FibBook(tmp_path)
    levels = baseline(history(), NOW)
    book.set_enabled(True, NOW - MINUTE)
    book.touch(levels, SYMBOL, "upper", 120, NOW, NOW, "live")
    book.set_enabled(False, NOW + 1)
    book.set_enabled(True, NOW + 2)
    assert book.claim(NOW + 3) is None
    book.touch(levels, SYMBOL, "lower", 90, NOW + MINUTE, NOW + MINUTE, "live")
    calls = []
    def timeout(*args, **kwargs):
        calls.append(1)
        raise TimeoutError()
    assert deliver_once(book, ("fake", "fake"), timeout, NOW + MINUTE + 1, score_lookup=lambda e: {"status":"scored","score":.6})
    assert not deliver_once(book, ("fake", "fake"), timeout, NOW + MINUTE + 2)
    assert calls == [1]
    assert book.records()[0]["status"] == "unknown"


@pytest.mark.parametrize("code,payload,expected", [
    (200, {"ok": True, "result": {"message_id": 123}}, "sent"),
    (200, {"ok": True, "result": {}}, "unknown"),
    (429, {"ok": False, "error_code": 429, "parameters": {"retry_after": 5}}, "pending"),
    (403, {"ok": False, "error_code": 403}, "failed"),
    (500, {"ok": False}, "unknown"),
])
def test_sender_receipts(tmp_path, code, payload, expected):
    book = FibBook(tmp_path)
    book.set_enabled(True, NOW - MINUTE)
    book.touch(baseline(history(), NOW), SYMBOL, "upper", 120, NOW, NOW, "live")
    class Response:
        status_code = code
        def json(self):
            return payload
    def sender(url, **kwargs):
        assert kwargs["allow_redirects"] is False
        assert kwargs["json"]["text"].startswith("🔔 BTC · 触价提醒\n")
        assert "5m 收盘分 0.6000" in kwargs["json"]["text"]
        return Response()
    deliver_once(book, ("fake", "fake"), sender, NOW + 1, score_lookup=lambda e: {"status":"scored","score":.6})
    assert book.records()[0]["status"] == expected


def test_expiry_restart_and_week_rollover(tmp_path):
    service, levels = ready_service(tmp_path)
    service.book.set_enabled(True, NOW - MINUTE)
    service.book.touch(levels, SYMBOL, "upper", 120, NOW, NOW, "live")
    assert service.book.claim(READY + 91_000) is None
    service.book.touch(levels, SYMBOL, "lower", 90, NOW + MINUTE, NOW + MINUTE, "live")
    assert service.book.claim(NOW + MINUTE + 1)
    service.book.recover()
    assert service.book.records()[0]["status"] == "unknown"
    monday = ms("2026-10-26T12:00:00")
    service.on_candle(SYMBOL, candle(monday, high=120, confirmed="0"), monday + 1)
    assert len(service.book.records()) == 2


def test_stream_gap_requires_history_reconciliation_and_stale_visible(tmp_path):
    service, _ = ready_service(tmp_path)
    service.on_candle(SYMBOL, candle(NOW, confirmed="0"), NOW + 1)
    service.on_candle(SYMBOL, candle(NOW + 3 * MINUTE, high=120, confirmed="0"), NOW + 3 * MINUTE + 1)
    assert service.levels[SYMBOL]["state"] == "recovering"
    assert service.book.records() == []
    service.connected = False
    snapshot = service.snapshot()
    assert snapshot["items"][0]["stale"]
    assert snapshot["counts"]["ready"] == 0


def test_snapshot_keeps_monday_extrema_separate_from_live_candle(tmp_path):
    service, levels = ready_service(tmp_path)
    service.on_candle(SYMBOL, candle(NOW, high=125, low=90, confirmed="0"), NOW + 1)
    item = service.snapshot()["items"][0]
    assert item["high"] == levels["high"] == 110
    assert item["low"] == levels["low"] == 100


def test_weekly_all_market_status_is_not_capped_at_1000_sides(tmp_path):
    book = FibBook(tmp_path)
    levels = baseline(history(), NOW)
    with book.db() as db:
        db.executemany("INSERT INTO touches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            (levels["week"], f"C{i}-USDT-SWAP", side, levels[side], 105, NOW, NOW,
             "history", 0, "history", NOW, None, None)
            for i in range(507) for side in ("upper", "lower")])
    assert len(book.records(levels["week"])) == 1014
    assert len(book.records(levels["week"], limit=40)) == 40


def test_api_mutation_requires_origin_explicit_boolean_and_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr("yoyo.monitor.monday_fib_service.credentials", lambda: None)
    service, _ = ready_service(tmp_path)
    app = FastAPI()
    install(app, service)
    client = TestClient(app)
    assert client.get("/api/monday-fib").json()["telegram"]["enabled"] is False
    path = "/api/monday-fib/telegram"
    assert client.put(path, json={"enabled": True}).status_code == 403
    headers = {"Origin": "http://testserver", "X-Spike-Action": "update-monday-fib-telegram"}
    assert client.put(path, json={"enabled": "true"}, headers=headers).status_code == 422
    assert client.put(path, json={"enabled": True}, headers=headers).status_code == 409
    monkeypatch.setattr("yoyo.monitor.monday_fib_service.credentials", lambda: ("fake-secret", "fake-chat"))
    response = client.put(path, json={"enabled": True}, headers=headers)
    assert response.json()["telegram"]["enabled"] is True
    assert "fake-secret" not in response.text and "fake-chat" not in response.text


def test_compact_snapshot_preserves_quotes_anchors_and_touch_semantics(tmp_path, monkeypatch):
    service, levels = ready_service(tmp_path)
    service.book.touch(levels, SYMBOL, 'upper', 120, NOW, NOW, 'live')
    full = service.snapshot()
    monkeypatch.setattr(service.book, 'subscription', lambda: pytest.fail('compact read must not load subscription'))
    compact = service.snapshot(compact=True)
    assert set(compact) == {'now_ms', 'week', 'timezone', 'monday_complete', 'stream', 'items'}
    assert compact['week'] == full['week'] and compact['stream'] == full['stream']
    row, original = compact['items'][0], full['items'][0]
    for key in ('symbol', 'state', 'stale', 'price', 'high', 'low', 'upper', 'lower', 'received_ms'):
        assert row[key] == original[key]
    assert row['touches']['upper'] == {k: original['touches']['upper'][k] for k in ('source', 'observed_ms', 'candle_ms')}


def queued_book(tmp_path):
    book = FibBook(tmp_path)
    book.set_enabled(True, NOW-MINUTE)
    book.touch(baseline(history(), NOW), SYMBOL, 'upper', 120, NOW, NOW, 'live')
    return book


def fake_sender(calls):
    class Response:
        status_code = 200
        def json(self):
            return {'ok': True, 'result': {'message_id': 123}}
    def send(url, **kwargs):
        calls.append(kwargs['json'])
        return Response()
    return send


@pytest.mark.parametrize('score,allowed', [
    (.4, False), (.399999, False), (math.nextafter(.4, 1), True), (.400001, True), (.9, True),
    (None, False), (float('nan'), False), (float('inf'), False), ('0.9', False),
    (True, False), (-.2, False), (1.2, False),
])
def test_telegram_requires_strict_raw_score_and_compact_text(tmp_path, score, allowed):
    book, calls = queued_book(tmp_path), []
    assert deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+1,
                        score_lookup=lambda event: {'status': 'scored', 'score': score})
    assert bool(calls) is allowed
    assert book.records()[0]['status'] == ('sent' if allowed else 'skipped')
    if allowed:
        text = calls[0]['text']
        assert text.splitlines()[0] == '🔔 BTC · 触价提醒'
        assert '上沿 1.618 · 点位 116.18' in text and '北京触价' in text
        assert '5m 收盘分 0.4000' != text.splitlines()[-1]
        assert all(label not in text for label in ['-USDT-SWAP', '纽约时间', '本周首次', '最新价'])
        chart, tradingview = calls[0]['reply_markup']['inline_keyboard'][0]
        assert chart['url'].startswith('https://spikeok.com/#signals?')
        assert 'source=week&event_id=2026-10-19%7CBTC-USDT-SWAP%7Cupper' in chart['url']
        assert tradingview['url'].endswith('OKX%3ABTCUSDT.P&interval=15')


@pytest.mark.parametrize('status', ['feature_error', 'excluded', 'identity_mismatch'])
def test_terminal_score_states_never_send_even_if_a_score_is_present(tmp_path, status):
    book, calls = queued_book(tmp_path), []
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+1,
                 score_lookup=lambda event: {'status': status, 'score': .9})
    assert not calls and book.records()[0]['status'] == 'skipped'


LIVE = [{'name': 'live-allin3', 'taken': True, 'note': None}, {'name': 'live-wick6x3', 'taken': True, 'note': None},
        {'name': 'live-wick3x3', 'taken': False, 'note': 'no_slot'}]


@pytest.mark.parametrize('result', [{'status': 'scored', 'score': .3}, {'status': 'scored', 'score': .8},
                                    {'status': 'feature_error', 'score': None}])
def test_live_entries_are_sent_once_with_the_accounts_named(tmp_path, result):
    book, calls = queued_book(tmp_path), []
    lookup = lambda event: {**result, 'live_entries': LIVE}
    assert deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+1, score_lookup=lookup)
    assert len(calls) == 1 and book.records()[0]['status'] == 'sent'
    lines = calls[0]['text'].splitlines()
    assert lines[0] == '🟢 BTC · live开仓'
    assert ('5m 收盘分 —' if result['score'] is None else f"5m 收盘分 {result['score']:.4f}") in lines
    assert lines[-3:] == ['✓ live-allin3 · 已模拟开仓', '✓ live-wick6x3 · 已模拟开仓', '— live-wick3x3 · 未开：满仓']
    assert not deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+2, score_lookup=lookup)
    assert len(calls) == 1  # one message per touch, whatever number of accounts entered


@pytest.mark.parametrize('entries', [[], None, [{'name': 'live-wick6x3'}], 'live-wick6x3'])
def test_without_valid_live_entries_the_score_gate_still_applies(tmp_path, entries):
    book, calls = queued_book(tmp_path), []
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+1,
                 score_lookup=lambda event: {'status': 'scored', 'score': .3, 'live_entries': entries,
                                             'live_thresholds': {'live-allin3': .6, 'live-wick': .5}})
    assert not calls and book.records()[0]['status'] == 'skipped'


def test_known_empty_entries_explain_a_touch_alert_without_claiming_execution(tmp_path):
    book, calls = queued_book(tmp_path), []
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+1,
                 score_lookup=lambda event: {'status': 'scored', 'score': .438, 'live_allin3_score': .4421,
                                             'live_entries': [], 'live_thresholds': {'live-allin3': .6, 'live-wick': .5}})
    assert len(calls) == 1 and 'live 未开仓' in calls[0]['text']
    assert 'live-allin3 · 未开：触价前分 < 0.6' in calls[0]['text']
    assert 'live-wick · 未开：收盘分 < 0.5' in calls[0]['text']
    assert '已模拟开仓' not in calls[0]['text']


def test_wait_for_score_without_claiming_delivery_or_blocking_other_ready_events(tmp_path):
    book, calls = queued_book(tmp_path), []
    book.touch(baseline(history(), NOW), SYMBOL, 'lower', 90, NOW+1, NOW, 'live')
    def lookup(event):
        assert all(r['status'] != 'sending' for r in book.records())
        return None if event['side'] == 'upper' else {'status': 'scored', 'score': .6}
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+2, score_lookup=lookup)
    assert not calls and all(r['status'] == 'pending' for r in book.records())
    book.recover()  # Waiting is not an uncertain HTTP send, even across restart.
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+1002, score_lookup=lookup)
    assert len(calls) == 1 and '下沿' in calls[0]['text']
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+2002,
                 score_lookup=lambda event: {'status': 'scored', 'score': .7})
    assert len(calls) == 2 and '上沿' in calls[1]['text']
    assert not deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+3002)


@pytest.mark.parametrize('lookup', [None, lambda event: None, lambda event: 1/0])
def test_absent_or_failed_score_reader_waits_only_inside_original_freshness(tmp_path, lookup):
    book, calls = queued_book(tmp_path), []
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+1, score_lookup=lookup)
    assert not calls and book.records()[0]['status'] == 'pending'
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+FRESH_MS+1, score_lookup=lookup)
    assert not calls and book.records()[0]['status'] == 'pending'  # the touch 5m bar has not closed yet
    assert not deliver_once(book, ('fake', 'fake'), fake_sender(calls), READY+FRESH_MS+1,
                            score_lookup=lambda event: {'status': 'scored', 'score': .9})
    assert not calls and book.records()[0]['status'] == 'skipped'


def test_score_lookup_racing_disable_or_expiry_cannot_send(tmp_path):
    book, calls = queued_book(tmp_path), []
    def disable(event):
        book.set_enabled(False, NOW+2)
        book.set_enabled(True, NOW+3)
        return {'status': 'scored', 'score': .9}
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+1, score_lookup=disable)
    assert not calls and book.records()[0]['status'] == 'skipped'
    book.touch(baseline(history(), NOW), SYMBOL, 'lower', 90, NOW+MINUTE, NOW+MINUTE, 'live')
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), NOW+MINUTE+1,
                 score_lookup=lambda event: {'status': 'scored', 'score': .9},
                 clock=lambda: READY+FRESH_MS+1)
    assert not calls and all(r['status'] == 'skipped' for r in book.records())


def test_score_ready_at_the_touch_close_is_sent_inside_its_window(tmp_path):
    book, calls = queued_book(tmp_path), []
    assert deliver_once(book, ('fake', 'fake'), fake_sender(calls), READY-1, score_lookup=lambda event: None)
    deliver_once(book, ('fake', 'fake'), fake_sender(calls), READY+FRESH_MS,
                 score_lookup=lambda event: {'status': 'scored', 'score': .6})
    assert len(calls) == 1 and book.records()[0]['status'] == 'sent'


def test_two_readers_only_claim_one_exact_event(tmp_path):
    book = queued_book(tmp_path)
    first, second = book.pending(NOW+1), book.pending(NOW+1)
    assert book.claim(NOW+1, first)
    assert book.claim(NOW+1, second) is None


def test_service_passes_score_reader_to_telegram_worker(tmp_path, monkeypatch):
    service, levels = ready_service(tmp_path)
    service.book.set_enabled(True, NOW-MINUTE)
    service.book.touch(levels, SYMBOL, 'upper', 120, NOW, NOW, 'live')
    calls, lookups = [], []
    service.notification_score_lookup = lambda event: (lookups.append(event) or {'status': 'scored', 'score': .6})
    monkeypatch.setattr('yoyo.monitor.monday_fib_service.credentials', lambda: ('fake', 'fake'))
    monkeypatch.setattr('yoyo.monitor.monday_fib_service.requests.post', fake_sender(calls))
    monkeypatch.setattr(service.stop, 'wait', lambda timeout: service.stop.set())
    service._send()
    assert len(calls) == len(lookups) == 1
    assert service.snapshot()['telegram']['min_score_exclusive'] == .4


def test_fib_book_has_pending_tracks_enabled_generation_and_touch_wakes_senders(tmp_path):
    service, levels = ready_service(tmp_path)
    assert not service.book.has_pending('telegram')
    assert not service.book.has_pending('bark')
    service.book.set_enabled(True, NOW - MINUTE)
    service._notify_wake.clear()
    service._touch(levels, SYMBOL, 'upper', 120, NOW, NOW, 'live')
    assert service._notify_wake.is_set()
    assert service.book.has_pending('telegram')
    service.book.set_enabled(False, NOW + 1)
    assert not service.book.has_pending('telegram')
