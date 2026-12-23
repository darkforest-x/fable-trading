"""Exercise the dedicated practice routes with a local book and synthetic quotes only."""
from decimal import Decimal
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from yoyo.discipline_app.desktop_paper import DesktopPaperBook
from yoyo.discipline_app.desktop_paper_api import ACCOUNT, create_paper_app

TOKEN = 'paper-test-only-isolated-123456789012345'
SYMBOL = 'ETH-USDT-SWAP'
URL = '/paper/v1'
STATE = URL + '/state?entry_symbol=' + SYMBOL


@pytest.fixture()
def client(tmp_path):
    book = DesktopPaperBook(tmp_path / 'test.sqlite3')
    book.update_market({SYMBOL: dict(symbol=SYMBOL, tradable=True, max_leverage=100, contract_value='.01',
                                     tick='.01', minimum='.01', step='.01')},
                       {SYMBOL: dict(last='100', ask='100', bid='100', time=time.time())})
    app = create_paper_app(book, TOKEN, market_enabled=False)
    app.state.paper_book = book
    with TestClient(app,
                    headers={'Authorization': 'Bearer ' + TOKEN, 'X-Spike-Account': ACCOUNT}) as session:
        yield session


def ticket(kind='market'):
    return dict(client_surface='desktop', balance_multiple='2', symbol=SYMBOL, kind=kind, side='long',
                stop='99' if kind == 'market' else '94', price='' if kind == 'market' else '95',
                fraction='1', leverage=1, sizing_mode='exposure')


def open_position(client, side='long'):
    request = ticket()
    request['side'] = side
    request['stop'] = '99' if side == 'long' else '101'
    reviewed = client.post(URL + '/preview', json=request)
    assert reviewed.status_code == 200, reviewed.text
    plan = reviewed.json()
    result = client.post(URL + '/order-requests', json=dict(ticket=request,
        preview_id=plan['preview_id'], request_id=uuid4().hex,
        policy_revision=plan['policy_revision'], confirmed_live=False))
    assert result.status_code == 200, result.text
    return client.get(STATE).json()['positions'][0]


def quantity_close_body(position, *, quantity='1.23', request_id=None, **changes):
    body = dict(request_id=request_id or uuid4().hex, symbol=position['symbol'],
        protection_revision=position['protection_revision'], quantity=quantity,
        confirmed_live=False)
    body.update(changes)
    return body


def test_no_live_or_anonymous_path_to_practice(client):
    assert client.get('/v1/state').status_code == 404
    assert client.post('/v1/order-requests', json={}).status_code == 404
    assert client.get(STATE, headers={'Authorization': 'Bearer other'}).status_code == 401
    assert client.get(URL + '/history', headers={'Authorization': 'Bearer other'}).status_code == 401
    assert client.get(STATE, headers={'X-Spike-Account': 'primary'}).status_code == 403
    assert client.get(URL + '/history', headers={'X-Spike-Account': 'primary'}).status_code == 403
    assert client.get(STATE, headers={'Forwarded': 'for=192.0.2.1'}).status_code == 403
    assert client.get(STATE, headers={'Origin': 'https://example.test'}).status_code == 403
    assert client.get(URL + '/history', headers={'Origin': 'https://example.test'}).status_code == 403
    assert client.get(STATE).json()['account_id'] == ACCOUNT
    assert client.get(STATE).json()['mode'] == 'paper'
    assert Decimal(client.get(STATE).json()['entry_limits']['balance']) == 2000


