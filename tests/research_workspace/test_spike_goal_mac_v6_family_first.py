import shutil

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_family_first as study

START = study.week_window(1785072600000)["start"]
STEP = study.m.o.FIVE


def plan(key, index, model, score=1, side=1, symbol="ETH"):
    return dict(event=key, signal=START+index*STEP, symbol=symbol, model=model, score=score, side=side)


def sample():
    return [plan("a", 1, "M1-A"), plan("b", 1, "M4-A"), plan("c", 2, "M1-D"),
            plan("d", 3, "M4-A"), plan("g", 4, "M2-A", 15), plan("h", 4, "M2-A", 18),
            plan("e", 4, "M2-A", 18), plan("z", 5, "M2-A", 100)]


def test_tied_first_batch_is_only_context_and_winner_is_spent_before_allocation():
    entries = sample()
    proof, scopes = study.inspect(study.batches(entries[::-1], START))
    assert [proof[k]["reason"] for k in "abcd"] == ["anchor", "anchor", "repeat", "repeat"]
    assert proof["g"]["reason"] == proof["h"]["reason"] == "tie"
    assert proof["e"]["supplement"] and proof["z"]["reason"] == "spent"
    assert next(iter(scopes.values()))["events"] == ["a", "b"]
    mutated = [dict(v, price=90, keep=False, net_r=-5, end_i=10) for v in entries]
    assert study.inspect(study.batches(mutated, START)) == (proof, scopes)


def test_partial_week_and_opposite_or_other_coin_do_not_lend_evidence():
    rows = [plan("a", 1, "M1-A"), plan("b", 2, "M2-A", side=-1),
            plan("c", 2, "M2-A", symbol="BTC"), plan("d", 3, "M2-A"),
            plan("e", 4, "M1-B", side=-1), plan("f", 2017, "M1-A")]
    view = study.inspect(study.batches(rows, START))[0]
    assert [k for k, r in view.items() if r["supplement"]] == ["d", "e"]
    partial = study.inspect(study.batches(rows, START+STEP))[0]
    assert all(r["reason"] == "partial" for k, r in partial.items() if k != "f")
    assert partial["f"]["reason"] == "anchor"


def test_reject_duplicates_split_batches_and_non_trading_context():
    rows = sample()
    for extra in [rows[0], plan("X", 2, "M3-A"), plan("X", 1, "M4-A", float("inf"))]:
        with pytest.raises(ValueError):
            study.batches(rows+[extra], START)
    batches = study.batches(rows, START)
    with pytest.raises(ValueError):
        study.inspect(batches+batches[-1:])


@pytest.mark.skipif(not shutil.which("swiftc"), reason="Requires the offline Swift observer")
def test_swift_and_separate_first_occurrence_join(tmp_path):
    batches = study.batches(sample(), START)
    assert study.verify(batches, study.build(tmp_path)) == study.inspect(batches)
