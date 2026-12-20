import pytest

from yoyo.research_workspace.spike_goal import mac_v6_cross_prefix as study


def test_snapshot_keeps_copies_and_ignores_account_state():
    a, b = dict(supplement=True), dict(supplement=False)
    raw = dict(invitations=dict(prior=dict(evidence={"a": a, "b": b}, route=dict(copies={"a": "x"}))))
    assert study.snapshot(raw) == [("prior", "a", a)]


def test_payload_digest_is_not_a_unique_period_key():
    a, b = dict(period="primary", feed_sha="k", rows=[1]), dict(period="recent", feed_sha="k", rows=[2])
    assert study.auxiliary([a, b]) == {("primary", "k"): [1], ("recent", "k"): [2]}
    with pytest.raises(AssertionError):
        study.auxiliary([a, a])


def test_mac5_branch_and_early_standing_labels_are_preserved():
    assert study.branch("Mac5/V4.2/x") == ("Mac5", "V4.2/x")
    assert study.branch("V4.2-both/y") == (study.ref.LOCAL, "V4.2-both/y")
    assert study.branch("V3/z") == (study.ref.H4, "V3/z")
    with pytest.raises(ValueError):
        study.branch("unseen/a")


def test_weekly_tie_uses_reference_before_quote_fields_are_read():
    r = dict(event="V3/z", t=5, symbol="s", side=-1)
    other = dict(r, side=1)
    job = ("n", "Weekly/V3/z", dict(signal=5, symbol="s", side=-1))
    b = dict(period="n", start=1, expires=8, missing=[], rows=[r], reference=[r])
    feeds = {"Weekly": dict(batches=[dict(b, period="m", reference=[other]), b])}
    assert study.route(job, feeds) == ("Weekly", "reference", b, r)


def test_contract_requires_original_grid_and_does_not_read_exit():
    row = dict(t=100, score=70, model="M1-A", symbol="s", side=1)
    proof = dict(row=row, quote=100+study.o.FIVE, price=2., levels=[1., 3., 4.], expires=800000)
    receipt = dict(signal=100, score=70, model="M1-A", contract=["s", 100+study.o.FIVE, 800000, 1, 2., 1., 3., 4.])
    study.compare(proof, receipt)
    with pytest.raises(AssertionError):
        study.compare(dict(proof, levels=[1., 3.001, 4.]), receipt)
    with pytest.raises(AssertionError):
        study.compare(proof, dict(receipt, score=71))
