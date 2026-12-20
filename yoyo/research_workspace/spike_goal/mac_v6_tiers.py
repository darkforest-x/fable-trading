"""Regrade the registered V6 historical account grids without rerunning them.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_tiers <empty directory>

This report only reads hash-pinned historical outputs. It applies the Owner's
four tier rules to the six registered grids, carries forward their stored
chronological fold choices, and keeps cross-window counts on identical keys.
It does not select parameters, regenerate accounts, or create forward evidence.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping

from . import mac_v6_prior_grid as prior_selection
from . import mac_v6_risk as risk


MODULE = "yoyo.research_workspace.spike_goal.mac_v6_tiers"
OUTPUT = "okx26-mac-v6-tiers.json.gz"
CLOCKS = ("all", "matched", "random1", "random2")
WINDOW_ORDER = ("prior", "winter", "summer", "preceding", "primary", "recent")
NON_OVERLAPPING_WINDOWS = ("prior", "winter", "summer", "preceding", "primary")
FOLD_NAMES = ("preceding", "primary", "recent")
V5_ID = "8/8@2x1"
V5_GRID_KEY = "2x1"
FOCUS_ID = "4/8@2x7"
TIERS = ("basic", "stable", "advanced", "challenge")

# Expected result artifact digests, taken from artifacts/registry.yaml. The
# first group deliberately combines prior-grid's prior window with fractions'
# five later windows; prior-grid is a common input, not a seventh strategy.
ARCHIVES = {
    "prior_grid": (
        "exp-spike-mac-v6-prior-grid-okx26-20261220-v1",
        "okx26-mac-v6-prior-grid.json.gz",
        "ac940d16890d1a613c6a28f3e77d031de4bff8584ed9daf1ce8c1ba44fab2dc3",
    ),
    "fractions": (
        "exp-spike-mac-v6-fractions-okx26-20261220-v1",
        "okx26-mac-v6-fractions.json.gz",
        "dd3f895f4a6696811cfeef2bc4d2d161d54ff42dbfcc2569f145357d51a5d9aa",
    ),
    "joint_grid": (
        "exp-spike-mac-v6-joint-grid-okx26-20261220-v1",
        "okx26-mac-v6-joint-grid.json.gz",
        "a79fbf95e7eaa6b4df5aa4d7d918d0631406159173a423a088734d6f79db0f54",
    ),
    "opposite_grid": (
        "exp-spike-mac-v6-opposite-grid-okx26-20261220-v1",
        "okx26-mac-v6-opposite-grid.json.gz",
        "e9c55cfff3034c6b3b9bbb0def19ddcc6475e5270997d29a67cdc30417290203",
    ),
    "room_grid": (
        "exp-spike-mac-v6-room-grid-okx26-20261220-v1",
        "okx26-mac-v6-room-grid.json.gz",
        "8aa620bab998cdffd044231ac06f9db18134eb6a3bb858bfe696e00099f72f4d",
    ),
    "support_grid": (
        "exp-spike-mac-v6-support-grid-okx26-20261220-v1",
        "okx26-mac-v6-support-grid.json.gz",
        "325ff68de008c944ead9165393d08c73841eb5a482202173a7d70c20e4b37c21",
    ),
    "week_cross_grid": (
        "exp-spike-mac-v6-week-cross-grid-okx26-20261220-v1",
        "okx26-mac-v6-week-cross-grid.json.gz",
        "feff4e29e843d73ad2d7de90061e12eb54199197e8d4d81cfcecbf6bb132e88a",
    ),
    "strict_v5_grid": (
        "exp-spike-mac-v6-risk-okx26-20261220-v1",
        "okx26-mac-v6-risk.json.gz",
        risk.FIXED_SHA,
    ),
}

GROUP_INPUTS = {
    "fractions": ("prior_grid", "fractions"),
    "joint_grid": ("joint_grid",),
    "opposite_grid": ("opposite_grid",),
    "room_grid": ("room_grid",),
    "support_grid": ("support_grid",),
    "week_cross_grid": ("week_cross_grid",),
}

TIER_RULES = {
    "basic": "all and matched end strictly exceed 1000; matched strictly exceeds both random controls",
    "stable": "all end is at least 10000 and all max_dd is at most 0.30",
    "advanced": "all end is at least 30000 and all max_dd is at most 0.40",
    "challenge": "all end is strictly above 100000 and all max_dd is strictly below 0.501",
}


def _account_fields(account: Mapping[str, Any], label: str) -> tuple[float, float, bool]:
    """Validate and return equity, drawdown, and solvency for one clock."""
    try:
        end = float(account["end"])
        max_dd = float(account["max_dd"])
        insolvent = account["insolvent"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Malformed {label} account") from exc
    if not isinstance(insolvent, bool):
        raise ValueError(f"{label}.insolvent must be a boolean")
    if not math.isfinite(end) or not math.isfinite(max_dd) or not 0.0 <= max_dd <= 1.0:
        raise ValueError(f"Non-finite or invalid {label} account metrics")
    return end, max_dd, insolvent


def grade(group: Mapping[str, Mapping[str, Any]]) -> dict[str, bool]:
    """Apply the four independent Owner-approved tiers to one setting/window.

    ``group`` has one account for each of ``all``, ``matched``, ``random1`` and
    ``random2``. End equity is net of the account's recorded costs. The basic
    rule requires solvent original and paired accounts; randomized controls
    remain valid comparisons even if a control account is insolvent.
    """
    if set(group) != set(CLOCKS):
        raise ValueError(f"Expected exactly these clocks: {CLOCKS}")
    metrics = {clock: _account_fields(group[clock], clock) for clock in CLOCKS}
    all_end, all_dd, all_insolvent = metrics["all"]
    matched_end, _, matched_insolvent = metrics["matched"]
    random1_end = metrics["random1"][0]
    random2_end = metrics["random2"][0]
    return {
        "basic": bool(
            not all_insolvent
            and not matched_insolvent
            and all_end > 1000.0
            and matched_end > 1000.0
            and matched_end > random1_end
            and matched_end > random2_end
        ),
        "stable": bool(not all_insolvent and all_end >= 10000.0 and all_dd <= 0.30),
        "advanced": bool(not all_insolvent and all_end >= 30000.0 and all_dd <= 0.40),
        "challenge": bool(not all_insolvent and all_end > 100000.0 and all_dd < 0.501),
    }


def _parse_setting(config_id: str) -> dict[str, Any]:
    try:
        fraction, capacity = config_id.split("@", 1)
        slots_text, scale_text = capacity.split("x", 1)
        slots = 0 if slots_text == "unlimited" else int(slots_text)
        scale = int(scale_text)
        eighths = risk.EIGHTHS[fraction]
    except (ValueError, KeyError) as exc:
        raise ValueError(f"Invalid V6 setting id: {config_id}") from exc
    return {
        "config_id": config_id,
        "first_entry_fraction": fraction,
        "first_entry_eighths": eighths,
        "slots": slots,
        "scale": scale,
    }


def expected_config_ids() -> tuple[str, ...]:
    ids = []
    for fraction in risk.EIGHTHS:
        for slots in risk.src.LIMITS:
            for scale in risk.SCALES:
                ids.append(f"{fraction}@{risk.identifier(slots, scale)}")
    return tuple(ids)


def _metric_signature(account: Mapping[str, Any]) -> tuple[Any, ...]:
    """Fields shared by account summaries, fold receipts, and baseline refs."""
    fields = ("end", "max_dd", "insolvent", "maximum_nominal", "trades", "win", "turnover", "components")
    return tuple(account.get(field) for field in fields)


def _account_summary(account: Mapping[str, Any]) -> dict[str, Any]:
    """Keep equity, cost attribution, drawdown, and nominal exposure queryable."""
    end, max_dd, insolvent = _account_fields(account, "account")
    summary = {
        "end": end,
        "net_profit": end - 1000.0,
        "max_dd": max_dd,
        "insolvent": insolvent,
    }
    for field in ("maximum_nominal", "trades", "win", "turnover", "components"):
        if field in account:
            summary[field] = account[field]
    if isinstance(account.get("stress"), Mapping):
        summary["stress_max_dd"] = account["stress"].get("max_dd")
    if isinstance(account.get("intrabar"), Mapping):
        summary["stress_max_dd"] = account["intrabar"].get("wick_dd")
    return summary


def tier_counts(grades: Mapping[str, Mapping[str, bool]]) -> dict[str, dict[str, Any]]:
    """Count each independent tier and its same-window intersection with basic."""
    if not grades:
        raise ValueError("Cannot summarize an empty setting set")
    if any(set(value) != set(TIERS) for value in grades.values()):
        raise ValueError("Every setting must have all four tier booleans")
    result = {}
    for tier in TIERS:
        passed = sorted(key for key, value in grades.items() if value[tier])
        with_basic = sorted(
            key for key, value in grades.items() if value[tier] and value["basic"]
        )
        result[tier] = {
            "count": len(passed),
            "config_ids": passed,
            "also_basic_count": len(with_basic),
            "also_basic_config_ids": with_basic,
        }
    return result


def cross_window_counts(
    grades_by_window: Mapping[str, Mapping[str, Mapping[str, bool]]],
    windows: tuple[str, ...],
) -> dict[str, dict[str, Any]]:
    """Count exact config-id intersections across the requested windows."""
    if not windows or any(window not in grades_by_window for window in windows):
        raise ValueError("All requested windows must have setting grades")
    key_sets = [set(grades_by_window[window]) for window in windows]
    if any(keys != key_sets[0] for keys in key_sets[1:]):
        raise ValueError("Cannot cross-summarize grids with different setting ids")
    result = {}
    for tier in TIERS:
        passing = sorted(
            key
            for key in key_sets[0]
            if all(grades_by_window[window][key][tier] for window in windows)
        )
        with_basic = sorted(
            key
            for key in key_sets[0]
            if all(
                grades_by_window[window][key][tier]
                and grades_by_window[window][key]["basic"]
                for window in windows
            )
        )
        result[tier] = {
            "count": len(passing),
            "config_ids": passing,
            "also_basic_count": len(with_basic),
            "also_basic_config_ids": with_basic,
        }
    return result


def _read_archive(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    experiment_id, filename, expected_sha = ARCHIVES[name]
    path = risk.p.ROOT / experiment_id / filename
    data = risk.p.archive(path, expected_sha)
    return data, {
        "experiment_id": experiment_id,
        "path": str(path.relative_to(risk.p.ROOT.parent.parent)),
        "sha256": expected_sha,
        "size_bytes": path.stat().st_size,
    }


def _merge_original(prior_grid: Mapping[str, Any], fractions: Mapping[str, Any]) -> dict[str, Any]:
    prior_periods = prior_grid["periods"]
    fraction_periods = fractions["periods"]
    if set(prior_periods) != {"prior"}:
        raise ValueError("prior-grid must supply exactly the prior window")
    if set(fraction_periods) != {"winter", "summer", "preceding", "primary", "recent"}:
        raise ValueError("fractions must supply exactly its five registered windows")
    return {**prior_periods, **fraction_periods}


def _validate_metadata(archives: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    canonical_windows = archives["prior_grid"]["windows"]
    expected_ids = set(expected_config_ids())
    expected_slots = list(risk.src.LIMITS)
    expected_scales = list(risk.SCALES)
    expected_fractions = risk.EIGHTHS
    reference_runtime = archives["prior_grid"].get("runtime")
    reference_versions = archives["prior_grid"].get("versions")
    reference_costs = archives["prior_grid"].get("costs")
    archive_metadata = {}

    for name, data in archives.items():
        window_names = set(data.get("windows", {}))
        expected_window_names = (
            set(WINDOW_ORDER[1:])
            if name in ("strict_v5_grid", "fractions")
            else set(WINDOW_ORDER)
        )
        if window_names != expected_window_names:
            raise ValueError(f"Historical window coverage mismatch in {name}")
        if any(data["windows"][window] != canonical_windows[window] for window in window_names):
            raise ValueError(f"Historical window boundary mismatch in {name}")
        if data.get("costs") != reference_costs:
            raise ValueError(f"Cost definition mismatch in {name}")
        if data.get("versions") != reference_versions:
            raise ValueError(f"Runtime versions mismatch in {name}")
        account_risk = data.get("risk", data.get("reference_risk"))
        if account_risk != [1000.0, 2, 0.01, 0.75]:
            raise ValueError(f"V6 reference risk mismatch in {name}")
        if data.get("target") != 100_000.0 or data.get("max_dd") != 0.501:
            raise ValueError(f"V6 challenge thresholds mismatch in {name}")
        if name in ("strict_v5_grid", "fractions"):
            if data.get("slots") != expected_slots or data.get("scales") != expected_scales:
                raise ValueError(f"Seat or scale grid mismatch in {name}")
        if name == "fractions" and data.get("eighths") != expected_fractions:
            raise ValueError("Opening-fraction grid mismatch")
        if data.get("runtime") != reference_runtime:
            raise ValueError(f"Evaluation runtime mismatch in {name}")
        archive_metadata[name] = {
            "window_names": [window for window in WINDOW_ORDER if window in window_names],
            "risk": account_risk,
            "target": data["target"],
            "max_dd": data["max_dd"],
            "costs": data["costs"],
            "versions": data["versions"],
            "runtime": data["runtime"],
            "slots": data.get("slots"),
            "scales": data.get("scales"),
            "eighths": data.get("eighths"),
        }

    return {
        "windows": canonical_windows,
        "config_ids": sorted(expected_ids),
        "setting_count_per_grid": len(expected_ids),
        "clock_labels": list(CLOCKS),
        "runtime": reference_runtime,
        "costs": reference_costs,
        "archive_metadata": archive_metadata,
    }


def _validate_periods(
    name: str,
    periods: Mapping[str, Any],
    expected_ids: set[str],
) -> None:
    if set(periods) != set(WINDOW_ORDER):
        raise ValueError(f"{name} does not contain exactly six historical windows")
    for window in WINDOW_ORDER:
        clocks = periods[window]
        if set(clocks) != set(CLOCKS):
            raise ValueError(f"{name}/{window} does not contain the four registered clocks")
        for clock in CLOCKS:
            accounts = clocks[clock]
            if set(accounts) != expected_ids:
                raise ValueError(f"{name}/{window}/{clock} does not contain exactly 800 settings")
            for config_id, account in accounts.items():
                config = _parse_setting(config_id)
                if (account.get("slots"), account.get("scale")) != (config["slots"], config["scale"]):
                    raise ValueError(f"Stored config metadata differs for {name}/{window}/{clock}/{config_id}")
                _account_fields(account, f"{name}/{window}/{clock}/{config_id}")


def _grade_window(accounts: Mapping[str, Mapping[str, Any]]) -> dict[str, bool]:
    return grade({clock: accounts[clock] for clock in CLOCKS})


def _validate_fold_history(
    group_name: str,
    folds: Mapping[str, Mapping[str, Any]],
    periods: Mapping[str, Any],
    windows: Mapping[str, list[int]],
) -> dict[str, Any]:
    if set(folds) != set(FOLD_NAMES):
        raise ValueError(f"{group_name} must preserve three stored chronological folds")
    selected = {}
    config_ids = []
    for fold_name in FOLD_NAMES:
        fold = folds[fold_name]
        history = list(fold["history"])
        cutoff = int(fold["cutoff"])
        first_signal = int(fold["first_signal"])
        fold_start, fold_end = windows[fold_name]
        if fold_name in history or not history:
            raise ValueError(f"Invalid fold history for {group_name}/{fold_name}")
        if any(int(windows[name][1]) > fold_start for name in history):
            raise ValueError(f"Fold {group_name}/{fold_name} reads an incomplete or overlapping window")
        if cutoff != max(int(windows[name][1]) for name in history):
            raise ValueError(f"Fold cutoff differs from stored history for {group_name}/{fold_name}")
        if not cutoff <= first_signal < fold_end or first_signal < fold_start:
            raise ValueError(f"Fold first signal falls outside its chronological boundary")

        recomputed = prior_selection.select(
            {name: periods[name] for name in history},
            windows,
            fold_name,
            first_signal,
        )
        config_id = fold["key"]
        if recomputed["key"] != config_id:
            raise ValueError(f"Stored fold key differs from as-of selection for {group_name}/{fold_name}")
        if config_id not in periods[fold_name]["all"]:
            raise ValueError(f"Fold key missing from {group_name}/{fold_name}")
        config_ids.append(config_id)
        outcomes = {}
        for clock in CLOCKS:
            account = periods[fold_name][clock][config_id]
            recorded = fold["outcomes"][clock]
            if _metric_signature(recorded) != _metric_signature(account):
                raise ValueError(f"Stored fold outcome differs from account grid: {group_name}/{fold_name}/{clock}")
            outcomes[clock] = _account_summary(account)
        selected[fold_name] = {
            "history": history,
            "cutoff": cutoff,
            "first_signal": first_signal,
            "config": _parse_setting(config_id),
            "outcomes": outcomes,
        }
    return {
        "selected": selected,
        "selected_config_ids": config_ids,
        "same_config_selected_all_three_times": len(set(config_ids)) == 1,
    }


def _strict_v5_accounts(
    archives: Mapping[str, Mapping[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    v5_grid = archives["strict_v5_grid"]["periods"]
    prior_grid = archives["prior_grid"]["periods"]
    result = {}
    for window in WINDOW_ORDER:
        result[window] = {}
        for clock in CLOCKS:
            if window == "prior":
                account = prior_grid["prior"][clock][V5_ID]
            else:
                account = v5_grid[window][clock][V5_GRID_KEY]
            result[window][clock] = _account_summary(account)

    # The reused 8/8 opening fraction is the strict V5 sizing key on every
    # original window. Check every clock against the immutable original grid.
    fractions = archives["fractions"]["periods"]
    for window in WINDOW_ORDER[1:]:
        for clock in CLOCKS:
            fraction_account = fractions[window][clock][V5_ID]
            baseline_account = v5_grid[window][clock][V5_GRID_KEY]
            if _metric_signature(fraction_account) != _metric_signature(baseline_account):
                raise ValueError(f"Fractions V5 reference differs from original grid at {window}/{clock}")
    return result


def _selector_source_hashes(prior_grid: Mapping[str, Any]) -> dict[str, str]:
    """Pin the current as-of selector to the code recorded by prior-grid."""
    sources = prior_grid.get("sources", {})
    result = {}
    for path in (Path(prior_selection.__file__), Path(risk.__file__)):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if sources.get(path.name) != digest:
            raise ValueError(f"Selector source differs from hash-pinned prior-grid: {path.name}")
        result[path.name] = digest
    return result


def _period_detail(
    periods: Mapping[str, Any],
    strict_v5: Mapping[str, Mapping[str, Mapping[str, Any]]],
    expected_ids: set[str],
) -> tuple[dict[str, Any], dict[str, dict[str, dict[str, bool]]]]:
    period_output = {}
    grade_matrix = {}
    for window in WINDOW_ORDER:
        grade_matrix[window] = {}
        settings = {}
        for config_id in sorted(expected_ids):
            clock_accounts = periods[window]
            tiers = _grade_window({clock: clock_accounts[clock][config_id] for clock in CLOCKS})
            grade_matrix[window][config_id] = tiers
            settings[config_id] = {
                "configuration": _parse_setting(config_id),
                "tiers": tiers,
                "accounts": {
                    clock: _account_summary(clock_accounts[clock][config_id])
                    for clock in CLOCKS
                },
            }
        period_output[window] = {
            "settings": settings,
            "tier_summary": tier_counts(grade_matrix[window]),
            "strict_v5": {
                "accounts": strict_v5[window],
                "tiers": grade(strict_v5[window]),
            },
        }
    return period_output, grade_matrix


def _load_and_build() -> dict[str, Any]:
    archives: dict[str, dict[str, Any]] = {}
    inputs = {}
    for name in ARCHIVES:
        archives[name], inputs[name] = _read_archive(name)
    metadata = _validate_metadata(archives)
    selector_sources = _selector_source_hashes(archives["prior_grid"])
    expected_ids = set(expected_config_ids())
    windows = metadata["windows"]
    strict_v5 = _strict_v5_accounts(archives)

    groups = {}
    for group_name, archive_names in GROUP_INPUTS.items():
        if group_name == "fractions":
            periods = _merge_original(archives["prior_grid"], archives["fractions"])
            folds = archives["prior_grid"]["folds"]
        else:
            source = archives[archive_names[0]]
            periods = source["periods"]
            folds = source["folds"]
        _validate_periods(group_name, periods, expected_ids)
        fold_output = _validate_fold_history(group_name, folds, periods, windows)
        period_output, grade_matrix = _period_detail(periods, strict_v5, expected_ids)
        groups[group_name] = {
            "input_archives": list(archive_names),
            "folds": fold_output,
            "periods": period_output,
            "cross_window": {
                "same_config_nonoverlapping_5": {
                    "windows": list(NON_OVERLAPPING_WINDOWS),
                    "tiers": cross_window_counts(grade_matrix, NON_OVERLAPPING_WINDOWS),
                },
                "same_config_all_6": {
                    "windows": list(WINDOW_ORDER),
                    "tiers": cross_window_counts(grade_matrix, WINDOW_ORDER),
                },
            },
            "focus_config": {
                "config_id": FOCUS_ID,
                "windows": {
                    window: period_output[window]["settings"][FOCUS_ID]
                    for window in WINDOW_ORDER
                },
            },
        }

    return {
        "schema_version": 1,
        "experiment_id": "exp-spike-mac-v6-tiers-okx26-20261220-v1",
        "created_from": "hash-pinned registered artifacts; no account replay",
        "inputs": inputs,
        "builder": {
            "module": MODULE,
            "sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "selector_source_hashes": selector_sources,
        },
        "evaluation_scope": {
            "historical_only": True,
            "independent_forward": False,
            "actual_fill_validation": False,
            "new_backtests": False,
            "configuration_selection": False,
            "cross_window_method": "intersect the same stored config_id; never splice different ids",
            "drawdown_measure": "stored five-minute max_dd; wick stress remains separately queryable when present",
            "maximum_nominal_definition": "preserved source maximum_nominal account-equity multiple",
        },
        "rules": {
            "starting_equity": 1000.0,
            "tiers": TIER_RULES,
            "all_tiers_are_independent": True,
            "also_report_intersection_with_basic": True,
        },
        "metadata": metadata,
        "strict_v5_baseline": {
            "source_archive": "strict_v5_grid",
            "config_id": V5_ID,
            "windows": {
                window: {
                    "accounts": strict_v5[window],
                    "tiers": grade(strict_v5[window]),
                }
                for window in WINDOW_ORDER
            },
        },
        "groups": groups,
    }


def main(root: Path) -> Path:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    if any(root.iterdir()):
        raise FileExistsError(f"Output directory must be empty: {root}")
    result = _load_and_build()
    target = root / OUTPUT
    with target.open("xb") as stream:
        stream.write(risk.c.pack(result))
    return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: python -m {MODULE} <empty directory>")
    print(main(Path(sys.argv[1])))
