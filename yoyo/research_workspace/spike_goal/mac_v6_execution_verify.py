"""Verify archived entry-capacity and single-parent sensitivity without local market access.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_execution_verify
Use only the two pinned results and the prior M5 volume receipt. In particular
no live instrument table, private credentials or external disk are needed.
"""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from math import fsum, isclose

from . import mac_v6_contract_units as units

miss, m = units.miss, units.m
SOURCE = m.p.ROOT/"exp-spike-mac-v6-contract-units-okx26-20261221-v1"/"okx26-mac-v6-contract-units.json.gz"
SHA = "6844ae7113f897e169c42b0c6ab1c8a77ec4c076149880e4fd86b95e391ef04a"


def verify_account(book, ids):
    """Check the economic identity, omitted order and strict boundary independently."""
    a = book["base"]
    profits = {o["event"]: o["net"] for o in a["orders"]}
    assert len(profits) == a["trades"] and set(book["cases"]) == set(ids)
    assert isclose(fsum(profits.values())+1000, a["end"], abs_tol=1.e-6)
    assert Counter(c["state"] for c in book["cases"].values()) == book["states"]
    for k, case in book["cases"].items():
        assert (case["state"] == "funded") == (k in profits)
        if case["state"] == "absent":
            assert set(case) == {"state"}
            continue
        q, p = case["influence"], case["components"]
        removed = set(q["displaced"]+q["direct"])
        assert q["direct"] == ([k] if k in profits else [])
        assert removed <= profits.keys() and not set(q["added"]).intersection(profits)
        assert case["trades"] == len(profits)-len(removed)+len(q["added"])
        expected = fsum(v for e, v in profits.items() if e not in removed)+q["common_change"]+q["added_net"]
        assert isclose(expected+1000, case["end"], abs_tol=1.e-6)
        assert isclose(p["gross"]-p["fees"]-p["friction"]-p["funding"], expected, abs_tol=1.e-6)
        for flag, dd in (("lost", lambda r: r["max_dd"]), ("stress_lost", lambda r: r["intrabar"]["wick_dd"])):
            before = a["end"] > 100000 and dd(a) < .501
            after = case["end"] > 100000 and dd(case) < .501
            assert case[flag] == (before and not after)
        if k not in profits:
            assert (case["end"], case["max_dd"]) == (a["end"], a["max_dd"])


def verify_quantity(table, book, price_data, audit):
    """Cross-multiply original units against the conditional archived conversion."""
    ids = {o["event"] for o in book["base"]["orders"]}
    assert ids == table["entries"].keys()
    for k, entry in table["entries"].items():
        at = entry["time"]
        prior = sorted(d for d in audit["tables"] if d < datetime.fromtimestamp(at/1000, timezone.utc).date().isoformat())
        assert entry.get("snapshot") == (prior[-1] if prior else None)
        if not prior:
            assert entry["state"] == "no_prior_date" and "entry_ratio" not in entry
            continue
        symbol, j = entry["bar"].split("/")
        candle = price_data["prices"][symbol][j]
        assert candle["start"] == at and audit["checks"][entry["bar"]]["state"] == "agree"
        row = audit["tables"][prior[-1]][symbol]
        total = Decimal(str(candle["vol"])) * Decimal(row["ctVal"]) * Decimal(row["ctMult"])
        assert entry["face"] == row["ctVal"] and float(total) == entry["full_bar_units"]
        for leg, field in (("entry", "entry_units"), ("joint", "total_units")):
            required = Decimal(str(entry[field]))
            assert (k in table[leg+"_excess"]) == (required > total)
            assert isclose(float(required/total), entry[leg+"_ratio"], rel_tol=1.e-12)


def main():
    audit = m.p.archive(SOURCE, SHA)
    result = m.p.archive(units.INPUT, units.PIN)
    raw = m.p.archive(miss.VOL, miss.HASH)["periods"]["recent"]
    assert audit["inputs"] == [units.PIN, miss.HASH] and audit["keys"] == result["keys"]
    assert set(result["accounts"]) == set(audit["accounts"]) == set(miss.h.CLOCKS)
    states = Counter()
    for label, group in result["accounts"].items():
        for key, book in group.items():
            verify_account(book, result["ids"])
            states.update(book["states"])
            table = audit["accounts"][label][key]
            verify_quantity(table, book, raw, audit)
            recorded = {o["event"]: o["units"] for o in book["base"]["orders"]}
            assert all(row.get("entry_units", recorded[k]) == recorded[k] for k, row in table["entries"].items())
    print("clock scenarios", dict(states))
    shared, excess = set(result["ids"]), set(result["ids"])
    for key in result["hindsight"]:
        group = result["accounts"]["all"][key]
        shared.intersection_update(k for k, c in group["cases"].items() if c["lost"])
        excess.intersection_update(audit["accounts"]["all"][key]["entry_excess"])
    assert sorted(shared) == audit["shared"]
    print("required by every hindsight pass", len(shared))
    print("also over full-bar volume under dated terms", sorted(shared & excess))


if __name__ == "__main__":
    main()
