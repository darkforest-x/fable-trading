from yoyo.research_workspace.spike_goal import mac_four_structures_capital as f


def test_no_weekly_orders_or_trap_entries_and_every_control_moves_together():
    rows = [dict(event=arm+"/test"+model,model=model,draw=d) for arm in (*f.signal.ARMS,"V3")
            for model in ("M1-D","M2-D","M4-A") for d in (0,1,2)]
    out = f.structural(dict(tickets=rows,alternative=rows[::3]))
    assert len(out["tickets"])==12 and len(out["alternative"])==4
    assert all(t["model"]!="M2-D" and not t["event"].startswith("V3/") for t in out["tickets"])
    assert {r["event"] for r in out["tickets"]}=={r["event"] for r in out["alternative"]}
    assert all(sorted(t["draw"] for t in out["tickets"] if t["event"]==r["event"])==[0,1,2]
               for r in out["alternative"])
