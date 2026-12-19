from yoyo.research_workspace.spike_goal import mac_joint_sweep as m


def sweep(i,bottom=100.):
    return dict(t=i*m.o.QUARTER,ready=0,symbol="X",week="W",low=80.,previous=99.,
                bottom=bottom,upper=110.,line=bottom-.618*(110.-bottom),invalidated=True)


def test_only_latest_shared_wick_counts_and_equal_close_cannot_confirm():
    feed = {"single":{"watches":{"a":sweep(1),"b":sweep(2)}},
            "dual":{"watches":{"c":sweep(1),"d":sweep(3)}}}
    at = m.o.QUARTER
    index = m.indexed(feed)
    assert m.latest(index,"X","W",at) is None
    assert m.latest(index,"X","W",2*at)["same_box"]
    assert m.latest(index,"X","W",2*at+1) is None
    assert m.latest(index,"X","W",4*at) is None
    assert m.latest(m.indexed(feed,at),"X","W",2*at)==m.latest(index,"X","W",2*at)
    assert not m.latest(index,"Y","W",2*at)
    assert not m.latest(index,"X","next",2*at)


def test_different_boxes_share_a_wick_but_only_one_observation():
    feed = {"single":{"watches":{"a":sweep(1)}},"dual":{"watches":{"b":sweep(1,99.)}}}
    observation = m.latest(m.indexed(feed),"X","W",m.o.QUARTER+1)
    assert not observation["same_box"] and observation["score"]==-1
