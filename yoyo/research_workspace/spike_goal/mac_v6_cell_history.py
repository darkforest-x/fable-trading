"""Use only previously completed native paper plans in the identical Mac setup.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_cell_history <directory>
Unchanged OKX26 Mac post-rotation books. Shifted clocks use only their own
strictly earlier settlement notices. No actual allocation feeds the signal.
"""
from itertools import groupby
import gzip
from math import fsum, isclose, isfinite
from pathlib import Path
import json
import subprocess
import sys
import tempfile

from . import mac_v6_breadth as source

btc, m, h, loss = source.btc, source.m, source.h, source.loss
RULE = m.RULE.with_name("MacCellHistory.swift")


def cell(row):
    return row["symbol"], row["model"], row["side"]


def history(events):
    """At each M5 confirmation, use only the latest earlier closing batch per exact cell."""
    last, output = {}, {}
    previous = -1
    for at, same in groupby(events, key=lambda x: x["time"]):
        if at <= previous:
            raise ValueError("Expected chronological notices")
        previous = at
        closed = {}
        for row in same:
            key, k = cell(row), row["event"]
            if "net" in row:
                if not isfinite(row["net"]) or k in closed.setdefault(key, {}):
                    raise ValueError("Invalid settlement notice")
                closed[key][k] = row["net"]
            else:
                if k in output or type(row["payer"]) is not bool:
                    raise ValueError("Invalid confirmation")
                stamp, payoffs = last.get(key, (0, {}))
                drop = row["payer"] and bool(payoffs) and all(v < 0 for v in payoffs.values())
                output[k] = dict(prior=sorted(payoffs), settled=stamp, drop=drop)
        last.update({key: (at, batch) for key, batch in closed.items()})
    return output


def notices(group, proof, market, grid):
    """Emit the original payable plan net R at the later exit bar close, never on its quote."""
    events, receipts = [], {}
    for t in group:
        k = t["event"]
        if k not in proof:
            continue
        v = proof[k]
        assert cell(v) == cell(t) and t["time"] == v["quote"] == grid[t["i"]]
        assert v["signal"] == grid[t["i"]-1] == v["quote"]-m.o.FIVE
        item = dict(event=k, symbol=v["symbol"], model=v["model"], side=v["side"])
        events.append(dict(item, time=v["signal"], payer=v["payer"]))
        if not v["payer"]:
            continue
        pnl = loss.pairs.native(t, market, grid)
        assert all(grid[x["j"]-1] <= x["exit_time"] <= grid[x["j"]] for x in t["legs"])
        settled = int(grid[max(x["j"] for x in t["legs"])])
        assert settled > v["quote"] and k not in receipts
        receipts[k] = dict(pnl, settled=settled, exits=[leg["exit_time"] for leg in t["legs"]])
        events.append(dict(item, time=settled, net=pnl["net"]))
    assert receipts.keys() == {k for k, v in proof.items() if v["payer"]}
    return sorted(events, key=lambda v: (v["time"], v["event"])), receipts


