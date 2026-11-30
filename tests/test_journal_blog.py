"""Unit tests for Spike Journal V4 (Full History + TradingView Lightweight Charts + /api/candles)."""
from __future__ import annotations

import json
from pathlib import Path

from yoyo.journal_blog.collector import (
    build_daily_reviews,
    parse_okx_history_rows,
)
from yoyo.journal_blog.drafter import (
    NOTE_END,
    NOTE_START,
    load_note_markdowns,
    write_daily_review_markdowns,
)
from yoyo.journal_blog.server import choose_default_bar, fetch_tv_candles


def _make_sample_okx_row(u_time: str = "1794554311254", c_time: str = "1794550711254") -> dict[str, str]:
    return {
        "posId": "10001",
        "instId": "ETH-USDT-SWAP",
        "direction": "long",
        "lever": "100.0",
        "openAvgPx": "1927.214",
        "closeAvgPx": "1957.26",
        "closeTotalPos": "20.9",
        "pnl": "62.7961",
        "fee": "-6.0732",
        "fundingFee": "0.3875",
        "realizedPnl": "57.1104",
        "pnlRatio": "0.2963",
        "cTime": c_time,
        "uTime": u_time,
        "type": "2",
        "mgnMode": "cross",
    }


def test_parse_full_okx_history_including_2025() -> None:
    # Include a 2025-08 trade and a 2026-11 trade with since_date=""
    rows = [
        _make_sample_okx_row(u_time="1794554311254", c_time="1794550711254"),  # 2026-11-13
        _make_sample_okx_row(u_time="1755000000000", c_time="1754996400000"),  # 2025-08-12
    ]
    trades = parse_okx_history_rows(rows, since_date="")
    assert len(trades) == 2
    assert trades[0].month == "2025-08"
    assert trades[1].month == "2026-11"

    reviews = build_daily_reviews(trades)
    assert len(reviews) == 2


def test_owner_note_preserved_on_daily_review_rebuild(tmp_path: Path) -> None:
    trades = parse_okx_history_rows([_make_sample_okx_row()], since_date="")
    reviews = build_daily_reviews(trades)

    posts_first = write_daily_review_markdowns(tmp_path, reviews)
    assert len(posts_first) == 1
    assert posts_first[0]["owner_note"] == ""

    md_path = tmp_path / "content" / "reviews" / f"{reviews[0].date}.md"
    raw = md_path.read_text(encoding="utf-8")
    custom_note = "手写复盘：ETH 在 1927 企稳后顺势做多，1957 分批止盈离场。"
    s_idx = raw.index(NOTE_START) + len(NOTE_START)
    e_idx = raw.index(NOTE_END)
    raw = raw[:s_idx] + f"\n{custom_note}\n" + raw[e_idx:]
    md_path.write_text(raw, encoding="utf-8")

    reviews[0].net_pnl_u = 60.0
    posts_second = write_daily_review_markdowns(tmp_path, reviews)
    assert posts_second[0]["owner_note"] == custom_note
    assert custom_note in md_path.read_text(encoding="utf-8")


def test_fetch_tv_candles_from_cache(tmp_path: Path) -> None:
    entry_ms = 1794550711254
    exit_ms = 1794554311254
    assert choose_default_bar(entry_ms, exit_ms) == "5m"

    step_ms = 300_000
    end_ms = max(exit_ms, entry_ms + 4 * step_ms) + 28 * step_ms
    bucket = end_ms // step_ms
    cache_file = tmp_path / f"tv_ETH-USDT-SWAP_5m_{bucket}.json"
    sample_payload = {
        "instId": "ETH-USDT-SWAP",
        "bar": "5m",
        "step_sec": 300,
        "candles": [
            {"time": 1794550500, "open": 1925.0, "high": 1930.0, "low": 1924.0, "close": 1927.2, "volume": 100.0, "ema20": 1926.0, "ema60": 1922.0}
        ],
    }
    cache_file.write_text(json.dumps(sample_payload), encoding="utf-8")

    res = fetch_tv_candles("ETH-USDT-SWAP", "auto", entry_ms, exit_ms, tmp_path)
    assert res["bar"] == "5m"
    assert len(res["candles"]) == 1


def test_load_standalone_notes(tmp_path: Path) -> None:
    notes_dir = tmp_path / "content" / "notes"
    notes_dir.mkdir(parents=True)
    (notes_dir / "2026-11-13-reflection.md").write_text(
        '---\ntitle: "关于仓位集中度的复盘思考"\ndate: "2026-11-13"\ntag: "#交易思考"\n---\n\n只做高确定性结构。\n',
        encoding="utf-8",
    )
    notes = load_note_markdowns(tmp_path)
    assert len(notes) == 1
    assert notes[0]["title"] == "关于仓位集中度的复盘思考"
    assert notes[0]["tag"] == "#交易思考"

    from yoyo.journal_blog.article_design import render_article_design
    from yoyo.journal_blog.site_builder import build_post_pages

    dist = tmp_path / "dist"
    build_post_pages(dist, notes)
    page = (dist / "posts" / notes[0]["slug"] / "index.html").read_text()
    assert render_article_design(page) == page
    assert 'href="/article.css"' in page and (dist / "article.css").is_file()
    assert "只做高确定性结构" in page


def test_published_deep_link_requires_the_same_exchange_settlement(tmp_path):
    from yoyo.journal_links import attach_published_links, write_published_index, INDEX_NAME
    from yoyo.journal_blog.site_builder import build_post_pages

    raw = _make_sample_okx_row()
    trades = parse_okx_history_rows([raw])
    reviews = build_daily_reviews(trades)
    posts = write_daily_review_markdowns(tmp_path, reviews)
    build_post_pages(tmp_path / "dist", posts)
    html = (tmp_path / "dist" / "posts" / reviews[0].slug / "index.html").read_text()
    assert 'href="/article.css"' in html and 'journal-article-glass' in html
    assert f'href="?trade={trades[0].trade_id}#tvWorkbenchSection"' in html
    assert 'href="#daily-trade-note"' not in html
    write_published_index(tmp_path, reviews)
    path = tmp_path / INDEX_NAME
    row = dict(pos_id=raw["posId"], symbol=raw["instId"], side="long", closed=int(raw["uTime"]) / 1000,
               close_reason="exchange")
    for change in ({"pos_id": ""}, {"closed": row["closed"] + .001}, {"side": "short"},
                   {"owned_settlement": True}, {"symbol": "BTC-USDT-SWAP"}):
        candidate = {**row, **change}
        attach_published_links([candidate], True, path)
        assert "journal_url" not in candidate
    attach_published_links([row], False, path)
    assert "journal_url" not in row
    attach_published_links([row], True, path)
    assert row["journal_url"].endswith(f"/{reviews[0].slug}/?trade={trades[0].trade_id}#tvWorkbenchSection")
    reviews[0].trades.append(trades[0])
    write_published_index(tmp_path, reviews)
    assert json.loads(path.read_text()) == {}
