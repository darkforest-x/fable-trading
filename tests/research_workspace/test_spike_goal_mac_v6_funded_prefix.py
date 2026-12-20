from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_funded_prefix as audit


def test_boundary_change_only_allows_native_observer_injection():
    source = Path(audit.check.__file__).read_text()
    digest = "18903964d97676340e43c06271f1b714a6374a9f845da865f590fffbe49e8683"
    assert audit.previous_observer(source) == digest
    assert audit.previous_observer(source+"\n") != digest
    with pytest.raises(ValueError):
        audit.previous_observer(source.replace("observer=observe", "observer=None"))


def test_funded_union_keeps_losses_and_displacements_without_using_profit():
    def record(active):
        return {"funded": ["4/8@2x7"] if active else []}
    calendar = {"a": record(True), "b": record(True), "c": record(False), "d": record(False)}
    alt = ["a", "c", "RelativeBreak/e"]
    actual = dict(chronological=dict(orders=[dict(event=k) for k in alt], trades=3),
                  delta=dict(added=alt[1:], removed=["b"]))
    assert audit.accounts(dict(calendar=calendar), actual) == {
        "a": "common", "b": "displaced", "c": "restored", "RelativeBreak/e": "supplement"}
    actual["delta"]["removed"].clear()
    with pytest.raises(AssertionError):
        audit.accounts(dict(calendar=calendar), actual)


def test_route_uses_period_and_clock_and_rejects_an_unavailable_standing_signal():
    r = dict(t=20, event="a", symbol="coin", side=1)
    b = dict(start=10, expires=30, period="prior", rows=[r], reference=[], missing=[])
    receipt = dict(contract=["coin", 21, 30, 1], signal=20)
    feeds = {"Weekly": dict(batches=[dict(b, period="primary"), b])}
    with pytest.raises(ValueError):
        audit.route("prior", "Weekly/a", receipt, feeds)
    assert audit.route("prior", "RelativeBreak/Weekly/a", receipt, feeds)[1] == "rows"
    b["reference"] = [r]
    assert audit.route("prior", "D1Watch/Weekly/a", receipt, feeds)[1] == "reference"


def test_route_recovers_early_h4_structure_namespace():
    r = dict(t=20, event="V4.2/test", symbol="coin", side=-1)
    feeds = {"H4": dict(batches=[dict(period="summer", start=0, expires=30, missing=[], rows=[r])])}
    receipt = dict(contract=["coin", 21, 30, -1], signal=20)
    assert audit.route("summer", "Seat/H4Struct/V4.2/test", receipt, feeds)[-1] == r


def test_confirmation_stops_before_delayed_quote_and_checks_every_ratio():
    from contextlib import nullcontext
    from types import SimpleNamespace
    step = audit.o.FIVE
    t = np.arange(1, 290)*step
    x, y = np.ones(289), np.ones(289)
    x[-1] = 2
    inputs = {"X": x, audit.ref.BTC: y}
    offer = dict(audit.rule.signal(t, x, y, int(t[-1]), 1)[0], symbol="X")

    def read(db, s, period, inc, start, end):
        assert start == 0 and end == t[-1]
        return [(int(at-step), 0, 0, 0, v) for at, v in zip(t, inputs[s])]

    fw = SimpleNamespace(connect=lambda *args: nullcontext(), _read=read)
    assert audit.ratio(fw, offer) == offer["digest"]
    x[10] = 1.5
    with pytest.raises(ValueError, match="Ratio witness"):
        audit.ratio(fw, offer)


def test_changed_chart_requires_a_verified_source(tmp_path):
    tab = tmp_path/"Tab.swift"
    tab.write_bytes(b"before")
    digest = sha256(b"before").hexdigest()
    assert audit.original_chart(tab, digest, None)["original"] == digest
    tab.write_bytes(b"after")
    with pytest.raises(ValueError, match="chart revision"):
        audit.original_chart(tab, digest, None)
    assert tab.read_bytes() == b"after"