def verify(events, exe):
    """Check an independent Swift query and cut off later notices at every confirmation."""
    decisions = history(events)
    raw = json.dumps(events, allow_nan=False).encode()
    assert json.loads(subprocess.check_output([exe], input=raw)) == decisions
    cuts = sorted({e["time"] for e in events if "net" not in e})
    for at in cuts:
        head = [e for e in events if e["time"] < at or (e["time"] == at and "net" not in e)]
        snapshot = history(head)
        assert snapshot == {e["event"]: decisions[e["event"]] for e in head if "net" not in e}
    for at in cuts[::max(1, len(cuts)//8)]:
        altered = [dict(e, net=1. if e["net"] < 0 else -1.) if "net" in e and e["time"] >= at else e
                   for e in events]
        rewrite = history(altered)
        assert all(decisions[e["event"]] == rewrite[e["event"]] for e in events
                   if e["time"] <= at and "net" not in e)
    return decisions, len(cuts)


def prepare(folder, name, book, market, grid, records, ref):
    selection = btc.joint.prepare(folder, name, book, market, grid, records, ref["stress_bars"][name])
    assert selection == ref["selection"][name]
    clocks, summaries = {}, {}
    for label, group in m.chain.cc.groups(book["tickets"]):
        old = ref["periods"][name][label]["proof"]
        events, receipts = notices(group, old, market, grid)
        decisions, cuts = verify(events, folder/"check")
        assert decisions.keys() == old.keys()
        proof = clocks[label] = {}
        for k, v in old.items():
            assert v["payer"] == records[k]["payer"]
            # The existing replay adapter requires both BTC diagnostics. Neither
            # these prices nor the old decisions are included in the notice stream.
            info = {f: v[f] for f in ("symbol", "side", "model", "payer", "signal", "quote", "i", "before", "at")}
            batch = decisions[k]
            known = {p: r for p, r in receipts.items() if cell(v) == cell(old[p]) and r["settled"] < v["signal"]}
            last = max((r["settled"] for r in known.values()), default=0)
            keys = sorted(p for p, r in known.items() if r["settled"] == last)
            assert batch == dict(prior=keys, settled=last, drop=v["payer"] and
                                 max((known[p]["net"] for p in keys), default=0.) < 0)
            proof[k] = dict(info, **batch)
        summaries[label] = dict(receipts=receipts, cuts=cuts)
    assert clocks["all"].keys() == records.keys()
    assert clocks["matched"].keys() == clocks["random1"].keys() == clocks["random2"].keys()
    full, paired = summaries["all"]["receipts"], summaries["matched"]["receipts"]
    assert all(full[k] == v for k, v in paired.items())
    (folder/f"{name}-btc.gz").write_bytes(m.c.pack(clocks))
    return selection, summaries


def differences(a, b):
    """Report disagreement without treating book resets as new independent history."""
    common = sorted(k for k in a.keys() & b.keys() if a[k]["signal"] == b[k]["signal"])
    assert all(cell(a[k]) == cell(b[k]) for k in common)
    return dict(n=len(common), different_batch=[k for k in common if a[k]["prior"] != b[k]["prior"]],
                different_role=[k for k in common if a[k]["payer"] != b[k]["payer"]],
                different_drop=[k for k in common if a[k]["drop"] != b[k]["drop"]])


def attribute(result, ref):
    original = m.p.archive(loss.SOURCE, loss.SHA)
    controls = m.p.archive(loss.PAIRS, loss.DIGEST)
    result["overlap"] = {label: differences(result["periods"]["primary"][label]["proof"], v["proof"])
                         for label, v in result["periods"]["recent"].items()}
    for n, group in result["periods"].items():
        active = group["all"]
        proof = active["proof"]
        active["matched_diff"] = differences(proof, group["matched"]["proof"])
        control = controls["periods"][n]["rows"]
        for label, v in group.items():
            for key, account in v["accounts"].items():
                assert account["base"] == ref["periods"][n][label]["accounts"][key]["base"]
            if label != "all":
                for k, receipt in result["checks"][n][label]["receipts"].items():
                    assert all(isclose(receipt[f], control[k][label][f], abs_tol=1.e-9)
                               for f in ("time", *m.src.FIELDS))
        for key, account in active["accounts"].items():
            rows = original["periods"][n]["all"][key]["rows"]
            groups = account["baseline_groups"] = {}
            for k, row in rows.items():
                loss.reconcile(row, control.get(k))
                assert cell(proof[k]) == cell(row) and proof[k]["quote"] == row["time"]
            for tag in ("loss", "other", "cold"):
                part = {k: v for k, v in rows.items() if
                        ("loss" if proof[k]["drop"] else "other" if proof[k]["prior"] else "cold") == tag}
                groups[tag] = dict(loss.summarize(part, control), ids=sorted(part),
                                   first=sum(not v["second"] for v in part.values()))
            assert set(groups["loss"]["ids"]) == set(account["influence"]["direct"])
            assert isclose(fsum(r["net"] for r in groups.values())+1000, account["base"]["end"], abs_tol=1.e-6)
            assert isclose(fsum(r["points"] for r in groups.values()), account["base"]["max_dd"]*100, abs_tol=1.e-6)


def main(root):
    target = root/"okx26-mac-v6-cell-history.json.gz"
    if target.exists():
        raise FileExistsError(target)
    ref = m.p.archive(source.REF, source.SHA)
    coverage = m.p.archive(btc.past.warm.past.SOURCE, btc.past.warm.past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == ref[k] == coverage[k] for k in ("risk", "versions", "costs"))
    assert ref["windows"] == coverage["windows"] and tuple(ref["keys"]) == btc.lead.cover.KEYS
    assert ref["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(ref["sources"])
    for f in map(Path, (__file__, RULE, source.__file__, btc.__file__, btc.joint.__file__, loss.__file__,
                        loss.pairs.__file__, m.__file__, m.RULE, m.src.__file__, m.c.__file__,
                        btc.week.__file__, btc.week.prior.__file__, btc.lead.__file__, btc.past.__file__,
                        h.__file__, h.prior.source.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: ref[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*ref["inputs"], source.SHA])), sources=sources, selection={}, checks={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", folder/"check"], check=True)
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
            assert [grid[288], grid[-1]] == result["windows"][n]
            records = coverage["periods"][n]["records"]
            selection, audits = prepare(folder, n, book, market, grid, records, ref)
            result["selection"][n], result["checks"][n] = selection, audits
            print("prepared", n, len(records), flush=True)
        subprocess.run([m.src.VBT, "-m", btc.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == ref["runtime"]
    attribute(result, ref)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
