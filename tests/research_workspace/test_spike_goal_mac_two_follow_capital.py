import pytest
from yoyo.research_workspace.spike_goal import mac_two_follow_capital as f


def test_only_identical_fully_visible_signal_can_be_shared():
    at = f.chain.WINDOWS["recent"][0]+f.o.QUARTER
    r = dict(arm="V3",side=-1,model="M3-B",symbol="PEPE-USDT-SWAP",follow=True,expanding=True,
             volume={"retest":.7,"impulse":1.3},entry=10,levels=[11,9,8],t=at,entry_time=at+f.o.FIVE,
             expires=at+8*f.o.FIVE)
    def pair(a,b):
        return dict(batches=[dict(period="primary",rows=[a]),dict(period="recent",rows=[b])])
    assert f.validate(pair(r,r))==r
    with pytest.raises(AssertionError):
        f.validate(pair(r,dict(r,entry=9.9)))
    for change in ({"follow":False},{"volume":{"retest":1,"impulse":1.3}},{"entry_time":at}):
        wrong = dict(r,**change)
        with pytest.raises(AssertionError):
            f.validate(pair(wrong,wrong))
