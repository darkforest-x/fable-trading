"""Reject a worse M5 delay price before a virtual or funded reservation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_delay_price <directory>
Only the preceding and current closes on the candidate's own clock are visible.
Compare later opening prints after funding and verify the original signal prices.
"""
from math import isfinite
from pathlib import Path
import sys

from . import mac_v6_quote_spacing as prior

m, gap = prior.m, prior.gap


def observe(side, price, closes, times):
    """Read two successive closed M5 prices ending at the unchanged delayed quote."""
    if len(closes) != 2 or len(times) != 2 or times[1]-times[0] != m.o.FIVE:
        raise ValueError("A full M5 interval is required")
    previous, quote = map(float, closes)
    if side not in (-1, 1) or quote != price or not all(isfinite(v) and v > 0 for v in (previous, quote)):
        raise ValueError("Missing or inconsistent quote, previous close or direction")
    return dict(start=int(times[0]), time=int(times[1]), side=side, previous=previous, quote=quote,
                keep=(quote <= previous if side == 1 else quote >= previous))


def select(rows, market, grid):
    """Keep original quote order and payer labels. Rejected quotes have no seat."""
    proof, selected = {}, []
    for row in rows:
        i, symbol, key = row["i"], row["symbol"], row["event"]
        if i < 1 or key in proof:
            raise ValueError("No preceding price or duplicate event")
        interval = slice(i-1, i+1)
        observation = observe(row["side"], row["price"], market[symbol][0][interval], grid[interval])
        proof[key] = dict(observation, symbol=symbol, payer=row["payer"])
        if observation["keep"]:
            selected.append(row)
    return proof, selected


def bucket(proof, records):
    """After admission, join the next M5 price labels by event and local clock."""
    assert proof.keys() == records.keys()
    for key, item in proof.items():
        assert all(item[k] == records[key][k] for k in ("quote", "time", "side", "symbol"))
    out = {}
    for name, keep in (("kept", True), ("skipped", False)):
        group = {k: records[k] for k, t in proof.items() if t["keep"] == keep}
        out[name] = dict(gap.summarize(group), payers=sum(proof[k]["payer"] for k in group),
                         ties=sum(proof[k]["quote"] == proof[k]["previous"] for k in group))
    assert out["kept"]["n"]+out["skipped"]["n"] == len(proof)
    return out


def compare(rows, tape, grid, market, events, references, observed, folder, bars):
    result = prior.compare(rows, tape, grid, market, events, references, observed, folder, bars,
                           screen=select, arm="delay")
    result["groups"] = bucket(result["proof"], observed["records"])
    return result


def verify(result):
    """Cross-check recent original quotes against the separately truncated native study."""
    prefix = m.p.archive(gap.PREFIX, gap.DIGEST)
    assert gap.DIGEST in result["inputs"] and not prefix["failures"]
    assert prefix["window"] == result["windows"]["recent"]
    decisions = result["periods"]["recent"]["all"]["proof"]
    assert len(decisions) == 410 and decisions.keys() == prefix["proof"].keys()
    for k, item in decisions.items():
        stamp = prefix["proof"][k]
        signal = stamp["row"]
        assert (item["symbol"], item["side"]) == (signal["symbol"], signal["side"])
        assert (item["start"], item["previous"]) == (signal["t"], signal["close"])
        assert (item["time"], item["quote"]) == (stamp["quote"], stamp["price"])
        assert item["keep"] == (signal["side"]*(stamp["price"]-signal["close"]) <= 0)
    result["native_quotes"] = len(decisions)
    for clocks in result["periods"].values():
        original = clocks["all"]["proof"]
        matched = clocks["matched"]["proof"]
        assert matched.keys() == clocks["random1"]["proof"].keys() == clocks["random2"]["proof"].keys()
        assert all(v == original[k] for k, v in matched.items())


if __name__ == "__main__":
    prior.generate(Path(sys.argv[1])/"okx26-mac-v6-delay-price.json.gz", "delay", compare, [__file__], verify)