def test_history_route_is_authorized_and_supports_stable_pages(client):
    path = URL + '/history'
    empty = client.get(path)
    assert empty.status_code == 200
    assert empty.json() == dict(mode='paper', account_id=ACCOUNT, total=0, items=[])
    assert client.get(path + '?limit=0').status_code == 422
    assert client.get(path + '?limit=501').status_code == 422
    assert client.get(path + '?offset=-1').status_code == 422

    position = open_position(client)
    book = client.app.state.paper_book
    with book.read_transaction() as (_, state):
        version_before_history = state['version']
    response = client.get(path + '?limit=1&offset=0')
    assert response.status_code == 200
    with book.read_transaction() as (_, state):
        assert state['version'] == version_before_history
    result = response.json()
    assert result['mode'] == 'paper' and result['account_id'] == ACCOUNT
    assert result['total'] == 1 and len(result['items']) == 1
    item = result['items'][0]
    assert item['id'] == position['id']
    assert item['symbol'] == SYMBOL and item['side'] == 'long'
    assert item['status'] == 'open' and item['closed'] is None
    assert item['realized_pnl'] is None and item['exit'] is None
    assert isinstance(item['opened'], int)
    assert isinstance(item['entry'], str) and isinstance(item['notional'], str)
    assert isinstance(item['entry_fee'], str)
    assert client.get(path + '?limit=1&offset=1').json() == dict(
        mode='paper', account_id=ACCOUNT, total=1, items=[])


@pytest.mark.parametrize('kind,group,action,expected', [
    ('market', 'positions', 'close', 'closed'), ('limit', 'pending', 'cancel', 'cancelled')
])
def test_practice_entry_review_and_management(client, kind, group, action, expected):
    request = ticket(kind)
    auto = client.post(URL + '/auto-stop', json=dict(request, stop=''))
    assert auto.status_code == 200 and Decimal(auto.json()['stop']) > 0
    review = client.post(URL + '/preview', json=request)
    assert review.status_code == 200, review.text
    plan = review.json()
    assert plan['mode'] == 'paper'
    assert Decimal(plan['plan']['leverage']) == 100
    command = dict(ticket=request, preview_id=plan['preview_id'], request_id=uuid4().hex,
                   policy_revision=plan['policy_revision'], confirmed_live=False)
    path = URL + '/order-requests'
    assert client.post(path, json=dict(command, confirmed_live=True)).status_code == 409
    assert client.post(path, json=dict(command, preview_id=None)).status_code == 409
    assert not client.get(STATE).json()[group]
    reply = client.post(path, json=command)
    assert reply.status_code == 200, reply.text
    assert reply.json()['mode'] == 'paper' and reply.json()['id'] == command['request_id']
    assert client.post(path, json=command).json()['id'] == command['request_id']
    assert client.get(path + '/' + command['request_id']).json()['status'] == reply.json()['status']
    rows = client.get(STATE).json()[group]
    assert len(rows) == 1
    identity = rows[0]['id']
    manage = URL + ('/positions/' if kind == 'market' else '/orders/') + identity + '/' + action
    key = {'request_id': uuid4().hex}
    assert client.post(manage, json=dict(key, confirmed_live=True)).status_code == 409
    assert client.post(manage, json=key).json()['status'] == expected
    assert client.post(manage, json=key).json()['status'] == expected
    assert client.get(path + '/' + command['request_id']).json()['status'] == expected
    after = client.get(STATE).json()
    assert not after[group]
    cash = Decimal(after['entry_limits']['balance'])
    if kind == 'market':
        assert cash < 2000
    else:
        assert cash == 2000


def test_late_request_can_be_fenced_in_practice_only(client):
    path = URL + '/order-requests/' + uuid4().hex
    assert client.get(path).json()['status'] == 'not_found'
    result = client.post(path + '/abandon-unreceived', json={})
    assert result.status_code == 200
    assert result.json()['status'] == 'cancelled'
    assert client.get(path).json()['mode'] == 'paper'


