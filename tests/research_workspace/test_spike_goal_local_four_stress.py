from yoyo.research_workspace.spike_goal.local_four_stress import movement


def test_marks_before_entry_after_retirement_and_on_carry():
    path = [-1.,3.,-4.,5.]
    assert movement(path,4,0,3)==0
    assert movement(path,4,3,4)==-1
    assert movement(path,4,4,7)==6
    assert movement(path,4,5,8)==2
    assert movement(path,4,7,9)==0
    assert movement(path,4,0,20)==5


def test_adjacent_mark_slices_add_without_double_fees():
    path = [-.82,.71,.27,-.5]
    for middle in range(1,10):
        assert abs(movement(path,5,0,middle)+movement(path,5,middle,10)-path[-1])<1e-10
