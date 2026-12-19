from yoyo.research_workspace.spike_goal import mac_backward_receipts as m


def test_prior_books_do_not_collapse_distinct_clocks_before_first_arrival():
    data = m.p.archive(m.context.SOURCE,m.context.SHA)
    (label,standing,_),(second,weekly,_) = m.primary(data)
    assert label=="standing" and second=="weekly"
    assert all(m.NATIVE.h.candidate(r) for r in standing)
    assert {r["arm"] for r in standing}=={"V3","V4.2-both"}
    assert len(weekly)==len({r["event"] for r in weekly})==1834
    assert {r["source"] for r in weekly}=={0,1}
    assert all(r["arm"]=="V3" and r["t"]+m.o.FIVE==r["entry_time"]<r["expires"] for r in weekly)


def test_h4_full_history_recovers_the_same_v3_decisions_independently():
    data = m.p.archive(m.context.SOURCE,m.context.SHA)
    _,fw,_ = m.o.load_adapter()
    packets = data["batches"][:3]
    meta = {k:v for k,v in data.items() if k!="batches"}
    extra = {k:dict(batches=[]) for k in ("fixed","two","half","hour","five")}
    rows = dict((k,rows) for k,rows,_ in m.additional(dict(meta,batches=packets),extra,fw))
    assert rows["four"] and all(r["arm"]!="V3" for r in rows["four"])
    assert all("entry" not in r for b in packets for r in b["four"])
