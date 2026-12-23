"""Local-only desktop paper ledger tests; no exchange or network fixture."""
from datetime import datetime
from decimal import Decimal
import json
import uuid
from zoneinfo import ZoneInfo

import pytest

from yoyo.discipline_app.desktop_paper import DesktopPaperBook
from yoyo.discipline_app.policy import Rejected


SYMBOLS = ('BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP', 'ADA-USDT-SWAP',
           'XRP-USDT-SWAP', 'DOGE-USDT-SWAP')


def instruments(symbols=SYMBOLS):
    return {symbol: dict(symbol=symbol, step='.001', minimum='.001', tick='.01',
        contract_value='.001', max_leverage=100 if symbol.startswith(('BTC-', 'ETH-')) else 25)
        for symbol in symbols}


def quotes(book, symbols=SYMBOLS, *, price='100'):
    book.update_market(instruments(symbols), {
        symbol: dict(last=price, bid=price, ask=price, time=book.clock()) for symbol in symbols
    })


def make_book(tmp_path, *, at=1792332000.0, path='desktop-paper.sqlite3'):
    now = [at]
    book = DesktopPaperBook(tmp_path / path, lambda: now[0])
    quotes(book)
    return book, now


def ticket(**changes):
    value = dict(symbol='BTC-USDT-SWAP', side='long', kind='market', price='', stop='95',
        take_profits=None, fraction='1', sizing_mode='exposure', leverage=1,
        client_surface='desktop', balance_multiple='1')
    value.update(changes)
    return value


def preview_enter(book, request=None, key=None):
    request = request or ticket()
    reviewed = book.preview(request)
    key = key or uuid.uuid4().hex
    return book.enter(key, request, reviewed['policy_revision'], reviewed['preview_id']), reviewed, key


def test_initial_capital_policy_persistence_and_account_isolation(tmp_path):
    book, _ = make_book(tmp_path)
    state = book.desktop_snapshot('BTC-USDT-SWAP')

    assert state['equity'] == '2000'
    assert state['account_id'] == 'desktop-paper'
    saved_policy = book.snapshot()['policy']
    assert saved_policy['entry_sizing'] == 'exposure'
    assert saved_policy['major_exposure_multiple'] == '10'
    assert saved_policy['alt_exposure_multiple'] == '5'
    assert not hasattr(book, 'client')

    _, _, key = preview_enter(book)
    reopened = DesktopPaperBook(book.path, book.clock)
    assert reopened.request_status(key)['status'] == 'filled'
    assert reopened.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]['id'] == key
    isolated = DesktopPaperBook(tmp_path / 'another-paper.sqlite3', book.clock)
    assert isolated.desktop_snapshot('BTC-USDT-SWAP')['equity'] == '2000'
    assert not isolated.desktop_snapshot('BTC-USDT-SWAP')['positions']


def test_history_paginates_actual_fills_and_ignores_unfilled_orders(tmp_path):
    book, _ = make_book(tmp_path)
    pending_request = ticket(symbol='DOGE-USDT-SWAP', kind='limit', price='90', stop='85',
        balance_multiple='.05')
    pending, _, pending_id = preview_enter(book, pending_request)
    assert pending['status'] == 'pending'

    opened_ids = []
    for symbol in ('BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP'):
        opened, _, identity = preview_enter(book, ticket(symbol=symbol, balance_multiple='.05'))
        assert opened['status'] == 'filled'
        opened_ids.append(identity)

    all_rows = book.history()
    assert all_rows['mode'] == 'paper' and all_rows['account_id'] == 'desktop-paper'
    assert all_rows['total'] == 3
    assert [row['id'] for row in all_rows['items']] == list(reversed(opened_ids))
    assert all(row['status'] == 'open' and row['closed'] is None for row in all_rows['items'])
    assert all(row['realized_pnl'] is None and row['exit'] is None for row in all_rows['items'])
    assert all(isinstance(row['entry'], str) and isinstance(row['notional'], str)
        for row in all_rows['items'])
    assert len({row['opened'] for row in all_rows['items']}) == 1
    assert all(isinstance(row['entry_fee'], str) for row in all_rows['items'])

    first_page = book.history(limit=1, offset=0)
    second_page = book.history(limit=1, offset=1)
    last_page = book.history(limit=1, offset=2)
    assert first_page['total'] == second_page['total'] == last_page['total'] == 3
    assert [first_page['items'][0]['id'], second_page['items'][0]['id'],
        last_page['items'][0]['id']] == list(reversed(opened_ids))
    assert all(pending_id != row['id'] for row in all_rows['items'])


