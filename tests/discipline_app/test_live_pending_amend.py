"""Offline regression for read-back verified live pending amendments."""
import copy
import uuid
from decimal import Decimal

import pytest

from yoyo.discipline_app.live_book import LiveBook
from yoyo.discipline_app.okx_execution import ExchangeRejected, ExchangeUncertain
from yoyo.discipline_app.policy import Policy, Rejected
from test_live_book import Exchange, quote, ticket


SYMBOL = 'BTC-USDT-SWAP'


class PendingExchange(Exchange):
    """Stateful fake; never reaches OKX or a configured account."""

    def __init__(self, clock):
        super().__init__(clock)
        self.amend_behavior = 'ok'
        self.hide_attach_algo_id = False
        self.duplicate_attach_algo_id = False

    def get(self, path, **params):
        rows = super().get(path, **params)
        if path.endswith('/order') and rows and self.hide_attach_algo_id:
            for child in rows[0].get('attachAlgoOrds', []):
                child.pop('attachAlgoId', None)
        if path.endswith('/order') and rows and self.duplicate_attach_algo_id:
            children = rows[0].get('attachAlgoOrds', [])
            if len(children) > 1:
                children[1]['attachAlgoId'] = children[0]['attachAlgoId']
        return rows

    def post(self, path, payload):
        if path.endswith('/order') and payload.get('ordType') == 'limit':
            self.writes.append((path, copy.deepcopy(payload)))
            identity = payload['clOrdId']
            children = []
            for index, source in enumerate(payload.get('attachAlgoOrds', [])):
                child = copy.deepcopy(source)
                child['attachAlgoId'] = f'fake-algo-{index + 1}'
                children.append(child)
            row = dict(payload, ordId=f'fake-order-{len(self.orders) + 1}', state='live',
                accFillSz='0', avgPx='0', fee='0', feeCcy='USDT',
                cTime=str(int(self.clock() * 1000)), attachAlgoOrds=children)
            self.orders[identity] = row
            return [dict(sCode='0', ordId=row['ordId'])]
        if path.endswith('/amend-order'):
            self.writes.append((path, copy.deepcopy(payload)))
            if self.amend_behavior == 'reject':
                self.amend_behavior = 'ok'
                raise ExchangeRejected('51000')
            if self.amend_behavior == 'uncertain_before':
                self.amend_behavior = 'ok'
                raise ExchangeUncertain('fixture timeout before apply')
            order = next(row for row in self.orders.values() if row['ordId'] == payload['ordId'])
            if 'newPx' in payload:
                order['px'] = payload['newPx']
            for requested in payload.get('attachAlgoOrds', []):
                child = next(row for row in order['attachAlgoOrds']
                    if row['attachAlgoId'] == requested['attachAlgoId'])
                if 'newSlTriggerPx' in requested:
                    child['slTriggerPx'] = requested['newSlTriggerPx']
                if 'newTpTriggerPx' in requested:
                    child['tpTriggerPx'] = requested['newTpTriggerPx']
            if self.amend_behavior == 'uncertain_after':
                self.amend_behavior = 'ok'
                raise ExchangeUncertain('fixture timeout after apply')
            return [dict(sCode='0', ordId=order['ordId'])]
        if path.endswith('/order-algo'):
            self.writes.append((path, copy.deepcopy(payload)))
            identity = payload['algoClOrdId']
            row = dict(payload, algoId=f'fill-algo-{len(self.algos) + 1}',
                algoClOrdId=identity, state='live')
            self.algos[identity] = row
            return [dict(sCode='0', algoId=row['algoId'])]
        if path.endswith('/amend-algos') and 'newSz' in payload:
            algo = next(row for row in self.algos.values() if row['algoId'] == payload['algoId'])
            algo['sz'] = payload['newSz']
        return super().post(path, payload)


def make_pending(tmp_path, side='long'):
    now = [1792332000.0]
    clock = lambda: now[0]
    exchange = PendingExchange(clock)
    book = LiveBook(tmp_path / f'{side}.sqlite3', exchange, clock, initial_policy=Policy())
    quote(book)
    request = ticket(kind='limit', side=side,
        price='99' if side == 'long' else '101',
        stop='90' if side == 'long' else '110', fraction='.2')
    preview = book.preview(request)
    identity = uuid.uuid4().hex
    receipt = book.enter(identity, request, preview['policy_revision'], preview['preview_id'], True)
    assert receipt['status'] == 'pending'
    projected = book.snapshot()['pending'][0]
    assert projected['revision']
    return book, exchange, now, request, identity, projected


