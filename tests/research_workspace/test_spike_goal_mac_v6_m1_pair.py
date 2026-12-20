import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_m1_pair as study


START = study.first.week_window(1785072600000)["start"]


def event(k, at, model, side=1):
    return dict(event=k, signal=START+at*study.m.o.FIVE, symbol="ETH", side=side, model=model, score=80)


def sample():
    return [event("a", 1, "M2-A"), event("b", 2, "M1-A"), event("c", 2, "M1-B", -1),
            event("d", 3, "M4-A"), event("e", 4, "M1-D", -1), event("f", 4, "M1-C"),
            event("g", 5, "M1-A"), event("h", 6, "M1-D", -1)]


def test_m1_only_and_opposite_sides_are_independent():
    stream, ignored = study.paired(sample(), START)
    assert set(ignored) == {"a", "d"}
    proof, _ = study.first.inspect(stream)
    assert {k for k, r in proof.items() if r["supplement"]} == {"e", "f"}
    assert proof["e"]["side"] == -1 and proof["f"]["side"] == 1
    assert proof["h"]["reason"] == "spent"


def test_same_batch_cannot_confirm_itself_or_rearm():
    stream, _ = study.paired([event("u", 2, "M1-C")]+sample(), START)
    proof, _ = study.first.inspect(stream)
    assert not any(v["supplement"] for v in proof.values() if v["side"] > 0)
    with pytest.raises(ValueError):
        study.paired([event("u", 1, "M1-B")], START)


@pytest.mark.skipif(not shutil.which("swiftc"), reason="Requires the offline Swift observer")
def test_swift_original_order_and_truncated_week(tmp_path):
    exe = study.first.build(tmp_path)
    proof, scopes = study.check(sample()[::-1], START, exe)
    assert len(scopes) == 2 and len(proof) == 8 and proof["a"]["reason"] == "other"
    assert {v["model"] for v in proof.values() if v["supplement"]} == {"M1-C", "M1-D"}
    partial, _ = study.check(sample(), START+study.m.o.FIVE, exe)
    assert not any(q["supplement"] for q in partial.values())
