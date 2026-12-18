import pytest

from yoyo.research_workspace.spike_goal import lines as l


def test_live_line_must_be_known_before_the_break():
    at = 2*l.FOUR
    row = dict(type="lineBreak",model="M2-B",dir="long",prevClose=99,prevLevel=100,
               ref=102,origin=101,line=[0,99,240,100],born=0)
    l.validate(row,at)
    with pytest.raises(AssertionError):
        l.validate(dict(row,born=14400),at)
    with pytest.raises(AssertionError):
        l.validate(dict(row,prevClose=101),at)
    l.validate(dict(row,model="M2-C",dir="short",prevClose=101,ref=100),at)


def test_confirmation_is_later_than_break_and_retest():
    q = l.o.QUARTER
    seq = [dict(stage="watch",t=0),dict(stage="retest",rv=.8,t=q),
           dict(stage="review",t=3*q,rv=2,close=90,msb=95)]
    x = dict(t=0,raw={"model":"M2-C"},history=seq)
    assert l.verdict(x) == "review"
    assert l.verdict(dict(x,history=seq[:2])) == "retest_cutoff"
    seq[-1]["t"] = 2*q
    with pytest.raises(AssertionError):
        l.verdict(x)


def test_default_observer_matches_every_original_review():
    data = l.p.archive(l.p.ROOT / "exp-spike-m2-lines-okx26-20261219-v1/okx26-m2-lines.json.gz",
                       "421975668dcf2074b97eb2cd3c4ce3014c2fa8bcac16f660fd6479e8dd87a96d")
    assert sum(b["checked"] for b in data["batches"]) == 4478
    assert sum(bool(b["prefix_check"]) for b in data["batches"]) == 3
    for name, n, reviews, visible in [("primary",229,13,45),("preceding",222,12,58)]:
        seq = [x for b in data["batches"] if b["period"] == name for x in b["events"]]
        assert len(seq) == n and sum(x["visible_end"] for x in seq) == visible
        assert sum(l.verdict(x)=="review" for x in seq) == reviews
        assert all(x["raw"]["model"]=="M2-B" for x in seq)


def test_support_is_scoped_to_the_prebreak_observer():
    a, b = l.observer_source(False), l.observer_source(True)
    assert b.count("tlShowSupport: true") == 1
    assert b.replace("settings: CloudV19Settings(tlShowSupport: true), ", "") == a == l.INC.read_text()


def test_auxiliary_support_does_not_rewrite_the_resistance_stream():
    data = l.p.archive(l.p.ROOT / "exp-spike-m2-support-okx26-20261219-v1/okx26-m2-support.json.gz",
                       "dc98e33a612e2a3f919527cb5a52d2560bd729c3dd8e72b3f99dad602c7ce1e3")
    old = l.p.archive(l.p.ROOT / "exp-spike-m2-lines-okx26-20261219-v1/okx26-m2-lines.json.gz", data["control"])
    assert len(old["batches"]) == len(data["batches"]) == 54
    for before,after in zip(old["batches"],data["batches"]):
        assert before == dict(after,events=[e for e in after["events"] if e["raw"]["model"]=="M2-B"])
    for name,n,final in (("primary",148,9),("preceding",180,6)):
        short = [e for b in data["batches"] if b["period"]==name for e in b["events"] if e["raw"]["model"]=="M2-C"]
        assert len(short) == n and sum(l.verdict(e)=="review" for e in short) == final
