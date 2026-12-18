import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import protected as b


def test_protected_extrema_include_whole_touch_bar_and_ignore_later_prices():
    data = np.array([[100.,999.,1.,100.], [100.,102.,98.,101.],
                     [101.,112.,95.,105.], [105.,200.,1.,5.]])
    rates = np.zeros(4)
    for side, stop, change, length in ((1,95.,.12,2),(-1,102.,.02,1)):
        loose = b.room.room(data,rates,0,3,side)
        path, share, touched = b.truncate(loose,data,0,side,stop)
        assert touched and len(path)==length and share < 1
        assert path[-1] == pytest.approx(1+change*.01*100/abs(100-stop))


def test_no_touch_and_notional_cap():
    data = np.array([[100.,100.,100.,100.], [100.,106.,100.,101.]])
    loose = b.room.room(data,np.zeros(2),0,1,1)
    path, share, hit = b.truncate(loose,data,0,1,99)
    assert not hit and share==1 and path[-1]==pytest.approx(1.045)


def test_archived_maximum_dominates_every_actual_contribution():
    d = b.p.archive(b.p.ROOT / "exp-spike-m2-protected-okx26-20261219-v1/okx26-protected.json.gz",
                    "459a0f1aa102bf47aaf2917848fe23d2709199f85113bf6e82f4439ab3922b90")
    for name, original, with_lines, count in [("primary",5.76847,9.04152,222),("preceding",8.14375,15.48522,259)]:
        data = d["periods"][name]
        g = data["groups"]["all"]
        assert g["baseline"]["two_slot"] == pytest.approx(original, abs=.00001)
        assert g["combined"]["two_slot"] == pytest.approx(with_lines, abs=.00001)
        assert g["combined"]["count"] == count and g["combined"]["unlimited"] < 100.
        for item in data["evidence"]:
            assert 0 < item["share"] <= 1
            assert item["i"] < item["cut"] <= item["end"]
            assert 1 <= item["protected_factor"] <= item["max_factor"] + 2e-12
