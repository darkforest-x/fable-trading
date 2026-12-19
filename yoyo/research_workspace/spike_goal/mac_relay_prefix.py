"""Reobserve the recent daily-to-weekly Mac relays with physically clipped packets.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_relay_prefix <directory>
Rebuild the weekly M5 and M15 clocks one close before, and exactly at,
the original decision. Audit the prior daily watch separately. The entry
quote is read afterwards. No strategy search, training or execution here.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile

from . import capital as c
from . import mac_watch_weeks as weeks
from . import observe as o
from . import peers as p
from . import radar
from . import week_confirm as week
from . import week_five as five

watch = weeks.watch
day = watch.daily
BTC = "BTC-USDT-SWAP"
CALENDAR = p.ROOT/"exp-spike-mac-coin-clock-okx26-20261219-v1"/"okx26-mac-coin-clock.json.gz"
SHA = "e4cc89e2b9aee0eb88fe718335e8c87ba15a313eeff0ecf65e97161750396bf0"
FIVE = week.first.INPUT.with_name("okx26-week-five.json.gz")


def closed(rows,step,cut):
    """Timestamps denote bar opens, in seconds. Require exactly the last completed open."""
    assert rows and step>0 and cut%300==0
    assert rows[-1]["time"]+step==cut//step*step
    assert all(v["confirmed"] and v["time"]+step<=cut for v in rows)


def weekly_packet(fw,symbol,batch,cut):
    """Only BTC context and the queried instrument are needed for the native calculation."""
    start = batch["start"]
    assert start+p.DAY<=cut<batch["expires"]
    book = {}
    for s in dict.fromkeys((BTC,symbol)):
        data = fw.Prefix(o.RUNTIME,s,start,cut).advance(cut)
        with fw.connect(o.RUNTIME,s) as db:
            raw = fw._read(db,s,"5m",o.FIVE,start-5*p.DAY,cut)
        data["bars"] = five.five.constituents(fw,raw,data["q"])
        for k,step in (("bars",300),("q",900),("h",3600),("f",14400)):
            closed(data[k],step,cut//1000)
        book[s] = data
    return dict(book=book,week=batch["week"],expires=batch["expires"]//1000,
                cut=cut//1000,start=start//1000)


def daily_packet(fw,s,record,first,cut):
    """Use the last two daily observations for the same-close continuity guard."""
    assert cut%p.DAY==0
    starts = day.capacity.warm_starts(day.START)
    def read(sym,period,step,left):
        with fw.connect(o.RUNTIME,sym) as db:
            rows = fw._read(db,sym,period,step,left,cut)
        data = day.old.candles(rows)
        closed(data,step//1000,cut//1000)
        return data
    h = day.old.H
    return dict(symbol=s,first=max(record["first_cut"],cut-p.DAY)//1000,end=cut//1000,
                days=read(s,"1D",p.DAY,record["first_day"]),
                four=read(s,"4H",4*h,max(first[s]["4H"],starts["4H"])),
                btc=read(BTC,"1H",h,starts["1H"]))


def verify_day(exe,fw,s,cut,archive,stored):
    record, = [q for q in archive["packets"] if q["symbol"]==s]
    msg = daily_packet(fw,s,record,archive["first"],cut)
    result = day.old.invoke(exe,msg)
    seen = [v for v in result["trace"] if "watch" in v]
    assert seen==[v for v in stored[s] if msg["first"]*1000<=v["t"]<=cut]
    assert seen and seen[-1]["t"]==cut and result["clocks"] in (2,4)
    return dict(sha=result["sha"],observed=seen)


def compare(output,reference,symbol,end):
    """Compare the entire history of published rows for this symbol on each clock."""
    for k in ("rows","reference"):
        rows = [v for v in output[k] if v["symbol"]==symbol]
        expected = [five.f.trim(v) for v in reference[k] if v["symbol"]==symbol and v["arm"]=="V3"
                    and v["t"]<=end]
        assert sorted(rows,key=lambda r:r["event"])==sorted(expected,key=lambda r:r["event"])


def first_publication(earlier,current,key,clock,signal):
    assert clock in ("rows","reference")
    assert all(v["event"]!=key for v in earlier[clock])
    row, = [r for r in current[clock] if r["event"]==key]
    assert row["t"]==signal
    return row


def verify_signal(exe,fw,k,plan,source,batch,reference,minimum):
    key = k.removeprefix("Weekly/")
    assert k=="Weekly/"+key and source in (0,1)
    clock = ("reference","rows")[source]
    s,t = plan["symbol"],plan["signal"]
    pair = []
    for end in (t-o.FIVE,t):
        data = weekly_packet(fw,s,batch,end)
        out = day.old.invoke(exe,data)
        compare(out,reference,s,end)
        pair.append(out)
    decision = first_publication(*pair,key,clock,t)
    assert decision["model"]==plan["model"] and decision["side"]==1
    expected, = [v for v in reference[clock] if v["event"]==key]
    assert radar.reason(dict(decision,expires=expected["expires"]),minimum) is None
    # A valid native plan must exist before fetching the independently delayed price.
    with fw.connect(o.RUNTIME,s) as db:
        quote, = fw._read(db,s,"5m",o.FIVE,t,t+o.FIVE)
    levels = radar.levels(decision,quote[4],minimum)
    assert levels and levels==expected["levels"]
    assert expected["entry_time"]==t+o.FIVE and quote[4]==expected["entry"]
    return dict(signal=t,day=plan["day"],modes=plan["modes"],symbol=s,model=plan["model"],
                minutes=(15,5)[source],close=decision["close"],rank=decision["rank"],
                quote=t+o.FIVE,entry=quote[4],levels=levels,at_signal=radar.levels(decision,decision["close"],minimum),
                prefix_sha=[r["sha"] for r in pair],
                auxiliary_same_origin=any(r["event"]==key for r in pair[-1]["reference"]))


def compile_observer(build,folder,source,bridge_sha,meta):
    folder.mkdir()
    bridge = folder/"main.swift"
    bridge.write_text(source)
    assert o.sha(bridge)==bridge_sha and meta["engines"]==radar.ENGINES and meta["desk"]==o.DESK
    exe = radar.compile_native(build,folder,depth=True,bridge=bridge)
    assert o.sha(folder/"Source.swift")==meta["generated"]
    return exe


def main(root):
    out = root/"okx26-mac-relay-prefix.json.gz"
    if out.exists():
        raise FileExistsError(out)
    build,fw,paper = o.load_adapter()
    assert o.sha(five.mac.TAB)==five.mac.TAB_SHA
    daily = p.archive(watch.SOURCE,watch.native.DIGEST)
    history = p.archive(weeks.SOURCE,weeks.SHA)
    reference = history["periods"]["recent"]
    direct = p.archive(FIVE,week.first.SIGNALS)
    _,_,aux = five.inputs()
    picks = p.archive(week.BASE,week.PRIOR)["periods"]["recent"]["picks"]
    assert daily["minimum_stop"]==direct["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert direct["native"]["tab"]==five.mac.TAB_SHA
    batch = {b["week"]:b for b in direct["batches"] if b["period"]=="recent"}
    plans = {k:v for k,v in reference["proof"].items() if k.startswith("Weekly/V3/")}
    days = sorted({(v["symbol"],v["day"]) for v in plans.values()})
    assert len(plans)==42
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with ThreadPoolExecutor(max_workers=2) as workers:
            large = workers.submit(compile_observer,build,folder/"daily",watch.source(),
                                   history["daily"]["bridge"],daily["native"])
            small = workers.submit(compile_observer,build,folder/"weekly",five.source(),
                                   direct["native"]["bridge"],direct["native"])
            dex,wex = large.result(),small.result()
            def background(key):
                s,t = key
                return verify_day(dex,fw,s,t,daily,history["daily"]["watch"])
            snapshots = dict(zip(days,workers.map(background,days)))
            print(len(days),"verified daily packets",flush=True)
            def rerun(k):
                key = k[len("Weekly/"):]
                v = plans[k]
                b = batch[key.split("/")[2]]
                lookup = watch.calendar({v["symbol"]:snapshots[v["symbol"],v["day"]]["observed"]})
                ticket = dict(event=k,side=1,symbol=v["symbol"],model=v["model"],
                              draw=0,i=1,time=v["signal"]+o.FIVE)
                assert watch.qualify([ticket],lookup,[v["signal"]])=={k:v}
                rows = dict(reference=aux[b["feed_sha"]],rows=b["rows"])
                return verify_signal(wex,fw,k,v,picks[key],b,rows,paper.MIN_STOP_FRACTION)
            proof = dict(zip(plans,workers.map(rerun,plans)))
    # Link historical allocations only after all price-limited runs have finished.
    old = p.archive(CALENDAR,SHA)["periods"]["recent"]
    funded = {r["event"] for r in old["accounts"]["all"]["accepted"]}
    for k,v in proof.items():
        name = watch.PREFIX+k
        v["added"] = name in reference["added"]
        v["paid"] = name in funded
        if v["added"]:
            assert old["proof"][name]["signal"]==v["signal"]
        assert not v["paid"] or v["added"]
    assert {k for k in funded if k.startswith("D1Watch/Weekly/")}=={
        watch.PREFIX+k for k,v in proof.items() if v["paid"]}
    counts = {key:dict(Counter(v["minutes"] for v in proof.values() if key=="all" or v[key]))
              for key in ("all","paid","added","auxiliary_same_origin")}
    print(counts,flush=True)
    files = [__file__,watch.__file__,day.__file__,day.old.__file__,day.BRIDGE,five.__file__,
             five.BRIDGE,five.mac.TAB,five.five.__file__,radar.__file__,radar.BRIDGE,fw.__file__]
    inputs = [watch.native.DIGEST,weeks.SHA,week.first.SIGNALS,week.PRIOR,SHA,*direct["inputs"]]
    result = dict(inputs=inputs,counts=counts,observations=proof,window=direct["windows"]["recent"],
                  sources={f.name:o.sha(f) for f in map(Path,files)},engines=radar.ENGINES,
                  daily=[dict(v,symbol=s,day=t) for (s,t),v in snapshots.items()],
                  minimum_stop=paper.MIN_STOP_FRACTION)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
