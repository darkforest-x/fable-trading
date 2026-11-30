"""Scheduled rebuild runner for Spike Journal V3 with Bark/TG failure notification."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import traceback
import urllib.request

from yoyo.journal_blog.__main__ import (
    DEFAULT_DISCIPLINE_DIR,
    DEFAULT_JOURNAL_ROOT,
    build_journal_blog,
)

DEFAULT_IMPULSE_DIR = Path.home() / "Library/Application Support/Fable/ImpulseMonitor"


def _notify_failure(err_summary: str, runtime_dir: Path) -> None:
    title = "Spike Journal · 博客构建失败"
    body = f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n错误: {err_summary[:240]}"
    try:
        from yoyo.monitor import bark

        bark_key = bark.credentials(runtime_dir)
        if bark_key:
            payload = json.dumps(
                {
                    "title": title,
                    "body": body,
                    "group": "spike-journal",
                    "device_key": bark_key,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.day.app/push",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=10).read()
    except Exception:
        pass

    try:
        from yoyo.monitor import telegram

        tg_creds = telegram.credentials()
        if tg_creds and len(tg_creds) == 2:
            token, chat_id = tg_creds
            payload = json.dumps(
                {
                    "chat_id": chat_id,
                    "text": f"{title}\n{body}",
                    "disable_web_page_preview": True,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=10).read()
    except Exception:
        pass


def main() -> int:
    root = DEFAULT_JOURNAL_ROOT
    root.mkdir(parents=True, exist_ok=True)
    log_path = root / "rebuild.log"
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        summary = build_journal_blog(
            root=root,
            discipline_dir=DEFAULT_DISCIPLINE_DIR,
        )
        msg = (
            f"[{ts}] OK: real_trades={summary['real_trades_count']} "
            f"daily_reviews={summary['daily_posts_count']} "
            f"notes={summary['note_posts_count']}\n"
        )
        with log_path.open("a", encoding="utf-8") as f:
            f.write(msg)
        print(msg.strip())
        return 0
    except Exception as exc:
        err_line = f"{type(exc).__name__}: {exc}"
        tb = traceback.format_exc()
        with log_path.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] ERROR: {err_line}\n{tb}\n")
        _notify_failure(err_line, DEFAULT_IMPULSE_DIR)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
