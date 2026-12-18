from yoyo.research_workspace.spike_goal import demand_vvv as v


def test_preserve_exposure_and_controls_until_stress():
    rows = [dict(event=arm+"/VVV-USDT-SWAP/"+m,model=m,symbol=v.co.OMITTED,draw=draw)
            for arm in ("V3","V4.2") for m in ("M1-C","M2-D","M4-A") for draw in range(3)]
    data = v.policies(rows)
    assert len(data["demand"])==6 and len(data["omission"])==3
    assert all(r["model"]=="M1-C" for r in data["omission"])
