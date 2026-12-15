"""Full-pool sensitivity for the fixed M4 panic episodes.

Keep the original sampled study and its controls unchanged. Add the remaining
eligible coin/episode pairs with identically matched controls. Reuse verified
native M3 and M4 fills by source, symbol and decision, replay only unseen clocks.
Run build, fill in the Nautilus environment, then summarize.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace import radar_cloud_panic as r
from yoyo.research_workspace import radar_cloud_panic_stats as stats

OUT = r.OUTS["m4"] / "census"
SEED = r.SEED + 1


def verified(folder, filenames):
    """Check the original artifact receipts before using any native output."""
    summary = json.loads((folder / "summary.json").read_text())
    for name in filenames:
        if r.sha(folder / name) != summary["sha256"][name]:
            raise ValueError(f"Changed original artifact: {folder / name}")
    return summary


def add_paths(events, original, frames, seed=SEED):
    """Preserve sampled paths, draw only for previously unsampled candidates."""
    if not set(original.event_id).issubset(set(events.index)):
        raise ValueError("Original paths refer to unknown events")
    if not events.loc[original.event_id.unique(), "selected"].all():
        raise ValueError("Original paths include an unselected candidate")
    rng = np.random.default_rng(seed)
    additions = []
    for symbol, g in events.groupby("symbol", sort=True):
        b = frames[symbol]
        times = b.index.to_numpy()
        buckets = r.rv_bucket(b).to_numpy()
        blocked = np.isin(times, g.decision_ms)
        for event_id, row in g[~g.selected].iterrows():
            i = int(times.searchsorted(row.decision_ms))
            if i >= len(times) or times[i] != row.decision_ms or buckets[i] < 0:
                continue
            if i + 25 >= len(times) or times[i + 25] - times[i] != 25 * r.H:
                continue
            begin, end = (
                (r.BEGIN, r.SPLIT) if row.segment == "early" else (r.SPLIT, r.END)
            )
            ctrl = r.controls(times, buckets, i, blocked, rng, begin, end)
            for slot, j in enumerate([i, *ctrl]):
                additions.append(
                    {
                        "event_id": int(event_id),
                        "draw": slot,
                        "source": "archive",
                        "symbol": symbol,
                        "decision_ms": int(times[j]),
                    }
                )
    result = pd.concat([original, pd.DataFrame(additions)], ignore_index=True)
    if result.duplicated(["event_id", "draw"]).any():
        raise ValueError("Duplicate event draw")
    return result.sort_values(["event_id", "draw"]).reset_index(drop=True)


def build():
    folder = r.OUTS["m4"]
    verified(
        folder,
        (
            "config.json",
            "inputs.json",
            "events.parquet",
            "paths.parquet",
            "fills.parquet",
        ),
    )
    events = pd.read_parquet(folder / "events.parquet")
    original = pd.read_parquet(folder / "paths.parquet")
    frames, audit = r.load_panel()
    saved = json.loads((folder / "inputs.json").read_text())
    if saved["symbols"] != audit or saved["parent_manifest_sha256"] != r.sha(
        r.PARENT / "inputs.json"
    ):
        raise ValueError("M4 source fingerprints changed")
    paths = add_paths(events, original, frames)
    OUT.mkdir(exist_ok=True)
    paths.to_parquet(OUT / "paths.parquet", index=False)
    r.dump(
        OUT / "inputs.json",
        {
            "seed": SEED,
            "original_m4": {
                f: r.sha(folder / f)
                for f in (
                    "config.json",
                    "inputs.json",
                    "events.parquet",
                    "paths.parquet",
                    "fills.parquet",
                )
            },
            "parent_manifest_sha256": r.sha(r.PARENT / "inputs.json"),
        },
    )
    print(
        "census",
        len(paths),
        "paths",
        paths[paths.draw == 0].shape[0],
        "signals",
        flush=True,
    )


def reuse_fills(m3, m4):
    """Verify common clocks agree before deduplicating native fill records."""
    for f, name in ((m3, "m3"), (m4, "m4")):
        if f.duplicated(r.KEY).any():
            raise ValueError(f"Duplicate {name} native clocks")
    common = m3.merge(m4, on=r.KEY, suffixes=("_3", "_4"), validate="one_to_one")
    for c in (
        "entry_ms",
        "exit_ms",
        "entry_price",
        "exit_price",
        "gross_bp",
        "fee_bp",
        "net_bp",
    ):
        if not np.allclose(common[c + "_3"], common[c + "_4"], rtol=1e-10, atol=1e-8):
            raise ValueError(f"Inconsistent reused fills: {c}")
    return pd.concat([m4, m3], ignore_index=True).drop_duplicates(r.KEY, keep="first")


def load_reuse():
    for folder in (r.OUTS["m3"], r.OUTS["m4"]):
        verified(folder, ("config.json", "inputs.json", "fills.parquet"))
        saved = json.loads((folder / "inputs.json").read_text())
        if saved["parent_manifest_sha256"] != r.sha(r.PARENT / "inputs.json"):
            raise ValueError("Parent manifest changed")
    return reuse_fills(
        pd.read_parquet(r.OUTS["m3"] / "fills.parquet"),
        pd.read_parquet(r.OUTS["m4"] / "fills.parquet"),
    )


def missing_clocks(paths, old):
    clocks = paths[r.KEY].drop_duplicates()
    merged = clocks.merge(
        old[r.KEY], on=r.KEY, how="left", indicator=True, validate="one_to_one"
    )
    return merged.loc[merged._merge == "left_only", r.KEY]


def fill():
    from concurrent.futures import ProcessPoolExecutor, as_completed

    saved = json.loads((OUT / "inputs.json").read_text())
    if saved["parent_manifest_sha256"] != r.sha(r.PARENT / "inputs.json"):
        raise ValueError("Parent manifest changed")
    for f, digest in saved["original_m4"].items():
        if digest != r.sha(r.OUTS["m4"] / f):
            raise ValueError(f"Original M4 changed: {f}")
    paths = pd.read_parquet(OUT / "paths.parquet")
    old = load_reuse()
    todo = missing_clocks(paths, old)
    print(
        "reused",
        len(paths[r.KEY].drop_duplicates()) - len(todo),
        "new",
        len(todo),
        flush=True,
    )
    stamp = hashlib.sha256()
    for p in (
        OUT / "paths.parquet",
        OUT / "inputs.json",
        Path(__file__),
        Path(r.__file__),
        Path(r.source.__file__),
        Path(__file__).with_name("m3_turnover_fills.py"),
        r.ROOT / "yoyo/layers/l3_backtest/nautilus_independent.py",
    ):
        stamp.update(p.read_bytes())
    folder = OUT / ("parts-" + stamp.hexdigest()[:16])
    folder.mkdir(exist_ok=True)
    meta = {
        x["symbol"]: x.get("digest")
        for x in json.loads((r.PARENT / "inputs.json").read_text())
        if x["source"] == "archive"
    }
    jobs = [
        ("archive", sym, meta[sym], g.decision_ms.tolist(), folder)
        for sym, g in todo.groupby("symbol", sort=True)
    ]
    chunks = []
    with ProcessPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(r.source.execute_one, job): job[1] for job in jobs}
        for future in as_completed(futures):
            chunks.append(future.result())
            print("census", futures[future], len(chunks), "/", len(jobs), flush=True)
    if chunks:
        new = pd.concat(chunks, ignore_index=True)
    else:
        new = old.iloc[:0].copy()
    if (
        new.duplicated(r.KEY).any()
        or len(todo.merge(new[r.KEY], on=r.KEY)) != len(todo)
        or len(new) != len(todo)
    ):
        raise ValueError("New native clocks do not match requested clocks")
    new.sort_values(r.KEY).to_parquet(OUT / "new_fills.parquet", index=False)
    for _, sym, *_ in jobs:
        (folder / f"archive_{sym}.parquet").unlink()
    folder.rmdir()


def summarize():
    paths = pd.read_parquet(OUT / "paths.parquet")
    events = pd.read_parquet(r.OUTS["m4"] / "events.parquet").reset_index()
    old = load_reuse()
    new = pd.read_parquet(OUT / "new_fills.parquet")
    fills = pd.concat([old, new], ignore_index=True)
    if fills.duplicated(r.KEY).any():
        raise ValueError("New fills overlap reused clocks")
    joined = paths.merge(fills, on=r.KEY, how="left", validate="many_to_one")
    if joined.net_bp.isna().any():
        raise ValueError("Missing native census paths")
    signal = joined[joined.draw == 0][["event_id", "net_bp", "gross_bp"]]
    ctrl = (
        joined[joined.draw > 0]
        .groupby("event_id")
        .agg(control_net=("net_bp", "mean"), control_n=("net_bp", "size"))
    )
    events = events.merge(signal, on="event_id", how="left", validate="one_to_one")
    events = events.merge(ctrl, on="event_id", how="left", validate="one_to_one")
    events["paired_net"] = events.net_bp - events.control_net
    events["win"] = (events.net_bp > 0).astype(float).where(events.net_bp.notna())
    events["week"] = stats.week(events.decision_ms)
    result = {
        "study": "m4 full-pool coverage sensitivity",
        "units": "basis points per independent long",
        "cluster": "UTC Monday weeks, episodes equally weighted",
        "bootstrap_replicates": stats.REPLICATES,
        "population": len(events),
        "paths": len(paths),
        "new_native_clocks": len(new),
        "periods": {},
    }
    for period in ("early", "late", "all"):
        e = events if period == "all" else events[events.segment == period]
        valid = e[e.net_bp.notna()]
        paired = e[e.paired_net.notna()]
        groups = {}
        for label, group in e.groupby("group"):
            v = (
                valid[valid.group == label]
                .groupby(["decision_ms", "week"], as_index=False)[
                    ["net_bp", "gross_bp", "win"]
                ]
                .mean()
            )
            p = (
                paired[paired.group == label]
                .groupby(["decision_ms", "week"], as_index=False)[
                    ["paired_net", "control_net"]
                ]
                .mean()
            )
            descriptive = (
                group.groupby("decision_ms")[
                    ["coin_change", "btc_change", "relative_btc", "market_percentile"]
                ]
                .mean()
                .mean()
                .to_dict()
            )
            groups[label] = {
                "population": len(group),
                "same_window_descriptive_episode_mean": descriptive,
                "native_signals": int(group.net_bp.notna().sum()),
                "paired_signals": int(group.paired_net.notna().sum()),
                "episodes": len(v),
                "weeks": int(v.week.nunique()),
                "gross_bp": float(v.gross_bp.mean()) if len(v) else None,
                "net_bp": float(v.net_bp.mean()) if len(v) else None,
                "win_rate": float(v.win.mean()) if len(v) else None,
                "net_ci95": stats.interval(v, "net_bp") if len(v) else None,
                "paired_net_bp": float(p.paired_net.mean()) if len(p) else None,
                "control_net_bp": float(p.control_net.mean()) if len(p) else None,
                "paired_ci95": stats.interval(p, "paired_net") if len(p) else None,
            }
        direct = {}
        for col, data in (("net_bp", valid), ("paired_net", paired)):
            z = (
                data.groupby(["decision_ms", "week", "group"])[col]
                .mean()
                .unstack("group")
            )
            if {"higher", "not_higher"}.issubset(z.columns):
                z = z.dropna(subset=["higher", "not_higher"]).reset_index()
                z["difference"] = z.higher - z.not_higher
                direct[col] = {
                    "episodes": len(z),
                    "difference": float(z.difference.mean()) if len(z) else None,
                    "ci95": stats.interval(z, "difference") if len(z) else None,
                }
        result["periods"][period] = {"groups": groups, "direct_contrasts": direct}
    result["sha256"] = {
        f: r.sha(OUT / f) for f in ("inputs.json", "paths.parquet", "new_fills.parquet")
    }
    r.dump(OUT / "summary.json", result)
    print("Wrote", OUT / "summary.json")


if __name__ == "__main__":
    {"build": build, "fill": fill, "summarize": summarize}[sys.argv[1]]()
