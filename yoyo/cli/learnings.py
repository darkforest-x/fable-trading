"""Find past decisions in docs/learnings without rewriting or duplicating the notes.

Filenames and titles give approximate topics. Always search the full text for
keywords so that a missing tag never hides a result from an unfiltered query.
"""
from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

NOTES = Path(__file__).resolve().parents[2] / "docs" / "learnings"
TOPICS = {
    "research": r"selection|research|feature|evidence|holdout|parameter|causal|leak|future|sample|random|control|baseline|oos|bias|前视|随机|样本|对照|因果|偏差|显著",
    "backtest": r"profit|loss|trade|order|backtest|fee|cost|fill|slippage|margin|drawdown|stake|nautilus|vectorbt|回测|滑点|费用|费率|成交|杠杆|回撤|仓位",
    "strategy": r"breakout|candle|reclaim|playbook|signal|trend|monday|breadth|wick|cloud|stop|target|entry|exit|策略|趋势线|周一|宽度|插针|云带|止损|入场|止盈|出场",
    "data": r"symbol|market|timeframe|dataset|storage|exchange|ohlc|kline|binance|okx|timestamp|cache|parquet|csv|数据|外盘|行情|时区|缓存|时间戳|k线",
    "models": r"3060|detection|yolo|label|gold|model|training|detector|split|crop|标注|标签|模型|训练|金标|检测器|裁剪",
    "paper": r"paper|account|ledger|replay|alert|score|notification|模拟|账户|账本|回放|提醒|报警|评分|通知",
    "ops": r"forward|freshness|deploy|worker|vps|pulse|production|heartbeat|实盘|前向|新鲜|部署|脉冲|心跳|服务",
    "client": r"stitch|tradingview|pine|display|layout|css|chart|browser|desktop|swift|mobile|widget|图表|桌面|手机|界面|浏览器|前端",
    "engineering": r"git|commit|builder|contract|parity|migration|project-instruction|import|dependency|pytest|registry|仓库|提交|依赖|测试|注册表|入口文档",
}


def search(directory: Path, words: list[str]):
    """Yield each matching note once, including notes with no recognized topic."""
    terms = [word.casefold() for word in words]
    for path in sorted(directory.rglob("*.md")):
        body = path.read_text(encoding="utf-8")
        if terms:
            text = (path.name + "\n" + body).casefold()
            if not all(term in text for term in terms):
                continue
        title = next((s[2:].strip() for s in body.splitlines() if s.startswith("# ")), path.stem)
        heading = (path.stem + " " + title).casefold()
        topics = [name for name, pattern in TOPICS.items() if re.search(pattern, heading)]
        yield path.relative_to(directory), title, topics or ["other"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keywords", nargs="*", help="All terms must occur in the filename or body")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--topics", action="store_true", help="Count matching notes per topic")
    group.add_argument("--topic", choices=[*TOPICS, "other"], help="Filter by title and filename")
    parser.add_argument("--limit", type=int, default=20, help="Maximum displayed notes, 0 for all")
    args = parser.parse_args(argv)
    if args.limit < 0:
        parser.error("--limit must be zero or positive")
    if not NOTES.is_dir():
        parser.error(f"Missing notes directory: {NOTES}")

    counts = Counter()
    total = 0
    for path, title, topics in search(NOTES, args.keywords):
        if args.topic and args.topic not in topics:
            continue
        total += 1
        if args.topics:
            counts.update(topics)
        elif not args.limit or total <= args.limit:
            print(f"docs/learnings/{path}\t{title}")
    if args.topics:
        for name, count in counts.most_common():
            print(f"{name}\t{count}")
    print(f"total\t{total}")


if __name__ == "__main__":
    main()
