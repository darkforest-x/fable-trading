"""Audit native M1-D sweep behavior and an independent blind Deep review.

The frozen m1_touch ledger is the only source of orders and timing controls.
No generated outcome or final trade field is exposed to the reviewer.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_weekly_npoc as frozen
from yoyo.evaluation.btc_weekly_tpo_magnet import digest
from yoyo.research_workspace import m1_touch as source
from yoyo.research_workspace.m1_touch_stats import metrics
from yoyo.research_workspace.m1d_ote import streak

BASE = Path("experiments/active")
SPEED = BASE / "exp-m1d-reclaim-speed-okx26-um632-20261215-v1"
AI = BASE / "exp-ai-blind-deep-okx26-20261215-v1"
S = frozen.SCALE
MASK = [
    "width_bp",
    "peak_pct",
    "prior",
    "sweep_close_pct",
    "msb_h",
    "msb_close_pct",
    "msb_body_pct",
    "wait_q",
    "deep_body_pct",
    "room_x10",
]


def read(folder):
    return json.loads((folder / "config.json").read_text())


def write(path, obj):
    with path.open("x") as f:
        json.dump(obj, f, indent=2, allow_nan=False, default=lambda x: x.item())
        f.write("\n")


def classify(bars, sw):
    """Complete NY Monday through MSB 5m OHLC. sw is the sweep-hour open index."""
    if sw < 288 or sw % 12 or len(bars) % 12 or sw + 12 > len(bars):
        raise ValueError("Bad hourly prefix")
    high, low = int(bars[:288, 1].max()), int(bars[:288, 2].min())
    span = high - low
    peak, close = int(bars[sw : sw + 12, 1].max()), int(bars[sw + 11, 3])
    if span <= 0 or peak <= high:
        raise ValueError("Invalid sweep")
    above = bars[299:sw:12, 3] > high
    prior = len(above) - int(np.flatnonzero(np.r_[True, ~above])[-1])
    upper = 1000 * (peak - high) - 618 * span
    new_high = prior > 0 and int(bars[sw - 12 * prior : sw, 1].max()) < peak
    if upper >= 0:
        group = "extension" if upper else "equal"
    elif prior >= 2 and new_high:
        group = "accepted"
    elif prior == 0 and close < high:
        group = "fast"
    elif prior == 0 and close >= high:
        group = "not_immediate"
    elif prior == 1:
        group = "one_prior"
    else:
        group = "no_new_high"
    below = np.flatnonzero(bars[sw + 11 :: 12, 3] < high)
    return {
        "group": group,
        "prior": prior,
        "prior_longest": streak(above),
        "old_review": streak(above) >= 2 and upper <= 0,
        "reclaim_delay_h": int(below[0]) if len(below) else -1,
        "new_high": bool(new_high),
        "mon_high": high / S,
        "mon_low": low / S,
        "sweep_high": peak / S,
        "width_bp": round(10000 * span / high),
        "peak_pct": round(100 * (peak - high) / span),
        "sweep_close_pct": round(100 * (close - high) / span),
        "msb_h": (len(bars) - sw) // 12,
        "msb_close_pct": round(100 * (int(bars[-1, 3]) - high) / span),
        "msb_body_pct": round(100 * int(bars[-12, 0] - bars[-1, 3]) / span),
    }


def at_deep(bars, elapsed, entry, stop, target, span):
    """The final closed 15m OHLC and visible bracket only, after MSB."""
    if elapsed <= 0 or elapsed % 3 or len(bars) != 3 or not stop > entry > target:
        raise ValueError("Invalid Deep clock or bracket")
    return {
        "wait_q": elapsed // 3,
        "deep_body_pct": round(100 * int(bars[0, 0] - bars[-1, 3]) / span),
        "room_x10": round(10 * (entry - target) / (stop - entry)),
    }


def same_entry(raw_close, signal_close, entry, tick):
    """Match raw detector close and the parent's separately tick-aligned execution."""
    return np.isclose(raw_close, signal_close, rtol=1e-12, atol=1e-13) and (
        abs(entry - signal_close) <= tick * 0.501
    )


def label(job):
    venue, symbol, w, cov = job
    t, raw = source.load_data(venue, symbol, source.ms(source.CFG["end"][venue]))
    if (len(t), t[0], t[-1], (np.diff(t) != source.STEP).sum()) != (
        cov.bars,
        cov.first,
        cov.last,
        cov.gaps,
    ) or (np.diff(t) <= 0).any():
        raise ValueError((symbol, "clock drift"))
    records = []
    for event in w.itertuples():
        start = frozen.bounds(event.week)[1]
        a, b, k = t.searchsorted([start, event.sweep_ms, event.confirm_ms])
        if (
            not frozen.complete(t[a:k], start, event.confirm_ms)
            or t[b] != event.sweep_ms
        ):
            raise ValueError((symbol, "incomplete prefix"))
        bars = np.rint(np.column_stack([x[a:k] for x in raw]) * S).astype(np.int64)
        row = classify(bars, b - a)
        frozen.verify_anchor(event, row)
        if event.status == "fill":
            j = event.entry_i + 1
            if not (
                k < j
                and frozen.complete(t[k:j], event.confirm_ms, event.entry_ms)
                and same_entry(raw[3][j - 1], event.signal_close, event.entry, cov.tick)
            ):
                raise ValueError((symbol, "entry drift"))
            deep = np.rint(np.column_stack([x[j - 3 : j] for x in raw]) * S).astype(
                np.int64
            )
            span = int(bars[:288, 1].max() - bars[:288, 2].min())
            row.update(
                at_deep(deep, j - k, event.entry, event.stop, event.target, span)
            )
        records.append(dict(row, index=event.Index))
    return records


