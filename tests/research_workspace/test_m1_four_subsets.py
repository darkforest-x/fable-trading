"""Freeze the identity of each family while reallocating prior tickets."""

from yoyo.research_workspace.spike_goal import m1_four_subsets as s


def test_nonempty_subsets_do_not_reselect():
    source = {"D": "top", "C": "edge_top", "A": "rejected_h4", "B": "rejected_h4"}
    table = s.subsets(source)
    assert len(table) == 15 and "" not in table and table["ABCD"] == source
    assert table["AD"] == {"A": "rejected_h4", "D": "top"}
    assert all(
        set(k) == set(v) and all(source[m] == v[m] for m in k) for k, v in table.items()
    )
