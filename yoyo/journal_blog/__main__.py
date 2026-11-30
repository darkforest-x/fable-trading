"""CLI entry point for building Spike Journal V4 (Full History + TradingView Lightweight Charts)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from yoyo.journal_blog.collector import collect_all
from yoyo.journal_blog.drafter import load_note_markdowns, write_daily_review_markdowns
from yoyo.journal_blog.site_builder import (
    build_home_page,
    build_post_pages,
    build_rss_and_search,
)

DEFAULT_JOURNAL_ROOT = Path.home() / "spike-journal"
DEFAULT_DISCIPLINE_DIR = Path.home() / "Library/Application Support/SpikeDiscipline"


def build_journal_blog(
    root: Path = DEFAULT_JOURNAL_ROOT,
    discipline_dir: Path = DEFAULT_DISCIPLINE_DIR,
    since_date: str = "",
    **_: Any,
) -> dict[str, Any]:
    """Run full V4 pipeline: sync full OKX real positions-history -> draft Markdown -> build HTML static site."""
    root = root.expanduser().resolve()
    content_dir = root / "content"
    dist_dir = root / "dist"
    candle_cache_dir = root / "cache" / "candles"

    root.mkdir(parents=True, exist_ok=True)
    content_dir.mkdir(parents=True, exist_ok=True)
    dist_dir.mkdir(parents=True, exist_ok=True)
    candle_cache_dir.mkdir(parents=True, exist_ok=True)

    bundle = collect_all(
        journal_root=root,
        discipline_dir=discipline_dir,
        since_date=since_date,
    )
    trades = bundle["trades"]
    daily_reviews = bundle["daily_reviews"]
    months_summary = bundle["months_summary"]
    years_summary = bundle.get("years_summary", {})
    accounts_summary = bundle.get("accounts_summary", [])
    ledger_summary = bundle["summary"]

    review_posts = write_daily_review_markdowns(root, daily_reviews)
    note_posts = load_note_markdowns(root)

    all_posts = sorted(
        review_posts + note_posts,
        key=lambda p: (p.get("date", ""), int(p.get("sort_ts") or 0)),
        reverse=True,
    )

    build_post_pages(dist_dir, all_posts, candle_cache_dir)
    from yoyo.journal_links import write_published_index
    write_published_index(root / "cache", daily_reviews)
    build_home_page(
        dist_dir,
        all_posts,
        ledger_summary,
        months_summary,
        years_summary=years_summary,
        accounts_summary=accounts_summary,
        trades=trades,
    )
    build_rss_and_search(dist_dir, all_posts)

    summary = {
        "root": str(root),
        "content_dir": str(content_dir),
        "dist_dir": str(dist_dir),
        "total_closed_trades": len(trades),
        "real_trades_count": len(trades),
        "months_count": len(months_summary),
        "daily_posts_count": len(review_posts),
        "note_posts_count": len(note_posts),
        "total_feed_posts": len(all_posts),
        "earliest_date": ledger_summary["since_date"],
        "latest_date": ledger_summary["latest_date"],
    }
    (root / "build_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Spike Journal V4 static blog.")
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_JOURNAL_ROOT,
        help="Root directory for spike-journal (default: ~/spike-journal)",
    )
    parser.add_argument(
        "--discipline-dir",
        type=Path,
        default=DEFAULT_DISCIPLINE_DIR,
        help="SpikeDiscipline support directory",
    )
    parser.add_argument(
        "--since",
        type=str,
        default="",
        help="Earliest trading date to include (default: all available history)",
    )
    args = parser.parse_args()
    summary = build_journal_blog(
        root=args.root,
        discipline_dir=args.discipline_dir,
        since_date=args.since,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
