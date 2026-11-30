"""Fetch missing OKX 1H intervals into the experiment's own cache_1h directory.

Never modifies data/crypto/market/okx_swap_1h_windows_20261109; instead stores
newly fetched 1H candles per symbol under cache_1h/ using raw OKX string prices.
"""
from __future__ import annotations

import csv
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from src.data import fetch_okx  # noqa: E402

CFG = json.loads((HERE / "config.json").read_text())
CACHE_DIR = ROOT / CFG["data"]["one_hour_supplement"]
H1_MS = 3_600_000


def request_json(url: str) -> dict:
    last: Exception | None = None
    for attempt in range(8):
        fetch_okx._throttle()
        try:
            req = urllib.request.Request(url, headers=fetch_okx.REQUEST_HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if payload.get("code") == "50011":
                last = RuntimeError(f"rate limit 50011: {payload.get('msg')}")
                time.sleep(min(30, 1.5 * (2 ** attempt)))
                continue
            return payload
        except Exception as exc:
            last = exc
            time.sleep(min(30, 1.5 * (2 ** attempt)))
    raise RuntimeError(f"request failed after retries: {last}")


def fetch_symbol(raw_sym: str, spans: list[tuple[int, int]]) -> str:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"okx_{raw_sym}_1H.csv"
    rows: dict[int, list[str]] = {}
    if path.exists():
        have = pd.read_csv(path, dtype=str)
        for r in have.itertuples(index=False):
            rows[int(r.ts)] = [str(r.ts), str(r.open), str(r.high), str(r.low), str(r.close)]

    inst = raw_sym.replace("_", "-")
    fetched_new = 0
    for start_ms, end_ms in spans:
        # Skip bars already cached in supplement
        missing_ts = [t for t in range(start_ms, end_ms + 1, H1_MS) if t not in rows]
        if not missing_ts:
            continue
        req_start = missing_ts[0]
        req_end = missing_ts[-1]
        after = req_end + H1_MS
        while after > req_start:
            url = f"{fetch_okx.API}?instId={inst}&bar=1H&limit=300&after={after}"
            payload = request_json(url)
            if payload.get("code") != "0":
                raise RuntimeError(f"{raw_sym}: API code={payload.get('code')} msg={payload.get('msg')}")
            page = payload.get("data") or []
            if not page:
                break
            oldest = after
            for r in page:
                ts = int(r[0])
                if ts < oldest:
                    oldest = ts
                if len(r) > 8 and r[8] == "0":
                    continue
                if ts not in rows:
                    fetched_new += 1
                rows[ts] = [str(ts), str(r[1]), str(r[2]), str(r[3]), str(r[4])]
            if oldest >= after:
                break
            after = oldest

    if rows:
        tmp = path.with_suffix(".part")
        with tmp.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["ts", "open", "high", "low", "close"])
            for k in sorted(rows):
                w.writerow(rows[k])
        tmp.replace(path)
    return f"{raw_sym}: +{fetched_new} bars (cache={len(rows)})"


def main() -> int:
    gaps_path = HERE / "h1_missing_spans.csv"
    if not gaps_path.exists():
        raise FileNotFoundError("Run scan_lines_and_gaps.py first")
    df = pd.read_csv(gaps_path)
    if df.empty:
        print("No missing 1H spans to fetch.")
        return 0
    jobs: dict[str, list[tuple[int, int]]] = {}
    for raw_sym, g in df.groupby("raw_sym"):
        jobs[str(raw_sym)] = sorted((int(r.start_ms), int(r.end_ms)) for r in g.itertuples(index=False))

    print(f"Fetching missing 1H spans for {len(jobs)} symbols...", flush=True)
    ok = 0
    failed: list[tuple[str, str]] = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        futs = {pool.submit(fetch_symbol, sym, spans): sym for sym, spans in jobs.items()}
        for idx, fut in enumerate(as_completed(futs), 1):
            sym = futs[fut]
            try:
                msg = fut.result()
                ok += 1
                if idx <= 10 or idx % 50 == 0 or idx == len(jobs):
                    print(f"  [{idx}/{len(jobs)}] {msg}", flush=True)
            except Exception as exc:
                failed.append((sym, str(exc)))
                print(f"  [{idx}/{len(jobs)}] FAILED {sym}: {exc}", flush=True)

    receipt = {"symbols_requested": len(jobs), "succeeded": ok, "failed": failed}
    (HERE / "fetch_receipt.json").write_text(json.dumps(receipt, indent=2))
    print(f"Done: {ok}/{len(jobs)} succeeded, {len(failed)} failed.", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
