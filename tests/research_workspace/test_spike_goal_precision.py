from types import SimpleNamespace

from yoyo.research_workspace.spike_goal.precision import native_prices, summarize


def test_micro_price_veto_and_unchanged_volume():
    t = 120
    bar = dict(t=60000*t, o=.00000462,h=.00000492,l=.00000454,c=.00000484,rv=.892736104)
    feed = SimpleNamespace(series=([],[bar],[]))
    old = dict(hours=[[t, .000005, .000005, .000005, .000005, .892736]],
               swings={"high":[.000006],"low":[]},volume=[1.234,.893,1.651])
    raw = native_prices(old,feed,lambda data,side: [(1,.00000576,2)] if side>0 else [])
    assert raw["hours"][0][4] == bar["c"]
    assert (bar["c"]/.0000045-1)*100 < 8 < (old["hours"][0][4]/.0000045-1)*100
    assert raw["volume"] == old["volume"] and raw["hours"][0][-1] == old["hours"][0][-1]
    assert raw["swings"]["high"] == [.00000576] and old["swings"]["high"] == [.000006]


def test_reason_change_is_not_an_admission():
    s = summarize([dict(veto=[True,False],clock_ok=True,old=dict(skip="extended"),new=dict(skip="volume"))])
    assert s["changed_reason"] == 1 and s["changed_plan"] == 0


def test_only_one_added_pepe_plan_and_both_slots_were_already_busy():
    from yoyo.research_workspace.spike_goal import resonance as r
    d = r.p.archive(r.p.ROOT / "exp-spike-m2a-precision-okx26-20261219-v1/okx26-m2a-precision.json.gz",
                    "28cc655401dffd268db11d022e5454bc22f6978bbff5b6883d0591804e1577e2")
    assert len(d["rows"]) == 238 and all(x["symbol"]=="PEPE-USDT-SWAP"
                                         for x in d["rows"] if x["veto"][0]!=x["veto"][1])
    changed = [x for x in d["rows"] if x["old"].get("levels")!=x["new"].get("levels")]
    assert len(changed)==1 and changed[0]["key"]=="2026-02-09/PEPE-M2-A-4200"
    v = changed[0]
    assert v["extension"][0]>8>v["extension"][1] and v["clock_ok"]
    ledger = r.p.archive(r.LEDGER/"okx26-capital.json.gz",r.INPUTS["ledger"])["periods"]["preceding"]
    i = (v["new"]["entry_time"]-ledger["window"][0])//r.obs.FIVE+288
    for label in ("all","matched"):
        accepted = {x["event"] for x in ledger["accounts"][label]["accepted"]}
        busy = [t["symbol"] for t in ledger["tickets"] if t["event"] in accepted
                and not t["draw"] and t["i"] < i < t["last"]]
        assert sorted(busy) == ["ENA-USDT-SWAP","MOODENG-USDT-SWAP"]
