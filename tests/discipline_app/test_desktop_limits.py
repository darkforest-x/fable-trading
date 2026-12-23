"""Desktop balance-multiple limits against a local synthetic OKX account."""
import uuid
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from yoyo.discipline_app.api import create_app
from yoyo.discipline_app.live_book import LiveBook
from yoyo.discipline_app.order_requests import OrderRequests
from yoyo.discipline_app.policy import Policy, Rejected
from test_live_book import Exchange, quote


class DesktopExchange(Exchange):
    def __init__(self, clock):
        super().__init__(clock)
        self.cash_balance = '1000'

    def get(self, path, **params):
        result = super().get(path, **params)
        if path.endswith('/balance'):
            result[0]['details'][0]['cashBal'] = self.cash_balance
        return result


def desktop_live(tmp_path, *, equity='10000', cash='1000'):
    now = [1792332000.0]
    clock = lambda: now[0]
    exchange = DesktopExchange(clock)
    exchange.equity = equity
    exchange.cash_balance = cash
    exchange.available = equity
    book = LiveBook(tmp_path / 'desktop.sqlite3', exchange, clock,
                    initial_policy=Policy().with_exposure_sizing())
    quote(book)
    assert book.reconcile(), book.snapshot()['private_error']
    return book, exchange, now


def desktop_ticket(**changes):
    return dict(dict(symbol='BTC-USDT-SWAP', side='long', kind='market', price='', stop='95',
                     fraction='1', sizing_mode='exposure', leverage=1,
                     client_surface='desktop', balance_multiple='1'), **changes)


