"""Test signed pre-quote M5 paths, common inputs and model eligibility."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1_family_held as f


def sample(side):
    t = 3 * f.o.QUARTER
    series = np.array(
        [
            [t + i * f.o.FIVE, 10, hi, lo, cl]
            for i, hi, lo, cl in [
                (-4, 15, 3, 12),
                (-3, 11, 9, 11),
                (-2, 10, 8, 9),
                (-1, 10, 8, 9),
                (0, 24, 1, 15),
            ]
        ],
        dtype=float,
    )
    if side == 1:
        series[:, 1:] = 20 - series[:, [1, 3, 2, 4]]
    row = {
        "t": t,
        "side": side,
        "mid": 10 + 2 * side,
        "target": 10 + 4 * side,
        "model": "M1-A" if side == 1 else "M1-B",
        "close": 10 + side,
        "symbol": "BTC-USDT-SWAP",
    }
    return row, series


@pytest.mark.parametrize("side", [1, -1])
def test_signed_confirmation(side):
    row, x = sample(side)
    v = f.path(row, x)
    assert f.z.a.held(v[0], v[1], v[4], v[5], v[6])
    assert f.edge(row) == 10
    x[0, 1:] = np.nan
    x[-1, 1:] = np.nan
    assert f.path(row, x) == v
    x[2, 4] = 10
    v = f.path(row, x)
    assert not f.z.a.held(v[0], v[1], v[4], v[5], v[6])
    with pytest.raises(ValueError):
        f.path(row, np.delete(x, 1, axis=0))


@pytest.mark.parametrize("side", [1, -1])
def test_fixed_room_and_prior_week(side):
    row, _ = sample(side)
    row.update(week="2025-12-01", t=f.o.millis("2025-12-02"), stop=10 - side * 2)

    def test_rank(position):
        return f.enough(row, {row["week"]: {row["symbol"]: [position, None]}})

    assert test_rank(20) and not test_rank(21) and not test_rank(0)
    row["stop"] -= side * 0.01
    assert not test_rank(20)


def test_inputs_are_first_seen_and_fully_reconciled():
    dataset, proof = f.inputs()
    assert tuple(dataset) == f.NAMES
    assert sum(x["first"] for x in proof["checks"].values()) == 1192
    assert sum(x["room_and_rank"] for x in proof["checks"].values()) == 739
    seen = set()
    for rows, tickets, _, _ in dataset.values():
        orders = {t["event"]: t for t in tickets if t["draw"] == 0}
        for row in rows:
            key = row["event"]
            assert key not in seen
            seen.add(key)
            assert row["entry_time"] == orders[key]["time"] == row["t"] + f.o.FIVE
            assert row["entry"] == orders[key]["price"]
            assert row["side"] * (row["target"] - row["mid"]) > 0
            assert abs(f.edge(row) + row["target"] - 2 * row["mid"]) < 1e-9
    assert len(seen) == 783


def test_archived_upper_edge_preserves_its_native_precision():
    assert (
        f.edge({"model": "M1-D", "symbol": "SHIB-USDT-SWAP", "high": 0.000015714})
        == 0.000015714
    )


def test_choice_only_beats_base_with_volume_and_return_and_annual_pass():
    def result(net, count, good):
        return {"all": {"net": net, "trades": count}, "pass": good}

    cases = {
        "D": result(2, 5, False),
        "DA": result(1, 7, True),
        "DB": result(4, 5, True),
        "DC": result(3, 9, False),
        "DABC": result(2, 7, True),
    }
    assert f.choose(cases) is None
    cases["DC"]["pass"] = True
    assert f.choose(cases) == "DC"
    cases["DA"] = result(3, 8, True)
    assert f.choose(cases) == "DA"


def test_each_family_reconciles_gates_capacity_and_both_draws():
    import csv
    import gzip
    import json
    from datetime import datetime

    out = json.loads((f.ROOT / "summary.json").read_text())
    locked = json.loads(
        gzip.decompress((f.ROOT / "okx60-selection.json.gz").read_bytes())
    )
    assert locked["selected"] == f.choose(locked["scores"]) == out["selected"]
    assert locked["scores"] == out["periods"]["first_year"]
    book = json.loads(
        gzip.decompress((f.ROOT / "okx60-accounts.json.gz").read_bytes())
    )["record"]
    evidence = json.loads(
        gzip.decompress((f.ROOT / "okx60-observations.json.gz").read_bytes())
    )
    baseline = json.loads((f.z.a.ROOT / "summary.json").read_text())
    assert out["total"]["D"] == baseline["total"]["held20"]
    assert evidence["gates"] == book["gates"]
    for key, v in evidence["paths"].items():
        sign = key.split("/")[-2][-1]
        inside = max(v[:2]) >= v[6] > max(v[4:6])
        assert evidence["gates"][key] == [
            tag for tag in f.ARMS if inside and sign in tag
        ]
    for tag, v in out["total"].items():
        with (f.ROOT / ("okx60-" + tag + ".csv")).open(encoding="utf-8-sig") as stream:
            rows = list(csv.DictReader(stream))
        assert {v["事件ID"] for v in rows} == {
            k for k, mask in evidence["gates"].items() if tag in mask
        }
        assert len(rows) == v["signals"] == v["paired_delta_r"]["n"]
        net = []
        for row in rows:
            assert row["模型"][-1] in tag
            assert (
                datetime.fromisoformat(row["报价UTC"])
                - datetime.fromisoformat(row["确认时间UTC"])
            ).total_seconds() == 300
            if row["账户状态"] != "已成交":
                assert not row["净盈亏U"]
                continue
            pnl = float(row["净盈亏U"])
            net.append(pnl)
            assert float(row["毛盈亏U"]) - sum(
                float(row[k]) for k in ("手续费U", "滑点U", "资金费成本U")
            ) == pytest.approx(pnl)
        assert len(net) == v["all"]["trades"]
        assert sum(net) == pytest.approx(v["all"]["net"])
        assert sum(x > 0 for x in net) == v["all"]["win"]
