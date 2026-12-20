import pytest

from yoyo.research_workspace.spike_goal import mac_v6_match_coverage as coverage


def test_wealth_and_drawdown_require_the_same_key_and_strict_inequalities():
    def row(end, dd):
        return dict(end=end, max_dd=dd, insolvent=False)
    a = {"a": row(100000, .2), "b": row(100001, .501), "c": row(100002, .5)}
    b = {**a, "a": a["c"], "c": a["b"]}
    gates = coverage.transition(a, b)
    assert gates["both"] == dict(all=1, matched=1, lost=["c"], gained=["a"], shared=0)
    assert gates["wealth"]["shared"] == 2
    with pytest.raises(ValueError):
        coverage.transition(a, {"b": b["b"]})


def test_unpaired_loss_is_distinct_from_displacement_new_orders_and_resizing():
    def book(orders):
        return dict(end=1000+sum(orders.values()), orders=[dict(event=k, net=x) for k, x in orders.items()])
    a, b = book(dict(a=-20, b=50, c=100)), book(dict(c=120, d=80))
    effect = coverage.trace(a, b, {"a", "x"})
    assert effect["delta"] == 70
    assert [effect[k] for k in ("direct_net", "displaced_net", "added_net", "sizing")] == [-20, 50, 80, 20]
    with pytest.raises(AssertionError):
        coverage.trace(a, b, {"c"})


def test_prior_nonpayer_can_block_a_payer_and_same_close_releases_first():
    def record(s, at, end, paid, score=60):
        return dict(symbol=s, time=at, final=end, payer=paid, i=at, score=score, net=1.)
    records = dict(a=record("A", 2, 5, True), b=record("A", 2, 4, False, 80),
                   c=record("C", 3, 7, True), d=record("D", 3, 7, True), e=record("A", 4, 7, True))
    account = dict(orders=[dict(i=i, event=k, risk=10., net=10.) for i, k in [(3, "c"), (4, "e")]],
                   end=1020, trades=2, status=dict(funded=2, symbol=1, virtual=1, capacity=1))
    states = coverage.reconstruct(records, account)
    assert states["a"] == dict(status="symbol", held=["b"])
    assert states["d"] == dict(status="capacity", held=["b", "c"])
    assert states["e"] == dict(status="funded", held=["c"])
    with pytest.raises(AssertionError):
        coverage.reconstruct(records, dict(account, status={}))
