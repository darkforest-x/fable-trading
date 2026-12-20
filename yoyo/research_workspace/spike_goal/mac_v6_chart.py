"""Project only confirmed V6 quote fields from signed offline records into the Mac chart.

Run with .venv/bin/python -m yoyo.research_workspace.spike_goal.mac_v6_chart <output.json>.
This is a display resource. Do not export exits, outcomes, sizes or future prices.
"""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]/"experiments/active"
INPUTS = {
    "native-prefix": "f1da9d8dc594d9faf85a2cc37d78836fdd2aabe97dbc91bc08c64facd50172a3",
    "match-coverage": "265da59457bc25e8f643f07c4fd5964d36e58efec454317b48566e769d8522cb",
    "stop-volatility": "4362b7e944426081b8d06706070ca3708366c8f172aef25af01282d788cd88ee",
}


def load(kind):
    data = (ROOT/f"exp-spike-mac-v6-{kind}-okx26-20261220-v1"/f"okx26-mac-v6-{kind}.json.gz").read_bytes()
    if sha256(data).hexdigest() != INPUTS[kind]:
        raise ValueError(kind)
    return json.loads(gzip.decompress(data))


def project():
    prefix, coverage, ledger = map(load, INPUTS)
    proof = prefix["proof"]
    candidates = coverage["periods"]["recent"]["records"]
    assert not prefix["failures"] and proof.keys() == candidates.keys()
    assert ledger["locked"] == "4/8@2x7"
    start, end = ledger["windows"]["recent"]
    funded = ledger["periods"]["recent"]["all"][ledger["locked"]]["rows"]
    assert funded.keys() <= candidates.keys() and len(funded) == 122 and len(proof) == 410
    output = []
    for k, item in sorted(proof.items(), key=lambda x: (x[1]["quote"], x[0])):
        t, row = candidates[k], item["row"]
        assert start <= row["t"] < item["quote"] == row["t"]+300000 == t["time"] < end
        assert all(t[key] == row[key] for key in ("symbol", "side", "model"))
        assert item["quote"] % 1000 == 0
        if k in funded:
            f = funded[k]
            assert t["payer"] and f["price"] == item["price"] and f["time"] == item["quote"]
            assert all(f[key] == row[key] for key in ("symbol", "side", "model"))
        output.append(dict(symbol=t["symbol"], model=t["model"], long=t["side"] == 1,
                           time=item["quote"]//1000, price=item["price"], funded=k in funded))
    return dict(start=start//1000, end=end//1000, orders=output)


if __name__ == "__main__":
    with Path(sys.argv[1]).open("x") as stream:
        json.dump(project(), stream, separators=(",", ":"), allow_nan=False)
        stream.write("\n")
