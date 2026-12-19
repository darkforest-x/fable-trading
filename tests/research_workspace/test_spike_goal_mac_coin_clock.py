from yoyo.research_workspace.spike_goal import mac_coin_clock as m


def test_swift_uses_previous_closed_half_only_and_does_not_read_current_rank(tmp_path):
    exe = m.build(tmp_path)
    signals = {str(t)+s:dict(signal=t,symbol=s) for s in "AB" for t in (10,11,20,21)}
    closed = dict(old=(10,{"B":-5.,"A":-5.}),new=(20,{"B":-12.,"A":8.}),
                  recent=(12,{"B":-500.}),future=(30,{"A":-50.}))
    v = m.select(signals,closed,exe)
    assert v["10A"]["allowed"] and v["10B"]["allowed"]
    assert not v["11A"]["allowed"] and v["11B"]["allowed"]
    assert not v["20A"]["allowed"] and v["20B"]["allowed"]
    assert v["21A"]["allowed"] and not v["21B"]["allowed"]
    early = m.select({k:x for k,x in signals.items() if x["signal"]<=20},closed,exe)
    assert early=={k:x for k,x in v.items() if x["signal"]<=20}
