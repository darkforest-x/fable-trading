import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_stop_flip as study


def batch(at, key, side, stops=None, scope="w/S"):
    return dict(time=at, scope=scope, events=list(key), kind=int(stops is not None),
                sides=side, **({} if stops is None else dict(stops=stops)))


def test_initial_stop_requires_both_legs_and_uncontested_bar():
    a, b = [dict(key="event/"+part, j=10, reason=1, ambiguous=False) for part in "01"]
    quote = dict(side=1, last=10, legs=[a, b], targets=[105, 110], stop=95)
    assert study.classify(quote, 95, 104) == "clean"
    assert study.classify(quote, 94, 105) == "overlap"
    assert study.classify(quote, 96, 101) == "miss"
    for update in [dict(j=9), dict(reason=5), dict(reason=4), dict(ambiguous=True)]:
        assert study.classify(dict(quote, legs=[a, dict(b, **update)]), 91, 99) != "clean"
    short = dict(quote, side=-1, stop=105, targets=[95, 90])
    assert study.classify(short, 96, 105) == "clean"
    assert study.classify(short, 95, 105) == "overlap"
    assert study.classify(short, 96, 104) == "miss"


def streams():
    return [batch(1, "a", [-1]), batch(1, "xy", [1, 1], [True, True]),
            batch(2, "b", [-1], scope="v/S"), batch(2, "c", [-1], scope="w/R"),
            batch(2, "def", [1, -1, -1]), batch(3, "g", [-1]),
            batch(4, "z", [-1], [True]), batch(5, "h", [-1]), batch(6, "i", [1])]


def test_consumption_is_per_signal_batch_after_receipt_and_per_coin_week():
    proof = study.inspect(streams())
    assert [k for k, q in proof.items() if q["supplement"]] == ["e", "f"]
    assert proof["e"]["parents"] == ["x", "y"] and proof["e"]["prior"] == 1
    assert proof["a"]["prior"] is proof["g"]["prior"] is proof["i"]["prior"] is None
    assert proof["h"]["prior"] == 4


@pytest.mark.parametrize("sides,stops", [([1, -1], [True, True]), ([1, 1], [False, True])])
def test_mixed_final_batch_overrides_clean_stop(sides, stops):
    rows = [batch(1, "x", [1], [True]), batch(2, "yz", sides, stops), batch(3, "a", [-1])]
    assert study.inspect(rows)["a"]["parents"] == []
    with pytest.raises(ValueError):
        study.inspect(rows[::-1])
    with pytest.raises(ValueError):
        study.inspect([rows[1], rows[1]])


@pytest.mark.skipif(not shutil.which("swiftc"), reason="Requires the offline Swift observer")
def test_swift_prefix_and_independent_strict_join(tmp_path):
    rows = streams()
    assert study.verify(rows, study.build(tmp_path)) == study.inspect(rows)
