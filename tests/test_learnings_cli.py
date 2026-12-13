"""The learning index must find new notes without writing an index to disk."""
from yoyo.cli import learnings


def test_topics_can_overlap_and_notes_without_tags_are_counted(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(learnings, "NOTES", tmp_path)
    (tmp_path / "data-a.md").write_text("# 回测与模拟账户\n", encoding="utf-8")
    (tmp_path / "misc.md").write_text("No heading\n", encoding="utf-8")
    learnings.main(["--topics"])
    counts = dict(line.split("\t") for line in capsys.readouterr().out.splitlines())
    assert counts == {"backtest": "1", "paper": "1", "other": "1", "total": "2"}


def test_keywords_search_the_full_text_and_rescan_each_time(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(learnings, "NOTES", tmp_path)
    note = tmp_path / "one.md"
    note.write_text("# 复核\nLive-Allin3 评分", encoding="utf-8")
    (tmp_path / "other.md").write_text("只有评分", encoding="utf-8")
    learnings.main(["live-allin3", "评分"])
    assert capsys.readouterr().out == "docs/learnings/one.md\t复核\ntotal\t1\n"
    (tmp_path / "paper.md").write_text("# 模拟\nLIVE-ALLIN3 评分", encoding="utf-8")
    learnings.main(["评分", "--limit", "1"])
    assert capsys.readouterr().out.endswith("复核\ntotal\t3\n")
    learnings.main(["--topic", "paper", "--limit", "0"])
    assert capsys.readouterr().out == "docs/learnings/paper.md\t模拟\ntotal\t1\n"
    assert note.read_text(encoding="utf-8") == "# 复核\nLive-Allin3 评分"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["one.md", "other.md", "paper.md"]
