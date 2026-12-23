import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_relative_btc as x


def test_utc_hour_ignores_the_current_bar_after_the_hour():
    w = x.o.FIVE
    data = np.array([[i * w, 5, 8, 4, 6] for i in range(16)], dtype=float)
    data[11, 4] = 7
    assert x.closed(data, 12 * w, 12) == x.closed(data, 15 * w, 12) == [0, 12 * w, 5, 7]
    assert x.closed(data, 15 * w, 3) == [12 * w, 15 * w, 5, 6]
    with pytest.raises(ValueError):
        x.closed(data[1:], 15 * w, 12)


def test_relative_sign_is_strict_and_needs_the_rejection():
    assert x.weak(1, 100, 99, 10, 10)
    assert x.weak(1, 100, 102, 10, 11)
    assert not x.weak(0, 100, 99, 10, 10)
    assert not x.weak(1, 100, 99, 10, 9)
    assert not x.weak(1, 100, 99, 100, 99)
    assert len(x.config()["arms"]) == 8


def test_same_time_btc_pair_exclusion_and_actual_capital():
    import csv
    import json

    cfg = x.config()
    res = json.loads((x.ROOT / "summary.json").read_text())
    comp = json.loads((x.parent.ROOT / "summary.json").read_text())
    assert all(x.o.sha(x.ROOT / key) == v for key, v in res["files"].items())
    for tag in ("prior20", "held20", "unranked"):
        assert res["total"][tag] == comp["total"][tag]
    pack = x.w.feed.archived(x.ROOT, x.INPUTS)
    assert len(pack["reference"]) == 297
    assert pack["checks"] == {"earlier": 57, "inspected": 50}
    audit = x.w.feed.archived(x.ROOT, "okx60-accounts.json.gz")
    for key, bars in pack["events"].items():
        row = audit["events"][key]
        gates = audit["record"]["gates"][key]
        for steps, tag, (i, j, op, cl, bop, bcl) in zip(x.STEPS, x.CANDIDATES, bars):
            assert j - i == steps * x.o.FIVE and j <= row["t"] < j + steps * x.o.FIVE
            assert (tag in gates) == ("unranked" in gates and cl * bop < op * bcl)
            if row["symbol"] == x.BTC:
                assert (op, cl) == (bop, bcl) and tag not in gates
    for tag in x.CANDIDATES:
        r = res["total"][tag]
        with (x.ROOT / f"okx60-{tag}.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))[1:]
        assert len({a[30] for a in rows}) == len(rows) == r["signals"]
        assert sum(bool(a[26]) for a in rows) == r["all"]["trades"]
        assert sum(float(a[26] or 0) for a in rows) == pytest.approx(r["all"]["net"])
        for group in x.e.h.GROUPS:
            c = r[group]["components"]
            assert r[group]["end"] == pytest.approx(
                cfg["risk"][0] + c["gross"] - c["fees"] - c["friction"] - c["funding"]
            )
            assert sum(
                res["exit_audit"][tag][group]["contribution"].values()
            ) == pytest.approx(r[group]["net"])
    selection = json.loads((x.ROOT / "okx60-selection.json").read_text())
    assert selection["cutoff"] == x.o.millis("2024-06-01")
    assert selection["selected"] == x.r.scoped(x.v.choose, CANDIDATES=x.CANDIDATES)(
        list(res["years"].values())[:2], list(res["periods"].values())[:4]
    )
