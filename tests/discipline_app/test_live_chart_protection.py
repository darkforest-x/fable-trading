"""Offline acceptance for versioned chart edits on verified live positions."""
import hashlib
import uuid
from decimal import Decimal

import pytest

from test_live_book import Exchange, enter, quote, ticket
from yoyo.discipline_app.book import encoded
from yoyo.discipline_app.live_book import LiveBook
from yoyo.discipline_app.okx_execution import ExchangeUncertain
from yoyo.discipline_app.policy import Policy, Rejected


@pytest.fixture
def live_chart(tmp_path):
    now = [1792332000.0]
    clock = lambda: now[0]
    exchange = Exchange(clock)
    book = LiveBook(tmp_path / 'chart-live.sqlite3', exchange, clock, initial_policy=Policy())
    quote(book)
    assert book.reconcile(), book.snapshot()['private_error']
    _, identity, _ = enter(book, ticket())
    return book, exchange, now, identity


def test_verified_chart_snapshot_contains_an_opaque_position_revision(live_chart):
    book, _, _, identity = live_chart

    position = next(row for row in book.snapshot()['positions'] if row['id'] == identity)

    assert position['protection'] == 'exchange-verified'
    assert position['protection_editable'] is True
    assert position['protection_revision'].startswith('live-protection-v1:')
    assert len(position['protection_revision']) > len('live-protection-v1:')
    assert all(field in position for field in (
        'symbol', 'side', 'id', 'stop', 'entry', 'remaining', 'quantity',
        'entry_fee', 'policy', 'stages', 'take_profit_prices', 'protection_editable', 'protection'))


def test_chart_edit_checks_symbol_revision_and_returns_the_new_verified_revision(live_chart):
    book, exchange, _, identity = live_chart
    before = next(row for row in book.snapshot()['positions'] if row['id'] == identity)
    request_id = uuid.uuid4().hex
    writes_before = len(exchange.writes)

    with pytest.raises(Rejected, match='缺少持仓合约'):
        book.change_protection(request_id, identity, stop='97',
            protection_revision=before['protection_revision'])
    with pytest.raises(Rejected, match='持仓币种已变化'):
        book.change_protection(request_id, identity, stop='97',
            protection_revision=before['protection_revision'], symbol='ETH-USDT-SWAP')
    assert not [row for row in exchange.writes[writes_before:] if row[0].endswith('/amend-algos')]

    result = book.change_protection(request_id, identity, stop='97',
        protection_revision=before['protection_revision'], symbol=before['symbol'])

    assert result['status'] == 'verified'
    assert result['protection'] == 'exchange-verified'
    assert result['protection_editable'] is True
    assert result['protection_revision'] != before['protection_revision']
    assert result['stop'] == '97'
    after = next(row for row in book.snapshot()['positions'] if row['id'] == identity)
    assert result['protection_revision'] == after['protection_revision']

    after_change_writes = len(exchange.writes)
    with pytest.raises(Rejected, match='持仓保护已变化'):
        book.change_protection(uuid.uuid4().hex, identity, stop='98',
            protection_revision=before['protection_revision'], symbol=before['symbol'])
    assert len(exchange.writes) == after_change_writes


def test_changed_protection_owner_generation_invalidates_old_revision(live_chart):
    book, exchange, _, identity = live_chart
    before = next(row for row in book.snapshot()['positions'] if row['id'] == identity)

    with book.transaction() as (_, state):
        state['intents'][identity]['protection_generation'] = 'replacement-owner-generation'

    after = next(row for row in book.snapshot()['positions'] if row['id'] == identity)
    assert after['protection_revision'] != before['protection_revision']
    writes_before = len(exchange.writes)
    with pytest.raises(Rejected, match='持仓保护已变化'):
        book.change_protection(uuid.uuid4().hex, identity, stop='97',
            protection_revision=before['protection_revision'], symbol=before['symbol'])
    assert len(exchange.writes) == writes_before


