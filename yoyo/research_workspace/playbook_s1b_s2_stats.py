"""Summarize locked S1-B and S2 comparisons without recalculating fill outcomes.

CIs resample whole New York trading weeks. Signals have equal weight and so
do their respective control sets, including when only one draw was available.
A per-week deletion is a concentration diagnostic, not a new trading rule.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace.playbook_s1b_s2 import BASE, CFG, OUT, D, H, U, V, breadth


def paired(rows, draws):
    """Verify control clocks, volatility, deadline, symbol and fees before joining."""
    refs = draws[draws.draw == 0].set_index("ref")
    draws = draws[draws.draw > 0].copy()
    ref = refs.loc[draws.ref].reset_index()
    d = draws.reset_index()
    dt = (ref.entry_ms - d.entry_ms).abs()
    assert refs.index.is_unique and len(refs) == len(rows)
    assert np.array_equal(refs.loc[rows.trade_id].entry_ms, rows.entry_ms)
    assert (d.symbol == ref.symbol).all() and (d.vol_bin == ref.vol_bin).all()
    assert (d.end_ms - d.entry_ms == ref.end_ms - ref.entry_ms).all()
    assert (dt % H == 0).all() and dt.between(24 * H, 720 * H).all()
    assert ((d.entry_ms // (6 * H)) % 4 == (ref.entry_ms // (6 * H)) % 4).all()
    draws["after_fund"] = draws.matched_net - draws.fund_r
    g = draws.groupby("ref")
    stats = g.agg(
        ctrl=("matched_net", "mean"), draws=("draw", "size"), cf=("after_fund", "mean")
    )
    stats.loc[g.after_fund.count() != stats.draws, "cf"] = np.nan
    z = rows.join(stats, on="trade_id")
    z["excess"] = z.net_r - z.ctrl
    z["funded"] = z.net_r - z.fund_r
    return z


def intervals(x, y=None):
    """Joint week bootstrap of actual and matched-excess differences per fill."""
    groups = [x] if y is None else [x, y]
    weekly = []
    for g in groups:
        a = g.dropna(subset=["ctrl"]).groupby("week_key")
        weekly.append(
            a.agg(n=("net_r", "size"), r=("net_r", "sum"), diff=("excess", "sum"))
        )
    weeks = sorted(set().union(*(set(w.index) for w in weekly)))
    if len(weeks) < 3 or any(len(w) < 2 for w in weekly):
        return (
            {
                "paired_net": x.dropna(subset=["ctrl"]).net_r.mean(),
                "paired_excess": x.excess.mean(),
            }
            if y is None
            else {}
        )
    arrays = [w.reindex(weeks, fill_value=0).to_numpy() for w in weekly]
    rng = np.random.default_rng(CFG["seed"])
    weights = rng.multinomial(
        len(weeks), np.full(len(weeks), 1 / len(weeks)), size=10000
    )
    obs = np.zeros(2)
    sims = np.zeros((len(weights), 2))
    for sign, w in zip([1, -1], arrays):
        obs += sign * w[:, 1:].sum(0) / w[:, 0].sum()
        b = np.einsum("ij,jk->ik", weights, w, optimize=False)
        if not np.isfinite(b).all():
            raise ValueError("Non-finite bootstrap sum")
        sims += sign * b[:, 1:] / np.where(b[:, 0:1] > 0, b[:, 0:1], np.nan)
    q = 0.025 if y is None else 0.0125
    lo, hi = np.nanquantile(sims, [q, 1 - q], axis=0)
    return {
        "paired_net": obs[0],
        "net_lo": lo[0],
        "net_hi": hi[0],
        "paired_excess": obs[1],
        "excess_lo": lo[1],
        "excess_hi": hi[1],
        "confidence": 1 - 2 * q,
    }


def stats(label, g):
    w = g.groupby("week_key").net_r.sum().sort_values(ascending=False)
    valid = g.dropna(subset=["ctrl"])
    after = g.dropna(subset=["cf", "funded"])
    gains = g.net_r[g.net_r > 0].sum()
    losses = -g.net_r[g.net_r < 0].sum()
    return dict(
        group=label,
        n=len(g),
        weeks=len(w),
        wins=(g.net_r > 0).sum(),
        wr=(g.net_r > 0).mean(),
        gross=g.gross_r.mean(),
        fees=g.fee_r.mean(),
        net=g.net_r.mean(),
        total=g.net_r.sum(),
        paired=len(valid),
        draws=valid.draws.sum(),
        ctrl=valid.ctrl.mean(),
        fund_known=g.fund_r.count(),
        funding_pairs=len(after),
        net_after_fund=after.funded.mean(),
        ctrl_after_fund=after.cf.mean(),
        pf=gains / losses if losses else np.nan,
        ambiguous=g.ambiguous.sum(),
        best_week=w.index[0],
        best_contribution=w.iloc[0],
        rest_total=w.iloc[1:].sum(),
        rest_ex_top2=w.iloc[2:].sum() if len(w) > 2 else np.nan,
        **intervals(g),
    )


def run():
    a = pd.read_parquet(OUT / "orders_632.parquet")
    p = pd.read_parquet(OUT / "labels_632.parquet")
    s = pd.read_parquet(OUT / "swift_632.parquet")
    assert s.same_kind.all()
    # Breadth counted all eligible structure types, including deep-only candidates.
    union = pd.read_parquet(U / "all_opportunities.parquet").drop_duplicates(
        ["symbol", "side", "week_key", "confirm_close_ms"]
    )
    assert breadth(union).eq(union.causal_week_breadth).all()
    a = a.merge(s, on=["sig_key", "confirm_close_ms", "v3_kind"], validate="m:1")
    a["band"] = a.causal_week_breadth.between(5, 14)
    a["fvg"] = a.has_fvg_pre_sweep
    a["exact"] = a.wave.eq("exact")
    a["fund_r"] = a.real_funding_cost_bp / 10000 * a.entry / a.risk
    c = pd.read_parquet(OUT / "matched_632.parquet")
    legacy = paired(a[a.track != 3], c)
    unified = p.merge(s, on=["sig_key", "confirm_close_ms", "v3_kind"], validate="1:1")
    assert len(unified) == len(p) == len(s)
    assert unified.native_close_ms.eq(unified.confirm_close_ms).equals(
        unified.wave.eq("exact")
    )
    unified["legacy_model"] = unified.model
    unified["model"] = unified.swift_kind
    unified["needs_review"] = unified.model.eq("M1-D") & unified.review_outside
    unified.to_parquet(OUT / "unified_632.parquet", index=False)
    card_rows = a[a.book_pnl.notna()].copy()
    card_rows["risk_review"] = card_rows.v3_kind.eq("M1-D") & card_rows.review_outside
    for col in ["sweep_open_ms", "msb_open_ms", "confirm_close_ms", "entry_ms"]:
        card_rows[col[:-3] + "_utc8"] = pd.to_datetime(
            card_rows[col], unit="ms", utc=True
        ).dt.tz_convert("Asia/Shanghai")
    card_rows[
        [
            "track",
            "trade_id",
            "symbol",
            "week_key",
            "split",
            "model",
            "v3_kind",
            "wave",
            "risk_review",
            "prior_outside_closes",
            "swept_1618",
            "sweep_open_utc8",
            "msb_open_utc8",
            "confirm_close_utc8",
            "entry_utc8",
            "fvg_end_offset",
            "causal_week_breadth",
            "net_r",
            "book_pnl",
        ]
    ].rename(columns={"model": "legacy_model"}).to_csv(
        OUT / "card_crosswalk_632.csv", index=False
    )
    assert np.isfinite(legacy.net_r).all()
    assert np.allclose(legacy.net_r, legacy.gross_r - legacy.fee_r)
    assert np.allclose(
        c.loc[c.draw > 0, "gross_r"] - c.loc[c.draw > 0, "fee_r"],
        c.loc[c.draw > 0, "net_r"],
    )

    # A collapsed native ledger has identical keys for draw zero and its reference.
    b = pd.read_csv(OUT / "s1b_validation_632.csv")
    b["matched_net"] = b.net_r
    assert np.allclose(b.net_r, b.gross_r - b.fee_r)
    z = b[b.draw == 0].copy()
    z["trade_id"] = z.ref
    native = paired(z, b)
    gate = pd.read_parquet(OUT / "s1b_gates_632.parquet")
    candidates = pd.read_csv(OUT / "s1b_candidates_632.csv")
    native = native.merge(
        candidates[candidates.status == "fill"][
            [
                "trade_id",
                "sweep_open_ms",
                "msb_open_ms",
                "confirm_close_ms",
                "msb_source",
                "truncated",
            ]
        ],
        on="trade_id",
        validate="1:1",
    )
    s1 = legacy[legacy.track == 1]
    s2 = legacy[legacy.track == 2]
    results, contrasts, years, contributions = [], [], [], []

    def record(name, df):
        for split, g in [*df.groupby("split"), ("history", df[df.split != "tail"])]:
            if len(g) == 0:
                continue
            results.append(dict(split=split, **stats(name, g)))
        for (split, yr), g in df.groupby(["split", df.week_key.str[:4]]):
            years.append(
                {
                    "group": name,
                    "split": split,
                    "year": yr,
                    "n": len(g),
                    "net": g.net_r.mean(),
                    "ctrl": g.ctrl.mean(),
                    "paired": g.ctrl.count(),
                    "excess": g.excess.mean(),
                }
            )
        for (split, w), g in df.groupby(["split", "week_key"]):
            contributions.append(
                {
                    "group": name,
                    "split": split,
                    "week": w,
                    "n": len(g),
                    "net": g.net_r.sum(),
                    "ctrl": g.ctrl.sum(min_count=1),
                    "excess": g.excess.sum(min_count=1),
                }
            )

    record("S1_original", s1)
    record("S1_B_fixed", s1[s1.v3_kind == "M1-B"])
    record("S1_B_exact", s1[(s1.v3_kind == "M1-B") & s1.exact])
    record("S1_B_rebuilt", native)
    for source, cohort in native.groupby("source"):
        record("S1_B_rebuilt_" + source, cohort)
    record("S1_D_label_only", s1[s1.v3_kind == "M1-D"])
    for label, df in [("all", s2), ("exact", s2[s2.exact])]:
        for (f, band), g in df.groupby(["fvg", "band"]):
            record(f"S2_{label}_F{int(f)}B{int(band)}", g)
        for split, d in df.groupby("split"):
            both = d[d.fvg & d.band]
            for factor, other in [
                ("FVG_inside_band", d[~d.fvg & d.band]),
                ("band_inside_FVG", d[d.fvg & ~d.band]),
            ]:
                for drop in [0, 1, 2]:
                    exclude = both.groupby("week_key").net_r.sum().nlargest(drop).index
                    l = both[~both.week_key.isin(exclude)]
                    r = other[~other.week_key.isin(exclude)]
                    contrasts.append(
                        dict(
                            cohort=label,
                            split=split,
                            variable=factor,
                            omit_best_weeks=drop,
                            n_on=len(l),
                            n_off=len(r),
                            **intervals(l, r),
                        )
                    )
    band = s2[s2.band & s2.fvg]
    for kind, g in band.groupby("v3_kind"):
        record("S2_" + kind, g)
    record("S2_complete_before_sweep", band[band.fvg_end_offset < 0])
    record("S2_complete_on_or_after_sweep", band[band.fvg_end_offset >= 0])
    for key, records in [
        ("comparisons", results),
        ("factor_deltas", contrasts),
        ("yearly", years),
        ("weekly", contributions),
    ]:
        pd.DataFrame(records).to_csv(
            OUT / (key + "_632.csv"), index=False, float_format="%.8f"
        )
    native.to_csv(OUT / "s1b_paired_632.csv", index=False)
    a["book"] = a.book_pnl.notna()
    a[a.card].groupby(
        ["track", "split", "model", "v3_kind", "wave", "book"]
    ).size().rename("n").to_csv(OUT / "mapping_632.csv")
    funnel = p.assign(
        band=p.causal_week_breadth.between(5, 14), filled=p.sig_key.isin(s2.sig_key)
    )
    funnel.groupby(["split", "has_fvg_pre_sweep", "band"]).filled.agg(
        ["size", "sum", "mean"]
    ).to_csv(OUT / "s2_funnel_632.csv")
    count = lambda obj: {str(k): int(v) for k, v in obj.value_counts().items()}
    summary = {
        "event_count": len(p),
        "classification_matches": int(s.same_kind.sum()),
        "wave": count(s.wave),
        "legacy_orders": count(a[a.card].track),
        "funded_orders": count(a[a.book].track),
        "new_control_counts": count(c[c.draw == 0].match),
        "n_controls": int((c.draw > 0).sum()),
        "ambiguous_controls": int(c.ambiguous.sum()),
        "native_b": count(gate.split),
        "native_b_with_tl_and_red": count(candidates.split),
        "native_b_fills": count(native.split),
        "native_b_reused": count(native[native.source == "parent"].split),
        "original_breadth_population": len(union),
        "e1_breadth_differences": int((p.breadth_e1 != p.causal_week_breadth).sum()),
        "band_removed_if_e1_only": count(band[~band.breadth_e1.between(5, 14)].split),
        "band_added_if_e1_only": count(
            s2[s2.fvg & ~s2.band & s2.breadth_e1.between(5, 14)].split
        ),
        "complete_after_sweep": count(band[band.fvg_end_offset > 0].split),
        "training_eligible": False,
        "production_eligible": False,
        "forward": False,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    files = [
        *sorted(
            f for f in OUT.iterdir() if f.is_file() and f.name != "provenance.json"
        ),
        V / "results_v2_632_5m.parquet",
        V / "booklet_m1_ledgers.json.gz",
        U / "all_opportunities.parquet",
        V / "run_v2_refinement.py",
        U / "run_backtest.py",
        D / "lib_trendline.py",
        D / "config.json",
        Path("yoyo/monitor/playbook_v3_alerts.py"),
        Path(
            "yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/PlaybookModelV3Engine.swift"
        ),
    ]
    prov = {
        "generator": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "commands": [
            ".venv/bin/python -m yoyo.research_workspace.playbook_s1b_s2 labels",
            "~/.local/bin/nautilus-python -m yoyo.research_workspace.playbook_s1b_s2 controls --workers 7",
            ".venv/bin/python -m yoyo.research_workspace.playbook_s1b_s2_native",
            ".venv/bin/python -c 'from yoyo.research_workspace.playbook_s1b_s2_native import rebuild; rebuild()'",
            "~/.local/bin/nautilus-python -m yoyo.research_workspace.playbook_s1b_s2_rebuild",
            ".venv/bin/python -m yoyo.research_workspace.playbook_s1b_s2_stats",
        ],
        "sha256": {
            str(f.resolve().relative_to(BASE.parents[1])): hashlib.sha256(
                f.read_bytes()
            ).hexdigest()
            for f in files
        },
    }
    (OUT / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n")


if __name__ == "__main__":
    run()