def test_exact_quantity_close_is_strict_idempotent_and_revision_checked(client):
    position = open_position(client)
    assert position['close_step'] == '.01'
    assert position['close_minimum'] == '.01'
    path = f'{URL}/positions/{position["id"]}/close-quantity'
    legacy_path = f'{URL}/positions/{position["id"]}/close'
    body = quantity_close_body(position)

    # The legacy full-close route cannot consume a new quantity payload.
    before = Decimal(position['remaining'])
    assert client.post(legacy_path, json=body).status_code == 422
    assert Decimal(client.get(STATE).json()['positions'][0]['remaining']) == before
    assert client.post(path, json=dict(body, confirmed_live=True)).status_code == 409
    assert client.post(path, json=dict(body, fraction='0.25')).status_code == 422
    assert client.post(path, json=dict(body, quantity=1.23)).status_code == 422
    assert client.post(path, json={key: value for key, value in body.items()
        if key != 'confirmed_live'}).status_code == 422
    assert client.post(path, json=dict(body, live=False)).status_code == 422

    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    receipt = response.json()
    assert receipt == dict(id=position['id'], status='reduced', quantity='1.23',
        remaining=str(before - Decimal('1.23')), mode='paper')
    assert client.post(path, json=body).json() == receipt
    assert client.post(path, json=dict(body, quantity='2.00')).status_code == 409

    after = client.get(STATE).json()['positions'][0]
    assert after['protection_revision'] != position['protection_revision']
    stale = quantity_close_body(after, protection_revision=position['protection_revision'])
    assert client.post(path, json=stale).status_code == 409
    assert Decimal(client.get(STATE).json()['positions'][0]['remaining']) == Decimal(receipt['remaining'])

    protection_path = f'{URL}/positions/{position["id"]}/protection'
    changed = client.post(protection_path, json=dict(request_id=uuid4().hex, symbol=SYMBOL,
        protection_revision=after['protection_revision'], stop='99.50', confirmed_live=False))
    assert changed.status_code == 200, changed.text
    stale_after_protection = quantity_close_body(after, quantity='1.00')
    assert client.post(path, json=stale_after_protection).status_code == 409

    latest = client.get(STATE).json()['positions'][0]
    full = client.post(path, json=quantity_close_body(latest, quantity=latest['remaining']))
    assert full.status_code == 200, full.text
    assert full.json()['status'] == 'closed'
    assert Decimal(full.json()['quantity']) == Decimal(latest['remaining'])
    assert Decimal(full.json()['remaining']) == 0


def test_exact_quantity_close_rejects_overstep_dust_and_stale_market(client):
    position = open_position(client)
    path = f'{URL}/positions/{position["id"]}/close-quantity'
    remaining = Decimal(position['remaining'])
    for quantity in (str(remaining + Decimal('.01')), '1.235', str(remaining - Decimal('.005'))):
        response = client.post(path, json=quantity_close_body(position, quantity=quantity))
        assert response.status_code == 409
    assert Decimal(client.get(STATE).json()['positions'][0]['remaining']) == remaining

    book = client.app.state.paper_book
    book.update_market({SYMBOL: dict(symbol=SYMBOL, tradable=True, max_leverage=100,
            contract_value='.01', tick='.01', minimum='2', step='.01')},
        {SYMBOL: dict(last='100', ask='100', bid='100', time=time.time())})
    revised = client.get(STATE).json()['positions'][0]
    assert client.post(path, json=quantity_close_body(revised, quantity='1.00')).status_code == 409
    assert client.post(path, json=quantity_close_body(revised,
        quantity=str(Decimal(revised['remaining']) - Decimal('1.00')))).status_code == 409

    with book.transaction() as (_, state):
        state['quotes'][SYMBOL]['time'] -= 1000
    stale_quote = client.get(STATE).json()['positions'][0]
    response = client.post(path, json=quantity_close_body(stale_quote, quantity='2.00'))
    assert response.status_code == 409
    assert '行情' in response.json()['detail']
    assert Decimal(client.get(STATE).json()['positions'][0]['remaining']) == Decimal(stale_quote['remaining'])


