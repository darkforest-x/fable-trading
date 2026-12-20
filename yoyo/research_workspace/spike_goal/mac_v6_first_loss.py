"""Separate actual first-fill losses and same-ID timing controls on registered Mac books.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_first_loss <directory>
Use the original funding roles and actual risk only. Alternative native receipts
are independent R labels even if those clocks never funded the corresponding ID.
"""
from math import fsum, isclose
from pathlib import Path
import sys

from . import mac_v6_paired_gap as pairs
from . import mac_v6_stop_volatility as original

m = original.m
SOURCE = m.p.ROOT/"exp-spike-mac-v6-stop-volatility-okx26-20261220-v1"/"okx26-mac-v6-stop-volatility.json.gz"
SHA = "4362b7e944426081b8d06706070ca3708366c8f172aef25af01282d788cd88ee"
PAIRS = m.p.ROOT/"exp-spike-mac-v6-paired-gap-okx26-20261220-v1"/"okx26-mac-v6-paired-gap.json.gz"
DIGEST = "d71e2340839b2b0d4ef8e43e0b5d144a552eed1a71427358e2797112af57522f"
KINDS = ("gross_loss", "cost_loss", "rescue", "other")


def classify(gross, net):
    if net < 0:
        return "gross_loss" if gross < 0 else "cost_loss"
    return "rescue" if gross < 0 else "other"


def reconcile(row, group):
    """Require the original native quote, side, model, risk and both paired clocks."""
    assert row["risk"] > 0 and row["second"] == (row["peer"] is not None)
    assert isclose(row["gross"]-row["fees"]-row["friction"]-row["funding"], row["net"], abs_tol=1.e-9)
    if group is None:
        return
    assert group["payer"] and all(group[k] == row[k] for k in ("symbol", "side", "model"))
    source = group["matched"]
    assert source["time"] == group["signal"]+m.o.FIVE == row["time"]
    assert all(isclose(source[k], row[k], abs_tol=1.e-10) for k in m.src.FIELDS)
    assert group["random1"]["time"] != group["random2"]["time"]
    for label in ("random1", "random2"):
        s = group[label]
        assert s["time"]-row["time"] == s["shift"]*m.o.FIVE
        assert group["span"] < abs(s["shift"]) <= 8640 and s["max_rounding"] <= .5001
        assert isclose(s["gross"]-s["fees"]-s["friction"]-s["funding"], s["net"], abs_tol=1.e-9)


def summarize(rows, controls):
    """Original USDT and peak-to-trough contributions versus unit-R labels on identical IDs."""
    amounts = {f: fsum(r[f]*r["risk"] for r in rows.values()) for f in m.src.FIELDS}
    shared = [controls[k] for k in rows if k in controls]
    clocks = {}
    for l in pairs.LABELS:
        clocks[l] = dict(wins=sum(v[l]["net"] > 0 for v in shared),
                         **{f: fsum(v[l][f] for v in shared) for f in m.src.FIELDS})
    return dict(n=len(rows), wins=sum(v["net"] > 0 for v in rows.values()), **amounts,
                points=fsum(v["points"] for v in rows.values()), matched=len(shared), clocks=clocks,
                missing=sorted(rows.keys()-controls.keys()),
                both_higher=sum(t["matched"]["net"] < min(t["random1"]["net"], t["random2"]["net"])
                                for t in shared))


def analyze(account, controls):
    for k, row in account["rows"].items():
        reconcile(row, controls.get(k))
    result = {}
    for role in ("first", "second"):
        selected = {k: v for k, v in account["rows"].items() if v["second"] == (role == "second")}
        grouped = {kind: {k: v for k, v in selected.items() if classify(v["gross"], v["net"]) == kind}
                   for kind in KINDS}
        buckets = {k: dict(summarize(g, controls), ids=sorted(g)) for k, g in grouped.items()}
        summary = summarize(selected, controls)
        ref = account["groups"][role]
        assert all(ref[k] == summary[k] for k in ("n", "wins"))
        assert isclose(ref["pnl"], summary["net"], abs_tol=1.e-6)
        assert isclose(ref["points"], summary["points"], abs_tol=1.e-7)
        for metric in ("n", "wins", "points", "matched", "both_higher", *m.src.FIELDS):
            assert isclose(fsum(r[metric] for r in buckets.values()), summary[metric], abs_tol=1.e-7)
        result[role] = dict(summary, buckets=buckets)
    for field in m.src.FIELDS:
        assert isclose(fsum(r[field] for r in result.values()), account["components"][field], abs_tol=1.e-6)
    assert isclose(fsum(r["points"] for r in result.values()), account["max_dd"]*100, abs_tol=1.e-7)
    return dict(result, end=account["end"], max_dd=account["max_dd"])


def main(root):
    target = root/"okx26-mac-v6-first-loss.json.gz"
    if target.exists():
        raise FileExistsError(target)
    src = m.p.archive(SOURCE, SHA)
    comparisons = m.p.archive(PAIRS, DIGEST)
    keys = ("windows", "risk", "versions", "costs", "keys")
    assert all(src[k] == comparisons[k] for k in keys)
    assert src["costs"] == [m.c.MAKER, m.c.TAKER, m.c.SLIP]
    for doc, module in ((src, original), (comparisons, pairs)):
        for f in map(Path, (module.__file__, m.c.__file__)):
            assert doc["sources"][f.name] == m.o.sha(f)
    result = {k: src[k] for k in (*keys, "locked", "max_dd", "target")}
    result.update(sources={Path(f).name: m.o.sha(Path(f)) for f in
                           (__file__, original.__file__, pairs.__file__, m.c.__file__)},
                  inputs=[SHA, DIGEST], periods={})
    for n in original.history.NAMES:
        clock = src["periods"][n]["all"]
        paired = comparisons["periods"][n]
        out = {k: analyze(clock[k], paired["rows"]) for k in src["keys"]}
        result["periods"][n] = out
        print(n, out[src["locked"]]["first"]["n"], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
