from yoyo.research_workspace.spike_goal import mac_middle_monday as m


def test_exact_native_price_and_ready_monday(tmp_path):
    q = dict(mondayReady=20,decision=30,mondayHigh=117.,target=117.)
    assert m.mid.native.invoke(m.build(tmp_path),[q,dict(q,target=117.001),dict(q,decision=19),
                    dict(q,decision=20),dict(q,mondayHigh=0.,target=0.)])==[True,False,False,True,False]


def test_prequote_target_is_separate_from_later_prices():
    row = dict(t=30,arm="V3",model="M2-A",side=1,target=119.,mid=102.,close=103.)
    box = dict(ready=20,high=117.,mid=102.)
    proof = dict(ready=10,crossing=25,decision=30,close=103.,mid=100.,keep=True)
    for price in (1.,117.,119.,200.):
        assert m.query(dict(row,entry=price,levels=[90.,108.,price]),box,proof)==dict(
            mondayReady=20,decision=30,mondayHigh=117.,target=119.)
