import pytest

from yoyo.research_workspace.spike_goal import mac_relay_prefix as m


def test_close_with_partial_quarter_or_future_bar_rejected():
    bar = dict(time=900,confirmed=True)
    m.closed([bar],900,2100)
    for data in ([dict(bar,confirmed=False)],[dict(bar,time=1800)],[dict(bar,time=1800),bar],[]):
        with pytest.raises(AssertionError):
            m.closed(data,900,2100)


def test_no_quote_or_exit_is_required_to_reproduce_a_published_row():
    r = dict(event="V3/ETH",symbol="ETH",arm="V3",t=1200,score=70)
    record = dict(rows=[dict(r,entry=12,entry_time=1500,levels=[1,2,3]),dict(r,t=1800)],reference=[])
    view = dict(rows=[r],reference=[])
    m.compare(view,record,"ETH",1200)
    assert m.first_publication(dict(rows=[]),view,r["event"],"rows",1200)==r
    with pytest.raises(AssertionError):
        m.first_publication(view,view,r["event"],"rows",1200)
    with pytest.raises(AssertionError):
        m.compare(dict(view,rows=[dict(r,score=90)]),record,"ETH",1200)
    with pytest.raises(ValueError):
        m.first_publication(dict(reference=[]),view,r["event"],"reference",1200)
