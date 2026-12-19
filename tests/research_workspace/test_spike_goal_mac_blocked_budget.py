import pytest

from yoyo.research_workspace.spike_goal import mac_blocked_budget as budget


def test_pre_batch_conflicts_and_exact_retirement():
    def row(k,s,a,b,score=1):
        return dict(event=k,symbol=s,i=a,last=b,score=score)
    items = [row("a","BTC",0,4),row("b","ETH",1,6,9),row("c","ETH",1,3),
             row("d","SOL",1,2),row("e","SOL",2,5),row("f","BTC",2,6),row("g","BTC",4,7)]
    accepted = [dict(event=k) for k in ("a","b","g")]
    skipped = [("c","busy"),("d","capacity"),("e","capacity"),("f","busy")]
    account = dict(accepted=accepted,skips=skipped)
    assert budget.partition(items[::-1],account)==dict(a="funded",b="funded",c="simultaneous",
                    d="simultaneous",e="full",f="same_coin",g="funded")
    skipped[3] = ("f","capacity")
    with pytest.raises(AssertionError):
        budget.partition(items,account)


def test_two_earlier_coins_only_cost_a_credit_when_a_winner_is_used():
    rows = [(0,5,"a","x",.1),(0,6,"b","y",.2),(2,4,"c","z",.8),(4,5,"d","q",.4)]
    _,only_new = budget.bound.curves(rows,{"x","y","q"})
    assert only_new[0]==pytest.approx(.6)
    assert only_new[1]==pytest.approx(1.4)
