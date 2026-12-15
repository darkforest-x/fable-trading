"""Fixed-outcome M3 volume and M4 confirmation-return follow-ups.

Use the original events, clocks, native fills and controls. Historical OKX
15m swap volume is the API's vol field (contracts), summed into UTC hours.
M3 excludes the decision bar from both volume windows. M4 uses closes at
the second BTC pivot and its two-hour confirmation, with no future bars.
Run only after the code and configuration have been committed.
"""

from __future__ import annotations

import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace import radar_cloud_panic as r
from yoyo.research_workspace import radar_cloud_panic_stats as stats

OUTS = {
    "m3": r.ROOT / "experiments/active/exp-m3-rejection-volume-okx-20261215-v1",
    "m4": r.ROOT / "experiments/active/exp-m4-rebound-lead-okx-20261215-v1",
}


def volume_ratio(volume):
    """Previous closed hour / mean of the 24 hours preceding that hour."""
    baseline = volume.shift(2).rolling(24, min_periods=24).mean()
    return volume.shift(1).div(baseline.where(baseline > 0))


def rebound_return(close, second, decision):
    """Own close-to-close return from the second pivot through confirmation."""
    a, b = close.reindex(second).to_numpy(), close.reindex(decision).to_numpy()
    return (
        np.divide(
            b,
            a,
            out=np.full(len(a), np.nan),
            where=np.isfinite(a) & (a > 0) & np.isfinite(b),
        )
        - 1
    )


def verify(folder, files, summary="summary.json"):
    receipt = json.loads((folder / summary).read_text())
    for name in files:
        if r.sha(folder / name) != receipt["sha256"][name]:
            raise ValueError(f"Changed parent artifact: {folder / name}")
    return {name: r.sha(folder / name) for name in files}


def parent_data(study):
    """Verify parent receipts and reconstruct the frozen signal/control table."""
    folder = r.OUTS[study]
    files = (
        "config.json",
        "inputs.json",
        "events.parquet",
        "paths.parquet",
        "fills.parquet",
    )
    receipts = {str(folder.relative_to(r.ROOT)): verify(folder, files)}
    events = pd.read_parquet(folder / "events.parquet")
    if events.index.name != "event_id" or events.index.has_duplicates:
        raise ValueError("Invalid parent event IDs")
    events = events.reset_index()
    if study == "m3":
        paths = pd.read_parquet(folder / "paths.parquet")
        fills = pd.read_parquet(folder / "fills.parquet")
    else:
        census = folder / "census"
        receipts[str(census.relative_to(r.ROOT))] = verify(
            census, ("inputs.json", "paths.parquet", "new_fills.parquet")
        )
        paths = pd.read_parquet(census / "paths.parquet")
        # The census reuses both parent studies' fills, with overlap validated.
        from yoyo.research_workspace import radar_cloud_panic_census as census_module

        old = census_module.load_reuse()
        new = pd.read_parquet(census / "new_fills.parquet")
        fills = pd.concat([old, new], ignore_index=True)
        receipts[str(r.OUTS["m3"].relative_to(r.ROOT))] = verify(
            r.OUTS["m3"], ("config.json", "inputs.json", "fills.parquet")
        )
    if paths.duplicated(["event_id", "draw"]).any() or fills.duplicated(r.KEY).any():
        raise ValueError("Duplicate parent paths or fills")
    joined = paths.merge(fills, on=r.KEY, how="left", validate="many_to_one")
    if joined.net_bp.isna().any():
        raise ValueError("Missing parent fills")
    signal = joined[joined.draw == 0][["event_id", "gross_bp", "fee_bp", "net_bp"]]
    if signal.event_id.duplicated().any():
        raise ValueError("Duplicate signal")
    control = (
        joined[joined.draw > 0]
        .groupby("event_id")
        .agg(control_net_bp=("net_bp", "mean"), control_n=("net_bp", "size"))
    )
    events = events.merge(signal, how="left", on="event_id", validate="one_to_one")
    events = events.merge(control, how="left", on="event_id", validate="one_to_one")
    events["paired_net_bp"] = events.net_bp - events.control_net_bp
    events["week"] = stats.week(events.decision_ms)
    return events, receipts


