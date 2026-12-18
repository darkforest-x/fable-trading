from yoyo.research_workspace.spike_goal import local_four_omit as study


def test_frozen_four_hour_omission_only():
    items = [dict(event=prefix+"/"+k,model=k) for prefix in ("V3","V4.2-both") for k in ("M4-A","M1-A","M4-B")]
    assert study.omitted(items)=={"V3/M4-A"}


def test_net_bridge_attributes_reallocation_independently_of_removed_orders():
    def ledger(pairs):
        return dict(accepted=[dict(event=k,net=n) for k,n in pairs],
                    end=1000+sum(n for _,n in pairs),max_dd=.12)
    before = ledger([("removed",20),("continued",30),("also_lost",4)])
    after = ledger([("continued",28),("new",7)])
    a = study.effect(before,after,{"removed","unused"})
    assert a["delta"]==-19 and a["omitted_net"]==20 and a["freed_net"]==7
    assert a["other_lost"]==4 and a["resized"]==-2
