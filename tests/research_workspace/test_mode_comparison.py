"""Compare observed native ranges without ordering intrabar highs before a reversal."""
import numpy as np
import pytest

from yoyo.research_workspace.playbook_recovery import mode_comparison as mc


def bars(n=200, step=86400):
    t = 1640995200 + np.arange(n) * step
    return np.column_stack([t, np.tile([99., 99., 96., 98., 1.], (n, 1))])


def box(a, start, end=0, high=110., low=100.):
    return dict(ready=int(a[start, 0]), end=int(a[end, 0]) if end else 0,
                low=low, high=high, mid=(low+high)/2, line=low-.618*(high-low))


def test_only_use_the_next_24_bars_and_first_excursion():
    a = bars()
    a[90, 3] = 70
    a[92, 3:5] = [93, 100]
    a[93, 3] = 80
    assert mc.bottom(a, 90, 100) == 93
    assert mc.bottom(a, 90, 101) == 80
    with pytest.raises(ValueError):
        mc.bottom(a, 176, 100)


def test_reclaim_wick_cannot_count_as_a_subsequent_touch():
    a = bars()
    a[90, 1:5] = [97, 115, 90, 102]
    a[114, 2] = 105
    a[115, 2] = 112
    assert mc.return_delay(a, 90, 100) == 0
    assert mc.targets(a, 90, 105, 110).tolist() == [1, 0, 0, 0]
    a[90, 4] = 110
    assert mc.targets(a, 90, 105, 110).tolist() == [1, 1, 1, 0]


def test_same_break_uses_common_low_and_prior_information_only():
    a = bars()
    a[89, 3] = 93
    a[90, 3:5] = [94, 100]
    a[91, 3] = 80
    study = mc.Study(a, "1D")
    modes = {"single": study.inspect([box(a, 80, 90)]),
             "both": study.inspect([box(a, 79, 90, high=120, low=101)])}
    r, = study.paired_breaks(modes)
    assert r["bottom"] == 94 and not r["fresh"]
    assert r["obs"] == pytest.approx([abs(94-line)*10000/98 for line in r["lines"]])
    assert modes["both"][0]["break"]["bottom"] == 80
    assert modes["single"][0]["sweep"]["reclaim"] == a[91, 0]


def test_visible_sweep_stops_at_successor_and_excludes_unfinished_labels():
    a = bars()
    a[80, 3] = 93.82
    a[81, 3] = 90
    a[185, 4] = 102
    a[184, 3] = 90
    a[185, 2] = 106
    x, y, z = mc.Study(a, "1D").inspect([box(a, 70), box(a, 81), box(a, 180)])
    assert "sweep" not in x
    assert y["sweep"]["obs"] == [0] and "recovery" not in y
    assert z["recovery"]["skip"] == "incomplete"


def test_random_disjoint_windows_and_trailing_volatility():
    a = bars()
    keys = np.zeros((len(a), 3), dtype=int)
    keys[[62, 120, 130], [0, 1, 2]] = 1
    ks = mc.controls(a, keys, 86400, 90, a[55, 0], a[166, 0])
    assert {54, 65, 115, 141} <= set(ks)
    assert not set(ks).intersection({53, 62, 66, 114, 120, 130, 142})
    keys = mc.strata(a, 86400)
    a[101:, 4] *= 2
    assert np.array_equal(mc.strata(a, 86400)[:101], keys[:101])


def test_paired_contrasts_filter_ties_and_exclude_ambiguous_clocks():
    row = dict(t=7, obs=[3, 1], lines=[2, 4], n=5, random=[4, 3], cluster=1)
    group = {"pairs": [row, dict(row, cluster=2), dict(row, lines=[4, 4])]}
    s = mc.summarize(mc.pairs({"a": group}, "break"))
    assert s["matched"] == 2 and s["interval"] == [[1., 1.]]
    b = dict(recovery=row)
    assert mc.unique_clocks([b, b], "recovery") == {}
    assert mc.unique_clocks([b], "recovery") == {7: b}


def test_no_label_across_time_splits():
    a = bars()
    a[:, 0] += mc.inv.SPLIT - a[120, 0]
    s = mc.Study(a, "1D")
    assert s.geometry(98, a[75, 0], 100., np.array([93.]))["skip"] == "split"
    assert s.geometry(128, a[118, 0], 100., np.array([93.]))["skip"] == "split"
    assert "obs" in s.geometry(128, a[121, 0], 100., np.array([93.]))


def test_native_archive_comparison_reconciles_coverage_and_same_clock_results():
    import gzip
    import json
    from yoyo.research_workspace.playbook_recovery import mode_contrasts as reader

    with gzip.open(reader.ARCHIVE) as stream:
        periods = json.load(stream)["periods"]
    for period, expected in {
        "1D": (25, 23, [2, 0], 7, [1, 0], [51, 13]),
        "1H": (903, 830, [38, 35], 417, [295, 193], [1760, 631]),
    }.items():
        p = periods[period]
        assert len(p["symbols"]) == 26
        comp = reader.compare(p)
        pairs, same, closer, recoveries, hits, n = expected
        assert (comp["break_pairs"], comp["same_line"], comp["closer"]) == (pairs, same, closer)
        assert comp["single_earlier"] == same
        assert comp["median_delay_seconds"] == 9 * mc.STEPS[period]
        assert comp["paired_recoveries"] == recoveries
        assert all(row[:2] == hits for row in comp["paired_hits"])
        s = [p["summary"][m]["recovery"] for m in mc.MODES]
        assert [r["matched"] for r in s] == n
        contrast = comp["matched_contrast"]
        assert contrast["valid_draws"] == 5000
        assert contrast["difference_pp"][:4] == pytest.approx(
            (np.array(s[1]["actual"]) - s[0]["actual"]) * 100)
        assert all(lo < 0 < hi for lo, hi in contrast["interval_pp"][:2])
        for g in p["symbols"].values():
            for m in mc.MODES:
                for b in g[m]:
                    if "sweep" in b:
                        assert b["ready"] < b["sweep"]["t"] <= (b["next_ready"] or mc.CUTOFF[period])
                    if "obs" in b.get("recovery", {}):
                        r = b["recovery"]
                        assert 0 <= r["t"] - b["sweep"]["t"] <= 24 * mc.STEPS[period]
                        assert r["close"] >= b["low"]
                        mid, high, mid_close, above = r["obs"]
                        assert mid >= high >= above and mid >= mid_close >= above


def test_pepe_daily_same_line_earlier_single_and_eth_hourly_single_only():
    import gzip
    import json
    from yoyo.research_workspace.playbook_recovery.mode_contrasts import ARCHIVE

    with gzip.open(ARCHIVE) as stream:
        periods = json.load(stream)["periods"]
    x, y = (periods["1D"]["symbols"]["PEPE"][m][-1] for m in mc.MODES)
    assert x["line"] == y["line"] == pytest.approx(2.568096e-6)
    assert x["ready"] + 16 * mc.DAY == y["ready"] < x["end"] == y["end"]
    assert x["break"]["bottom"] == y["break"]["bottom"] == 2.5132e-6
    assert x["recovery"]["skip"] == y["recovery"]["skip"] == "incomplete"
    eth = periods["1H"]["symbols"]["ETH"]
    assert eth["single"][-1]["line"] == pytest.approx(1305.18028)
    assert eth["both"][-1]["end"] < eth["single"][-1]["ready"]
