import pytest

from yoyo.research_workspace.spike_goal import mac_watch_payer as m


def test_funding_proof_at_original_confirmation_follows_each_distinct_contract():
    k = "D1Watch/a"
    core = dict(symbol="ETH",side=1,signal=10,settlement=5,rate=0.01,keep=True)
    extra = dict(core,signal=20,settlement=15,rate=-0.01,keep=False)
    proof = m.combine({"a":core},{"a":extra},[k])
    def ticket(event,time,draw=0):
        return dict(event=event,symbol="ETH",side=1,time=time+m.o.FIVE,draw=draw)
    book = dict(tickets=[ticket("a",10),ticket(k,20),ticket(k,7,1),ticket("a",30,2)])
    assert proof=={"a":core,k:extra}
    assert m.shadow.labels(book,proof)=={"a"}
    with pytest.raises(AssertionError):
        m.shadow.labels(book,dict(proof,**{k:core}))
    with pytest.raises(AssertionError):
        m.combine({"a":core},{"a":extra},["a"])
    with pytest.raises(AssertionError):
        m.combine({"a":core},{"a":extra},[k,k])
