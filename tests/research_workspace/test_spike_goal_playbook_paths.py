"""Guard attribution, paired paths and separation of native outcomes from labels."""
import numpy as np

from yoyo.research_workspace.spike_goal import playbook_paths as p


def test_first_retest_code_not_final_type():
    r = dict(stage="pullback", period="a", events=["x"], time=p.path.FIVE)
    seq = [dict(stage="retest", model="M3-C", t=0, stop=12, target=0),
           dict(stage="review", model="M3-A", stop=11, target=16)]
    assert p.stage_mark(r, {("a", "x"): dict(stages=seq)}) == ("M3-C", 12)


def test_price_label_does_not_replace_early_exit():
    t = dict(time=0, price=100, risk=3, side=1, net_r=-1.02, legs=[dict(net=-1.02, gross=-1.)]*2)
    stamps = np.arange(289)*p.path.FIVE
    values = np.full((289, 3), 100.)
    values[-1] = [130., 100., 126.]
    x = p.ticket_label(t, stamps, values, stamps[-1])
    assert x["net"] == -1.02*.03 and x["gross"] == -.03 and round(x["mfe"], 3) == .3
    assert p.metrics([x])["red"] is None
    short = p.ticket_label(t, stamps, values, stamps[-1]-1)
    item = p.group([dict(labels=[x, short, x], account="busy")])
    assert item["paired"]["n"] == 1 and item["path_paired"]["n"] == 0
    assert item["random"]["paths"] == 1 and item["random"]["n"] == 2
    assert item["account"] == {"busy": 1}
