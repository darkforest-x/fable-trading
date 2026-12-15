"""Final sweep location and MSB displacement on the frozen native V3 ledger.

The existing M1-D rejection study supplies signed sweep labels at the MSB
clock. Replicate the prior one-ATR body definition on this different, rearmed
36h population. Never resample orders, change Deep timing or combine screens.
"""

from __future__ import annotations

import json
import platform
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace import m1d_displacement as displacement
from yoyo.research_workspace import radar_reclaim as prior
from yoyo.research_workspace.rebreak_structure import contrasts, digest

H, STEP = prior.source.H, prior.source.STEP
KEYS = prior.frozen.KEYS
FOLDERS = [
    prior.SPEED.parent / f"exp-m1d-{slug}-okx26-um632-20261215-v1"
    for slug in ("sweep-rail", "confirm-atr")
]


def hourly(t, prices):
    """Aggregate only twelve contiguous 5m OHLC bars on each UTC hour."""
    if (np.diff(t) <= 0).any() or (t % STEP).any():
        raise ValueError("Invalid 5m clock")
    opens = np.flatnonzero(t % H == 0)
    opens = opens[opens + 11 < len(t)]
    opens = opens[t[opens + 11] - t[opens] == 11 * STEP]
    o, h, l, c = prices
    ix = opens[:, None] + np.arange(12)
    return t[opens], (o[opens], h[ix].max(axis=1), l[ix].min(axis=1), c[opens + 11])


def atr_scores(job):
    """Confirm-hour signed body in ticks divided by prior segmented 1H ATR14."""
    venue, symbol, g, meta = job
    t, prices = prior.source.load_data(
        venue, symbol, prior.source.ms(prior.source.CFG["end"][venue])
    )
    if (len(t), t[0], t[-1], (np.diff(t) != STEP).sum()) != (
        meta.bars,
        meta.first,
        meta.last,
        meta.gaps,
    ):
        raise ValueError(f"Input drift {symbol}")
    end = int(np.searchsorted(t, g.confirm_ms.max()))
    ts, ohlc = hourly(t[:end], tuple(x[:end] for x in prices))
    lib = displacement.library()
    snapped = lib.snap_ohlc_to_tick(*ohlc, meta.tick, int(meta.decimals))
    ticks = tuple(np.rint(x / meta.tick) for x in snapped)
    body, atr, score = displacement.feature_at_close(
        ts, ticks, g.confirm_ms.to_numpy(), lib.compute_segmented_pine_atr
    )
    # Reconcile the unrounded signal clock against the prior Monday-range label.
    pos = np.searchsorted(ts, g.confirm_ms.to_numpy() - H)
    o, c = (np.rint(ohlc[j][pos] * prior.S) for j in (0, 3))
    span = np.rint(g.mon_high.to_numpy() * prior.S) - np.rint(
        g.mon_low.to_numpy() * prior.S
    )
    if not np.array_equal(np.rint(100 * (o - c) / span), g.msb_body_pct):
        raise ValueError(f"MSB hour mismatch {symbol}")
    return pd.DataFrame(
        {"body_ticks": body, "prior_atr_ticks": atr, "score": score}, index=g.index
    )


def load(venue):
    receipt = json.loads((prior.SPEED / "results/receipt.json").read_text())
    path = prior.SPEED / f"results/waves_{venue}.csv.gz"
    if digest(path) != receipt["sha256"][str(path.relative_to(prior.SPEED))]:
        raise ValueError("Changed sweep labels")
    w = pd.read_csv(path)
    waves, p, coverage = prior.frozen.inputs(venue)
    if not (
        len(w) == len(waves)
        and w.merge(waves, on=KEYS + ["status"], validate="1:1").shape[0] == len(w)
    ):
        raise ValueError("Wave membership changed")
    jobs = [(venue, symbol, g, coverage[symbol]) for symbol, g in w.groupby("symbol")]
    with ThreadPoolExecutor(max_workers=3) as pool:
        scores = pd.concat(pool.map(atr_scores, jobs)).sort_index()
    if not scores.index.equals(w.index):
        raise ValueError("Missing MSB score")
    return w.join(scores), p


def classify(w, var):
    """Membership is frozen before Deep. Never use rounded sweep percentages."""
    if var == "rail":
        return w.group.isin(["extension", "equal"]).astype("boolean")
    if var == "atr":
        return w.score.ge(1).astype("boolean").where(np.isfinite(w.score))
    raise ValueError("Unknown feature")


