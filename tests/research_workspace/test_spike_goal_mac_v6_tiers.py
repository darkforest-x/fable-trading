"""Synthetic contract tests for the read-only V6 tier grader."""

import pytest

from yoyo.research_workspace.spike_goal.mac_v6_tiers import (
    ARCHIVES,
    CLOCKS,
    FOLD_NAMES,
    WINDOW_ORDER,
    _parse_setting,
    _validate_fold_history,
    _validate_metadata,
    cross_window_counts,
    expected_config_ids,
    grade,
    tier_counts,
)


def account(end, max_dd=0.2, insolvent=False):
    return {"end": end, "max_dd": max_dd, "insolvent": insolvent}


def graded(basic, stable=False, advanced=False, challenge=False):
    return {
        "basic": basic,
        "stable": stable,
        "advanced": advanced,
        "challenge": challenge,
    }


def test_basic_uses_strict_profit_and_control_comparisons():
    passing = {
        "all": account(1000.01),
        "matched": account(1000.02),
        "random1": account(1000.01),
        "random2": account(999.99),
    }
    assert grade(passing)["basic"] is True

    equal_control = {**passing, "random1": account(1000.02)}
    assert grade(equal_control)["basic"] is False

    no_original_profit = {**passing, "all": account(1000.0)}
    assert grade(no_original_profit)["basic"] is False

    insolvent_pair = {**passing, "matched": account(1000.02, insolvent=True)}
    assert grade(insolvent_pair)["basic"] is False


def test_performance_tiers_have_independent_exact_boundaries():
    controls_beat_pair = {
        "all": account(10000.0, 0.30),
        "matched": account(1000.0),
        "random1": account(1200.0),
        "random2": account(1100.0),
    }
    result = grade(controls_beat_pair)
    assert result == {
        "basic": False,
        "stable": True,
        "advanced": False,
        "challenge": False,
    }

    assert grade({
        "all": account(30000.0, 0.40),
        "matched": account(1000.0),
        "random1": account(900.0),
        "random2": account(800.0),
    })["advanced"] is True

    at_challenge_equity = {
        "all": account(100000.0, 0.50),
        "matched": account(1000.0),
        "random1": account(900.0),
        "random2": account(800.0),
    }
    assert grade(at_challenge_equity)["challenge"] is False

    at_challenge_drawdown = {**at_challenge_equity, "all": account(100000.01, 0.501)}
    assert grade(at_challenge_drawdown)["challenge"] is False

    below_drawdown_cap = {**at_challenge_equity, "all": account(100000.01, 0.500999)}
    assert grade(below_drawdown_cap)["challenge"] is True


def test_insolvent_original_cannot_pass_any_return_tier():
    result = grade({
        "all": account(150000.0, 0.2, insolvent=True),
        "matched": account(150000.0, 0.2),
        "random1": account(1000.0),
        "random2": account(900.0),
    })
    assert result == {
        "basic": False,
        "stable": False,
        "advanced": False,
        "challenge": False,
    }


def test_grade_rejects_incomplete_or_non_boolean_account_rows():
    with pytest.raises(ValueError, match="exactly these clocks"):
        grade({"all": account(1200.0)})

    malformed = {
        "all": account(1200.0),
        "matched": account(1200.0),
        "random1": account(900.0),
        "random2": {"end": 800.0, "max_dd": 0.2, "insolvent": 0},
    }
    with pytest.raises(ValueError, match="must be a boolean"):
        grade(malformed)


def test_expected_parameter_grid_keeps_all_800_config_ids():
    ids = expected_config_ids()
    assert len(ids) == 800
    assert len(set(ids)) == 800
    assert "4/8@2x7" in ids
    assert "8/8@unlimitedx20" in ids


def test_tier_counts_keep_independent_and_basic_intersection_ids():
    result = tier_counts({
        "4/8@2x7": graded(True, True),
        "2/8@2x19": graded(False, True, True),
    })
    assert result["stable"]["config_ids"] == ["2/8@2x19", "4/8@2x7"]
    assert result["stable"]["also_basic_config_ids"] == ["4/8@2x7"]
    assert result["advanced"]["config_ids"] == ["2/8@2x19"]
    assert result["advanced"]["also_basic_count"] == 0


def test_cross_window_counts_intersect_identical_config_ids_only():
    windows = {
        "prior": {
            "2/8@2x19": graded(False, True),
            "4/8@2x7": graded(True, False),
        },
        "winter": {
            "2/8@2x19": graded(False, False),
            "4/8@2x7": graded(True, True),
        },
    }
    result = cross_window_counts(windows, ("prior", "winter"))
    assert result["stable"]["count"] == 0
    assert result["stable"]["config_ids"] == []
    assert result["basic"]["config_ids"] == ["4/8@2x7"]
    assert result["basic"]["also_basic_config_ids"] == ["4/8@2x7"]


