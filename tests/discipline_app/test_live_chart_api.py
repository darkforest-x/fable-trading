"""Exercise the desktop HTTP boundary with a local ledger and fake exchange."""
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from test_desktop_limits import desktop_live, desktop_ticket
from test_live_book import enter
from yoyo.discipline_app.api import create_app

SYMBOL = 'BTC-USDT-SWAP'
TOKEN = 'offline-chart-test-only-' + '0' * 32
HEADERS = {'Authorization': 'Bearer ' + TOKEN, 'X-Spike-Account': 'primary'}


@pytest.fixture
def chart(tmp_path):
    book, exchange, now = desktop_live(tmp_path)
    _, identity, _ = enter(book, desktop_ticket())
    with TestClient(create_app(book, TOKEN, market_enabled=False), headers=HEADERS) as http:
        yield http, book, exchange, identity, now


def read_chart(http, symbol=SYMBOL):
    response = http.get('/v1/chart-state', params={'entry_symbol': symbol})
    assert response.status_code == 200, response.text
    return response.json()


def edit(http, **changes):
    row = read_chart(http)['positions'][0]
    return {**dict(request_id=uuid4().hex, account_id='primary', confirmed_live=True,
                   symbol=SYMBOL, revision=row['protection_revision'], target='stop', price='97'), **changes}


def test_scoped_chart_and_single_verified_change_per_confirmation(chart):
    http, _, exchange, identity, _ = chart
    snapshot = read_chart(http)
    assert snapshot['account_id'] == 'primary' and snapshot['mode'] == 'okx_live'
    assert snapshot['chart_writable'] and snapshot['account_synced'] and snapshot['private_at']
    assert snapshot['server_time'] and snapshot['policy_revision'] and snapshot['policy']
    assert set(snapshot['instruments']) == set(snapshot['quotes']) == {SYMBOL}
    assert 'closed' not in snapshot and 'intents' not in snapshot
    assert read_chart(http, 'ETH-USDT-SWAP')['positions'] == []
    path = f'/v1/positions/{identity}/chart-protection'
    body = edit(http)
    original = snapshot['positions'][0]['take_profit_prices']
    before = len(exchange.writes)
    result = http.post(path, json=body)
    assert result.status_code == 200, result.text
    receipt = result.json()
    assert receipt['id'] == identity and receipt['mode'] == 'okx_live'
    assert receipt['account_id'] == 'primary' and receipt['request_id'] == body['request_id']
    assert receipt['status'] == 'verified' and receipt['protection'] == 'exchange-verified'
    changed = read_chart(http)['positions'][0]
    assert Decimal(changed['stop']) == 97 and changed['take_profit_prices'] == original
    assert receipt['protection_revision'] == changed['protection_revision'] != body['revision']
    assert http.post(path, json={**body, 'request_id': uuid4().hex}).status_code == 409
    assert len(exchange.writes) == before + 1
    target = str(Decimal(original[1]) + 1)
    tier = edit(http, target='tier', tier_index=1, price=target)
    result = http.post(path, json=tier)
    assert result.status_code == 200, result.text
    updated = read_chart(http)['positions'][0]
    assert updated['take_profit_prices'][0] == original[0]
    assert Decimal(updated['take_profit_prices'][1]) == Decimal(target)
    assert changed['stop'] == updated['stop']
    assert len(exchange.writes) == before + 2


@pytest.mark.parametrize('route', ['positions/{}/chart-protection', 'orders/{}/amend'])
def test_chart_rejects_wrong_account_remote_stale_or_ambiguous_edits(chart, route):
    http, _, exchange, identity, _ = chart
    path = '/v1/' + route.format(identity)
    before = len(exchange.writes)
    body = edit(http)
    for bad in (dict(confirmed_live=False), dict(confirmed_live=1), dict(account_id='desktop-paper'),
                dict(account_id='a' + 'b' * 16), dict(price='NaN'), dict(tier_index=1),
                dict(target='tier'), dict(target='tier', tier_index=-1), dict(request_id='bad'),
                dict(extra='other'), dict(revision='unknown'), dict(symbol='SOL-USDT-SWAP')):
        assert http.post(path, json={**body, **bad}).status_code in (409, 422), bad
    for headers in ({'X-Spike-Account': ''}, {'X-Spike-Account': 'a' + '1' * 16},
                    {'Authorization': ''}, {'Forwarded': 'for=example.test'}):
        assert http.post(path, json=body, headers=headers).status_code in (401, 409)
        assert http.get('/v1/chart-state?entry_symbol=' + SYMBOL, headers=headers).status_code in (401, 409)
    exchange.write_enabled = False
    assert not read_chart(http)['chart_writable']
    assert http.post(path, json=body).status_code == 409
    assert len(exchange.writes) == before


