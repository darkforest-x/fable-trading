"""Summarize the frozen four-arm M1-D OTE opportunity and execution ledgers.

The opportunities table is the denominator: each frozen event contributes one
row to A/B/C/D, and an unfilled row contributes zero to opportunity returns.
Filled legs and random controls are taken only from the supplied native ledger.
Review-only events are reported separately and are excluded from inference.
Draws resample NY signal weeks jointly across all four arms, preserving the
within-event and within-week dependence. Drawdown is independent R by signal
week, not an account or portfolio drawdown.
"""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "experiments/active/exp-playbook-m1d-ote-632-20261214-v1"
ARMS = ("A", "B", "C", "D")
SPLITS = ("IS", "OOS", "FULL")
OPPORTUNITY_COLUMNS = {
    "event",
    "symbol",
    "week_key",
    "split",
    "arm",
    "status",
    "review",
}
OPPORTUNITY_FIELD_ORDER = (
    "event",
    "symbol",
    "week_key",
    "split",
    "arm",
    "status",
    "review",
)
LEDGER_COLUMNS = {
    "event",
    "arm",
    "draw",
    "gross_r",
    "fee_r",
    "net_r",
    "slip10_r",
    "fund_r",
    "ambiguous",
    "expiry_r",
}
LEDGER_FIELD_ORDER = (
    "event",
    "arm",
    "draw",
    "gross_r",
    "fee_r",
    "net_r",
    "slip10_r",
    "fund_r",
    "ambiguous",
    "expiry_r",
)
KEY = ["event", "arm"]
SEED = 20261214
DRAWS = 10_000


def _require_columns(frame: pd.DataFrame, expected: set[str], name: str) -> None:
    missing = expected.difference(frame.columns)
    if missing:
        raise ValueError(f"{name} is missing columns: {sorted(missing)}")


