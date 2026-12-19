from yoyo.research_workspace.spike_goal import mac_paid_second as m


def ticket(s,k,i,a,z,paid=True,score=0):
    return dict(symbol=s,event=k,i=i,last=z,score=score,
                legs=[dict(key=k+"/0",j=a,reason=4 if paid else 1),dict(key=k+"/1",j=z)])


def test_only_live_funded_prior_can_open_the_other_slot(tmp_path):
    items = [ticket("A","a",1,3,5),ticket("B","b",1,2,7),ticket("A","c",2,3,5),
             ticket("C","d",3,4,6),ticket("C","e",4,6,7),ticket("D","f",4,6,7),
             ticket("B","g",5,6,9),ticket("D","h",6,7,9),ticket("E","i",7,8,10)]
    labels,selected = m.select(items[::-1],m.build(tmp_path),3)
    assert list(labels.values())==["flat","reserved","busy","reserved","second","capacity",
                                   "reserved","reserved","flat"]
    assert {t["event"] for t in selected}==set("aei")


def test_full_exit_frees_first_slot_and_no_credit_from_same_coin_shadow(tmp_path):
    items = [ticket("A","a",1,2,6),ticket("A","b",1,3,3,score=1),ticket("B","c",3,5,5,False),
             ticket("A","d",3,4,8,score=2),ticket("B","e",4,6,8)]
    labels,selected = m.select(items,m.build(tmp_path),4)
    assert labels==dict(b="flat",a="busy",d="flat",c="reserved",e="reserved")
    assert {r["event"] for r in selected}=={"b","d"}