def test_history_merges_scale_ins_and_reports_realized_partial_pnl_once(tmp_path):
    book, now = make_book(tmp_path)
    pending, _, pending_id = preview_enter(book, ticket(symbol='DOGE-USDT-SWAP',
        kind='limit', price='90', stop='85', balance_multiple='.05'))
    assert pending['status'] == 'pending'

    initial_receipt, _, position_id = preview_enter(book,
        ticket(balance_multiple='.05'))
    initial_quantity = Decimal(initial_receipt['plan']['quantity'])
    initial_entry = Decimal(initial_receipt['plan']['entry'])
    initial_notional = initial_quantity * initial_entry

    now[0] += 1
    quotes(book, price='101')
    current = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    partial_quantity = Decimal('.2')
    book.close_quantity('partial-' + uuid.uuid4().hex, position_id, 'BTC-USDT-SWAP',
        current['protection_revision'], str(partial_quantity))
    with book.read_transaction() as (db, _):
        reduced = db.execute("SELECT time, body FROM journal WHERE kind='paper_reduce'").fetchone()
        initial_fill = db.execute("SELECT body FROM journal WHERE kind='paper_fill'").fetchone()[0]
    reduce_event = json.loads(reduced[1])
    fill_event = json.loads(initial_fill)
    expected_partial_pnl = (Decimal(reduce_event['pnl'])
        - Decimal(fill_event['entry_fee']) * partial_quantity / initial_quantity)

    partial = book.history()['items']
    assert len(partial) == 1 and partial[0]['id'] == position_id
    assert partial[0]['status'] == 'partial' and partial[0]['closed'] is None
    assert Decimal(partial[0]['realized_pnl']) == expected_partial_pnl
    assert Decimal(partial[0]['exit']) == Decimal(reduce_event['price'])
    assert Decimal(partial[0]['entry_fee']) == Decimal(fill_event['entry_fee'])

    now[0] += 1
    quotes(book, price='100.20')
    scale_receipt, _, scale_id = preview_enter(book, ticket(balance_multiple='.05'))
    assert scale_receipt['status'] == 'filled' and scale_id != position_id
    with book.read_transaction() as (db, _):
        scale_event = json.loads(db.execute(
            "SELECT body FROM journal WHERE kind='paper_scale_in'").fetchone()[0])
    scaled = book.history()['items']
    assert len(scaled) == 1 and scaled[0]['id'] == position_id
    scale_quantity = Decimal(scale_receipt['plan']['quantity'])
    scale_entry = Decimal(scale_receipt['plan']['entry'])
    assert Decimal(scaled[0]['notional']) == initial_notional + scale_quantity * scale_entry
    assert Decimal(scaled[0]['entry_fee']) == (
        Decimal(fill_event['entry_fee']) + Decimal(scale_event['fee']))
    assert Decimal(scaled[0]['realized_pnl']) == expected_partial_pnl

    now[0] += 1
    quotes(book, price='101')
    book.close('full-' + uuid.uuid4().hex, position_id)
    with book.read_transaction() as (db, state):
        closed_position = next(position for position in state['closed'] if position['id'] == position_id)
        reductions = [json.loads(body) for (body,) in db.execute(
            "SELECT body FROM journal WHERE kind='paper_reduce' ORDER BY seq")]
    closed_rows = book.history()['items']
    assert len(closed_rows) == 1 and closed_rows[0]['id'] == position_id
    assert closed_rows[0]['status'] == 'closed'
    assert closed_rows[0]['closed'] == int(closed_position['closed'])
    assert Decimal(closed_rows[0]['realized_pnl']) == Decimal(closed_position['pnl'])
    expected_exit = (sum((Decimal(event['quantity']) * Decimal(event['price'])
        for event in reductions), Decimal(0))
        / sum((Decimal(event['quantity']) for event in reductions), Decimal(0)))
    assert Decimal(closed_rows[0]['exit']) == expected_exit
    reopened = DesktopPaperBook(book.path, book.clock).history()
    assert reopened['items'] == closed_rows
    assert all(row['id'] != pending_id for row in reopened['items'])


