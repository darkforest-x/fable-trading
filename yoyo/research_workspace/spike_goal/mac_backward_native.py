"""Replay the original closed Mac clocks on the frozen earlier half-year.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_backward_native <directory>
The only changed input is the calendar. Keep both raw and first-quote rows so
other timeframes cannot affect event de-duplication or weekly seat assignment.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import early_history as h
from . import early_week as week
from . import mac_backward_inputs as base
from . import mac_daily_watch as watch
from . import mac_watch_weeks as weeks
from . import observe as o
from . import peers as p
from . import radar

SOURCE = p.ROOT/"exp-spike-mac-backward-inputs-okx26-20261219-v1"/"okx26-mac-backward-inputs.json.gz"
SHA = "3de9db7bb682b46513dc3eb0fa6aa305563fbb679cc644d274896cb5ea0266c6"


def collect(*args):
    """Detach the complete Swift output before the original reduced book is marked up."""
    raw = h.collect(*args)
    raw["local"] = deepcopy(raw["m15"])
    raw["four"] = deepcopy(raw["h4"])
    return raw


def verify(prior,ledger):
    assert all(ledger[k]==prior[k] for k in ("windows","first","symbols","minimum_stop"))
    assert len(ledger["batches"])==len(prior["schedule"])
    for b,expected in zip(ledger["batches"],prior["schedule"]):
        assert all(b[k]==v for k,v in expected.items())
        rows = [r for r in b["local"] if r["arm"]==h.cal.ARM]+[r for r in b["four"] if r["arm"]=="V3"]
        assert sorted(rows,key=lambda r:(r["t"],r["event"]))==[h.four.trim(r) for r in b["rows"]]
        for r in b["local"]+b["four"]:
            assert r["symbol"] in prior["spans"] and r["symbol"] not in b["missing"]
            assert r["t"]<=b["cutoff"] and r==h.four.trim(r)
        if b["monday"]:
            assert not any(r["arm"]=="V3" for r in b["four"])


def scheduled(build,fw,ledger):
    """M5 and M15 V3 start only after the Monday range has closed."""
    original = p.archive(week.first.INPUT.with_name("okx26-week-five.json.gz"),week.first.SIGNALS)
    assert all(original[k]==ledger[k] for k in ("symbols","first","minimum_stop"))
    assert o.sha(week.wf.mac.TAB)==week.wf.mac.TAB_SHA
    tasks = [{k:v for k,v in b.items() if k not in ("rows","local","four","counts")}
             for b in ledger["batches"] if not b["monday"]]
    assert len({b["feed_sha"] for b in tasks})==len(tasks)
    with tempfile.TemporaryDirectory() as tmp:
        exe = h.native(build,Path(tmp)/"v3",week.wf.source(),original["native"],False)
        parity = week.parity(exe,fw,ledger["symbols"],original)
        print("weekly parity",parity,flush=True)
        def job(b):
            data = week.scan(exe,fw,ledger["symbols"],b,base.END)
            if "prefix_check" in b:
                clip = week.scan(exe,fw,ledger["symbols"],b,base.END,True)
                for key in week.CLOCKS:
                    assert clip[key]==[r for r in data[key] if r["t"]<=clip["until"]]
                data["clip_dual"] = clip["dual_sha"]
            return dict(b,**data)
        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = list(pool.map(job,tasks))
    for key in week.CLOCKS:
        groups = [dict(b,rows=b[key]) for b in batches]
        radar.decisions(groups,fw,ledger["minimum_stop"],base.WINDOWS)
        print(key,sum("levels" in r for b in batches for r in b[key]),flush=True)
    return dict(batches=batches,archived_rows=parity,native=original["native"])


def recovery(build,fw,prior):
    """Apply the same daily watch source to symbols with eligible weekly history."""
    daily = watch.daily
    old = p.archive(watch.SOURCE,watch.native.DIGEST)
    ref = p.archive(weeks.SOURCE,weeks.SHA)["daily"]
    assert ref["code"]==o.sha(Path(watch.__file__)) and old["first"]==prior["first"]
    assert old["sources"]["mac_daily_structure.py"]==o.sha(Path(daily.__file__))
    assert old["minimum_stop"]==prior["minimum_stop"] and old["native"]["engines"]==radar.ENGINES
    scan = base.scope.scoped(daily.scan,START=base.START,END=base.END)
    with fw.connect(o.RUNTIME,"BTC-USDT-SWAP") as db:
        btc = daily.old.candles(fw._read(db,"BTC-USDT-SWAP","1H",daily.old.H,
                                         daily.capacity.warm_starts(base.START)["1H"],base.END))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        bridge = folder/"main.swift"
        bridge.write_text(watch.source())
        assert ref["bridge"]==o.sha(bridge)
        exe = radar.compile_native(build,folder,depth=True,bridge=bridge)
        assert old["native"]["generated"]==o.sha(folder/"Source.swift")
        with ThreadPoolExecutor(max_workers=3) as pool:
            packets = list(pool.map(lambda s:scan(exe,fw,s,prior["first"],btc),sorted(prior["spans"])))
    rows = {}
    for packet in packets:
        s = packet["symbol"]
        bars = prior["bars"][s]
        assert packet["unchecked"]==bars["daily_unchecked"]
        assert packet["checked"]+packet["unchecked"]==bars["counts"]["1D"]
        assert c.pack(packet["differences"])==c.pack(bars["prior_differences"])
        rows[s] = [v for v in packet["trace"] if "watch" in v]
        assert all(base.START<=v["t"]<=base.END and v["extreme"]<v["lower"] for v in rows[s])
    lookup = watch.calendar(rows)
    print("active symbol days",len(lookup),flush=True)
    return dict(watch=rows,packets=packets,bridge=ref["bridge"],generated=old["native"]["generated"])


def main(root):
    out = root/"okx26-mac-backward-native.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(SOURCE,SHA)
    build,fw,paper = o.load_adapter()
    assert prior["minimum_stop"]==paper.MIN_STOP_FRACTION and prior["desk"]==o.DESK
    assert list(base.schedule(fw,prior["first"]))==prior["schedule"]
    sources = [__file__,base.__file__,h.__file__,week.__file__,week.wf.__file__,radar.__file__,
               watch.__file__,watch.daily.__file__,watch.daily.BRIDGE,base.scope.__file__,c.__file__,
               h.local.__file__,h.four.__file__,h.mon.__file__,o.__file__,p.__file__,week.wf.mac.TAB]
    hashes = {f.name:o.sha(f) for f in map(Path,sources)}
    for other in (prior["sources"],prior["policy_sources"]):
        assert all(hashes[k]==other[k] for k in hashes.keys() & other.keys())
    run = base.scope.scoped(h.main,WINDOWS=base.WINDOWS,schedule=base.schedule,collect=collect)
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
        file = Path(tmp)/"okx26-early-history.json.gz"
        data = p.archive(file,o.sha(file))
    verify(prior,data)
    data["inputs"].extend([SHA,week.first.SIGNALS,watch.native.DIGEST,weeks.SHA])
    data["sources"].update(hashes)
    data.update({k:prior[k] for k in ("versions","risk","costs","desk")})
    data["swift"] = subprocess.check_output(["swiftc","--version"],text=True)
    data["weekly"] = scheduled(build,fw,data)
    data["daily"] = recovery(build,fw,prior)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))
