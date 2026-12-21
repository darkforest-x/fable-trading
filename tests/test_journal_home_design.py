"""The scheduled and cached builds must expose the same journal interface."""
from yoyo.journal_blog.home_design import render_home_design
from yoyo.journal_blog.site_builder import build_home_page


def test_journal_rebuild_keeps_glass_home_and_practice_entry(tmp_path):
    summary = {
        "total_trades": 0, "total_net_pnl_u": 0, "total_gross_pnl_u": 0,
        "total_fee_u": 0, "win_rate": 0, "win_count": 0, "loss_count": 0,
        "trading_days": 0, "since_date": "", "latest_date": "",
    }
    build_home_page(tmp_path, [], summary, {})
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert page.count('id="journalHomeIntro"') == 1
    assert page.count('href="/timeline/"') == 1
    assert page.count('href="/models/"') == 1
    assert page.count('href="/playbook/#m1"') == 1
    assert 'id="homeFilterTabs"' in page
    assert 'id="homeMobileStats"' in page and "历史交易统计</summary>" in page
    assert 'id="openSearchBtn"' in page
    assert render_home_design(page) == page
    assert (tmp_path / "timeline/index.html").exists()
    assert (tmp_path / "models/index.html").exists()