def test_history_keeps_closed_trades_beyond_snapshot_window(tmp_path):
    book, _ = make_book(tmp_path)
    identities = []
    for _ in range(31):
        quotes(book, price='100')
        opened, _, identity = preview_enter(book, ticket(balance_multiple='.01'))
        assert opened['status'] == 'filled'
        identities.append(identity)
        quotes(book, price='101')
        book.close('close-' + uuid.uuid4().hex, identity)

    assert len(book.snapshot()['closed']) == 30
    history = book.history(limit=500)
    assert history['total'] == 31
    assert [item['id'] for item in history['items']] == list(reversed(identities))
    assert all(item['status'] == 'closed' and item['closed'] is not None for item in history['items'])


def test_preview_is_persisted_single_use_and_entry_retry_is_idempotent(tmp_path):
    book, _ = make_book(tmp_path)
    request = ticket()
    reviewed = book.preview(request)
    key = uuid.uuid4().hex
    first = book.enter(key, request, reviewed['policy_revision'], reviewed['preview_id'])
    before = book.desktop_snapshot('BTC-USDT-SWAP')['equity']

    assert first['id'] == key and first['mode'] == 'paper' and first['status'] == 'filled'
    assert first['plan']['leverage'] == 100
    assert book.enter(key, request, reviewed['policy_revision'], reviewed['preview_id']) == first
    assert book.desktop_snapshot('BTC-USDT-SWAP')['equity'] == before
    with pytest.raises(Rejected, match='预览'):
        book.enter(uuid.uuid4().hex, request, reviewed['policy_revision'], reviewed['preview_id'])


def test_stale_scale_preview_cannot_reopen_after_parent_closes_and_retries_are_safe(tmp_path):
    book, _ = make_book(tmp_path)
    _, _, position_id = preview_enter(book, ticket(balance_multiple='.05'))
    parent = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    request = ticket(stop=parent['stop'], balance_multiple='.05')
    reviewed = book.preview(request)
    request_id = uuid.uuid4().hex

    assert reviewed['plan']['add_to'] == position_id
    with book.read_transaction() as (_, state):
        saved_parent = next(position for position in state['positions'] if position['id'] == position_id)
        assert reviewed['plan']['parent_snapshot'] == book.scale_parent_snapshot(saved_parent)
    assert book.close('close-' + uuid.uuid4().hex, position_id)['status'] == 'closed'

    for _ in range(2):
        with pytest.raises(Rejected, match='加仓目标持仓已变化'):
            book.enter(request_id, request, reviewed['policy_revision'], reviewed['preview_id'])
        with book.read_transaction() as (db, state):
            assert not state['positions'] and not state['pending']
            assert db.execute('SELECT 1 FROM receipts WHERE key=?', (request_id,)).fetchone() is None
            assert state['previews'][reviewed['preview_id']].get('consumed_by') is None


def test_desktop_preview_rejects_a_new_or_replaced_scale_target(tmp_path):
    book, _ = make_book(tmp_path)
    first_request = ticket(balance_multiple='.05')
    initial_review = book.preview(first_request)
    first_receipt, _, first_id = preview_enter(book, first_request)

    with pytest.raises(Rejected, match='加仓目标持仓已变化'):
        book.enter(uuid.uuid4().hex, first_request, initial_review['policy_revision'],
                   initial_review['preview_id'])
    assert first_receipt['status'] == 'filled'
    assert [position['id'] for position in book.desktop_snapshot('BTC-USDT-SWAP')['positions']] == [first_id]

    first = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    add_request = ticket(stop=first['stop'], balance_multiple='.05')
    add_review = book.preview(add_request)
    assert add_review['plan']['add_to'] == first_id
    assert book.close('close-' + uuid.uuid4().hex, first_id)['status'] == 'closed'
    replacement, _, replacement_id = preview_enter(book, first_request)
    assert replacement['status'] == 'filled' and replacement_id != first_id

    request_id = uuid.uuid4().hex
    with pytest.raises(Rejected, match='加仓目标持仓已变化'):
        book.enter(request_id, add_request, add_review['policy_revision'], add_review['preview_id'])
    with book.read_transaction() as (db, state):
        assert [position['id'] for position in state['positions']] == [replacement_id]
        assert db.execute('SELECT 1 FROM receipts WHERE key=?', (request_id,)).fetchone() is None


