from yoyo.research_workspace.spike_goal import m1d_turnover_removal as study


def test_two_frozen_arms_do_not_change_the_earlier_protocol():
    cfg = study.config()
    assert cfg["arms"] == ["rising", "either"]
    assert list(study.e.q.ARMS) == ["prior20", "held20"]
    assert study.removal.roster(cfg) == study.removal.roster(study.removal.config())


def test_no_omitted_symbol_in_either_book_or_any_control():
    import json

    doc = json.loads((study.ROOT / "summary.json").read_text())
    assert doc["marks"] == 905 and doc["reconciled_accounts"] == 72
    assert len(doc["results"]) == 244
    for arm in study.ARMS:
        full = study.base.w.feed.archived(study.ROOT, f"okx60-{arm}.json.gz")
        assert len(full) == 1 + doc["names_with_signals"][arm]
        rows = [v for v in doc["results"] if v["arm"] == arm]
        for row in rows:
            symbol = row["omitted"]
            rec = full.get(symbol, full["intact"])[row["period"]]
            for group in study.removal.h.GROUPS:
                assert symbol not in rec[group]["symbol_net"]
            assert all(row[k] == v for k, v in study.removal.summarize(rec).items())
        assert min(v["win_rate"] for v in rows) > 0.65
        assert min(v["net"] for v in rows) > 0
        weaker = [
            v["omitted"]
            for v in rows
            if v["period"] == "latest"
            and v["vs_mean"] <= 0
            and v["omitted"] != "intact"
        ]
        assert len(weaker) == (3 if arm == "rising" else 47)
