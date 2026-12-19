from yoyo.research_workspace.spike_goal import mac_once_structure as m


def test_first_only_at_the_executable_quote_even_when_parent_has_multiple_followers():
    rows = [(2,-50,"b",("p",)),(1,-40,"a",("p","q")),(3,-100,"c",("q","r")),(4,-100,"d",("r",))]
    plan = m.first(rows)
    assert plan["a"]["fresh"]==["p","q"]
    assert plan["b"]["fresh"]==[] and plan["b"]["previous"]==["a"]
    assert plan["c"]["fresh"]==["r"] and plan["c"]["previous"]==["a"]
    assert not plan["d"]["fresh"]
    assert m.first(rows[:2])=={k:plan[k] for k in ("a","b")}


def test_existing_score_then_event_tie_breaks_and_draws_never_vote():
    events = [dict(event=k,draw=0,time=m.o.FIVE,score=s) for k,s in (("C",70),("B",80),("A",80))]
    proof = {t["event"]:dict(time=0,parents=["p"]) for t in events}
    data = m.first(m.chronology([dict(draw=1),*events],proof))
    assert [k for k,v in data.items() if v["fresh"]]==["A"]
