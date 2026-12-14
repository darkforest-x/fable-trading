"""One exit change on frozen M1-D shorts and their original timing controls.

Reads the closed-MSB labels and the native parent ledger. Only the new take
profit is executed. No outcome, including the old exit, selects an entry.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation.btc_weekly_tpo_magnet import digest
from yoyo.research_workspace import m1_touch as parent
from yoyo.research_workspace.m1_touch_stats import paired

ROOT = Path("experiments/active")
BASE = ROOT / "exp-m1d-extend-npoc-okx26-um632-20261215-v1"
CFG = json.loads((BASE / "config.json").read_text())
LABELS = ROOT / CFG["labels"] / "results"
FIELDS = [
    "exit_ms",
    "exit_price",
    "reason",
    "ambiguous",
    "gross_r",
    "fee_r",
    "net_r",
    "stress_r",
    "fund_r",
]


def enroll(events, orders):
    """Membership is frozen at MSB. Only the native fill criterion is later."""
    selected = events[
        events.status.eq("fill") & ~events.review & events.state.eq("below")
    ].copy()
    selected["ref"] = selected.symbol + "/" + selected.confirm_ms.astype(str) + "/-1"
    real = orders[orders.draw.eq(0)].set_index("ref", verify_integrity=True)
    selected = selected.set_index("ref", verify_integrity=True)
    actual = real.loc[selected.index]
    for name in ["week", "split", "symbol", "entry_ms"]:
        if not selected[name].eq(actual[name]).all():
            raise ValueError(f"Parent mismatch: {name}")
    if not (
        (selected.confirm_ms < actual.entry_ms)
        & (selected.poc > 0)
        & (selected.poc < actual.target)
        & (actual.target < actual.entry)
        & (actual.entry < actual.stop)
    ).all():
        raise ValueError("Unexpected clock or geometry")
    selected["ref_entry"] = actual.entry
    selected["ref_stop"] = actual.stop
    rows = orders.join(
        selected[["confirm_ms", "poc", "ref_entry", "ref_stop"]],
        on="ref",
        how="inner",
        validate="m:1",
    )
    if not (rows.kind.eq("M1-D") & rows.side.eq(-1)).all():
        raise ValueError("Not a native M1-D short")
    return rows


def load(venue):
    receipt = json.loads((LABELS / "receipt.json").read_text())
    manifest = parent.OUT / "provenance.json"
    if (
        digest(manifest) != receipt["parent_provenance_sha256"]
        or CFG["ledger"] != parent.OUT.name
        or any(CFG[k] != parent.CFG[k] for k in ("start", "split", "end"))
    ):
        raise ValueError("Parent identity drift")
    prov = json.loads(manifest.read_text())
    label = LABELS / f"events_{venue}.csv.gz"
    ledger = parent.OUT / f"fills_{venue}.parquet"
    cov = parent.OUT / f"coverage_{venue}.csv"
    if digest(label) != receipt["sha256"][label.name] or any(
        digest(f) != prov["results"][f.name]["sha256"] for f in [ledger, cov]
    ):
        raise ValueError("Input drift")
    for path in (
        parent.V / "run_v2_refinement.py",
        parent.V / "config.json",
        parent.D / "lib_trendline.py",
        parent.D / "funding_coverage.json",
    ):
        if digest(path) != prov["inputs"][str(path.relative_to(Path.cwd()))]["sha256"]:
            raise ValueError(path)
    df = enroll(
        pd.read_csv(label, float_precision="round_trip"), pd.read_parquet(ledger)
    )
    if len(df[df.draw.eq(0)]) != CFG["counts"][venue]:
        raise ValueError("Cohort drift")
    return df, pd.read_csv(cov).set_index("symbol")


def execute(job):
    """Use original 5m OHLC and native adapter. Index only the exact parent clocks."""
    from yoyo.research_workspace.run_m1d_body import lt, v2

    venue, symbol, rows, cov, months = job
    t, raw = parent.load_data(venue, symbol, parent.ms(CFG["end"][venue]))
    cm = t + parent.STEP
    blk = np.r_[0, np.cumsum(np.diff(t) != parent.STEP)]
    if (len(t), t[0], t[-1], blk[-1]) != (
        cov["bars"],
        cov["first"],
        cov["last"],
        cov["gaps"],
    ):
        raise ValueError((symbol, "clock drift"))
    tick, dec = cov["tick"], int(cov["decimals"])
    prices = lt.snap_ohlc_to_tick(*raw, tick, dec)
    native = []
    for r in rows.itertuples():
        i, j = cm.searchsorted([r.entry_ms, r.end_ms])
        if not (
            i < j < len(cm)
            and cm[i] == r.entry_ms
            and cm[j] == r.end_ms
            and blk[i] == blk[j]
            and prices[3][i] == r.entry
        ):
            raise ValueError((r.trade_id, "entry drift"))
        tp = r.poc
        if r.draw:
            stop, tp = parent.bracket(
                -1, r.ref_entry, r.entry, r.ref_stop, tp, tick, dec, lt.align_tick
            )
            if stop != r.stop:
                raise ValueError("Rescaled stop drift")
        if not (0 < tp <= r.target < r.entry < r.stop):
            raise ValueError(r.trade_id)
        native.append(
            {
                "trade_id": r.trade_id,
                "entry_i": i,
                "end_i": j,
                "block": blk[i],
                "side": -1,
                "entry": r.entry,
                "stop": r.stop,
                "target_price": tp,
                "risk": r.stop - r.entry,
            }
        )
    legs = pd.DataFrame(native)
    fills = v2._run_nautilus_market_legs(
        cm, *prices, blk, legs, v2.STATIC_POLICY_OHLC, tick
    )
    if len(fills) != len(rows) or set(fills.trade_id) != set(rows.trade_id):
        raise ValueError((symbol, "incomplete native fills"))
    path = parent.D / "funding_index" / (symbol + ".npz")
    ft = fr = np.array([])
    if venue == "um632" and path.exists():
        with np.load(path) as data:
            ft, fr = data["times"], data["rates"]
    result = []
    for f in fills.itertuples():
        units = f.entry / f.risk
        cov_ok, cost, _ = lt.compute_trade_real_funding_bp(
            int(f.entry_ms), int(f.exit_ms), -1, ft, fr, set(months)
        )
        result.append(
            {
                "trade_id": f.trade_id,
                "new_entry_ms": f.entry_ms,
                "new_target": f.target_price,
                **{"new_" + k: getattr(f, k) for k in FIELDS[:-2]},
                "new_stress_r": f.net_r - 0.001 * units * (1 + int(f.reason != 4)),
                "new_fund_r": cost * units / 10000 if cov_ok else np.nan,
            }
        )
    return pd.DataFrame(result)


def verify(df):
    """Cash-flow and invariance checks on native fills, without reconstructing exits."""
    assert df.entry_ms.eq(df.new_entry_ms).all()
    assert df.new_exit_ms.between(df.exit_ms, df.end_ms).all()
    assert df.loc[df.draw.eq(0), "new_target"].eq(df.loc[df.draw.eq(0), "poc"]).all()
    unchanged = df.reason.ne(4) | df.target.eq(df.new_target)
    for name in ["reason", "exit_ms", "exit_price", "net_r"]:
        np.testing.assert_allclose(
            df.loc[unchanged, name], df.loc[unchanged, "new_" + name], rtol=0, atol=1e-9
        )
    checks = {}
    for tag in ["", "new_"]:
        reason = df[tag + "reason"]
        assert set(reason) <= {0, 1, 4}
        price = df[tag + "exit_price"]
        risk = df.stop - df.entry
        gross = (df.entry - price) / risk
        fee = (
            0.0005 * df.entry + np.where(reason.eq(4), 0.0002, 0.0005) * price
        ) / risk
        np.testing.assert_allclose(gross, df[tag + "gross_r"], atol=1e-7, rtol=0)
        np.testing.assert_allclose(fee, df[tag + "fee_r"], atol=1e-6, rtol=0)
        np.testing.assert_allclose(gross - fee, df[tag + "net_r"], atol=1e-6, rtol=0)
        assert (
            df.loc[reason.eq(0), tag + "exit_ms"]
            .eq(df.loc[reason.eq(0), "end_ms"])
            .all()
        )
        # All shorts use OHLC. An ambiguous non-stop would need separate review.
        assert reason[df[tag + "ambiguous"].astype(bool)].eq(1).all()
        checks[tag + "max_fee_error"] = float((fee - df[tag + "fee_r"]).abs().max())
    return checks


def bootstrap(g, fields):
    """Cluster joint changes by real NY signal week; missing controls stay missing."""
    table = g.groupby("week")[fields].agg(["sum", "count"])
    n = len(table)
    weights = np.random.default_rng(CFG["seed"]).multinomial(
        n, np.full(n, 1 / n), size=CFG["draws"]
    )
    summary = {}
    for col in fields:
        values = table[col].to_numpy()
        total, count = np.einsum("ij,jk->ik", weights, values, optimize=False).T
        valid = count > 0
        if not valid.any():
            summary[col] = None
            continue
        low, high = np.percentile(total[valid] / count[valid], [2.5, 97.5])
        means = values.sum(0) - values
        loo = means[means[:, 1] > 0]
        sensitivity = loo[:, 0] / loo[:, 1] if len(loo) else []
        summary[col] = {
            "mean": g[col].mean(),
            "ci": [low, high],
            "valid": int(valid.sum()),
            "leave_week_out": [min(sensitivity), max(sensitivity)]
            if len(loo)
            else None,
        }
    return summary


def arm(real, tag):
    r = real[tag + "net_r"]
    reason = real[tag + "reason"]
    ctrl = real[tag + "control"]
    m = ctrl.notna()
    return {
        "gross": real[tag + "gross_r"].mean(),
        "net": r.mean(),
        "median": r.median(),
        "win": r.gt(0).mean(),
        "total": r.sum(),
        "fee": real[tag + "fee_r"].mean(),
        "worst": r.min(),
        "best": r.max(),
        "worst_week_sum": r.groupby(real.week).sum().min(),
        "stop": int(reason.eq(1).sum()),
        "tp": int(reason.eq(4).sum()),
        "expiry": int(reason.eq(0).sum()),
        "expiry_total": r[reason.eq(0)].sum(),
        "ambiguous": int(real[tag + "ambiguous"].sum()),
        "hold_hours": (real[tag + "exit_ms"] - real.entry_ms).mean() / 3600000,
        "stress": real[tag + "stress_r"].mean(),
        "matched_net": r[m].mean(),
        "control": ctrl.mean(),
        "excess": (r - ctrl).mean(),
    }


def decompose(g):
    passed = g[g.reason.eq(4)]
    change = passed.delta
    return {
        "old_tp": len(passed),
        "new_tp": int(passed.new_reason.eq(4).sum()),
        "stopped": int(passed.new_reason.eq(1).sum()),
        "expired": int(passed.new_reason.eq(0).sum()),
        "net_losses": int(passed.new_net_r.lt(0).sum()),
        "improved": int(change.gt(1e-9).sum()),
        "worse": int(change.lt(-1e-9).sum()),
        "added_r": change.clip(lower=0).sum(),
        "given_back_r": -change.clip(upper=0).sum(),
        "total_delta": g.delta.sum(),
        "no_old_tp_changed": int(g.loc[g.reason.ne(4), "delta"].abs().gt(1e-9).sum()),
    }


def summarize(df):
    old = paired(df)
    new = paired(
        df.drop(columns=FIELDS).rename(columns={"new_" + k: k for k in FIELDS})
    )
    for k in FIELDS + [
        "control",
        "excess",
        "funded",
        "control_stress",
        "control_funded",
    ]:
        old["new_" + k] = new[k]
    old["delta"] = old.new_net_r - old.net_r
    old["control_delta"] = old.new_control - old.control
    old["adjusted_delta"] = old.delta - old.control_delta
    old["stress_delta"] = old.new_stress_r - old.stress_r
    results = {}
    for period in ["IS", "OOS", "FULL"]:
        g = old if period == "FULL" else old[old.split.eq(period)]
        f = g.dropna(
            subset=["funded", "new_funded", "control_funded", "new_control_funded"]
        )
        results[period] = {
            "orders": len(g),
            "weeks": g.week.nunique(),
            "symbols": g.symbol.nunique(),
            "matched": int(g.control.notna().sum()),
            "draws": int(g.draws.sum()),
            "base": arm(g, ""),
            "extended": arm(g, "new_"),
            "transition": decompose(g),
            "changes": bootstrap(
                g, ["delta", "control_delta", "adjusted_delta", "stress_delta"]
            ),
            "funding": {
                "n": len(f),
                "base": f.funded.mean() if len(f) else None,
                "extended": f.new_funded.mean() if len(f) else None,
                "base_control": f.control_funded.mean() if len(f) else None,
                "extended_control": f.new_control_funded.mean() if len(f) else None,
            },
        }
    return results


def main():
    import nautilus_trader

    from yoyo.research_workspace.run_m1d_body import v2

    assert nautilus_trader.__version__ == "1.231.0" and (
        v2.TAKER_FEE,
        v2.MAKER_FEE,
    ) == (0.0005, 0.0002)
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=BASE / "results")
    out = parser.parse_args().output
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(out)
    out.mkdir(parents=True, exist_ok=True)
    summary = {
        "experiment_id": CFG["experiment_id"],
        "venues": {},
        "training_eligible": False,
        "production_eligible": False,
    }
    for venue in CFG["end"]:
        df, cov = load(venue)
        months = (
            json.loads((parent.D / "funding_coverage.json").read_text())
            if venue == "um632"
            else {}
        )
        jobs = [
            (venue, s, g, cov.loc[s].to_dict(), months.get(s, []))
            for s, g in df.groupby("symbol")
        ]
        print(venue, len(jobs), "symbols", len(df), "new orders", flush=True)
        with ProcessPoolExecutor(max_workers=3) as pool:
            outputs = list(pool.map(execute, jobs))
        results = df.merge(
            pd.concat(outputs), on="trade_id", validate="1:1", how="left"
        )
        checks = verify(results)
        summary["venues"][venue] = {"audit": checks, "periods": summarize(results)}
        results.to_csv(
            out / f"orders_{venue}.csv.gz",
            index=False,
            compression={"method": "gzip", "mtime": 0},
        )
        print(venue, summary["venues"][venue]["periods"]["OOS"]["changes"], flush=True)
    changes = [v["periods"]["OOS"]["changes"] for v in summary["venues"].values()]
    verdict = "inconclusive"
    if all(c[k]["ci"][0] > 0 for c in changes for k in ["delta", "adjusted_delta"]):
        verdict = "promising_historical_only"
    elif all(c["delta"]["ci"][1] < 0 for c in changes):
        verdict = "rejected"
    summary["decision"] = verdict
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False, default=lambda x: x.item())
        + "\n"
    )
    receipt = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generator_commit": subprocess.check_output(
            ["git", "log", "-1", "--format=%H", "--", __file__], text=True
        ).strip(),
        "config_sha256": digest(BASE / "config.json"),
        "builder_sha256": digest(Path(__file__)),
        "labels_receipt_sha256": digest(LABELS / "receipt.json"),
        "parent_sha256": digest(parent.OUT / "provenance.json"),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "nautilus": nautilus_trader.__version__,
        "sha256": {f.name: digest(f) for f in sorted(out.iterdir())},
    }
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main()
