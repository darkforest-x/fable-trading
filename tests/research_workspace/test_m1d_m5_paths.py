"""Chronological gate selection and M5 information boundaries."""

import pytest

from yoyo.research_workspace.spike_goal import m1d_m5_paths as v


def test_locked_universe_and_cut():
    cfg = v.config()
    assert cfg["dates_utc_exclusive"][4] == "2024-06-01"
    assert cfg["arms"][:2] == ["prior20", "held20"]


@pytest.mark.parametrize(
    "row,flags",
    [
        ((101, 100, 99, 98, 100, 99, 100, 1), (True, False, True)),
        ((99, 101, 103, 98, 100, 99, 100, 20), (False, False, False)),
        ((99, 101, 100, 99, 99, 98, 100, 20), (True, True, True)),
        ((101, 101, 100, 100, 99, 100, 100, 20), (False, False, False)),
        ((101, 101, 100, 100, 99, 98, 100, 21), (False, False, False)),
        ((101, 101, 100, 100, 99, 98, 100, 0), (False, False, False)),
        ((99, 99, 101, 98, 97, 96, 100, 17), (False, True, False)),
    ],
)
def test_path_decisions(row, flags):
    assert tuple(v.path_gate(*row, i) for i in range(3)) == flags


def test_selection_requires_every_gate_and_only_uses_development():
    def period():
        return {
            k: {"pass": True, "all": {"trades": 10, "net": 5.0}} for k in v.CANDIDATES
        }

    ys, hs = [period(), period()], [period() for _ in range(4)]
    a, b, c = v.CANDIDATES
    assert v.choose(ys, hs) == a
    hs[0][c]["all"]["trades"] = 11
    assert v.choose(ys, hs) == c
    hs[1][c]["pass"] = False
    hs[3][a]["all"]["net"] = 4.9
    assert v.choose(ys, hs) == b
    ys[0][b]["pass"] = ys[0][a]["pass"] = False
    assert v.choose(ys, hs) is None
    with pytest.raises(AssertionError):
        v.choose(ys, hs + [period()])


def test_lock_prepares_valid_json_before_creating_any_file(tmp_path):
    dst = tmp_path / "locked.json"
    with pytest.raises(TypeError):
        v.seal(dst, {"test": object()})
    assert not dst.exists()
    v.seal(dst, {"selected": "first"})
    v.seal(dst, {"selected": "first"})
    with pytest.raises(AssertionError):
        v.seal(dst, {"selected": "change"})


def test_archive_and_locked_development_decision():
    import csv
    import json

    summary = json.loads((v.ROOT / "summary.json").read_text())
    lock = json.loads((v.ROOT / "okx60-selection.json").read_text())
    assert lock["cutoff"] == v.o.millis("2024-06-01")
    assert lock["source"] == v.o.sha(v.e.Path(v.__file__))
    periods = list(summary["periods"].values())
    years = list(summary["years"].values())
    assert v.choose(years[:2], periods[:4]) == lock["selected"] is None
    assert not any(summary["passes"].values())
    source = v.w.feed.archived(v.ROOT, "okx60-accounts.json.gz")
    phases = v.w.feed.archived(v.ROOT, "okx60-phases.json.gz")
    for idx, tag in enumerate(v.CANDIDATES):
        expected = {
            k
            for k, p in source["subbars"].items()
            if v.path_gate(*p, source["events"][k]["rank"], idx)
        }
        with (v.ROOT / ("okx60-" + tag + ".csv")).open(encoding="utf-8-sig") as src:
            rows = list(csv.DictReader(src))
        trades = [float(row["净盈亏U"]) for row in rows if row["账户状态"] == "已成交"]
        assert {row["事件ID"] for row in rows} == expected
        result = summary["total"][tag]["all"]
        assert (
            len(trades) == result["trades"]
            and sum(x > 0 for x in trades) == result["win"]
        )
        assert sum(trades) == pytest.approx(result["net"])
        for group in v.h.GROUPS:
            first, last = [
                phases[name][tag][group] for name in ("development", "later")
            ]
            assert first["end"] * last["end"] / v.c.CAPITAL == pytest.approx(
                summary["total"][tag][group]["end"]
            )
