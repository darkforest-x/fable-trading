"""Measure OKX lot and trigger price compatibility without modifying any order.

A trade may fit two smaller equal legs and still have an off-grid stop. An
archived research date is not a guarantee of the terms in force at an entry.
The contemporary stress table is never used to select or score trades.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import math
import subprocess
from collections import Counter
from datetime import datetime, timezone
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from . import m1d_annual_roster as a
from . import m1d_own_turnover as rv
from . import mac_v6_contract_units as u

ROOT = a.ROOT.parent / "exp-spike-m1d-lot-audit-okx288-20261223-v1"
LIVE = "okx288-contracts.json.gz"
o, w = a.o, a.w
D = u.dec
GROUPS = {"all": 0, "matched": 0, "random1": 1, "random2": 2}


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    for m in (rv, rv.ref, a, a.e.u):
        assert cfg["parents"][m.ROOT.name] == o.sha(m.ROOT / "summary.json")
        other = json.loads((m.ROOT / "config.json").read_text())
        assert all(
            cfg[k] == other[k] for k in ("risk", "fixed", "controls", "costs", "gate")
        )
    assert cfg["long_arms"] == list(rv.LABELS) and cfg["annual_arms"] == list(a.ARMS)
    assert cfg["risk"] == [1000, 2, 0.01, 0.75]
    return cfg


def terms(rows):
    out = {}
    for v in rows:
        s = v["instId"]
        if s.endswith("-USDT-SWAP"):
            assert s not in out
            out[s] = {k: v[k] for k in u.FIELDS}
    assert a.mk.REF in out
    return out


def tables(cfg, current):
    earlier = {}
    for day, (reference, digest) in cfg["snapshots"].items():
        p = ROOT.parent / reference
        assert o.sha(p) == digest
        raw = p.read_bytes()
        body = json.loads(gzip.decompress(raw) if p.suffix == ".gz" else raw)
        if "fetched_at_utc" in body:
            assert body["fetched_at_utc"][:10] == day
        else:
            assert str(body["code"]) == "0"
        earlier[day] = terms(body["data"])
    if (ROOT / LIVE).exists():
        now = json.loads(gzip.decompress((ROOT / LIVE).read_bytes()))
    else:
        if current is None:
            rows = w.d.data.fetch(
                w.d.audit.base.History(), cfg["endpoint"], {"instType": "SWAP"}
            )
            current = rows, datetime.now(timezone.utc).isoformat()
        rows, stamp = current
        now = {"observed": stamp, "endpoint": cfg["endpoint"], "contracts": terms(rows)}
        assert datetime.fromisoformat(stamp) >= datetime.fromisoformat(
            cfg["registered"]
        )
    assert now["endpoint"] == cfg["endpoint"]
    return earlier, now


def lots(v, units, prices):
    """Per-exit minimum and step are contracts. Face is base units per contract."""
    face, step, minimum, maximum, tick = [
        D(v[k]) for k in ("ctVal", "lotSz", "minSz", "maxMktSz", "tickSz")
    ]
    if D(v["ctMult"]) != 1:
        raise ValueError("Unsupported contract multiplier")
    units = D(units)
    required = (minimum / step).to_integral_value(rounding=ROUND_CEILING) * step
    max_pair_steps = min(units // (2 * face * step), maximum // (2 * step))
    size = max_pair_steps * step
    fits = size >= required
    adjusted = 2 * face * size if fits else Decimal(0)
    assert adjusted <= units and 2 * size <= maximum and size % step == 0
    if fits:
        assert size >= minimum
    exact = adjusted == units
    bad = [k for k, px in prices.items() if D(px) % tick]
    return {
        "face": str(face),
        "step": str(step),
        "minimum": str(minimum),
        "tick": str(tick),
        "min_pair_units": str(2 * required * face),
        "fits": fits,
        "exact": exact,
        "contracts_per_leg": str(size) if fits else "",
        "fits_units": str(adjusted),
        "retained": float(adjusted / units),
        "off_grid": " ".join(bad),
        "stop_conflict": "stop" in bad,
        "tp_conflict": bool({"mid", "lower"} & set(bad)),
        "quote_conflict": "quote" in bad,
    }


def check(tables, snapshot, trade, mode):
    """Compare on a strictly earlier labeled date, or a separate present-day stress."""
    symbol, stamp = trade["symbol"], trade["time"]
    when = datetime.fromtimestamp(stamp / 1000, timezone.utc).date().isoformat()
    if mode == "earlier":
        key = max((k for k in tables if k < when), default=None)
        if key is None:
            return {"state": "no_prior_date"}
        row = tables[key].get(symbol)
    else:
        assert mode == "contemporary"
        key = snapshot["observed"]
        row = snapshot["contracts"].get(symbol)
    if not row:
        return {"snapshot": key, "state": "absent"}
    if (
        row["instId"] != symbol
        or row["state"] != "live"
        or row["instType"] != "SWAP"
        or row["ctType"] != "linear"
        or row["settleCcy"] != "USDT"
        or row["ctValCcy"] != symbol.split("-")[0]
        or int(row["listTime"]) > stamp
        or D(row["ctMult"]) != 1
    ):
        return {"snapshot": key, "state": "unsupported"}
    prices = {k: trade[k] for k in ("quote", "stop", "mid", "lower")}
    return {"snapshot": key, "state": "checked", **lots(row, trade["units"], prices)}


def tickets(pairs):
    book = {}

    def append(items):
        for row in items:
            key = row["event"], row["draw"]
            if key in book:
                raise ValueError("Duplicate native ticket")
            book[key] = row

    for pair in pairs.values():
        for item in pair:
            append(item[1][1])
    for name in a.HALVES:
        append(a.read(f"okx288-{name}-orders.json.gz")["book"]["tickets"])
    append(a.b.read("okx288-added-orders.json.gz")["book"]["tickets"])
    return book


def bookings(ticket_map):
    for scope, module, pool, arms in (
        ("54m", rv, "okx60", rv.LABELS),
        ("12m", a, "okx288", a.ARMS),
    ):
        summary = json.loads((module.ROOT / "summary.json").read_text())
        record = w.feed.archived(module.ROOT, pool + "-accounts.json.gz")["record"]
        for label in arms:
            owner = (
                a.e.u if scope == "54m" and label in ("held20", "prior20") else module
            )
            path = owner.ROOT / (pool + "-" + label + ".csv")
            assert json.loads((owner.ROOT / "summary.json").read_text())["files"][
                path.name
            ] == o.sha(path)
            with path.open(encoding="utf-8-sig", newline="") as f:
                actual = {x[30]: x for x in list(csv.reader(f))[1:] if x[26]}
            for group, draw in GROUPS.items():
                scale = 1.0
                seen = set()
                for n, items in record["accounts"].items():
                    part = items[label][group]
                    for v in part["accepted"]:
                        k = v["event"]
                        t = ticket_map[k, draw]
                        assert (
                            len(t["targets"]) == len(t["legs"]) == 2 and t["side"] == -1
                        )
                        assert k not in seen and label in record["gates"][k]
                        seen.add(k)
                        units = v["units"] * scale
                        equity = v["equity"] * scale
                        risk = v["risk"] * scale
                        assert (
                            units * t["price"] <= 0.75 * equity + 1e-8
                            and risk <= equity * 0.01 + 1e-8
                        )
                        assert math.isclose(units * t["risk"], risk)
                        if group == "all":
                            row = actual[k]
                            assert float(row[16]) == units and float(row[15]) == equity
                            assert (
                                float(row[13]) == t["price"] and row[2] == t["symbol"]
                            )
                            assert (
                                int(datetime.fromisoformat(row[12]).timestamp() * 1000)
                                == t["time"]
                            )
                        yield {
                            "scope": scope,
                            "label": label,
                            "ledger": group,
                            "half": n,
                            "event": k,
                            "symbol": t["symbol"],
                            "time": t["time"],
                            "units": units,
                            "risk": risk,
                            "equity": equity,
                            "quote": t["price"],
                            "stop": t["stop"],
                            "mid": t["targets"][0],
                            "lower": t["targets"][1],
                        }
                    scale *= part["end"] / 1000
                prior = summary["total"][label][group]
                assert (
                    len(seen) == prior["trades"]
                    and abs(scale * 1000 - prior["end"]) < 1e-6
                )
                if group == "all":
                    assert seen == actual.keys()


def stats(rows):
    verified = [v for v in rows if v["state"] == "checked"]
    return {
        "states": dict(Counter(v["state"] for v in rows)),
        "trades": len(rows),
        **{
            k: sum(v[k] for v in verified)
            for k in ("fits", "exact", "quote_conflict", "stop_conflict", "tp_conflict")
        },
        "fits_and_prices": sum(v["fits"] and not v["off_grid"] for v in verified),
        "exact_and_prices": sum(v["exact"] and not v["off_grid"] for v in verified),
        "mean_retained": sum(v["retained"] for v in verified) / len(verified)
        if verified
        else None,
        "min_retained": min((v["retained"] for v in verified), default=None),
    }


def run(current=None, pairs=None):
    cfg = config()
    earlier, today = tables(cfg, current)
    a.h.save(ROOT / LIVE, today)
    positions = list(bookings(tickets(pairs if pairs is not None else rv.s.pairs())))
    detail = []
    total = {}
    for scope, labels in (("54m", rv.LABELS), ("12m", a.ARMS)):
        total[scope] = {}
        for arm in labels:
            total[scope][arm] = {}
            for ledger in GROUPS:
                picked = [
                    v
                    for v in positions
                    if (v["scope"], v["label"], v["ledger"]) == (scope, arm, ledger)
                ]
                summary = total[scope][arm][ledger] = {}
                for mode in ("earlier", "contemporary"):
                    rows = [
                        dict(**v, mode=mode, **check(earlier, today, v, mode))
                        for v in picked
                    ]
                    detail.extend(rows)
                    summary[mode] = stats(rows)
                    if mode == "earlier":
                        summary[mode]["by_date"] = {
                            d: stats([v for v in rows if v.get("snapshot") == d])
                            for d in earlier
                        }
    assert len(detail) == 2 * len(positions)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=dict.fromkeys(k for v in detail for k in v))
    writer.writeheader()
    writer.writerows(detail)
    path = ROOT / "okx288-contract-checks.csv"
    payload = out.getvalue().encode("utf-8-sig")
    if path.exists():
        assert path.read_bytes() == payload
    else:
        path.write_bytes(payload)
    dest = ROOT / "summary.json"
    old = json.loads(dest.read_text()) if dest.exists() else {}
    record = {
        "code": old.get("code")
        or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "sources": {
            Path(p).name: o.sha(Path(p))
            for p in (__file__, u.__file__, rv.__file__, a.__file__)
        },
        "observed": today["observed"],
        "files": {f.name: o.sha(f) for f in (ROOT / "config.json", ROOT / LIVE, path)},
        "training_eligible": False,
        "production_eligible": False,
        "bookings": len(positions),
        "total": total,
    }
    if old:
        assert old == record
    else:
        dest.write_text(json.dumps(record, indent=2) + "\n")
    return record


if __name__ == "__main__":
    print(run()["bookings"])
