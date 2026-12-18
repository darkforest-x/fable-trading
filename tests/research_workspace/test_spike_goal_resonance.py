import numpy as np

from yoyo.research_workspace.spike_goal import resonance as r


def prices(n):
    return np.column_stack([np.arange(n)*3600, np.full((n, 4), [10., 11., 8., 9.])])


def test_cannot_use_unclosed_bars_or_later_boxes():
    h = prices(4)
    h[1,3:5] = [7, 10]
    boxes = [dict(ready=0, line=8, low=10, recovery="future"),
             dict(ready=10800, line=7, low=9)]
    assert r.decide(h, boxes, 7199)["state"] == "no_sweep"
    g = r.decide(h, boxes, 7200)
    assert g["sweep"] == g["reclaim"] == 7200
    assert g["state"] == "recovered" and "recovery" not in g
    assert r.decide(h,boxes,10800)["state"] == "no_sweep"
    assert r.decide(h,boxes[1:],9000)["state"] == "unavailable"


def test_registered_recovery_deadline_and_first_sweep():
    h = prices(26)
    h[0,3] = h[23,3] = 7.
    boxes = [dict(ready=0,line=8.,low=10.)]
    h[25,4] = 10.
    assert r.decide(h, boxes, 26*3600)["state"] == "no_recovery"
    h[24,4] = 10.
    assert r.decide(h, boxes, 26*3600)["reclaim"] == 25*3600


def test_breakeven_only_after_first_target():
    prices = np.array([8,9,10,11,12,9])
    assert r.touch.sequence(prices,10,12,9) == (2,4,False)
    prices[3] = 9
    assert r.touch.sequence(prices,10,12,9) == (2,4,True)
    assert r.touch.sequence(prices,11,12,9) == (4,4,False)


def test_resonance_archive_matches_recovery_and_transaction_audit():
    archive = r.p.archive(r.p.ROOT / "exp-spike-m1c-v42-recovery-okx26-20261219-v1/okx26-resonance.json.gz",
                          "9b8283641a5913eb61969a8561222634486acb774c26394d93e8e238ce8f672a")
    before, recent = (archive["periods"][key] for key in ("preceding","primary"))
    check = before["checks"][0]
    assert check["between_low"] > check["protection"] and not check["protection_before_second"]
    assert before["new"]["all"]["ambiguous"] == [check["event"]]
    assert before["kept"] == 16 and recent["kept"] == 18
    assert before["passes"] and not recent["passes"]
    for window in (before,recent):
        for event in window["gates"].values():
            if event["state"] == "recovered":
                assert event["ready"] < event["sweep"] <= event["reclaim"] <= event["at"]
                assert event["reclaim"] - event["sweep"] <= 24*3600
        assert not window["new"]["all"]["threshold"]
