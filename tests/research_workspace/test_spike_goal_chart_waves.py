from yoyo.research_workspace.spike_goal import chart_waves as w


def test_earliest_instant_and_radar_priority_at_tie():
    base = [dict(event="a",t=10),dict(event="b",t=5)]
    older = [dict(event="a",t=5,older=True),dict(event="b",t=5,older=True),dict(event="c",t=9)]
    assert w.earliest(base,older)==[older[0],base[1],older[2]]
    assert w.earliest(base,older[:2])==w.earliest(base,older)[:2]


def test_hook_is_observational_and_separate_from_latest_radar():
    src = w.source()
    assert "snapshot.annotations.contains(a)" in src
    assert "price,snap)" in src and "price,monday)" in src
    assert "var older:" in src
    assert "a.targetPrice" not in src
    core = w.o.ROOT/"yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV3Engine.swift"
    raw = core.read_text()
    edited = w.transform(raw)
    assert edited.count("RadarProbe.older.append")==2
    assert all(line in edited for line in raw.splitlines() if "isLatestWave" in line)


def test_wave_replacement_drops_prior_controls_and_never_trades_warnings():
    from yoyo.research_workspace.spike_goal import chart_waves_capital as cap
    old = dict(event="replace",model="M1-C")
    keep = dict(event="keep",model="M2-A")
    fresh = dict(old,earlier=True)
    base = dict(instruments={},tickets=[old,dict(old,draw=1),keep,dict(old,model="M2-D",event="trap")],
                alternative=[old,keep])
    extra = dict(instruments={},tickets=[fresh],alternative=[])
    merged = cap.join(base,{"replace"},extra)
    assert merged["tickets"]==[keep,fresh] and merged["alternative"]==[keep]
