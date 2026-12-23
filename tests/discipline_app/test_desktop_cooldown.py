"""Exercise the existing loss lock through both Mac adapters, using test ledgers only."""
import uuid

import pytest

from test_desktop_limits import desktop_live, desktop_ticket
from test_desktop_paper import make_book, preview_enter, quotes, ticket
from test_live_book import quote
from yoyo.discipline_app.policy import Rejected


def test_paper_partial_exits_count_once_and_cooldown_blocks_only_entries(tmp_path):
    book, now = make_book(tmp_path)
    symbol = 'BTC-USDT-SWAP'
    other = 'ETH-USDT-SWAP'
    request = ticket(balance_multiple='.1')
    preview_enter(book, dict(request, symbol=other))
    for i in range(3):
        result, _, _ = preview_enter(book, request)
        if i == 2:
            _, _, pending = preview_enter(book, dict(request, symbol='SOL-USDT-SWAP', kind='limit', price='98'))
            preview = book.preview(dict(request, symbol='ADA-USDT-SWAP'))
        for part in (True, False):
            snapshot = book.desktop_snapshot(symbol)
            assert snapshot['loss_streak'] == i and not snapshot['cooldown_until']
            row = next(p for p in snapshot['positions'] if p['id'] == result['id'])
            book.close_quantity(uuid.uuid4().hex, row['id'], symbol, row['protection_revision'],
                                '.01' if part else row['remaining'])
    until = now[0] + 86400
    assert book.desktop_snapshot(symbol)['cooldown_until'] == until
    assert book.desktop_snapshot(symbol)['loss_streak'] == 3
    with pytest.raises(Rejected, match='连续亏损'):
        book.enter(uuid.uuid4().hex, dict(request, symbol='ADA-USDT-SWAP'),
                   preview['policy_revision'], preview['preview_id'])
    quotes(book)
    assert book.request_status(pending)['status'] == 'cancelled'
    with pytest.raises(Rejected, match='连续亏损'):
        book.preview(dict(request, symbol=other))
    row = book.desktop_snapshot(other)['positions'][0]
    book.change_protection(uuid.uuid4().hex, row['id'], '96', None,
                           protection_revision=row['protection_revision'], symbol=other)
    row = book.desktop_snapshot(other)['positions'][0]
    assert row['stop'] == '96'
    book.close_quantity(uuid.uuid4().hex, row['id'], other, row['protection_revision'], '.01')
    book, now = make_book(tmp_path, at=until - 1)
    assert book.desktop_snapshot(symbol)['cooldown_until'] == until
    with pytest.raises(Rejected, match='冷静期'):
        book.preview(request)
    now[0] = until
    quotes(book)
    assert book.preview(request)['plan']


def test_live_desktop_rechecks_cooldown_on_confirmation_without_exchange_writes(tmp_path):
    book, exchange, now = desktop_live(tmp_path)
    request = desktop_ticket()
    preview = book.preview(request)
    with book.transaction() as (_, state):
        for _ in range(3):
            book.settle_discipline(state, '-1', now[0])
    assert book.snapshot()['cooldown_until'] == now[0] + 86400
    with pytest.raises(Rejected, match='连续亏损'):
        book.enter(uuid.uuid4().hex, request, preview['policy_revision'], preview['preview_id'], True)
    with pytest.raises(Rejected, match='连续亏损'):
        book.auto_stop(dict(request, stop=''))
    now[0] += 86399
    quote(book)
    assert book.reconcile()
    with pytest.raises(Rejected, match='冷静期'):
        book.preview(request)
    now[0] += 1
    assert book.preview(request)['plan']
    assert not exchange.writes
