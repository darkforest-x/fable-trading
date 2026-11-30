"""Markdown drafter for Spike Journal V3 (Real OKX positions-history + Owner notes).

Writes and preserves:
- `~/spike-journal/content/reviews/YYYY-MM-DD.md`: Objective daily real-trading review
  with non-destructive `<!-- OWNER_NOTE_START --> ... <!-- OWNER_NOTE_END -->` preservation.
- `~/spike-journal/content/notes/<slug>.md`: Standalone trader essays (`#交易思考`) or
  single-trade deep dives (`#单笔深潜`), never overwritten by automated rebuilds unless explicitly updated.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any
import yaml

from .charts import fmt_px
from .collector import DailyReviewRecord, TradeRecord, ms_to_str

NOTE_START = "<!-- OWNER_NOTE_START -->"
NOTE_END = "<!-- OWNER_NOTE_END -->"
EMPTY_NOTE_PLACEHOLDER = "<!-- 在此记录当日盘感、进出场逻辑或反思；自动构建绝不覆盖此区块 -->"


def _extract_owner_note(md_text: str) -> str:
    pattern = re.compile(re.escape(NOTE_START) + r"(.*?)" + re.escape(NOTE_END), re.DOTALL)
    m = pattern.search(md_text)
    if not m:
        return ""
    raw = m.group(1).strip()
    if raw == EMPTY_NOTE_PLACEHOLDER:
        return ""
    return raw


def _split_frontmatter(md_text: str) -> tuple[dict[str, Any], str]:
    if md_text.startswith("---"):
        parts = md_text.split("---", 2)
        if len(parts) >= 3:
            try:
                meta = yaml.safe_load(parts[1]) or {}
            except Exception:
                meta = {}
            return meta, parts[2].strip()
    return {}, md_text.strip()


def format_objective_summary(rev: DailyReviewRecord) -> str:
    """Purely factual 1-line summary of the trading day's real OKX closed positions."""
    top_parts = []
    for t in rev.featured_trades[:3]:
        top_parts.append(f"{t.coin}{t.side_short} {t.pnl_u:+.1f}U")
    top_str = " · ".join(top_parts)
    return (
        f"OKX 实盘交割 {rev.trade_count} 笔（{rev.win_count} 胜 {rev.loss_count} 负）"
        + (f" · 重点单：{top_str}" if top_str else "")
    )


def write_daily_review_markdowns(
    journal_root: Path,
    daily_reviews: list[DailyReviewRecord],
) -> list[dict[str, Any]]:
    """Write/update `content/reviews/YYYY-MM-DD.md` preserving any owner-written reflection."""
    rev_dir = journal_root / "content" / "reviews"
    rev_dir.mkdir(parents=True, exist_ok=True)
    posts: list[dict[str, Any]] = []

    for rev in daily_reviews:
        md_path = rev_dir / f"{rev.date}.md"
        owner_note = ""
        if md_path.exists():
            try:
                existing_txt = md_path.read_text(encoding="utf-8")
                owner_note = _extract_owner_note(existing_txt)
            except Exception:
                owner_note = ""

        coins_head = " / ".join(rev.coins[:4]) + (" 等" if len(rev.coins) > 4 else "")
        title = f"{rev.date} · 实盘交割复盘（{coins_head} · {rev.trade_count} 笔）"
        summary = format_objective_summary(rev)
        note_block = owner_note if owner_note else EMPTY_NOTE_PLACEHOLDER

        lines = [
            "---",
            f'title: "{title}"',
            f'date: "{rev.date}"',
            f'slug: "{rev.slug}"',
            'kind: "review"',
            'tag: "#实盘复盘"',
            f"trade_count: {rev.trade_count}",
            f"win_count: {rev.win_count}",
            f"loss_count: {rev.loss_count}",
            f"win_rate: {rev.win_rate}",
            f"gross_pnl_u: {rev.gross_pnl_u}",
            f"total_fee_u: {rev.total_fee_u}",
            f"total_funding_u: {rev.total_funding_u}",
            f"net_pnl_u: {rev.net_pnl_u}",
            f"locked: {str(bool(owner_note)).lower()}",
            f"accounts: {json.dumps(rev.accounts)}",
            "---",
            "",
            "## 交易员复盘手记",
            NOTE_START,
            note_block,
            NOTE_END,
            "",
            "## 当日 OKX 实盘交割明细",
            "",
            "| 账户 | 合约 | 方向×杠杆 | 建仓 → 平仓时间 (时长) | 开仓均价 → 平仓均价 | 手续费 / 资金费 | 净盈亏 (USDT) | 收益率 |",
            "| :--- | :--- | :--- | :--- | :--- | :--- | ---: | ---: |",
        ]
        for t in rev.trades:
            t_range = f"{ms_to_str(t.entry_ms, '%H:%M')} → {ms_to_str(t.exit_ms, '%H:%M')} ({t.duration_str})"
            px_range = f"{fmt_px(t.entry_price)} → {fmt_px(t.exit_price)}"
            cost_str = f"{t.fee_u:+.2f} / {t.funding_u:+.2f} U"
            lines.append(
                f"| {t.account_label} | {t.symbol} | {t.side_cn} {int(t.leverage)}x | {t_range} | {px_range} | {cost_str} | {t.pnl_u:+.2f} U | {t.pnl_ratio_pct:+.1f}% |"
            )

        md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        posts.append(
            {
                "kind": "review",
                "tag": "#实盘复盘",
                "tag_key": "review",
                "slug": rev.slug,
                "url": f"/posts/{rev.slug}/",
                "date": rev.date,
                "sort_ts": rev.trades[0].exit_ms if rev.trades else 0,
                "title": title,
                "summary": owner_note.splitlines()[0].strip() if owner_note else summary,
                "owner_note": owner_note,
                "pnl_u": rev.net_pnl_u,
                "trade_count": rev.trade_count,
                "win_rate": rev.win_rate,
                "accounts": rev.accounts,
                "review": rev,
            }
        )

    return posts


def load_note_markdowns(journal_root: Path) -> list[dict[str, Any]]:
    """Load standalone essays (`#交易思考`) and single-trade deep dives (`#单笔深潜`) from `content/notes/*.md`."""
    notes_dir = journal_root / "content" / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    posts: list[dict[str, Any]] = []

    for md_path in sorted(notes_dir.glob("*.md")):
        try:
            raw = md_path.read_text(encoding="utf-8")
            meta, body = _split_frontmatter(raw)
            slug = str(meta.get("slug") or md_path.stem)
            date_str = str(meta.get("date") or slug[:10])
            title = str(meta.get("title") or slug)
            tag = str(meta.get("tag") or "#交易思考")
            tag_key = "deepdive" if "深潜" in tag or "单笔" in tag else "essay"
            summary = str(meta.get("summary") or "")
            if not summary:
                for ln in body.splitlines():
                    s = ln.strip().lstrip("#").strip()
                    if s and not s.startswith("<!--"):
                        summary = s[:110]
                        break
            pnl_val = float(meta["pnl_u"]) if meta.get("pnl_u") is not None else None
            posts.append(
                {
                    "kind": "note",
                    "tag": tag,
                    "tag_key": tag_key,
                    "slug": slug,
                    "url": f"/posts/{slug}/",
                    "date": date_str,
                    "sort_ts": int(meta.get("sort_ts") or 9999999999999),
                    "title": title,
                    "summary": summary,
                    "body_md": body,
                    "pnl_u": pnl_val,
                    "meta": meta,
                }
            )
        except Exception:
            continue

    return posts
