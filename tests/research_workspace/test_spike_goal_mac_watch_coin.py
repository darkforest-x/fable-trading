from yoyo.research_workspace.spike_goal import mac_watch_coin as m


def test_pick_ignores_unfinished_and_rolling_windows_and_ties_are_stable():
    closed = dict(a=(2,{"X":1,"Y":-20}),b=(5,{"B":-7,"A":-7}),recent=(6,{"Z":-500}))
    assert m.pick(1,closed) is None
    assert m.pick(4,closed)["symbol"]=="Y"
    assert m.pick(5,closed)==dict(previous="b",closed=5,symbol="A",prior_net=-7)
    assert m.pick(8,closed)==m.pick(5,closed)


def test_unfunded_shadow_removal_can_change_funding_without_a_direct_loss():
    before = dict(accepted=[dict(event="original",net=2)],virtual=["ghost"],end=1002)
    after = dict(accepted=[dict(event="replacement",net=1)],end=1001)
    d = m.decompose(before,after,{"ghost"})
    assert d["omitted_fills"]==0 and d["virtual"]==1
    assert (d["other_lost"],d["freed"],d["delta"])==(2,1,-1)


def test_coin_ranking_uses_net_sum_of_original_paid_trades():
    account = dict(accepted=[dict(event=k,net=v) for k,v in zip("abc",[-9,7,-5])],end=993)
    original = dict(accounts=dict(all=account),proof={k:dict(symbol=s) for k,s in zip("abcd","XXYZ")})
    assert m.contributions(original)=={"X":-2,"Y":-5}
