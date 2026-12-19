from yoyo.research_workspace.spike_goal import mac_first_funded as m


def test_first_paid_retry_consumes_only_its_own_source_even_after_exit(tmp_path):
    grid = list(range(12))
    specs = [("v4","A",1,3,None),("peer","B",1,6,None),("full","C",2,7,"s"),
             ("busy","A",2,9,"u"),("retry","C",3,5,"s"),("spent","C",5,7,"s"),
             ("other","C",5,7,"t"),("available","A",6,8,"u"),("new","A",8,10,None)]
    items = [dict(event=k,symbol=s,i=i,time=i,last=z,score=1,draw=1,legs=[dict(j=z)])
             for k,s,i,z,_ in specs]
    proof = {k:dict(keep=True,source=a) for k,_,_,_,a in specs}
    result = m.select(items,proof,grid,m.build(tmp_path))
    assert result==dict(v4="paid",peer="paid",full="capacity",busy="busy",retry="paid",spent="used",
                        other="paid",available="paid",new="paid")


def test_repeated_confirmation_need_not_be_repeated_exposure():
    proof = {k:dict(source=s,role="repeat") for k,s in zip("abc",["x","x","y"])}
    paid = [dict(event=k,net=v) for k,v in zip("abc",[3.,-1.,1.])]
    roles = m.classify(dict(accepted=paid,components=dict(net=3.)),proof)
    assert roles["retry"]==dict(n=2,wins=2,net=4.)
    assert roles["recycled"]==dict(n=1,wins=0,net=-1.)
