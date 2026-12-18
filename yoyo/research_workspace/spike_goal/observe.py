"""Capture native desk reviews as they first become visible. No signal is a fill.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.observe --out <directory>
on the Mac containing the hash-pinned local Playbook modules and OKX FullHistoryStore.
"""
import argparse
import copy
import gzip
import hashlib
import inspect
import json
import platform
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

QUARTER = 900000
FIVE = 300000
ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).resolve().parents[1]
RUNTIME = Path.home() / "Library/Application Support/Fable/ImpulseMonitor"
DESK = {
    "playbook_forward.py": "5d7de6d1553b1ce1de38d44235518a277f0846b79cb717da58865982939d0fd0",
    "playbook_paper.py": "c34e008316ceacb472d35d8a7cb1bb34a4f993055e2e6d688d67062ce4430828",
    "playbook_build.py": "579b190c76aab6a144e95f5a2f5bdbcc36887a6dd4d803512a89cd459fbf585d",
    "playbook_native/paper/main.swift": "bd876b1bf3af0fb80179b979285c86af4ba62b90894fd9a51aa68f04bb18226c",
}


def millis(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()*1000)


PERIODS = {"preceding": (millis("2025-12-01"), millis("2026-06-01")),
           "primary": (millis("2026-06-01"), millis("2026-12-01"))}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_adapter():
    # Local desk files are owner work in progress. Never stage them or alter the running desk.
    for path, expected in DESK.items():
        if sha(SOURCE/path) != expected:
            raise ValueError(f"Changed local Playbook source: {path}")
    from .. import playbook_build, playbook_forward, playbook_paper
    return playbook_build, playbook_forward, playbook_paper


def capture(forward):
    """Reuse the exact desk scan with one fixed clock and a review sink at every prefix.

    Only remove the latest-only reporting guard. Prefix.advance feeds closed bars in
    chronological order. The paper database, quote service and order loop are never called.
    """
    src = inspect.getsource(forward.scan)
    changes = (
        ("cut, ends = common_close(runtime, now)", "cut, ends = now, {}"),
        ("            if at != cut:\n                continue\n", ""),
        ('result["reviews"].append(a)', 'result["reviews"].append(dict(deepcopy(a), observed=at))'),
    )
    for old, new in changes:
        if src.count(old) != 1:
            raise ValueError("Unexpected desk clock")
        src = src.replace(old, new)
    namespace = dict(vars(forward), deepcopy=copy.deepcopy)
    exec(compile(src, "<pinned-closed-prefix>", "exec"), namespace)
    return namespace["scan"]


def weeks(window, start, end):
    """Rebuild the overlapping NY Monday on each side, excluding the expiry tick."""
    now = start
    while now < end:
        w = window(now)
        cut = min(w["expires"] - QUARTER, end - QUARTER)
        if cut >= w["end"] + QUARTER and cut >= start:
            yield w, cut
        assert w["expires"] > now
        now = w["expires"]


def decisions(batch, start, end, paper, forward):
    """Freeze eligibility at observation, assess the next 5m price without revising history."""
    rows = []
    for a in batch["reviews"]:
        t, sym = a["observed"], a["symbol"]
        if t < start or t >= end:
            continue
        record = dict(t=t, week=batch["week"], expires=min(end, batch["expires_ms"]),
                      event=batch["week"] + "/" + a["key"], symbol=sym, model=a["model"],
                      side=a["side"], score=a["score"], close=a["close"], follow=a["follow"],
                      source=a.get("native", {}).get("type", "follow"),
                      evidence=hashlib.sha256(json.dumps(a, sort_keys=True, allow_nan=False).encode()).hexdigest())
        rows.append(record)
        try:
            record["plan"] = paper.plan(a, a["close"])
        except ValueError as error:
            record["skip"] = str(error)
            continue
        if t + FIVE >= record["expires"]:
            record["skip"] = "expired"
            continue
        with forward.connect(RUNTIME, sym) as db:
            seen, after = forward._read(db, sym, "5m", FIVE, t-FIVE, t+FIVE)
        if a["close"] != seen[4]:
            raise ValueError("Decision price disagrees with closed 5m prefix")
        record.update(entry_time=t+FIVE, entry=after[4])
        try:
            record["levels"] = paper.plan(a, after[4])
        except ValueError as error:
            record["skip"] = "next_quote/" + str(error)
    return rows


def run():
    build, forward, paper = load_adapter()
    reader = capture(forward)
    inputs = dict(DESK)
    for name in ["playbook_follow.py", "playbook_lines.py", "playbook_judge.py", "playbook_blind.py"]:
        inputs[name] = sha(SOURCE/name)
    jobs = [(name, w, cut) for name, bounds in PERIODS.items() for w, cut in weeks(forward.week_window, *bounds)]
    with tempfile.TemporaryDirectory() as root:
        exe = build.build(Path(root))
        inputs["swift"] = sha(exe.parent / "Source.swift")

        def job(params):
            name, w, cut = params
            batch = reader(RUNTIME, exe, cut)
            assert w["week"] == batch["week"] and batch["close_ms"] == cut
            rows = decisions(batch, *PERIODS[name], paper, forward)
            # Rerun selected exact prefixes, truncating even the inputs available on disk.
            if w["week"] in ("2026-06-08", "2026-10-26", "2026-02-02") and rows:
                at = rows[len(rows)//2]["t"]
                prefix = reader(RUNTIME, exe, at)
                assert prefix["reviews"] == [a for a in batch["reviews"] if a["observed"] <= at]
                checked = at
            else:
                checked = None
            return dict(period=name, week=w["week"], start=w["start"], cutoff=cut,
                        prefix_check=checked, rows=rows)

        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = list(pool.map(job, jobs))
    assert inputs == {**inputs, **{name: sha(SOURCE/name) for name in inputs if name != "swift"}}
    return dict(created=datetime.now(timezone.utc).isoformat(), units="UTC milliseconds, USDT",
                versions=[platform.python_version(), subprocess.check_output(["swiftc","--version"], text=True)],
                sources=inputs, windows=PERIODS, symbols=forward.SYMBOLS, batches=batches)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    path = args.out / "okx5-reviews.json.gz"
    if path.exists():
        raise FileExistsError(path)
    result = run()
    for name in PERIODS:
        events = [r for b in result["batches"] if b["period"] == name for r in b["rows"]]
        print(name, len(events), Counter(r.get("skip", "eligible") for r in events))
    with path.open("xb") as stream:
        stream.write(gzip.compress(json.dumps(result, allow_nan=False, separators=(",", ":")).encode(), mtime=0))
