"""The contact decision must not depend on the delayed entry quote."""

import numpy as np

from yoyo.research_workspace.spike_goal import m1d_early_touch as t


def test_fixed_calendar_and_single_change():
    cfg = t.config()
    assert len(cfg["dates_utc_exclusive"]) == 10
    assert cfg["primary"] == "early20"
    assert cfg["risk"] == [1000, 2, 0.01, 0.75]


def test_only_known_early_visit_and_final_close():
    hi1 = np.array([101, 99, 99, 100, 100, 100])
    hi2 = np.array([99, 100, 99, 100, 100, 100])
    close = np.array([98, 98, 98, 100, 99, 99])
    rank = np.array([20, 1, 12, 10, 0, 21])
    assert t.early(hi1, hi2, close, 100, rank).tolist() == [
        True,
        True,
        False,
        False,
        False,
        False,
    ]


def test_full_months_are_not_disjoint_observations():
    m = {i: 1.0 for i in range(54)}
    m[0] = -11.0
    v = t.rolling_years(m)
    assert v["net"][0] == 0 and v["net"][1] == 12 and v["count"] == 43
    assert v["positive"] == 42


def test_archived_contacts_are_redundant_on_this_roster():
    import json

    s = json.loads((t.ROOT / "summary.json").read_text())
    obj = t.w.feed.archived(t.ROOT, "okx60-accounts.json.gz")
    assert s["checks"] == {"marks": 905, "parent_accounts": 72, "room": 303}
    count = first = second = held = 0
    for key, values in obj["subbars"].items():
        edge = values[6]
        rank = obj["events"][key]["rank"]
        raw = 1 <= rank <= 20 and max(values[:3]) >= edge > values[5]
        gate = obj["record"]["gates"][key]
        assert raw == ("prior20" in gate)
        if not raw:
            assert not gate
            continue
        count += 1
        first += int(values[0] >= edge)
        second += int(values[0] < edge <= values[1])
        held += int(values[4] < edge)
        assert ("held20" in gate) == (values[4] < edge)
        assert "early20" in gate
    assert (count, first, second, held) == (113, 112, 1, 71)
    for account in obj["record"]["accounts"].values():
        assert account["prior20"] == account["early20"]
    assert s["total"]["prior20"] == s["total"]["early20"]
    assert all(v["early20"]["pass"] for v in s["years"].values())
    assert [n for n, v in s["periods"].items() if not v["early20"]["pass"]] == [
        "early_second",
        "primary",
    ]
    assert not any(s["passes"].values())
