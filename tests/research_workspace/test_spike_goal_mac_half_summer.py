from yoyo.research_workspace.spike_goal import mac_half_summer as m


def test_a_peak_can_be_reachable_without_a_terminal_success():
    rows = [dict(peak=5000.,end=5000.),dict(peak=25000.,end=20000.),dict(peak=1000.,end=1000.)]
    test = m.sensitivity(rows)
    assert test["n"]==3 and test["miss_peak"]==2 and test["miss_end"]==3
    assert test["worst_peak"]==test["worst_end"]==5000.


def test_single_week_is_removed_as_an_entire_block():
    test = m.sensitivity([dict(peak=200000.,end=150000.)])
    assert test["worst_peak"]==test["worst_end"]==1000 and test["miss_peak"]==1
