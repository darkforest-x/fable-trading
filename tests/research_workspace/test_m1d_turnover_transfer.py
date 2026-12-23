from copy import deepcopy

import pytest

from yoyo.research_workspace.spike_goal import m1d_turnover_transfer as t


def test_frozen_roster_excludes_development_and_preserves_warmup():
    cfg = t.config()
    ranks = t.a.read(t.a.RANKS)
    first, second = t.periods(cfg, ranks)
    assert first["symbols"] == second["symbols"] == cfg["symbols"]
    assert sum(map(len, first["warmup_exclusions"].values())) == 36
    assert len(t.slots(first) | t.slots(second)) == 1152
    assert not set(first["symbols"]) & set(t.b.j.roster(t.a.config()))


def test_only_new_symbol_weeks_reach_native_fill_engine():
    packet = {
        "batches": [
            {"week": "x", "rows": [{"symbol": "A"}, {"symbol": "B"}]},
            {"week": "y", "rows": [{"symbol": "A"}]},
        ]
    }
    before = deepcopy(packet)
    fresh = t.fresh_only(packet, {("A", "x")})
    assert fresh["batches"][0]["rows"] == [{"symbol": "B"}]
    assert fresh["batches"][1] == packet["batches"][1]
    assert packet == before


@pytest.mark.parametrize(
    "v,bits,new,expected",
    [
        (
            [10, 9, 10, 1],
            [True, False],
            True,
            ["unranked", "rising", "new_base", "new_rising"],
        ),
        ([10, 9, 10, -1], [False, True], False, ["unranked", "falling"]),
        ([10, 10, 10, 1], [False, False], True, []),
        ([10, 9, 10, 0], [False, False], True, ["unranked", "new_base"]),
        ([9, 8, 10, 1], [False, False], False, []),
    ],
)
def test_unranked_and_disjoint_membership(v, bits, new, expected):
    assert t.classify(v, bits, new) == expected


def test_volumes_use_two_completed_weeks_and_reject_mismatched_seam():
    freeze = "2025-11-24"
    left = t.o.millis("2025-11-10")
    cfg = {"symbols": ["A"], "freeze_utc": freeze}
    bars = {
        "A": [
            [str(left + i * t.w.DAY), 0, 0, 0, 0, 0, 0, str(1 + i // 7), "1"]
            for i in range(14)
        ]
    }
    ranks = {"names": {"A": left}, "weekly": {freeze: {"A": [9, "14.00"]}}}
    assert t.weeks(cfg, ranks, bars)["2025-11-17"]["A"][1] == "7"
    bars["A"][-1][7] = "1.9"
    with pytest.raises(AssertionError):
        t.weeks(cfg, ranks, bars)


def test_timestamp_and_price_reconciliation_for_every_paid_event():
    import csv
    import json

    cfg = t.config()
    doc = json.loads((t.ROOT / "summary.json").read_text())
    assert doc["coverage"] == {"slots": 1152, "previous": 156, "new": 996}
    assert all(
        t.o.sha(t.ROOT / name) == digest for name, digest in doc["files"].items()
    )
    full = t.read("okx22-accounts.json.gz")
    past = set(map(tuple, full["previously_scanned"]))
    assert len(past) == 156
    feed = t.read(t.SCAN)
    inputs = t.read(t.INPUTS)
    weeks = t.weeks(cfg, t.a.read(t.a.RANKS), inputs["november"])
    seen = set()
    for n in t.a.HALVES:
        _, _, rows = t.mk.executable({n: feed["packets"][n]})[n]
        checked = t.read(f"okx22-{n}-orders.json.gz")["book"]
        active = inputs[n]["period"]
        covered, reuse = t.reconcile(n, active, rows)
        assert covered == past & t.slots(active)
        assert [
            v for v in checked["tickets"] if v["event"] in checked["reused"]
        ] == reuse["tickets"]
        assert len(checked["reused"]) == 3
        assert all(
            not v[4]["residual_m15_diffs"] for v in feed["checks"][n] if v[1] == "5m"
        )
        real = {v["event"]: v for v in checked["tickets"] if v["draw"] == 0}
        assert len(real) == len(rows) and not seen & real.keys()
        seen.update(real)
        for row in rows:
            k = row["event"]
            receipt = real[k]
            assert (
                row["symbol"] == receipt["symbol"] and row["symbol"] in cfg["symbols"]
            )
            assert receipt["time"] == row["entry_time"] == row["t"] + t.o.FIVE
            assert receipt["price"] == row["entry"]
            assert receipt["side"] == -1 and row["model"] == "M1-D"
            assert (k in checked["reused"]) == ((row["symbol"], row["week"]) in past)
            if not t.r.accepts(row):
                assert k not in full["record"]["gates"]
                continue
            meta = full["features"][k]
            assert meta["new"] == (k not in checked["reused"])
            assert all(meta[f] == v for f, v in t.rv.pair(meta, weeks).items())
            path = full["subbars"][k]
            signal = [max(path[:3]), path[5], path[6], meta["sign"] or 0]
            flags = [t.rv.rule(*signal, d) for d in (1, -1)]
            assert full["record"]["gates"][k] == t.classify(signal, flags, meta["new"])
    for label in t.ARMS:
        with (t.ROOT / f"okx22-{label}.csv").open(
            encoding="utf-8-sig", newline=""
        ) as f:
            rows = list(csv.reader(f))[1:]
        total = doc["total"][label]
        assert len(rows) == total["signals"] == len({row[30] for row in rows})
        if label.startswith("new_"):
            assert all(row[-1] == "1" for row in rows)
        amounts = [float(row[26]) for row in rows if row[26]]
        assert sum(v > 0 for v in amounts) == total["all"]["win"]
        assert len(amounts) == total["all"]["trades"]
        assert sum(amounts) == pytest.approx(total["all"]["net"])
