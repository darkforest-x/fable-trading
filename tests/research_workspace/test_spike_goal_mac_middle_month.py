import pytest

from yoyo.research_workspace.spike_goal import mac_middle_month as study


def test_no_unrelated_stream_or_orphans():
    src = dict(model="M4-A",draw=0,event="V3/a",side=1)
    def batch(items):
        return study.validate(dict(tickets=items,alternative=[]))
    assert batch([dict(src,draw=2),src])=={"V3/a"}
    for items in ([dict(src,model="M1-C")],[dict(src,event="V4.2/a")],[dict(src,side=-1)],
                  [dict(src,draw=1)],[src,src],[src,dict(src,event="V3/b",draw=2)]):
        with pytest.raises(AssertionError):
            batch(items)


def test_ex_post_overlap_tracks_shared_plans_even_if_resized():
    def side(values):
        rows = [dict(event=k,net=v) for k,v in values.items()]+[dict(event="base",net=12)]
        cash = dict(accepted=rows,impact=dict(added=len(values),net=sum(values.values())))
        return dict(added=["a","b","c"],accounts=dict(all=cash))
    overlap = study.compare(side({"a":-5,"b":4}),side({"a":-2,"c":5}))
    assert overlap["common"]==["a"] and overlap["exclusive"]==["b"] and overlap["missed"]==["c"]
    assert overlap["current"]=={"a":-5,"b":4}
