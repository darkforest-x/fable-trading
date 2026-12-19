from yoyo.research_workspace.spike_goal import mac_upper_alone as x


def event(k,sym,t):
    return dict(event=k,symbol=sym,arm="V4.2-both",model="M1-D",recovery=True,side=-1,
                origin=0,msb=x.o.QUARTER,plan_time=t-x.o.QUARTER,t=t)


def test_only_an_equal_clock_can_veto_even_without_an_executable_quote():
    t = 5*x.o.QUARTER
    r = dict(event("a","ETH",t),arm="V4.2",entry_time=t+x.o.FIVE,levels=[120,100,90])
    b = dict(period="winter",week="w",cutoff=t*2,feed_sha="packet",decisions=100)
    def veto(rows):
        return x.gate([dict(b,rows=[r])],[dict(b,rows=rows)],{"a"})
    other = event("b","ETH",t)
    assert veto([other])=={"a":dict(signal=t,other="b")}
    assert veto([dict(other,skip="next_quote/insufficient_room",entry=200)])==veto([other])
    assert not veto([event("c","BTC",t),event("d","ETH",t+x.o.QUARTER),event("e","ETH",t-x.o.QUARTER)])


def test_carryover_from_a_prior_close_cannot_veto():
    r = event("a","ETH",3*x.o.QUARTER)
    assert x.triggers([dict(r,t=r["t"]+x.o.QUARTER)])=={}
