"""Decision gates and null matching on an isolated synthetic clock."""
import json
import sqlite3

import numpy as np
import pytest

from yoyo.research_workspace.playbook_blind import DAY, STEP, ledger, matched, record


def test_control_time_and_bucket():
    times = np.arange(0, 3*DAY, STEP)
    bins = np.ones(len(times))
    bins[300:306] = 2
    rng = np.random.default_rng(129)
    picks = matched(times, bins, 310, rng)
    assert len(set(picks)) == 2
    assert all(288 <= x < 310 and x % 3 == 0 and bins[x] == 1 for x in picks)
    assert matched(times, bins, 288, rng) == []


def test_lock_and_clock(tmp_path):
    session = tmp_path / "session"
    session.mkdir()
    (tmp_path / "inputs.json").write_text('{"benchmark":"ASSET_B"}')
    state = dict(finished=False, current_rel_ms=DAY, end_rel_ms=7*DAY)
    (session / "state.json").write_text(json.dumps(state))
    with sqlite3.connect(session / "market.sqlite3") as conn:
        conn.execute("CREATE TABLE bars(asset, period, t, c)")
        conn.executemany("INSERT INTO bars VALUES ('ASSET_A','5m',?,?)", [(DAY-STEP, 100), (DAY, 5)])
    record(tmp_path, "hold")
    record(tmp_path, "test", "A", "long", "M1", "99", "102", "103")
    with pytest.raises(ValueError):
        record(tmp_path, "test", "B", "long", "M1", "99", "102", "103")
    with pytest.raises(ValueError):
        ledger(tmp_path, state)
    state.update(finished=True, current_rel_ms=7*DAY)
    assert ledger(tmp_path, state)[0]["entry"] == 100
    path = tmp_path / "decisions.jsonl"
    path.write_text(path.read_text().replace("hold", "edit"))
    with pytest.raises(ValueError):
        ledger(tmp_path, state)


def test_funding_uses_time_index_and_excludes_entry_tick():
    import pandas as pd
    from yoyo.research_workspace.playbook_blind import funding_cost

    times = pd.date_range("2026-01-01", periods=4, freq="8h", tz="UTC")
    cash = pd.Series([5., .1, .2, np.nan], index=times)
    assert funding_cost(cash, times[0], times[2], -1, 2.) == pytest.approx(-.15)
    assert funding_cost(cash, times[0], times[0], 1, 2.) == 0
    with pytest.raises(ValueError, match="Unknown funding"):
        funding_cost(cash, times[2], times[3], 1, 2.)
