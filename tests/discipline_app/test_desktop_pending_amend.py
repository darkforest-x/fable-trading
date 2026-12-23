"""Atomic pending-order amendments in the isolated desktop paper ledger."""
from decimal import Decimal
import uuid

import pytest
from fastapi.testclient import TestClient

from yoyo.discipline_app.desktop_paper import DesktopPaperBook
from yoyo.discipline_app.desktop_paper_api import ACCOUNT, create_paper_app
from yoyo.discipline_app.policy import Rejected


SYMBOL = 'BTC-USDT-SWAP'
TOKEN = 'pending-amend-test-token-123456789012345'


def make_book(tmp_path, side='long', multiple='2', auto=False):
    now = [1792332000.0]
    book = DesktopPaperBook(tmp_path / f'{side}.sqlite3', lambda: now[0])
    book.update_market({SYMBOL: dict(symbol=SYMBOL, tradable=True, max_leverage=100,
            contract_value='.001', tick='.01', minimum='.001', step='.001')},
        {SYMBOL: dict(last='100', bid='100', ask='100', time=now[0])})
    long = side == 'long'
    request = dict(client_surface='desktop', balance_multiple=multiple, symbol=SYMBOL,
        kind='limit', side=side, stop='90' if long else '110',
        price='95' if long else '105', fraction='1', leverage=1,
        sizing_mode='exposure', take_profits=['105', '110'] if long else ['95', '90'])
    if auto:
        request['take_profits'] = [None, '150']
    reviewed = book.preview(request)
    identity = uuid.uuid4().hex
    receipt = book.enter(identity, request, reviewed['policy_revision'], reviewed['preview_id'])
    assert receipt['status'] == 'pending'
    return book, now, request, identity


def pending(book):
    with book.read_transaction() as (_, state):
        return dict(state['pending'][0])


@pytest.mark.parametrize('side,mark,entry', [('short', '100', '106'), ('long', '102', '94')])
def test_amend_uses_authorized_base_size_not_stale_balance_multiple(tmp_path, side, mark, entry):
    book, now, _, identity = make_book(tmp_path, side, multiple='0.1')
    original = book.desktop_snapshot(SYMBOL)['pending'][0]
    now[0] += 1
    book.update_market({SYMBOL: dict(symbol=SYMBOL, tradable=True, max_leverage=100,
            contract_value='.001', tick='.01', minimum='.001', step='.001')},
        {SYMBOL: dict(last=mark, bid=mark, ask=mark, time=now[0])})
    change = book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, original['revision'], 'entry', entry)
    assert change['quantity'] == original['quantity']
    assert change['expires'] == original['expires']
    assert Decimal(pending(book)['plan']['reserved_notional']) == (
        Decimal(original['quantity']) * max(Decimal(entry), Decimal(mark)))
    book.cancel(uuid.uuid4().hex, identity)
    assert book.desktop_snapshot(SYMBOL)['recent_cancellations'][0]['price'] == entry


def test_fixed_quantity_does_not_bypass_current_notional_limit(tmp_path):
    book, now, _, identity = make_book(tmp_path)
    original = book.desktop_snapshot(SYMBOL)['pending'][0]
    now[0] += 1
    book.update_market({SYMBOL: dict(symbol=SYMBOL, tradable=True, max_leverage=100,
            contract_value='.001', tick='.01', minimum='.001', step='.001')},
        {SYMBOL: dict(last='1500', bid='1500', ask='1500', time=now[0])})
    with pytest.raises(Rejected, match='额度|数量'):
        book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, original['revision'], 'entry', '94')
    assert book.desktop_snapshot(SYMBOL)['pending'][0] == original


def test_stop_drag_reprices_only_automatic_tiers(tmp_path):
    book, _, _, identity = make_book(tmp_path, auto=True)
    before = book.desktop_snapshot(SYMBOL)['pending'][0]
    assert before['take_profit_overrides'] == [None, '150']
    book.amend_pending(uuid.uuid4().hex, identity, SYMBOL, before['revision'], 'stop', '92')
    after = book.desktop_snapshot(SYMBOL)['pending'][0]
    assert after['take_profit_overrides'] == before['take_profit_overrides']
    # (95 + 95 * .0005 + 3 * (3 + 95 * .002)) / .9995, rounded up to the tick.
    assert after['take_profit_prices'] == ['104.67', '150']
    assert after['quantity'] == before['quantity']


