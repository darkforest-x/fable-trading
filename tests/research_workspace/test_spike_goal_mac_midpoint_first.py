from yoyo.research_workspace.spike_goal import mac_midpoint_first as m


def offer(k,i,j,z):
    return dict(event=k,symbol=k,i=i,score=0,last=z,legs=[
        dict(key=k+"/0",j=j,reason=4),dict(key=k+"/1",j=z)])


def test_flat_account_requires_anchor_then_preserves_existing_paid_gate(tmp_path):
    items = [offer("A",1,2,5),offer("B",2,3,5),offer("C",3,4,6),offer("D",4,5,7),
             offer("E",5,8,9),offer("F",6,7,9),offer("G",9,10,11)]
    exe = m.build(tmp_path)
    labels,selected = m.select(items,{"B"},exe,5)
    assert labels==dict(A="outside",B="flat",C="reserved",D="second",E="reserved",F="second",G="outside")
    assert [t["event"] for t in selected]==list("BDF")
    assert m.select(items,set("ABCDEFG"),exe)[0]==m.paid.observe(items)
    assert not m.select(items,set(),exe)[1]
