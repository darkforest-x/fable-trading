import pytest

from yoyo.research_workspace.spike_goal import mac_upper_both as x


def test_only_confirmation_and_source_label_change():
    text = x.source()
    assert text.count("confirmationMode: .bothSides")==2 and ".singleSide" not in text
    assert text.replace(".bothSides",".singleSide").replace("V4.2-both","V4.2")==x.single.source()


def test_same_cutoff_and_clip_presence_are_required_but_row_counts_can_change():
    a = dict(cutoff=100,clipped=4,decisions=9)
    b = dict(a,clipped=1,rows=[dict(arm="V4.2-both",event="V4.2-both/x")])
    x.verify(a,b)
    for k in ("clipped","cutoff","decisions"):
        with pytest.raises(AssertionError):
            x.verify(a,{u:v for u,v in b.items() if u!=k})


def test_shared_clock_is_not_enough_to_reuse_receipts():
    from yoyo.research_workspace.spike_goal import mac_upper_both_capital as ledger
    def order(at,stop):
        return dict(event=str(at),symbol="ETH",side=-1,price=120.,stop=stop,targets=[110.,100.],
                    draw=0,time=at,end_i=50,matches=0,model="M1-D",net_r=.5,
                    legs=[dict(key="k/0",net=.5,reason=4),dict(key="k/1",net=.5,reason=4)])
    a = dict(tickets=[order(1,130),order(2,130)])
    b = dict(tickets=[order(1,130),order(2,140)],reused=["1"])
    cells = ledger.contrast(a,b)
    assert cells["same_clock"]==2 and cells["shared"]==[("ETH",1)] and cells["changed"]==[("ETH",2)]
    assert cells["both"]["distinct"]["all"]["n"]==1
    with pytest.raises(AssertionError):
        ledger.contrast(a,dict(b,reused=[]))