def test_scale_preview_still_requires_its_original_parent_snapshot(tmp_path):
    book, _ = make_book(tmp_path)
    _, _, position_id = preview_enter(book, ticket(balance_multiple='.05'))
    parent = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    request = ticket(stop=parent['stop'], balance_multiple='.05')
    reviewed = book.preview(request)

    with book.transaction() as (_, state):
        current = next(position for position in state['positions'] if position['id'] == position_id)
        current['breakeven'] = not current['breakeven']

    request_id = uuid.uuid4().hex
    with pytest.raises(Rejected, match='加仓目标持仓已变化'):
        book.enter(request_id, request, reviewed['policy_revision'], reviewed['preview_id'])
    with book.read_transaction() as (db, state):
        assert [position['id'] for position in state['positions']] == [position_id]
        assert db.execute('SELECT 1 FROM receipts WHERE key=?', (request_id,)).fetchone() is None


def test_manual_close_and_limit_cancel_are_paper_only_and_status_tracks_them(tmp_path):
    book, _ = make_book(tmp_path)
    request = ticket(balance_multiple='.05')
    opened, _, position_id = preview_enter(book, request)
    close_key = 'close-' + uuid.uuid4().hex
    result = book.close(close_key, position_id)
    assert opened['status'] == 'filled' and result['status'] == 'closed'
    assert not book.desktop_snapshot('BTC-USDT-SWAP')['positions']

    limit = ticket(kind='limit', price='99.90', stop='95', balance_multiple='.05')
    placed, _, order_id = preview_enter(book, limit)
    assert placed['status'] == 'pending'
    assert book.request_status(order_id)['status'] == 'pending'
    cancel_key = 'cancel-' + uuid.uuid4().hex
    assert book.cancel(cancel_key, order_id)['status'] == 'cancelled'
    assert book.request_status(order_id)['status'] == 'cancelled'


def test_same_direction_limit_add_merges_and_status_moves_beyond_pending(tmp_path):
    book, now = make_book(tmp_path)
    first_request = ticket(balance_multiple='.05')
    _, _, position_id = preview_enter(book, first_request)
    initial = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    add_request = ticket(kind='limit', price='99.90', stop=initial['stop'], balance_multiple='.05')
    pending, _, add_id = preview_enter(book, add_request)
    assert pending['status'] == 'pending' and pending['plan']['add_to'] == position_id

    now[0] += 1
    book.update_market(instruments(), {
        symbol: dict(last='99.89', bid='99.89', ask='99.89', time=now[0]) for symbol in SYMBOLS
    })
    merged = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    assert merged['id'] == position_id
    assert float(merged['remaining']) > float(initial['remaining'])
    assert book.request_status(add_id)['status'] == 'filled'


def test_unreceived_request_fence_blocks_delayed_first_entry(tmp_path):
    book, _ = make_book(tmp_path)
    key = uuid.uuid4().hex
    request = ticket()
    reviewed = book.preview(request)

    assert book.request_status(key)['status'] == 'not_found'
    assert book.request_status(key, fence_missing=True)['status'] == 'cancelled'
    assert book.enter(key, request, reviewed['policy_revision'], reviewed['preview_id'])['status'] == 'cancelled'
    assert book.request_status(key)['status'] == 'cancelled'
    assert not book.desktop_snapshot('BTC-USDT-SWAP')['positions']


def test_automatic_stop_is_cost_aware_and_preserves_five_percent_risk(tmp_path):
    book, _ = make_book(tmp_path)
    request = ticket(stop='', balance_multiple='1')
    result = book.auto_stop(request)
    plan = result['plan']

    assert result['entry_limits']['balance_basis'] == 'cashBal'
    assert float(plan['risk']) <= float(plan['budget'])
    assert float(result['stop']) < float(plan['entry'])
    assert float(plan['leverage']) == 100


