import pytest

from yoyo.research_workspace.spike_goal import mac_v6_chart_agreement as study


def quote(key, side=1, time=1, symbol="X", stop=94., draw=0):
    return dict(event=key, side=side, i=time, time=time*study.o.FIVE, symbol=symbol, stop=stop, draw=draw,
                price=100., end_i=6, targets=[102., 107.])


def test_same_clock_variants_aliases_draws_and_other_symbols_never_count_as_another_period():
    grid = [i*study.o.FIVE for i in range(7)]
    items = [quote("V4.2-both/a"), quote("Mac15/b", stop=95.), quote("H1/c", side=-1),
             quote("V3/d", symbol="Y"), quote("H2/e", time=2), quote("M30/f", draw=1)]
    messages = study.project(items, grid, {})
    assert len(messages) == 5 and not any(r["supplement"] for r in study.decide(messages).values())
    with pytest.raises(ValueError):
        study.project(items+[quote("M30/copy")], grid, {})


def test_weekly_pick_is_resolved_to_its_actual_clock_and_quotes_do_not_look_ahead(tmp_path):
    grid = [i*study.o.FIVE for i in range(7)]
    items = [quote("Weekly/V3/a"), quote("Mac15/b", stop=96.), quote("H2/future", time=2)]
    slow = study.decide(study.project(items, grid, {"V3/a": 0}))
    assert not any(t["supplement"] for t in slow.values())
    quotes = study.project(items, grid, {"V3/a": 1})
    proof = study.decide(quotes)
    assert proof["Weekly/V3/a"]["charts"] == [5, 15]
    assert [q["supplement"] for q in proof.values()] == [True, True, False]
    assert study.decide(dict(reversed(list(quotes.items())))) == proof
    exe = study.build(tmp_path)
    assert study.check(quotes, proof, exe) == 2
    proof["Mac15/b"]["supplement"] = False
    with pytest.raises(AssertionError):
        study.check(quotes, proof, exe)


def test_upper_observer_remains_separate(monkeypatch, tmp_path):
    calls = []
    shared = study.shared
    monkeypatch.setattr(shared, "generate", lambda *args: calls.append(args))
    shared.main(tmp_path)
    target, prefix, observer, _, hashes = calls[0]
    assert target.name == "okx26-mac-v6-upper-relay.json.gz"
    assert prefix == "D1Upper/" and observer is shared.daily_observer
    assert hashes == [shared.watch.native.DIGEST]