def test_legacy_protection_receipt_fingerprint_remains_replayable(live_chart):
    book, exchange, _, identity = live_chart
    key = uuid.uuid4().hex
    stop = '97'
    legacy_fingerprint = hashlib.sha256(encoded([identity, stop, None]).encode()).hexdigest()
    legacy_receipt = dict(id=identity, status='verified', stop=stop,
        take_profit_prices=book.snapshot()['positions'][0]['take_profit_prices'], mode='okx_live')
    with book.transaction() as (_, state):
        state['intents'][identity].setdefault('protection_updates', {})[key] = dict(
            fingerprint=legacy_fingerprint, status='verified', result=legacy_receipt)
    writes_before = len(exchange.writes)

    assert book.change_protection(key, identity, stop=stop) == legacy_receipt
    assert len(exchange.writes) == writes_before


def test_versioned_chart_edit_is_single_field_and_requires_fresh_market(live_chart):
    book, exchange, now, identity = live_chart
    before = next(row for row in book.snapshot()['positions'] if row['id'] == identity)
    writes_before = len(exchange.writes)

    with pytest.raises(Rejected, match='只能修改一项'):
        book.change_protection(uuid.uuid4().hex, identity, stop='97',
            take_profits=[None, str(Decimal(before['take_profit_prices'][1]) + 3)],
            protection_revision=before['protection_revision'], symbol=before['symbol'])
    assert len(exchange.writes) == writes_before

    now[0] += 16
    with pytest.raises(Rejected, match='核对'):
        book.change_protection(uuid.uuid4().hex, identity, stop='97',
            protection_revision=before['protection_revision'], symbol=before['symbol'])
    assert len(exchange.writes) == writes_before


def test_partial_tp_fill_invalidates_the_chart_revision(live_chart):
    book, exchange, _, identity = live_chart
    before = next(row for row in book.snapshot()['positions'] if row['id'] == identity)
    old_revision = before['protection_revision']
    first = next(row for row in exchange.algos.values()
        if row.get('tpTriggerPx') == before['take_profit_prices'][0])
    first['state'] = 'effective'
    first['ordIdList'] = ['chart-tp1']
    exchange.orders['chart-tp1'] = dict(ordId='chart-tp1', clOrdId='chart-tp1', accFillSz=first['sz'])
    exchange.positions[0]['pos'] = str(Decimal(exchange.positions[0]['pos']) - Decimal(first['sz']))

    assert book.reconcile(), book.snapshot()['private_error']
    after_fill = next(row for row in book.snapshot()['positions'] if row['id'] == identity)

    assert after_fill['stages'] == [0]
    assert after_fill['remaining'] != before['remaining']
    assert after_fill['protection_revision'] != old_revision
    assert after_fill['protection_editable'] is True
    writes_before = len(exchange.writes)
    with pytest.raises(Rejected, match='已完成的止盈档位'):
        book.change_protection(uuid.uuid4().hex, identity,
            take_profits=[str(Decimal(before['take_profit_prices'][0]) + 1), None],
            protection_revision=after_fill['protection_revision'], symbol=after_fill['symbol'])
    assert len(exchange.writes) == writes_before


def test_ambiguous_chart_amend_is_resolved_by_readback_without_resend(live_chart):
    book, exchange, _, identity = live_chart
    before = next(row for row in book.snapshot()['positions'] if row['id'] == identity)
    desired = str(Decimal(before['take_profit_prices'][1]) + 3)
    request_id = uuid.uuid4().hex
    exchange.amend_timeout_values.add(desired)

    with pytest.raises(ExchangeUncertain):
        book.change_protection(request_id, identity, take_profits=[None, desired],
            protection_revision=before['protection_revision'], symbol=before['symbol'])
    writes_after_attempt = len(exchange.writes)
    assert len([row for row in exchange.writes if row[0].endswith('/amend-algos')]) >= 1

    assert book.reconcile(), book.snapshot()['private_error']
    result = book.change_protection(request_id, identity, take_profits=[None, desired],
        protection_revision=before['protection_revision'], symbol=before['symbol'])

    assert result['status'] == 'verified'
    assert result['protection'] == 'exchange-verified'
    assert result['take_profit_prices'][1] == desired
    after = next(row for row in book.snapshot()['positions'] if row['id'] == identity)
    assert result['protection_revision'] == after['protection_revision']
    assert len(exchange.writes) == writes_after_attempt
