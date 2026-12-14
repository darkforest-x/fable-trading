"""Quiet vs broad changes participation only and never matches across regimes."""

import numpy as np
import pandas as pd

from yoyo.research_workspace.independent_breadth import H, broad_mask, draw


def panel():
    x = pd.DataFrame(
        {
            "day": 0.02,
            "price": 10.0,
            "ceiling": 11.0,
            "median_day": 0.0,
            "ready": True,
            "under_ceiling": True,
            "short": False,
            "breadth": 0.08,
            "setup": False,
            "bucket": 1,
        },
        index=np.arange(300) * H,
    )
    x.loc[100 * H, ["setup", "short"]] = True
    x.loc[
        [i * H for i in (52, 76, 124, 148, 172, 196, 220, 244, 268, 292)],
        ["short", "breadth"],
    ] = [True, 0.11]
    return x


def test_breadth_boundary_and_lockout():
    x = panel()
    x.loc[76 * H, "breadth"] = 0.10
    x.loc[124 * H, "under_ceiling"] = False
    x.loc[148 * H, "day"] = 0.05
    assert np.flatnonzero(broad_mask(x)).tolist() == [52, 172, 220, 268]


def test_pair_requires_same_clock_and_state():
    x = panel()
    x.loc[52 * H, "bucket"] = 3
    x.loc[172 * H, "median_day"] = 0.03
    x.loc[220 * H, "day"] = -0.02
    a, q, k = draw(x, broad_mask(x), 0, 300 * H, np.random.default_rng(9))
    assert q == 1 and k == 5
    assert a.tolist() == [[100, 268]]
    x.loc[268 * H, "median_day"] = 0.03
    a, q, k = draw(x, broad_mask(x), 0, 300 * H, np.random.default_rng(9))
    assert a.shape == (0, 2) and q == 1 and k == 5