def load_symbol(symbol, manifest, need_volume=False):
    """Verify the registered hourly archive, preserving its source and units."""
    bars, audit = r.source.load("archive", symbol)
    if (
        bars is None
        or audit != manifest[symbol]
        or not bars.ts.diff().dropna().eq(r.H).all()
    ):
        raise ValueError(f"Changed or missing archive: {symbol}")
    bars.index = pd.Index(bars.ts.to_numpy() + r.H, name="decision_ms")
    if need_volume:
        path = r.ROOT / "data/kline_fetched" / audit["input"]
        raw = pd.read_csv(path, usecols=["ts", "volume"], float_precision="round_trip")
        if not np.isfinite(raw.volume).all() or (raw.volume < 0).any():
            raise ValueError(f"Invalid 15m volume: {symbol}")
        hour = raw.ts.to_numpy() // r.H * r.H
        grouped = raw.groupby(hour, sort=True).agg(
            volume=("volume", "sum"), n=("ts", "size")
        )
        grouped = grouped[grouped.n == 4]
        volume = grouped.volume.reindex(bars.ts.to_numpy())
        if volume.isna().any() or (volume < 0).any():
            raise ValueError(f"Missing or invalid volume: {symbol}")
        bars["volume"] = volume.to_numpy()
    return bars


def features(study, events):
    """Compute one fixed binary feature on the original event population."""
    manifest = {
        row["symbol"]: row
        for row in json.loads((r.PARENT / "inputs.json").read_text())
        if row["source"] == "archive"
    }
    btc = None
    if study == "m4":
        btc = load_symbol(r.source.BTC, manifest).close
    chunks = []
    for symbol, group in events.groupby("symbol", sort=True):
        bars = load_symbol(symbol, manifest, need_volume=study == "m3")
        out = group[["event_id"]].copy()
        if study == "m3":
            out["volume_ratio"] = (
                volume_ratio(bars.volume).reindex(group.decision_ms).to_numpy()
            )
            value = out.volume_ratio
            out["group_followup"] = np.where(
                value.isna(), "missing", np.where(value < 1, "lower", "not_lower")
            )
        else:
            if not (group.decision_ms - group.second_ms).eq(2 * r.H).all():
                raise ValueError("Unexpected second-pivot confirmation clock")
            out["coin_return"] = rebound_return(
                bars.close, group.second_ms, group.decision_ms
            )
            out["btc_return"] = rebound_return(btc, group.second_ms, group.decision_ms)
            value = out.coin_return
            out["group_followup"] = np.where(
                value.isna(), "missing", np.where(value > 0, "positive", "nonpositive")
            )
            out["beats_btc"] = (
                (out.coin_return > out.btc_return)
                .where(out.coin_return.notna() & out.btc_return.notna())
                .astype(float)
            )
        chunks.append(out)
    return pd.concat(chunks).sort_values("event_id").reset_index(drop=True)


def risk(frame):
    """Risk of independent outcomes, or episode averages for M4."""
    values = frame.net_bp.dropna()
    if values.empty:
        return {"worst_net_bp": None, "net_p05_bp": None, "lower_tail_mean_bp": None}
    q = float(values.quantile(0.05))
    return {
        "worst_net_bp": float(values.min()),
        "net_p05_bp": q,
        "lower_tail_mean_bp": float(values[values <= q].mean()),
    }


