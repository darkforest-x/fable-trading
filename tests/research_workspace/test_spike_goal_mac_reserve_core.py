"""The reserved slot is available to either core contract, never to a second outsider."""
from yoyo.research_workspace.spike_goal import mac_reserve_core as trial


def ticket(k,s,i,z,score=60):
    return dict(event=k,symbol=s,i=i,last=z,score=score)


def test_release_is_tied_to_parent_not_symbol(tmp_path):
    exe = trial.build(tmp_path)
    items = [ticket("one","A",1,7),ticket("two","A",2,3),ticket("three","B",3,6),
             ticket("four","C",4,7),ticket("five","C",5,9),ticket("six","B",7,10)]
    labels,paid = trial.route(items,{"two","four"},exe,3)
    assert labels==dict(one="outside",two="busy",three="reserved",four="core",five="busy",six="outside")
    assert [t["event"] for t in paid]==["one","four","six"]


def test_core_may_take_both_and_frees_the_outside_allowance(tmp_path):
    exe = trial.build(tmp_path)
    items = [ticket("low","A",1,4),ticket("high","B",1,5,80),ticket("mid","C",1,3,70),
             ticket("new","D",3,6),ticket("again","B",5,7)]
    labels,paid = trial.route(items,{"high","mid"},exe,2)
    assert labels==dict(high="core",mid="core",low="capacity",new="outside",again="reserved")
    assert [t["event"] for t in paid]==["high","mid","new"]