def build(venue):
    w, p, coverage = frozen.inputs(venue)
    jobs = [(venue, sym, g, coverage[sym]) for sym, g in w.groupby("symbol")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        features = pd.DataFrame([r for batch in pool.map(label, jobs) for r in batch])
    waves = w[frozen.KEYS + ["status"]].join(
        features.set_index("index"), validate="1:1"
    )
    if len(features) != len(waves) or waves.group.isna().any():
        raise ValueError("Missing wave")
    real = waves[waves.status == "fill"].merge(
        p, on=frozen.KEYS, how="outer", validate="1:1", indicator=True
    )
    if not real._merge.eq("both").all():
        raise ValueError("Unreconciled entries")
    return waves, real.drop(columns="_merge")


def cell(rows):
    if rows.empty:
        return {"n": 0}
    result = metrics(rows)
    result["without_best_r"] = rows.net_r.drop(rows.net_r.idxmax()).mean()
    result["expiry_sum_r"] = rows.loc[rows.reason.eq(0), "net_r"].sum()
    return {k: None if pd.isna(v) else v for k, v in result.items()}


def interval(a, b, seed, draws):
    """Trade-weighted difference. Keep the two arms together within each NY week."""
    if a.empty or b.empty:
        return None
    tab = (
        pd.concat(
            [g.groupby("week").value.agg(["sum", "count"]) for g in (a, b)], axis=1
        )
        .fillna(0)
        .to_numpy()
    )

    def delta(x):
        with np.errstate(divide="ignore", invalid="ignore"):
            return x[:, 0] / x[:, 1] - x[:, 2] / x[:, 3]

    n = len(tab)
    w = np.random.default_rng(seed).multinomial(n, np.full(n, 1 / n), size=draws)
    sims = delta(np.einsum("ij,jk->ik", w, tab, optimize=False))
    loo = delta(tab.sum(0) - tab)
    valid = sims[np.isfinite(sims)]
    return {
        "delta": delta(tab.sum(0, keepdims=True))[0],
        "weeks": n,
        "valid": len(valid),
        "ci": np.percentile(valid, [2.5, 97.5]).tolist()
        if n >= 2 and len(valid)
        else None,
        "leave_week_out": [np.nanmin(loo), np.nanmax(loo)]
        if np.isfinite(loo).any()
        else None,
    }


def compare(g, cfg, ai=False):
    """On matched fills, compare cohorts or keep-policy minus taking every signal."""
    p = g[g.control.notna()]
    out = {}
    for field in ("net_r", "excess"):
        baseline = p[["week", field]].rename(columns={field: "value"})
        if ai:
            left = baseline.assign(value=baseline.value.where(p.keep, 0.0))
            right = baseline
        else:
            left, right = (baseline[p.group == name] for name in ("fast", "accepted"))
        out[field] = interval(left, right, cfg["seed"], cfg["draws"])
    return out


def speed_stats(w, g, cfg):
    out = {}
    for split in ("IS", "OOS", "FULL"):
        waves = w if split == "FULL" else w[w.split == split]
        fills = g if split == "FULL" else g[g.split == split]
        groups = {}
        for group, m in waves.groupby("group"):
            y = fills[fills.group == group]
            groups[group] = {
                "waves": len(m),
                "symbol_weeks": len(m.drop_duplicates(["symbol", "week"])),
                "statuses": m.status.value_counts().to_dict(),
                "net_per_wave": y.net_r.sum() / len(m),
                "control_per_wave": y.control.sum() / len(m)
                if y.control.notna().all()
                else None,
                "filled": cell(y),
            }
        out[split] = {
            "waves": len(waves),
            "all_fills": cell(fills),
            "groups": groups,
            "old_review": int(fills.old_review.sum()),
            "old_only": int((fills.old_review & fills.group.ne("accepted")).sum()),
            "fast_minus_accepted": compare(fills, cfg),
        }
    return out


def masked(g, seed):
    """Shuffle display only, preserving calendar splits and blinding identities."""
    eligible = g[g.group.ne("accepted")].sort_values("trade_id").reset_index(drop=True)
    ids = np.random.default_rng(seed).permutation(len(eligible))
    ordered = eligible.iloc[ids].reset_index(drop=True)
    features = ordered[MASK].astype(int)
    features.index = pd.RangeIndex(1, len(features) + 1, name="id")
    return features, ordered


def receipt(root, files, extra):
    return dict(
        generated_at=datetime.now(timezone.utc).isoformat(),
        generator_commit=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        python=platform.python_version(),
        pandas=pd.__version__,
        numpy=np.__version__,
        builder_sha256=digest(Path(__file__)),
        config_sha256=digest(root / "config.json"),
        sha256={str(f.relative_to(root)): digest(f) for f in files},
        **extra,
    )


def csv_save(df, path):
    df.to_csv(path, index=False, compression={"method": "gzip", "mtime": 0})


def prepare():
    cfg = read(SPEED)
    if cfg["parent"] != source.OUT.name or any(
        cfg[k] != source.CFG[k] for k in ("start", "split", "end")
    ):
        raise ValueError("Protocol drift")
    folder = SPEED / "results"
    folder.mkdir()
    results = {}
    for venue in cfg["end"]:
        waves, g = build(venue)
        results[venue] = speed_stats(waves, g, cfg)
        csv_save(waves, folder / f"waves_{venue}.csv.gz")
        csv_save(g, folder / f"orders_{venue}.csv.gz")
        if venue == "okx26":
            anon, _ = masked(g, read(AI)["seed"])
            anon.to_csv(AI / "masked.csv", mode="x")
            write(
                AI / "mask.json",
                receipt(
                    AI,
                    [AI / "masked.csv"],
                    {
                        "rows": len(anon),
                        "source_sha256": digest(folder / "orders_okx26.csv.gz"),
                    },
                ),
            )
        print(venue, len(waves), len(g), flush=True)
    write(
        folder / "summary.json",
        {"venues": results, "training_eligible": False, "production_eligible": False},
    )
    write(
        folder / "receipt.json",
        receipt(
            SPEED,
            list(folder.iterdir()),
            {"parent_provenance_sha256": digest(source.OUT / "provenance.json")},
        ),
    )


def decisions(data, n):
    votes = "".join(data.split())
    if len(votes) != n or set(votes) - set("KS"):
        raise ValueError("One K or S required per row")
    return np.array(list(votes)) == "K"


def random_retention(g, cfg):
    """Condition on monthly selection counts. Compare only the selection ordering."""
    x = g.assign(
        month=pd.to_datetime(g.entry_ms, unit="ms", utc=True).dt.strftime("%Y-%m")
    )
    rng = np.random.default_rng(cfg["seed"])
    n = cfg["draws"]
    sims = np.zeros(n)
    for _, m in x.groupby(["split", "month"]):
        k = int(m.keep.sum())
        if k:
            idx = rng.random((n, len(m))).argsort(axis=1)[:, :k]
            sims += m.net_r.to_numpy()[idx].sum(axis=1)
    sims /= len(x)
    actual = x.net_r.where(x.keep, 0).mean()
    return {
        "per_opportunity": sims.mean(),
        "increment": actual - sims.mean(),
        "permutation_p": (1 + int((sims >= actual).sum())) / (n + 1),
    }


def policy(g, cfg):
    kept, skipped = g[g.keep], g[~g.keep]
    high_rr = g.nlargest(len(kept), "room_x10")
    return {
        "original": cell(g),
        "kept": cell(kept),
        "skipped": cell(skipped),
        "retention": g.keep.mean(),
        "wins_kept": int((kept.net_r > 0).sum()),
        "losses_avoided_r": -skipped.net_r.clip(upper=0).sum(),
        "winners_missed_r": skipped.net_r.clip(lower=0).sum(),
        "kept_per_opportunity": kept.net_r.sum() / len(g),
        "control_per_opportunity": kept.control.sum() / len(g)
        if kept.control.notna().all()
        else None,
        "stress_per_opportunity": kept.stress_r.sum() / len(g),
        "change": compare(g, cfg, ai=True),
        "random_retention": random_retention(g, cfg),
        "equal_count_reward_risk": cell(high_rr),
    }


def score():
    cfg = read(AI)
    mask = json.loads((AI / "mask.json").read_text())
    file = SPEED / "results" / "orders_okx26.csv.gz"
    if (
        digest(file) != mask["source_sha256"]
        or digest(AI / "masked.csv") != mask["sha256"]["masked.csv"]
        or digest(AI / "config.json") != mask["config_sha256"]
    ):
        raise ValueError("Blind packet drift")
    anon, g = masked(pd.read_csv(file, float_precision="round_trip"), cfg["seed"])
    pd.testing.assert_frame_equal(anon, pd.read_csv(AI / "masked.csv", index_col="id"))
    vote = AI / "votes.txt"
    g["keep"] = decisions(vote.read_text(), len(g))
    g["id"] = anon.index.to_numpy()
    parts = {
        k: policy(g if k == "FULL" else g[g.split == k], cfg)
        for k in ("IS", "OOS", "FULL")
    }
    folder = AI / "results"
    folder.mkdir()
    csv_save(g, folder / "orders_okx26.csv.gz")
    write(
        folder / "summary.json",
        {"periods": parts, "training_eligible": False, "production_eligible": False},
    )
    write(
        folder / "receipt.json",
        receipt(AI, [*folder.iterdir(), vote, AI / "mask.json", AI / "masked.csv"], {}),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["prepare", "score"])
    args = parser.parse_args()
    (prepare if args.step == "prepare" else score)()