def test_caps_include_opening_limits_pending_fees_and_global_37_multiple(tmp_path):
    book, _ = make_book(tmp_path)
    requests = [
        ticket(symbol='BTC-USDT-SWAP', kind='limit', price='99.90', stop='99.60', balance_multiple='10'),
        ticket(symbol='ETH-USDT-SWAP', kind='limit', price='99.90', stop='99.60', balance_multiple='10'),
        ticket(symbol='SOL-USDT-SWAP', kind='limit', price='99.90', stop='99.60', balance_multiple='5'),
        ticket(symbol='ADA-USDT-SWAP', kind='limit', price='99.90', stop='99.60', balance_multiple='5'),
        ticket(symbol='XRP-USDT-SWAP', kind='limit', price='99.90', stop='99.60', balance_multiple='5'),
    ]
    for request in requests:
        preview_enter(book, request)

    limits = book.entry_limits('DOGE-USDT-SWAP')
    assert limits['supported'] is True
    assert limits['symbol_cap_multiple'] == '5' and limits['account_cap_multiple'] == '37'
    assert float(limits['account_used_notional']) > 60000
    with pytest.raises(Rejected, match='37|剩余额度'):
        book.preview(ticket(symbol='DOGE-USDT-SWAP', balance_multiple='3'))


def test_four_pending_entries_can_cross_midnight_and_fill_without_mobile_caps(tmp_path):
    midnight = datetime(2026, 12, 22, 23, 59, 30, tzinfo=ZoneInfo('Asia/Shanghai')).timestamp()
    book, now = make_book(tmp_path, at=midnight)
    symbols = SYMBOLS[:4]
    for symbol in symbols:
        request = ticket(symbol=symbol, kind='limit', price='99.90', stop='90', balance_multiple='.01')
        receipt, _, _ = preview_enter(book, request)
        assert receipt['status'] == 'pending'

    with book.read_transaction() as (_, state):
        assert state['daily']['entries'] == 4
    now[0] += 40
    book.update_market(instruments(symbols), {
        symbol: dict(last='99', bid='99', ask='99', time=now[0]) for symbol in symbols
    })
    snapshot = book.desktop_snapshot('BTC-USDT-SWAP')

    assert len(snapshot['positions']) == 4
    assert snapshot['pending'] == []


def test_desktop_snapshot_exposes_only_swift_projection_and_selected_market(tmp_path):
    book, _ = make_book(tmp_path)
    snapshot = book.desktop_snapshot('BTC-USDT-SWAP')

    assert set(snapshot) == {'mode', 'account_id', 'policy_revision', 'server_time', 'private_error',
        'entry_limits', 'positions', 'pending', 'pending_ttl_seconds', 'recent_cancellations',
        'quotes', 'instruments', 'policy', 'equity', 'cooldown_until', 'loss_streak'}
    assert snapshot['cooldown_until'] == snapshot['loss_streak'] == 0
    assert snapshot['recent_cancellations'] == []
    assert snapshot['pending_ttl_seconds'] == 900
    assert set(snapshot['quotes']) == {'BTC-USDT-SWAP'}
    assert set(snapshot['instruments']) == {'BTC-USDT-SWAP'}
    assert 'previews' not in snapshot and 'daily' not in snapshot


def test_chart_estimate_snapshot_projects_policy_and_fee_reserved_capacity_without_preview(tmp_path):
    book, _ = make_book(tmp_path)
    with book.read_transaction() as (_, state):
        before = dict(state['previews'])
    snapshot = book.desktop_snapshot('BTC-USDT-SWAP')
    assert snapshot['policy'] == dict(fee_rate='0.0005', slippage_rate='0.001',
        risk_fraction='0.05', take_profits=[['3', '0.6'], ['5', '0.4']])
    instrument = snapshot['instruments']['BTC-USDT-SWAP']
    assert instrument['step'] == instrument['minimum'] == '.001'
    limits = snapshot['entry_limits']
    assert Decimal(limits['fee_adjusted_room']) == Decimal(20000) / Decimal('1.005')
    assert Decimal(limits['collateral_notional']) == Decimal(2000) / Decimal('0.012')
    with book.read_transaction() as (_, state):
        assert before == state['previews']
    for side, entry, stop, targets, quantity in [
        ('long', '99', '97', ['103', '108'], '45.495'),
        ('short', '101', '103', ['97', '92'], '45.413'),
    ]:
        result = book.preview(ticket(kind='limit', side=side, price=entry, stop=stop,
            take_profits=targets, balance_multiple='10'))['plan']
        assert result['risk_limited'] and result['quantity'] == quantity
        assert result['take_profit_prices'] == targets


