"""Describe OKX26 M1-A/B zone retest outcomes by the earlier H1 close beyond MSB.

Use the archived native plan and its own two matched draws. There is no order
generation, threshold search or account reallocation. From the repository root:
.venv/bin/python -m yoyo.research_workspace.spike_goal.three_tap_msb OUTPUT_DIR
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import platform
from statistics import fmean
import subprocess
import sys

import numpy as np

from . import capital, m1b_earlier_receipts, m1b_room, observe, peers, playbook_paths

SPLIT = 0.5
BANDS = (0, .25, .5, 1)
DRAWS, SEED = 5000, 1221
NAME = "okx26-three-tap-msb.json.gz"
METRICS = ("win", "payoff", "net")


def receipt(t, label):
    """Convert a two-leg archived R receipt to equal-notional rates and verify its label."""
    if len(t["legs"]) != 2 or t["risk"] <= 0 or t["price"] <= 0:
        raise ValueError("Incomplete native plan")
    scale = t["risk"] / t["price"]
    gross, net = m1b_earlier_receipts.outcome(t)
    np.testing.assert_allclose([gross, net], [label["gross"], label["net"]], rtol=0, atol=1e-11)
    costs = {k: fmean(leg[k] for leg in t["legs"]) * scale for k in ("fees", "friction", "funding")}
    return dict(gross=gross, net=net, time=t["time"], exits=[leg["reason"] for leg in t["legs"]], **costs)


def attach(signals, paths, book):
    plans = {(s["period"], s["event"]): s for s in signals}
    if len(plans) != len(signals):
        raise ValueError("Duplicate signal")
    tickets = {}
    for p, batch in book["periods"].items():
        for t in batch["tickets"]:
            if t["model"] in ("M1-A", "M1-B"):
                key = (p, t["event"], t["draw"])
                if key in tickets:
                    raise ValueError("Duplicate timing draw")
                tickets[key] = t
    out = []
    for r in paths["rows"]:
        if r["code"] not in ("M1-A", "M1-B"):
            continue
        event, = r["events"]
        k = (r["period"], event)
        s = plans.pop(k)
        assert s["arm"] == r["arm"] and s["model"] == r["code"] and r["stage"] == "plan"
        assert s["symbol"] == r["symbol"] and s["side"] == r["side"]
        assert s["origin"] < s["msb"] <= s["plan_time"] < s["t"]
        assert s["t"] + observe.FIVE == s["entry_time"] == r["time"]
        assert s["entry"] == r["price"]
        np.testing.assert_allclose(s["levels"], [r["stop"], *r["targets"]], rtol=1e-9, atol=1e-7)
        if len(r["labels"]) != 3:
            raise ValueError("Both matched draws required")
        draws = []
        original = tickets[(*k, 0)]
        for j, label in enumerate(r["labels"]):
            t = tickets.pop((*k, j))
            assert t["side"] == s["side"] and t["symbol"] == s["symbol"] and t["matches"] == 2
            assert t["model"] == s["model"] and t["end_i"] - t["i"] == original["end_i"] - original["i"]
            if j == 0:
                assert t["time"] == r["time"] and t["price"] == r["price"]
            draws.append(receipt(t, label))
        if s["label"] not in ("Retest", "Deep", "OTE") or not 0 < s["strength"] < float("inf"):
            raise ValueError("Unknown setup or invalid strength")
        out.append(dict(s, account=r["account"], draws=draws))
    if plans or tickets:
        raise ValueError("Missing plan or receipt")
    return out


def describe(rows):
    if not rows:
        return None

    def stats(draws):
        net = [x["net"] for x in draws]
        costs = {k: fmean(x[k] for x in draws) for k in ("gross", "fees", "friction", "funding")}
        wins, losses = [x for x in net if x > 0], [x for x in net if x < 0]
        return dict(m1b_room.stats(net), **costs, worst=min(net), best=max(net),
                    avg_win=fmean(wins) if wins else None, avg_loss=fmean(losses) if losses else None)

    return dict(model=stats([r["draws"][0] for r in rows]),
                random=stats([x for r in rows for x in r["draws"][1:]]),
                weeks=len({r["week"] for r in rows}), symbols=len({r["symbol"] for r in rows}),
                account=Counter(r["account"] for r in rows))


def contrasts(rows, weights):
    """Compare strong minus weak, retaining each pair of controls in its signal week.

    Dimensions before resampling are week, strength group, model/control, and
    sufficient statistics (count, wins, losses, winning sum, absolute losing sum).
    No payoff ratio is imputed for samples without both wins and losses.
    """
    weeks = sorted({r["week"] for r in rows})
    block = np.zeros((len(weeks), 2, 2, 5))
    for r in rows:
        group = block[weeks.index(r["week"]), int(r["strength"] >= SPLIT)]
        for j, draw in enumerate(r["draws"]):
            y = draw["net"]
            group[int(j > 0)] += [1, y > 0, y < 0, max(y, 0), max(-y, 0)]
    totals = np.einsum("dw,wgrf->fdrg", weights, block)
    n, wins, losses, pos, neg = totals
    with np.errstate(invalid="ignore", divide="ignore"):
        metrics = (wins / n, (pos / wins) / (neg / losses), (pos - neg) / n)
    result = {}
    for name, metric in zip(METRICS, metrics):
        gaps = metric[:, :, 1] - metric[:, :, 0]
        result[name] = dict(model=gaps[:, 0], random=gaps[:, 1], adjusted=gaps[:, 0] - gaps[:, 1])
    return result


def uncertainty(rows):
    """Percentile intervals from paired week clusters, plus leave-one-symbol and tail checks."""
    n = len({r["week"] for r in rows})
    weights = np.random.default_rng(SEED).multinomial(n, [1/n]*n, size=DRAWS)
    values = contrasts(rows, np.vstack([np.ones(n), weights]))

    def interval(v):
        valid = v[1:][np.isfinite(v[1:])]
        return dict(gap=float(v[0]) if np.isfinite(v[0]) else None, valid=len(valid),
                    ci95=np.quantile(valid, [.025, .975]).tolist() if len(valid) else None)

    def omitted(sub):
        if not sub:
            return None
        single = contrasts(sub, np.ones((1, len({r["week"] for r in sub}))))
        return {name: float(a["model"][0]) if np.isfinite(a["model"][0]) else None
                for name, a in single.items()}

    tail = sorted(rows, key=lambda r: r["draws"][0]["net"])
    return dict(gaps={m: {k: interval(v) for k, v in a.items()} for m, a in values.items()},
                no_best=omitted(tail[:-1]), no_worst=omitted(tail[1:]),
                no_symbol={s: omitted([r for r in rows if r["symbol"] != s])
                           for s in sorted({r["symbol"] for r in rows})})


def compare(rows):
    groups = {"all": describe(rows), "weak": describe([r for r in rows if r["strength"] < SPLIT]),
              "strong": describe([r for r in rows if r["strength"] >= SPLIT])}
    groups["bands"] = {str(a): describe([r for r in rows if a <= r["strength"] < b])
                       for a, b in zip(BANDS, (*BANDS[1:], float("inf")))}
    return dict(groups, **uncertainty(rows))


def generate():
    from . import three_tap_inputs
    signals, audit = three_tap_inputs.collect()
    archive, digest = list(m1b_room.INPUTS.items())[1]
    paths = peers.archive(peers.ROOT / archive, digest)
    book = peers.archive(peers.ROOT / playbook_paths.RADAR, playbook_paths.HASHES[playbook_paths.RADAR])
    rows = attach(signals, paths, book)
    grouped = defaultdict(list)
    clocks = Counter()
    for r in rows:
        if r["label"] == "OTE":
            continue
        clocks[r["symbol"], r["model"], r["t"]] += 1
        for period in ("year", r["period"]):
            grouped[r["arm"], r["model"], period].append(r)
    assert len(rows) == 477
    expected = {("V3", "M1-A"): 256, ("V3", "M1-B"): 135, ("V4.2", "M1-A"): 30, ("V4.2", "M1-B"): 38}
    assert {(a, b): len(v) for (a, b, p), v in grouped.items() if p == "year"} == expected
    return dict(created=datetime.now(timezone.utc).isoformat(), audit=audit, windows=observe.PERIODS,
                commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                versions=[platform.python_version(), np.__version__], original_engine=book["engine"]["versions"],
                scripts={p.name: observe.sha(p) for p in (Path(__file__), Path(three_tap_inputs.__file__))},
                inputs={**m1b_room.INPUTS, playbook_paths.RADAR: playbook_paths.HASHES[playbook_paths.RADAR]},
                costs=book["costs"], split=SPLIT, bands=BANDS, seed=SEED, draws=DRAWS,
                shared_clocks=Counter(k[1] for k, count in clocks.items() if count > 1), rows=rows,
                groups={"/".join(k): compare(v) for k, v in grouped.items()})


if __name__ == "__main__":
    output = Path(sys.argv[1]) / NAME
    if output.exists():
        raise FileExistsError(output)
    payload = capital.pack(generate())
    with output.open("xb") as handle:
        handle.write(payload)
    print(output, len(payload), observe.sha(output))