def summarize_table(study, data):
    """Report original-clock results, with UTC week bootstrap and M4 episode weights."""
    labels = ("lower", "not_lower") if study == "m3" else ("positive", "nonpositive")
    result = {
        "units": "basis points per independent long",
        "risk_definition": "Net outcome tail; M4 uses episode group means. No stop or portfolio drawdown is defined by the fixed-horizon parent.",
        "cluster": "UTC Monday week, 4999 percentile bootstrap resamples",
        "weight": "event equal"
        if study == "m3"
        else "coin equal within episode and group, episode equal",
        "periods": {},
    }
    for period in ("early", "late", "all"):
        e = data if period == "all" else data[data.segment == period]
        groups = {}
        for label in labels:
            g = e[e.group_followup == label]
            valid = g[g.net_bp.notna()]
            paired = g[g.paired_net_bp.notna()]
            v = valid[["decision_ms", "week", "gross_bp", "fee_bp", "net_bp"]].copy()
            v["win"] = (v.net_bp > 0).astype(float)
            p = paired[
                ["decision_ms", "week", "paired_net_bp", "control_net_bp"]
            ].copy()
            if study == "m4":
                v = v.groupby(["decision_ms", "week"], as_index=False).mean()
                p = p.groupby(["decision_ms", "week"], as_index=False).mean()
            mean = lambda frame, col: float(frame[col].mean()) if len(frame) else None
            row = {
                "population": len(g),
                "native_signals": len(valid),
                "paired_signals": len(paired),
                "units": len(v),
                "weeks": int(v.week.nunique()),
                "gross_bp": mean(v, "gross_bp"),
                "fee_bp": mean(v, "fee_bp"),
                "net_bp": mean(v, "net_bp"),
                "win_rate": mean(v, "win"),
                "net_ci95": stats.interval(v, "net_bp"),
                "control_net_bp": mean(p, "control_net_bp"),
                "paired_net_bp": mean(p, "paired_net_bp"),
                "paired_ci95": stats.interval(p, "paired_net_bp"),
                **risk(v),
            }
            if study == "m4":
                beats = g[g.beats_btc.notna()].groupby("decision_ms").beats_btc.mean()
                row["btc_comparison_n"] = int(g.beats_btc.notna().sum())
                row["beats_btc_fraction"] = float(beats.mean()) if len(beats) else None
            groups[label] = row
        contrasts = {}
        for col in ("net_bp", "paired_net_bp"):
            valid = e[e[col].notna() & e.group_followup.isin(labels)].copy()
            if study == "m3":
                valid["group"] = valid.group_followup
                contrasts[col] = stats.contrast(valid, col, labels[0], labels[1])
            else:
                z = (
                    valid.groupby(["decision_ms", "week", "group_followup"])[col]
                    .mean()
                    .unstack()
                )
                if set(labels).issubset(z.columns):
                    z = z.dropna(subset=list(labels)).reset_index()
                    z["difference"] = z[labels[0]] - z[labels[1]]
                    contrasts[col] = {
                        "episodes": len(z),
                        "difference": float(z.difference.mean()) if len(z) else None,
                        "ci95": stats.interval(z, "difference"),
                    }
                else:
                    contrasts[col] = None
        result["periods"][period] = {
            "events": len(e),
            "missing_feature": int(e.group_followup.eq("missing").sum()),
            "missing_native": int(e.net_bp.isna().sum()),
            "missing_controls": int(e.paired_net_bp.isna().sum()),
            "groups": groups,
            "contrasts_first_minus_second": contrasts,
        }
    return result


def run(study):
    out = OUTS[study]
    config = json.loads((out / "config.json").read_text())
    if config["study"] != study:
        raise ValueError("Study configuration mismatch")
    events, receipts = parent_data(study)
    f = features(study, events)
    if len(f) != len(events) or f.event_id.duplicated().any():
        raise ValueError("Feature coverage mismatch")
    data = events.merge(f, on="event_id", how="left", validate="one_to_one")
    if data.group_followup.isna().any():
        raise ValueError("Missing feature row")
    out.mkdir(parents=True, exist_ok=True)
    f.to_parquet(out / "features.parquet", index=False)
    result = summarize_table(study, data)
    result.update(
        generated_utc=datetime.now(timezone.utc).isoformat(),
        python=platform.python_version(),
        numpy=np.__version__,
        pandas=pd.__version__,
        training_eligible=False,
        production_eligible=False,
    )
    result["parent_sha256"] = receipts
    result["sha256"] = {
        name: r.sha(out / name) for name in ("config.json", "features.parquet")
    }
    result["sha256"]["implementation"] = r.sha(Path(__file__))
    r.dump(out / "summary.json", result)
    print(f"Wrote {out / 'summary.json'}")


if __name__ == "__main__":
    run(sys.argv[1])
