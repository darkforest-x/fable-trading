"""Size two frozen static M1-D exits, without re-executing market events.

The previous VAH study has the same clock, entry, risk and static stop for
both native legs, including matched random entries. Net R is additive across
fractions. Win indicators and risk statistics must be computed after mixing.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_va_edge as edges
from yoyo.evaluation.btc_weekly_tpo_magnet import digest
from yoyo.research_workspace import m1d_va_poc as parent
from yoyo.research_workspace.m1_touch_stats import paired
from yoyo.research_workspace.m1d_extend_npoc import CFG as BOOT_CFG
from yoyo.research_workspace.m1d_extend_npoc import bootstrap

BASE = edges.ROOT / "exp-m1d-va-split-okx26-um632-20261215-v1"
CFG = json.loads((BASE / "config.json").read_text())
SOURCE = parent.BASE / "results"
FIELDS = ["gross_r", "fee_r", "net_r", "stress_r", "fund_r", "expiry_r"]


def mix(monday, poc, pct):
    """Keep unused-leg missing funding out of the two endpoint estimates."""
    if pct == 0:
        return monday
    if pct == 100:
        return poc
    return (monday * (100 - pct) + poc * pct) / 100


def scenarios(rows):
    """VectorBT broadcasts the predeclared sizes across native ledger columns."""
    import vectorbt as vbt

    def legs(prefix):
        leg = rows[[prefix + k for k in FIELDS[:-1]]].copy()
        leg["expiry_r"] = rows[prefix + "net_r"].where(
            rows[prefix + "reason"].eq(0), 0.0
        )
        return leg.to_numpy(dtype=float)

    grid = vbt.IndicatorFactory(
        input_names=["monday", "poc"], param_names=["pct"], output_names=["blended"]
    ).from_apply_func(mix)
    out = grid.run(legs(""), legs("new_"), CFG["poc_pct"]).blended
    for pct in CFG["poc_pct"]:
        values = out.xs(pct, axis=1, level=0).to_numpy()
        yield pct, pd.DataFrame(values, index=rows.index, columns=FIELDS)


def match(values, rows):
    """Average draws within entry. Require complete funding on both legs and all draws."""
    actual = values.loc[rows.draw.eq(0)].copy()
    actual.index = rows.loc[actual.index, "ref"]
    actual["week"] = rows.loc[rows.draw.eq(0)].set_index("ref").week
    actual["split"] = rows.loc[rows.draw.eq(0)].set_index("ref").split
    eligible = rows.fund_r.notna() & rows.new_fund_r.notna()
    funded = (values.net_r - values.fund_r).where(eligible)
    actual["funded"] = funded[rows.draw.eq(0)].to_numpy()
    draws = values.assign(funded=funded).loc[rows.draw.ne(0)]
    group = draws.groupby(rows.ref)
    actual["control"] = group.net_r.mean()
    actual["control_stress"] = group.stress_r.mean()
    actual["control_funded"] = group.funded.mean().where(
        group.funded.count() == group.size()
    )
    return actual


def average(values):
    return values.mean() if len(values) else None


def describe(g, baseline):
    """Only the combined net outcome counts toward wins and the right tail."""
    r, b = g.net_r, baseline.net_r
    d = r - b
    control_delta = g.control - baseline.control
    wins, old = r.gt(0), b.gt(0)
    f = g.dropna(subset=["funded", "control_funded"])
    diff = g[["week"]].assign(
        delta=d,
        control_delta=control_delta,
        adjusted_delta=d - control_delta,
        win_delta=wins.astype(int) - old.astype(int),
        stress_delta=g.stress_r - baseline.stress_r,
    )
    return {
        "gross": g.gross_r.mean(),
        "fee": g.fee_r.mean(),
        "net": r.mean(),
        "total": r.sum(),
        "expiry_total": g.expiry_r.sum(),
        "control": g.control.mean(),
        "excess": (r - g.control).mean(),
        "stress": g.stress_r.mean(),
        "control_stress": g.control_stress.mean(),
        "funded_n": len(f),
        "funded": average(f.funded),
        "funded_control": average(f.control_funded),
        "wins": int(wins.sum()),
        "win": wins.mean(),
        "average_win": average(r[wins]),
        "average_loss": average(r[r.lt(0)]),
        "nonwin_to_win": int((wins & ~old).sum()),
        "win_to_nonwin": int((~wins & old).sum()),
        "at_least_2r": int(r.ge(2).sum()),
        "original_2r_total": r[b.ge(2)].sum(),
        "best": r.max(),
        "worst": r.min(),
        "sd": r.std(ddof=0),
        "worst_week_sum": r.groupby(g.week).sum().min(),
        "improved": int(d.gt(1e-9).sum()),
        "worse": int(d.lt(-1e-9).sum()),
        "added": d.clip(lower=0).sum(),
        "given_back": -d.clip(upper=0).sum(),
        "changes": bootstrap(diff, list(diff.columns[1:])),
    }


def compare(rows, prior):
    checks = parent.audit(rows)
    reference = paired(rows)
    if checks["all_ambiguous"] or not rows.side.eq(-1).all():
        raise ValueError("Unexpected path ambiguity or direction")
    ledger = rows[["ref", "trade_id", "draw", "week", "split"]].copy()
    arms = {}
    for pct, values in scenarios(rows):
        np.testing.assert_allclose(
            values.gross_r - values.fee_r, values.net_r, atol=1e-9
        )
        arms[pct] = match(values, rows)
        ledger[f"net_{pct}"] = values.net_r
        ledger[f"fee_{pct}"] = values.fee_r
        ledger[f"stress_{pct}"] = values.stress_r
        ledger[f"fund_{pct}"] = values.fund_r
    periods = {}
    for period, old in prior.items():
        real = reference if period == "FULL" else reference[reference.split == period]
        assert len(real) == old["orders"] and real.draws.sum() == old["draws"]
        g = {k: a.loc[real.index] for k, a in arms.items()}
        metrics = {k: describe(a, g[0]) for k, a in g.items()}
        for pct, key in [(0, "base"), (100, "poc")]:
            for field in [
                "gross",
                "net",
                "fee",
                "win",
                "control",
                "stress",
                "expiry_total",
            ]:
                np.testing.assert_allclose(
                    metrics[pct][field], old[key][field], atol=1e-9, rtol=0
                )
        periods[period] = {
            "orders": len(real),
            "weeks": real.week.nunique(),
            "symbols": real.symbol.nunique(),
            "matched": int(real.draws.gt(0).sum()),
            "draws": int(real.draws.sum()),
            "distance": real.distance.value_counts().to_dict(),
            "by_poc_pct": metrics,
        }
    return {"checks": checks, "periods": periods}, ledger


def main():
    import vectorbt as vbt

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=BASE / "results")
    out = parser.parse_args().output
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(out)
    assert CFG["source"] == parent.BASE.name
    assert all(CFG[k] == BOOT_CFG[k] for k in ["seed", "draws"])
    assert all(
        CFG[k] == parent.CFG[k] for k in ["start", "split", "end", "fees", "controls"]
    )
    receipt = SOURCE / "receipt.json"
    assert digest(receipt) == CFG["source_receipt_sha256"]
    source = json.loads(receipt.read_text())
    assert digest(parent.BASE / "config.json") == source["config_sha256"]
    for name, expected in source["sha256"].items():
        if digest(SOURCE / name) != expected:
            raise ValueError(name)
    previous = json.loads((SOURCE / "summary.json").read_text())["venues"]
    venues, ledgers = {}, {}
    for venue in CFG["end"]:
        rows = pd.read_csv(
            SOURCE / f"orders_{venue}.csv.gz", float_precision="round_trip"
        )
        venues[venue], ledgers[venue] = compare(rows, previous[venue]["periods"])
    support = {
        pct: all(
            v["periods"]["OOS"]["by_poc_pct"][pct]["changes"][k]["ci"][0] > 0
            for v in venues.values()
            for k in ["delta", "adjusted_delta"]
        )
        for pct in CFG["poc_pct"]
        if 0 < pct < 100
    }
    out.mkdir(parents=True, exist_ok=True)
    for venue, ledger in ledgers.items():
        ledger.to_csv(
            out / f"orders_{venue}.csv.gz",
            index=False,
            compression={"method": "gzip", "mtime": 0},
        )
    edges.dump(
        out / "summary.json",
        {
            "experiment_id": BASE.name,
            "venues": venues,
            "historical_support": support,
            "decision": "historical_follow_up"
            if any(support.values())
            else "inconclusive",
            "training_eligible": False,
            "production_eligible": False,
        },
    )
    edges.receipt(
        BASE,
        out,
        Path(__file__),
        {
            "vectorbt": vbt.__version__,
            "native_source_version": source["nautilus"],
            "parent_receipt_sha256": digest(receipt),
            "source_files": source["sha256"],
        },
    )


if __name__ == "__main__":
    main()
