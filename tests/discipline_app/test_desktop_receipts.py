"""Mac order lifecycle checks using isolated ledgers and a synthetic exchange."""
import uuid
from decimal import Decimal as D

import pytest

from test_desktop_limits import desktop_live, desktop_ticket
from test_desktop_paper import make_book, preview_enter, quotes, ticket
from test_live_book import enter, quote
from yoyo.discipline_app.api import Entry
from yoyo.discipline_app.order_requests import OrderRequests


@pytest.mark.parametrize('side,multiple,expected', [
    ('long', '0.04', '98'), ('short', '0.2', '102'),
    ('long', '1', '95.2'), ('long', '10', '98'), ('short', '5', '102'),
])
def test_small_and_risk_limited_stops_use_viable_prices(tmp_path, side, multiple, expected):
    live, exchange, _ = desktop_live(tmp_path, equity='1000', cash='1000')
    paper, _ = make_book(tmp_path)
    for book, create in ((live, desktop_ticket), (paper, ticket)):
        request = create(side=side, balance_multiple=multiple, kind='limit', price='100', stop='')
        result = book.auto_stop(request)
        assert D(result['stop']) == D(expected)
        plan = result['plan']
        assert D(plan['risk']) <= D(plan['budget'])
        assert all(D(price) > 0 for price in plan['take_profit_prices'])
        assert book.preview(dict(request, stop=result['stop']))['plan'] == plan
    assert not exchange.writes


def test_missing_stop_never_looks_protected_and_emergency_is_only_submitted(tmp_path):
    book, exchange, now = desktop_live(tmp_path, equity='1000')
    post = exchange.post

    def missing_stop(path, payload):
        result = post(path, payload)
        if path.endswith('/order') and payload.get('attachAlgoOrds'):
            for row in exchange.algos.values():
                if row.get('slTriggerPx'):
                    row['state'] = 'canceled'
        return result

    exchange.post = missing_stop
    request = desktop_ticket(stop='98')
    preview = book.preview(request)
    key = uuid.uuid4().hex
    body = Entry(request_id=key, ticket=request, policy_revision=preview['policy_revision'],
                 preview_id=preview['preview_id'], confirmed_live=True).model_dump()
    queue = OrderRequests()
    try:
        queue.submit(book, body)
    finally:
        queue.shutdown()
    reply = queue.status(book, key)
    assert reply['status'] == 'filled'
    assert reply['protection'] == 'awaiting-exchange' and 'OKX' in reply['message']
    now[0] += 21
    quote(book)
    book.reconcile()
    writes = len(exchange.writes)
    assert sum(payload.get('ordType') == 'market' for _, payload in exchange.writes) == 1
    for _ in range(2):
        reply = queue.status(book, key)
        assert reply['protection'] == 'emergency-submitted' and '尚未核实' in reply['message']
    assert len(exchange.writes) == writes


def test_protection_readback_needs_fresh_consistent_position(tmp_path):
    book, exchange, now = desktop_live(tmp_path, equity='1000')
    result, key, _ = enter(book, desktop_ticket(stop='98'))
    assert result['protection'] == 'exchange-verified'
    queue = OrderRequests()
    queue.shutdown()
    writes = len(exchange.writes)
    with book.transaction() as (_, state):
        state['positions'][0]['protection_edit_pending'] = True
    assert queue.status(book, key)['protection'] == 'awaiting-exchange'
    with book.transaction() as (_, state):
        state['positions'][0]['protection_edit_pending'] = False
    now[0] += 16
    assert queue.status(book, key)['protection'] == 'awaiting-exchange'
    quote(book)
    assert book.reconcile()
    assert queue.status(book, key)['protection'] == 'exchange-verified'
    assert len(exchange.writes) == writes


def test_expired_and_manual_cancels_survive_reopen_outside_active_orders(tmp_path):
    book, now = make_book(tmp_path)
    request = ticket(kind='limit', price='90', stop='85', balance_multiple='.05')
    _, _, key = preview_enter(book, request)
    state = book.desktop_snapshot(request['symbol'])
    assert state['pending'][0]['expires'] == now[0] + state['pending_ttl_seconds']
    assert not state['recent_cancellations']
    now[0] += state['pending_ttl_seconds']
    quotes(book)
    assert book.request_status(key)['message'] == '挂单已过期'
    _, _, second = preview_enter(book, request)
    book.cancel(uuid.uuid4().hex, second)
    reopened, _ = make_book(tmp_path, at=now[0])
    snapshot = reopened.desktop_snapshot(request['symbol'])
    assert not snapshot['pending'] and not snapshot['positions'] and not reopened.history()['items']
    assert [(row['id'], row['price'], row['reason']) for row in snapshot['recent_cancellations']] == [
        (second, '90', '已手动撤单'), (key, '90', '挂单已过期')]


def test_realized_partial_cancel_amount_and_protection_are_separate(tmp_path):
    from test_managed_orders import ManagedExchange
    from yoyo.discipline_app.live_book import LiveBook
    from yoyo.discipline_app.policy import Policy

    def clock():
        return 1792332000.0

    exchange = ManagedExchange(clock)
    book = LiveBook(tmp_path / 'gtc.db', exchange, clock, initial_policy=Policy().with_exposure_sizing())
    quote(book)
    assert book.reconcile()
    request = desktop_ticket(kind='limit', price='100', stop='98')
    result, key, _ = enter(book, request)
    assert result['status'] == 'pending'
    order = next(iter(exchange.orders.values()))
    exchange.fill(order['clOrdId'], '400')
    assert book.reconcile()
    queue = OrderRequests()
    queue.shutdown()
    assert queue.status(book, key)['status'] == 'partially_filled'
    order['state'] = 'canceled'
    assert book.reconcile()
    reply = queue.status(book, key)
    assert reply['status'] == 'partial_cancelled' and reply['partial_cancelled']
    assert D(reply['filled_notional']) == D('400')
    assert reply['protection'] == 'exchange-verified'
    assert D(next(row['sz'] for row in exchange.algos.values()
                  if row['state'] == 'live' and row.get('slTriggerPx'))) == 400
    with book.transaction() as (_, state):
        state['intents'][key]['partial_cancel_sync'] = 'pending'
    assert queue.status(book, key)['protection'] == 'awaiting-exchange'
    with book.transaction() as (_, state):
        intent = state['intents'][key]
        intent.update(phase='pending', applied_size='300', partial_cancelled=False)
        intent.pop('partial_cancel_sync', None)
        intent['observed_fill']['state'] = 'partially_filled'
    merging = queue.status(book, key)
    assert merging['status'] == 'partially_filled' and merging['protection'] == 'awaiting-exchange'
