import pytest

from yoyo.research_workspace.spike_goal import local_four_extension as study


def test_admission_by_native_lower_tag_for_all_assets_with_controls():
    r = dict(arm="V4.2",model="M1-C",side=1,swept=True,levels=[8,12,14],t=1)
    rows = [dict(r,event="V4.2/ETH"),dict(r,event="V4.2/A"),dict(r,event="V4.2/B",swept=False),
            dict(r,event="V3/C",arm="V3"),dict(r,event="V4.2/D",model="M1-A")]
    data = dict(batches=[dict(period="recent",rows=rows)])
    tickets = [dict(event=t["event"],time=1+study.o.FIVE+j,draw=j,model=t["model"],net_r=-1)
               for t in rows for j in (0,1,2)]
    kept,keys = study.select(data,"recent",dict(tickets=tickets))
    assert keys=={"V4.2/ETH","V4.2/A"} and len(kept)==6
    tickets[0]["time"]-=study.o.FIVE
    with pytest.raises(AssertionError):
        study.select(data,"recent",dict(tickets=tickets))
