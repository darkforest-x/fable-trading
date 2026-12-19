from yoyo.research_workspace.spike_goal import mac_live_structure as m


def test_shared_contract_preserves_both_arms_across_copies():
    part = dict(copies={"V3/x":"Weekly/V3/a"},aliases={"V4.2/y":"V3/x","V4.2-both/z":"V3/x"})
    assert m.identity({"Weekly/V3/a"},[("Mac15/",part)])=={"Weekly/V3/a":["V3","V4.2","V4.2-both"]}
    assert m.identity({"Mac15/V3/x"},[("Mac15/",dict(copies={},aliases={"V4.2/y":"V3/x"}))])=={
        "Mac15/V3/x":["V3","V4.2"]}


def test_prior_structural_parent_must_be_open_and_have_strictly_earlier_quote(tmp_path):
    exe = m.build(tmp_path)
    def row(t,kind,event,symbol="ETH",side=1):
        return dict(time=t,kind=kind,event=event,symbol=symbol,side=side)
    events = [row(1,1,"a"),row(2,1,"b"),row(2,2,"a"),row(3,1,"c"),
              row(3,1,"d","BTC"),row(3,1,"e",side=-1),row(4,0,"a"),row(4,1,"f")]
    actual = m.route(events,exe)
    assert {k:v["parents"] for k,v in actual.items()}=={"a":[],"b":[],"c":["a"],"d":[],"e":[],"f":[]}
    assert m.route(events[:6],exe)=={k:v for k,v in actual.items() if v["time"]<4}
