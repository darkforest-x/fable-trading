"""Native order amendment, path and fee checks with a tiny synthetic tape."""

import numpy as np
import pytest

from yoyo.research_workspace.execute_m1d_ote import M5, replay, combine


def tape(mode="modify"):
    pytest.importorskip("nautilus_trader")
    cm = 1700000100000 + np.arange(5) * M5
    # At bar 1 the old short 107 survives a 106 high and 98 low. The
    # replacement 105 must only match on bar 2, then cross Mid on bar 3.
    candles = np.array(
        [
            [100, 101, 99, 100],
            [100, 106, 98, 101],
            [101, 105, 100, 104],
            [104, 104, 94, 96],
            [96, 98, 89, 92],
        ],
        float,
    ).T
    edits = [dict(bar_i=1, action="modify", entry=105.0, stop=111.0)]
    if mode == "invalid":
        edits[0]["entry"] = 100.0
    if mode == "old":
        candles[1, 1] = 108
    if mode == "mid":
        candles[2, 1] = 94
    if mode == "both":
        candles[1, 2] = 112
        candles[2, 2] = 89
    o = dict(
        event=1,
        arm="C",
        draw=0,
        entry_i=0,
        end_i=4,
        expire_i=3,
        order_mode="limit",
        entry=107.0,
        stop=111.0,
        mid=95.0,
        opp=90.0,
        changes=edits,
    )
    status, rows = replay([o], cm, candles, 1.0)
    return status, rows, o, cm


def test_native_no_retroactive_fill_and_fee_reconciliation():
    status, rows, o, cm = tape()
    assert status[0]["amendments"] == 1 and rows[0][0][1] == 2
    assert rows[0][0][0].entry == 105.0
    x = combine(o, rows[0], cm, (np.array([]), np.array([]), set()), np.zeros(len(cm)))
    assert x["gross_r"] == pytest.approx((105 - 92.5) / 6)
    assert x["fee_r"] == pytest.approx(0.0002 * (105 + 92.5) / 6)


def test_old_limit_wins_before_edit():
    status, rows, _, _ = tape("old")
    assert status[0]["amendments"] == 0 and rows[0][0][0].entry == 107.0


@pytest.mark.parametrize(
    "mode,reason",
    [("mid", "returned_to_monday_range"), ("invalid", "amendment_not_resting")],
)
def test_cancel_before_next_match(mode, reason):
    status, rows, _, _ = tape(mode)
    assert not rows and status[0]["status"] == reason


def test_stop_first_when_both_prices_crossed():
    _, rows, _, _ = tape("both")
    assert all(
        r.reason == 1 and r.exit_price == 111 and r.ambiguous for r, i, j in rows[0]
    )


def test_static_projection_matches_full_native_tape():
    pytest.importorskip("nautilus_trader")
    from yoyo.research_workspace.execute_m1d_ote import tape_indices

    rng = np.random.default_rng(20261214)
    c = 1000 + np.cumsum(rng.integers(-5, 6, 500))
    o = np.r_[c[0], c[:-1]]
    prices = np.array([o, np.maximum(o, c) + 2, np.minimum(o, c) - 2, c], float)
    cm = 1700000100000 + np.arange(len(c)) * M5
    orders = []
    for j in range(24):
        i = 10 * j
        limit = j % 2 == 0
        px = float(c[i])
        orders.append(
            dict(
                event=j,
                arm="B" if limit else "A",
                draw=0,
                entry_i=i,
                end_i=i + 235,
                expire_i=i + 9,
                order_mode="limit" if limit else "market",
                entry=px + 4 if limit else px,
                stop=px + 20,
                mid=px - 17,
                opp=px - 38,
                changes=[dict(bar_i=i + 3, action="modify", entry=px + 3, stop=px + 20)]
                if limit
                else [],
            )
        )
    assert len(tape_indices(orders, cm, prices)) < len(
        tape_indices(orders, cm, prices, compact=False)
    )

    def check(compact):
        status, rows = replay(orders, cm, prices, 1.0, compact=compact)
        return status, [
            (k, i, j, r.entry, r.exit_price, r.reason, r.net_r)
            for k, pair in rows.items()
            for r, i, j in pair
        ]

    assert check(True) == check(False)
