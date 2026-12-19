"""Keep rejected V3 attempts eligible until the first admission per weekly V4.2 quote.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_first_funded <directory>
Only admission changes. Use the same frozen representative and the original
paired event labels, but rebuild the spent set independently for each clock.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_seat_at_close as seat
from . import mac_week_anchor as week
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-week-anchor-okx26-20261219-v1"/"okx26-mac-week-anchor.json.gz"
SHA = "6ea5092a3da9a84a132c87970a8e1b09238cd16708fc5f0f5ca2c716694a953e"
RULE = Path(__file__).with_name("radar")/"MacFirstFunded.swift"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
struct Input: Decodable {
    let slots: Int
    let rows: [MacFirstFunded.Message]
}
let data = FileHandle.standardInput.readDataToEndOfFile()
let tape = try JSONDecoder().decode(Input.self, from: data)
var book = MacFirstFunded(slots: tape.slots)
let votes = tape.rows.compactMap { book.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(votes))
""")
    exe = folder/"funded"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def select(items,proof,grid,exe):
    """Use only published parent identity at quote and observed releases in fixed priority."""
    rows = seat.messages([dict(t,draw=0) for t in items],set(),grid)
    offers = []
    for q in rows:
        if q["kind"]:
            k = q["event"]
            assert proof[k]["keep"] and proof[k]["source"]!=""
            q["source"] = proof[k]["source"]
            offers.append(k)

    def run(events):
        data = json.dumps(dict(slots=c.SLOTS,rows=events),allow_nan=False).encode()
        return json.loads(subprocess.check_output([exe],input=data))

    answers = run(rows)
    cut = rows[:len(rows)//2]
    assert run(cut)==answers[:sum(v["kind"] for v in cut)]
    assert len(answers)==len(offers)==len(set(offers))
    return dict(zip(offers,answers))


def account(items,proof,market,grid,exe):
    choices = select(items,proof,grid,exe)
    kept = [t for t in items if choices[t["event"]]!="used"]
    result = c.allocate(kept,market,grid,sample_at=slice(None))
    result["highest"] = float(result.pop("sampled_equity").max())
    statuses = dict(result["skips"])
    statuses.update({v["event"]:"paid" for v in result["accepted"]})
    spent = set()
    for k,choice in choices.items():
        source = proof[k]["source"]
        assert (choice=="used")== (source in spent)
        if choice!="used":
            assert choice==statuses[k]
        if choice=="paid" and source is not None:
            spent.add(source)
    return result,choices


def classify(account,proof):
    """A repeated signal may be a first fill. Use only accepted parents in actual fill order."""
    spent = set()
    groups = {k:[] for k in ("v4","first_batch","retry","recycled")}
    for row in account["accepted"]:
        k = row["event"]
        source = proof[k]["source"]
        if source is None:
            group = "v4"
        else:
            group = "recycled" if source in spent else "first_batch" if proof[k]["role"]=="first" else "retry"
            spent.add(source)
        groups[group].append(row)
    result = {k:dict(n=len(rows),wins=sum(v["net"]>0 for v in rows),net=sum(v["net"] for v in rows))
              for k,rows in groups.items()}
    assert abs(sum(v["net"] for v in result.values())-account["components"]["net"])<1.e-6
    return result


def compare(items,proof,alt,original,market,grid,exe):
    prior = chain.fv.value(items,alt,market,grid)
    assert week.capacity.source.early.summary(prior)=={k:original[k] for k in week.capacity.source.early.summary(prior)}
    before = classify(prior,proof)
    after,votes = account(items,proof,market,grid,exe)
    roles = classify(after,proof)
    assert not roles["recycled"]["n"]
    adverse = chain.cap.downside(items,alt)
    if any(t is not u for t,u in zip(items,adverse)):
        stress,_ = account(adverse,proof,market,grid,exe)
    else:
        stress = after
    effect = chain.effect(prior,after,set())
    details = dict(previous=prior["end"],prior_dd=prior["max_dd"],before=before,after=roles,
                   status=dict(Counter(votes.values())),movement=effect,accepted=after["accepted"],
                   adverse={k:stress[k] for k in ("end","max_dd","trades")})
    details.update({k:after[k] for k in ("end","max_dd","highest","trades","win","components")})
    if original.get("eth"):
        pending = {t["event"]:t["net"] for t in after["accepted"]}
        details["eth"] = {k:dict(status=votes[k],net=pending.get(k),original=v["status"],signal=v["signal"])
                          for k,v in original["eth"].items()}
    return details


def main(root):
    out = root/"okx26-mac-first-funded.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    day = week.day
    result,start,_ = day.m.restore(day.pool.LEDGER)
    assert all(old[k]==result[k] for k in ("versions","costs","risk"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    assert all(old["sources"][v.name]==o.sha(v) for v in map(Path,[week.__file__,week.RULE,chain.fv.__file__,c.__file__]))
    result.update(windows=chain.WINDOWS,swift=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"].append(SHA)
    files = [__file__,RULE,seat.__file__,week.__file__,week.RULE,week.live.both.versions.__file__,chain.__file__,
             chain.fv.__file__,chain.rc.__file__,chain.cap.__file__,chain.cc.__file__,c.__file__]
    result["sources"].update({f.name:o.sha(f) for f in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        observer = week.build(Path(tmp))
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            book,_,market,grid = start(name)
            events = week.messages([t for t in book["tickets"] if not t["draw"]],grid)
            proof = week.label(events,week.verify(events,observer))
            expected = old["periods"][name]
            assert proof==expected["proof"]
            groups = dict(chain.cc.groups([t for t in book["tickets"] if proof[t["event"]]["keep"]]))
            week.capacity.source.early.paired(groups)
            alt = {chain.cap.key(t):t for t in book["alternative"]}
            accounts = {k:compare(items,proof,alt,expected["accounts"][k],market,grid,exe)
                        for k,items in groups.items()}
            result["periods"][name] = dict(accounts=accounts)
            a = accounts["all"]
            print(name,a["before"]["recycled"]["n"],a["after"]["retry"]["n"],a["trades"],
                  round(a["end"],2),round(a["max_dd"]*100,2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))
