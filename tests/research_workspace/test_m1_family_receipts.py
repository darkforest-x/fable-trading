import json

import pytest

from yoyo.research_workspace.spike_goal import m1_family_receipts as family
from yoyo.research_workspace.spike_goal import m1a_missed


def _signal(model, side, *, symbol="ETH-USDT-SWAP", week="2026-01-05", hour=100):
    return {
        "symbol": symbol,
        "week": week,
        "origin": hour * family.HOUR,
        "side": side,
        "stop": 10.25,
        "model": model,
        "event": f"V3/{symbol}/{week}/{model}/{hour}",
        "t": hour * family.HOUR + 900_000,
    }


def test_partition_matches_exact_sweep_and_keeps_cross_subtype_presence():
    q_a = _signal("M1-A", 1, hour=100)
    q_b = _signal("M1-B", -1, symbol="BTC-USDT-SWAP", hour=101)
    q_c = _signal("M1-C", 1, symbol="SOL-USDT-SWAP", hour=102)
    q_d = _signal("M1-D", -1, symbol="XRP-USDT-SWAP", hour=103)

    h_c_at_a = _signal("M1-C", 1, hour=100)
    h_c_at_a["event"] += "/other-model"
    h_a_elsewhere = _signal("M1-A", 1, hour=104)
    h_d_at_b = _signal("M1-D", -1, symbol="BTC-USDT-SWAP", hour=101)
    h_c_at_c = _signal("M1-C", 1, symbol="SOL-USDT-SWAP", hour=102)
    h_c_at_c["event"] += "/matched"
    h_c_at_c["levels"] = [1.0, 2.0, 3.0]

    family._partition(
        [q_a, q_b, q_c, q_d],
        [h_c_at_a, h_a_elsewhere, h_d_at_b, h_c_at_c],
    )

    assert (q_a["missed"], q_a["week_missed"]) == (True, False)
    assert q_a["other_model"] == "M1-C"
    assert q_a["hour_c"] is True
    assert q_a["other_event"] == "" and q_a["other_time"] is None
    assert q_a["other_filled"] is False
    assert q_b["missed"] is True and q_b["other_model"] == "M1-D"
    assert q_b["week_missed"] is True
    assert q_c["missed"] is False and q_c["week_missed"] is False
    assert q_c["other_event"] == h_c_at_c["event"]
    assert q_c["other_time"] == h_c_at_c["t"]
    assert q_c["other_filled"] is True
    assert q_d["missed"] is True and q_d["week_missed"] is True
    assert q_d["other_model"] == ""


def test_partition_rejects_duplicate_primary_keys():
    first = _signal("M1-A", 1)
    second = dict(first, event=first["event"] + "/duplicate")
    with pytest.raises(AssertionError, match="duplicate 15m M1 subtype key"):
        family._partition([first, second], [])


def test_study_preserves_original_m1a_receipts_and_covers_short_models():
    q, h, metadata = family.study()
    old_q, old_h, _ = m1a_missed.study()
    json.dumps(metadata, allow_nan=False)

    for rows, old_rows, clock in ((q, old_q, "15m"), (h, old_h, "1h")):
        family_a = {row["event"]: row for row in rows if row["model"] == "M1-A"}
        original_a = {row["event"]: row for row in old_rows}
        assert family_a.keys() == original_a.keys()
        for event, old_row in original_a.items():
            assert all(family_a[event][key] == value for key, value in old_row.items())
            assert family_a[event]["clock"] == clock
        assert m1a_missed.stats(list(family_a.values())) == m1a_missed.stats(
            list(original_a.values())
        )

        assert {row["model"] for row in rows} == set(family.MODELS)
        for model in ("M1-B", "M1-D"):
            short_rows = [row for row in rows if row["model"] == model]
            assert short_rows and all(row["side"] == -1 for row in short_rows)
            traded = [row for row in short_rows if "net_r" in row]
            assert traded and all("control" in row and "exits" in row for row in traded)

    assert len(q) == 2585
    assert len(h) == 1204
    assert metadata["matches_by_model"] == {
        "M1-A": 180,
        "M1-B": 114,
        "M1-C": 383,
        "M1-D": 246,
    }
