"""Measure the prior payer side, a post-hoc contrast on the Mac funding archive.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_prior_payer <directory>
Only observed ticks strictly before confirmation are passed to the predicate.
Use the independently frozen native receipts and repeat original allocation.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_omit_coin as omit
from . import mac_prior_funding as source
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-prior-funding-okx26-20261219-v1"/"okx26-mac-prior-funding.json.gz"
SHA = "1d2a37a675bd8bf14161adaa7fc0378553b3666e57bf07d597b6d439b0179e1d"
RULE = Path(__file__).with_name("radar")/"MacPriorPayer.swift"


def build(tmp):
    main = tmp/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacPriorPayer].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.eligible }))
""")
    exe = tmp/"payer"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def project(v):
    rate,at = v["rate"],v["settlement"]
    assert v["side"] in (-1,1)
    assert (at==0 and rate is None) or (rate is not None and 0<at<v["signal"])
    product = 0. if rate is None else rate*v["side"]
    assert v["keep"]==(product<0)
    return dict(v,keep=product>0)


def evaluate(name,inputs,before,exe):
    book,ref,market,grid = inputs
    old = before["proof"]
    chosen = {k for k,v in old.items() if v["keep"]}
    chain.check_book(source.day.peer.q.pc.subset(book,chosen),before["accounts"],market,grid)
    rows,tape,labels = [],{},[]
    for t in book["tickets"]:
        if t["draw"]:
            continue
        k = t["event"]
        v = project(old[k])
        key = t["symbol"],t["time"]-o.FIVE,t["side"]
        assert key==(v["symbol"],v["signal"],v["side"])
        assert tape.setdefault(key,v)==v
        rows.append({field:v[field] for field in ("side","rate","settlement","signal")})
        labels.append(v["keep"])
    assert source.day.pool.native.invoke(exe,rows)==labels
    assert len(rows)==len(old)==sum(labels)+len(chosen)+before["missing"]+before["zero"]
    data = source.evaluate(name,book,ref,market,grid,tape)
    removed = {k for k,v in data["proof"].items() if not v["keep"]}
    for label,account in data["accounts"].items():
        account["decomposition"] = omit.compare(ref[label],account,removed)
        account["receiver_end"] = before["accounts"][label]["end"]
    return data


def main(root):
    out = root/"okx26-mac-prior-payer.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = source.prior.baseline()
    day = source.day
    pool = p.archive(day.m.M5,day.pool.LEDGER)
    old = p.archive(SOURCE,SHA)
    assert day.pool.LEDGER in result["inputs"]
    assert all(old[k]==result[k]==pool[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    assert old["sources"]["mac_prior_funding.py"]==o.sha(Path(source.__file__))
    result["inputs"].append(SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,source.__file__,
        source.prior.__file__,omit.__file__,day.peer.q.pc.__file__,day.peer.__file__,day.pool.native.__file__,
        day.peer.q.__file__,day.stopped.__file__,chain.__file__,c.__file__])})
    result["swift_version"] = subprocess.check_output(["swiftc","--version"],text=True)
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            base,ref,broad,market,grid = start(name)
            data = old["periods"][name]
            core = evaluate(name,(base,ref,market,grid),data["core"],exe)
            full = evaluate(name,(broad,pool["periods"][name]["accounts"],market,grid),data["full"],exe)
            result["periods"][name] = dict(core=core,full=full)
    result["shared"] = {k:day.peer.overlap({n:d[k] for n,d in result["periods"].items()})
                        for k in ("core","full")}
    assert result["shared"]==old["shared"]
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