@pytest.mark.parametrize(('side', 'new_price'), [('long', '99.01'), ('short', '100.99')])
def test_entry_amend_keeps_order_identity_quantity_and_protection(tmp_path, side, new_price):
    book, exchange, _, original_request, identity, before = make_pending(tmp_path, side)
    entry_order = exchange.orders[next(iter(exchange.orders))]
    original_id = entry_order['ordId']
    original_size = entry_order['sz']
    original_children = copy.deepcopy(entry_order['attachAlgoOrds'])

    result = book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, before['revision'],
        'entry', new_price, confirmed_live=True)

    assert result['status'] == 'amended' and result['mode'] == 'okx_live'
    assert result['id'] == identity and result['revision'] != before['revision']
    assert entry_order['ordId'] == original_id and entry_order['sz'] == original_size
    assert entry_order['px'] == new_price
    assert entry_order['attachAlgoOrds'] == original_children
    command = next(payload for path, payload in reversed(exchange.writes)
        if path.endswith('/amend-order'))
    assert command['ordId'] == original_id
    assert command['newPx'] == new_price and command['pxAmendType'] == '0'
    assert command['cxlOnFail'] is False
    assert book.snapshot()['pending'][0]['price'] == new_price
    with book.read_transaction() as (_, state):
        current = state['intents'][identity]
        pending = next(row for row in state['pending'] if row['id'] == identity)
    assert current['client_request'] == original_request
    assert pending['created'] == before['created']


def test_stop_and_tier_amend_use_attach_algo_id_new_px_and_tp_size(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    stop = book.amend_pending('stop-' + uuid.uuid4().hex, identity, SYMBOL,
        before['revision'], 'stop', '92', confirmed_live=True)
    after_stop = book.snapshot()['pending'][0]
    assert stop['stop'] == '92'
    assert after_stop['take_profit_prices'] == before['take_profit_prices']
    stop_call = next(payload for path, payload in reversed(exchange.writes)
        if path.endswith('/amend-order'))
    stop_spec = stop_call['attachAlgoOrds'][0]
    assert stop_call['newPx'] == exchange.orders[next(iter(exchange.orders))]['px']
    assert stop_call['pxAmendType'] == '0' and stop_call['cxlOnFail'] is False
    assert stop_spec['attachAlgoId'] == 'fake-algo-1'
    assert stop_spec['attachAlgoClOrdId'] == exchange.orders[next(iter(exchange.orders))]['attachAlgoOrds'][0]['attachAlgoClOrdId']
    assert stop_spec['newSlTriggerPx'] == '92'
    assert stop_spec['newSlOrdPx'] == '-1' and stop_spec['newSlTriggerPxType'] == 'last'

    prior = after_stop['take_profit_prices']
    side_direction = 1
    desired = str(round(float(prior[1]) - side_direction * .01, 2))
    tier = book.amend_pending('tier-' + uuid.uuid4().hex, identity, SYMBOL,
        after_stop['revision'], 'tier', desired, tier_index=1, confirmed_live=True)
    assert tier['take_profit_prices'][1] == desired
    assert tier['take_profit_prices'][0] == prior[0]
    tier_call = next(payload for path, payload in reversed(exchange.writes)
        if path.endswith('/amend-order'))
    tier_spec = tier_call['attachAlgoOrds'][0]
    assert tier_spec['attachAlgoId'] == 'fake-algo-3'
    assert tier_spec['sz'] == exchange.orders[next(iter(exchange.orders))]['attachAlgoOrds'][2]['sz']
    assert tier_spec['newTpTriggerPx'] == desired
    assert tier_call['newPx'] == exchange.orders[next(iter(exchange.orders))]['px']


def test_unconfirmed_or_stale_requests_do_not_write(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    with pytest.raises(Rejected, match='明确确认'):
        book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, before['revision'], 'entry', '99.01')
    assert not [path for path, _ in exchange.writes if path.endswith('/amend-order')]
    with pytest.raises(Rejected, match='已变化'):
        book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, 'stale', 'entry', '99.01',
            confirmed_live=True)
    assert not [path for path, _ in exchange.writes if path.endswith('/amend-order')]


