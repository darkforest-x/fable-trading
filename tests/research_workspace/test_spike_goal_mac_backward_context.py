import hashlib

import pytest

from yoyo.research_workspace.spike_goal import mac_backward_context as m


def test_exactly_one_v3_reference_per_post_monday_packet():
    first = dict(feed_sha="m",monday=True,cutoff=8)
    rest = dict(feed_sha="r",monday=False,cutoff=20)
    ref = dict(rest,m15=[1])
    ledger = dict(batches=[first,rest],weekly=dict(batches=[ref]))
    assert m.calendar(ledger)==[first,ref]
    ref["cutoff"] += 1
    with pytest.raises(AssertionError):
        m.calendar(ledger)
    ledger["weekly"]["batches"] = []
    with pytest.raises(AssertionError):
        m.calendar(ledger)


def test_all_frozen_native_bridges_reproduce_before_compilation():
    kinds = set()
    for kind,path,digest,source,fn in m.sources():
        data = m.p.archive(path,digest)
        meta = data["sources" if kind=="hour" else "native"]
        assert hashlib.sha256(source().encode()).hexdigest()==meta["bridge"]
        assert meta["engines"]==m.radar.ENGINES and meta["desk"]==m.o.DESK
        assert callable(fn) and kind not in kinds
        kinds.add(kind)
    assert kinds=={"peers","fixed","cross","hour","two","five","half"}
