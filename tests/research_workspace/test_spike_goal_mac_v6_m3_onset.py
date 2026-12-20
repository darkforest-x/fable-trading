import pytest

from yoyo.research_workspace.spike_goal import mac_v6_m3_onset as study

Q = study.prior.Q


@pytest.mark.parametrize("direction,sequence,invite", [
    (1, ".+", True), (-1, ".-", True), (1, "++", False), (-1, "--", False),
    (1, "-+", False), (-1, "+-", False), (1, "-.", False), (1, ".-", False)])
def test_only_previous_neutral_and_new_aligned_vote(direction, sequence, invite):
    assert study.onset(0, 2*Q, direction, sequence)["supplement"] is invite
    assert study.onset(0, 3*Q-1, direction, sequence+"?")["supplement"] is invite
    assert not study.onset(0, 2*Q-1, direction, sequence)["supplement"]


def test_missing_prior_is_not_a_neutral_vote_and_fresh_week_cannot_borrow_it():
    for at in (-1, 0, Q-1, Q, 2*Q-1):
        proof = study.onset(10*Q, 10*Q+at, 1, "+.")
        assert proof["previous"] is None and not proof["supplement"]
    with pytest.raises(ValueError):
        study.onset(0, 2*Q, 1, ".")
    with pytest.raises(ValueError):
        study.onset(0, 2*Q, 1, "?+")


def test_swift_and_python_on_all_two_cell_transitions(tmp_path):
    rows = [study.onset(Q, at, side, a+b) for a in ".+-" for b in ".+-"
            for side in (-1, 1) for at in (Q-1, Q, 2*Q, 3*Q-1, 3*Q, 4*Q-1)]
    expected = [row.pop("supplement") for row in rows]
    assert sum(expected) == 4
    assert study.cloud.old.invoke(study.build(tmp_path), rows) == expected