def validate_inputs(
    opportunities: pd.DataFrame, ledger: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate event/arm completeness and reconcile every real fill to ledger draw 0."""
    _require_columns(opportunities, OPPORTUNITY_COLUMNS, "opportunities")
    _require_columns(ledger, LEDGER_COLUMNS, "ledger")
    reason_columns = [
        column for column in ("mid_reason", "opp_reason") if column in ledger
    ]
    if len(reason_columns) == 1:
        raise ValueError("mid_reason and opp_reason must be supplied together")
    ops = opportunities.loc[:, OPPORTUNITY_FIELD_ORDER].copy().reset_index(drop=True)
    ledger_fields = list(LEDGER_FIELD_ORDER) + reason_columns
    led = ledger.loc[:, ledger_fields].copy().reset_index(drop=True)
    if ops.empty:
        raise ValueError("The opportunities table must not be empty")
    if ops[KEY].isna().any().any() or ops.duplicated(KEY).any():
        raise ValueError("Each event/arm opportunity must be unique and non-null")
    if (
        ops.event.map(lambda value: isinstance(value, (bool, np.bool_))).any()
        or not pd.api.types.is_numeric_dtype(ops.event)
        or not np.isfinite(ops.event.to_numpy(dtype=float)).all()
        or not np.equal(
            ops.event.to_numpy(dtype=float), np.floor(ops.event.to_numpy(dtype=float))
        ).all()
    ):
        raise ValueError("event must be a finite integer ID")
    if not ops.arm.isin(ARMS).all():
        raise ValueError("arm must be A, B, C, or D")
    if not ops.split.isin(("IS", "OOS")).all():
        raise ValueError("split must be IS or OOS")
    if ops.symbol.isna().any() or ops.symbol.astype(str).str.len().eq(0).any():
        raise ValueError("symbol must be present")
    if ops.status.isna().any() or ops.status.astype(str).str.len().eq(0).any():
        raise ValueError("status must be present")
    if not ops.review.map(lambda value: isinstance(value, (bool, np.bool_))).all():
        raise ValueError("review must contain booleans")
    try:
        dates = pd.to_datetime(ops.week_key, format="%Y-%m-%d", errors="raise")
    except (TypeError, ValueError) as exc:
        raise ValueError("week_key must be an ISO NY Monday date") from exc
    if (
        not dates.dt.weekday.eq(0).all()
        or not dates.dt.strftime("%Y-%m-%d").eq(ops.week_key.astype(str)).all()
    ):
        raise ValueError("week_key must be an ISO NY Monday date")

    event_meta = ["symbol", "week_key", "split", "review"]
    if (
        ops.groupby("event", dropna=False)[event_meta]
        .nunique(dropna=False)
        .gt(1)
        .any()
        .any()
    ):
        raise ValueError("Event metadata must be identical across its arms")
    arm_sets = ops.groupby("event", sort=False).arm.agg(
        lambda values: tuple(sorted(values))
    )
    expected_arms = tuple(sorted(ARMS))
    if not arm_sets.map(lambda value: value == expected_arms).all():
        raise ValueError(
            "Each event must have exactly one opportunity for all four arms"
        )

    if led[KEY + ["draw"]].isna().any().any() or led.duplicated(KEY + ["draw"]).any():
        raise ValueError("Each event/arm/draw ledger row must be unique and non-null")
    if (
        led.event.map(lambda value: isinstance(value, (bool, np.bool_))).any()
        or not pd.api.types.is_numeric_dtype(led.event)
        or not np.isfinite(led.event.to_numpy(dtype=float)).all()
        or not np.equal(
            led.event.to_numpy(dtype=float), np.floor(led.event.to_numpy(dtype=float))
        ).all()
    ):
        raise ValueError("ledger event must be a finite integer ID")
    if not led.arm.isin(ARMS).all():
        raise ValueError("ledger arm must be A, B, C, or D")
    if not pd.api.types.is_numeric_dtype(led.draw):
        raise ValueError("draw must be an integer")
    draw_values = led.draw.to_numpy(dtype=float)
    if (
        not np.isfinite(draw_values).all()
        or not np.equal(draw_values, np.floor(draw_values)).all()
        or not np.isin(draw_values, (0, 1, 2)).all()
    ):
        raise ValueError("draw must be 0 for real fills or 1/2 for controls")
    if not led.ambiguous.map(lambda value: isinstance(value, (bool, np.bool_))).all():
        raise ValueError("ambiguous must contain booleans")
    for column in ("gross_r", "fee_r", "net_r", "slip10_r", "expiry_r"):
        values = pd.to_numeric(led[column], errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(values).all():
            raise ValueError(f"{column} must be finite")
        led[column] = values
    led["fund_r"] = pd.to_numeric(led.fund_r, errors="coerce")
    fund_values = led.fund_r.to_numpy(dtype=float)
    if np.isinf(fund_values).any():
        raise ValueError("fund_r must be a signed cost or NaN")
    if (led.slip10_r < 0).any():
        raise ValueError("slip10_r is a non-negative cost")
    if reason_columns:
        for column in reason_columns:
            values = pd.to_numeric(led[column], errors="coerce").to_numpy(dtype=float)
            if not np.isfinite(values).all():
                raise ValueError(f"{column} must be finite when supplied")
            led[column] = values
    np.testing.assert_allclose(
        led.gross_r - led.fee_r,
        led.net_r,
        atol=1e-9,
        rtol=0,
        err_msg="Native net R must equal gross R less fees",
    )

    joined = led.merge(
        ops[KEY + ["status"]],
        on=KEY,
        how="left",
        validate="many_to_one",
        indicator=True,
    )
    if not joined._merge.eq("both").all():
        raise ValueError("Ledger contains an event/arm absent from opportunities")
    if not joined.loc[joined.draw.eq(0), "status"].eq("filled").all():
        raise ValueError("Real ledger rows are only valid for filled opportunities")
    if not joined.loc[joined.draw.gt(0), "status"].eq("filled").all():
        raise ValueError("Random controls are only valid for filled opportunities")
    actual = led[led.draw.eq(0)]
    filled = ops[ops.status.eq("filled")]
    actual_keys = pd.MultiIndex.from_frame(actual[KEY])
    filled_keys = pd.MultiIndex.from_frame(filled[KEY])
    if (
        len(actual_keys) != len(filled_keys)
        or not actual_keys.isin(filled_keys).all()
        or not filled_keys.isin(actual_keys).all()
    ):
        raise ValueError("Every filled opportunity needs exactly one draw-0 execution")
    return ops, led


def attach_ledger(opportunities: pd.DataFrame, ledger: pd.DataFrame) -> pd.DataFrame:
    """Attach actual outcomes and per-fill arithmetic control means to opportunities."""
    ops, led = validate_inputs(opportunities, ledger)
    actual = (
        led[led.draw.eq(0)]
        .drop(columns="draw")
        .rename(
            columns={
                "gross_r": "actual_gross_r",
                "fee_r": "actual_fee_r",
                "net_r": "actual_net_r",
                "slip10_r": "actual_slip10_r",
                "fund_r": "actual_fund_r",
                "ambiguous": "actual_ambiguous",
                "expiry_r": "actual_expiry_r",
            }
        )
    )
    actual = actual.rename(
        columns={"mid_reason": "actual_mid_reason", "opp_reason": "actual_opp_reason"}
    )
    controls = (
        led[led.draw.gt(0)]
        .groupby(KEY, as_index=False)
        .agg(control_mean_r=("net_r", "mean"), control_draws=("draw", "size"))
    )
    result = ops.merge(actual, on=KEY, how="left", validate="one_to_one")
    result = result.merge(controls, on=KEY, how="left", validate="one_to_one")
    filled = result.status.eq("filled")
    result["actual_net_r"] = result.actual_net_r.fillna(0.0)
    result["control_draws"] = result.control_draws.fillna(0).astype(int)
    result["paired_excess_r"] = np.where(
        filled & result.control_mean_r.notna(),
        result.actual_net_r - result.control_mean_r,
        np.nan,
    )
    return result


def _mean_or_nan(values: pd.Series | np.ndarray) -> float:
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    return float(values.mean()) if len(values) else np.nan


def _max_signal_week_drawdown(frame: pd.DataFrame) -> float:
    weekly = frame.groupby("week_key").actual_net_r.sum().sort_index()
    if weekly.empty:
        return 0.0
    curve = np.r_[0.0, weekly.cumsum().to_numpy(dtype=float)]
    return float(np.max(np.maximum.accumulate(curve) - curve))


def metrics(
    frame: pd.DataFrame, arm: str, review: bool, split: str
) -> dict[str, object]:
    """One row of summary metrics; zero-return nonfills remain in the opportunity denominator."""
    part = frame[frame.review.eq(review)]
    if split != "FULL":
        part = part[part.split.eq(split)]
    part = part[part.arm.eq(arm)]
    actual = part[part.status.eq("filled")]
    net = actual.actual_net_r.to_numpy(dtype=float)
    gross = actual.actual_gross_r.to_numpy(dtype=float)
    fees = actual.actual_fee_r.to_numpy(dtype=float)
    n, fills = len(part), len(actual)
    wins, losses = net[net > 0], net[net < 0]
    pos_sum, neg_sum = float(wins.sum()), float(-losses.sum())
    paired = actual[actual.control_mean_r.notna()]
    fund = actual[actual.actual_fund_r.notna()]
    expiry = actual.actual_expiry_r.to_numpy(dtype=float)
    double_touch = actual.actual_ambiguous.to_numpy(dtype=bool)
    if {"actual_mid_reason", "actual_opp_reason"}.issubset(actual.columns):
        expiry_legs = int(
            actual.actual_mid_reason.eq(0).sum() + actual.actual_opp_reason.eq(0).sum()
        )
        expiry_trades = int(
            (actual.actual_mid_reason.eq(0) | actual.actual_opp_reason.eq(0)).sum()
        )
    else:
        expiry_legs = int(actual.actual_expiry_r.ne(0).sum())
        expiry_trades = expiry_legs
    control_rows = int(actual.control_draws.sum())
    return {
        "review": bool(review),
        "review_scope": "observation" if review else "main",
        "split": split,
        "arm": arm,
        "n": int(n),
        "events": int(part.event.nunique()),
        "symbols": int(part.symbol.nunique()),
        "weeks": int(part.week_key.nunique()),
        "fills": int(fills),
        "unfilled": int(n - fills),
        "fill_rate": float(fills / n) if n else np.nan,
        "wins": int((net > 0).sum()),
        "win_rate": float((net > 0).mean()) if fills else np.nan,
        "losses": int((net < 0).sum()),
        "win_loss_ratio": float(wins.mean() / abs(losses.mean()))
        if len(wins) and len(losses)
        else np.nan,
        "gross_mean_r": _mean_or_nan(gross),
        "fee_mean_r": _mean_or_nan(fees),
        "net_mean_r": _mean_or_nan(net),
        "total_net_r": float(net.sum()),
        "net_per_opportunity_r": float(net.sum() / n) if n else np.nan,
        "profit_factor": float(pos_sum / neg_sum) if neg_sum else np.nan,
        "paired_fills": int(len(paired)),
        "control_draws": control_rows,
        "control_mean_r": _mean_or_nan(paired.control_mean_r),
        "paired_excess_mean_r": _mean_or_nan(paired.paired_excess_r),
        "unmatched_fills": int(fills - len(paired)),
        "signal_week_independent_r_drawdown": _max_signal_week_drawdown(part),
        "expiry_legs_n": expiry_legs,
        "expiry_trades_n": expiry_trades,
        "expiry_contribution_total_r": float(expiry.sum()),
        "expiry_contribution_per_opportunity_r": float(expiry.sum() / n)
        if n
        else np.nan,
        "slip10_mean_r": _mean_or_nan(actual.actual_slip10_r),
        "slip10_total_r": float(actual.actual_slip10_r.sum()),
        "net_after_slip_mean_r": _mean_or_nan(
            actual.actual_net_r - actual.actual_slip10_r
        ),
        "funding_covered_n": int(len(fund)),
        "funding_coverage": float(len(fund) / fills) if fills else np.nan,
        "fund_mean_r": _mean_or_nan(fund.actual_fund_r),
        "fund_total_r": float(fund.actual_fund_r.sum()),
        "funded_stress_net_mean_r": _mean_or_nan(
            fund.actual_net_r - fund.actual_slip10_r - fund.actual_fund_r
        ),
        "double_touch_n": int(double_touch.sum()),
        "double_touch_rate": float(double_touch.mean()) if fills else np.nan,
    }


def _bounds(values: np.ndarray, alpha: float = 0.05) -> tuple[float, float]:
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    if not len(values):
        return np.nan, np.nan
    return tuple(map(float, np.quantile(values, [alpha / 2, 1 - alpha / 2])))


def paired_bootstrap(
    frame: pd.DataFrame, *, seed: int = SEED, draws: int = DRAWS
) -> pd.DataFrame:
    """Bootstrap primary-arm differences and matched-control excess by common NY weeks."""
    main = frame[~frame.review]
    rows: list[dict[str, object]] = []
    rng = np.random.default_rng(seed)
    pairs = list(combinations(ARMS, 2))
    for split in SPLITS:
        sample = main if split == "FULL" else main[main.split.eq(split)]
        weeks = sorted(sample.week_key.unique())
        if not weeks:
            continue
        weekly_returns = sample.pivot_table(
            index="week_key",
            columns="arm",
            values="actual_net_r",
            aggfunc="sum",
            fill_value=0,
        ).reindex(index=weeks, columns=ARMS, fill_value=0)
        event_counts = (
            sample.drop_duplicates("event")
            .groupby("week_key")
            .event.size()
            .reindex(weeks, fill_value=0)
            .to_numpy(dtype=float)
        )
        observed = weekly_returns.sum(axis=0).to_numpy(dtype=float) / event_counts.sum()
        weights = rng.multinomial(
            len(weeks), np.full(len(weeks), 1 / len(weeks)), size=draws
        ).astype(float)
        sampled_totals = np.einsum(
            "ij,jk->ik", weights, weekly_returns.to_numpy(dtype=float), optimize=False
        )
        sampled_counts = np.einsum("ij,j->i", weights, event_counts, optimize=False)
        boot_means = sampled_totals / sampled_counts[:, None]
        pair_errors = np.column_stack(
            [
                (boot_means[:, ARMS.index(a)] - boot_means[:, ARMS.index(b)])
                - (observed[ARMS.index(a)] - observed[ARMS.index(b)])
                for a, b in pairs
            ]
        )
        standard_errors = pair_errors.std(axis=0, ddof=1)
        scaled = np.divide(
            np.abs(pair_errors),
            standard_errors,
            out=np.where(np.abs(pair_errors) > 0, np.inf, 0.0),
            where=standard_errors > 0,
        )
        max_t = np.max(scaled, axis=1)
        critical = float(np.quantile(max_t, 0.95))
        for index, (a, b) in enumerate(pairs):
            estimate = float(observed[ARMS.index(a)] - observed[ARMS.index(b)])
            se = float(standard_errors[index])
            rows.append(
                {
                    "review": False,
                    "split": split,
                    "comparison": "arm_difference",
                    "arm_a": a,
                    "arm_b": b,
                    "estimate_r": estimate,
                    "ci95_low": estimate - critical * se,
                    "ci95_high": estimate + critical * se,
                    "familywise": True,
                    "family_size": len(pairs),
                    "weeks": len(weeks),
                    "draws": draws,
                    "valid_draws": draws,
                    "seed": seed,
                }
            )

        for arm in ARMS:
            paired = sample[(sample.arm.eq(arm)) & sample.paired_excess_r.notna()]
            estimate = _mean_or_nan(paired.paired_excess_r)
            if paired.empty:
                lower = upper = np.nan
                valid = 0
            else:
                weekly = paired.groupby("week_key").agg(
                    excess=("paired_excess_r", "sum"), count=("paired_excess_r", "size")
                )
                weekly = weekly.reindex(weeks, fill_value=0)
                weighted = np.einsum(
                    "ij,jk->ik",
                    weights,
                    weekly[["excess", "count"]].to_numpy(dtype=float),
                    optimize=False,
                )
                denom = weighted[:, 1]
                boot_excess = np.divide(
                    weighted[:, 0], denom, out=np.full(draws, np.nan), where=denom > 0
                )
                lower, upper = _bounds(boot_excess)
                valid = int(np.isfinite(boot_excess).sum())
            rows.append(
                {
                    "review": False,
                    "split": split,
                    "comparison": "control_excess",
                    "arm_a": arm,
                    "arm_b": "",
                    "estimate_r": estimate,
                    "ci95_low": lower,
                    "ci95_high": upper,
                    "familywise": False,
                    "family_size": 1,
                    "weeks": len(weeks),
                    "draws": draws,
                    "valid_draws": valid,
                    "seed": seed,
                }
            )
    return pd.DataFrame(rows)


def summarize_frames(
    opportunities: pd.DataFrame,
    ledger: pd.DataFrame,
    *,
    seed: int = SEED,
    draws: int = DRAWS,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the two requested tables without touching experiment files."""
    attached = attach_ledger(opportunities, ledger)
    rows = [
        metrics(attached, arm, review, split)
        for review in (False, True)
        for split in SPLITS
        for arm in ARMS
    ]
    return pd.DataFrame(rows), paired_bootstrap(attached, seed=seed, draws=draws)


def summarize(
    out: Path = OUT, *, seed: int = SEED, draws: int = DRAWS
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read the registered opportunity/ledger parquet inputs and write the summaries."""
    opportunities = pd.read_parquet(out / "opportunities_632.parquet")
    ledger = pd.read_parquet(out / "ledger_632.parquet")
    summary, paired = summarize_frames(opportunities, ledger, seed=seed, draws=draws)
    summary.to_csv(out / "summary_632.csv", index=False, float_format="%.9f")
    paired.to_csv(out / "paired_632.csv", index=False, float_format="%.9f")
    return summary, paired


if __name__ == "__main__":
    summarize()
