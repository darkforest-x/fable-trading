import json
import subprocess
from pathlib import Path

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_cell_history as study


ROOT = Path(__file__).resolve().parents[2]
SWIFT_SOURCE = Path(study.RULE)


@pytest.fixture(scope="module")
def observer_binary(tmp_path_factory):
    binary = tmp_path_factory.mktemp("mac-cell-history") / "observer"
    subprocess.run(
        ["swiftc", "-parse-as-library", str(SWIFT_SOURCE), "-o", str(binary)],
        check=True,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return binary


def event(time, name, symbol="BTC", model="M1-A", side=1, *, net=None, payer=None):
    row = {
        "time": time,
        "event": name,
        "symbol": symbol,
        "model": model,
        "side": side,
    }
    if net is not None:
        row["net"] = net
    if payer is not None:
        row["payer"] = payer
    return row


def decide(observer_binary, events):
    result = subprocess.run(
        [str(observer_binary)],
        input=json.dumps(events),
        check=True,
        capture_output=True,
        text=True,
    )
    swift_result = json.loads(result.stdout)
    assert swift_result == study.history(events)
    return swift_result


def test_same_time_signals_precede_settlements_and_collect_the_whole_cell(observer_binary):
    result = decide(
        observer_binary,
        [
            event(100, "same-time-query", payer=True),
            event(100, "z-plan", net=-1.0),
            event(100, "a-plan", net=-2.0),
            event(101, "after-query", payer=True),
        ],
    )

    assert result == {
        "same-time-query": {"prior": [], "settled": 0, "drop": False},
        "after-query": {"prior": ["a-plan", "z-plan"], "settled": 100, "drop": True},
    }


def test_zero_or_positive_plan_prevents_strict_all_loss_drop(observer_binary):
    result = decide(
        observer_binary,
        [
            event(10, "loss", net=-1.0),
            event(10, "zero", net=0.0),
            event(10, "profit", symbol="ETH", net=0.01),
            event(11, "mixed", payer=True),
            event(11, "eth", symbol="ETH", payer=True),
            event(12, "virtual", payer=False),
        ],
    )

    assert result == {
        "mixed": {"prior": ["loss", "zero"], "settled": 10, "drop": False},
        "eth": {"prior": ["profit"], "settled": 10, "drop": False},
        "virtual": {"prior": ["loss", "zero"], "settled": 10, "drop": False},
    }


def test_symbol_full_subtype_and_direction_are_independent_cells(observer_binary):
    result = decide(
        observer_binary,
        [
            event(1, "btc-m1-long-loss", net=-3.0),
            event(1, "eth-m1-long-loss", symbol="ETH", net=-3.0),
            event(1, "btc-m2-long-loss", model="M2-A", net=-3.0),
            event(1, "btc-m1-short-loss", side=-1, net=-3.0),
            event(2, "btc-m1-long", payer=True),
            event(2, "eth-m1-long", symbol="ETH", payer=True),
            event(2, "btc-m2-long", model="M2-A", payer=True),
            event(2, "btc-m1-short", side=-1, payer=True),
        ],
    )

    assert result == {
        "btc-m1-long": {"prior": ["btc-m1-long-loss"], "settled": 1, "drop": True},
        "eth-m1-long": {"prior": ["eth-m1-long-loss"], "settled": 1, "drop": True},
        "btc-m2-long": {"prior": ["btc-m2-long-loss"], "settled": 1, "drop": True},
        "btc-m1-short": {"prior": ["btc-m1-short-loss"], "settled": 1, "drop": True},
    }


def test_newer_settlement_batch_replaces_previous_and_future_rows_do_not_rewrite_prefix(observer_binary):
    prefix = [
        event(10, "old-a", net=-1.0),
        event(10, "old-b", net=-2.0),
        event(11, "before-reset", payer=True),
        event(20, "new-loss", net=-3.0),
        event(20, "new-zero", net=0.0),
        event(21, "after-reset", payer=True),
    ]
    extended = prefix + [
        event(30, "future-loss", net=-4.0),
        event(31, "after-future", payer=True),
    ]

    before = decide(observer_binary, prefix)
    after = decide(observer_binary, extended)

    assert before["before-reset"] == {"prior": ["old-a", "old-b"], "settled": 10, "drop": True}
    assert before["after-reset"] == {"prior": ["new-loss", "new-zero"], "settled": 20, "drop": False}
    assert {key: after[key] for key in before} == before
    assert after["after-future"] == {"prior": ["future-loss"], "settled": 30, "drop": True}


def test_later_leg_close_controls_visibility_not_the_first_fill(monkeypatch, observer_binary):
    step = study.m.o.FIVE
    grid = [step*i for i in range(9)]
    original = dict(symbol="BTC", model="M1-A", side=1)
    proof = {}
    tickets = []
    for key, i, payer in (("initial", 1, True), ("same", 5, True), ("later", 6, True), ("other", 7, False)):
        proof[key] = dict(original, signal=grid[i-1], quote=grid[i], payer=payer)
        legs = [dict(j=j, exit_time=grid[j]-5) for j in ((2, 4) if i == 1 else (7, 8))]
        tickets.append(dict(original, i=i, time=grid[i], event=key, legs=legs))
    monkeypatch.setattr(study.loss.pairs, "native", lambda t, market, grid: {"net": -1.0})
    events, receipts = study.notices(tickets, proof, {}, grid)
    assert receipts["initial"]["settled"] == grid[4]
    assert "other" not in receipts
    decisions, cuts = study.verify(events, observer_binary)
    assert cuts == 4
    assert not decisions["same"]["drop"]
    assert decisions["later"]["drop"] and not decisions["other"]["drop"]


def test_invalid_stream_refused():
    with pytest.raises(ValueError):
        study.history([event(4, "new", payer=True), event(3, "old", net=-1.)])
    with pytest.raises(ValueError):
        study.history([event(4, "corrupt", net=float("nan"))])
    with pytest.raises(ValueError):
        study.history([event(4, "first", net=0.), event(4, "first", net=-1.)])
