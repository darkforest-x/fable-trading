"""Evaluate opposing 24h BTC movement at confirmation, before delayed quotes.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_btc_direction <directory>
Each control uses its own earlier BTC endpoint. No signal selection uses the
paired labels, historical allocation, score, future ticks or family attribution.
"""
import gzip
from hashlib import sha256
import json
from math import fsum, isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_joint_stop as joint
from . import mac_v6_first_loss as loss

m, h, week, lead, past = joint.m, joint.h, joint.week, joint.lead, joint.past
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_btc_direction"
RULE = m.RULE.with_name("MacBTCDirection.swift")
BTC = "BTC-USDT-SWAP"


def inspect(times, prices, quote, side, payer):
    """Exactly 289 BTC-USDT-SWAP M5 closes ending five minutes before the quote."""
    if (side not in (-1, 1) or not isinstance(payer, bool) or len(times) != 289 or
            len(prices) != 289 or int(times[-1])+m.o.FIVE != quote or quote % m.o.FIVE or
            not np.all(np.diff(times) == m.o.FIVE) or not np.isfinite(prices).all() or min(prices) <= 0):
        raise ValueError("Missing or misaligned BTC confirmation history")
    before, at = float(prices[0]), float(prices[-1])
    return dict(start=int(times[0]), signal=int(times[-1]), quote=quote, before=before, at=at,
                side=side, payer=payer, opposite=side*(at-before) < 0,
                drop=payer and side*(at-before) < 0,
                digest=sha256(np.asarray(prices, dtype="<f8").tobytes()).hexdigest())


def prepare(folder, n, book, market, grid, records, expected):
    btc = market[BTC][0]
    assert len(grid) == len(btc)
    clocks = {}
    for label, group in m.chain.cc.groups(book["tickets"]):
        proof = clocks[label] = {}
        for t in group:
            k, i = t["event"], t["i"]
            if k not in records:
                continue
            assert k not in proof and i > 288 and grid[i] == t["time"]
            assert all(records[k][s] == t[s] for s in ("side", "symbol", "model"))
            observation = inspect(grid[i-289:i], btc[i-289:i], t["time"], t["side"], records[k]["payer"])
            proof[k] = dict(observation, i=i, symbol=t["symbol"], model=t["model"])
        raw = json.dumps(list(proof.values()), allow_nan=False).encode()
        assert json.loads(subprocess.check_output([folder/"check"], input=raw)) == [v["drop"] for v in proof.values()]
    assert clocks["all"].keys() == records.keys()
    assert all(v == clocks["all"][k] for k, v in clocks["matched"].items())
    assert clocks["matched"].keys() == clocks["random1"].keys() == clocks["random2"].keys()
    (folder/f"{n}-btc.gz").write_bytes(m.c.pack(clocks))
    return joint.prepare(folder, n, book, market, grid, records, expected)


def compare(folder, rows, tape, grid, bars, refs, proof):
    import pandas as pd

    legs = {r["event"]: r for r in rows}
    assert legs.keys() == proof.keys()
    for k, row in legs.items():
        x = proof[k]
        assert all(x[f] == row[f] for f in ("symbol", "i", "side", "payer"))
        i = row["i"]
        assert x["at"] == bars[BTC][i-1, 2] and x["before"] == bars[BTC][i-289, 2]
        assert x["signal"] == grid[i-1] and x["quote"] == grid[i]
    omit = {k for k, v in proof.items() if v["drop"]}
    kept = [r for r in rows if r["event"] not in omit]
    assert all(legs[k]["payer"] for k in omit)
    output, curves = {}, {}
    for key in lead.cover.KEYS:
        fraction, cfg = key.split("@")
        base_nav, _, base = week.account(rows, tape, grid, key, legs, bars)
        week.check_full(base, refs[key], refs[key]["orders"])
        nav, orders, result = week.account(kept, tape, grid, key, legs, bars)
        assert not result["insolvent"]
        result.update(audit=m.audit(kept, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction),
                      influence=week.influence(base, result, omit),
                      passed=week.qualified(result), stress_passed=week.qualified(result, stress=True),
                      base={k: base[k] for k in ("end", "max_dd", "trades", "win", "components", "insolvent")})
        output[key] = result
        curves[key], curves[key+"/base"] = nav, base_nav
    ret = pd.DataFrame(curves).vbt.to_returns().vbt.returns(freq="5min")
    values = [output[k[:-5]]["base"] if k.endswith("/base") else output[k] for k in curves]
    np.testing.assert_allclose(ret.total()+1, [v["end"]/m.c.CAPITAL for v in values], atol=1.e-9, rtol=1.e-9)
    np.testing.assert_allclose(-ret.max_drawdown(), [v["max_dd"] for v in values], atol=1.e-8, rtol=0.)
    return output


