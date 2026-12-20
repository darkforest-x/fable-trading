import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_delay_price as study


@pytest.mark.parametrize("side,quote,keep", [(1, 99., True), (1, 101., False), (-1, 101., True),
                                             (-1, 99., False), (1, 100., True), (-1, 100., True)])
def test_delay_uses_the_original_placement_price_and_keeps_ties(side, quote, keep):
    result = study.observe(side, quote, [100., quote], [0, study.m.o.FIVE])
    assert result["keep"] is keep and result["quote"] == quote


def test_malformed_clocks_and_prices_never_default_to_rejection():
    for side, quote, closes, t in [(0, 100., [100., 100.], 1), (1, 100., [np.nan, 100.], 1),
                                   (1, 101., [100., 100.], 1), (-1, 100., [100., 100.], 2)]:
        with pytest.raises(ValueError):
            study.observe(side, quote, closes, [0, study.m.o.FIVE*t])


def test_shifted_clocks_use_local_history_and_ignore_the_future_even_for_virtual_quotes():
    grid = np.arange(6)*study.m.o.FIVE
    closes = np.array([99., 100., 101., 100., 5., 500.])
    rows = [dict(i=i, symbol="X", price=100., side=side, event=str(j), payer=j % 2 == 0)
            for j, (i, side) in enumerate([(1, 1), (1, -1), (3, 1), (3, -1)])]
    proof, chosen = study.select(rows, {"X": (closes,)}, grid)
    assert chosen == [rows[1], rows[2]]
    for j, row in enumerate(rows):
        cut = row["i"]+1
        clipped, _ = study.select([row], {"X": (closes[:cut],)}, grid[:cut])
        assert clipped[str(j)] == proof[str(j)]
    records = {k: dict(t, open_bps=float(k), outside=k == "1", entire_bar=False) for k, t in proof.items()}
    split = study.bucket(proof, records)
    assert split["kept"]["outside"] == 1 and split["skipped"]["outside"] == 0
    assert split["kept"]["payers"] == split["skipped"]["payers"] == 1
    records["0"]["time"] += study.m.o.FIVE
    with pytest.raises(AssertionError):
        study.bucket(proof, records)
