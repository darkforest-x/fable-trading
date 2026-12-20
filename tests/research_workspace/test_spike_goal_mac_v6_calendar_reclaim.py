import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_calendar_reclaim as study


def query(at, keys, sides, mark, scope="w/A"):
    return dict(time=at, scope=scope, kind=0, events=list(keys), sides=sides, close=mark)


def release(at, keys, sides, prices, flags=None, scope="w/A"):
    return dict(time=at, scope=scope, kind=1, events=list(keys), sides=sides, entries=prices,
                stops=flags or [True]*len(sides))


def stream():
    return [query(1, "a", [1], 103), release(1, "qr", [1, 1], [101, 102]),
            query(2, "b", [1], 103, "v/A"), query(2, "de", [1, -1], 103),
            query(2, "c", [1], 103, "w/B"), query(3, "f", [1], 104),
            release(3, "st", [-1, -1], [97, 99]), query(4, "gh", [1, -1], 96),
            release(4, "x", [1], [100]), query(5, "i", [1], 100), query(6, "j", [1], 101)]


def test_strict_recovery_of_entire_batch_and_same_time_publication():
    result = study.inspect(stream())
    assert [k for k, row in result.items() if row["supplement"]] == ["d", "h"]
    assert result["d"]["parents"] == result["e"]["parents"] == ["q", "r"]
    assert result["h"]["hurdle"] == 97 and result["e"]["reason"] == "other_side"
    assert result["i"]["reason"] == "not_reclaimed" and not result["j"]["parents"]
    altered = stream()
    altered[3]["close"] = 101.5
    altered[7]["close"] = 98
    assert not any(d["supplement"] for d in study.inspect(altered).values())


@pytest.mark.parametrize("sides,flags", [([1, -1], [True, True]), ([1, 1], [True, False])])
def test_latest_mixed_settlement_overwrites_the_earlier_clean_stop(sides, flags):
    events = [release(1, "a", [1], [100]), release(2, "bc", sides, [101, 102], flags),
              query(3, "d", [1], 104)]
    assert not study.inspect(events)["d"]["parents"]
    with pytest.raises(ValueError):
        study.inspect(events[::-1])
    with pytest.raises(ValueError):
        study.inspect([events[0], events[0]])


def test_bad_prices_cannot_clear_filter_and_later_receipts_cannot_leak():
    for value in [0, float("inf"), float("nan")]:
        with pytest.raises(ValueError):
            study.inspect([query(2, "c", [1], value)])
        with pytest.raises(ValueError):
            study.inspect([release(1, "b", [1], [value])])
    original = stream()
    changed = original[:5]+[release(10, "z", [-1], [9999])]
    assert study.inspect(changed) == {k: v for k, v in study.inspect(original).items() if v["signal"] <= 2}


@pytest.mark.skipif(not shutil.which("swiftc"), reason="Requires Swift observer")
def test_swift_prefix_and_independent_join(tmp_path):
    assert study.verify(stream(), study.build(tmp_path)) == study.inspect(stream())