def test_cross_window_counts_reject_different_grid_keys():
    windows = {
        "prior": {"4/8@2x7": graded(True)},
        "winter": {"2/8@2x19": graded(True)},
    }
    with pytest.raises(ValueError, match="different setting ids"):
        cross_window_counts(windows, ("prior", "winter"))


def test_metadata_validation_allows_registered_five_and_six_window_sources():
    canonical = {window: [index * 10, (index + 1) * 10] for index, window in enumerate(WINDOW_ORDER)}
    archives = {}
    for name in ARCHIVES:
        windows = dict(canonical)
        if name in ("strict_v5_grid", "fractions"):
            windows.pop("prior")
        archives[name] = {
            "windows": windows,
            "costs": [0.0002, 0.0005, 0.0005],
            "versions": ["3.12.12", "2.5.3", "3.0.5", "1.231.0"],
            "runtime": ["3.12.12", "1.2.3", "4.5.6", "7.8.9"],
            "risk": [1000.0, 2, 0.01, 0.75],
            "reference_risk": [1000.0, 2, 0.01, 0.75],
            "target": 100000.0,
            "max_dd": 0.501,
        }
    archives["strict_v5_grid"].pop("risk")
    archives["strict_v5_grid"]["slots"] = [2, 4, 6, 10, 0]
    archives["strict_v5_grid"]["scales"] = list(range(1, 21))
    archives["fractions"]["slots"] = [2, 4, 6, 10, 0]
    archives["fractions"]["scales"] = list(range(1, 21))
    archives["fractions"]["eighths"] = {f"{value}/8": value for value in range(1, 9)}

    result = _validate_metadata(archives)
    assert result["windows"] == canonical
    assert result["archive_metadata"]["strict_v5_grid"]["window_names"] == list(WINDOW_ORDER[1:])
    assert result["archive_metadata"]["fractions"]["window_names"] == list(WINDOW_ORDER[1:])
    assert result["archive_metadata"]["prior_grid"]["window_names"] == list(WINDOW_ORDER)
    for key, value in (("risk", [2000.0, 2, 0.01, 0.75]), ("target", 99999), ("max_dd", 0.5)):
        changed = dict(archives, joint_grid={**archives["joint_grid"], key: value})
        with pytest.raises(ValueError, match="mismatch in joint_grid"):
            _validate_metadata(changed)


def test_fold_history_reselects_stored_key_from_only_three_prior_windows():
    from yoyo.research_workspace.spike_goal import mac_v6_prior_grid

    ids = expected_config_ids()
    periods = {}
    for window in WINDOW_ORDER:
        periods[window] = {}
        for clock in CLOCKS:
            periods[window][clock] = {}
            for index, config_id in enumerate(ids):
                config = _parse_setting(config_id)
                end = 1000.0 + (10.0 if config_id == "4/8@2x7" else (index % 3))
                periods[window][clock][config_id] = {
                    "end": end,
                    "max_dd": 0.1,
                    "insolvent": False,
                    "slots": config["slots"],
                    "scale": config["scale"],
                }
    windows = {
        "prior": [0, 10],
        "winter": [10, 20],
        "summer": [20, 30],
        "preceding": [30, 40],
        "primary": [40, 50],
        "recent": [41, 51],
    }
    histories = {
        "preceding": ["prior", "winter", "summer"],
        "primary": ["winter", "summer", "preceding"],
        "recent": ["winter", "summer", "preceding"],
    }
    folds = {}
    for name in FOLD_NAMES:
        first_signal = windows[name][0] + 1
        selected = mac_v6_prior_grid.select(
            {window: periods[window] for window in histories[name]},
            windows,
            name,
            first_signal,
        )
        key = selected["key"]
        folds[name] = {
            "history": histories[name],
            "cutoff": selected["cutoff"],
            "first_signal": first_signal,
            "key": key,
            "outcomes": {clock: periods[name][clock][key] for clock in CLOCKS},
        }

    result = _validate_fold_history("synthetic", folds, periods, windows)
    assert result["selected_config_ids"] == [folds[name]["key"] for name in FOLD_NAMES]
    assert result["same_config_selected_all_three_times"] is True

    corrupted = {**folds, "preceding": {**folds["preceding"], "key": "8/8@2x1"}}
    with pytest.raises(ValueError, match="differs from as-of selection"):
        _validate_fold_history("synthetic", corrupted, periods, windows)
