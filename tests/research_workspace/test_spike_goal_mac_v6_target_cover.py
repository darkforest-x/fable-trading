import json
import subprocess

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_target_cover as study


def test_fee_inclusive_equality_on_identical_limits_without_tolerance():
    assert study.coverage(1, 99.98, 98.9802, 101.299, 101.299)["keep"]
    assert not study.coverage(1, 99.98, 98.9802, 101.29899999, 101.299)["keep"]


def test_both_halves_count_and_short_ordering_is_reversed():
    long = study.coverage(1, 100., 99., 100.1, 103.)
    assert long["keep"] and long["gain"] == pytest.approx(1.55-.1-.02031)
    assert long["loss"] == pytest.approx(1.199)
    short = study.coverage(-1, 100., 101., 99.9, 97.)
    assert short["keep"] and short["gain"] == pytest.approx(1.55-.1-.01969)
    assert short["loss"] == pytest.approx(1.201)
    assert not study.coverage(-1, 100., 101., 99., 99.)["keep"]


@pytest.mark.parametrize("side, stop, far", [(1, 99., None), (1, 99., 100.), (1, 101., 103.),
                                             (-1, 102., 99.), (0, 98., 103.)])
def test_invalid_or_missing_native_levels_fail_closed(side, stop, far):
    with pytest.raises(ValueError):
        study.coverage(side, 100., stop, 101., far)


def test_swift_matches_equality_and_directional_near_misses(tmp_path):
    examples = [(1, 99.98, 98.9802, 101.299, 101.299),
                (1, 99.98, 98.9802, 101.29899999, 101.299),
                (-1, 100., 101., 99., 99.), (-1, 100., 101., 99., 97.)]
    rows = [study.coverage(*v) for v in examples]
    packet = json.dumps([v["message"] for v in rows]).encode()
    assert json.loads(subprocess.check_output([study.build(tmp_path)], input=packet)) == [True, False, False, True]
