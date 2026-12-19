from yoyo.research_workspace.spike_goal import mac_first_lower as m


def test_first_of_wick_not_first_of_coin_preserves_same_clock_batch():
    def event(at,coin="X",cross=10,keep=True):
        return dict(signal=at,symbol=coin,box={"crossing":cross},keep=keep)
    rows = dict(later=event(14),first=event(12),blocked=event(11,keep=False),
                tied=event(12),second=event(15,cross=13),other=event(14,coin="Y"))
    out = m.first(rows)
    assert {k for k,v in out.items() if v["keep"]}=={"first","tied","second","other"}
    assert m.first(dict(reversed(list(rows.items()))))==out
    assert rows["later"]["keep"]
    assert m.first({"first":rows["first"]})["first"]==out["first"]


def test_pair_scores_share_one_week_and_skip_already_above_edge():
    def obs(a,b):
        arms = {k:dict(hits={"upper":b}) for k in ("random1","random2")}
        return dict(entry=dict(hits={"upper":a}),arms=arms)
    rows = {"a":obs(1,None),"b":obs(None,1),"c":obs("already",None),"d":obs(1,None)}
    chosen = {k:dict(keep=k!="d",signal=1797469500000) for k in rows}
    for x in m.paired_hits([(chosen,rows)]).values():
        assert (x["pairs"],x["hits"],x["controls"])==(2,1,1)
        assert x["reference"]["weeks"]==1 and x["reference"]["p"]==1.
