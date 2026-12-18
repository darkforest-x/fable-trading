import pytest

from yoyo.research_workspace.spike_goal import local_lower as ll


def row(t=10,**kw):
    return dict(dict(arm="V4.2",model="M1-C",side=1,swept=True,symbol="ETH",levels=[1,2,3],
                     t=t,entry_time=t+ll.o.FIVE),**kw)


def feed(*rows):
    return dict(batches=[dict(period="recent",rows=rows),dict(period="primary",rows=[row(9)])])


def test_compare_confirmations_not_anchors_or_profits():
    old = feed(row(origin=2),row(11),row(12,arm="V4.2-both"))
    new = feed(row(origin=1),row(11,symbol="BTC"),row(13,swept=False),row(14,model="M1-A"))
    record = dict(tagged=dict(payments=dict(all=dict(n=2)),accounts=dict(all=dict(end=500))))
    diff = ll.compare(old,new,record,record,"recent","V4.2")
    assert diff["common"]==[("ETH",10)]
    assert diff["removed"]==[("ETH",11)]
    assert diff["added"]==[("BTC",11)]


def test_duplicate_parents_at_one_clock_and_early_entry():
    assert ll.clocks(feed(row(),row()),"recent","V4.2")==({("ETH",10)},2)
    with pytest.raises(AssertionError):
        ll.clocks(feed(row(entry_time=10)),"recent","V4.2")
