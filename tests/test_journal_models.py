"""Unit tests for the personal trading models and ledger introspection page (`/models/`)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

from yoyo.journal_blog.collector import TradeRecord
from yoyo.journal_blog.models_page import build_models_page, summarize_introspection

_CN_TZ = timezone(timedelta(hours=8))


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.hrefs: list[str] = []
        self.external_scripts: list[str] = []
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if attr_map.get("id"):
            self.ids.append(attr_map["id"] or "")
        if tag == "a" and attr_map.get("href"):
            self.hrefs.append(attr_map["href"] or "")
        if tag == "script" and attr_map.get("src"):
            self.external_scripts.append(attr_map["src"] or "")

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def _ts_ms(date_str: str, hour: int = 12, minute: int = 0) -> int:
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(hour=hour, minute=minute, tzinfo=_CN_TZ)
    return int(dt.timestamp() * 1000)


def _trade(
    tid: str,
    date_str: str,
    *,
    side: int,
    hold_min: float,
    pnl_u: float,
    symbol: str = "ETH-USDT",
    is_liq: bool = False,
    hour: int = 12,
    minute: int = 0,
) -> TradeRecord:
    exit_ms = _ts_ms(date_str, hour=hour, minute=minute)
    entry_ms = exit_ms - int(hold_min * 60_000)
    return TradeRecord(
        trade_id=tid,
        slug=f"{date_str}-{tid}",
        symbol=symbol,
        raw_symbol=f"{symbol}-SWAP",
        side=side,
        leverage=10.0 if not is_liq else 100.0,
        entry_ms=entry_ms,
        exit_ms=exit_ms,
        entry_price=3000.0,
        exit_price=3050.0,
        close_pos=1.0,
        gross_pnl_u=pnl_u + 1.0,
        fee_u=-1.0,
        funding_u=0.0,
        pnl_u=pnl_u,
        pnl_ratio_pct=5.0,
        price_move_pct=1.0,
        close_type="4" if is_liq else "2",
        close_type_cn="强平" if is_liq else "市价全平",
        mgn_mode="cross",
        account="master",
        account_label="母账户",
        is_liquidation=is_liq,
        liq_penalty_u=-2.0 if is_liq else 0.0,
    )


def test_models_page_empty_trades_renders_clean_structure(tmp_path: Path) -> None:
    build_models_page(tmp_path, trades=[], posts=[])
    page_path = tmp_path / "models" / "index.html"
    assert page_path.is_file()
    html_text = page_path.read_text(encoding="utf-8")

    parser = _PageParser()
    parser.feed(html_text)
    assert len(parser.ids) == len(set(parser.ids))
    assert not parser.external_scripts
    assert all(h[1:] in parser.ids for h in parser.hrefs if h.startswith("#"))
    assert "/" in parser.hrefs and "/timeline/" in parser.hrefs
    assert all(f"/playbook/#m{i}" in parser.hrefs for i in range(1, 5))
    assert "risk-calculator" not in parser.ids and "calc-equity" not in parser.ids
    for chapter_id in (
        "sidebar-toggle",
        "models-sidebar",
        "sidebar-collapse-inline",
        "orient-vertical",
        "orient-horizontal",
        "stage-tree",
        "mindmap-workbench",
        "mm-stage",
        "mm-links-svg",
        "node-root",
        "node-b1",
        "node-b2",
        "node-b3",
        "node-b4",
        "node-b5",
        "mm-leaf-card",
        "mm-wizard-view",
        "stage-scenarios",
        "stage-models",
        "stage-mirror",
        "stage-locks",
        "stage-mindset",
        "live-monitor-audit",
    ):
        assert chapter_id in parser.ids
    assert 'data-orient="vertical"' in html_text
    joined = "".join(parser.text)
    assert "收起侧栏" in joined
    assert "从上到下 (纵向树)" in joined
    assert "从左到右 (横向树)" in joined
    assert "五层串行决策树" in joined
    assert "全景思维导图树" in joined
    assert "开单前点选走树向导" in joined
    assert "5m / 15m 均线密集顺势回踩不破" in joined
    assert "周一 1.618 区间收回与二段确认" in joined
    assert "1H / 4H 趋势线真突破 + 均线发散" in joined
    assert "12H EMA20/50 云带 × 周一 1.618 波段" in joined
    assert "全市场下轨宽度反转" in joined
    assert "月首周 1.618 区间策略" in joined
    assert "绝不触犯的四条红线" in joined
    assert "从“以赚钱为目标”转向“以做正确的事为目标”" in joined


def test_introspection_aggregation_and_highlight_links(tmp_path: Path) -> None:
    trades: list[TradeRecord] = [
        # Long-term big winning swing day (>3d hold)
        _trade("t_win", "2026-10-01", side=-1, hold_min=5000, pnl_u=1500.0, symbol="SOL-USDT"),
        # High-frequency >10 trades binge loss day
        *[
            _trade(f"t_bf_{i}", "2026-10-15", side=1, hold_min=4.0, pnl_u=-50.0, minute=i)
            for i in range(12)
        ],
        # Same-day reversal day inside recent 14 days: shorts won +300U, then longs got liquidated
        _trade("t_rev_s", "2026-11-05", side=-1, hold_min=180.0, pnl_u=300.0, hour=10),
        _trade("t_rev_l1", "2026-11-05", side=1, hold_min=10.0, pnl_u=-450.0, is_liq=True, hour=14),
        # Recent winning short trade
        _trade("t_rec_s", "2026-11-16", side=-1, hold_min=300.0, pnl_u=220.0, hour=18),
    ]
    posts = [
        {"date": "2026-11-05", "tag_key": "review", "url": "/posts/2026-11-05-real-review/"},
        {"date": "2026-10-01", "tag_key": "review", "url": "/posts/2026-10-01-real-review/"},
    ]

    stats = summarize_introspection(trades, posts=posts)
    assert stats["has_data"] is True
    assert stats["since_date"] == "2026-10-01"
    assert stats["latest_date"] == "2026-11-16"
    assert stats["total_trades"] == len(trades)
    assert stats["total_liq_count"] == 1
    assert stats["recent14_short"]["count"] == 2
    assert stats["recent14_short"]["net_pnl_u"] == 520.0
    assert stats["recent14_long"]["liqs"] == 1
    assert stats["recent14_long"]["net_pnl_u"] == -450.0

    dur_map = {row["key"]: row for row in stats["durations"]}
    assert dur_map["gt_3d"]["is_best"] is True
    assert dur_map["le_5m"]["count"] == 12
    assert dur_map["le_5m"]["net_pnl_u"] == -600.0

    freq_map = {row["key"]: row for row in stats["freqs"]}
    assert freq_map["f11_20"]["days"] == 1
    assert freq_map["f11_20"]["net_pnl_u"] == -600.0
    assert freq_map["f1_3"]["days"] == 3

    highlight_dates = {item["date"]: item for item in stats["highlight_days"]}
    assert "2026-11-05" in highlight_dates
    assert highlight_dates["2026-11-05"]["url"] == "/posts/2026-11-05-real-review/"
    assert "2026-10-01" in highlight_dates
    assert highlight_dates["2026-10-01"]["url"] == "/posts/2026-10-01-real-review/"

    build_models_page(tmp_path, trades=trades, posts=posts)
    out_html = (tmp_path / "models" / "index.html").read_text(encoding="utf-8")
    assert "/posts/2026-11-05-real-review/" in out_html
    assert "/posts/2026-10-01-real-review/" in out_html
    assert "apiKey" not in out_html and "passphrase" not in out_html
