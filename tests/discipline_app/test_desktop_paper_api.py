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
    with TestClient(create_paper_app(book, TOKEN, market_enabled=False),
                    headers={'Authorization': 'Bearer ' + TOKEN, 'X-Spike-Account': ACCOUNT}) as session:
        yield session


def ticket(kind='market'):
    return dict(client_surface='desktop', balance_multiple='2', symbol=SYMBOL, kind=kind, side='long',
                stop='99' if kind == 'market' else '94', price='' if kind == 'market' else '95',
                fraction='1', leverage=1, sizing_mode='exposure')


def test_no_live_or_anonymous_path_to_practice(client):
    assert client.get('/v1/state').status_code == 404
    assert client.post('/v1/order-requests', json={}).status_code == 404
    assert client.get(STATE, headers={'Authorization': 'Bearer other'}).status_code == 401
    assert client.get(STATE, headers={'X-Spike-Account': 'primary'}).status_code == 403
    assert client.get(STATE, headers={'Forwarded': 'for=192.0.2.1'}).status_code == 403
    assert client.get(STATE, headers={'Origin': 'https://example.test'}).status_code == 403
    assert client.get(STATE).json()['account_id'] == ACCOUNT
    assert client.get(STATE).json()['mode'] == 'paper'
    assert Decimal(client.get(STATE).json()['entry_limits']['balance']) == 2000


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