def test_scale_in_snapshot_budget_matches_preview_and_minimum_quantity_gate(tmp_path):
    book, _ = make_book(tmp_path)
    _, _, position_id = preview_enter(book, ticket(balance_multiple='.05'))
    position = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    add_request = ticket(stop=position['stop'], balance_multiple='.05')

    allowed_snapshot = book.desktop_snapshot('BTC-USDT-SWAP')
    allowed = book.preview(add_request)['plan']
    allowed_budget = Decimal(allowed_snapshot['scale_in_remaining_budget'])
    assert allowed['add_to'] == position_id
    assert allowed_budget == (Decimal(allowed['merged_budget'])
        - Decimal(allowed['merged_risk']) + Decimal(allowed['risk']))
    instrument = allowed_snapshot['instruments']['BTC-USDT-SWAP']
    assert instrument['minimum'] == '.001' and instrument['step'] == '.001'
    assert Decimal(allowed['quantity']) >= Decimal(instrument['minimum'])

    # Lower only the stored policy fraction to leave a positive budget smaller
    # than the risk required for one instrument minimum. Preview must reject it.
    prior_position_risk = Decimal(allowed['merged_risk']) - Decimal(allowed['risk'])
    with book.transaction() as (_, state):
        state['policy']['risk_fraction'] = str(
            (prior_position_risk + Decimal('.0001')) / book.equity(state))
    limited_snapshot = book.desktop_snapshot('BTC-USDT-SWAP')
    limited_budget = Decimal(limited_snapshot['scale_in_remaining_budget'])
    assert Decimal(0) < limited_budget < Decimal(instrument['minimum']) * Decimal('5')
    with pytest.raises(Rejected, match='风险允许数量低于最小委托量'):
        book.preview(add_request)


def test_position_protection_projection_has_complete_ladder_and_stable_revision(tmp_path):
    book, _ = make_book(tmp_path)
    _, _, identity = preview_enter(book)
    position = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]

    assert position['id'] == identity
    assert len(position['take_profit_prices']) == 2
    assert all(isinstance(value, str) for value in position['take_profit_prices'])
    assert position['close_step'] == '.001'
    assert position['close_minimum'] == '.001'
    assert position['quantity'] == position['remaining']
    assert Decimal(position['entry_fee']) > 0
    assert position['policy']['take_profits'] == [['3', '0.6'], ['5', '0.4']]
    assert position['stages'] == []
    assert position['protection_revision'].startswith('paper-protection-v1:')

    quotes(book, price='100.10')
    market_only = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    assert market_only['protection_revision'] == position['protection_revision']

    changed = book.change_protection('protect-' + uuid.uuid4().hex, identity,
        stop='96', protection_revision=position['protection_revision'],
        symbol='BTC-USDT-SWAP')
    assert changed['status'] == 'verified'
    tightened = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    assert tightened['stop'] == '96'
    assert tightened['protection_revision'] != position['protection_revision']


def test_position_close_rules_are_nil_when_instrument_metadata_is_missing(tmp_path):
    book, _ = make_book(tmp_path)
    _, _, identity = preview_enter(book)
    with book.transaction() as (_, state):
        state['instruments'].pop('BTC-USDT-SWAP')

    position = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    assert position['id'] == identity
    assert position['close_step'] is None
    assert position['close_minimum'] is None


