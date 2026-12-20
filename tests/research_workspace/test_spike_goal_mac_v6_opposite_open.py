import pytest

from yoyo.research_workspace.spike_goal import mac_v6_opposite_open as study


def plan(symbol, sign, t, end):
    return dict(contract=[symbol, t, end+1, sign], signal=t-study.m.o.FIVE, final=end,
                legs=[[end-1, end-1], [end, end]])


def query(t):
    return dict(time=t, symbol="S", side=1)


def test_last_release_is_visible_and_same_close_conflicts_are_symmetric(tmp_path):
    exe = study.build(tmp_path)
    pool = {"q": plan("S", 1, 1, 12), "against": plan("S", -1, 2, 5),
            "other": plan("T", -1, 3, 7), "also": plan("S", -1, 3, 5)}
    queries = {str(t): query(t) for t in range(1, 6)}
    queries["reverse"] = dict(time=3, symbol="S", side=-1)
    out = study.screen(pool, queries, exe)
    assert out["1"]["keep"] and out["5"]["keep"]
    assert out["2"]["simultaneous"] == ["against"]
    assert out["3"]["opposite"] == ["against", "also"] and out["3"]["simultaneous"] == ["also"]
    assert out["reverse"]["opposite"] == ["q"]
    assert not out["4"]["keep"] and not out["4"]["simultaneous"]


def test_future_exit_is_absent_from_entry_messages():
    def initial(end):
        events = study.stream({"x": plan("S", 1, 1, end), "y": plan("S", -1, 2, end)}, {"a": query(3)})
        return [v for v in events if v["time"] <= 3]
    assert initial(5) == initial(500)
    assert not study.decide(initial(5))["a"]["keep"]
    with pytest.raises(ValueError):
        study.decide(initial(5)+initial(5))


def test_absolute_time_is_required_when_comparing_rolling_books():
    a = dict(a=dict(time=2, keep=True), b=dict(time=3, keep=True), c=dict(time=3, keep=False))
    b = dict(a=dict(time=4, keep=False), b=dict(time=3, keep=False), c=dict(time=3, keep=False, count=2))
    assert study.compare(a, b) == dict(shared=["b", "c"], different=["b", "c"], changed=["b"])
