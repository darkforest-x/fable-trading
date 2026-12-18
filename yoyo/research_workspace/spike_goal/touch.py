"""Resolve a flagged OHLC order by checking the official OKX transaction sequence.

Only a diagnostic for a position with a new fee breakeven after TP1. No price matching
or fill substitution. Verify the same five-minute extrema and timestamps first.
"""
import hashlib
import io
import math
import zipfile

import numpy as np
import pandas as pd

from . import capital as c
from . import funding as f

EVENT = "2025-12-22/YB-M1-C-3120"
URL = ("https://static.okx.com/cdn/okex/traderecords/trades/daily/20251226/"
       "YB-USDT-SWAP-trades-2025-12-26.zip")


def sequence(prices, first, second, protection):
    i = int(np.flatnonzero(prices >= first)[0])
    j = int(np.flatnonzero(prices >= second)[0])
    assert i <= j
    return i, j, bool((prices[i+1:j] <= protection).any())


def check(ticket, ohlc):
    assert ticket["event"] == EVENT and ticket["side"] == 1 and ticket["draw"] == 0
    t = ticket["legs"][1]["exit_time"]
    assert t == ticket["legs"][0]["exit_time"] == 1766722800000
    assert min(ohlc) > ticket["stop"]
    be = math.ceil(ticket["price"] * (1+c.TAKER) / (1-c.TAKER) / c.TICK - 1e-8) * c.TICK
    payload = f.get(URL)
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        names = [s for s in z.namelist() if s.endswith(".csv")]
        assert len(names) == 1
        with z.open(names[0]) as stream:
            raw = pd.read_csv(stream, float_precision="round_trip")
    assert set(raw.instrument_name) == {ticket["symbol"]}
    raw = raw.loc[(raw.created_time >= t-300000) & (raw.created_time < t)]
    assert np.isfinite(raw[["price","size"]]).all().all() and (raw["size"] > 0).all()
    assert (raw.groupby("trade_id")[["price","size"]].nunique() == 1).all().all()
    trades = raw.sort_values(["created_time","trade_id"]).drop_duplicates("trade_id")
    assert trades.trade_id.is_monotonic_increasing
    prices = trades.price.to_numpy()
    assert list(ohlc) == [prices[0], max(prices), min(prices), prices[-1]]
    i, j, stopped = sequence(prices, *ticket["targets"], be)
    points = trades.iloc[[i,j]][["created_time","trade_id","price"]].to_dict("records")
    return dict(url=URL, sha256=hashlib.sha256(payload).hexdigest(), event=EVENT, count=len(trades),
                ohlc=ohlc, protection=be, first_second=points, between_low=float(min(prices[i:j+1])),
                protection_before_second=stopped)
