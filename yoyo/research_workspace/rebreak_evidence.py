"""Eight predeclared single-feature diagnostics on existing R2 Nautilus fills.

Use the Dec 2 breakout anchors and the Dec 15 timing matches. Primary
membership is the previous complete-window supported cohort. All other R2
signals form a separate descriptive check with the very same definitions.
"""

from __future__ import annotations

import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace import radar_r2_support as parent
from yoyo.research_workspace import rebreak_exit as exits
from yoyo.research_workspace import rebreak_structure as structure
from yoyo.research_workspace.rebreak_strength import strength_features

H = parent.HOUR
M = parent.M5
BOX = parent.EXP.parent / "exp-m2-rebreak-box-um632-20261215-v1"
AUXILIARY = {
    "break_volume": ["baseline_mean", "break_mean"],
    "retest_volume": ["break_mean", "retest_open", "retest_qty"],
    "trigger_volume": ["box_mean", "trigger_qty"],
    "vs_btc": ["rs_return", "rs_btc"],
    "vs_market": ["rs_return", "rs_breadth", "rs_market"],
    "body": ["open", "high", "low", "close"],
    "close_location": ["high", "low", "close"],
    "displacement": ["running_high", "close", "break_atr"],
}


def verify_volume(t, qty, times5, volume5):
    """Each observed 1H total must equal the twelve corresponding 5m volumes."""
    starts = np.searchsorted(times5, t)
    ix = starts[:, None] + np.arange(12)
    if ix.max() >= len(times5) or not np.array_equal(
        times5[ix], t[:, None] + np.arange(12) * M
    ):
        raise ValueError("Incomplete 5m constituents")
    raw = volume5[ix]
    if (
        np.any(raw < 0)
        or not np.isfinite(raw).all()
        or not np.allclose(raw.sum(axis=1), qty, rtol=1e-10, atol=1e-12)
    ):
        raise ValueError("Hourly volume drift")


def candle_features(row, line, hourly, five):
    """Use finished hourly OHLCV through the R2 close and known resistance.

    The initial move spans two 4H bars. Its baseline is the preceding 24h.
    A strict retest may first occur on the trigger, in which case there is
    no separately observable retest volume. The trigger never sets its own
    running high or box average. Future OHLCV does not enter any feature.
    """
    times, o, h, low, c, v = hourly
    confirm = int(row.confirm_close_ms)
    initial = int(line.break_close_ms)
    if not (
        line.is_4h_break
        and line.known_ms <= initial - 8 * H
        and initial + row.hold_h_pre * H == confirm
        and 4 <= row.hold_h_pre <= 30
        and line.break_atr > 0
        and line.b_ms > line.a_ms
    ):
        raise ValueError("Resistance clock or geometry mismatch")
    a, b, i, j = np.searchsorted(
        times, [initial - 32 * H, initial - 8 * H, initial, confirm]
    )
    if not np.array_equal(times[b:j], np.arange(initial - 8 * H, confirm, H)):
        raise ValueError("Missing breakout or retest history")
    verify_volume(times[a:j], v[a:j], *five)
    k = j - 1
    atr = float(line.break_atr)
    level = line.b_price + (line.b_price - line.a_price) / (line.b_ms - line.a_ms) * (
        times[i:j] - line.b_ms
    )
    hits = np.flatnonzero(low[i:j] <= level + 0.50 * atr)
    running = h[b:k].max()
    minimum = ((low[i:j] - level) / atr).min()
    if not (
        len(hits)
        and (c[i:j] > level).all()
        and c[k] > running
        and np.isclose(minimum, row.min_dist_atr, rtol=0, atol=0.00005001)
    ):
        raise ValueError(f"R2 path mismatch {row.group_id}")
    r = i + int(hits[0])
    width = h[k] - low[k]
    baseline = (
        v[a:b].mean() if b - a == 24 and np.all(np.diff(times[a:b]) == H) else np.nan
    )
    burst = v[b:i].mean()
    box = v[i:k].mean()
    retest = v[r] if r < k else np.nan
    return {
        "break_ms": initial,
        "box_hours": k - i,
        "break_atr": atr,
        "open": o[k],
        "high": h[k],
        "low": low[k],
        "close": c[k],
        "running_high": running,
        "baseline_mean": baseline,
        "break_mean": burst,
        "box_mean": box,
        "retest_open": int(times[r]),
        "retest_qty": retest,
        "trigger_qty": v[k],
        "break_volume": burst / baseline if baseline > 0 else np.nan,
        "retest_volume": retest / burst if burst > 0 else np.nan,
        "trigger_volume": v[k] / box if box > 0 else np.nan,
        "body": (c[k] - o[k]) / width if width > 0 else np.nan,
        "close_location": (c[k] - low[k]) / width if width > 0 else np.nan,
        "displacement": (c[k] - running) / atr,
        "verified_hours": int(j - a),
    }


