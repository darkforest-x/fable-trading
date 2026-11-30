"""Market-wide spike alert: threshold, window, cooldown, live-only, per side, delivery receipts."""
import json
import tempfile
import unittest

from yoyo.monitor.spike_alert import THRESHOLD, SpikeAlert, alert_text, install

MIN = 60_000
T0 = 1_792_000_000_000 // MIN * MIN


class FakeResponse:
    def __init__(self, status, payload):
        self.status_code, self.payload = status, payload

    def json(self):
        return self.payload


class SpikeAlertTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sent = []

    def tearDown(self):
        self.tmp.cleanup()

    def sender(self, url, json=None, **kwargs):
        self.sent.append((url, json))
        return FakeResponse(200, {"ok": True, "result": {"message_id": 1}} if "telegram" in url else {"code": 200, "timestamp": 1})

    def alert(self, threshold=8, **kw):
        return SpikeAlert(self.tmp.name, threshold=threshold, telegram_creds=("token", "chat"), bark_key="k"*22, sender=self.sender,
                          clock=lambda: T0, **kw)

    def test_owner_threshold_is_25_coins(self):
        self.assertEqual(THRESHOLD, 25)
        a = SpikeAlert(self.tmp.name, telegram_creds=("t", "c"), bark_key="", sender=self.sender, clock=lambda: T0)
        self.touch(a, 24)
        self.assertEqual(a.events.qsize(), 0)
        self.touch(a, 1, start=24, minute=3)
        self.assertEqual((a.events.qsize(), a.snapshot()["threshold"]), (1, 25))

    def touch(self, a, n, side="lower", start=0, minute=0, source="live"):
        for k in range(start, start+n):
            a.on_touch({}, f"C{k}-USDT-SWAP", side, 1., T0, T0+minute*MIN, source)

    def test_seven_coins_do_not_alert_and_the_eighth_does(self):
        a = self.alert()
        self.touch(a, 7)
        self.assertEqual(a.events.qsize(), 0)
        self.touch(a, 1, start=7, minute=4)
        self.assertEqual(a.events.qsize(), 1)
        alert = a.events.get_nowait()
        self.assertEqual((alert["n"], alert["side"]), (8, "lower"))
        self.assertEqual(a.deliver(alert), {"telegram": "sent", "bark": "sent"})
        self.assertEqual([r["telegram"] for r in a.snapshot()["alerts"]], ["sent"])
        url = f"https://spikeok.com/#signals?pane=reclaim&tab=events&source=alarm&ledger=1&alert_id={alert['id']}"
        telegram, bark = self.sent[0][1], self.sent[1][1]
        self.assertEqual(telegram["text"], alert_text(alert))
        self.assertEqual(telegram["reply_markup"], {
            "inline_keyboard": [[{"text": "查看本次报警", "url": url}]],
        })
        self.assertEqual(bark["body"], "\n".join(alert_text(alert).split("\n")[1:]))
        self.assertEqual(bark["url"], url)

    def test_touches_older_than_five_minutes_drop_out(self):
        a = self.alert()
        self.touch(a, 7)
        self.touch(a, 1, start=7, minute=5)
        self.assertEqual(a.events.qsize(), 0)

    def test_one_alert_per_side_per_cooldown_and_sides_are_independent(self):
        a = self.alert()
        self.touch(a, 8)
        self.touch(a, 8, start=8, minute=10)
        self.assertEqual(a.events.qsize(), 1)
        self.touch(a, 8, side="upper", minute=10)
        self.assertEqual(a.events.qsize(), 2)
        self.touch(a, 8, start=20, minute=31)
        self.assertEqual(a.events.qsize(), 3)

    def test_history_and_repeated_symbols_do_not_count(self):
        a = self.alert()
        self.touch(a, 10, source="history")
        for _ in range(10):
            a.on_touch({}, "SAME-USDT-SWAP", "lower", 1., T0, T0, "live")
        self.assertEqual(a.events.qsize(), 0)

    def test_cooldown_survives_restart(self):
        a = self.alert()
        self.touch(a, 8)
        b = self.alert()
        self.touch(b, 8, start=8, minute=5)
        self.assertEqual(b.events.qsize(), 0)

    def test_uncertain_delivery_is_recorded_not_retried(self):
        def flaky(url, json=None, **kw):
            raise TimeoutError("slow")
        a = SpikeAlert(self.tmp.name, threshold=8, telegram_creds=("t", "c"), bark_key="", sender=flaky, clock=lambda: T0)
        self.touch(a, 8)
        self.assertEqual(a.deliver(a.events.get_nowait()), {"telegram": "unknown"})
        row = a.snapshot()["alerts"][0]
        self.assertEqual((row["telegram"], row["bark"]), ("unknown", "no_channel"))

    def test_text_names_every_trigger_coin(self):
        # Owner 2026-11-09: “有多少显示多少” — the push lists all coins, not the first 12.
        text = alert_text(dict(side="upper", last_ms=T0, n=15, symbols=[f"S{k}-USDT-SWAP" for k in range(15)]))
        self.assertIn("15 个币同时触及上方 1.618", text); self.assertIn("S14", text); self.assertNotIn("等", text); self.assertIn("只通知", text)

    def test_api_is_read_only(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        a = self.alert()
        self.touch(a, 8)
        app = FastAPI(); install(app, a)
        r = TestClient(app).get("/api/spike-alerts")
        self.assertEqual((r.status_code, r.json()["threshold"], len(r.json()["alerts"])), (200, 8, 1))
        self.assertTrue(r.json()["notify_only"])
        self.assertNotIn("selected", r.json(), "without alert_id, preserve the original snapshot contract")

    def test_api_selected_reads_historical_real_alert_with_full_shape(self):
        import sqlite3
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        a = self.alert(threshold=1)
        # A real persisted row older than the newest 50, with one trigger member and one follow-up member.
        with a.db() as db:
            db.execute("INSERT INTO alerts (id,side,first_ms,last_ms,n,symbols,created_ms,telegram,bark,ref_prices) "
                       "VALUES (1,'lower',?,?,1,?,?, 'sent','no_channel',?)",
                       (T0, T0, json.dumps(["A-USDT-SWAP"]), T0, json.dumps({"BTC-USDT-SWAP": 70000.0})))
        touch_book = sqlite3.connect(a.touch_book)
        touch_book.execute("CREATE TABLE touches (week TEXT, symbol TEXT, side TEXT, level REAL, price REAL, observed_ms INTEGER, "
                            "candle_ms INTEGER, source TEXT)")
        touch_book.executemany("INSERT INTO touches VALUES ('w',?,'lower',?,?,?,?, 'live')", [
            ("A-USDT-SWAP", 1.0, 0.99, T0 + 1000, T0),
            ("B-USDT-SWAP", 2.0, 1.99, T0 + MIN + 1000, T0 + MIN),
        ])
        touch_book.commit(); touch_book.close()
        for _ in range(50):
            a.test_alert()

        app = FastAPI(); install(app, a); client = TestClient(app)
        response = client.get("/api/spike-alerts", params={"alert_id": 1})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        selected = body["selected"]
        self.assertEqual(len(body["alerts"]), 50)
        self.assertNotIn(1, [row["id"] for row in body["alerts"]])
        self.assertEqual((selected["id"], selected["trigger_n"], selected["trigger_symbols"]),
                         (1, 1, ["A-USDT-SWAP"]))
        self.assertEqual((selected["n"], selected["symbols"], selected["complete"]),
                         (2, ["A-USDT-SWAP", "B-USDT-SWAP"], False))
        self.assertEqual(selected["follow_end_ms"], T0 + a.cooldown_ms)
        self.assertEqual(selected["member_details"]["A-USDT-SWAP"], {
            "level": 1.0, "price": 0.99, "observed_ms": T0 + 1000, "candle_ms": T0,
        })
        self.assertNotIn("ref_prices", selected)
        self.assertNotIn("token", json.dumps(selected))
        self.assertIsNone(client.get("/api/spike-alerts", params={"alert_id": 9999}).json()["selected"])
        self.assertIsNone(client.get("/api/spike-alerts", params={"alert_id": 51}).json()["selected"])
        self.assertEqual(client.get("/api/spike-alerts", params={"alert_id": 0}).status_code, 422)
        self.assertEqual(client.get("/api/spike-alerts", params={"alert_id": 2**63}).status_code, 422)


    def test_active_until_acknowledged_by_any_page(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        a = self.alert()
        self.touch(a, 8)
        app = FastAPI(); install(app, a); client = TestClient(app)
        snap = client.get("/api/spike-alerts").json()
        self.assertEqual(len(snap["active"]), 1)
        self.assertIn("全市场插针报警", snap["active"][0]["text"])
        aid = snap["active"][0]["id"]
        url = f"/api/spike-alerts/{aid}/ack"
        self.assertEqual(client.post(url).status_code, 403)
        headers = {"origin": "http://testserver", "x-spike-action": "ack-spike-alert"}
        self.assertEqual(client.post(url, headers={**headers, "origin": "https://evil.invalid"}).status_code, 403)
        first = client.post(url, headers=headers).json()
        self.assertEqual(client.post(url, headers=headers).json(), first)
        self.assertEqual(client.get("/api/spike-alerts").json()["active"], [])
        self.assertEqual(client.post("/api/spike-alerts/999/ack", headers=headers).status_code, 404)

    def test_active_expires_after_six_hours(self):
        now = [T0]
        a = SpikeAlert(self.tmp.name, threshold=8, telegram_creds=("t", "c"), bark_key="", sender=self.sender, clock=lambda: now[0])
        self.touch(a, 8)
        self.assertEqual(len(a.snapshot()["active"]), 1)
        now[0] += 6*60*MIN+1
        self.assertEqual(a.snapshot()["active"], [])

    def test_test_alert_is_local_and_keeps_the_cooldown_free(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        a = self.alert()
        app = FastAPI(); install(app, a); client = TestClient(app)
        headers = {"origin": "http://testserver", "x-spike-action": "test-spike-alert"}
        self.assertEqual(client.post("/api/spike-alerts/test").status_code, 403)
        r = client.post("/api/spike-alerts/test", headers=headers).json()
        row = client.get("/api/spike-alerts").json()["active"][0]
        self.assertEqual((row["id"], row["test"], row["telegram"], row["bark"]), (r["id"], 1, "test", "test"))
        self.assertEqual((a.events.qsize(), self.sent), (0, []))
        self.touch(a, 8)
        self.assertEqual(a.events.qsize(), 1)


    def test_stream_pushes_on_connect_and_on_change_only(self):
        import asyncio
        a = self.alert()
        async def collect():
            out, gone = [], [False]
            async def disconnected():
                return gone[0]
            stream = a.event_stream(disconnected, heartbeat=.05)
            out.append(await stream.__anext__())          # snapshot on connect
            self.assertEqual(len(a.subscribers), 1)
            out.append(await stream.__anext__())          # nothing changed: heartbeat only
            self.touch(a, 8)                              # an alert arrives while the page is connected
            out.append(await stream.__anext__())
            gone[0] = True
            await stream.aclose()
            return out
        chunks = asyncio.run(collect())
        data = [json.loads(c.split("data: ", 1)[1]) for c in chunks if c.startswith("event: alerts")]
        self.assertEqual([len(d["active"]) for d in data], [0, 1])
        self.assertEqual(chunks[1], ": ping\n\n")
        self.assertEqual(a.subscribers, set())

if __name__ == "__main__":
    unittest.main()


class SpikeAlertLiveWindowTests(unittest.TestCase):
    """Owner 2026-11-05 alarm response desk: read-only window facts and a bounded push."""

    def setUp(self):
        import sqlite3
        from pathlib import Path
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.now = [T0]
        touches = sqlite3.connect(root/"monday-fib.sqlite3")
        touches.execute("CREATE TABLE touches (week TEXT, symbol TEXT, side TEXT, level REAL, price REAL, observed_ms INTEGER, candle_ms INTEGER, "
                        "source TEXT, generation INTEGER, status TEXT, due_ms INTEGER, error TEXT, message_id INTEGER, PRIMARY KEY(week,symbol,side))")
        rows = [("SOL-USDT-SWAP", "lower", 100., 99.9, T0+10, T0, "live"), ("ADA-USDT-SWAP", "lower", 1., .999, T0+MIN*20+5, T0+MIN*20, "live"),
                ("XRP-USDT-SWAP", "upper", 2., 2.01, T0+5, T0, "live"), ("DOT-USDT-SWAP", "lower", 5., 4.9, T0+5, T0, "history"),
                ("LINK-USDT-SWAP", "lower", 9., 8.9, T0+MIN*45, T0+MIN*45, "live")]
        touches.executemany("INSERT INTO touches (week,symbol,side,level,price,observed_ms,candle_ms,source) VALUES ('w',?,?,?,?,?,?,?)", rows)
        touches.commit(); touches.close()
        paper = sqlite3.connect(root/"monday-reclaim-paper.sqlite3")
        paper.execute("CREATE TABLE positions (id INTEGER PRIMARY KEY, track INTEGER, symbol TEXT, fill_ms INTEGER, taken INTEGER)")
        paper.executemany("INSERT INTO positions (track,symbol,fill_ms,taken) VALUES (?,?,?,?)",
                          [(8060, "SOL-USDT-SWAP", T0+MIN, 1), (8260, "SOL-USDT-SWAP", T0+MIN, 1),
                           (8060, "ADA-USDT-SWAP", T0+MIN*2, 0), (60, "SOL-USDT-SWAP", T0+MIN, 1),
                           (7060, "BTC-USDT-SWAP", T0-3600_000, 1)])
        paper.commit(); paper.close()
        self.a = SpikeAlert(self.tmp.name, threshold=2, telegram_creds=None, bark_key="", sender=lambda *a, **k: None, clock=lambda: self.now[0])
        self.a.telegram_creds = None

    def tearDown(self):
        self.tmp.cleanup()

    def quote(self, symbol, price, at=None):
        at = self.now[0] if at is None else at
        self.a.on_quote(symbol, {"price": price, "high": price, "low": price, "candle_ms": at, "received_ms": at})

    def test_alert_captures_reference_prices_and_serves_window_facts(self):
        self.quote("BTC-USDT-SWAP", 70000.); self.quote("ETH-USDT-SWAP", 3500.); self.quote("SOL-USDT-SWAP", 99.5)
        for k in range(2):
            self.a.on_touch({}, f"C{k}-USDT-SWAP", "lower", 1., T0, T0+MIN, "live")
        self.now[0] = T0 + 2*MIN
        self.quote("BTC-USDT-SWAP", 69300.)
        live = self.a.snapshot()["active"][0]["live"]
        self.assertEqual(live["reference"]["BTC-USDT-SWAP"], {"at": 70000., "now": 69300.})
        self.assertEqual(live["reference"]["ETH-USDT-SWAP"], {"at": 3500., "now": 3500.})
        got = {t["symbol"]: t for t in live["touches"]}
        self.assertEqual(set(got), {"SOL-USDT-SWAP", "ADA-USDT-SWAP"}, "same side, live source, inside the 30-minute window only")
        self.assertEqual((got["SOL-USDT-SWAP"]["level"], got["SOL-USDT-SWAP"]["price"], got["ADA-USDT-SWAP"]["price"]), (100., 99.5, None))
        self.assertEqual(live["window_end_ms"], T0 + MIN + 30*MIN)
        self.assertEqual({p["track"]: p["opened"] for p in live["paper"]}["live-wick6x3"], 1, "only taken live- positions in the window count")
        self.assertEqual({p["track"]: p["opened"] for p in live["paper"]}["live-wick6x3mid"], 1)
        self.assertNotIn("ref_prices", self.a.snapshot()["alerts"][0])

    def test_shown_alert_counts_every_coin_until_the_cooldown_ends(self):
        """Owner 2026-11-09: 25 is the trigger; the shown count and coins are complete (11-09 05:55 froze at 25 of 27)."""
        import sqlite3
        book = sqlite3.connect(self.a.touch_book)
        book.executemany("INSERT INTO touches (week,symbol,side,level,price,observed_ms,candle_ms,source) VALUES ('w',?,'lower',1,1,?,?,'live')",
                         [("C0-USDT-SWAP", T0+MIN+1, T0+MIN), ("C1-USDT-SWAP", T0+MIN+2, T0+MIN)])
        book.commit()
        for k in range(2):
            self.a.on_touch({}, f"C{k}-USDT-SWAP", "lower", 1., T0+MIN+1+k, T0+MIN, "live")
        book.execute("INSERT INTO touches (week,symbol,side,level,price,observed_ms,candle_ms,source) VALUES ('w','C9-USDT-SWAP','lower',1,1,?,?,'live')",
                     (T0+MIN+30, T0+MIN))  # same candle, arrived after the alert fired
        book.commit()
        self.now[0] = T0 + 25*MIN
        row = self.a.snapshot()["alerts"][0]
        self.assertEqual(row["trigger_n"], 2)
        self.assertEqual(row["symbols"], ["C0-USDT-SWAP", "C1-USDT-SWAP", "C9-USDT-SWAP", "ADA-USDT-SWAP"],
                         "touch order; SOL before the first touch, LINK after the cooldown, the upper side and history excluded")
        self.assertEqual((row["n"], row["complete"], row["follow_end_ms"]), (4, False, T0 + 31*MIN))
        self.assertIn("2 个币同时触及", row["text"], "the pushed text keeps the firing moment")
        self.assertEqual(self.a.snapshot()["active"][0]["n"], len(self.a.snapshot()["active"][0]["symbols"]))
        self.now[0] = T0 + 34*MIN
        self.assertTrue(self.a.snapshot()["alerts"][0]["complete"])
        book.execute("INSERT INTO touches (week,symbol,side,level,price,observed_ms,candle_ms,source) VALUES ('w2','LATE-USDT-SWAP','lower',1,1,?,?,'live')",
                     (T0+40*MIN, T0+20*MIN))
        book.commit(); book.close()
        self.assertEqual(self.a.snapshot()["alerts"][0]["n"], 4, "frozen once the window has closed")
        test = self.a.snapshot()["alerts"][0]
        self.a.test_alert()
        row = self.a.snapshot()["alerts"][0]
        self.assertEqual((row["test"], row["n"], row["trigger_n"], row["complete"]), (1, 2, 2, True))
        self.assertEqual(test["id"], self.a.snapshot()["alerts"][1]["id"])

    def test_stale_quotes_are_not_shown_as_current(self):
        self.quote("SOL-USDT-SWAP", 99.5, at=T0 - 10*MIN)
        for k in range(2):
            self.a.on_touch({}, f"C{k}-USDT-SWAP", "lower", 1., T0, T0+MIN, "live")
        live = self.a.snapshot()["active"][0]["live"]
        self.assertIsNone({t["symbol"]: t for t in live["touches"]}["SOL-USDT-SWAP"]["price"])
        self.assertEqual(live["reference"]["BTC-USDT-SWAP"], {"at": None, "now": None})

    def test_push_is_flag_driven_throttled_and_ends_after_ack(self):
        pushed = []
        self.a._changed = lambda: pushed.append(self.now[0])
        self.a.subscribers.add(("loop", "queue"))
        self.quote("SOL-USDT-SWAP", 1.)
        self.assertFalse(self.a.tick(), "no hot alert: quotes cost nothing")
        for k in range(2):
            self.a.on_touch({}, f"C{k}-USDT-SWAP", "lower", 1., T0, T0+MIN, "live")
        self.now[0] += 5000
        self.assertTrue(self.a.tick())
        self.assertFalse(self.a.tick(), "nothing changed since the last push")
        self.quote("BTC-USDT-SWAP", 70000.)
        self.now[0] += 1000
        self.assertFalse(self.a.tick(), "throttled to one push per PUSH_EVERY_MS")
        self.now[0] += 3000
        self.assertTrue(self.a.tick())
        alert_id = self.a.snapshot()["active"][0]["id"]
        self.a.acknowledge(alert_id)
        self.quote("BTC-USDT-SWAP", 69000.)
        self.now[0] += 5000
        self.assertFalse(self.a.tick(), "acknowledged: no more live pushes")
        self.now[0] = T0 + 2*3600_000
        self.a.on_touch({}, "Z-USDT-SWAP", "upper", 1., T0, self.now[0], "live")
        self.assertFalse(self.a.tick(), "a touch with no hot alert does not start pushes")


class SpikeAlertMemberDetailsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = [T0]
        self.a = SpikeAlert(self.tmp.name, threshold=3, telegram_creds=(), bark_key="", clock=lambda: self.now[0])

    def tearDown(self):
        self.tmp.cleanup()

    def test_snapshot_attaches_member_details_from_touch_book_without_leaking_other_windows_or_tests(self):
        import sqlite3
        # Without monday-fib.sqlite3, snapshot degrades gracefully without member_details.
        for sym, m in [("A-USDT-SWAP", 0), ("B-USDT-SWAP", 1), ("C-USDT-SWAP", 2)]:
            self.a.on_touch({}, sym, "lower", 1.0, T0 + m*MIN, T0 + m*MIN, "live")
        self.a.on_touch({}, "D-USDT-SWAP", "lower", 1.0, T0 + 5*MIN, T0 + 5*MIN, "live")
        self.a.test_alert()
        bare = self.a.snapshot()["alerts"]
        self.assertEqual(len(bare), 2)
        self.assertNotIn("member_details", bare[0])
        self.assertNotIn("member_details", bare[1])

        db = sqlite3.connect(self.a.touch_book)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE touches (week TEXT, symbol TEXT, side TEXT, level REAL, price REAL, observed_ms INTEGER, candle_ms INTEGER, source TEXT)")
            rows = [
                # Inside [T0, T0 + 2*MIN + 30*MIN) for lower alert
                ("2026-10-26", "A-USDT-SWAP", "lower", 0.412, 0.410, T0 + 12_000, T0, "live"),
                ("2026-10-26", "B-USDT-SWAP", "lower", 1.250, 1.245, T0 + MIN + 5_000, T0 + MIN, "live"),
                ("2026-10-26", "C-USDT-SWAP", "lower", 3.880, 3.870, T0 + 2*MIN + 8_000, T0 + 2*MIN, "live"),
                ("2026-10-26", "D-USDT-SWAP", "lower", 9.100, 9.050, T0 + 5*MIN + 3_000, T0 + 5*MIN, "live"),
                # History row or opposite side or older week outside the alert window must be ignored
                ("2026-10-19", "A-USDT-SWAP", "lower", 0.999, 0.999, T0 - 7*86400_000, T0 - 7*86400_000, "live"),
                ("2026-10-26", "A-USDT-SWAP", "upper", 0.777, 0.777, T0 + MIN, T0 + MIN, "live"),
                ("2026-10-26", "C-USDT-SWAP", "lower", 8.888, 8.888, T0 + MIN, T0 + MIN, "history"),
            ]
            db.executemany("INSERT INTO touches VALUES (?,?,?,?,?,?,?,?)", rows)
            db.commit()
        finally:
            db.close()

        snap = self.a.snapshot()["alerts"]
        test_row, real_row = snap[0], snap[1]
        self.assertEqual(test_row["test"], 1)
        self.assertNotIn("member_details", test_row)
        self.assertEqual(real_row["trigger_symbols"], ["A-USDT-SWAP", "B-USDT-SWAP", "C-USDT-SWAP"])
        self.assertEqual(set(real_row["symbols"]), {"A-USDT-SWAP", "B-USDT-SWAP", "C-USDT-SWAP", "D-USDT-SWAP"})
        self.assertEqual(real_row["member_details"]["A-USDT-SWAP"], {
            "level": 0.412, "price": 0.410, "observed_ms": T0 + 12_000, "candle_ms": T0,
        })
        self.assertEqual(real_row["member_details"]["D-USDT-SWAP"]["level"], 9.100)
        self.assertNotEqual(real_row["member_details"]["C-USDT-SWAP"]["level"], 8.888)

    def test_snapshot_attaches_member_scores_from_paper_book(self):
        import sqlite3
        for sym, m in [("A-USDT-SWAP", 0), ("B-USDT-SWAP", 1), ("C-USDT-SWAP", 2)]:
            self.a.on_touch({}, sym, "lower", 1.0, T0 + m*MIN, T0 + m*MIN, "live")
        tdb = sqlite3.connect(self.a.touch_book)
        pdb = sqlite3.connect(self.a.paper_book)
        try:
            tdb.execute("CREATE TABLE touches (week TEXT, symbol TEXT, side TEXT, level REAL, price REAL, observed_ms INTEGER, candle_ms INTEGER, source TEXT)")
            tdb.executemany("INSERT INTO touches VALUES (?,?,?,?,?,?,?,?)", [
                ("2026-11-09", "A-USDT-SWAP", "lower", 1.2, 1.19, T0 + 5_000, T0, "live"),
                ("2026-11-09", "B-USDT-SWAP", "lower", 2.4, 2.38, T0 + MIN + 5_000, T0 + MIN, "live"),
                ("2026-11-09", "C-USDT-SWAP", "lower", 3.6, 3.58, T0 + 2*MIN + 5_000, T0 + 2*MIN, "live"),
            ])
            tdb.commit()
            pdb.execute("CREATE TABLE signals (week TEXT, symbol TEXT, side INTEGER, candle_ms INTEGER, score REAL, score_basis TEXT)")
            pdb.executemany("INSERT INTO signals VALUES (?,?,?,?,?,?)", [
                ("2026-11-09", "A-USDT-SWAP", 1, T0, 0.7421, "touch_close"),
                ("2026-11-09", "B-USDT-SWAP", 1, T0 + MIN, None, "pending_score"),
                # Different week/side must not cross-contaminate
                ("2026-11-02", "C-USDT-SWAP", 1, T0 - 7*86400_000, 0.99, "touch_close"),
                ("2026-11-09", "C-USDT-SWAP", -1, T0 + 2*MIN, 0.88, "touch_close"),
            ])
            pdb.commit()
        finally:
            tdb.close()
            pdb.close()
        real_row = self.a.snapshot()["alerts"][0]
        self.assertEqual(real_row["member_details"]["A-USDT-SWAP"]["score"], 0.7421)
        self.assertEqual(real_row["member_details"]["A-USDT-SWAP"]["score_basis"], "touch_close")
        self.assertNotIn("score", real_row["member_details"]["B-USDT-SWAP"])
        self.assertNotIn("score", real_row["member_details"]["C-USDT-SWAP"])