@pytest.mark.parametrize('side', ['long', 'short'])
def test_protection_edits_one_effective_tp_level_in_both_directions(client, side):
    position = open_position(client, side)
    assert len(position['take_profit_prices']) == 2
    assert all(isinstance(value, str) for value in position['take_profit_prices'])
    index = 1
    direction = Decimal(1) if side == 'long' else Decimal(-1)
    requested = str(Decimal(position['take_profit_prices'][index]) + direction * Decimal(10))
    take_profits = [None, requested]
    body = dict(request_id=uuid4().hex, symbol=SYMBOL,
        protection_revision=position['protection_revision'], take_profits=take_profits,
        confirmed_live=False)
    path = f'{URL}/positions/{position["id"]}/protection'

    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    receipt = response.json()
    assert receipt['id'] == position['id'] and receipt['status'] == 'verified'
    assert receipt['mode'] == 'paper'
    assert receipt['take_profit_prices'][index] == requested
    assert client.post(path, json=body).json() == receipt

    after = client.get(STATE).json()['positions'][0]
    assert after['take_profit_prices'][index] == requested
    assert after['protection_revision'] != position['protection_revision']
    assert client.post(f'/v1/positions/{position["id"]}/protection', json=body).status_code == 404


def test_protection_revision_is_checked_atomically_and_replays_are_idempotent(client):
    position = open_position(client)
    path = f'{URL}/positions/{position["id"]}/protection'
    body = dict(request_id=uuid4().hex, symbol=SYMBOL,
        protection_revision=position['protection_revision'], stop='99.50', confirmed_live=False)

    changed = client.post(path, json=body)
    assert changed.status_code == 200, changed.text
    assert client.post(path, json=body).json() == changed.json()

    stale = dict(body, request_id=uuid4().hex, stop='99.75')
    response = client.post(path, json=stale)
    assert response.status_code == 409
    assert '持仓保护已变化' in response.json()['detail']
    assert client.get(STATE).json()['positions'][0]['stop'] == '99.50'

    reused = dict(body, stop='99.75')
    assert client.post(path, json=reused).status_code == 409


def test_completed_tp_stage_is_visible_and_cannot_be_changed(client):
    position = open_position(client)
    first_target = Decimal(position['take_profit_prices'][0])
    price = first_target + Decimal('.01')
    book = client.app.state.paper_book
    book.update_market({SYMBOL: dict(symbol=SYMBOL, tradable=True, max_leverage=100,
            contract_value='.01', tick='.01', minimum='.01', step='.01')},
        {SYMBOL: dict(last=str(price), ask=str(price), bid=str(price), time=time.time())})

    updated = client.get(STATE).json()['positions'][0]
    assert updated['stages'] == [0]
    assert Decimal(updated['remaining']) < Decimal(position['remaining'])
    assert len(updated['take_profit_prices']) == 2
    assert updated['protection_revision'] != position['protection_revision']
    body = dict(request_id=uuid4().hex, symbol=SYMBOL,
        protection_revision=updated['protection_revision'],
        take_profits=[str(first_target + Decimal(10)), None], confirmed_live=False)
    response = client.post(f'{URL}/positions/{position["id"]}/protection', json=body)
    assert response.status_code == 409
    assert '已完成的止盈档位不能修改' in response.json()['detail']


def test_protection_rejects_multiple_changes_live_confirmation_and_wrong_symbol(client):
    position = open_position(client)
    path = f'{URL}/positions/{position["id"]}/protection'
    base = dict(request_id=uuid4().hex, symbol=SYMBOL,
        protection_revision=position['protection_revision'])
    assert client.post(path, json=dict(base, stop='99.50',
        take_profits=[None, '120'])).status_code == 409
    assert client.post(path, json=dict(base, stop='99.50', confirmed_live=True)).status_code == 409
    assert client.post(path, json=dict(base, symbol='BTC-USDT-SWAP', stop='99.50')).status_code == 409
    assert client.post(path, json=dict(base, stop=None, take_profits=[None, None])).status_code == 409