def population():
    """Audit actual control times and immutable ledgers, without inherited labels."""
    receipt = json.loads((BOX / "checks.json").read_text())
    for file, digest in receipt["parent_sha256"].items():
        if structure.digest(parent.EXP / file) != digest:
            raise ValueError("Parent ledger changed")
    if structure.digest(BOX / "features.csv") != receipt["sha256"]["features.csv"]:
        raise ValueError("Prior complete cohort changed")
    s, c = (
        pd.read_parquet(parent.EXP / f"{name}.parquet")
        for name in ("signals", "controls")
    )
    if not (
        s.scenario.eq(parent.SCEN).all()
        and s.btc_4h_green.all()
        and s.exit_arm.eq("tp3r_240h").all()
        and s.path_mode.eq("OHLC").all()
        and s.line_id.is_unique
        and s.group_id.is_unique
        and np.array_equal(
            s.split, np.where(s.confirm_close_ms < parent.CUT, "IS", "OOS")
        )
    ):
        raise ValueError("Signal population drift")
    link = c.merge(
        s[["group_id", "symbol", "entry_ms", "vol_bin"]],
        on="group_id",
        how="left",
        suffixes=("", "_s"),
        validate="m:1",
    )
    a, b = link.entry_ms, link.entry_ms_s
    if not (
        link.symbol.eq(link.symbol_s).all()
        and link.control_vol_bin.eq(link.vol_bin).all()
        and ((a < parent.CUT) == (b < parent.CUT)).all()
        and ((a // (6 * H)) % 4 == (b // (6 * H)) % 4).all()
        and (a - b).abs().between(12 * H, 720 * H).all()
    ):
        raise ValueError("Inconsistent timing draws")
    rows = pd.concat(
        [s.assign(role="signal"), c.assign(role="control")], ignore_index=True
    )
    if not (
        rows.trade_id.is_unique
        and rows.entry_ms.eq(rows.confirm_close_ms).all()
        and rows.side.eq(1).all()
    ):
        raise ValueError("Mismatched fill identity")
    return rows


def reconstruct(rows):
    shared = parent.SHARED
    manifest = pd.read_csv(shared / "universe_manifest.csv").set_index("symbol")
    lines = pd.read_parquet(shared / "v19_lines_all680.parquet")
    lines = lines[
        lines.line_id.isin(rows.loc[rows.role.eq("signal"), "line_id"])
    ].set_index("line_id")
    if not lines.index.is_unique:
        raise ValueError("Ambiguous resistance")
    records = []
    for symbol, g in rows.groupby("symbol"):
        m = manifest.loc[symbol]
        with np.load(shared / "data_1h" / f"{symbol}.npz") as z:
            ohlc = parent.original().lt.snap_ohlc_to_tick(
                *(z[key] for key in ("open", "high", "low", "close")),
                float(m.tick),
                int(m.dec),
            )
            hourly = (z["ts"], *ohlc, z["volume"])
        with np.load(shared / "data_5m" / f"{symbol}.npz") as z:
            five = (z["ts"], z["volume"])
        times5, times1 = five[0] + M, hourly[0] + H
        windows = {
            x.trade_id: exits.horizon_reason(x.entry_ms, times5, times1)
            for x in g.itertuples()
        }
        for s in g[g.role.eq("signal")].itertuples():
            x = candle_features(s, lines.loc[s.line_id], hourly, five)
            members = g[g.group_id.eq(s.group_id)]
            omitted = {windows[key] for key in members.trade_id} - {"complete"}
            if len(members) < 2:
                omitted.add("unmatched")
            records.append(
                {
                    "group_id": s.group_id,
                    "symbol": symbol,
                    "confirm_close_ms": s.confirm_close_ms,
                    "split": s.split,
                    "has_support": bool(s.has_support),
                    "excluded": ",".join(sorted(omitted)),
                    **x,
                }
            )
    f = pd.DataFrame(records)
    prior = (
        pd.read_csv(BOX / "features.csv", keep_default_na=False)
        .set_index("group_id")
        .sort_index()
    )
    current = f[f.has_support].set_index("group_id").sort_index()
    if not (
        prior.index.equals(current.index)
        and np.allclose(prior.break_atr, current.break_atr, rtol=1e-10, atol=0)
        and all(
            prior[key].eq(current[key]).all()
            for key in ("excluded", "confirm_close_ms", "break_ms", "box_hours")
        )
    ):
        raise ValueError("Supported cohort does not reproduce the prior study")
    rs = strength_features(f[["group_id", "symbol", "confirm_close_ms"]], shared)
    if set(rs.group_id) != set(f.group_id):
        raise ValueError("Relative strength clock mismatch")
    return f.merge(rs, on="group_id", validate="1:1")


def classify(f, cfg):
    """Fix the cut before joining returns. Missing values are never references."""
    var = cfg["variable"]
    fields = [
        "group_id",
        "symbol",
        "confirm_close_ms",
        "split",
        "has_support",
        "excluded",
        "break_ms",
        "box_hours",
        var,
        *AUXILIARY[var],
    ]
    x = f[fields].copy()
    valid = np.isfinite(x[var])
    early = x.has_support & x.split.eq("IS") & x.excluded.eq("") & valid
    cut = cfg["cut"] if cfg["cut"] is not None else float(x.loc[early, var].median())
    if not np.isfinite(cut):
        raise ValueError("Undefined early cut")
    x["unavailable"] = np.where(valid, "", "missing_input_or_denominator")
    if var == "retest_volume":
        x.loc[x.retest_open.eq(x.confirm_close_ms - H), "unavailable"] = (
            "first_retest_on_trigger"
        )
    if var == "vs_btc":
        x.loc[x.symbol.eq("BTCUSDT"), "unavailable"] = "self_benchmark"
    test = x[var].lt(cut) if cfg["operator"] == "<" else x[var].gt(cut)
    x["arm"] = test.astype("boolean").where(valid)
    return x, cut


def aggregate(q, cfg):
    """Pair within signal before computing group means and week intervals."""
    result = structure.contrasts(q, cfg)
    for flag, prefix in [(True, "test"), (False, "reference")]:
        g = q[q.arm.eq(flag)]
        for field, value in {
            "n": len(g),
            "controls": g.n_controls.sum(),
            "weeks": g.week.nunique(),
            "symbols": g.symbol.nunique(),
            "gross": g.gross_r.mean(),
            "net": g.signal_r.mean(),
            "control_gross": g.control_gross.mean(),
            "control": g.control_r.mean(),
            "excess": g.excess_r.mean(),
            "win": g.signal_r.gt(0).mean(),
            "worst": g.signal_r.min(),
            "expiry_n": g.reason.eq(0).sum(),
            "expiry_total": g.loc[g.reason.eq(0), "signal_r"].sum(),
            "net_without_best": g.signal_r.sort_values().iloc[:-1].mean(),
            "best_week_total": g.groupby("week").signal_r.sum().max(),
            "best_symbol_total": g.groupby("symbol").signal_r.sum().max(),
        }.items():
            result[prefix + "_" + field] = value
    return result


def summarize(x, p, cfg):
    valid = x[x.excluded.eq("") & x.arm.notna()].copy()
    valid["arm"] = valid.arm.astype(bool)
    keys = ["group_id", "symbol", "confirm_close_ms", "split", "has_support"]
    g = p.merge(valid[keys + ["arm"]], on=keys, validate="m:1")
    if set(g.loc[~g.funding & g.slip_bp.eq(0), "group_id"]) != set(valid.group_id):
        raise ValueError("Feature assignment differs from frozen ledger")
    costs = {
        (0, False): "fee",
        (10, False): "slip10",
        (0, True): "funding",
        (10, True): "slip10_funding",
    }
    samples = {
        name: g[g.slip_bp.eq(bp) & g.funding.eq(fund)]
        for (bp, fund), name in costs.items()
    }
    samples["fee_on_funded"] = samples["fee"][
        samples["fee"].group_id.isin(samples["funding"].group_id)
    ]
    data = []
    for name, part in samples.items():
        for supported, cohort in [(True, "supported"), (False, "other")]:
            a = part[part.has_support.eq(supported)]
            for split in ("IS", "OOS", "FULL"):
                q = a if split == "FULL" else a[a.split.eq(split)]
                data.append(
                    {
                        "cohort": cohort,
                        "split": split,
                        "cost": name,
                        **aggregate(q, cfg),
                    }
                )
    return pd.DataFrame(data)


def run():
    cfgs = {}
    for var in AUXILIARY:
        folder = (
            parent.EXP.parent / f"exp-m2-r2-{var.replace('_', '-')}-um632-20261215-v1"
        )
        cfg = json.loads((folder / "config.json").read_text())
        if (
            cfg["id"] != folder.name
            or cfg["variable"] != var
            or cfg["parent"] != parent.EXP.name
            or cfg["comparisons"] != len(AUXILIARY)
        ):
            raise ValueError("Experiment definition drift")
        cfgs[folder] = cfg
    rows = population()
    f = reconstruct(rows)
    arms = {folder: classify(f, cfg) for folder, cfg in cfgs.items()}
    p = structure.paired(rows, f)
    print(
        "Verified",
        len(f),
        "signals and",
        p.group_id.nunique(),
        "eligible pairs",
        flush=True,
    )
    for folder, cfg in cfgs.items():
        x, cut = arms[folder]
        results = summarize(x, p, cfg)
        x.to_parquet(folder / "features.parquet", index=False)
        results.to_csv(folder / "statistics.csv", index=False)
        checks = {
            "id": cfg["id"],
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "shared": str(parent.SHARED.relative_to(parent.ROOT)),
            "parent_checks": structure.digest(BOX / "checks.json"),
            "builder_sha256": {
                path.name: structure.digest(path)
                for path in (
                    Path(__file__),
                    Path(__file__).with_name("rebreak_strength.py"),
                    Path(structure.__file__),
                )
            },
            "candidates": len(x),
            "distinct_groups": x.group_id.nunique(),
            "hours_reconciled_including_overlaps": int(f.verified_hours.sum()),
            "window_exclusions": x.loc[x.excluded.ne(""), "excluded"]
            .value_counts()
            .to_dict(),
            "feature_exclusions_after_window": x.loc[
                x.excluded.eq("") & x.arm.isna(), "unavailable"
            ]
            .value_counts()
            .to_dict(),
            "time_range_ms": [
                int(x.confirm_close_ms.min()),
                int(x.confirm_close_ms.max()),
            ],
            "supported_cohort_verified": True,
            "cut": cut,
            "portfolio_orders": 0,
            "training_eligible": False,
            "production_eligible": False,
            "sha256": {
                name: structure.digest(folder / name)
                for name in ("config.json", "features.parquet", "statistics.csv")
            },
        }
        (folder / "checks.json").write_text(
            json.dumps(checks, indent=2, allow_nan=False) + "\n"
        )
        print(
            cfg["variable"],
            "cut",
            cut,
            "missing",
            checks["feature_exclusions_after_window"],
            flush=True,
        )


if __name__ == "__main__":
    run()