def attributed(rows, controls, proof):
    """Partition original funded IDs, never post-filter fills. Keep empty families explicit."""
    for k, v in rows.items():
        loss.reconcile(v, controls.get(k))
        assert proof[k]["payer"] and proof[k]["quote"] == v["time"]
        assert all(v[x] == proof[k][x] for x in ("side", "model", "symbol"))
    groups = {}
    for family in ("M1", "M2", "M3", "M4"):
        family_rows = {k: v for k, v in rows.items() if v["model"].split("-")[0] == family}
        for opposed in (False, True):
            part = {k: v for k, v in family_rows.items() if proof[k]["opposite"] == opposed}
            groups[family+("/opposite" if opposed else "/other")] = dict(
                loss.summarize(part, controls), ids=sorted(part), first=sum(not v["second"] for v in part.values()))
    assert sorted(k for v in groups.values() for k in v["ids"]) == sorted(rows)
    return groups


def attribute(result):
    original = m.p.archive(loss.SOURCE, loss.SHA)
    controls = m.p.archive(loss.PAIRS, loss.DIGEST)
    for field in ("windows", "keys", "costs", "versions", "risk"):
        assert original[field] == controls[field] == result[field]
    for n, group in result["periods"].items():
        proof = group["all"]["proof"]
        for key, row in group["all"]["accounts"].items():
            src = original["periods"][n]["all"][key]
            part = attributed(src["rows"], controls["periods"][n]["rows"], proof)
            assert isclose(fsum(t["net"] for t in part.values())+m.c.CAPITAL, row["base"]["end"], abs_tol=1.e-6)
            assert isclose(fsum(t["points"] for t in part.values()), 100*row["base"]["max_dd"], abs_tol=1.e-6)
            omitted = [k for name, t in part.items() if name.endswith("/opposite") for k in t["ids"]]
            assert sorted(omitted) == sorted(row["influence"]["direct"])
            row["baseline_groups"] = part


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    first = m.p.archive(h.SOURCE, h.SHA)
    other = m.p.archive(lead.shared.pair.SOURCE, lead.shared.pair.SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == first["runtime"] == other["runtime"]
    periods = {}
    for n in h.NAMES:
        batches = json.loads(gzip.decompress((folder/f"{n}.gz").read_bytes()))
        observed = json.loads(gzip.decompress((folder/f"{n}-btc.gz").read_bytes()))
        output = periods[n] = {}
        with np.load(folder/f"{n}-stress.npz", allow_pickle=False) as data:
            bars = dict(data)
        with np.load(folder/f"{n}.npz", allow_pickle=False) as tapes:
            for label, rows in batches.items():
                refs = (first["accounts"][label] if n == h.prior.NAME else
                        {k: v["base"] for k, v in other["periods"][n][label].items()})
                output[label] = dict(proof=observed[label], accounts=compare(folder, rows, tapes[label], tapes["grid"], bars, refs, observed[label]))
        print(n, [round(r["end"], 2) for r in output["all"]["accounts"].values()], flush=True)
    (folder/"output.gz").write_bytes(m.c.pack(dict(runtime=runtime, periods=periods)))


def main(root):
    target = root/"okx26-mac-v6-btc-direction.json.gz"
    if target.exists():
        raise FileExistsError(target)
    cache = m.p.archive(past.warm.SOURCE, past.warm.SHA)
    coverage = m.p.archive(past.warm.past.SOURCE, past.warm.past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == cache[k] == coverage[k] for k in ("risk", "versions", "costs"))
    assert cache["windows"] == coverage["windows"] and tuple(cache["keys"]) == lead.cover.KEYS
    assert cache["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(cache["sources"])
    for f in map(Path, (__file__, RULE, joint.__file__, loss.__file__, m.__file__, m.RULE, m.src.__file__, m.c.__file__, week.__file__,
                        week.prior.__file__, lead.__file__, past.__file__, h.__file__, h.prior.source.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: cache[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*cache["inputs"], past.warm.SHA, past.warm.past.SHA, h.SHA,
                                             lead.shared.pair.SHA, loss.SHA, loss.DIGEST, m.policy.weeks.SHA])), sources=sources, selection={})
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
            result["selection"][n] = prepare(folder, n, book, market, grid, records, cache["stress_bars"][n])
            print("prepared", n, len(records), flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == cache["runtime"]
    attribute(result)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))
