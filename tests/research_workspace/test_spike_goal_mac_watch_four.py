import pytest

from yoyo.research_workspace.spike_goal import mac_watch_four as m


def test_report_distinguishes_the_daily_entry_and_later_occupied_signal():
    account = dict(accepted=[dict(event=m.EARLY,net=2,equity=1000)],
                   skips=[[m.mid.mixed.ETH,"busy"]])
    assert m.eth_case(account)==dict(first=dict(net=2,equity=1000),later=dict(skip="busy"))
    assert m.mid.mixed.ETH!=m.EARLY


def test_daily_mode_must_survive_until_signal_and_may_not_appear_at_first_close():
    step = m.p.DAY
    grid = [i*m.o.FIVE for i in range(6*288)]
    one = dict(key="a",origin=step,ready=0)
    both = dict(one,key="b")
    lookup = {("X",2*step):{"V4.2":one,"V4.2-both":both},
              ("X",3*step):{"V4.2":one,"V4.2-both":dict(both,origin=2*step)}}
    def ticket(i,arm="V4.2",s="X",side=1,draw=0):
        return dict(event=f"H4/{arm}/{s}/{i}",time=grid[i+1],i=i+1,model="M2-A",
                    symbol=s,side=side,draw=draw)
    items = [ticket(i) for i in (575,576,577,863,864,865,1152)]
    items.extend([ticket(577,"V4.2-both"),ticket(577,"V3"),ticket(577,s="Y"),
                  ticket(577,side=-1),ticket(577,draw=1),ticket(577,"V4.20")])
    result = m.confirmations(items,lookup,grid)
    assert set(result)=={f"H4/V4.2/X/{i}" for i in (577,863,864,865)}|{"H4/V4.2-both/X/577"}
    assert result["H4/V4.2/X/864"]["modes"]==["V4.2"]
    assert result["H4/V4.2-both/X/577"]["modes"]==sorted(m.ARMS)
    assert m.confirmations(items,{("X",2*step):lookup["X",2*step]},grid)=={
        k:v for k,v in result.items() if v["signal"]<3*step}
    ref = m.watch.qualify([ticket(i,"V3") for i in (575,576,577,863,864,865,1152)],lookup,grid)
    assert {k.replace("/V3/","/V4.2/"):v for k,v in ref.items()}=={
        k:{q:u for q,u in v.items() if q!="source"} for k,v in result.items() if v["source"]=="V4.2"}


def test_join_transfers_original_controls_and_rejects_duplicated_terms_and_late_funding():
    def trade(k,price):
        return dict(event=k,time=2*m.o.FIVE,i=2,side=1,symbol="X",score=60,price=price,
                    draw=0,stop=1,targets=[5,7],end_i=10)
    label = dict(signal=m.o.FIVE,side=1,symbol="X",settlement=1,rate=.001,keep=True)
    a,b = trade("V3/X",2),trade("V4.2/X",3)
    base = dict(tickets=[a],alternative=[])
    more = dict(tickets=[b,dict(b,draw=1),dict(b,draw=2),trade("other",6)],alternative=[b])
    keys = [m.PREFIX+b["event"]]
    def joined(v):
        return m.join(base,more,keys,{a["event"]:label},{b["event"]:v})
    book,ids = joined(dict(label,keep=False,rate=0))
    assert ids=={a["event"]} and len(book["tickets"])==4
    assert book["alternative"][0]["event"]==keys[0] and b["event"]=="V4.2/X"
    with pytest.raises(AssertionError):
        joined(dict(label,settlement=m.o.FIVE))
    with pytest.raises(AssertionError):
        b["price"] = a["price"]
        joined(label)
