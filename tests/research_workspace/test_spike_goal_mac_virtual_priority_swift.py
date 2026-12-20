import json
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SWIFT_SOURCE = ROOT / "yoyo/research_workspace/spike_goal/radar/MacVirtualPriority.swift"


@pytest.fixture(scope="module")
def observer_binary(tmp_path_factory):
    binary = tmp_path_factory.mktemp("mac-virtual-priority") / "observer"
    subprocess.run(
        ["swiftc", "-O", "-parse-as-library", str(SWIFT_SOURCE), "-o", str(binary)],
        check=True,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return binary


def update(time, kind, event, symbol, score=0, payer=False):
    return {
        "time": time,
        "kind": kind,
        "event": event,
        "symbol": symbol,
        "score": score,
        "payer": payer,
    }


def decide(observer_binary, updates):
    result = subprocess.run(
        [str(observer_binary)],
        input=json.dumps(updates),
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def test_processes_releases_before_quotes_in_given_order(observer_binary):
    result = decide(
        observer_binary,
        [
            update(1, 1, "A", "BTC", 10, True),
            update(2, 0, "A", "BTC"),
            update(2, 1, "B", "ETH", 5),
        ],
    )

    assert result == [
        {"event": "A", "status": "funded", "evicted": ""},
        {"event": "B", "status": "virtual", "evicted": ""},
    ]


def test_equal_lowest_virtual_score_evicts_later_accepted_seat(observer_binary):
    result = decide(
        observer_binary,
        [
            update(1, 1, "V1", "ETH", 30),
            update(2, 1, "V2", "BTC", 30),
            update(3, 1, "P0", "SOL", 30, True),
            update(4, 1, "P", "XRP", 31, True),
        ],
    )

    assert result == [
        {"event": "V1", "status": "virtual", "evicted": ""},
        {"event": "V2", "status": "virtual", "evicted": ""},
        {"event": "P0", "status": "capacity", "evicted": ""},
        {"event": "P", "status": "funded", "evicted": "V2"},
    ]


def test_funded_seats_are_protected_and_virtual_cannot_replace_virtual(observer_binary):
    result = decide(
        observer_binary,
        [
            update(1, 1, "F", "BTC", 1, True),
            update(2, 1, "V", "ETH", 10),
            update(3, 1, "P", "SOL", 11, True),
            update(4, 1, "Q", "XRP", 999, True),
            update(5, 1, "W", "ADA", 1000),
        ],
    )

    assert result == [
        {"event": "F", "status": "funded", "evicted": ""},
        {"event": "V", "status": "virtual", "evicted": ""},
        {"event": "P", "status": "funded", "evicted": "V"},
        {"event": "Q", "status": "capacity", "evicted": ""},
        {"event": "W", "status": "capacity", "evicted": ""},
    ]


def test_release_requires_both_symbol_and_event(observer_binary):
    result = decide(
        observer_binary,
        [
            update(1, 1, "A", "ETH", 10, True),
            update(2, 0, "wrong-event", "ETH"),
            update(3, 1, "B", "ETH", 20),
            update(4, 0, "A", "ETH"),
            update(5, 1, "B", "ETH", 20),
        ],
    )

    assert result == [
        {"event": "A", "status": "funded", "evicted": ""},
        {"event": "B", "status": "symbol", "evicted": ""},
        {"event": "B", "status": "virtual", "evicted": ""},
    ]


def test_duplicate_symbol_does_not_consume_a_seat(observer_binary):
    result = decide(
        observer_binary,
        [
            update(1, 1, "A", "BTC", 10, True),
            update(2, 1, "B", "BTC", 20),
            update(3, 1, "C", "ETH", 5),
            update(4, 1, "D", "SOL", 30),
        ],
    )

    assert result == [
        {"event": "A", "status": "funded", "evicted": ""},
        {"event": "B", "status": "symbol", "evicted": ""},
        {"event": "C", "status": "virtual", "evicted": ""},
        {"event": "D", "status": "capacity", "evicted": ""},
    ]


def test_truncated_prefix_returns_only_decisions_seen_so_far(observer_binary):
    result = decide(
        observer_binary,
        [
            update(1, 1, "A", "BTC", 10, True),
            update(2, 1, "B", "ETH", 20),
        ],
    )

    assert result == [
        {"event": "A", "status": "funded", "evicted": ""},
        {"event": "B", "status": "virtual", "evicted": ""},
    ]
