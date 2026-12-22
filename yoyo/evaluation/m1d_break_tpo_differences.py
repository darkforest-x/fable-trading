"""Attribute only the archived OKX cross-timeframe discrepancies to OHLC fields.

The 5m reaggregation mirrors the parent interval. No saved candles or changed orders.
"""

from __future__ import annotations

import hashlib
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_break_tpo as original
from yoyo.evaluation import m1d_break_tpo_audit as audit


def compare(row, client):
    start, end = original.prev.bounds(row.week)[1], row.confirm_ms
    first = (row.first_block_ms - start) // original.BLOCK
    _, direct = client.window(row.symbol, start, end)
    assert (
        hashlib.sha256(direct.astype("<i8").tobytes()).hexdigest() == row.prefix_sha256
    )
    result = {"trade_id": row.trade_id, "split": row.split, "review": row.review}
    for minutes in (15, 5):
        mat = audit.okx_intraday(client, row.symbol, start, end, minutes)
        if mat is None or not np.array_equal(
            mat[:, 0], np.arange(start, end, 60000 * minutes)
        ):
            result[str(minutes)] = {"missing": True}
            continue
        bars = np.rint(mat[:, 1:].reshape(-1, 30 // minutes, 4) * original.S).astype(
            np.int64
        )
        other = np.column_stack(
            [bars[:, 0, 0], bars[:, :, 1].max(1), bars[:, :, 2].min(1), bars[:, -1, 3]]
        )
        mon_high = int(other[:48, 1].max())
        breach = next(i for i in range(48, len(other)) if other[i, 1] > mon_high)
        counts, poc, _, _, _, left, span = audit.rebuild(other[breach:])
        result[str(minutes)] = {
            "ohlc_differences": (other != direct).sum(0).tolist(),
            "blocks_different": int((other != direct).any(1).sum()),
            "event_range_differences": int(
                (other[first:, 1:3] != direct[first:, 1:3]).any(1).sum()
            ),
            "same_start": breach == first,
            "same_heat": np.array_equal(
                counts, np.fromstring(row.heat, dtype=int, sep=",")
            ),
            "same_poc_row": int(poc) == row.poc_row,
            "same_selection": bool(
                (2 * left[poc] + span <= 160 * mon_high) == row.selected
            ),
        }
    return result


def main():
    root = original.ROOT
    audit_path = root / "audit/context_okx26.csv.gz"
    ids = pd.read_csv(audit_path).query("status == 'prefix_mismatch'").trade_id
    data = pd.read_csv(
        root / "results/orders_okx26.csv.gz", float_precision="round_trip"
    )
    subset = data[data.trade_id.isin(ids)]
    assert len(subset) == len(ids)
    client = original.History()
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(lambda row: compare(row, client), subset.itertuples()))
    result = {
        "audit_sha256": original.digest(audit_path),
        "generator_commit": subprocess.check_output(
            ["git", "log", "-1", "--format=%H", "--", __file__], text=True
        ).strip(),
        "builder_sha256": original.digest(Path(__file__)),
        "records": records,
    }
    original.write(root / "audit_differences.json", result)


if __name__ == "__main__":
    main()
