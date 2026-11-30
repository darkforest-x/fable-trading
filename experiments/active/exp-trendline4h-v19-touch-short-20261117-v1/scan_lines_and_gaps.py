"""Scan V1.9 4H descending resistance lines across all 528 OKX swaps and audit 1H coverage."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from yoyo.monitor import trendline_break_rules as rules  # noqa: E402

CFG = json.loads((HERE / "config.json").read_text())
H4_DIR = ROOT / CFG["data"]["four_hour"]
H1_BASE = ROOT / CFG["data"]["one_hour_base"]
H1_SUPP = ROOT / CFG["data"]["one_hour_supplement"]
CUTOFF_MS = int(CFG["data"]["cutoff_ms"])
H1_MS = rules.ONE_HOUR_MS
H4_MS = rules.FOUR_HOUR_MS
PRE_HOURS = 12


def merge_intervals(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if a > b:
            continue
        if out and a <= out[-1][1] + H1_MS:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--post-hours", type=int, default=0)
    args = parser.parse_args()
    post_hours = args.post_hours

    h4_files = sorted(H4_DIR.glob("*.csv"))
    line_rows: list[dict] = []
    gap_rows: list[dict] = []
    total_missing_bars = 0
    symbols_needing_fetch = 0

    for idx, path in enumerate(h4_files, 1):
        base = path.stem.split("_USDT_SWAP_4H_")[0].removeprefix("okx_")
        symbol = f"{base}-USDT-SWAP"
        raw_sym = f"{base}_USDT_SWAP"
        df4 = pd.read_csv(path, usecols=["ts", "open", "high", "low", "close"])
        four_hour = [
            {
                "time": int(r.ts),
                "open": float(r.open),
                "high": float(r.high),
                "low": float(r.low),
                "close": float(r.close),
            }
            for r in df4.itertuples(index=False)
        ]
        source = rules._closed_bars(four_hour, H4_MS, CUTOFF_MS)
        lines = rules._lines_by_contiguous_4h_segment(source, CUTOFF_MS)
        first_4h_ms = source[0].time if source else 0
        last_4h_close_ms = (source[-1].time + H4_MS) if source else CUTOFF_MS

        needed_spans: list[tuple[int, int]] = []
        for line in lines:
            end_ms = line.touch_until_ms if line.touch_until_ms is not None else line.retired_ms
            if end_ms is None:
                end_ms = last_4h_close_ms
            end_ms = min(end_ms, CUTOFF_MS)
            if end_ms < line.known_ms:
                continue
            line_rows.append(
                {
                    "symbol": symbol,
                    "raw_sym": raw_sym,
                    "a_ms": line.a.time,
                    "a_price": line.a.price,
                    "b_ms": line.b.time,
                    "b_price": line.b.price,
                    "born_ms": line.born_ms,
                    "known_ms": line.known_ms,
                    "retired_ms": line.retired_ms,
                    "touch_until_ms": line.touch_until_ms,
                    "end_ms": end_ms,
                }
            )
            start_bar = max(first_4h_ms, line.known_ms - PRE_HOURS * H1_MS)
            end_bar = min(CUTOFF_MS - H1_MS, end_ms + post_hours * H1_MS)
            needed_spans.append((start_bar - (start_bar % H1_MS), end_bar - (end_bar % H1_MS)))

        merged_need = merge_intervals(needed_spans)
        if not merged_need:
            continue

        have_ts: set[int] = set()
        for root_dir in (H1_BASE, H1_SUPP):
            h1_path = root_dir / f"okx_{raw_sym}_1H.csv"
            if h1_path.exists():
                df1 = pd.read_csv(h1_path, usecols=["ts"])
                have_ts.update(int(x) for x in df1["ts"])

        missing_pts: list[tuple[int, int]] = []
        for a, b in merged_need:
            cur_start = None
            t = a
            while t <= b:
                if t not in have_ts:
                    if cur_start is None:
                        cur_start = t
                else:
                    if cur_start is not None:
                        missing_pts.append((cur_start, t - H1_MS))
                        cur_start = None
                t += H1_MS
            if cur_start is not None:
                missing_pts.append((cur_start, b))

        missing_merged = merge_intervals(missing_pts)
        if missing_merged:
            symbols_needing_fetch += 1
            for a, b in missing_merged:
                cnt = (b - a) // H1_MS + 1
                total_missing_bars += cnt
                gap_rows.append(
                    {
                        "symbol": symbol,
                        "raw_sym": raw_sym,
                        "start_ms": a,
                        "end_ms": b,
                        "bars": cnt,
                    }
                )
        if idx % 100 == 0:
            print(f"scanned {idx}/{len(h4_files)} symbols...", flush=True)

    pd.DataFrame(line_rows).to_csv(HERE / "v19_lines.csv", index=False)
    pd.DataFrame(gap_rows).to_csv(HERE / "h1_missing_spans.csv", index=False)
    summary = {
        "symbols_scanned": len(h4_files),
        "total_v19_lines": len(line_rows),
        "symbols_with_lines": len({r["symbol"] for r in line_rows}),
        "symbols_needing_1h_fetch": symbols_needing_fetch,
        "missing_span_count": len(gap_rows),
        "total_missing_1h_bars": total_missing_bars,
        "estimated_okx_requests_at_100_per_page": sum((r["bars"] + 99) // 100 for r in gap_rows),
    }
    (HERE / "scan_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
