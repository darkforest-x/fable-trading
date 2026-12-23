"""Parity tests on the exact inputs for the combined path."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_held_path as s


def test_parents_seven_adjacent_windows():
    dates = [s.o.millis(v) for v in s.config()["dates_utc_exclusive"]]
    books = {**s.q.earlier(), **s.a.existing()}
    assert tuple(books) == s.NAMES
    assert len(dates) == 8
    for i, n in enumerate(s.NAMES):
        lo, hi = dates[i : i + 2]
        assert all(v[0]["window"] == [lo, hi] for v in books[n])


def test_overlap_or_reset_is_detected():
    def group(end, n=4):
        return {
            key: {
                k: {
                    "end": end,
                    "trades": n,
                    "win": n,
                    "max_dd": 0.1,
                    "components": {"net": end - 1000},
                    "monthly": range(42),
                    "six_month_windows": 37,
                }
                for k in s.h.GROUPS
            }
            for key in s.q.ARMS
        }

    sources = [{"total": group(1100)}, {"total": group(1200)}]
    s.check_totals(group(1320, 8), sources)
    for end, n in [(1300, 8), (1320, 7)]:
        with pytest.raises(AssertionError):
            s.check_totals(group(end, n), sources)


def test_cumulative_ledger_reconciles_with_both_immutable_parent_ledgers():
    import csv
    import gzip
    import json
    from datetime import datetime

    out = json.loads((s.ROOT / "summary.json").read_text())
    assert out["checks"] == {"accounts": 56, "windows": 787}
    daily = json.loads(gzip.decompress((s.ROOT / "okx60-daily.json.gz").read_bytes()))
    bounds = list(map(s.o.millis, s.config()["dates_utc_exclusive"]))
    for tag in s.q.ARMS:

        def rows(path, tag=tag):
            with (path / f"okx60-{tag}.csv").open(encoding="utf-8-sig") as f:
                return list(csv.DictReader(f))

        prev = rows(s.q.ROOT)
        suffix = rows(s.w.ROOT if tag == "prior20" else s.a.ROOT)
        actual = rows(s.ROOT)
        factor = 1 + sum(float(v["净盈亏U"] or 0) for v in prev) / 1000
        assert len(actual) == out["total"][tag]["signals"] == len(prev) + len(suffix)
        for i, (v, u) in enumerate(zip(actual, prev + suffix)):
            assert v["事件ID"] == u["事件ID"] and v["账户状态"] == u["账户状态"]
            for k in (
                "净盈亏U",
                "手续费U",
                "滑点U",
                "资金费成本U",
                "持仓数量",
                "入场盯市权益U",
            ):
                assert float(v[k] or 0) == pytest.approx(
                    float(u[k] or 0) * (1 if i < len(prev) else factor)
                )
            quoted = datetime.fromisoformat(v["报价UTC"]).timestamp()
            assert quoted - datetime.fromisoformat(v["确认时间UTC"]).timestamp() == 300
        record = out["total"][tag]
        for group in s.h.GROUPS:
            path = daily[tag][group]
            assert [k for k, _ in path] == list(
                range(bounds[0] + s.w.DAY, bounds[-1] + 1, s.w.DAY)
            )
            assert path[-1][1] == pytest.approx(record[group]["end"])
            assert len(record[group]["counts"]) == 7
            assert record[group]["six_month_windows"] == 37
            assert record[group]["net"] == pytest.approx(
                sum(record[group]["monthly"].values())
            )
