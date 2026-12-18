"""Collect realized public OKX USDT perpetual funding for the locked research periods."""
import csv
import gzip
import hashlib
import io
import json
import math
import subprocess
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .observe import PERIODS, ROOT

EIGHT = 28800000
BASE = ROOT / "data/research/cloud_close_okx_funding_20261109"


def merge(rates, t, rate):
    if not math.isfinite(rate) or (t in rates and abs(rates[t] - rate) > 1e-14):
        raise ValueError(f"Conflicting funding rate at {t}")
    rates[t] = rate


def get(url):
    for attempt in range(4):
        try:
            return subprocess.check_output(["curl", "-fsSL", "--max-time", "30", url])
        except subprocess.CalledProcessError:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def load(symbol):
    if symbol not in [s + "-USDT-SWAP" for s in ("ETH", "SOL", "XRP", "DOGE", "SUI")]:
        raise ValueError("Outside original desk universe")
    start, end = PERIODS["preceding"][0], PERIODS["primary"][1]
    return load_span(symbol, start, end)


def load_span(symbol, start, end):
    """Use the same OKX archives from a fully covered UTC day through December 1."""
    if not symbol.endswith("-USDT-SWAP") or not symbol[:-10].isalnum():
        raise ValueError("Invalid perpetual identifier")
    if not PERIODS["preceding"][0] <= start < end == PERIODS["primary"][1]:
        raise ValueError("Outside the archived year")
    rates, sources = {}, {}
    first_month = datetime.fromtimestamp(start/1000, timezone.utc).strftime("%Y-%m")
    for month in ["2025-12"] + [f"2026-{n:02d}" for n in range(1,12)]:
        if month < first_month:
            continue
        name = f"{symbol}-fundingrates-{month}.zip"
        path = BASE / symbol / name
        url = f"https://static.okx.com/cdn/okex/traderecords/swaprates/monthly/{month.replace('-', '')}/{name}"
        blob = path.read_bytes() if path.exists() else get(url)
        sources[url] = hashlib.sha256(blob).hexdigest()
        with zipfile.ZipFile(io.BytesIO(blob)) as z, z.open(name[:-3]+"csv") as f:
            for row in csv.DictReader(io.TextIOWrapper(f)):
                if row["instrument_name"] != symbol:
                    raise ValueError(symbol)
                merge(rates, int(row["funding_time"]), float(row["funding_rate"]))
    # Monthly archives are partitioned at UTC+8. Fetch the final two UTC ticks via public history.
    url = f"https://www.okx.com/api/v5/public/funding-rate-history?instId={symbol}&after={end+1}&limit=100"
    body = get(url)
    sources[url] = hashlib.sha256(body).hexdigest()
    for row in json.loads(body)["data"]:
        if row["instId"] != symbol:
            raise ValueError("Funding symbol mismatch")
        merge(rates, int(row["fundingTime"]), float(row["realizedRate"]))
    times = sorted(t for t in rates if start <= t <= end)
    if not times or times[0] != start or times[-1] != end or max(y-x for x,y in zip(times,times[1:])) > EIGHT:
        raise ValueError(f"Missing {symbol} funding")
    return dict(sources=sources, ticks=[[t,rates[t]] for t in times])


def main(path):
    out = path/"okx5-funding.json.gz"
    if out.exists():
        raise FileExistsError(out)
    with gzip.open(path/"okx5-reviews.json.gz") as f:
        symbols = json.load(f)["symbols"][1:]
    with ThreadPoolExecutor(max_workers=4) as pool:
        data = dict(zip(symbols, pool.map(load, symbols)))
    print({s:len(v["ticks"]) for s,v in data.items()})
    result = dict(created=datetime.now(timezone.utc).isoformat(), data=data)
    with out.open("xb") as f:
        f.write(gzip.compress(json.dumps(result, allow_nan=False, separators=(",",":")).encode(), mtime=0))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