def test_resting_routes_bind_the_target_and_confirmation(chart, monkeypatch):
    http, book, exchange, identity, _ = chart
    calls = []

    def amend(*args, **kwargs):
        calls.append((args, kwargs))
        return dict(id=identity, mode='okx_live', status='amended', revision='next')

    monkeypatch.setattr(book, 'amend_pending', amend)
    body = edit(http, target='tier', tier_index=1, price='150')
    before = len(exchange.writes)
    result = http.post(f'/v1/orders/{identity}/amend', json=body)
    assert result.status_code == 200 and result.json()['request_id'] == body['request_id']
    assert result.json()['account_id'] == 'primary'
    assert calls == [((body['request_id'], identity, SYMBOL, body['revision'], 'tier', '150', 1),
                      {'confirmed_live': True})]
    assert len(exchange.writes) == before


@pytest.mark.parametrize('side,old,new,stop', [('long', '99', '98.5', '97'), ('short', '101', '101.5', '103')])
def test_desktop_resting_amend_counts_exactly_one_reservation(tmp_path, side, old, new, stop):
    from copy import deepcopy
    from test_live_book import quote
    from test_managed_orders import ManagedExchange
    from yoyo.discipline_app.live_book import LiveBook
    from yoyo.discipline_app.policy import Policy

    class DesktopVenue(ManagedExchange):
        def get(self, path, **params):
            result = super().get(path, **params)
            if path.endswith('/balance'):
                result[0]['details'][0]['cashBal'] = '1000'
            if path.endswith('/orders-pending'):
                result.extend(deepcopy(list(self.orders.values())))
            if path.endswith('/order'):
                for i, leg in enumerate(result[0]['attachAlgoOrds']):
                    leg['attachAlgoId'] = str(1000 + i)
            return result

        def post(self, path, payload):
            if path.endswith('/amend-order'):
                self.writes.append((path, deepcopy(payload)))
                row, = self.orders.values()
                assert row['ordId'] == payload['ordId'] and payload['cxlOnFail'] is False
                assert 'newSz' not in payload
                row['px'] = payload['newPx']
                return [dict(sCode='0', ordId=row['ordId'])]
            return super().post(path, payload)

    clock = lambda: 1792332000.0
    exchange = DesktopVenue(clock)
    exchange.equity = '10000'
    book = LiveBook(tmp_path / 'desktop-order.sqlite3', exchange, clock,
                    initial_policy=Policy().with_exposure_sizing())
    quote(book)
    assert book.reconcile()
    _, identity, _ = enter(book, desktop_ticket(kind='limit', price=old, side=side, stop=stop,
                                                  balance_multiple='8'))
    assert book.reconcile()
    path = f'/v1/orders/{identity}/amend'
    with TestClient(create_app(book, TOKEN, market_enabled=False), headers=HEADERS) as http:
        row, = read_chart(http)['pending']
        assert row['revision'] and row['stop'] == stop
        body = dict(request_id=uuid4().hex, account_id='primary', confirmed_live=True,
                    symbol=SYMBOL, revision=row['revision'], target='entry', price=new)
        before = len(exchange.writes)
        result = http.post(path, json=body)
        assert result.status_code == 200, result.text
        receipt = result.json()
        updated, = read_chart(http)['pending']
        assert updated['revision'] == receipt['revision'] != row['revision']
        assert updated['price'] == new and Decimal(updated['quantity']) == Decimal(row['quantity'])
        assert updated['stop'] == row['stop'] and updated['take_profit_prices'] == row['take_profit_prices']
        assert http.post(path, json=body).json() == receipt
        assert len(exchange.writes) == before + 1
        # At the lower equity the last accepted stop still fits, but the
        # new entry would consume more than the whole per-trade budget.
        exchange.equity = '4100'
        riskier = '99.99' if side == 'long' else '100.01'
        budget = Decimal(exchange.equity) * Decimal(read_chart(http)['policy']['risk_fraction'])
        assert abs(Decimal(new) - Decimal(stop)) * Decimal(row['quantity']) < budget
        assert abs(Decimal(riskier) - Decimal(stop)) * Decimal(row['quantity']) > budget
        unsafe = http.post(path, json={**body, 'request_id': uuid4().hex,
                                      'revision': updated['revision'], 'price': riskier})
        assert unsafe.status_code == 409, unsafe.text
        assert len(exchange.writes) == before + 1
        assert read_chart(http)['pending'][0]['revision'] == updated['revision']
        exchange.equity = '10000'
        # An unrelated opening order consumes the remaining capacity. Removing
        # the amended order from the calculation must not remove this one.
        exchange.foreign = [dict(instId=SYMBOL, tdMode='cross', posSide='long', side='buy',
            sz='3000', accFillSz='0', px='99', clOrdId='unrelated', ordId='other')]
        blocked = http.post(path, json={**body, 'request_id': uuid4().hex,
                                      'revision': updated['revision'], 'price': old})
        assert blocked.status_code == 409, blocked.text
        assert len(exchange.writes) == before + 1
