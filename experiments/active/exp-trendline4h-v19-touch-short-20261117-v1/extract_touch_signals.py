"""Extract causal V1.9 4H trendline 1H 'touch' events and check trade/control window 1H coverage."""
from __future__ import annotations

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
CTRL_RADIUS_H = 720
STOP_BARS = 11
POST_TRACK_H = 1440  # 60 days forward window (clamped at CUTOFF_MS - H1_MS)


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


def load_merged_1h(raw_sym: str) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for root_dir in (H1_BASE, H1_SUPP):
        p = root_dir / f"okx_{raw_sym}_1H.csv"
        if p.exists():
            frames.append(pd.read_csv(p, dtype=str)[["ts", "open", "high", "low", "close"]])
    if not frames:
        return pd.DataFrame(columns=["ts", "open", "high", "low", "close"])
    df = pd.concat(frames, ignore_index=True)
    df["ts_int"] = df["ts"].astype("int64")
    df = df[df["ts_int"] + H1_MS <= CUTOFF_MS].copy()
    # Verify no conflicting OHLC for overlapping timestamps
    if df["ts_int"].duplicated().any():
        dups = df[df["ts_int"].duplicated(keep=False)].copy()
        for c in ("open", "high", "low", "close"):
            dups[c + "_f"] = dups[c].astype(float)
        grp = dups.groupby("ts_int")[["open_f", "high_f", "low_f", "close_f"]].nunique()
        if (grp > 1).any().any():
            raise ValueError(f"Conflicting 1H candles detected for {raw_sym}")
        df = df.drop_duplicates(subset=["ts_int"], keep="first")
    df = df.sort_values("ts_int").reset_index(drop=True)
    return df


def main() -> int:
    h4_files = sorted(H4_DIR.glob("*.csv"))
    all_events: list[dict] = []
    touch_rows: list[dict] = []
    break_count = 0
    window_gaps: list[dict] = []
    total_win_bars = 0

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
        first_4h_ms = int(df4["ts"].min()) if len(df4) else 0
        df1 = load_merged_1h(raw_sym)
        if df1.empty:
            continue
        hourly = [
            {
                "time": int(r.ts_int),
                "open": float(r.open),
                "high": float(r.high),
                "low": float(r.low),
                "close": float(r.close),
            }
            for r in df1.itertuples(index=False)
        ]
        ev_list = rules.events(symbol, four_hour, hourly, CUTOFF_MS)
        sym_touches = []
        for ev in ev_list:
            all_events.append(ev)
            if ev["kind"] == "touch":
                sym_touches.append(ev)
                touch_rows.append({**ev, "raw_sym": raw_sym})
            elif ev["kind"] == "break":
                break_count += 1

        if sym_touches:
            have_ts = set(int(x) for x in df1["ts_int"])
            spans = []
            for ev in sym_touches:
                c_ms = int(ev["candle_ms"])
                a = max(first_4h_ms, c_ms - (CTRL_RADIUS_H + STOP_BARS) * H1_MS)
                b = min(CUTOFF_MS - H1_MS, c_ms + POST_TRACK_H * H1_MS)
                spans.append((a, b))
            for a, b in merge_intervals(spans):
                cur = None
                t = a
                miss_sym = []
                while t <= b:
                    if t not in have_ts:
                        if cur is None:
                            cur = t
                    else:
                        if cur is not None:
                            miss_sym.append((cur, t - H1_MS))
                            cur = None
                    t += H1_MS
                if cur is not None:
                    miss_sym.append((cur, b))
                for ma, mb in merge_intervals(miss_sym):
                    cnt = (mb - ma) // H1_MS + 1
                    total_win_bars += cnt
                    window_gaps.append(
                        {
                            "symbol": symbol,
                            "raw_sym": raw_sym,
                            "start_ms": ma,
                            "end_ms": mb,
                            "bars": cnt,
                        }
                    )

        if idx % 100 == 0:
            print(f"processed {idx}/{len(h4_files)} symbols (touches={len(touch_rows)})...", flush=True)

    pd.DataFrame(touch_rows).to_csv(HERE / "raw_touch_events.csv", index=False)
    pd.DataFrame(window_gaps).to_csv(HERE / "h1_missing_spans.csv", index=False)
    summary = {
        "symbols_scanned": len(h4_files),
        "raw_touch_events": len(touch_rows),
        "raw_break_events": break_count,
        "symbols_with_touch": len({r["symbol"] for r in touch_rows}),
        "window_missing_symbols": len({r["raw_sym"] for r in window_gaps}),
        "window_missing_spans": len(window_gaps),
        "window_missing_bars": total_win_bars,
        "estimated_window_requests": sum((r["bars"] + 99) // 100 for r in window_gaps),
    }
    (HERE / "touch_extract_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
