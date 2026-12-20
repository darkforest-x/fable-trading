import pytest

from yoyo.research_workspace.spike_goal import mac_v6_minute_order as study

U = study.MINUTE
BAR = [103., 102., 104., 103.]
LOW = [103., 99., 104., 103.]
HIGH = [103., 102., 111., 103.]
BOTH = [103., 99., 111., 103.]


def inspect(values, side=1, width=1, end=5):
    rows = {i*width*U: bar for i, bar in enumerate(values)}
    if side == -1:
        rows = {i: [200-op, 200-hi, 200-lo, 200-close] for i, (op, lo, hi, close) in rows.items()}
    q = dict(time=end*U, side=side, targets=[100+side*10, None], protected_fill=100.)
    return study.order(q, rows, width*U)


@pytest.mark.parametrize("side", [-1, 1])
def test_require_strict_separation_for_order_labels(side):
    assert inspect([LOW, BAR, HIGH, HIGH, BAR], side)["status"] == "only_before"
    assert inspect([LOW, BAR, HIGH, LOW, BAR], side)["status"] == "after"
    assert inspect([LOW, BAR, BOTH, HIGH, BAR], side)["status"] == "undetermined"
    assert inspect([BAR, BAR, HIGH, HIGH, BAR], side)["status"] == "inconsistent"


def test_straddling_extreme_is_only_possible_in_either_m5_without_endpoint():
    first = inspect([HIGH, BAR, LOW, BAR, BAR], width=2)
    second = inspect([BAR, BAR, HIGH, BAR, LOW], width=2, end=10)
    assert first["possible"]["protection"] == [4*U] and not first["certain"]["protection"]
    assert second["possible"]["target"] == [4*U] and not second["certain"]["target"]
    assert first["status"] == second["status"] == "undetermined"
    at_open = inspect([HIGH, BAR, [99., 99., 103., 103.], BAR, BAR], width=2)
    assert at_open["status"] == "after"


def test_aligned_aggregate_is_necessary_but_insufficient():
    coarse = {0: LOW, 5*U: HIGH}
    fine = {i*2*U: bar for i, bar in enumerate([LOW, BAR, BAR, HIGH, BAR])}
    assert study.compatible(coarse, fine, 2*U)
    fine[0], fine[6*U] = fine[6*U], fine[0]
    assert not study.compatible(coarse, fine, 2*U)
    assert study.window(5*U, 2*U) == study.window(10*U, 2*U) == (0, 10*U)
    assert study.window(10*U, U) == (5*U, 10*U)


def test_missing_minutes_do_not_get_filled_or_rescaled():
    result = study.inspect(dict(time=5*U), {i*U: LOW for i in range(1, 5)}, U)
    assert result == dict(status="missing", absent=[0])
    with pytest.raises(ValueError):
        study.validate([105., 109., 110., 110.])
