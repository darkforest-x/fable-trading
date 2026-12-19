from itertools import combinations

import numpy as np

from yoyo.research_workspace.spike_goal import mac_weekly_breadth as m


def test_allow_touching_intervals_but_never_overlap_one_coin():
    assert m.nonoverlap([(0,3,4),(0,2,3),(2,4,2),(3,7,.5)])==5
    assert m.nonoverlap([])==0


def test_optimism_and_weekly_switch_agree_with_relaxed_brute_force():
    weeks = dict(a=1,b=1,c=1,d=2,e=2,f=2,g=2)
    rows = [(0,3,"a","a",1),(0,2,"a","b",.5),(2,6,"b","c",1.5),
            (3,4,"a","d",.5),(4,5,"a","e",1.5),(3,8,"b","f",1),(4,6,"c","g",4)]
    line,total = m.envelope(rows,weeks)
    expected = np.zeros(len(line))
    expected_total = np.zeros(len(total))
    for n in range(len(rows)+1):
        for subset in combinations(rows,n):
            if any(a[2]==b[2] and weeks[a[3]]==weeks[b[3]] and max(a[0],b[0])<min(a[1],b[1])
                   for a,b in combinations(subset,2)):
                continue
            roles = {(weeks[t[3]],t[2]) for t in subset}
            width = max(sum(key==week for key,_ in roles) for week in [1,2])
            value = sum(t[-1] for t in subset)
            expected[width:] = np.maximum(expected[width:],value)
            expected_total[len(roles):] = np.maximum(expected_total[len(roles):],value)
    np.testing.assert_allclose(line,expected)
    np.testing.assert_allclose(total,expected_total)
    assert line[1]==5.5 and line[2]==8.5
    assert m.envelope([],{})[0].tolist()==[0.,0.,0.]
