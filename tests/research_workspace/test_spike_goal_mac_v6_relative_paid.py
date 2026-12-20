import json

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_relative_paid as study


def _row(symbol, at, score, final, funded=()):
    return dict(contract=(symbol, at), score=score, final=final, funded=list(funded))


def test_payment_observer_reuses_prior_settlement_labels_and_strict_gate(monkeypatch):
    definitions = {
        "paid-cross": (1, 1000, 900, 0.02, True),
        "unsettled-cross": (-1, 1100, 0, None, True),
        "unpaid-noncross": (1, 1200, 1000, -0.01, False),
        "paid-noncross": (-1, 1300, 1200, -0.03, False),
    }
    gates = {}
    evidence = {}
    tickets = []
    for event, (side, signal, settlement, rate, cross) in definitions.items():
        gates[event] = dict(symbol="BTC-USDT-SWAP", side=side, signal=signal,
                            settlement=settlement, rate=rate,
                            keep=rate is not None and rate * side > 0)
        evidence[event] = dict(symbol="BTC-USDT-SWAP", side=side, signal=signal,
                               supplement=cross)
        tickets.append(dict(event=event, symbol="BTC-USDT-SWAP", side=side,
                            time=signal + study.m.o.FIVE, draw=0))

    captured = []

    def synthetic_observer(executable, *, input):
        assert executable == ["synthetic-paid-observer"]
        requests = json.loads(input)
        captured.append(requests)
        flags = [request["rate"] is not None and request["rate"] * request["side"] > 0
                 for request in requests]
        return json.dumps(flags).encode()

    monkeypatch.setattr(study.subprocess, "check_output", synthetic_observer)
    records, detail = study.observe_payment(
        [None, {"tickets": tickets}, None, None, None, gates],
        {"evidence": evidence, "invited": 2, "detail": {"source": "archived"}},
        "synthetic-paid-observer",
    )

    assert {event for event, row in records.items() if row["payer"]} == {"paid-cross", "paid-noncross"}
    assert [event for event, row in records.items() if row["supplement"]] == ["paid-cross"]
    assert detail == {"source": "archived", "offered": 2, "withheld": 1}
    assert [len(batch) for batch in captured] == [1, 2]
    assert captured[-1] == [
        {"side": 1, "signal": 1000, "settlement": 900, "rate": 0.02},
        {"side": -1, "signal": 1100, "settlement": 0, "rate": None},
    ]

    for settlement in (1000, 1001):
        invalid = dict(gates, **{
            "paid-cross": dict(gates["paid-cross"], settlement=settlement)
        })
        with pytest.raises(AssertionError):
            study.observe_payment(
                [None, {"tickets": tickets}, None, None, None, invalid],
                {"evidence": evidence, "invited": 2, "detail": {}},
                "synthetic-paid-observer",
            )


def test_incumbent_witnesses_follow_quote_priority_and_release_boundaries():
    prefix = study.rule.PREFIX
    rows = [
        ("a", "X", 10, 100, 12, "funded", False),
        ("b", "Y", 10, 90, 15, "virtual", False),
        ("c", "Z", 10, 80, 20, "capacity", False),
        ("d", "Y", 11, 70, 14, "symbol", False),
        ("e", "W", 12, 100, 16, "funded", False),
        ("f", "V", 15, 80, 18, "funded", False),
        ("g", "X", 20, 100, 27, "funded", False),
        ("new-v", "Y", 20, 90, 27, "virtual", True),
        ("i", "Z", 21, 80, 30, "capacity", False),
        ("j", "Q", 22, 70, 35, "capacity", False),
        ("k", "R", 30, 100, 40, "funded", False),
        ("l", "S", 30, 90, 40, "funded", False),
        ("m", "T", 31, 80, 40, "capacity", False),
        ("tie-a", "A", 40, 50, 50, "funded", False),
        ("tie-b", "B", 40, 50, 50, "virtual", False),
        ("tie-c", "C", 40, 40, 50, "capacity", False),
    ]
    ledger = {"calendar": {}, "broad": {}}
    states = {}
    keys = {}
    for event, symbol, at, score, final, status, is_broad in rows:
        key = prefix + event if is_broad else event
        target = ledger["broad" if is_broad else "calendar"]
        target[event if is_broad else key] = _row(symbol, at, score, final)
        states[key] = status
        keys[event] = key

    examined = {keys[event] for event in ("c", "d", "e", "f", "j", "m", "tie-c")}
    witnesses = study.incumbents(ledger, states, examined)

    assert witnesses[keys["c"]]["strict"] == "not_full"
    assert [seat["event"] for seat in witnesses[keys["c"]]["held"]] == ["a", "b"]
    assert witnesses[keys["d"]]["status"] == "symbol"
    assert witnesses[keys["d"]]["strict"] == "standing_virtual"
    assert [seat["event"] for seat in witnesses[keys["e"]]["held"]] == ["b"]
    assert witnesses[keys["e"]]["strict"] == "not_full"
    assert [seat["event"] for seat in witnesses[keys["f"]]["held"]] == ["e"]
    assert witnesses[keys["j"]]["strict"] == "new_virtual"
    assert witnesses[keys["j"]]["held"][1]["event"] == prefix + "new-v"
    assert witnesses[keys["m"]]["strict"] == "funded_only"
    assert witnesses[keys["tie-c"]]["strict"] == "not_full"
    assert [seat["event"] for seat in witnesses[keys["tie-c"]]["held"]] == ["tie-a", "tie-b"]

    with pytest.raises(AssertionError):
        study.incumbents(ledger, dict(reversed(list(states.items()))), examined)


def test_survivor_check_preserves_exact_ordered_identity():
    before = {
        "states": {"a": "funded", "b": "capacity", "c": "funded", "d": "virtual"},
        "orders": [{"event": "a"}, {"event": "c"}],
    }
    after = {"states": {"a": "funded", "c": "funded"},
             "orders": [{"event": "a"}, {"event": "c"}]}

    assert study.survivors(before, after, {"b", "d"}) is None

    reordered = {"states": {"c": "funded", "a": "funded"},
                 "orders": [{"event": "c"}, {"event": "a"}]}
    with pytest.raises(AssertionError):
        study.survivors(before, reordered, {"b", "d"})


def test_reconcile_separates_restored_displacement_from_new_displacement():
    locked = "4/8@2x7"
    ledger = {
        "calendar": {
            "block": _row("X", 5, 70, 11),
            "displaced": _row("X", 10, 90, 15, [locked]),
            "kept": _row("X", 11, 80, 20, [locked]),
        },
        "broad": {},
    }
    before = {
        "delta": {"removed": ["displaced"]},
        "chronological": {
            "states": {"block": "virtual", "displaced": "symbol", "kept": "funded"},
            "orders": [{"event": "kept", "net": 7.0}],
        },
    }
    after = {
        "delta": {"removed": ["kept"]},
        "chronological": {
            "states": {"displaced": "funded", "kept": "symbol"},
            "orders": [{"event": "displaced", "net": -2.0}],
        },
    }

    result = study.reconcile(before, after, ledger)

    row = result["events"]["displaced"]
    assert row["old"]["status"] == "symbol"
    assert row["new"]["status"] == "funded"
    assert row["restored"] is True and row["new_net"] == -2.0
    assert result["groups"]["not_full"] == {"n": 1, "restored": 1, "win": 0, "net": -2.0}
    assert result["newly_displaced"] == ["kept"]
    assert result["states"] == {"symbol": 1}