def test_limits_use_cash_balance_and_exchange_positions_and_orders(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    exchange.positions = [dict(instId='BTC-USDT-SWAP', posSide='long', pos='5000',
        mgnMode='cross', avgPx='100', posId='foreign-btc')]
    exchange.foreign = [dict(instId='SOL-USDT-SWAP', tdMode='cross', posSide='long',
        side='buy', sz='1000', accFillSz='500', px='1', clOrdId='foreign-sol-open')]

    assert book.reconcile()
    btc = book.entry_limits('BTC-USDT-SWAP')
    sol = book.entry_limits('SOL-USDT-SWAP')

    assert btc['supported'] is True and btc['reason'] is None
    assert btc['balance_basis'] == 'cashBal' and btc['balance'] == '1000'
    assert btc['symbol'] == 'BTC-USDT-SWAP'
    assert D(btc['symbol_used_notional']) == D('5000')
    assert D(btc['account_used_notional']) == D('5500')
    assert btc['symbol_cap_multiple'] == '10' and btc['account_cap_multiple'] == '37'
    assert D(sol['symbol_used_notional']) == D('500')
    assert D(sol['account_used_notional']) == D('5500')
    assert book.snapshot()['equity'] == '10000'
    assert 'desktop_entry_usage' not in book.snapshot()


def test_coin_and_account_caps_apply_with_fee_buffer_and_request_can_shrink(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    # BTC has only 10 USDT of raw coin room, while the account has ample total room.
    exchange.positions = [dict(instId='BTC-USDT-SWAP', posSide='long', pos='9990',
        mgnMode='cross', avgPx='100', posId='foreign-btc')]
    assert book.reconcile()

    preview = book.preview(desktop_ticket(balance_multiple='0.01'))
    plan = preview['plan']
    assert preview['entry_limits']['balance_basis'] == 'cashBal'
    assert D(preview['entry_limits']['balance']) == D('1000')
    assert D(plan['requested_reserved_notional']) == D('10')
    assert D(plan['reserved_notional']) <= D('10') / (1 + D('10') * D('.0005'))
    assert D(plan['reserved_fee']) == D(plan['reserved_notional']) * D('.0005')
    # Existing coin exposure plus the order and its worst modeled entry fee
    # stays under the post-fee 10x cashBal cap.
    assert D(preview['entry_limits']['symbol_used_notional']) + D(plan['reserved_notional']) + (
        D('10') * D(plan['reserved_fee'])) <= D('10000')

    with pytest.raises(Rejected, match='剩余额度'):
        book.preview(desktop_ticket(balance_multiple='0.011'))
    assert exchange.writes == []


def test_account_total_37_cap_counts_non_app_positions_and_limit_price_reservation(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    exchange.positions = [dict(instId='BTC-USDT-SWAP', posSide='long', pos='36000',
        mgnMode='cross', avgPx='100', posId='foreign-btc')]
    assert book.reconcile()
    sol = book.entry_limits('SOL-USDT-SWAP')
    assert D(sol['account_used_notional']) == D('36000')
    with pytest.raises(Rejected, match='剩余额度'):
        book.preview(desktop_ticket(symbol='SOL-USDT-SWAP', stop='95', balance_multiple='1.1'))

    exchange.positions = []
    assert book.reconcile()
    preview = book.preview(desktop_ticket(symbol='SOL-USDT-SWAP', kind='limit', price='90', stop='85',
                                          balance_multiple='1'))
    plan = preview['plan']
    assert D(plan['reserved_notional']) >= D(plan['notional'])
    assert D(plan['reserved_notional']) == D(plan['quantity']) * D('100')
    assert D(plan['reserved_notional']) <= D(plan['requested_reserved_notional'])


def test_open_positions_use_current_mark_but_pending_limits_use_the_higher_price(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    exchange.positions = [dict(instId='BTC-USDT-SWAP', posSide='long', pos='1000',
        mgnMode='cross', markPx='50', avgPx='100', posId='foreign-btc')]
    exchange.foreign = [dict(instId='SOL-USDT-SWAP', tdMode='cross', posSide='long',
        side='buy', sz='100', accFillSz='0', px='150', clOrdId='foreign-sol-open')]
    assert book.reconcile()

    btc = book.entry_limits('BTC-USDT-SWAP')
    sol = book.entry_limits('SOL-USDT-SWAP')
    assert D(btc['symbol_used_notional']) == D('500')
    assert D(sol['symbol_used_notional']) == D('150')


def test_foreign_pending_fee_reduces_each_coin_limit_on_shared_cash_balance(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    exchange.positions = [dict(instId='BTC-USDT-SWAP', posSide='long', pos='9990',
        mgnMode='cross', markPx='100', posId='foreign-btc')]
    exchange.foreign = [dict(instId='ETH-USDT-SWAP', tdMode='cross', posSide='long',
        side='buy', sz='20000', accFillSz='0', px='100', clOrdId='foreign-eth-open')]
    assert book.reconcile()

    limits = book.entry_limits('BTC-USDT-SWAP')
    assert D(limits['symbol_used_notional']) == D('9990')
    assert D(limits['account_used_notional']) == D('29990')
    # The ETH pending order's modeled $10 entry fee will reduce the same
    # cashBal denominator; it leaves no BTC room under BTC's 10x cap.
    with pytest.raises(Rejected, match='无剩余额度'):
        book.preview(desktop_ticket(balance_multiple='0.005'))


def test_desktop_submission_rechecks_preview_and_requires_preview_id(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    preview = book.preview(desktop_ticket())
    key = uuid.uuid4().hex
    with pytest.raises(Rejected, match='确认'):
        book.enter(key, desktop_ticket(), preview['policy_revision'], preview['preview_id'], False)
    with pytest.raises(Rejected, match='过期|参数变化'):
        book.enter(key, desktop_ticket(balance_multiple='2'), preview['policy_revision'], preview['preview_id'], True)
    assert exchange.writes == []


def test_desktop_commit_rechecks_external_exposure_after_preview(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    request = desktop_ticket(symbol='SOL-USDT-SWAP', balance_multiple='0.1')
    preview = book.preview(request)
    exchange.positions = [dict(instId='BTC-USDT-SWAP', posSide='long', pos='36950',
        mgnMode='cross', markPx='100', posId='foreign-btc')]

    with pytest.raises(Rejected, match='剩余额度'):
        book.enter(uuid.uuid4().hex, request, preview['policy_revision'], preview['preview_id'], True)
    assert exchange.writes == []


def test_desktop_scale_preview_rejects_after_fake_parent_close_without_exchange_write(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    initial_request = desktop_ticket(balance_multiple='0.01')
    initial_preview = book.preview(initial_request)
    initial = book.enter(uuid.uuid4().hex, initial_request, initial_preview['policy_revision'],
                         initial_preview['preview_id'], True)
    assert initial['status'] == 'filled'
    parent = book.snapshot()['positions'][0]
    add_request = desktop_ticket(stop=parent['stop'], balance_multiple='0.01')
    reviewed = book.preview(add_request)
    assert reviewed['plan']['add_to'] == parent['id']

    # Simulate the local fake account observing the original position close.
    with book.transaction() as (_, state):
        state['positions'] = []
        state['intents'][parent['id']]['phase'] = 'closed'
    exchange.positions = []
    exchange.algos.clear()
    writes_before_confirmation = len(exchange.writes)
    request_id = uuid.uuid4().hex

    for _ in range(2):
        with pytest.raises(Rejected, match='加仓目标持仓已变化'):
            book.enter(request_id, add_request, reviewed['policy_revision'], reviewed['preview_id'], True)
        assert len(exchange.writes) == writes_before_confirmation
        with book.read_transaction() as (_, state):
            assert not state['positions'] and request_id not in state['intents']


def test_desktop_async_request_requires_a_single_use_preview(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    requests = OrderRequests()
    body = dict(request_id=uuid.uuid4().hex, ticket=desktop_ticket(), policy_revision=1,
                preview_id=None, confirmed_live=True)
    try:
        with pytest.raises(Rejected, match='有效预览'):
            requests.submit(book, body)
        assert exchange.writes == []
    finally:
        requests.shutdown()


def test_desktop_auto_stop_uses_balance_multiple_and_keeps_one_r(tmp_path):
    book, exchange, _ = desktop_live(tmp_path)
    result = book.auto_stop(desktop_ticket(stop=''))
    assert result['entry_limits']['balance_basis'] == 'cashBal'
    assert D(result['plan']['reserved_notional']) <= D('1000')
    assert D(result['plan']['risk']) <= D(result['plan']['budget'])
    assert (D(result['plan']['entry']) - D(result['stop'])) > 0
    assert exchange.writes == []


def test_desktop_bypasses_only_position_and_daily_count_caps(tmp_path):
    book, _, _ = desktop_live(tmp_path)
    with book.transaction() as (_, state):
        state['instruments']['SUI-USDT-SWAP'] = dict(symbol='SUI-USDT-SWAP', step='.01',
            minimum='.01', tick='.01', contract_value='.01', fee_group='2', max_leverage=100)
        state['quotes']['SUI-USDT-SWAP'] = dict(last='100', bid='100', ask='100', time=book.clock())
        for symbol in ('BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP'):
            state['positions'].append(dict(id='app-' + symbol, symbol=symbol, side='long', direction=1,
                quantity='1', remaining='1', entry='100', stop='95', original_stop='95', risk='5',
                margin='1', leverage=100, entry_fee='0', pnl='0', opened=book.clock()-100,
                policy=state['policy'], policy_revision=state['policy_revision'], protection='exchange-verified',
                breakeven=False, stages=[], take_profit_prices=['110', '120'], take_profit_overrides=[None, None]))
        state['daily']['entries'] = 3

    preview = book.preview(desktop_ticket(symbol='SUI-USDT-SWAP'))
    assert preview['plan']['quantity']
    mobile = dict(symbol='SUI-USDT-SWAP', side='long', kind='market', price='', stop='95',
                  fraction='.1', sizing_mode='exposure', leverage=100)
    with pytest.raises(Rejected, match='开仓次数'):
        book.preview(mobile)

    with book.transaction() as (_, state):
        state['daily']['entries'] = 0
    with pytest.raises(Rejected, match='数量已达上限'):
        book.preview(mobile)

    with book.transaction() as (_, state):
        state['daily']['locked_reason'] = '停手保护测试'
    with pytest.raises(Rejected, match='停手保护测试'):
        book.preview(desktop_ticket(symbol='SUI-USDT-SWAP'))


def test_state_capability_preview_and_public_tunnel_gate(tmp_path):
    book, _, _ = desktop_live(tmp_path)
    token = 'desktop-test-token-' + 'x' * 32
    headers = {'Authorization': f'Bearer {token}'}
    with TestClient(create_app(book, token, market_enabled=False)) as client:
        status = client.get('/v1/state?entry_symbol=BTC-USDT-SWAP', headers=headers)
        assert status.status_code == 200
        assert status.json()['entry_limits']['supported'] is True
        assert status.json()['entry_limits']['balance_basis'] == 'cashBal'

        response = client.post('/v1/preview', headers=headers, json=desktop_ticket())
        assert response.status_code == 200
        assert response.json()['entry_limits']['supported'] is True
        assert 'reserved_notional' in response.json()['plan']

        tunneled = client.post('/v1/preview', headers={**headers, 'CF-Connecting-IP': '203.0.113.9'},
                               json=desktop_ticket())
        assert tunneled.status_code == 409
        assert '公共 tunnel' in tunneled.json()['detail']


def test_old_mobile_dump_does_not_gain_desktop_marker():
    from yoyo.discipline_app.api import Ticket

    mobile = Ticket(symbol='BTC-USDT-SWAP', side='long', kind='market', price='', stop='95',
                    fraction='.1', leverage=10)
    assert 'client_surface' not in mobile.model_dump()
    assert 'balance_multiple' not in mobile.model_dump()
