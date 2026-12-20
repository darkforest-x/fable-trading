import pytest

from yoyo.research_workspace.spike_goal import mac_v6_opposite_prefix as study


def test_snapshot_uses_all_named_opposites_at_publication_only():
    at = 2*study.o.FIVE
    a = dict(keep=False, time=at, symbol="s", side=1, opposite=["k"], simultaneous=["k"])
    evidence = {"k": dict(symbol="s", side=-1, signal=at-study.o.FIVE)}
    b = dict(a, time=at+1, simultaneous=[])
    assert study.snapshot({"b": b, "a": a}, evidence) == {"k": ["a", "b"]}
    for bad in [dict(a, time=at-1), dict(a, simultaneous=[]), dict(a, side=-1), dict(a, keep=True)]:
        with pytest.raises(AssertionError):
            study.snapshot({"a": bad}, evidence)


def test_h4_structure_is_not_local_even_for_both_arm():
    event = dict(signal=3, symbol="s", side=1)
    job = ("prior", "H4Struct/V4.2-both/foo", event)
    row = dict(t=3, symbol="s", side=1, event="V4.2-both/foo", arm="V4.2-both")
    b = dict(period="prior", rows=[row], missing=[], start=1, expires=4)
    data = {"H4": dict(batches=[b, dict(b, period="winter")])}
    assert study.route(job, data) == ("H4", "rows", b, row)
    with pytest.raises(ValueError):
        study.route(job, {"H4": dict(batches=[b, b])})


def test_partial_support_does_not_count_as_complete():
    links = {"k": ["a", "b"], "j": ["b", "c"]}
    assert study.covered(links, {"k": 1}, {"j": 1}) == dict(
        total=3, links=4, complete=["a"], partial=["b"], unsupported=["c"])
    with pytest.raises(AssertionError):
        study.covered(links, {"k": 1}, {})
