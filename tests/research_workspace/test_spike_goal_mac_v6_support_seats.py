from yoyo.research_workspace.spike_goal import mac_v6_support_seats as study


def test_virtual_reservation_blocks_but_a_rejected_release_cannot_free_it():
    def ticket(k, s, i, j, paid=True):
        return dict(event=k, symbol=s, i=i, last=j, score=0, payer=paid)
    events = study.priority.stream([ticket("a", "x", 1, 6, False), ticket("b", "x", 2, 3),
                                    ticket("c", "y", 3, 7), ticket("d", "z", 4, 5),
                                    ticket("e", "x", 6, 8), ticket("f", "z", 6, 9)])
    states = study.queue(events, {"e"})
    assert states["a"]["status"] == "virtual" and states["b"]["status"] == "symbol"
    assert states["d"] == dict(status="capacity", held=["a", "c"])
    assert states["e"] == dict(status="budget", held=["c"])
    assert states["f"] == dict(status="funded", held=["c"])


def test_missing_membership_owners_and_risk_change_are_not_same():
    a = dict(status="funded", risk_fraction=.02, held=["u"])
    left = dict(x=a, y=a, z=a, t=a)
    right = dict(y=dict(a, held=["b"]), z=dict(a, risk_fraction=.025), t=dict(a, status="capacity"))
    check = study.compare(left, right, set("xyztw"))
    assert check == dict(shared=3, funded=2, absent=["x"], changed={"t": ["funded", "capacity"]},
                         owners={"y": [["u"], ["b"]]}, risk={"z": [.02, .025]})
