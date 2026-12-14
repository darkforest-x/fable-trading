"""Reconcile fills, fees and first-touch membership without changing a single order."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1_touch import CFG, OUT, D, V, visible
from yoyo.research_workspace.m1_touch_stats import metrics


def receipt(path):
    return {
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def check(venue):
    t = pd.read_parquet(OUT / f"fills_{venue}.parquet")
    g = pd.read_parquet(OUT / f"paired_{venue}.parquet")
    moves = t.exit_price - t.entry
    risk = (t.entry - t.stop).abs()
    fees = 0.0005 * t.entry + np.where(t.reason == 4, 0.0002, 0.0005) * t.exit_price
    gross_error = (t.side * moves / risk - t.gross_r).abs().max()
    fee_error = (fees / risk - t.fee_r).abs().max()
    assert set(t.reason) <= {0, 1, 4} and gross_error < 1e-6 and fee_error < 1e-5
    assert (
        not t[t.draw == 0]
        .duplicated(["symbol", "entry_ms", "side", "stop", "target", "end_ms"])
        .any()
    )
    assert (g.sweep_ms < g.confirm_ms).all() and (g.confirm_ms < g.entry_ms).all()
    assert all(
        visible(r.first_ms, r.entry_ms) == r.on_list
        and visible(r.first_ms, r.confirm_ms) == r.listed_at_msb
        for r in g.itertuples()
    )
    # Descriptive decomposition of misses. Do not retune or relabel any order.
    data = []
    for split, group in g.groupby("split"):
        for state, part in group.groupby(
            [group.first_ms.ge(0), "listed_at_msb", "on_list"]
        ):
            data.append(
                {
                    "split": split,
                    "touched": state[0],
                    "listed_at_msb": state[1],
                    "on_list": state[2],
                    **metrics(part),
                }
            )
    pd.DataFrame(data).to_csv(
        OUT / f"visibility_{venue}.csv", index=False, float_format="%.8f"
    )
    return {
        "max_gross_diff_r": float(gross_error),
        "max_fee_diff_r": float(fee_error),
        "real_orders": len(g),
        "references_with_random_controls": int(g.control.notna().sum()),
        "controls": len(t) - len(g),
        "ambiguous_orders": int(t.ambiguous.sum()),
    }


def manifest():
    checks = {venue: check(venue) for venue in CFG["end"]}
    inputs = [
        OUT / "config.json",
        V / "run_v2_refinement.py",
        V / "config.json",
        V / "results_v2_632_5m.parquet",
        D / "universe_manifest.csv",
        D / "lib_trendline.py",
        D / "funding_coverage.json",
        V.parent
        / "exp-playbook-m1-swing-msb-sd-20261206-v1"
        / "all_opportunities.parquet",
    ]
    root = Path(__file__).resolve().parents[2]
    files = [*OUT.glob("*.parquet"), *OUT.glob("*.csv"), *OUT.glob("summary_*.json")]
    record = {
        "id": CFG["id"],
        "checks": checks,
        "swift_source_sha256": (OUT / "detector_source.sha256").read_text().strip(),
        "native_engine": "NautilusTrader 1.231.0 via nautilus_independent.run_native",
        "inputs": {str(p.relative_to(root)): receipt(p) for p in inputs},
        "results": {p.name: receipt(p) for p in sorted(files)},
        "commands": [
            ".venv/bin/python -m yoyo.research_workspace.m1_touch compile",
            *[
                cmd + venue
                for venue in CFG["end"]
                for cmd in (
                    "/Users/zhangzc/.local/bin/nautilus-python -m yoyo.research_workspace.m1_touch ",
                    ".venv/bin/python -m yoyo.research_workspace.m1_touch_coverage count ",
                    ".venv/bin/python -m yoyo.research_workspace.m1_touch_stats ",
                    ".venv/bin/python -m yoyo.research_workspace.m1_touch_coverage reconcile ",
                )
            ],
            ".venv/bin/python -m yoyo.research_workspace.m1_touch_audit",
        ],
        "local_inputs": "Historical runtime SQLite, fixed OKX tick snapshot, Binance data_5m and funding_index, Dec 6 local research modules and ledgers required. Per-symbol batches are resumable only for this frozen run.",
        "limitations": "Retrospective mechanical V3 signals. No manual exclusions. No API delivery or alert delays. Independent R, no account sizing. Timing controls conditional on original entry. Funding incomplete. Visibility breakdown is descriptive.",
        "training_eligible": False,
        "production_eligible": False,
    }
    (OUT / "provenance.json").write_text(json.dumps(record, indent=2) + "\n")
    print(checks)


if __name__ == "__main__":
    manifest()