def test_stop_cannot_loosen_or_cross_and_tier_cannot_be_touched(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    with pytest.raises(Rejected, match='收紧'):
        book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, before['revision'], 'stop', '89',
            confirmed_live=True)
    with pytest.raises(Rejected, match='触及'):
        book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, before['revision'], 'tier', '100',
            tier_index=0, confirmed_live=True)
    assert not [path for path, _ in exchange.writes if path.endswith('/amend-order')]


def test_attach_algo_id_missing_or_duplicate_fails_closed(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    exchange.hide_attach_algo_id = True
    with pytest.raises(ExchangeUncertain, match='attachAlgoId|不一致'):
        book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, before['revision'], 'stop', '92',
            confirmed_live=True)
    assert not [path for path, _ in exchange.writes if path.endswith('/amend-order')]
    exchange.hide_attach_algo_id = False
    exchange.duplicate_attach_algo_id = True
    with pytest.raises(ExchangeUncertain, match='不一致'):
        book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, before['revision'], 'stop', '92',
            confirmed_live=True)
    assert not [path for path, _ in exchange.writes if path.endswith('/amend-order')]


def test_rejected_amend_preserves_original_and_timeout_after_apply_is_read_back(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    exchange.amend_behavior = 'reject'
    with pytest.raises(Rejected, match='原挂单已保留'):
        book.amend_pending('reject-' + uuid.uuid4().hex, identity, SYMBOL,
            before['revision'], 'entry', '99.01', confirmed_live=True)
    order = exchange.orders[next(iter(exchange.orders))]
    assert order['px'] == before['price']

    fresh = book.snapshot()['pending'][0]
    exchange.amend_behavior = 'uncertain_after'
    result = book.amend_pending('timeout-' + uuid.uuid4().hex, identity, SYMBOL,
        fresh['revision'], 'entry', '99.02', confirmed_live=True)
    assert result['status'] == 'amended'
    assert order['px'] == '99.02'
    assert book.outbox.unresolved() == []


def test_timeout_without_readback_keeps_one_attempt_and_blocks_second_write(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    exchange.amend_behavior = 'uncertain_before'
    request_id = 'ambiguous-' + uuid.uuid4().hex
    with pytest.raises(ExchangeUncertain, match='尚未确认|仍在核对'):
        book.amend_pending(request_id, identity, SYMBOL, before['revision'], 'entry', '99.01',
            confirmed_live=True)
    amend_count = len([1 for path, _ in exchange.writes if path.endswith('/amend-order')])
    with pytest.raises(ExchangeUncertain):
        book.amend_pending(request_id, identity, SYMBOL, before['revision'], 'entry', '99.01',
            confirmed_live=True)
    assert len([1 for path, _ in exchange.writes if path.endswith('/amend-order')]) == amend_count == 1


def test_pending_projection_keeps_legacy_plan_and_hides_revision_after_partial_fill(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    with book.transaction() as (_, state):
        row = next(item for item in state['pending'] if item['id'] == identity)
        intent = state['intents'][identity]
        row['filled_quantity'] = '.01'
        row['plan'] = copy.deepcopy(intent['plan'])
        row['plan']['quantity'] = str(Decimal(row['plan']['quantity']) - Decimal('.01'))
        intent['phase'] = 'partially_filled'
    projected = book.snapshot()['pending'][0]
    assert projected['plan']['quantity'] < before['plan']['quantity']
    assert projected['quantity'] == projected['plan']['quantity']
    assert projected['revision'] is None


def test_terminal_order_with_original_terms_releases_ambiguous_edit(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    exchange.amend_behavior = 'uncertain_before'
    request_id = 'terminal-' + uuid.uuid4().hex
    with pytest.raises(ExchangeUncertain):
        book.amend_pending(request_id, identity, SYMBOL, before['revision'], 'entry', '99.01',
            confirmed_live=True)
    row = exchange.orders[next(iter(exchange.orders))]
    row.update(state='canceled', accFillSz='0')
    assert book.reconcile()
    assert book.snapshot()['pending'] == []
    assert not book.outbox.unresolved()


def test_filled_terminal_order_with_original_terms_unblocks_managed_order(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    exchange.amend_behavior = 'uncertain_before'
    with pytest.raises(ExchangeUncertain):
        book.amend_pending('filled-' + uuid.uuid4().hex, identity, SYMBOL, before['revision'],
            'entry', '99.01', confirmed_live=True)
    row = exchange.orders[next(iter(exchange.orders))]
    row.update(state='filled', accFillSz='0')
    assert book._resolve_pending_amendment(identity) == 'rejected'
    with book.read_transaction() as (_, state):
        assert 'pending_amendment' not in state['intents'][identity]
    assert not book.outbox.unresolved()


def test_ambiguous_partial_fill_uses_old_terms_without_resend_or_cancel(tmp_path):
    book, exchange, _, _, identity, before = make_pending(tmp_path)
    exchange.amend_behavior = 'uncertain_before'
    with pytest.raises(ExchangeUncertain):
        book.amend_pending('partial-' + uuid.uuid4().hex, identity, SYMBOL, before['revision'],
            'entry', '99.01', confirmed_live=True)
    order = exchange.orders[next(iter(exchange.orders))]
    order.update(state='partially_filled', accFillSz='1', avgPx=order['px'], fee='-0.01', feeCcy='USDT')
    exchange.positions.append(dict(instId=SYMBOL, posSide='long', pos='1', mgnMode='cross',
        avgPx=order['px'], posId='partial-position', realizedPnl='-0.01'))

    assert book.reconcile()
    with book.read_transaction() as (_, state):
        first_intent = copy.deepcopy(state['intents'][identity])
        first_row = copy.deepcopy(next(row for row in state['pending'] if row['id'] == identity))
    assert order['state'] == 'partially_filled'
    assert first_intent['phase'] == 'partially_filled'
    assert first_intent['pending_amendment']['status'] == 'pending'
    assert Decimal(first_row['plan']['quantity']) < Decimal(before['plan']['quantity'])
    assert book.snapshot()['pending'][0]['revision'] is None
    assert book.snapshot()['positions'][0]['protection'] == 'exchange-verified'

    assert book.reconcile()
    with book.read_transaction() as (_, state):
        repeated_row = next(row for row in state['pending'] if row['id'] == identity)
    assert Decimal(repeated_row['plan']['quantity']) == Decimal(first_row['plan']['quantity'])
    assert len([1 for path, _ in exchange.writes if path.endswith('/amend-order')]) == 1
    assert not [1 for path, _ in exchange.writes if path.endswith('/cancel-order')]
    assert len([1 for path, _ in exchange.writes if path.endswith('/order')]) == 1

    # A late exact readback commits the change without restoring the full
    # pending quantity that was reduced by ManagedOrders' partial-fill path.
    order['px'] = '99.01'
    assert book.reconcile()
    with book.read_transaction() as (_, state):
        final_intent = state['intents'][identity]
        final_row = next(row for row in state['pending'] if row['id'] == identity)
    assert 'pending_amendment' not in final_intent
    assert Decimal(final_intent['plan']['quantity']) == Decimal(before['plan']['quantity'])
    assert Decimal(final_row['plan']['quantity']) == Decimal(first_row['plan']['quantity'])
    assert not book.outbox.unresolved()
    state = book.snapshot()
    assert len(state['positions']) == 1
    assert state['positions'][0]['protection'] == 'exchange-verified'


def test_noop_and_expired_reads_do_not_amend(tmp_path, monkeypatch):
    book, exchange, now, _, identity, row = make_pending(tmp_path)
    for target, price, tier in [('entry', row['price'], None), ('stop', row['stop'], None),
                                ('tier', row['take_profit_prices'][0], 0)]:
        with pytest.raises(Rejected, match='相同'):
            book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, row['revision'],
                               target, price, tier, confirmed_live=True)

    read_order = book._read_pending_order

    def delayed_read(intent):
        order = read_order(intent)
        now[0] += 16
        return order

    monkeypatch.setattr(book, '_read_pending_order', delayed_read)
    with pytest.raises(Rejected):
        book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, row['revision'], 'entry',
                           '99.01', confirmed_live=True)
    assert not [path for path, _ in exchange.writes if path.endswith('/amend-order')]
    assert not book.outbox.unresolved()
