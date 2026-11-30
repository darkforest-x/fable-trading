"""Resolve an already published OKX settlement to its exact public journal entry."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

INDEX_NAME = "published-trades.json"
PUBLIC_ENTRY = re.compile(r"/posts/\d{4}-\d{2}-\d{2}-real-review/\?trade=okx-[a-f0-9]{6}#tvWorkbenchSection")


def settlement_key(primary, position_id, symbol, side, exit_ms):
    if not str(position_id or "").isdecimal() or not symbol or side not in ("long", "short") or not exit_ms:
        return None
    parts = ["primary" if primary else "sub", str(position_id), symbol, side, int(exit_ms)]
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def write_published_index(cache_dir, reviews):
    entries, duplicates = {}, set()
    for review in reviews:
        ids = Counter(trade.trade_id for trade in review.trades)
        for trade in review.trades:
            key = trade.extra.get("journal_key")
            if not key or ids[trade.trade_id] != 1:
                continue
            path = f"/posts/{review.slug}/?trade={trade.trade_id}#tvWorkbenchSection"
            if key in entries:
                duplicates.add(key)
            elif PUBLIC_ENTRY.fullmatch(path):
                entries[key] = path
    for key in duplicates:
        del entries[key]
    cache_dir.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=cache_dir, delete=False) as stream:
        json.dump(entries, stream)
    Path(stream.name).replace(cache_dir / INDEX_NAME)


@lru_cache(maxsize=1)
def _load(path, version):
    with path.open() as source:
        content = json.load(source)
    return content if isinstance(content, dict) else {}


def attach_published_links(closed, primary, path=None):
    path = path or Path.home() / "spike-journal" / "cache" / INDEX_NAME
    try:
        entries = _load(path, path.stat().st_mtime_ns)
    except (OSError, ValueError):
        return
    for row in closed:
        if row.get("owned_settlement") or row.get("close_reason") != "exchange" or not row.get("closed"):
            continue
        key = settlement_key(primary, row.get("pos_id"), row.get("symbol"), row.get("side"), round(row["closed"] * 1000))
        relative = entries.get(key)
        if isinstance(relative, str) and PUBLIC_ENTRY.fullmatch(relative):
            row["journal_url"] = "https://blog.spikeok.com" + relative
