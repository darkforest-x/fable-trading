from yoyo.research_workspace.spike_goal import mac_calendar_cohort as m


def test_removed_virtual_and_accepted_share_one_symbol_but_only_cash_counts():
    labels = {k:dict(symbol=s) for k,s in zip("abcd","XXYX")}
    rows = [dict(event=k,symbol=v["symbol"],draw=d) for k,v in labels.items() for d in range(3)]
    subset,removed = m.cohort.cohort(dict(tickets=rows,alternative=rows[1:4]),{"Y"})
    assert removed=={"a","b","d"} and not subset["alternative"]
    assert [t["draw"] for t in subset["tickets"]]==[0,1,2]
    ref = dict(accepted=[dict(event=k,net=v) for k,v in zip("abc",(20.,-3.,90.))],virtual=["d"])
    assert m.omitted(ref,labels,removed)=={"X":dict(n=2,net=17.)}


def test_exact_warmup_included_but_one_missing_period_excludes():
    at = m.o.millis("2024-12-01")
    exact = m.cohort.universe.warm_starts(at)
    late = dict(exact)
    late["1H"]+=3600000
    frozen = m.cohort.freeze(dict(A=exact,B=late),at)
    assert frozen["ready"]==["A"] and frozen["missing"]=={"B":["1H"]}
