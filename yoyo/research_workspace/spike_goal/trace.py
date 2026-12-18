"""Account for native M3 watches, forks and cancellations using the original closed clock.

.venv/bin/python -m yoyo.research_workspace.spike_goal.trace <output directory>
The observer has no trading functions. Original review hashes must remain unchanged.
"""
import json
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from . import capacity as k
from . import observe as o
from . import peers as p


def lost(side, quarter, hour, level):
    """The desk uses the closed 15m price at the far cloud edge and last closed 1H at the neckline."""
    far = min(hour[20], hour[50]) if side > 0 else max(hour[20], hour[50])
    cloud = side * (quarter["c"] - far) < 0
    line = side * (hour["c"] - level) < 0
    assert cloud or line
    return "both_lost" if cloud and line else "cloud_lost" if cloud else "neckline_lost"


def observe(reader, base, fw):
    signals, m2 = {}, []

    class Watch(fw.judge.NativeMonitor):
        def step(self, h4, h, q, btc, events):
            out = super().step(h4, h, q, btc, events)
            t = base + q[-1]["end"]
            for event in events:
                if event["model"].startswith("M2"):
                    m2.append(dict(t=t, key=event["key"], model=event["model"], kind=event["type"]))
                if not event["model"].startswith("M3"):
                    continue
                key = event["key"]
                assert key not in signals and event["type"] == "context"
                symbol, side = event["x"], 1 if event["dir"] == "long" else -1
                assert event["msb"] == self.levels["high" if side > 0 else "low"]
                signals[key] = dict(t=t, symbol=symbol, key=key, model=event["model"], side=side,
                                    level=event["msb"], confirmed=base+int(event["confirmed"]*60000),
                                    impulse=h[-1]["rv"], stages=[])
            for a in out:
                if not a["model"].startswith("M3"):
                    continue
                item = signals[a["key"]]
                s = item["side"]
                stage = dict(t=t, stage=a["stage"], reason=a["reason"], kind=a["model"],
                             cloud1=fw.expands(h,s), cloud4=fw.expands(h4,s),
                             q_rv=q[-1]["rv"], h_rv=h[-1]["rv"], close=q[-1]["c"],
                             hour_close=h[-1]["c"], ema20=h[-1][20], ema50=h[-1][50],
                             stop=a["stop"], target=a["target"], msb=a["msb"])
                if stage["reason"] == "cloud or flipped neckline lost":
                    stage["cause"] = lost(s,q[-1],h[-1],item["level"])
                item["stages"].append(stage)
            return out

    reader.__globals__["judge"] = SimpleNamespace(**dict(vars(fw.judge), NativeMonitor=Watch))
    return signals, m2


def summarize(rows):
    terminal, cancels, transitions, delays = Counter(), Counter(), Counter(), Counter()
    for r in rows:
        path = r["stages"]
        names = [x["stage"] for x in path]
        assert names[0] == "watch" and path[0]["t"] == r["t"]
        assert all(x["t"] < y["t"] for x,y in zip(path, path[1:]))
        assert r["confirmed"] <= r["t"]
        delays[str((r["t"]-r["confirmed"])//60000)] += 1
        if names[-1] == "cancel":
            last = path[-1]
            cancels[last.get("cause",last["reason"])] += 1
            terminal[f'{names[-2]}/cancel'] += 1
            names = names[:-1]
        elif names[-1] == "review":
            terminal["review"] += 1
        else:
            terminal[names[-1]+"/cutoff"] += 1
        assert names == ["watch","retest","msb","review"][:len(names)]
        transitions.update(names)
    assert sum(terminal.values()) == len(rows)
    return dict(stages=dict(transitions),terminal=dict(terminal),cancels=dict(cancels),
                native_delay_minutes=dict(delays))


def audit_week(prior, full, fw, paper, exe):
    start, cut = prior["start"], prior["cutoff"]
    name = prior["period"]
    symbols = tuple(s for s in full if s not in prior["missing"])

    def read(at):
        reader, policy = k.adapter(fw,paper,symbols)
        signals, m2 = observe(reader,start,fw)
        batch = reader(o.RUNTIME,exe,at)
        assert batch["week"] == prior["week"] and batch["close_ms"] == at
        return batch, signals, m2, policy

    batch, signals, m2, policy = read(cut)
    rows = o.decisions(batch, *o.PERIODS[name],policy,fw)
    assert json.dumps(rows,sort_keys=True) == json.dumps(prior["rows"],sort_keys=True)
    check = prior["prefix_check"]
    if check:
        shorter, early, _, _ = read(check)
        assert shorter["reviews"] == [r for r in batch["reviews"] if r["observed"] <= check]
        assert early == {key:dict(v,stages=[e for e in v["stages"] if e["t"] <= check])
                         for key,v in signals.items() if v["t"] <= check}

    left, right = o.PERIODS[name]
    visible = [s for s in signals.values() if left <= s["t"] < right]
    follow = []
    for a in batch["reviews"]:
        if not a["model"].startswith("M3") or not a["follow"] or a["observed"] < left:
            continue
        v = signals[a["key"]]
        assert v["stages"][-1]["stage"] == "review" and v["stages"][-1]["t"] == a["observed"]
        volume = a["cloud_volume"]
        assert volume["impulse"] == v["impulse"] and volume["retest"] == v["stages"][1]["q_rv"]
        follow.append(dict(event=a["key"], t=a["observed"], model=a["model"],
                           expanding=a["expanding"], volume=volume, origin_in_period=v["t"]>=left))
    assert len(visible) == sum(r["source"]=="context" and r["model"].startswith("M3") for r in rows)
    return dict(period=name, week=prior["week"], cutoff=cut, prefix_check=check, checked=len(rows),
                contexts=visible,follow=follow,m2=[v for v in m2 if v["t"]>=left])


def run():
    frozen = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    build, fw, paper = o.load_adapter()
    for path, digest in frozen["sources"].items():
        if path != "swift":
            assert o.sha(o.SOURCE/path) == digest
    with tempfile.TemporaryDirectory() as tmp:
        exe = build.build(Path(tmp))
        assert o.sha(exe.parent/"Source.swift") == frozen["sources"]["swift"]
        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = []
            for batch in pool.map(lambda x: audit_week(x,frozen["symbols"],fw,paper,exe), frozen["batches"]):
                batches.append(batch)
                if len(batches)%10 == 0:
                    print(len(batches), batch["week"], flush=True)
    summary = {}
    for name in o.PERIODS:
        subset = [b for b in batches if b["period"]==name]
        watches = [w for b in subset for w in b["contexts"]]
        summary[name] = dict(summarize(watches), checked=sum(b["checked"] for b in subset),
                             m2=dict(Counter(e["model"]+"/"+e["kind"] for b in subset for e in b["m2"])))
        print(name,summary[name],flush=True)
    return dict(created=datetime.now(timezone.utc).isoformat(), windows=o.PERIODS, input=p.INPUTS["reviews"],
                sources=frozen["sources"], summary=summary, batches=batches)


if __name__ == "__main__":
    path = Path(sys.argv[1]) / "okx26-m3-trace.json.gz"
    if path.exists():
        raise FileExistsError(path)
    payload = k.c.pack(run())
    with path.open("xb") as f:
        f.write(payload)
