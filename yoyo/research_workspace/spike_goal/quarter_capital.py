"""Value the quarterly M1 experiment with unmodified native fills for unaffected tickets.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.quarter_capital <directory>
"""
import sys
from pathlib import Path

from . import depth_capital as dc
from . import peers as p
from . import quarter as q

FEED = "2f8864f2e7f93f412821296896b9127d2a08c782ce88abaf3a36f7615aefa075"


def reference(name, ledgers):
    assert len(ledgers) == 1
    return ledgers[0]["periods"][name]


def main(path):
    target = path / "okx26-quarter-capital.json.gz"
    if target.exists():
        raise FileExistsError(target)
    feed = p.archive(path / "okx26-quarter.json.gz", FEED)
    assert feed["inputs"] == [dc.FEED, q.PRIOR]
    ledger = p.archive(q.BASE / "okx26-depth-capital.json.gz", q.PRIOR)
    assert ledger["engine"]["inputs"][0] == dc.FEED
    dc.run(path, target, feed, FEED, __file__, [ledger], reference, prior_hashes=[q.PRIOR])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
