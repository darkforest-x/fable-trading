import pytest

from yoyo.research_workspace.spike_goal import local_cloud_m4 as mix


def test_unchanged_expiry_is_preserved_and_displaced_loss_helps():
    change = mix.by_expiry({"a":-4,"b":3},{"b":3,"c":-2},2)
    assert change=={"a":4,"b":0,"c":-2}


def test_incomplete_attribution_fails():
    with pytest.raises(AssertionError):
        mix.by_expiry({"a":5},{"c":-2},-2)
