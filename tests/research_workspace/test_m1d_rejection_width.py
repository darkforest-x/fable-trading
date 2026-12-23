import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_rejection_width as rw


def test_width_does_not_use_current_or_future_high():
    when = rw.o.FIVE * 12
    bars = np.zeros((14, 5))
    bars[:, 0] = np.arange(14) * rw.o.FIVE
    bars[:, 2] = [12, 8, 5, 4, 2, 2, 10, 3, 5, 8, 6, 4, 1000, 1001]
    assert rw.highs(when, bars) == rw.highs(when, bars[:12]) == [4, 8, 10, 12]
    with pytest.raises(ValueError):
        rw.highs(when, np.delete(bars, 2, axis=0))
    with pytest.raises(ValueError):
        rw.highs(when + rw.o.FIVE, bars)


def test_closed_rejection_is_nested_and_strict():
    assert rw.config()["arms"] == list(rw.LABELS)
    assert [rw.width_gate(4, 8, 10, 12, 7, 8, 20, i) for i in range(4)] == [
        False,
        True,
        True,
        True,
    ]
    for i in range(4):
        assert not rw.width_gate(4, 8, 10, 12, 8, 8, 20, i)
        assert not rw.width_gate(4, 8, 10, 12, 7, 8, 21, i)
        assert not rw.width_gate(4, 8, 10, 12, 7, 8, 0, i)


def test_wider_highs_can_differ_even_when_qualified_orders_agree():
    import json

    highs = rw.w.feed.archived(rw.ROOT, "okx60-windows.json.gz")
    archive = rw.w.feed.archived(rw.ROOT, "okx60-accounts.json.gz")
    assert any(x[2] != x[3] for x in highs.values())
    tags = archive["record"]["gates"]
    assert set(tags) == set(highs)
    sets = [
        {k for k, choices in tags.items() if tag in choices}
        for tag in ("last05", "prior20", "last30", "last60")
    ]
    assert sets[0] < sets[1] < sets[2] == sets[3]
    assert list(map(len, sets)) == [66, 113, 120, 120]
    for k, x in highs.items():
        assert x == sorted(x)
        row = archive["subbars"][k]
        for i, group in enumerate(sets):
            assert (k in group) == rw.width_gate(
                *x, row[5], row[6], archive["events"][k]["rank"], i
            )
    for part in archive["record"]["accounts"].values():
        assert part["last30"] == part["last60"]
    study = json.loads((rw.ROOT / "summary.json").read_text())
    prior = json.loads((rw.v.ROOT / "summary.json").read_text())
    for tag in rw.e.q.ARMS:
        assert study["total"][tag] == prior["total"][tag]
    lock = json.loads((rw.ROOT / "okx60-selection.json").read_text())
    assert lock["selected"] is None and not any(study["passes"].values())
    assert lock["source"] == rw.o.sha(rw.e.Path(rw.__file__))