def test_exact_quantity_close_checks_step_remainder_and_revision(tmp_path):
    book, _ = make_book(tmp_path)
    _, _, identity = preview_enter(book, ticket(balance_multiple='.2'))
    before = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    quantity = '1.23'

    first = book.close_quantity('close-' + uuid.uuid4().hex, identity,
        'BTC-USDT-SWAP', before['protection_revision'], quantity)
    assert first == dict(id=identity, status='reduced', quantity='1.23',
        remaining=str(Decimal(before['remaining']) - Decimal(quantity)), mode='paper')
    after = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    assert after['protection_revision'] != before['protection_revision']

    with pytest.raises(Rejected, match='保护已变化'):
        book.close_quantity('stale-' + uuid.uuid4().hex, identity,
            'BTC-USDT-SWAP', before['protection_revision'], '1.00')
    with pytest.raises(Rejected, match='最小数量单位'):
        book.close_quantity('step-' + uuid.uuid4().hex, identity,
            'BTC-USDT-SWAP', after['protection_revision'], '1.0005')
    with pytest.raises(Rejected, match='超过'):
        book.close_quantity('large-' + uuid.uuid4().hex, identity,
            'BTC-USDT-SWAP', after['protection_revision'], str(Decimal(after['remaining']) + Decimal('.01')))
    assert book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]['remaining'] == after['remaining']


def test_exact_quantity_close_rejects_untradeable_remainder_but_allows_exact_tail(tmp_path):
    book, _ = make_book(tmp_path)
    _, _, identity = preview_enter(book, ticket(balance_multiple='.2'))
    with book.transaction() as (_, state):
        state['instruments']['BTC-USDT-SWAP']['minimum'] = '2'
    position = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    with pytest.raises(Rejected, match='低于最小数量'):
        book.close_quantity('small-' + uuid.uuid4().hex, identity,
            'BTC-USDT-SWAP', position['protection_revision'], '1.00')
    tail = Decimal(position['remaining']) - Decimal('1.00')
    with pytest.raises(Rejected, match='余仓低于最小数量'):
        book.close_quantity('dust-' + uuid.uuid4().hex, identity,
            'BTC-USDT-SWAP', position['protection_revision'], str(tail))

    # Older fills may leave a non-step tail below minimum. An explicit exact
    # remainder still follows the established mobile full-close semantics.
    with book.transaction() as (_, state):
        state['positions'][0]['remaining'] = '.015'
    position = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    result = book.close_quantity('full-' + uuid.uuid4().hex, identity,
        'BTC-USDT-SWAP', position['protection_revision'], position['remaining'])
    assert result['status'] == 'closed'
    assert Decimal(result['quantity']) == Decimal('.015')
    assert Decimal(result['remaining']) == 0


def test_protection_revision_invalidates_after_scale_in_changes_position_size(tmp_path):
    book, now = make_book(tmp_path)
    _, _, identity = preview_enter(book, ticket(balance_multiple='.05'))
    before = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    added = ticket(kind='limit', price='99.90', stop=before['stop'], balance_multiple='.05')
    receipt, _, _ = preview_enter(book, added)
    assert receipt['status'] == 'pending'

    now[0] += 1
    book.update_market(instruments(), {
        symbol: dict(last='99.89', bid='99.89', ask='99.89', time=now[0]) for symbol in SYMBOLS
    })
    after = book.desktop_snapshot('BTC-USDT-SWAP')['positions'][0]
    assert after['id'] == identity
    assert after['protection_revision'] != before['protection_revision']
    with pytest.raises(Rejected, match='持仓保护已变化'):
        book.change_protection('stale-' + uuid.uuid4().hex, identity, stop='96',
            protection_revision=before['protection_revision'], symbol='BTC-USDT-SWAP')


def test_pending_fee_tracks_higher_mark_and_releases_on_cancel(tmp_path):
    book, _ = make_book(tmp_path)
    order, _, key = preview_enter(book, ticket(kind='limit', price='99.90', stop='98'))
    quotes(book, price='110')
    with book.read_transaction() as (_, state):
        _, used, fees = book._usage_in(state)
        assert float(used) == pytest.approx(float(order['plan']['quantity']) * 110)
        assert float(fees) == pytest.approx(float(used) * float(book.policy(state).fee_rate))
    book.cancel(uuid.uuid4().hex, key)
    with book.read_transaction() as (_, state):
        assert book._usage_in(state) == (0, 0, 0)