@pytest.mark.parametrize('side,new_entry,new_stop,new_tier', [
    ('long', '94.99', '92', '115'),
    ('short', '105.01', '108', '85'),
])
def test_pending_prices_amend_atomically_and_new_protection_applies_at_fill(
        tmp_path, side, new_entry, new_stop, new_tier):
    book, now, _, identity = make_book(tmp_path, side)
    before = book.desktop_snapshot(SYMBOL)['pending'][0]
    assert before['id'] == identity
    assert before['entry'] == before['price']
    assert before['stop'] == ('90' if side == 'long' else '110')
    assert before['take_profit_prices'] == (['105', '110'] if side == 'long' else ['95', '90'])
    assert before['quantity'] == pending(book)['plan']['quantity']
    assert before['add_to'] is None
    expires = before['expires']
    quantity = Decimal(before['quantity'])

    entry_request_id = 'entry-' + uuid.uuid4().hex
    first = book.amend_pending(entry_request_id, identity, SYMBOL,
        before['revision'], 'entry', new_entry)
    assert first['status'] == 'amended' and first['mode'] == 'paper'
    assert first['id'] == identity and first['price'] == new_entry
    assert Decimal(first['quantity']) == quantity and first['expires'] == expires
    after_entry = book.desktop_snapshot(SYMBOL)['pending'][0]
    assert after_entry['revision'] != before['revision']
    assert after_entry['quantity'] == before['quantity']
    assert after_entry['take_profit_prices'] == before['take_profit_prices']

    # Stale edits cannot overwrite a newer order revision; a replay of the
    # successful request remains idempotent.
    assert book.amend_pending(entry_request_id, identity, SYMBOL,
        before['revision'], 'entry', new_entry) == first
    with pytest.raises(Rejected, match='已变化'):
        book.amend_pending('stale-' + uuid.uuid4().hex, identity, SYMBOL,
            before['revision'], 'stop', new_stop)

    second = book.amend_pending('stop-' + uuid.uuid4().hex, identity, SYMBOL,
        after_entry['revision'], 'stop', new_stop)
    after_stop = book.desktop_snapshot(SYMBOL)['pending'][0]
    assert after_stop['stop'] == new_stop
    assert after_stop['take_profit_prices'] == before['take_profit_prices']
    assert after_stop['quantity'] == before['quantity']
    assert second['revision'] == after_stop['revision']

    third = book.amend_pending('tier-' + uuid.uuid4().hex, identity, SYMBOL,
        after_stop['revision'], 'tier', new_tier, tier_index=1)
    final_pending = book.desktop_snapshot(SYMBOL)['pending'][0]
    expected_targets = ['105', new_tier] if side == 'long' else ['95', new_tier]
    assert final_pending['take_profit_prices'] == expected_targets
    assert third['take_profit_prices'] == expected_targets
    assert final_pending['quantity'] == before['quantity']
    assert final_pending['expires'] == expires

    # A later market tick fills the same order using the amended stop and TP.
    fill_price = Decimal(new_entry) - Decimal('.01') if side == 'long' else Decimal(new_entry) + Decimal('.01')
    now[0] += 1
    book.update_market({SYMBOL: dict(symbol=SYMBOL, tradable=True, max_leverage=100,
            contract_value='.001', tick='.01', minimum='.001', step='.001')},
        {SYMBOL: dict(last=str(fill_price), bid=str(fill_price), ask=str(fill_price), time=now[0])})
    position = book.desktop_snapshot(SYMBOL)['positions'][0]
    assert position['id'] == identity
    assert position['stop'] == new_stop
    assert position['take_profit_prices'] == expected_targets
    assert Decimal(position['quantity']) == quantity


