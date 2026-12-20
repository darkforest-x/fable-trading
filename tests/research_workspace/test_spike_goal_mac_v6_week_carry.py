from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_week_carry as study


def day(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=ZoneInfo("America/New_York")).timestamp()*1000)


@pytest.mark.parametrize("start,end,hours", [("2026-03-02", "2026-03-09", 167),
                                              ("2026-10-26", "2026-11-02", 169)])
def test_calendar_respects_both_dst_boundaries_and_requires_full_history(start, end, hours):
    a, b = day(start), day(end)
    assert b-a == hours*3600000
    q = study.query("a", b+1, "M2-A", 1, a)
    assert q["previous"] == f"{a}/M2-A/1" and q["ready"]
    assert not study.query("x", b+1, "M2-A", 1, a+1)["ready"]
    with pytest.raises(ValueError):
        study.query("y", a-1, "M1-B", -1, a)


def messages(net=2., late=False):
    a, b = day("2026-03-02"), day("2026-03-09")
    result = []
    for k, value in [("a", net), ("b", -1.)]:
        q = study.query(k, a+100, "M1-A", 1, a)
        extra = {name: q[name] for name in ("key", "scope", "start", "end")}
        at = b+int(late) if k == "a" else b-1
        result.extend([q, dict(extra, kind=1, at=a+200), dict(extra, kind=2, at=at, net=value)])
    for k, offset, model, side in [("c", 0, "M1-A", 1), ("d", 2, "M1-A", 1),
                                    ("e", 2, "M1-B", 1), ("f", 2, "M1-A", -1)]:
        result.append(study.query(k, b+offset, model, side, a))
    return sorted(result, key=lambda e: (e["at"], e["kind"], e["key"]))


def test_only_complete_strictly_positive_same_model_and_direction():
    proof, groups = study.inspect(messages())
    assert {k: t["reason"] for k, t in proof.items()} == dict(
        a="partial", b="partial", c="boundary", d="positive", e="empty", f="empty")
    assert len(groups) == 1
    assert study.inspect(messages(1.))[0]["d"]["reason"] == "nonpositive"
    assert study.inspect(messages(late=True))[0]["d"]["reason"] == "pending"


def test_future_mutation_and_unpublished_suffix_do_not_change_prior_decisions():
    rows = messages()
    z = next(i for i, e in enumerate(rows) if e["kind"] == 2 and e["key"] == "a")
    early = study.inspect(rows[:z])[0]
    assert list(early) == ["a", "b", "c"]
    amended = study.inspect(messages(-200.))[0]
    assert early == {k: amended[k] for k in early} and not amended["d"]["supplement"]
    with pytest.raises(ValueError):
        study.inspect(rows[::-1])
    with pytest.raises(AssertionError):
        study.inspect([dict(rows[0], net=1.)])
    with pytest.raises(AssertionError):
        study.inspect(rows[:z]+[rows[z]]+rows[z:])


def test_swift_and_closed_week_join_agree_on_positive_zero_and_pending(tmp_path):
    exe = study.build(tmp_path)
    for sequence in (messages(), messages(1.), messages(late=True)):
        assert study.verify(sequence, exe) == study.inspect(sequence)