def summary(w, p, cfg, venue):
    f = w[KEYS + ["status"]].assign(arm=classify(w, cfg["variable"]))
    entries = f[f.status.eq("fill")].merge(
        p, on=KEYS, how="outer", validate="1:1", indicator=True
    )
    if not entries._merge.eq("both").all():
        raise ValueError("Unlinked entry")
    out = []
    for split in ("IS", "OOS", "FULL"):
        waves = f if split == "FULL" else f[f.split.eq(split)]
        real = entries if split == "FULL" else entries[entries.split.eq(split)]
        valid = real[real.control.notna() & real.arm.notna()].copy()
        valid["arm"] = valid.arm.astype(bool)
        covered = valid.dropna(subset=["funded", "control_funded"])
        for cost, group, r, c in [
            ("fee", valid, "net_r", "control"),
            ("slip10", valid, "stress_r", "control_stress"),
            ("fee_on_funded", covered, "net_r", "control"),
            ("funding", covered, "funded", "control_funded"),
        ]:
            if group.empty:
                continue
            q = group.assign(signal_r=group[r], excess_r=group[r] - group[c])
            if q.excess_r.isna().any():
                raise ValueError("Incomplete paired outcomes")
            row = {
                "venue": venue,
                "split": split,
                "cost": cost,
                "waves": len(waves),
                "unscored_waves": int(waves.arm.isna().sum()),
                "orders": len(real),
                "unscored_orders": int(real.arm.isna().sum()),
                "unmatched": int(real.control.isna().sum()),
                **contrasts(q, cfg),
            }
            for arm, prefix in [(True, "test"), (False, "reference")]:
                x = q[q.arm.eq(arm)]
                candidates = waves[waves.arm.eq(arm)]
                fields = {
                    "waves": len(candidates),
                    "filled": int(candidates.status.eq("fill").sum()),
                    "n": len(x),
                    "weeks": x.week.nunique(),
                    "symbols": x.symbol.nunique(),
                    "symbol_weeks": len(x.drop_duplicates(["symbol", "week"])),
                    "controls": x.draws.sum(),
                    "gross": x.gross_r.mean(),
                    "net": x.signal_r.mean(),
                    "control": x[c].mean(),
                    "excess": x.excess_r.mean(),
                    "win": x.signal_r.gt(0).mean(),
                    "worst": x.signal_r.min(),
                    "expiry_n": x.reason.eq(0).sum(),
                    "expiry_total": x.loc[x.reason.eq(0), "signal_r"].sum(),
                    "best_week": x.groupby("week").signal_r.sum().max(),
                    "without_best": x.signal_r.sort_values().iloc[:-1].mean(),
                }
                row.update(
                    {f"{prefix}_{field}": value for field, value in fields.items()}
                )
            out.append(row)
    return pd.DataFrame(out)


def run():
    configs = [prior.read(folder) for folder in FOLDERS]
    original = prior.read(prior.SPEED)
    if any(
        cfg["parent"] != prior.SPEED.name
        or any(cfg[k] != original[k] for k in ("start", "split", "end"))
        for cfg in configs
    ):
        raise ValueError("Unexpected source or split")
    results = {cfg["variable"]: [] for cfg in configs}
    for venue in original["end"]:
        waves, pairs = load(venue)
        for cfg in configs:
            results[cfg["variable"]].append(summary(waves, pairs, cfg, venue))
        folder = FOLDERS[1]
        waves[KEYS + ["body_ticks", "prior_atr_ticks", "score"]].to_parquet(
            folder / f"{venue}.parquet", index=False
        )
        print(venue, len(waves), len(pairs), waves.score.isna().sum(), flush=True)
    for folder, cfg in zip(FOLDERS, configs):
        pd.concat(results[cfg["variable"]]).to_csv(
            folder / "statistics.csv", index=False
        )
        files = ["config.json", "statistics.csv"]
        if cfg["variable"] == "atr":
            files.extend(f"{venue}.parquet" for venue in original["end"])
        checks = {
            "id": cfg["id"],
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "builder_sha256": digest(Path(__file__)),
            "parent_receipt": digest(prior.SPEED / "results/receipt.json"),
            "sha256": {name: digest(folder / name) for name in files},
            "portfolio_orders": 0,
            "training_eligible": False,
            "production_eligible": False,
        }
        (folder / "checks.json").write_text(json.dumps(checks, indent=2) + "\n")


if __name__ == "__main__":
    run()