@pytest.mark.parametrize('side,entry_crossing', [('long', '100'), ('short', '100')])
def test_invalid_stale_expired_and_marketable_amends_leave_pending_unchanged(
        tmp_path, side, entry_crossing):
    book, now, _, identity = make_book(tmp_path, side)
    projected = book.desktop_snapshot(SYMBOL)['pending'][0]
    original = pending(book)

    with pytest.raises(Rejected, match='已触及行情'):
        book.amend_pending('marketable-' + uuid.uuid4().hex, identity, SYMBOL,
            projected['revision'], 'entry', entry_crossing)
    with pytest.raises(Rejected, match='风险|额度|数量'):
        book.amend_pending('risk-' + uuid.uuid4().hex, identity, SYMBOL,
            projected['revision'], 'stop', '89' if side == 'long' else '111')
    assert pending(book) == original

    now[0] += 901
    with pytest.raises(Rejected, match='过期'):
        book.amend_pending('expired-' + uuid.uuid4().hex, identity, SYMBOL,
            projected['revision'], 'entry', '94.99' if side == 'long' else '105.01')
    assert pending(book) == original


def test_pending_add_inherits_stop_and_revision_tracks_parent_snapshot(tmp_path):
    book, now, _, position_id = make_book(tmp_path)
    # Settle the first limit order to establish a parent position.
    now[0] += 1
    book.update_market({SYMBOL: dict(symbol=SYMBOL, tradable=True, max_leverage=100,
            contract_value='.001', tick='.01', minimum='.001', step='.001')},
        {SYMBOL: dict(last='94', bid='94', ask='94', time=now[0])})
    parent = book.desktop_snapshot(SYMBOL)['positions'][0]
    assert parent['id'] == position_id

    request = dict(client_surface='desktop', balance_multiple='.05', symbol=SYMBOL,
        kind='limit', side='long', stop=parent['stop'], price='93', fraction='1',
        leverage=1, sizing_mode='exposure')
    reviewed = book.preview(request)
    add_id = uuid.uuid4().hex
    assert reviewed['plan']['add_to'] == position_id
    book.enter(add_id, request, reviewed['policy_revision'], reviewed['preview_id'])
    snapshot = book.desktop_snapshot(SYMBOL)['pending'][0]
    assert snapshot['add_to'] == position_id and snapshot['stop'] == parent['stop']

    with pytest.raises(Rejected, match='继承父仓止损'):
        book.amend_pending('scale-stop-' + uuid.uuid4().hex, add_id, SYMBOL,
            snapshot['revision'], 'stop', str(Decimal(parent['stop']) + Decimal('.01')))
    assert book.desktop_snapshot(SYMBOL)['pending'][0]['stop'] == parent['stop']


def test_paper_amend_route_uses_desktop_auth_and_strict_single_target_schema(tmp_path):
    book, _, _, identity = make_book(tmp_path)
    app = create_paper_app(book, TOKEN, market_enabled=False)
    path = f'/paper/v1/orders/{identity}/amend'
    with TestClient(app, headers={'Authorization': 'Bearer ' + TOKEN,
                                  'X-Spike-Account': ACCOUNT}) as client:
        projected = client.get('/paper/v1/state', params={'entry_symbol': SYMBOL}).json()['pending'][0]
        body = dict(request_id=uuid.uuid4().hex, symbol=SYMBOL,
            revision=projected['revision'], target='entry', price='94.99', confirmed_live=False)
        assert client.post(path, json=dict(body, confirmed_live=True)).status_code == 409
        assert client.post(path, json=dict(body, target='other')).status_code == 422
        assert client.post(path, json=dict(body, target='tier')).status_code == 409
        assert client.post(path, json=dict(body, tier_index=0)).status_code == 409
        assert client.post(path, json=body).status_code == 200
        assert client.post(path, json=body).status_code == 200
        assert client.post(path, json=dict(body, price='94.98')).status_code == 409
        assert client.post(path, json=body, headers={'Authorization': 'Bearer invalid'}).status_code == 401
        assert client.post(f'/v1/orders/{identity}/amend', json=body).status_code == 404
