"""Reveal only after the full ten-week batch closes. Reuse native Playbook scoring."""

from __future__ import annotations

import contextlib
import csv
import datetime as dt
import io
import itertools
import subprocess
import sys
import zipfile
from decimal import Decimal
from pathlib import Path

from yoyo.research_workspace import playbook_blind as p
from yoyo.research_workspace.playbook_window import check, sha, write

BASE = Path("data/research/cloud_close_okx_funding_20261109")
EIGHT = 28_800_000


def rates(root, key, trades):
    folder = root / "session/settlement/data/funding"
    folder.mkdir(exist_ok=True, parents=True)
    audit = []
    start, end = key["week_monday_ms"], key["week_end_ms"]
    months = {
        dt.datetime.fromtimestamp((t + EIGHT) / 1000, dt.timezone.utc).strftime("%Y-%m")
        for t in range(start - EIGHT, end + 2 * EIGHT, EIGHT // 2)
    }
    for sym in sorted({key["assets"][leg["asset"]]["real_symbol"] for leg in trades}):
        name = sym.replace("-", "_") + ".csv"
        source = Path("data/funding") / name
        with source.open() as handle:
            values = {
                int(row["funding_time_ms"]): Decimal(row["realized_rate"])
                for row in csv.DictReader(handle)
            }
        sources = [str(source)]
        for month in sorted(months):
            fn = sym + "-fundingrates-" + month + ".zip"
            path = BASE / sym / fn
            if not path.exists():
                path = root.parent / "settlement" / fn
                path.parent.mkdir(exist_ok=True)
                if not path.exists():
                    url = f"https://static.okx.com/cdn/okex/traderecords/swaprates/monthly/{month.replace('-', '')}/{fn}"
                    content = subprocess.check_output(
                        ["curl", "-fsSL", "--retry", "3", "--max-time", "25", url]
                    )
                    with zipfile.ZipFile(io.BytesIO(content)) as z:
                        if z.testzip() is not None:
                            raise ValueError("Invalid OKX archive")
                    path.write_bytes(content)
            with zipfile.ZipFile(path) as z, z.open(fn[:-3] + "csv") as raw:
                for row in csv.DictReader(io.TextIOWrapper(raw)):
                    tick, rate = int(row["funding_time"]), Decimal(row["funding_rate"])
                    if row["instrument_name"] != sym or not rate.is_finite():
                        raise ValueError("Bad rate data")
                    if tick in values and abs(values[tick] - rate) > Decimal("1e-14"):
                        raise ValueError("Rate source disagreement")
                    values[tick] = rate
            sources.append(str(path))
        ids = sorted(t for t in values if start - EIGHT <= t <= end + EIGHT)
        if (
            not ids
            or ids[0] > start
            or ids[-1] < end
            or max(b - a for a, b in itertools.pairwise(ids)) > EIGHT
        ):
            raise ValueError("Funding gap")
        with (folder / name).open("w") as handle:
            w = csv.writer(handle)
            w.writerow(["funding_time_ms", "realized_rate"])
            w.writerows((t, values[t]) for t in ids)
        audit.append(
            {
                "symbol": sym,
                "source": sources,
                "settlements": len(ids),
                "sha256": sha(folder / name),
            }
        )
    write(root / "funding_inputs.json", audit)


def settle(base):
    check(base)
    private = p.read(base / "private.json")
    weeks = sorted(base.glob("week??"))
    if len(weeks) != 10:
        raise ValueError("Ten weeks required")
    plans = []
    for root, date in zip(weeks, private["dates"], strict=True):
        if any(sha(root / k) != v for k, v in p.read(root / "seal.json").items()):
            raise ValueError("Broken seal")
        state = p.read(root / "session/state.json")
        trades = p.ledger(root, state)
        mask = p.read(root / "inputs.json")
        if (
            sha(root / "session/secret_map.json") != mask["commitment"]
            or sha(root / "session/market.sqlite3") != mask["market"]
        ):
            raise ValueError("Identity or price input changed")
        plans.append((root, date, trades))
    for root, date, trades in plans:
        key = p.read(root / "session/secret_map.json")
        if key["week_monday_ny"] != date:
            raise ValueError("Wrong week")
        if not (root / "reveal.json").exists():
            rates(root, key, trades)
            with (
                contextlib.chdir(root.resolve() / "session/settlement"),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                p.score(root)
        if trades and not (root / "trades.csv").exists():
            p.receipts(root)
        print(root.name, date, len(trades), flush=True)
    write(base / "reveal.json", private)


if __name__ == "__main__":
    settle(Path(sys.argv[1]).resolve())
