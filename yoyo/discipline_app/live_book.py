"""OKX hedge-mode execution with durable intent and exchange-owned protection.

This standalone ledger reuses decimal sizing and policy gates, never paper fills.
The owner submits each entry/close intent from the App. Background writes are
limited to that intent's protective stops/TPs and cancellation of its own algos.
Sources: OKX API v5 order, position history, attached TP/SL and amend-algos docs.
"""
import copy
import hashlib
import json
import threading
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal
from .book import Book, encoded
from .execution_journal import ExecutionJournal
from .okx_execution import ExchangeRejected, ExchangeUncertain, entry_payload, protective_prices, stable_id
from .live_pending_amend import LivePendingAmendments
from .policy import (Policy, Rejected, dec, positive, desktop_auto_stop, ceil_step, floor_step, json_number,
                     normalize_take_profit_overrides, take_profit_targets,
                     resolve_take_profit_targets, price_on_step)
from .leverage_tiers import fit_order
from .closing import close_fraction, close_quantity
from .managed_orders import ManagedOrders
from .owned_lots import OwnedLots
from .external_records import observed_records, persist_observations
from concurrent.futures import ThreadPoolExecutor


class _Failed:
    """A captured read error, re-raised in the original sequential order."""
    def __init__(self, error):
        self.error = error


class LiveBook(LivePendingAmendments, OwnedLots, ManagedOrders, Book):
    mode = 'okx_live'

    def __init__(self, path, client, clock=time.time, initial_policy=None):
        if client.environment != self.mode:
            raise ValueError('Live ledger requires an explicitly live client')
        super().__init__(path, clock, initial_equity='1')
        self.client = client
        self.outbox = ExecutionJournal(path, clock)
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.readers = None
        with self.transaction() as (_, state):
            state['mode'] = self.mode
            state.setdefault('account_equity', '0')
            state.setdefault('available', '0')
            state.setdefault('private_at', 0)
            state.setdefault('private_error', '正在核对 OKX 实盘账户')
            state.setdefault('desktop_entry_usage', dict(supported=False,
                reason='正在核对 OKX 合约持仓和挂单'))
            state.setdefault('intents', {})
            state.setdefault('previews', {})
            state.setdefault('account_reference', None)
            state.setdefault('foreign', True)
            state['account_synced'] = False
        with self.transaction() as (_, state):
            initialized = state['policy'] is not None
        if not initialized:
            self.configure(initial_policy or Policy().with_exposure_sizing())

    def equity(self, state):
        return dec(state.get('account_equity', '0'))

    def day(self, state):
        if self.equity(state) > 0 and state.get('private_at') and 0<=self.clock()-state['private_at']<=15:
            daily = state['daily']
            key = datetime.fromtimestamp(self.clock(), ZoneInfo('Asia/Shanghai')).date().isoformat()
            if daily and daily['key'] == key and 'app_start_pnl' not in daily:
                # Upgrade retains today's managed settlements and entry fees.
                # For legacy overnight positions no midnight mark was stored:
                # begin their floating-PnL measurement at this observed cutover.
                start = datetime.fromisoformat(key).replace(tzinfo=ZoneInfo('Asia/Shanghai')).timestamp()
                prior = sum((dec(p['pnl']) for p in state['closed'] if p['closed'] < start), Decimal(0))
                carry = [p for p in state['positions'] if p.get('opened', self.clock()) < start]
                baseline = prior + sum((self.position_pnl(state, p) for p in carry), Decimal(0))
                daily.update(app_start_pnl=str(baseline), pnl_scope='app_managed', scope_started_at=self.clock(),
                             overnight_baseline='cutover' if carry else 'no_open_carry')
                if daily['locked_reason'] == '当日净值亏损停手' and self.daily_pnl(state) > -dec(daily['start_equity'])*dec(self.policy(state).daily_loss_fraction):
                    daily['locked_reason'] = None
            super().day(state)

    @staticmethod
    def position_pnl(state, pos):
        mark = dec(state['quotes'].get(pos['symbol'], {}).get('last', pos['entry']))
        return dec(pos['pnl']) + (mark-dec(pos['entry']))*dec(pos['remaining'])*pos['direction']

    def managed_pnl(self, state):
        return (sum((dec(p['pnl']) for p in state['closed']), Decimal(0))
                + sum((self.position_pnl(state, p) for p in state['positions']), Decimal(0)))

    def begin_day(self, state):
        state['daily'].update(app_start_pnl=str(self.managed_pnl(state)), pnl_scope='app_managed', scope_started_at=self.clock())

    def daily_pnl(self, state):
        return self.managed_pnl(state) - dec(state['daily'].get('app_start_pnl', '0'))

    def entry_guard(self, state, exclude_pending=None, add_to=None, *,
                    enforce_daily_entry_limit=True, enforce_position_limit=True):
        if not self.client.write_enabled:
            raise Rejected('实盘执行尚未启用')
        if state.get('private_error') or not 0 <= self.clock()-state.get('private_at', 0) <= 15:
            raise Rejected(state.get('private_error') or '账户状态已过期，暂停开仓')
        if self.equity(state) <= 0:
            raise Rejected('OKX 交易账户没有可用 USDT 净值')
        if any(p['protection'] != 'exchange-verified' for p in state['positions']):
            raise Rejected('持仓保护尚未核对完成，暂停开仓')
        for pending in state['pending']:
            intent = state['intents'].get(pending['id'], {})
            # A verified resting limit is a reservation, not an unknown command.
            # Parent/side duplication and shared collateral remain Book gates.
            if (intent.get('execution_version') != 2
                    or intent.get('phase') not in ('pending', 'partially_filled')
                    or intent.get('payload', {}).get('ordType') != 'limit'
                    or self.outbox.inspect(pending['id'])['phase'] != 'acknowledged'):
                raise Rejected('上一笔委托结果尚未核对完成，暂停开仓')
        if self.outbox.unresolved():
            raise Rejected('交易所请求结果尚未核对，暂停开仓')
        return super().entry_guard(state, exclude_pending, add_to,
            enforce_daily_entry_limit=enforce_daily_entry_limit,
            enforce_position_limit=enforce_position_limit)

    def inherited_leverage(self, state, symbol):
        if symbol in state.get('shared_leverage_errors', []):
            raise Rejected('该合约当前杠杆尚未核对，请稍后重试')
        return state.get('shared_leverage', {}).get(symbol)

    def available_entry_funds(self, state):
        return min(super().available_entry_funds(state), max(Decimal(0), dec(state['available'])))

    @staticmethod
    def _asset_for_symbol(symbol):
        if not isinstance(symbol, str) or not symbol or '-' not in symbol:
            raise Rejected('交易所持仓缺少有效合约，桌面额度暂不可用')
        return symbol.split('-', 1)[0]

    @staticmethod
    def _truth(value):
        return str(value).strip().lower() in ('1', 'true', 'yes')

    def _row_mark(self, state, symbol, row=None):
        row = row or {}
        for field in ('markPx', 'last'):
            raw = row.get(field)
            if raw not in (None, '', '-', '0', 0):
                try:
                    value = dec(raw)
                    if value > 0:
                        return value
                except Rejected:
                    pass
        quote = state.get('quotes', {}).get(symbol, {})
        if 0 <= self.clock() - quote.get('time', 0) <= 15:
            return positive(quote.get('last'), '合约标记价格')
        raise Rejected(f'{symbol} 缺少新鲜标记价格，桌面额度暂不可用')

    def _position_mark(self, state, symbol, row=None, fallback=None):
        try:
            return self._row_mark(state, symbol, row)
        except Rejected:
            row = row or {}
            for value in (row.get('avgPx'), fallback):
                if value not in (None, '', '-', '0', 0):
                    return positive(value, '持仓价格')
            raise

    def _contract_notional(self, state, symbol, contracts, row=None):
        """Use exchange notional when present, otherwise convert contracts at mark."""
        row = row or {}
        quantity = abs(dec(contracts, '持仓数量'))
        if quantity == 0:
            return Decimal(0)
        exchange_notional = row.get('notionalUsd')
        if exchange_notional not in (None, '', '-'):
            try:
                exchange_notional = abs(dec(exchange_notional, '交易所名义价值'))
            except Rejected:
                exchange_notional = Decimal(0)
        else:
            exchange_notional = Decimal(0)
        instrument = state.get('instruments', {}).get(symbol, {})
        contract_value = instrument.get('contract_value')
        if contract_value not in (None, '', '-'):
            try:
                converted = quantity * positive(contract_value, '合约面值') * self._position_mark(state, symbol, row)
                # Recompute at current mark in USDT. Use average price only
                # when mark data is absent, which is conservative for the
                # temporary quote outage case.
                return converted
            except Rejected:
                if exchange_notional <= 0:
                    raise
        if exchange_notional <= 0:
            raise Rejected(f'{symbol} 缺少可核对名义价值，桌面额度暂不可用')
        return exchange_notional

    @staticmethod
    def _order_is_opening(row):
        if LiveBook._truth(row.get('reduceOnly')) or LiveBook._truth(row.get('closeOrder')):
            return False
        if row.get('closeFraction') not in (None, '', '0', 0):
            return False
        side, pos_side = row.get('side'), row.get('posSide')
        if pos_side == 'long' and side == 'buy':
            return True
        if pos_side == 'short' and side == 'sell':
            return True
        if pos_side in ('long', 'short') and side in ('buy', 'sell'):
            return False
        # A malformed/one-way order could reduce or increase exposure. Treat
        # it as opening so an uncertain order can never grant extra capacity.
        if side in ('buy', 'sell'):
            return True
        raise Rejected('交易所挂单方向无法核对，桌面额度暂不可用')

    def _exchange_entry_usage(self, state, positions, orders, algos):
        """Return exchange positions, opening orders, fees and order identities."""
        position_by_side, orders_by_asset, fees_by_asset, client_ids = {}, {}, {}, set()

        def add_position(symbol, side, notional):
            key = (symbol, side if side in ('long', 'short') else 'net')
            position_by_side[key] = position_by_side.get(key, Decimal(0)) + notional

        def add_order(symbol, notional, fee_rate, row):
            asset = self._asset_for_symbol(symbol)
            orders_by_asset[asset] = orders_by_asset.get(asset, Decimal(0)) + notional
            fees_by_asset[asset] = fees_by_asset.get(asset, Decimal(0)) + notional * fee_rate
            if row.get('clOrdId'):
                client_ids.add(str(row['clOrdId']))

        for row in positions:
            symbol = row.get('instId')
            if not symbol:
                if dec(row.get('pos') or '0') != 0:
                    raise Rejected('交易所持仓缺少合约编号，桌面额度暂不可用')
                continue
            quantity = dec(row.get('pos') or '0', '持仓数量')
            if quantity:
                add_position(symbol, row.get('posSide'), self._contract_notional(state, symbol, quantity, row))
        fee_rate = dec(self.policy(state).fee_rate)
        for row in list(orders) + list(algos):
            symbol = row.get('instId')
            if not symbol:
                raise Rejected('交易所挂单缺少合约编号，桌面额度暂不可用')
            if not self._order_is_opening(row):
                if row.get('clOrdId'):
                    client_ids.add(str(row['clOrdId']))
                if row.get('algoClOrdId'):
                    client_ids.add(str(row['algoClOrdId']))
                continue
            if 'sz' not in row:
                raise Rejected(f'{symbol} 开仓挂单缺少数量，桌面额度暂不可用')
            remaining = max(Decimal(0), dec(row['sz'], '挂单数量') - dec(row.get('accFillSz') or '0', '已成交数量'))
            if not remaining:
                continue
            instrument = state.get('instruments', {}).get(symbol, {})
            contract_value = instrument.get('contract_value')
            if contract_value in (None, '', '-'):
                raise Rejected(f'{symbol} 缺少合约面值，桌面额度暂不可用')
            mark = self._row_mark(state, symbol, row)
            prices = [mark]
            for field in ('px', 'orderPx', 'triggerPx', 'tpTriggerPx', 'slTriggerPx'):
                raw = row.get(field)
                if raw not in (None, '', '-', '0', 0):
                    price = dec(raw, '挂单价格')
                    if price > 0:
                        prices.append(price)
            notional = remaining * positive(contract_value, '合约面值') * max(prices)
            add_order(symbol, notional, fee_rate, row)
            for identity in (row.get('clOrdId'), row.get('algoClOrdId')):
                if identity:
                    client_ids.add(str(identity))
        return position_by_side, orders_by_asset, fees_by_asset, client_ids

    def _desktop_usage(self, state, positions, orders, algos, cash_balance):
        try:
            observed_positions, observed_orders, pending_fees, exchange_order_ids = self._exchange_entry_usage(
                state, positions, orders, algos)
            managed_positions = {}
            for pos in state.get('positions', []):
                key = (pos['symbol'], pos['side'])
                mark = self._position_mark(state, pos['symbol'], fallback=pos.get('entry'))
                used = mark * dec(pos['remaining'])
                managed_positions[key] = managed_positions.get(key, Decimal(0)) + used
            by_asset = dict(observed_orders)
            for key in set(observed_positions) | set(managed_positions):
                symbol, _ = key
                # The exchange aggregate includes App lots in steady state.
                # If the newest App fill has not reached the positions read,
                # add only its unobserved same-side excess alongside foreign lots.
                notional = max(observed_positions.get(key, Decimal(0)), managed_positions.get(key, Decimal(0)))
                asset = self._asset_for_symbol(symbol)
                by_asset[asset] = by_asset.get(asset, Decimal(0)) + notional
            for order in state.get('pending', []):
                intent = state.get('intents', {}).get(order['id'], {})
                entry_id = intent.get('payload', {}).get('clOrdId')
                if entry_id and entry_id in exchange_order_ids:
                    continue
                applied_contracts = dec(intent.get('applied_size', order.get('applied_size', '0')) or '0')
                contract_value = positive(state['instruments'][order['symbol']]['contract_value'], '合约面值')
                applied = applied_contracts * contract_value
                remaining = max(Decimal(0), dec(order['plan']['quantity']) - applied)
                if remaining <= 0:
                    continue
                asset = self._asset_for_symbol(order['symbol'])
                mark = self._row_mark(state, order['symbol'])
                used = max(mark, dec(order['plan']['entry'])) * remaining
                by_asset[asset] = by_asset.get(asset, Decimal(0)) + used
                pending_fees[asset] = pending_fees.get(asset, Decimal(0)) + used * dec(self.policy(state).fee_rate)
            return dict(supported=True, reason=None, by_asset={key: str(value) for key, value in by_asset.items()},
                        pending_fee_by_asset={key: str(value) for key, value in pending_fees.items()},
                        account_used_notional=str(sum(by_asset.values(), Decimal(0))),
                        account_pending_fee=str(sum(pending_fees.values(), Decimal(0))),
                        cash_balance=str(dec(cash_balance, 'USDT 现金余额')), as_of=self.clock())
        except (KeyError, TypeError, ValueError, Rejected) as exc:
            return dict(supported=False, reason=str(exc), by_asset={}, pending_fee_by_asset={},
                        account_used_notional='0', account_pending_fee='0', cash_balance=str(cash_balance),
                        as_of=self.clock())

    def _entry_limits_in(self, state, symbol):
        usage = state.get('desktop_entry_usage') or {}
        if state.get('private_error'):
            return dict(supported=False, reason=state['private_error'])
        if not state.get('private_at') or not 0 <= self.clock() - state['private_at'] <= 15:
            return dict(supported=False, reason='账户与交易所挂单核对已过期，暂停桌面开仓')
        policy = self.policy(state)
        if policy.entry_sizing != 'exposure' or policy.margin_mode != 'cross':
            return dict(supported=False, reason='当前账户未启用 exposure/cross 策略，桌面开仓已停用')
        if not usage.get('supported'):
            return dict(supported=False, reason=usage.get('reason') or '账户名义敞口无法核对，暂停桌面开仓')
        if not isinstance(symbol, str) or not symbol.endswith('-USDT-SWAP'):
            return dict(supported=False, reason='请选择 USDT 永续合约')
        asset = self._asset_for_symbol(symbol)
        try:
            balance = dec(state['cash'], 'USDT 现金余额')
            used = dec(usage['by_asset'].get(asset, '0'))
            account_used = dec(usage['account_used_notional'])
        except (KeyError, TypeError, ValueError, Rejected):
            return dict(supported=False, reason='USDT 余额或账户名义敞口无法核对，暂停桌面开仓')
        symbol_multiple = Decimal(10) if asset in ('BTC', 'ETH') else Decimal(5)
        return dict(supported=True, reason=None, balance_basis='cashBal', balance=str(balance), symbol=symbol,
                    symbol_used_notional=str(used), account_used_notional=str(account_used),
                    symbol_cap_multiple=str(symbol_multiple), account_cap_multiple='37')

    def entry_limits(self, symbol):
        with self.read_transaction() as (_, state):
            return self._entry_limits_in(state, symbol)

    def _desktop_ticket(self, request):
        if request.get('client_surface') != 'desktop':
            if 'client_surface' in request or 'balance_multiple' in request:
                raise Rejected('桌面开仓协议无效，请更新 App 后重新预览')
            return None
        if request.get('sizing_mode') != 'exposure' or dec(request.get('fraction'), '仓位比例') != 1:
            raise Rejected('桌面票据必须使用 exposure 模式和 1 倍份额')
        if dec(request.get('leverage'), '杠杆') != 1:
            raise Rejected('桌面 balance_multiple 不是交易所杠杆，请保持 leverage=1')
        multiple_raw = request.get('balance_multiple')
        if not isinstance(multiple_raw, str):
            raise Rejected('请填写本次余额倍数')
        multiple = positive(multiple_raw, '本次余额倍数')
        if multiple > 37:
            raise Rejected('本次余额倍数不得超过账户总上限 37')
        return multiple

    def _desktop_capacity(self, state, limits):
        usage = state['desktop_entry_usage']
        balance = dec(limits['balance'])
        symbol = limits['symbol']
        asset = self._asset_for_symbol(symbol)
        symbol_multiple = dec(limits['symbol_cap_multiple'])
        account_multiple = dec(limits['account_cap_multiple'])
        symbol_used = dec(limits['symbol_used_notional'])
        account_used = dec(limits['account_used_notional'])
        account_fee = dec(usage.get('account_pending_fee', '0'))
        fee_rate = dec(self.policy(state).fee_rate)
        raw_symbol = symbol_multiple * balance - symbol_used
        raw_account = account_multiple * balance - account_used
        raw_remaining = max(Decimal(0), min(raw_symbol, raw_account))
        after_fee_symbol = max(Decimal(0), symbol_multiple * balance - symbol_used - symbol_multiple * account_fee) / (
            1 + symbol_multiple * fee_rate)
        after_fee_account = max(Decimal(0), account_multiple * balance - account_used - account_multiple * account_fee) / (
            1 + account_multiple * fee_rate)
        return raw_remaining, min(after_fee_symbol, after_fee_account)

    def _shared_leverage(self, positions, orders, algos):
        # Cross leverage is shared across both hedge sides of an instrument.
        symbols = {row['instId'] for row in [p for p in positions if dec(p.get('pos') or '0')!=0]+orders+algos
                   if row.get('mgnMode', row.get('tdMode', 'cross'))=='cross'}
        with self.read_transaction() as (_, state):
            symbols.intersection_update(state['instruments'])
        names = sorted(symbols)
        values = self._read_many([('/api/v5/account/leverage-info', dict(instId=name,mgnMode='cross')) for name in names])
        shared, errors = {}, []
        for name, result in zip(names, values):
            try:
                rows = self._value(result)
                rates = {dec(r['lever']) for r in rows}
                if len(rates)!=1 or not rates or next(iter(rates))<=0:
                    raise Rejected('Invalid shared leverage')
                shared[name] = json_number(next(iter(rates)))
            except Exception:
                errors.append(name)
        with self.transaction() as (_, state):
            # None means both hedge sides were observed as zero. Unknown
            # quantities are tracked separately so a clean close-only algo
            # cannot mask a malformed opening order for the same symbol.
            shared_quantities = {symbol: {'long': Decimal(0), 'short': Decimal(0)}
                                 for symbol in shared}
            quantity_errors = set()
            def add_shared(symbol, side, quantity):
                sides = shared_quantities.setdefault(symbol, {'long': Decimal(0), 'short': Decimal(0)})
                sides[side] += quantity
            for row in positions:
                symbol = row.get('instId')
                instrument = state['instruments'].get(symbol)
                try:
                    side = row.get('posSide')
                    if (symbol in shared and row.get('mgnMode', row.get('tdMode', 'cross')) == 'cross'
                            and dec(row.get('pos') or '0') != 0):
                        if not instrument or side not in ('long', 'short'):
                            quantity_errors.add(symbol)
                            continue
                        add_shared(symbol, side, abs(dec(row['pos']) * dec(instrument['contract_value'])))
                except (KeyError, TypeError, ValueError, Rejected):
                    if symbol in shared:
                        quantity_errors.add(symbol)
            for row in orders:
                symbol = row.get('instId')
                instrument = state['instruments'].get(symbol)
                try:
                    side = row.get('posSide')
                    order_side = row.get('side')
                    if (symbol not in shared
                            or row.get('tdMode', row.get('mgnMode', 'cross')) != 'cross'):
                        continue
                    if str(row.get('reduceOnly', 'false')).lower() == 'true':
                        continue
                    opening = ((side == 'long' and row.get('side') == 'buy')
                               or (side == 'short' and row.get('side') == 'sell'))
                    reducing = ((side == 'long' and order_side == 'sell')
                                or (side == 'short' and order_side == 'buy'))
                    if reducing:
                        continue  # Hedge-mode opposite-side order can only reduce.
                    if not opening:
                        quantity_errors.add(symbol)
                        continue
                    if (not instrument or 'sz' not in row or 'accFillSz' not in row
                            or side not in ('long', 'short')):
                        quantity_errors.add(symbol)
                        continue
                    remaining_lots = max(Decimal(0), dec(row['sz']) - dec(row['accFillSz']))
                    if remaining_lots:
                        add_shared(symbol, side, remaining_lots * dec(instrument['contract_value']))
                except (KeyError, TypeError, ValueError, Rejected):
                    if symbol in shared:
                        quantity_errors.add(symbol)
            for row in algos:
                symbol = row.get('instId')
                if (symbol not in shared
                        or row.get('tdMode', row.get('mgnMode', 'cross')) != 'cross'):
                    continue
                side, order_side = row.get('posSide'), row.get('side')
                # Explicit reduce-only and hedge-mode opposite-side algos are
                # trusted closes. A same-side trigger can grow exposure and
                # must reserve its unfilled opening amount.
                reduce_only = str(row.get('reduceOnly', 'false')).lower() == 'true'
                close_all = bool(row.get('closeFraction')) or str(row.get('closeOrder', 'false')).lower() == 'true'
                if reduce_only or close_all or ((side == 'long' and order_side == 'sell')
                                                or (side == 'short' and order_side == 'buy')):
                    continue
                opening = ((side == 'long' and order_side == 'buy')
                           or (side == 'short' and order_side == 'sell'))
                instrument = state['instruments'].get(symbol)
                if not opening or not instrument or 'sz' not in row:
                    quantity_errors.add(symbol)
                    continue
                try:
                    amount = max(Decimal(0), dec(row['sz']) - dec(row.get('accFillSz') or '0'))
                    add_shared(symbol, side, amount * dec(instrument['contract_value']))
                except (KeyError, TypeError, ValueError, Rejected):
                    quantity_errors.add(symbol)
            state.update(shared_leverage=shared, shared_leverage_errors=errors,
                         shared_quantities={k:{side:str(v) for side,v in sides.items()}
                                            for k,sides in shared_quantities.items()},
                         shared_quantity_errors=sorted(quantity_errors))
            for pos in state['positions']:
                if pos['symbol'] in shared:
                    pos['leverage']=shared[pos['symbol']]
                    # The ledger stores margin on initial quantity basis;
                    # reserved() prorates by remaining/quantity exactly once.
                    pos['margin']=str(dec(pos['quantity'])*dec(pos['entry'])/dec(pos['leverage']))

    def _preview_limit_amendment(self, state, intent, request, reviewed, exposure):
        """Reprice one existing reservation, without changing the live ledger.

        The two OKX order lists originate in different reads. Only discount
        a reservation from the exact read that actually contained that order.
        Keep every other managed and external reservation in the preview.
        """
        symbol, side = request['symbol'], request['side']
        payload = intent['payload']
        quantity = positive(intent['plan']['quantity'])
        contract = positive(state['instruments'][symbol]['contract_value'])
        exchange_id = self._entry_order_id(intent)
        if not exchange_id:
            raise Rejected('无法核对交易所原委托编号')
        if quantity != positive(payload['sz']) * contract:
            raise Rejected('原挂单数量与合约面值不符，请核对')

        def own_order(rows):
            matches = [r for r in rows if r.get('clOrdId') == payload['clOrdId']]
            if not matches:
                return None
            row = matches[0]
            if (len(matches) != 1 or row.get('instId') != symbol or row.get('posSide') != side
                    or row.get('side') != payload['side'] or not self._order_is_opening(row)
                    or row.get('tdMode') != payload['tdMode']
                    or dec(row.get('sz')) != dec(payload['sz']) or dec(row.get('accFillSz')) != 0
                    or row.get('ordId') != exchange_id):
                raise Rejected('原挂单已变化，请重新核对')
            return row

        working = dict(state, pending=[p for p in state['pending'] if p['id'] != intent['id']])
        if own_order(exposure['tier_orders']) is not None:
            holdings = copy.deepcopy(state.get('shared_quantities', {}))
            held = dec(holdings.get(symbol, {}).get(side, '0'))
            if held < quantity:
                raise Rejected('交易所挂单与档位数量不一致')
            holdings[symbol][side] = str(held - quantity)
            working['shared_quantities'] = holdings
        if request.get('client_surface') == 'desktop':
            own = own_order(exposure['orders'])
            working['desktop_entry_usage'] = self._desktop_usage(working, exposure['positions'],
                [row for row in exposure['orders'] if row is not own], exposure['algos'], state['cash'])
            # The ledger stores resolved exchange leverage. Desktop tickets
            # always use the wire hint 1; preview_in resolves leverage anew.
            request = dict(request, leverage=1)
        return self.preview_in(working, request, reviewed, amendment_quantity=quantity)

    def preview_in(self, state, request, reviewed_plan=None, *, amendment_quantity=None):
        desktop = request.get('client_surface') == 'desktop'
        multiple = self._desktop_ticket(request) if desktop else None
        if desktop:
            limits = self._entry_limits_in(state, request.get('symbol'))
            if not limits['supported']:
                raise Rejected(limits.get('reason') or '桌面开仓额度无法核对')
            if self.policy(state).entry_sizing != 'exposure' or self.policy(state).margin_mode != 'cross':
                raise Rejected('当前账户未启用 exposure/cross 策略，桌面开仓已停用')
            balance = positive(limits['balance'], 'USDT 现金余额')
            requested_input = balance * multiple
            if amendment_quantity is not None:
                mark = positive(self.quote(state, request['symbol'])['last'])
                requested_input = amendment_quantity * max(mark, positive(request['price']))
            raw_remaining, fee_remaining = self._desktop_capacity(state, limits)
            if requested_input > raw_remaining:
                raise Rejected('本次余额倍数超过该币或全账户剩余额度，请降低倍数后重新预览')
            requested_reserve = min(requested_input, fee_remaining)
            if requested_reserve <= 0:
                raise Rejected('余额扣除开仓费预留后无剩余额度')
            normalized = {key: value for key, value in request.items()
                          if key not in ('client_surface', 'balance_multiple')}
            symbol = normalized['symbol']
            mark = positive(self.quote(state, symbol)['last'])
            direction = 1 if normalized['side'] == 'long' else -1
            policy = self.policy(state)
            if normalized['kind'] == 'limit':
                entry = positive(normalized['price'], '委托价格')
            else:
                quote = self.quote(state, symbol)
                entry = positive(quote['ask'] if normalized['side'] == 'long' else quote['bid']) * (
                    1 + direction * dec(policy.slippage_rate))
            reserved_unit = max(mark, entry)
            requested_at_entry = requested_reserve * entry / reserved_unit
        else:
            if 'client_surface' in request or 'balance_multiple' in request:
                raise Rejected('桌面开仓协议无效，请更新 App 后重新预览')
            normalized = request
            symbol = request['symbol']
            requested_reserve = None
            requested_at_entry = None
        inherited = self.inherited_leverage(state, symbol)
        policy = self.policy(state)
        if (not desktop and policy.entry_sizing == 'margin' and inherited is not None
                and dec(request['leverage']) != dec(inherited)):
            raise Rejected('交易所当前杠杆已变化，请沿用当前杠杆重新预览')
        candidate = next((pos for pos in state['positions'] if pos['symbol'] == symbol), None)
        leverage_override = None
        if desktop:
            leverage_override = (dec(candidate['leverage']) if candidate else
                policy.target_leverage(symbol, state['instruments'][symbol], inherited))
        result = super().preview_in(state, normalized, reviewed_plan,
            leverage_override=leverage_override,
            requested_exposure_notional=requested_at_entry,
            include_policy_exposure=not desktop, desktop_balance=desktop)
        if policy.entry_sizing == 'exposure' or desktop:
            holdings = state.get('shared_quantities', {})
            if inherited is not None and (symbol not in holdings or symbol in state.get('shared_quantity_errors', [])):
                raise Rejected('该合约已有共享委托，但持仓档位数量未核对，暂停开仓')
            major = symbol in ('BTC-USDT-SWAP', 'ETH-USDT-SWAP')
            fixed = inherited if inherited is not None else (dec(leverage_override) if desktop and major else (100 if major else None))
            planned = dec(result['quantity'])
            entry = dec(result['entry'])
            quantity, leverage = fit_order(self.client, state['instruments'][symbol],
                side=request['side'], held=holdings.get(symbol, {}), quantity=planned,
                entry=entry, unit_cost=entry * (2 * dec(policy.fee_rate) + dec(policy.slippage_rate)),
                available=self.available_entry_funds(state), fixed_leverage=fixed,
                reviewed_margin=dec(reviewed_plan['margin']) if reviewed_plan else None)
            if quantity != planned or leverage != dec(result['leverage']):
                result = super().preview_in(state, normalized, reviewed_plan,
                    leverage_override=leverage, extra_quantity_limit=quantity,
                    requested_exposure_notional=requested_at_entry,
                    include_policy_exposure=not desktop, desktop_balance=desktop)
        if dec(result['margin']) + dec(result['costs']) > dec(state['available']):
            raise Rejected('OKX 可用保证金不足')
        if desktop:
            mark = positive(self.quote(state, symbol)['last'])
            reserved = max(mark, dec(result['entry'])) * dec(result['quantity'])
            if reserved > requested_reserve:
                raise Rejected('委托计限名义价值超过本次余额倍数，请重新预览')
            result['reserved_notional'] = str(reserved)
            result['reserved_fee'] = str(reserved * dec(policy.fee_rate))
            result['requested_reserved_notional'] = str(requested_input)
        # Compile before accepting an intent, including minimum split sizes.
        entry_payload('preflight', normalized, result, state['instruments'][symbol], policy, 'long_short_mode')
        return result

    def auto_stop(self, request):
        with self.lock:
            self.reconcile()
            if request.get('client_surface') != 'desktop':
                if 'client_surface' in request or 'balance_multiple' in request:
                    raise Rejected('桌面开仓协议无效，请更新 App 后重新预览')
                return super().auto_stop(request)
            multiple = self._desktop_ticket(request)
            with self.read_transaction() as (_, state):
                self.entry_guard(state, enforce_daily_entry_limit=False, enforce_position_limit=False)
                symbol, side = request['symbol'], request['side']
                policy = self.policy(state)
                if policy.entry_sizing != 'exposure' or policy.margin_mode != 'cross':
                    raise Rejected('当前账户未启用 exposure/cross 策略，桌面开仓已停用')
                instrument = state['instruments'].get(symbol)
                if not instrument or side not in ('long', 'short'):
                    raise Rejected('请选择有效合约和方向')
                limits = self._entry_limits_in(state, symbol)
                if not limits['supported']:
                    raise Rejected(limits.get('reason') or '桌面开仓额度无法核对')
                balance = positive(limits['balance'], 'USDT 现金余额')
                requested_input = balance * multiple
                raw_remaining, fee_remaining = self._desktop_capacity(state, limits)
                if requested_input > raw_remaining:
                    raise Rejected('本次余额倍数超过该币或全账户剩余额度，请降低倍数后重新预览')
                requested_reserve = min(requested_input, fee_remaining)
                if requested_reserve <= 0:
                    raise Rejected('余额扣除开仓费预留后无剩余额度')
                quote = self.quote(state, symbol)
                direction = 1 if side == 'long' else -1
                entry = positive(request['price'], '委托价格') if request['kind'] == 'limit' else positive(
                    quote['ask'] if side == 'long' else quote['bid']) * (1 + direction * dec(policy.slippage_rate))
                reserve_unit = max(positive(quote['last']), entry)
                raw = requested_reserve / reserve_unit
                quantity = floor_step(raw, positive(instrument['step']))
                inherited = self.inherited_leverage(state, symbol)
                existing = next((pos for pos in state['positions'] if pos['symbol'] == symbol), None)
                if existing and existing['side'] != side:
                    raise Rejected('已有反向持仓，不允许反向加仓')
                leverage = (dec(existing['leverage']) if existing else
                    policy.target_leverage(symbol, instrument, inherited))
                quantity, leverage = fit_order(self.client, instrument, side=side,
                    held=state.get('shared_quantities', {}).get(symbol, {}), quantity=quantity, entry=entry,
                    unit_cost=entry * (2 * dec(policy.fee_rate) + dec(policy.slippage_rate)),
                    available=self.available_entry_funds(state),
                    fixed_leverage=(inherited if inherited is not None else (leverage if symbol in ('BTC-USDT-SWAP','ETH-USDT-SWAP') else None)))
                if quantity < positive(instrument['minimum']):
                    raise Rejected('本次余额倍数低于交易所最小委托量')
                # Adding to a managed lot keeps its already approved stop and
                # remaining single-ticket risk budget.
                def suggestion(size):
                    return desktop_auto_stop(policy, self.equity(state), entry, size, instrument['tick'], request)
                stop = existing['stop'] if existing else suggestion(quantity)
                sized = self.preview_in(state, dict(request, stop=str(stop)))
                if not existing and dec(sized['quantity']) < quantity:
                    adjusted = suggestion(sized['quantity'])
                    if adjusted != stop:
                        stop = adjusted
                        sized = self.preview_in(state, dict(request, stop=str(stop)))
                return dict(stop=str(stop), plan=sized, policy_revision=state['policy_revision'],
                            entry_limits=self._entry_limits_in(state, symbol))

    def preview(self, request):
        with self.lock:
            self.reconcile()
            self.check_fee(request['symbol'])
            with self.transaction() as (_, state):
                sized = self.preview_in(state, request)
                limits = (self._entry_limits_in(state, request['symbol'])
                          if request.get('client_surface') == 'desktop' else None)
                identity = uuid.uuid4().hex
                state['previews'] = {k:v for k,v in state['previews'].items() if v['expires'] > self.clock()}
                if len(state['previews']) >= 20:
                    state['previews'].pop(next(iter(state['previews'])))
                state['previews'][identity] = dict(request=request, plan=sized, expires=self.clock()+45,
                    revision=state['policy_revision'], entry_limits=limits)
                result = dict(plan=sized, policy_revision=state['policy_revision'], mode=self.mode, preview_id=identity)
                if limits is not None:
                    result['entry_limits'] = limits
                return result

    def check_fee(self, symbol):
        with self.transaction() as (_, state):
            group=state['instruments'].get(symbol,{}).get('fee_group')
        if not group:
            raise Rejected('合约手续费分组缺失，暂停开仓')
        rows = self.client.get('/api/v5/account/trade-fee', instType='SWAP', instFamily=symbol.removesuffix('-SWAP'))
        fees=rows[0].get('feeGroup',[]) if len(rows)==1 else []
        matching=[row for row in fees if row.get('groupId')==group]
        if len(matching)!=1:
            raise Rejected('未读到合约对应手续费，暂停开仓')
        if max(Decimal(0), -dec(matching[0].get('taker'))) > dec(Policy().fee_rate):
            raise Rejected('交易所实际手续费高于当前成本预留，暂停开仓')

    def enter(self, key, request, revision, preview_id=None, confirmed_live=False):
        if not confirmed_live:
            raise Rejected('请在 App 明确确认本次实盘订单')
        if not isinstance(key, str) or not 16 <= len(key) <= 80 or not key.isalnum():
            raise Rejected('请求编号无效')
        fingerprint = hashlib.sha256(encoded([request, revision, preview_id]).encode()).hexdigest()
        with self.lock:
            self.reconcile()
            with self.transaction() as (db, state):
                intent = state['intents'].get(key)
                if intent:
                    if intent['fingerprint'] != fingerprint:
                        raise Rejected('同一请求编号不能用于不同指令')
                    return self.receipt(intent, state, db)
                saved = state['previews'].get(preview_id)
                if not saved or saved.get('consumed_by') or saved['expires'] < self.clock() or saved['request'] != request or saved['revision'] != revision or revision != state['policy_revision']:
                    raise Rejected('实盘预览已过期或参数变化，请重新确认')
                sized = self.preview_in(state, request, saved['plan'])
                # A changed quote never increases the user's reviewed exposure.
                saved_leverage = saved['plan'].get('leverage')
                if saved_leverage is None:
                    if self.policy(state).entry_sizing != 'margin':
                        raise Rejected('仓位计划版本已更新，请重新预览')
                    saved_leverage = request['leverage']  # pre-upgrade preview schema
                if any(dec(sized[field]) > dec(saved['plan'][field]) for field in
                       ('quantity','notional','risk','margin')) or dec(sized['leverage']) != dec(saved_leverage):
                    raise Rejected('行情变化使本单超出已确认计划，请重新预览')
                if ('reserved_notional' in saved['plan'] and
                        dec(sized.get('reserved_notional', '0')) > dec(saved['plan']['reserved_notional'])):
                    raise Rejected('行情变化使本单计限名义价值超过已确认额度，请重新预览')
                reviewed_targets = saved['plan'].get('take_profit_prices')
                current_targets = sized.get('take_profit_prices')
                reviewed_overrides = saved['plan'].get('take_profit_overrides')
                current_overrides = sized.get('take_profit_overrides')
                if (reviewed_targets is not None and current_targets is not None
                        and reviewed_overrides is not None and current_overrides is not None
                        and (len(reviewed_targets) != len(current_targets)
                             or len(reviewed_overrides) != len(current_overrides)
                             or any(value is not None and dec(reviewed_targets[index]) != dec(current_targets[index])
                                    for index, value in enumerate(reviewed_overrides)))):
                    raise Rejected('行情变化使止盈目标偏离预览，请重新预览')
                payload = entry_payload(key, request, sized, state['instruments'][request['symbol']], self.policy(state), 'long_short_mode')
                if request['kind'] == 'limit':
                    payload['ordType'] = 'limit'
                resolved_request = dict(request, leverage=sized['leverage'])
                intent = dict(id=key, fingerprint=fingerprint, request=resolved_request,
                    client_request=request, plan=sized, payload=payload,
                    policy=self.policy(state).document(), policy_revision=revision, created=self.clock(),
                    phase='accepted', error=None, entry_day=state['daily']['key'], ownership_version=1,
                    inherited_leverage=self.inherited_leverage(state, request['symbol']),
                    owned_accounting=any(r['symbol']==request['symbol'] and r.get('margin_mode')=='cross'
                        for r in state.get('external_activity',{}).get('current',[])))
                if request['kind']=='limit' or sized.get('add_to'):
                    intent.update(execution_version=2, add_to=sized.get('add_to'))
                state['intents'][key] = intent
                saved['consumed_by'] = key
                state['pending'].append(dict(id=key, **resolved_request, plan=sized, created=self.clock()))
                state['daily']['entries'] += 1
                self.outbox.prepare(key, '/api/v5/trade/order', payload, db)
                lever_id = stable_id(key, 'leverage')
                if intent['inherited_leverage'] is None:
                    self.outbox.prepare(lever_id, '/api/v5/account/set-leverage',
                        dict(instId=request['symbol'], mgnMode='cross', lever=str(sized['leverage'])), db)
                self.event(db, 'live_intent_accepted', dict(id=key, plan=sized, request=request))
            # Committed reservation precedes either external write.
            try:
                if intent['inherited_leverage'] is None:
                    self.outbox.dispatch(lever_id, self.client)
                lever = self.client.get('/api/v5/account/leverage-info', instId=request['symbol'], mgnMode='cross')
                if not lever or any(dec(row['lever']) != dec(sized['leverage']) for row in lever):
                    raise Rejected('交易所杠杆回读不一致，未发送开仓委托')
                with self.transaction() as (_,state):
                    self.quote(state,request['symbol'])
                    if not 0<=self.clock()-state['private_at']<=15 or self.clock()>saved['expires']:
                        raise Rejected('账户核验或确认计划已过期，未发送开仓委托')
                self.outbox.dispatch(key, self.client)
            except ExchangeRejected as exc:
                self._intent_error(key, str(exc))
            except (ExchangeUncertain, Rejected) as exc:
                self._intent_error(key, str(exc))
            self.reconcile()
            with self.read_transaction() as (db, state):
                return self.receipt(state['intents'][key], state, db)

    def receipt(self, intent, state, db):
        """Project execution and protection separately from one ledger snapshot."""
        result = dict(id=intent['id'], status=intent['phase'], mode='okx_live',
                      plan=intent['plan'], message=intent.get('error'))
        if intent['request'].get('client_surface') != 'desktop':
            return result
        if intent['phase'] in ('closed', 'rejected', 'cancelled'):
            return result
        observed = intent.get('observed_fill') or {}
        # A merge can fail after a fill was observed but before the new stop
        # was confirmed. The previous phase can still be "pending" then.
        merging_fill = dec(observed.get('accFillSz') or '0') > dec(intent.get('applied_size') or '0')
        if intent.get('partial_cancelled'):
            result.update(status='partial_cancelled', partial_cancelled=True,
                          filled_notional=intent.get('filled_notional'))
        elif merging_fill:
            result['status'] = 'filled' if observed.get('state') == 'filled' else 'partially_filled'
        elif intent['phase'] not in ('filled', 'partially_filled'):
            return result
        root = intent.get('add_to') or intent['id']
        position = next((p for p in state['positions'] if p['id'] == root), None)
        # Emergency exits can be keyed by either the position or a merge generation.
        ids = {stable_id(root, 'missing-protection-close')}
        ids.update(k for k, owner in state.get('owned_exit_commands', {}).items() if owner == root)
        for command in ids:
            row = db.execute("SELECT phase FROM exchange_commands WHERE id=? AND endpoint='/api/v5/trade/order'",
                             (command,)).fetchone()
            if row and row[0] == 'acknowledged':
                result.update(protection='emergency-submitted',
                              message='已提交紧急减仓，成交尚未核实。请立即到 OKX 核对持仓和止损。')
                return result
        if (not merging_fill and intent.get('partial_cancel_sync') != 'pending'
                and position and position.get('protection') == 'exchange-verified'
                and not position.get('protection_edit_pending') and not position.get('take_profit_error')
                and not intent.get('merging') and not state.get('private_error')
                and state.get('account_synced') and 0 <= self.clock() - state['private_at'] <= 15):
            result['protection'] = 'exchange-verified'
        else:
            result.update(protection='awaiting-exchange',
                          message='成交已确认，保护单尚未核实。请立即到 OKX 核对持仓和止损。')
        return result

    def _intent_error(self, identity, error):
        with self.transaction() as (_, state):
            state['intents'][identity]['error'] = error

    def update_market(self, instruments, quotes):
        # No simulated fills, balance changes or R-stage execution here.
        with self.transaction() as (_, state):
            # Retain metadata for managed exits, but never open a delisted contract.
            owned = {p['symbol'] for p in state['positions']} | {p['symbol'] for p in state['pending']}
            retained = {k:dict(v, tradable=False) for k,v in state['instruments'].items() if k in owned and k not in instruments}
            state['instruments'] = dict(retained, **instruments)
            accepted = 0
            for symbol, quote in quotes.items():
                if symbol not in instruments or not 0 <= self.clock()-float(quote['time']) <= 15:
                    continue
                if not all(positive(quote[k]) > 0 for k in ('last','bid','ask')) or dec(quote['bid']) > dec(quote['ask']):
                    continue
                if quote['time'] < state['quotes'].get(symbol, {}).get('time',0):
                    continue
                state['instruments'][symbol] = instruments[symbol]
                state['quotes'][symbol] = quote
                accepted += 1
            state['heartbeat'] = self.clock()
            state['quote_error'] = None if accepted else '未收到新鲜有效行情'

    ALGO_KINDS = ('conditional','oco','trigger','move_order_stop')

    def _read_many(self, reads):
        """Issue independent GETs concurrently; return each result or its error.

        Each sequential round trip through the local proxy costs ~0.4-1.2s, so
        eight serial account reads dominated every reconcile. Only reads run
        here; callers still validate results in the original order.
        """
        if self.readers is None:
            self.readers = ThreadPoolExecutor(max_workers=8, thread_name_prefix='discipline-okx-read')
        def read(item):
            try:
                return self.client.get(item[0], **item[1])
            except Exception as exc:  # Re-raised by the caller in request order.
                return _Failed(exc)
        return list(self.readers.map(read, reads))

    @staticmethod
    def _value(result):
        if isinstance(result, _Failed):
            raise result.error
        return result

    def _pending_pages(self, path, rows, field, **params):
        """An external order count is not a policy gate; read the full list."""
        result, page, cursors = list(rows), rows, set()
        while len(page) == 100:
            cursor = page[-1][field]
            if cursor in cursors:
                raise Rejected('交易所委托分页未推进，等待核对')
            cursors.add(cursor)
            page = self.client.get(path, after=cursor, limit='100', **params)
            result.extend(page)
        return list({row[field]:row for row in result}.values()) if cursors else result

    def _fetch(self):
        reads = [('/api/v5/account/config', {}), ('/api/v5/account/balance', dict(ccy='USDT')),
                 ('/api/v5/account/positions', {}), ('/api/v5/trade/orders-pending', {})]
        reads += [('/api/v5/trade/orders-algo-pending', dict(ordType=kind)) for kind in self.ALGO_KINDS]
        config, balance, positions, orders, *algo_rows = self._read_many(reads)
        config = self._value(config)[0]
        if config.get('acctLv') != '2' or config.get('posMode') != 'long_short_mode':
            raise Rejected('此版本实盘只支持合约账户与双向持仓模式；不会自动改账户设置')
        permissions = set(config.get('perm','').split(','))
        if 'trade' not in permissions or 'withdraw' in permissions:
            raise Rejected('API 必须具有读取和交易权限，且不能具有提币权限')
        balance = self._value(balance)[0]
        details = balance['details']
        if not isinstance(details, list):
            raise Rejected('OKX 账户余额响应格式异常')
        usdt = next((row for row in details if row['ccy']=='USDT'), None)
        # OKX GET balance omits currencies whose cashBal and eq are both zero.
        # A valid empty balance is a fresh observation, not a connection error.
        # Nonpositive equity is blocked by entry_guard, while reads/protection
        # continue. Missing/malformed responses still fail above or on parsing.
        if usdt is None:
            usdt = dict(ccy='USDT', eq='0', cashBal='0', availEq='0')
        positions = self._value(positions)
        orders = self._pending_pages('/api/v5/trade/orders-pending',self._value(orders),'ordId')
        algos = []
        for kind,rows in zip(self.ALGO_KINDS,algo_rows):
            algos.extend(self._pending_pages('/api/v5/trade/orders-algo-pending',self._value(rows),'algoId',ordType=kind))
        return config, usdt, positions, orders, algos

    def _refetch_positions_and_algos(self):
        reads = [('/api/v5/account/positions', {})]
        reads += [('/api/v5/trade/orders-algo-pending', dict(ordType=kind)) for kind in self.ALGO_KINDS]
        positions, *algo_rows = self._read_many(reads)
        positions = self._value(positions)
        algos = []
        for kind,rows in zip(self.ALGO_KINDS,algo_rows):
            algos.extend(self._pending_pages('/api/v5/trade/orders-algo-pending',self._value(rows),'algoId',ordType=kind))
        return positions, algos

    def _refetch_entry_exposure(self):
        reads = [('/api/v5/account/balance', dict(ccy='USDT')),
                 ('/api/v5/account/positions', {}), ('/api/v5/trade/orders-pending', {})]
        reads += [('/api/v5/trade/orders-algo-pending', dict(ordType=kind)) for kind in self.ALGO_KINDS]
        balance, positions, orders, *algo_rows = self._read_many(reads)
        balance = self._value(balance)[0]
        details = balance.get('details')
        if not isinstance(details, list):
            raise Rejected('OKX 账户余额响应格式异常')
        usdt = next((row for row in details if row.get('ccy') == 'USDT'),
                    dict(ccy='USDT', eq='0', cashBal='0', availEq='0'))
        positions = self._value(positions)
        orders = self._pending_pages('/api/v5/trade/orders-pending', self._value(orders), 'ordId')
        algos = []
        for kind, rows in zip(self.ALGO_KINDS, algo_rows):
            algos.extend(self._pending_pages('/api/v5/trade/orders-algo-pending', self._value(rows),
                                             'algoId', ordType=kind))
        return usdt, positions, orders, algos

    def reconcile(self, *, amend_exposure=None):
        with self.lock:
            with self.transaction() as (_,state):
                state['account_synced']=False
            try:
                config, usdt, raw_positions, raw_orders, algos = self._fetch()
                if amend_exposure is not None:
                    amend_exposure['tier_orders'] = raw_orders
                errors = self._resolve_commands()
                self._recover_protection_updates()
                self._shared_leverage(raw_positions, raw_orders, algos)
                reference = hashlib.sha256(config['uid'].encode()).hexdigest()[:16]
                with self.transaction() as (_, state):
                    if state['account_reference'] not in (None, reference):
                        raise Rejected('账户身份变化，禁止沿用原账户风控记录')
                    state['account_reference'] = reference
                    state['account_equity'] = str(dec(usdt['eq']))
                    state['cash'] = str(dec(usdt['cashBal']))
                    state['available'] = str(max(Decimal(0), dec(usdt['availEq'])))
                    state['private_at'] = self.clock()
                    state['private_error'] = None
                    intents = copy.deepcopy(state['intents'])
                    self.day(state)
                failed_roots=set()
                # Read cumulative fills before reconciling their aggregate position.
                for intent in intents.values():
                    if intent.get('execution_version') == 2 and intent['phase'] not in ('cancelled','rejected','closed'):
                        try:
                            self._managed_order(intent)
                        except (Rejected, ExchangeUncertain) as exc:
                            errors.append(str(exc))
                            failed_roots.add(intent.get('add_to') or intent['id'])
                            with self.read_transaction() as (_,state):
                                merging=copy.deepcopy(state['intents'][intent['id']].get('merging'))
                                instrument=state['instruments'][intent['request']['symbol']]
                            if merging and self.clock()-merging['created']>20:
                                # If the replacement stop is still unverified, stop
                                # further fills and close only the owned aggregate.
                                try:
                                    stop=self._algo(merging['specs'][0]['attachAlgoClOrdId'],[])
                                    covered=stop.get('state')=='live' and dec(stop.get('sz','0'))>=dec(merging['specs'][0]['sz'])
                                except (Rejected,ExchangeUncertain):
                                    covered=False
                                if not covered:
                                    try:
                                        self._cancel_entry(intent, reason='protection_unverified')
                                        self._emergency_close(dict(merging['position'],id=merging['generation'],ownership_root=intent.get('add_to') or intent['id']),instrument)
                                    except (Rejected,ExchangeUncertain):
                                        pass  # Durable requests are reconciled next pass.
                with self.transaction() as (db, state):
                    for intent in state['intents'].values():
                        if intent['phase'] in ('cancelled','rejected') and not dec(intent.get('applied_size','0')):
                            self.refund_entry(db,state,intent)
                    intents=copy.deepcopy(state['intents'])
                if any(x.get('execution_version') == 2 and x['phase'] not in ('closed','cancelled','rejected') for x in intents.values()):
                    raw_positions, algos = self._refetch_positions_and_algos()
                for intent in intents.values():
                    if intent.get('add_to') or intent['id'] in failed_roots or intent['phase'] in ('cancelled','rejected','closed'):
                        continue
                    try:
                        if intent.get('aggregate'):
                            self._aggregate_position(intent,raw_positions,algos)
                        elif not intent.get('execution_version'):
                            self._reconcile_intent(intent,raw_positions,algos)
                    except (Rejected, ExchangeUncertain) as exc:
                        errors.append(str(exc))
                        failed_roots.add(intent['id'])
                if failed_roots:
                    with self.transaction() as (_,state):
                        for pos in state['positions']:
                            if pos['id'] in failed_roots:
                                pos['protection']='awaiting-exchange'
                with self.read_transaction() as (_, state):
                    active_intents = any(intent.get('phase') not in ('closed', 'cancelled', 'rejected')
                                         for intent in state.get('intents', {}).values())
                    managed_open = bool(state.get('positions') or state.get('pending'))
                account_open = (any(dec(row.get('pos') or '0') != 0 for row in raw_positions)
                                or bool(raw_orders or algos))
                # Re-read after fill reconciliation when exposure or an
                # unresolved command exists. An empty account keeps the
                # original single snapshot per reconcile cycle.
                if managed_open or active_intents or account_open:
                    usdt, raw_positions, raw_orders, algos = self._refetch_entry_exposure()
                if amend_exposure is not None:
                    amend_exposure.update(positions=raw_positions, orders=raw_orders, algos=algos)
                with self.transaction() as (db, state):
                    if managed_open or active_intents or account_open:
                        state['account_equity'] = str(dec(usdt['eq']))
                        state['cash'] = str(dec(usdt['cashBal']))
                        state['available'] = str(max(Decimal(0), dec(usdt['availEq'])))
                        state['private_at'] = self.clock()
                        self.day(state)
                    state['desktop_entry_usage'] = self._desktop_usage(
                        state, raw_positions, raw_orders, algos, state['cash'])
                    commands = [(endpoint, json.loads(body)) for endpoint, body in db.execute('SELECT endpoint,payload FROM exchange_commands')]
                    records = observed_records(state, raw_positions, raw_orders, algos, commands)
                    persist_observations(db, state, records, self.clock(), self.event)
                    self.day(state)
                    # Read-only status requests run concurrently with reconciliation.
                    # Publish the account and its protection checks together.
                    state['account_synced'] = True
                    if errors:
                        state['private_error']=errors[0]
                if errors:
                    return False
            except Exception as exc:
                message = str(exc) if isinstance(exc, (Rejected, ExchangeUncertain)) else '交易所回执格式或连接异常，暂停开仓'
                with self.transaction() as (_, state):
                    state['private_error'] = message
                    for pos in state['positions']:
                        pos['protection'] = 'awaiting-exchange'
                return False
            return True

    def _recover_protection_updates(self):
        """Resolve only user protection amendments that have a durable intent.

        An ambiguous amend is never resent by reconciliation. A prepared amend
        means the request died before dispatch, so it is fenced as unsent and
        its requested override is rolled back.
        """
        with self.read_transaction() as (_, state):
            pending = []
            for owner_id, owner in state.get('intents', {}).items():
                for request_id, update in owner.get('protection_updates', {}).items():
                    if update.get('status') == 'pending':
                        position = next((row for row in state['positions'] if row['id'] == owner_id), None)
                        pending.append((owner_id, request_id, copy.deepcopy(update),
                            position.get('direction', 1) if position else 1))
        for position_id, request_id, update, direction in pending:
            resolved = {}
            for field_name, field in update.get('fields', {}).items():
                if field.get('status') != 'pending':
                    continue
                try:
                    command = self.outbox.inspect(field['command_id'])
                except Rejected:
                    resolved[field_name] = ('rejected', None)
                    continue
                if command['phase'] == 'prepared':
                    with self.transaction() as (db, _):
                        db.execute("UPDATE exchange_commands SET phase='rejected',receipt=?,updated=? WHERE id=? AND phase='prepared'",
                            (encoded({'code':'unsent'}), self.clock(), field['command_id']))
                    resolved[field_name] = ('rejected', None)
                    continue
                if command['phase'] == 'rejected':
                    resolved[field_name] = ('rejected', None)
                    continue
                if command['phase'] != 'acknowledged':
                    continue
                try:
                    rows = self.client.get('/api/v5/trade/order-algo', algoClOrdId=field['algo_cl_ord_id'])
                    if len(rows) != 1:
                        continue
                    algo = rows[0]
                    exchange_field = 'slTriggerPx' if field_name == 'stop' else 'tpTriggerPx'
                    satisfied = ((dec(algo.get(exchange_field, '0')) - dec(field['desired'])) * direction >= 0
                        if field_name == 'stop' else
                        dec(algo.get(exchange_field, '0')) == dec(field['desired']))
                    if not satisfied:
                        continue
                    resolved[field_name] = ('verified', algo)
                except (Rejected, ExchangeUncertain):
                    continue
            if resolved:
                with self.transaction() as (db, state):
                    owner = state.get('intents', {}).get(position_id)
                    position = next((row for row in state['positions'] if row['id'] == position_id), None)
                    if not owner or not position:
                        continue
                    live_update = owner.get('protection_updates', {}).get(request_id)
                    if not live_update or live_update.get('status') != 'pending':
                        continue
                    for field_name, (status, algo) in resolved.items():
                        field = live_update['fields'][field_name]
                        field['status'] = status
                        if status == 'verified':
                            if field_name == 'stop':
                                position['stop'] = str(algo['slTriggerPx'])
                            else:
                                index = int(field_name[2:])
                                count = len(Policy.parse(position['policy']).take_profits)
                                prices = list(position.get('take_profit_prices') or [None] * count)
                                if len(prices) != count:
                                    prices = [None] * count
                                prices[index] = str(algo['tpTriggerPx'])
                                position['take_profit_prices'] = prices
                                overrides = list(position.get('take_profit_overrides') or [None] * count)
                                if len(overrides) != count:
                                    overrides = [None] * count
                                overrides[index] = str(field['desired'])
                                position['take_profit_overrides'] = overrides
                            specs = (owner.get('protection_specs') if owner.get('aggregate') else
                                owner.get('owned_active_specs') or owner.get('payload', {}).get('attachAlgoOrds'))
                            if specs:
                                specs = copy.deepcopy(specs)
                                for spec in specs:
                                    if spec.get('attachAlgoClOrdId') == field['algo_cl_ord_id']:
                                        spec['slTriggerPx' if field_name == 'stop' else 'tpTriggerPx'] = str(field['desired'])
                                if owner.get('aggregate'):
                                    owner['protection_specs'] = specs
                                else:
                                    owner['owned_active_specs'] = specs
                        else:
                            field['error'] = 'unsent_or_rejected'
                            if field_name.startswith('tp'):
                                index = int(field_name[2:])
                                count = len(Policy.parse(position['policy']).take_profits)
                                overrides = list(position.get('take_profit_overrides') or [None] * count)
                                if len(overrides) != count:
                                    overrides = [None] * count
                                overrides[index] = field.get('previous_override')
                                position['take_profit_overrides'] = overrides
                    unresolved = any(field.get('status') == 'pending'
                        for field in live_update.get('fields', {}).values())
                    position['protection_edit_pending'] = unresolved
                    if not unresolved:
                        rejected_fields = [name for name, field in live_update.get('fields', {}).items()
                            if field.get('status') == 'rejected']
                        verified_fields = [name for name, field in live_update.get('fields', {}).items()
                            if field.get('status') == 'verified']
                        status = ('partial' if rejected_fields and verified_fields else
                            'rejected' if rejected_fields else 'verified')
                        live_update['status'] = status
                        live_update['result'] = self._protection_result(state, position, status,
                            updated=verified_fields, rejected=rejected_fields)
                        self.event(db, 'protection_change_resolved', dict(id=position_id,
                            request_id=request_id, status=live_update['status']))

    def _resolve_commands(self):
        errors = []
        for record in self.outbox.unresolved():
            path, payload = record['endpoint'], record['payload']
            try:
                if path == '/api/v5/trade/order':
                    rows = self.client.get(path, instId=payload['instId'], clOrdId=payload['clOrdId'])
                    if len(rows) == 1:
                        self.outbox.resolve(record['id'],'acknowledged',[dict(sCode='0',ordId=rows[0]['ordId'])])
                elif path == '/api/v5/trade/order-algo':
                    rows=self.client.get(path,algoClOrdId=payload['algoClOrdId'])
                    if len(rows)==1:
                        self.outbox.resolve(record['id'],'acknowledged',[dict(sCode='0',algoId=rows[0]['algoId'])])
                elif path == '/api/v5/trade/cancel-order':
                    rows=self.client.get('/api/v5/trade/order',**payload)
                    if len(rows)==1 and rows[0]['state'] in ('filled','canceled'):
                        self.outbox.resolve(record['id'],'acknowledged',[dict(sCode='0',ordId=rows[0]['ordId'])])
                elif path == '/api/v5/account/set-leverage':
                    rows = self.client.get('/api/v5/account/leverage-info',instId=payload['instId'],mgnMode='cross')
                    if rows and all(dec(row['lever'])==dec(payload['lever']) for row in rows):
                        self.outbox.resolve(record['id'],'acknowledged',rows)
                elif path == '/api/v5/trade/amend-algos':
                    rows = self.client.get('/api/v5/trade/order-algo',algoId=payload['algoId'])
                    fields = {'newSlTriggerPx':'slTriggerPx','newTpTriggerPx':'tpTriggerPx','newSz':'sz'}
                    satisfied = len(rows)==1 and all(dec(rows[0].get(old,'0'))==dec(payload[new])
                        for new,old in fields.items() if new in payload)
                    if len(rows)==1 and 'newSlTriggerPx' in payload:
                        pending = self._pending_manual_stop(record['id'])
                        if pending:
                            satisfied = (dec(rows[0].get('slTriggerPx','0')) - dec(payload['newSlTriggerPx'])) * pending['direction'] >= 0
                    if satisfied:
                        self.outbox.resolve(record['id'],'acknowledged',[dict(sCode='0',algoId=payload['algoId'])])
                elif path == '/api/v5/trade/cancel-algos':
                    rows = [self.client.get('/api/v5/trade/order-algo',algoId=item['algoId'])[0] for item in payload]
                    if all(row['state'] in ('canceled','effective','order_failed') for row in rows):
                        self.outbox.resolve(record['id'],'acknowledged',[dict(sCode='0',algoId=row['algoId']) for row in rows])
            except ExchangeRejected:
                # Not-found is not proof of no order. Keep the unresolved record.
                continue
            except ExchangeUncertain as error:
                if path != '/api/v5/trade/amend-algos':
                    raise
                # An ambiguous amendment blocks new entries but must not skip the stop check.
                errors.append(str(error))
        return errors

    def _pending_manual_stop(self, command_id):
        with self.read_transaction() as (_, state):
            for owner_id, owner in state.get('intents', {}).items():
                position = next((row for row in state['positions'] if row['id'] == owner_id), None)
                for update in owner.get('protection_updates', {}).values():
                    field = update.get('fields', {}).get('stop', {})
                    if field.get('command_id') == command_id and update.get('status') == 'pending':
                        return dict(direction=position.get('direction', 1) if position else 1,
                            desired=field['desired'])
        return None

    def _reconcile_intent(self, intent, positions, algos):
        key, request = intent['id'], intent['request']
        record = self.outbox.inspect(key)
        if record['phase'] == 'prepared':
            # An unsent entry is not resumed in the background after a crash.
            with self.transaction() as (db, state):
                db.execute("UPDATE exchange_commands SET phase='rejected',receipt=? WHERE id=? AND phase='prepared'",
                           (encoded({'code':'unsent'}),key))
                state['intents'][key]['phase'] = 'rejected'
                self.refund_entry(db,state,state['intents'][key])
                state['pending'] = [x for x in state['pending'] if x['id'] != key]
            return
        if record['phase'] == 'rejected':
            with self.transaction() as (db, state):
                self.refund_entry(db,state,state['intents'][key])
                state['intents'][key]['phase'] = 'rejected'
                self.refund_entry(db,state,state['intents'][key])
                state['pending'] = [x for x in state['pending'] if x['id'] != key]
            return
        rows = self.client.get('/api/v5/trade/order', instId=request['symbol'], clOrdId=intent['payload']['clOrdId'])
        if len(rows) != 1:
            raise Rejected('等待原订单编号的完整交易所回执')
        order = rows[0]
        if any(order.get(field)!=intent['payload'][field] for field in ('instId','clOrdId','side','posSide')):
            raise Rejected('交易所订单回执与原始意图不匹配')
        if record['phase'] == 'attempted':
            self.outbox.resolve(key, 'acknowledged', [dict(ordId=order['ordId'], sCode='0')])
        filled = dec(order['accFillSz'])
        if order['state'] == 'canceled' and filled == 0:
            with self.transaction() as (db, state):
                self.refund_entry(db,state,state['intents'][key])
                state['intents'][key]['phase'] = 'cancelled'
                state['intents'][key]['error'] = '未能全部成交，交易所已取消；本次不消耗开仓次数'
                state['pending'] = [x for x in state['pending'] if x['id'] != key]
            return
        if order['state'] != 'filled' or filled != dec(intent['payload']['sz']):
            raise Rejected('全量成交回执尚未确认，暂停开仓')
        if order['feeCcy'] != 'USDT':
            raise Rejected('成交费用币种不匹配，暂停开仓')
        with self.read_transaction() as (_, state):
            instrument = state['instruments'][request['symbol']]
        raw = self._owned_view(intent, positions, instrument)
        with self.transaction() as (db, state):
            pos = next((x for x in state['positions'] if x['id']==key), None)
            if pos is None:
                instrument = state['instruments'][request['symbol']]
                quantity = filled * dec(instrument['contract_value'])
                policy = Policy.parse(intent['policy'])
                pos = dict(id=key, symbol=request['symbol'], side=request['side'], direction=1 if request['side']=='long' else -1,
                    quantity=str(quantity), remaining=str(quantity), entry=order['avgPx'], original_stop=intent['plan']['stop'],
                    stop=intent['plan']['stop'], risk=intent['plan']['risk'], margin=intent['plan']['margin'], leverage=request['leverage'],
                    margin_mode='cross', entry_fee=str(-dec(order['fee'])), pnl=order['fee'], breakeven=False, stages=[],
                    opened=int(order['cTime'])/1000, policy=intent['policy'], policy_revision=intent['policy_revision'],
                    protection='awaiting-exchange', ord_id=order['ordId'], pos_id=raw['posId'] if raw else None,
                    take_profit_overrides=[None] * len(policy.take_profits),
                    take_profit_prices=None, take_profit_frozen=[False] * len(policy.take_profits))
                state['positions'].append(pos)
                self.event(db,'live_fill',dict(id=key,entry_fee=pos['entry_fee']))
            state['pending'] = [x for x in state['pending'] if x['id'] != key]
            state['intents'][key]['phase'] = 'filled'
            pos = copy.deepcopy(pos)
        if raw is None:
            self._settle(intent, pos, algos)
            return
        with self.transaction() as (_, state):
            instrument = state['instruments'][pos['symbol']]
            target = next(x for x in state['positions'] if x['id']==key)
            remaining = dec(raw['pos']) * dec(instrument['contract_value'])
            if remaining > dec(pos['quantity']) or raw.get('mgnMode') != 'cross' or dec(raw['avgPx']) != dec(pos['entry']):
                raise Rejected('检测到 App 外加仓或保证金模式变化，暂停开仓')
            target['remaining'] = str(remaining)
            target['pos_id'] = raw['posId']
            target['pnl'] = str(dec(raw['realizedPnl']))
            pos = copy.deepcopy(target)
        policy=Policy.parse(pos['policy'])
        actual_risk=dec(pos['quantity'])*((dec(pos['entry'])-dec(pos['original_stop']))*pos['direction']+
            dec(pos['entry'])*(dec(policy.fee_rate)+dec(policy.slippage_rate)))+dec(pos['entry_fee'])
        invalid_risk=((dec(pos['entry'])-dec(pos['original_stop']))*pos['direction']<=0 or actual_risk>dec(intent['plan']['budget']))
        liquidation=dec(raw.get('liqPx') or '0')
        invalid_liquidation=liquidation>0 and (dec(pos['stop'])-liquidation)*pos['direction']<=0
        if invalid_risk or invalid_liquidation:
            self._emergency_close(pos,instrument)
            raise Rejected('实际成交风险或强平距离不符合计划，已提交减仓保护')
        # Let _protect validate the current stop first, then resolve and
        # confirm TP targets. A repeated reconcile inherits persisted user
        # overrides and active prices instead of replaying the entry ticket.
        if pos.get('take_profit_prices') is None:
            requested_overrides = request.get('take_profits')
            pos['take_profit_overrides'] = ([None] * len(policy.take_profits)
                if requested_overrides is None else requested_overrides)
        if intent.get('owned_active_specs'):
            intent=copy.deepcopy(intent)
            intent['payload']['attachAlgoOrds']=intent['owned_active_specs']
        self._protect(intent, pos, algos, instrument)

    def _algo(self, identity, current):
        found = next((x for x in current if x.get('algoClOrdId') == identity), None)
        if found:
            return found
        rows = self.client.get('/api/v5/trade/order-algo', algoClOrdId=identity)
        if len(rows) != 1:
            raise Rejected('交易所保护单尚未确认')
        return rows[0]

    def _amend(self, identity, algo, fields):
        body = dict(instId=algo['instId'], algoId=algo['algoId'], reqId=stable_id(identity,'amend'), cxlOnFail=False, **fields)
        self.outbox.prepare(identity,'/api/v5/trade/amend-algos',body)
        record = self.outbox.inspect(identity)
        if record['phase'] == 'attempted':
            row = self._algo(algo['algoClOrdId'], [])
            mapping = {'newSlTriggerPx':'slTriggerPx','newTpTriggerPx':'tpTriggerPx','newSz':'sz'}
            if all(dec(row.get(mapping[k], '0')) == dec(v) for k,v in fields.items() if k in mapping):
                self.outbox.resolve(identity,'acknowledged',[{'sCode':'0','algoId':row['algoId']}])
            else:
                raise ExchangeUncertain('保护单修改结果尚未确认')
        else:
            self.outbox.dispatch(identity,self.client)
        # Ack means accepted, not that the exchange has applied it.
        verified = self._algo(algo['algoClOrdId'], [])
        for key, value in fields.items():
            field = {'newSlTriggerPx':'slTriggerPx','newTpTriggerPx':'tpTriggerPx','newSz':'sz'}.get(key)
            if field and dec(verified.get(field,'0')) != dec(value):
                raise Rejected('保护单修改等待交易所回读确认')
        return verified

    def _preflight_protection_stop(self, intent, pos, algos, instrument):
        """Confirm the loss-limiting stop before resolving any TP prices."""
        specs = intent.get('protection_specs') if intent.get('aggregate') else intent.get('payload', {}).get('attachAlgoOrds')
        if not specs:
            raise Rejected('交易所止损保护标识无法核对')
        try:
            stop = self._algo(specs[0]['attachAlgoClOrdId'], algos)
        except (Rejected, ExchangeUncertain) as error:
            pending = self._protection_update_pending(intent, 'stop')
            confirmed_missing = isinstance(error, ExchangeRejected) and error.code == '51603'
            if self.clock() - pos['opened'] > 20 and (not pending or confirmed_missing):
                self._emergency_close(pos, instrument)
            raise
        expected_side = 'sell' if pos['side'] == 'long' else 'buy'
        if (stop.get('instId') != pos['symbol'] or stop.get('posSide') != pos['side']
                or stop.get('side') != expected_side):
            raise Rejected('交易所止损保护与持仓方向不匹配')
        if stop.get('state') != 'live' or stop.get('slOrdPx') != '-1' or stop.get('slTriggerPxType') != 'last':
            if self.clock() - pos['opened'] > 20:
                self._emergency_close(pos, instrument)
            raise Rejected('交易所止损保护待核对，请查看 OKX 持仓')
        if intent.get('owned_accounting') and stop.get('closeFraction'):
            raise Rejected('App 共用仓位止损必须使用明确自有数量')
        required = dec(pos['remaining']) / dec(instrument['contract_value'])
        if dec(stop.get('sz') or '0') < required and stop.get('closeFraction') != '1':
            self._emergency_close(pos, instrument)
            raise Rejected('止损保护数量不足，已提交减仓保护')
        if (dec(stop['slTriggerPx']) - dec(pos['stop'])) * pos['direction'] < 0:
            raise Rejected('交易所止损被放宽，暂停开仓')
        return stop

    def _protect(self, intent, pos, algos, instrument):
        policy = Policy.parse(pos['policy'])
        specs = (intent.get('protection_specs') if intent.get('aggregate') else
            intent.get('owned_active_specs') or intent.get('payload', {}).get('attachAlgoOrds'))
        if not specs or len(specs) != len(policy.take_profits) + 1:
            raise Rejected('交易所保护单标识与当前规则不匹配')
        stop = self._preflight_protection_stop(intent, pos, algos, instrument)
        rows = [stop]
        for index, spec in enumerate(specs[1:], start=1):
            if spec.get('disabled'):
                rows.append(None)
                continue
            try:
                rows.append(self._algo(spec['attachAlgoClOrdId'], algos))
            except (Rejected, ExchangeUncertain) as error:
                # TP readback trouble must not hide a verified SL or trigger
                # an emergency market close. Keep the old live TP in place.
                with self.transaction() as (_, state):
                    target = next((row for row in state['positions'] if row['id'] == pos['id']), None)
                    if target is not None:
                        target['take_profit_error'] = str(error)
                raise Rejected('交易所止盈回读失败；交易所止损有效，未提交平仓') from None

        expected_side = 'sell' if pos['side']=='long' else 'buy'
        if any(x.get('instId') != pos['symbol'] or x.get('posSide') != pos['side'] or x.get('side') != expected_side for x in rows if x):
            raise Rejected('保护单与持仓方向不匹配，暂停开仓')
        try:
            overrides = normalize_take_profit_overrides(pos.get('take_profit_overrides'), policy,
                pos['entry'], pos['side'], instrument['tick'])
            stored = pos.get('take_profit_prices')
            if not isinstance(stored, list) or len(stored) != len(policy.take_profits) or not all(stored):
                stored = None
            reviewed = stored or [spec.get('tpTriggerPx') for spec in specs[1:]]
            if not isinstance(reviewed, list) or len(reviewed) != len(policy.take_profits) or not all(reviewed):
                reviewed = intent.get('plan', {}).get('take_profit_prices')
            resolved_targets, frozen = resolve_take_profit_targets(pos['entry'], pos['quantity'],
                pos['risk'], pos['entry_fee'], policy, pos['side'], instrument['tick'],
                overrides, reviewed)
            targets = ([overrides[index] if overrides[index] is not None else stored[index]
                for index in range(len(policy.take_profits))] if stored is not None else resolved_targets)
            automatic = protective_prices(pos['entry'],pos['quantity'],pos['risk'],pos['entry_fee'],
                policy,pos['side'],instrument['tick'],resolved_targets=targets)
            direction = 1 if pos['side'] == 'long' else -1
            tick = dec(instrument['tick'])
            targets = [str(positive(target, '止盈价格')) for target in targets]
            strict = any(value is not None for value in overrides)
            if (any(not price_on_step(target, tick, '止盈价格') for target in targets)
                    or any(dec(target) <= dec(pos['entry']) if direction == 1 else dec(target) >= dec(pos['entry'])
                        for target in targets)
                    or any((dec(current) - dec(previous)) * direction < 0
                        or (strict and dec(current) == dec(previous))
                        for previous, current in zip(targets, targets[1:]))):
                raise Rejected('已确认止盈价格与当前成交仓位不匹配')
            prices = dict(breakeven=automatic['breakeven'], targets=targets)
        except Rejected as error:
            with self.transaction() as (_, state):
                target = next((row for row in state['positions'] if row['id'] == pos['id']), None)
                if target is not None:
                    target['take_profit_error'] = str(error)
            raise Rejected('止盈价格与当前成交仓位不匹配；交易所止损有效，未提交平仓') from None

        if intent.get('owned_accounting'):
            remaining_contracts = dec(pos['remaining'])/dec(instrument['contract_value'])
            if dec(stop.get('sz') or '0') > remaining_contracts:
                stop = self._amend(stable_id(stop['algoClOrdId'], 'size-'+str(remaining_contracts.normalize())), stop,
                                   dict(newSz=str(remaining_contracts)))
            # Outstanding TP sizes may never exceed the owned remaining lot.
            room = remaining_contracts
            for index, algo in enumerate(rows[1:]):
                if algo is None or algo['state'] != 'live':
                    continue
                amount = min(room, dec(algo['sz']))
                if amount <= 0:
                    identity = stable_id(algo['algoClOrdId'], 'empty-owned-tp')
                    self.outbox.prepare(identity,'/api/v5/trade/cancel-algos',[dict(instId=pos['symbol'],algoId=algo['algoId'])])
                    self.outbox.dispatch(identity,self.client)
                    rows[index+1] = None
                    specs[index+1]['disabled'] = True
                elif amount != dec(algo['sz']):
                    rows[index+1] = self._amend(stable_id(algo['algoClOrdId'],'size-'+str(amount.normalize())),algo,dict(newSz=str(amount)))
                specs[index+1]['sz'] = str(amount)
                room -= amount
            with self.transaction() as (_, state):
                owner = state['intents'][pos['id']]
                if owner.get('aggregate'):
                    owner['protection_specs'] = copy.deepcopy(specs)
                else:
                    # Keep immutable entry payload for replay; active specs are separate.
                    owner['owned_active_specs'] = copy.deepcopy(specs)
        current_stop = dec(stop['slTriggerPx'])
        stages = []
        actual_targets = []
        for index, algo in enumerate(rows[1:]):
            spec = specs[index+1]
            if algo is None:
                stages.append(index)
                previous = (pos.get('take_profit_prices') or [None] * len(policy.take_profits))[index]
                actual_targets.append(previous or spec.get('tpTriggerPx'))
                continue
            if algo['state'] == 'effective':
                # Triggering alone is not a fill. Confirm the corresponding order.
                order_ids = algo.get('ordIdList') or ([algo['ordId']] if algo.get('ordId') else [])
                if not order_ids:
                    raise Rejected('止盈已触发，等待实际成交核对')
                filled = sum((dec(self.client.get('/api/v5/trade/order',instId=pos['symbol'],ordId=oid)[0]['accFillSz']) for oid in order_ids),Decimal(0))
                if filled < dec(specs[index+1]['sz']):
                    raise Rejected('止盈尚未全部成交，暂停开仓')
                stages.append(index)
            elif algo['state'] == 'live':
                if algo.get('tpOrdPx') != '-1' or dec(algo['sz']) != dec(specs[index+1]['sz']):
                    raise Rejected('分批止盈数量或委托类型不匹配')
                expected = prices['targets'][index]
                if dec(algo['tpTriggerPx']) != dec(expected):
                    if overrides[index] is not None:
                        if not self._protection_update_pending(intent, f'tp{index}'):
                            raise Rejected('自选止盈保护与交易所回执不一致，暂停修改')
                    else:
                        algo = self._amend(stable_id(intent.get('protection_generation',pos['id']),f'target-{index}'),algo,
                            dict(newTpTriggerPx=expected,newTpOrdPx='-1'))
            else:
                raise Rejected('分批止盈保护待核对，请查看 OKX 持仓')
            actual_targets.append(str(algo['tpTriggerPx']))
        with self.transaction() as (_, state):
            quote = self.quote(state, pos['symbol'])
        mark, quantity = dec(quote['last']), dec(pos['quantity'])
        net = (mark-dec(pos['entry']))*quantity*pos['direction']-dec(pos['entry_fee'])-mark*quantity*dec(policy.fee_rate)
        current_r = net/dec(pos['risk'])
        if not pos['breakeven'] and current_r >= dec(policy.breakeven_r):
            target = dec(prices['breakeven'])
            if (mark-target)*pos['direction'] <= 0:
                raise Rejected('保本价已被行情穿过，请查看 OKX 持仓')
            if (target-current_stop)*pos['direction'] > 0:
                stop = self._amend(stable_id(intent.get('protection_generation',pos['id']),'breakeven'),stop,dict(newSlTriggerPx=str(target),newSlOrdPx='-1'))
                current_stop = dec(stop['slTriggerPx'])
        with self.transaction() as (_, state):
            target = next(x for x in state['positions'] if x['id']==pos['id'])
            owner = state['intents'][pos['id']]
            pending = any(change.get('status') == 'pending'
                for change in owner.get('protection_updates', {}).values())
            target.update(stop=str(current_stop), current_r=str(current_r), stages=stages,
                breakeven=(current_stop-dec(prices['breakeven']))*pos['direction']>=0,
                protection='exchange-verified', take_profit_overrides=overrides,
                take_profit_prices=actual_targets, take_profit_frozen=frozen,
                protection_edit_pending=pending, take_profit_error=None)

    @staticmethod
    def _protection_update_pending(intent, field):
        return any(update.get('status') == 'pending'
            and update.get('fields', {}).get(field, {}).get('status') == 'pending'
            for update in intent.get('protection_updates', {}).values())

    def _emergency_close(self,pos,instrument):
        identity=stable_id(pos['id'],'missing-protection-close')
        try:
            self.outbox.inspect(identity)
        except Rejected:
            with self.transaction() as (_,state):
                state.setdefault('owned_exit_commands',{})[identity]=pos.get('ownership_root',pos['id'])
            self.outbox.prepare(identity,'/api/v5/trade/order',dict(instId=pos['symbol'],tdMode='cross',
                posSide=pos['side'],side='sell' if pos['side']=='long' else 'buy',ordType='market',
                sz=str(dec(pos['remaining'])/dec(instrument['contract_value'])),clOrdId=stable_id(identity,'close')))
        self.outbox.dispatch(identity,self.client)

    def _settle(self, intent, pos, algos):
        if intent.get('owned_accounting'):
            history = self._owned_history(intent)
        else:
            rows = self.client.get('/api/v5/account/positions-history', instType='SWAP', instId=pos['symbol'], limit='100')
            matching = [row for row in rows if row.get('posSide')==pos['side'] and int(row['uTime'])/1000>=intent['created']
                and (not pos.get('pos_id') or row['posId']==pos['pos_id']) and row.get('type') in ('2','3','6')
                and dec(row.get('closeTotalPos','0'))==dec(intent['payload']['sz'])]
            if len(matching) != 1:
                # A historical exchange lifecycle may also contain external
                # trades. Recover exact App fills instead of matching its total.
                with self.read_transaction() as (_,state):
                    instrument = state['instruments'][pos['symbol']]
                intent['owned_accounting'] = True
                self._owned_view(intent, [], instrument)
                history = self._owned_history(intent)
            else:
                history = matching[0]
        # Never allow an old owned exit to affect a subsequent position.
        for attached in intent['payload']['attachAlgoOrds']:
            algo = next((row for row in algos if row.get('algoClOrdId')==attached['attachAlgoClOrdId']),None)
            if algo:
                identity = stable_id(pos['id'], 'cleanup-'+algo['algoClOrdId'])
                self.outbox.prepare(identity,'/api/v5/trade/cancel-algos',[dict(instId=pos['symbol'],algoId=algo['algoId'])])
                self.outbox.dispatch(identity,self.client)
                raise Rejected('已平仓，正在核对剩余保护单撤销结果')
        pnl = dec(history['realizedPnl'])
        with self.transaction() as (db,state):
            actual = next(x for x in state['positions'] if x['id']==pos['id'])
            actual.update(remaining='0', pnl=str(pnl), closed=int(history['uTime'])/1000, close_reason='exchange', protection='closed', total_fee=str(-dec(history['fee'])))
            state['closed'].append(copy.deepcopy(actual))
            state['positions'].remove(actual)
            state['intents'][pos['id']]['phase']='closed'
            for child in state['intents'].values():
                if child.get('add_to')==pos['id']:
                    child['phase']='closed'
            self.settle_discipline(state, pnl, actual['closed'])
            self.event(db,'live_closed',dict(id=pos['id'],pnl=str(pnl),fee=str(-dec(history['fee']))))
            self.day(state)

    def close(self, key, identity, fraction='1'):
        fraction = close_fraction(fraction)
        with self.lock:
            with self.read_transaction() as (_, state):
                if key in state.get('close_abandoned', []):
                    raise Rejected('这笔未送达的平仓请求已结束，请重新选择平仓比例')
            self.reconcile()
            try:
                prior=self.outbox.inspect(key)
            except Rejected:
                prior=None
            if prior:
                if prior['endpoint']!='/api/v5/trade/order' or prior['payload'].get('clOrdId')!=stable_id(key,'close'):
                    raise Rejected('请求编号已用于其他交易指令')
                with self.transaction() as (_,state):
                    if state.get('close_commands',{}).get(key)!=identity:
                        raise Rejected('同一平仓编号不能用于不同持仓')
                    if dec(state.get('close_fractions',{}).get(key,'1')) != fraction:
                        raise Rejected('同一平仓编号不能修改平仓比例')
                self.outbox.dispatch(key,self.client)
                return dict(id=identity,status='close_submitted',mode=self.mode)
            # A second tap must not create another market close while the first
            # close's outcome remains unknown, even with a new mobile request ID.
            with self.transaction() as (_, state):
                closing = [command for command,position in state.get('close_commands',{}).items() if position==identity]
            for command in closing:
                prior_close = self.outbox.inspect(command)
                if prior_close['phase'] == 'rejected':
                    continue
                rows = self.client.get('/api/v5/trade/order', instId=prior_close['payload']['instId'],clOrdId=prior_close['payload']['clOrdId'])
                if len(rows)!=1 or rows[0].get('state') not in ('filled','canceled'):
                    raise Rejected('上一笔平仓尚未完成，请等待交易所核对')
            with self.transaction() as (db, state):
                pos = next((x for x in state['positions'] if x['id']==identity),None)
                if not pos:
                    raise Rejected('持仓不存在或已平仓')
                if not state.get('account_synced') or not 0 <= self.clock()-state.get('private_at',0) <= 15:
                    raise Rejected('账户状态已过期，不能核定平仓数量')
                if state['intents'][identity].get('owned_accounting') and state.get('private_error'):
                    raise Rejected('App 自有数量尚未完成核对，不能提交平仓')
                instrument=state['instruments'][pos['symbol']]
                quantity=close_quantity(pos['remaining'],instrument,fraction)
                size=quantity/dec(instrument['contract_value'])
                payload=dict(instId=pos['symbol'],tdMode='cross',posSide=pos['side'],side='sell' if pos['side']=='long' else 'buy',
                    ordType='market',sz=str(size),clOrdId=stable_id(key,'close'))
                state.setdefault('close_commands',{})[key]=identity
                state.setdefault('close_fractions',{})[key]=str(fraction)
                self.outbox.prepare(key,'/api/v5/trade/order',payload,db)
            # Long/short mode opposite side+posSide is a close-only operation.
            self.outbox.dispatch(key,self.client)
            self.reconcile()
            return dict(id=identity,status='close_submitted',mode=self.mode)

    def close_status(self, key):
        """Read the original close receipt; never reconcile or dispatch on GET."""
        with self.read_transaction() as (_, state):
            position = state.get('close_commands', {}).get(key)
            abandoned = key in state.get('close_abandoned', [])
        if not position:
            return dict(id=key, status='not_received' if abandoned else 'not_found')
        command = self.outbox.inspect(key)
        result = dict(id=key, position_id=position, status='checking')
        if command['phase'] == 'rejected':
            return dict(result, status='rejected')
        if command['phase'] == 'prepared':
            return dict(result, status='ready')
        payload = command['payload']
        try:
            rows = self.client.get('/api/v5/trade/order', instId=payload['instId'], clOrdId=payload['clOrdId'])
        except (ExchangeRejected, ExchangeUncertain):
            return result
        if len(rows) == 1:
            phase = rows[0].get('state')
            if phase in ('filled', 'canceled'):
                return dict(result, status='filled' if phase == 'filled' else 'cancelled',
                            partially_filled=dec(rows[0].get('accFillSz') or '0') > 0)
        return result

    def abandon_unreceived_close(self, key):
        """Fence a missing mobile request while holding the same close lock.

        A delayed POST either owns a durable outbox or is rejected by this
        tombstone. No accepted exchange instruction is cancelled here.
        """
        with self.lock:
            with self.transaction() as (_, state):
                if key not in state.get('close_commands', {}):
                    abandoned = state.setdefault('close_abandoned', [])
                    if key not in abandoned:
                        abandoned.append(key)
        return self.close_status(key)

    @classmethod
    def protection_revision(cls, state, pos):
        """Return an opaque version for one fully verified, owned position."""
        if (pos.get('protection') != 'exchange-verified'
                or pos.get('protection_edit_pending') or pos.get('take_profit_error')):
            return None
        owner = state.get('intents', {}).get(pos.get('id'))
        if not isinstance(owner, dict) or owner.get('id') != pos.get('id'):
            return None
        try:
            policy = Policy.parse(pos['policy'])
            count = len(policy.take_profits)
            prices = pos.get('take_profit_prices')
            if (not isinstance(prices, list) or len(prices) != count
                    or any(value in (None, '') for value in prices)):
                return None
            specs = (owner.get('protection_specs') if owner.get('aggregate') else
                owner.get('owned_active_specs') or owner.get('payload', {}).get('attachAlgoOrds'))
            if not isinstance(specs, list) or len(specs) != count + 1:
                return None
            client_ids = [spec.get('attachAlgoClOrdId') for spec in specs]
            if (any(not isinstance(value, str) or not value for value in client_ids)
                    or len(set(client_ids)) != len(client_ids)):
                return None
            owner_specs = [{key: spec.get(key) for key in (
                'attachAlgoClOrdId', 'slTriggerPx', 'tpTriggerPx', 'sz', 'disabled')
                if key in spec} for spec in specs]
            values = dict(
                id=pos.get('id'), symbol=pos.get('symbol'), side=pos.get('side'),
                direction=pos.get('direction'), opened=pos.get('opened'),
                quantity=pos.get('quantity'), remaining=pos.get('remaining'),
                entry=pos.get('entry'), entry_fee=pos.get('entry_fee'),
                original_stop=pos.get('original_stop'), stop=pos.get('stop'),
                risk=pos.get('risk'), policy=pos.get('policy'),
                stages=pos.get('stages') or [],
                take_profit_prices=prices,
                take_profit_overrides=pos.get('take_profit_overrides'),
                take_profit_frozen=pos.get('take_profit_frozen') or [False] * count,
                protection=pos.get('protection'), protection_owner=owner.get('id'),
                protection_generation=owner.get('protection_generation'),
                protection_specs=owner_specs)
            digest = hashlib.sha256(encoded(values).encode()).hexdigest()
            return 'live-protection-v1:' + digest
        except (KeyError, TypeError, ValueError, Rejected):
            return None

    @classmethod
    def _protection_result(cls, state, pos, status, *, updated=None, rejected=None):
        revision = cls.protection_revision(state, pos)
        result = dict(id=pos['id'], status=status, stop=pos['stop'],
            take_profit_prices=pos.get('take_profit_prices'), mode=cls.mode,
            protection=pos.get('protection'),
            protection_revision=revision, protection_editable=revision is not None)
        if updated is not None:
            result['updated'] = updated
        if rejected is not None:
            result['rejected'] = rejected
        return result

    def change_protection(self, key, identity, stop=None, take_profits=None,
                          *, protection_revision=None, symbol=None):
        """Amend this position's existing exchange-owned SL/TP algos only.

        Each algo amendment has its own durable id. Ambiguous requests remain
        pending and are resolved by readback; reconciliation never resends
        them or recreates missing protection.
        """
        if not isinstance(key, str) or not 16 <= len(key) <= 80 or not key.isalnum():
            raise Rejected('请求编号无效')
        if take_profits is not None and not isinstance(take_profits, (list, tuple)):
            raise Rejected('止盈价格需要按原档序填写')
        if protection_revision is not None:
            if (not isinstance(protection_revision, str) or not protection_revision
                    or len(protection_revision) > 100):
                raise Rejected('持仓保护版本无效，请刷新后重试')
            if not isinstance(symbol, str) or not symbol:
                raise Rejected('缺少持仓合约，请刷新后重试')
        if symbol is not None and not isinstance(symbol, str):
            raise Rejected('持仓合约无效，请刷新后重试')
        changes_count = int(stop is not None) + sum(value is not None for value in take_profits or ())
        if changes_count == 0:
            raise Rejected('请至少填写一项要修改的保护价格')
        if protection_revision is not None and changes_count != 1:
            raise Rejected('图表每次只能修改一项保护价格')
        request_values = ([identity, stop, take_profits]
            if protection_revision is None and symbol is None
            else [identity, stop, take_profits, protection_revision, symbol])
        fingerprint = hashlib.sha256(encoded(request_values).encode()).hexdigest()

        with self.lock:
            if protection_revision is not None:
                with self.read_transaction() as (_, state):
                    owner = state.get('intents', {}).get(identity)
                    prior = owner.get('protection_updates', {}).get(key) if owner else None
                    position = next((row for row in state.get('positions', [])
                        if row.get('id') == identity), None)
                    if prior:
                        if prior.get('fingerprint') != fingerprint:
                            raise Rejected('同一请求编号不能用于不同保护修改')
                        if prior.get('status') in ('verified', 'partial'):
                            return copy.deepcopy(prior['result'])
                        if prior.get('status') == 'rejected':
                            raise Rejected('该保护修改已被交易所拒绝，请重新提交')
                    elif position is None:
                        raise Rejected('持仓不存在或已平仓')
                    if position is not None and symbol != position['symbol']:
                        raise Rejected('持仓币种已变化，请刷新后重试')
                    if not prior and (position is None
                            or self.protection_revision(state, position) != protection_revision):
                        raise Rejected('持仓保护已变化，请刷新后重试')
            if not self.reconcile():
                raise Rejected('账户或持仓保护尚未完成核对，请稍后再试')
            with self.read_transaction() as (_, state):
                owner = copy.deepcopy(state.get('intents', {}).get(identity))
                pos = copy.deepcopy(next((row for row in state['positions'] if row['id'] == identity), None))
                if not pos:
                    raise Rejected('持仓不存在或已平仓')
                if not self.client.write_enabled or state.get('private_error') or not state.get('account_synced') or not 0 <= self.clock() - state['private_at'] <= 15:
                    raise Rejected('账户尚未完成核对，请稍后再试')
                if pos.get('protection') != 'exchange-verified' or not owner:
                    raise Rejected('交易所保护尚未核对完成，暂不能修改')
                prior = owner.get('protection_updates', {}).get(key)
                if prior:
                    if prior.get('fingerprint') != fingerprint:
                        raise Rejected('同一请求编号不能用于不同保护修改')
                    if prior.get('status') in ('verified', 'partial'):
                        return prior['result']
                    if prior.get('status') == 'rejected':
                        raise Rejected('该保护修改已被交易所拒绝，请重新提交')
                    resume = True
                else:
                    resume = False
                if symbol is not None and symbol != pos['symbol']:
                    raise Rejected('持仓币种已变化，请刷新后重试')
                if protection_revision is not None:
                    current_revision = self.protection_revision(state, pos)
                    if (current_revision is None or protection_revision != current_revision):
                        raise Rejected('持仓保护已变化，请刷新后重试')
                unresolved = [row for row in owner.get('protection_updates', {}).values()
                    if row.get('status') == 'pending']
                if unresolved and not resume:
                    raise Rejected('上一笔保护修改仍在核对，请等待交易所回读')
                instrument = state['instruments'].get(pos['symbol'])
                quote = state['quotes'].get(pos['symbol'])
                if not instrument or not quote or not 0 <= self.clock() - quote.get('time', 0) <= 15:
                    raise Rejected('行情已过期，暂不能修改保护')
                mark = positive(quote['last'], '最新价格')
                tick = positive(instrument['tick'], '最小价格单位')
                policy = Policy.parse(pos['policy'])
                specs = (owner.get('protection_specs') if owner.get('aggregate') else
                    owner.get('owned_active_specs') or owner.get('payload', {}).get('attachAlgoOrds'))
                count = len(policy.take_profits)
                if count < 1 or (take_profits is not None and len(take_profits) != count):
                    raise Rejected('止盈价格需要与当前持仓的档位数量一致')
                if not specs or len(specs) != count + 1:
                    raise Rejected('当前持仓的交易所保护标识无法核对')
                if resume:
                    update = copy.deepcopy(prior)
                else:
                    if owner.get('aggregate') and owner.get('merging'):
                        raise Rejected('持仓保护正在重建，请等待核对完成')
                    active_overrides = pos.get('take_profit_overrides') or [None] * count
                    overrides = normalize_take_profit_overrides(active_overrides, policy,
                        pos['entry'], pos['side'], tick)
                    active_prices = list(pos.get('take_profit_prices') or [None] * count)
                    if len(active_prices) != count:
                        active_prices = [None] * count
                    changes = {}
                    if stop is not None:
                        desired_stop = positive(stop, '止损价格')
                        current_stop = positive(pos['stop'], '止损价格')
                        if (not price_on_step(desired_stop, tick, '止损价格')
                                or (desired_stop < current_stop if pos['direction'] == 1 else desired_stop > current_stop)
                                or (desired_stop >= mark if pos['direction'] == 1 else desired_stop <= mark)):
                            raise Rejected('止损只能收紧，且不能越过当前价格')
                        algo = self._algo(specs[0]['attachAlgoClOrdId'], [])
                        if (algo.get('state') != 'live' or algo.get('instId') != pos['symbol']
                                or algo.get('posSide') != pos['side']
                                or algo.get('side') != ('sell' if pos['side'] == 'long' else 'buy')):
                            raise Rejected('交易所止损保护暂不能修改')
                        actual_stop = dec(algo['slTriggerPx'])
                        if desired_stop < actual_stop if pos['direction'] == 1 else desired_stop > actual_stop:
                            raise Rejected('止损只能收紧，不能放宽交易所现有保护')
                        if desired_stop != dec(algo['slTriggerPx']):
                            changes['stop'] = self._protection_change_field(key, 'stop', algo,
                                str(desired_stop), previous=algo['slTriggerPx'])
                    dispatch_order = ['stop'] if 'stop' in changes else []
                    if take_profits is not None:
                        stages = set(pos.get('stages') or [])
                        target_changes = {}
                        current_targets = list(active_prices)
                        for index, target in enumerate(current_targets):
                            if target is None and index + 1 < len(specs):
                                current_targets[index] = specs[index + 1].get('tpTriggerPx')
                        if not all(target is not None for target in current_targets):
                            raise Rejected('当前止盈保护价格无法核对')
                        for index, raw in enumerate(take_profits):
                            if raw is None:
                                continue
                            if index in stages:
                                raise Rejected('已完成的止盈档位不能修改')
                            desired = positive(raw, '止盈价格')
                            if (not price_on_step(desired, tick, '止盈价格')
                                    or (desired <= mark if pos['direction'] == 1 else desired >= mark)):
                                raise Rejected('止盈价格必须符合最小价格单位并位于现价有利一侧')
                            overrides[index] = str(desired)
                        overrides = normalize_take_profit_overrides(overrides, policy,
                            pos['entry'], pos['side'], tick)
                        targets = list(current_targets)
                        for index, raw in enumerate(take_profits):
                            if raw is None:
                                continue
                            desired = dec(overrides[index])
                            if (mark - desired) * pos['direction'] >= 0:
                                raise Rejected('止盈价格不能已被当前行情穿过')
                            algo = self._algo(specs[index+1]['attachAlgoClOrdId'], [])
                            if (algo.get('state') != 'live' or algo.get('instId') != pos['symbol']
                                    or algo.get('posSide') != pos['side']
                                    or algo.get('side') != ('sell' if pos['side'] == 'long' else 'buy')
                                    or algo.get('tpOrdPx') != '-1'):
                                raise Rejected('该止盈档位已触发或交易所保护暂不能修改')
                            current_targets[index] = algo['tpTriggerPx']
                            targets[index] = str(desired)
                            if desired != dec(algo['tpTriggerPx']):
                                target_changes[index] = self._protection_change_field(key,
                                    f'tp{index}', algo, str(desired),
                                    previous=algo['tpTriggerPx'], previous_override=active_overrides[index])
                        strict = any(value is not None for value in overrides)
                        for previous, current in zip(targets, targets[1:]):
                            difference = (dec(current) - dec(previous)) * pos['direction']
                            if difference < 0 or (strict and difference == 0):
                                raise Rejected('止盈目标须按档序排列')
                        order = self._safe_tp_update_order(current_targets, targets,
                            target_changes, pos['direction'])
                        for index in order:
                            changes[f'tp{index}'] = target_changes[index]
                            dispatch_order.append(f'tp{index}')
                    update = dict(fingerprint=fingerprint, status='pending', fields=changes,
                        dispatch_order=dispatch_order, desired_overrides=overrides,
                        protection_revision=protection_revision, symbol=pos['symbol'],
                        created=self.clock())

            if not resume:
                with self.transaction() as (db, state):
                    owner = state['intents'][identity]
                    target = next(row for row in state['positions'] if row['id'] == identity)
                    target['take_profit_overrides'] = list(update['desired_overrides'])
                    target['protection_edit_pending'] = bool(update['fields'])
                    owner.setdefault('protection_updates', {})[key] = update
                    for name, field in update['fields'].items():
                        command_id = field['command_id']
                        body = dict(instId=target['symbol'], algoId=field['algo_id'],
                            reqId=stable_id(command_id, 'amend'), cxlOnFail=False,
                            **self._protection_price_fields(name, field['desired']))
                        self.outbox.prepare(command_id, '/api/v5/trade/amend-algos', body, db=db)
                    if not update['fields']:
                        update['status'] = 'verified'
                        update['result'] = self._protection_result(state, target, 'verified')
                    self.event(db, 'protection_change_requested', dict(id=identity, request_id=key,
                        fields=list(update['fields'])))
                if not update['fields']:
                    return update['result']
            return self._resume_protection_update(identity, key)

    @staticmethod
    def _protection_change_field(request_id, name, algo, desired, *, previous, previous_override=None):
        return dict(command_id=stable_id(request_id, f'protection-{name}'),
            algo_cl_ord_id=algo['algoClOrdId'], algo_id=algo['algoId'], desired=str(desired),
            previous=previous,
            previous_override=previous_override, status='pending')

    @staticmethod
    def _safe_tp_update_order(current, desired, changes, direction):
        """Order multiple target moves so every intermediate ladder stays valid."""
        if not changes:
            return []
        current = [dec(value) * direction for value in current]
        desired = [dec(value) * direction for value in desired]
        remaining = set(changes)
        order = []
        while remaining:
            safe = [index for index in remaining
                if (index == 0 or desired[index] > current[index-1])
                and (index == len(current)-1 or desired[index] < current[index+1])]
            if not safe:
                raise Rejected('这些止盈档位无法安全地逐档调整，请分次修改')
            outward = [index for index in safe if desired[index] > current[index]]
            index = max(outward) if outward else min(safe)
            order.append(index)
            current[index] = desired[index]
            remaining.remove(index)
        return order

    @staticmethod
    def _protection_price_fields(name, value):
        if name == 'stop':
            return dict(newSlTriggerPx=value, newSlOrdPx='-1')
        return dict(newTpTriggerPx=value, newTpOrdPx='-1')

    def _resume_protection_update(self, identity, request_id):
        with self.read_transaction() as (_, state):
            update = copy.deepcopy(state['intents'][identity].get('protection_updates', {}).get(request_id))
            position = copy.deepcopy(next((row for row in state['positions'] if row['id'] == identity), None))
        if not update or not position:
            raise Rejected('保护修改记录不存在')
        if update['status'] in ('verified', 'partial'):
            return update['result']
        if update['status'] == 'rejected':
            raise Rejected('该保护修改已被交易所拒绝，请重新提交')
        legs = update.get('fields', {})
        dispatch_order = update.get('dispatch_order') or list(legs)
        # Older durable records have no explicit order. New records keep the
        # topological order outside the JSON-sorted fields object.
        for name in dispatch_order:
            field = legs.get(name)
            if field is None:
                continue
            if field.get('status') != 'pending':
                continue
            algo = self._algo(field['algo_cl_ord_id'], [])
            fields = self._protection_price_fields(name, field['desired'])
            try:
                existing = self.outbox.inspect(field['command_id'])
                if name == 'stop' and (dec(algo['slTriggerPx']) - dec(field['desired'])) * position['direction'] >= 0:
                    if existing['phase'] == 'prepared':
                        # A tighter exchange stop superseded this edit between the two reads.
                        # Recovery will report any outstanding, unsent legs as unmodified.
                        break
                    if existing['phase'] == 'acknowledged':
                        continue
                self._amend(field['command_id'], algo, fields)
            except ExchangeRejected:
                self._recover_protection_updates()
                with self.read_transaction() as (_, state):
                    resolved = copy.deepcopy(state['intents'][identity]['protection_updates'][request_id])
                if resolved.get('status') == 'partial':
                    return resolved['result']
                if resolved.get('status') == 'verified':
                    return resolved['result']
                raise Rejected('交易所拒绝保护修改，已保留未变更档位') from None
        self._recover_protection_updates()
        with self.read_transaction() as (_, state):
            result = copy.deepcopy(state['intents'][identity]['protection_updates'][request_id])
        if result['status'] in ('verified', 'partial'):
            return result['result']
        if result['status'] == 'rejected':
            raise Rejected('交易所拒绝保护修改，已保留原保护')
        raise ExchangeUncertain('保护修改结果尚未确认，请等待交易所回读')

    def cancel(self, key, identity):
        with self.lock:
            with self.read_transaction() as (_,state):
                intent=copy.deepcopy(state['intents'].get(identity))
            if not intent or intent['request']['kind']!='limit' or intent.get('execution_version')!=2:
                raise Rejected('可撤销挂单不存在')
            self._cancel_entry(intent, reason='manual')
            self.reconcile()
            with self.read_transaction() as (_,state):
                result=state['intents'][identity]
                return dict(id=identity,status=result['phase'],mode=self.mode)


    def tighten(self, key, identity, stop):
        raise Rejected('此版本由服务端按已确认规则移动保本止损')

    def entry_stop(self, key, identity):
        """User-triggered, idempotent entry-price stop; never change TP or size.

        The action identity belongs to the immutable position, so retries with
        new phone request IDs cannot submit a second amendment. Uncertain
        amendments are resolved by the existing read-back reconciliation.
        """
        with self.lock:
            self.reconcile()
            with self.read_transaction() as (_, state):
                pos = next((x for x in state['positions'] if x['id'] == identity), None)
                if not pos:
                    raise Rejected('持仓不存在或已平仓')
                if not self.client.write_enabled or state.get('private_error') or not state.get('account_synced') or not 0 <= self.clock() - state['private_at'] <= 15:
                    raise Rejected('账户尚未完成核对，请稍后再试')
                if pos['protection'] != 'exchange-verified':
                    raise Rejected('保护单尚未核对完成')
                tick = dec(state['instruments'][pos['symbol']]['tick'])
                value = (ceil_step if pos['direction'] == 1 else floor_step)(dec(pos['entry']), tick)
                if (dec(pos['stop']) - value) * pos['direction'] >= 0:
                    return dict(id=identity, stop=pos['stop'], status='already_protected')
                mark = dec(self.quote(state, pos['symbol'])['last'])
                if (mark - value) * pos['direction'] <= 0:
                    raise Rejected('现价尚未越过开仓价，暂不能移动止损')
                owner=state['intents'][identity]
                attached = owner.get('protection_specs',owner['payload']['attachAlgoOrds'])[0]['attachAlgoClOrdId']
                generation=owner.get('protection_generation',identity)
            algo = self._algo(attached, [])
            if (dec(algo['slTriggerPx']) - value) * pos['direction'] >= 0:
                return dict(id=identity, stop=algo['slTriggerPx'], status='already_protected')
            verified = self._amend(stable_id(generation, 'user-entry-stop'), algo,
                dict(newSlTriggerPx=str(value), newSlOrdPx='-1'))
            with self.transaction() as (db, state):
                target = next(x for x in state['positions'] if x['id'] == identity)
                target['stop'] = verified['slTriggerPx']
                self.event(db, 'entry_stop_verified', dict(id=identity, stop=target['stop']))
            return dict(id=identity, stop=verified['slTriggerPx'], status='verified')

    def statistics(self, days=30, since=None):
        from .statistics import summarize
        from .statistics_basis import confirmed_amount
        from .statistics_reset import display_state, history_epoch
        if type(days) is not int or days not in (0,7,30):
            raise Rejected('统计区间无效')
        with self.read_transaction() as (db,state):
            state=display_state(state)
            result=summarize(state,self.equity(state),[],self.clock(),days,since)
            result['mode']=self.mode
            result['scope']='app_managed_trades'
            result['account_updated_at']=state['private_at']
            # Only a separately confirmed fixed basis can supply the denominator.
            # Current equity/cash and daily risk baselines must never substitute.
            net = (dec(result['closed']['net_pnl']) if since is not None else self.managed_pnl(state))
            basis = confirmed_amount(state)
            result['account'].update(
                initial_equity=str(basis) if basis is not None else None,
                net_pnl=str(net),
                return_fraction=str(net/basis) if basis is not None else None,
                return_method='app_managed_fixed_capital' if basis is not None else None)
            result['account']['unrealized_pnl'] = str(sum((self.position_pnl(state, p)-dec(p['pnl']) for p in state['positions']), Decimal(0)))
            result['market_fresh']=not state['private_error'] and 0<=self.clock()-state['private_at']<=15
            epoch=history_epoch(state)
            start=max(result['period_start'] or 0,epoch.get('started_at',0))
            result['statistics_started_at']=epoch.get('started_at')
            # Fees are complete-lifecycle fees at settlement; no double-counted entry.
            visible_ids={row['id'] for row in state['closed']}
            fees=[json.loads(body)['fee'] for timestamp,body in db.execute("SELECT time,body FROM journal WHERE kind='live_closed'") if timestamp>=start and (not epoch or json.loads(body)['id'] in visible_ids)]
            result['fees']=str(sum((dec(fee) for fee in fees),Decimal(0)))
            return result

    @classmethod
    def _project_live_position_versions(cls, result, state):
        """Expose a version only for positions whose exchange protection is verified."""
        for projected in result.get('positions', []):
            position = next((row for row in state.get('positions', [])
                if row.get('id') == projected.get('id')), None)
            revision = cls.protection_revision(state, position) if position is not None else None
            projected['protection_revision'] = revision
            if revision is None:
                projected['protection_editable'] = False
                projected['take_profit_editable'] = [False] * len(
                    projected.get('take_profit_prices') or [])

    def snapshot(self):
        # The worker persists daily gates. Display reads must not contend for
        # its write lock or create a new ledger revision on every phone poll.
        with self.read_transaction() as (db, state):
            result=self.render_snapshot(state)
            result['pending']=self.project_live_pending(state)
            self._project_live_position_versions(result, state)
            from .statistics_reset import display_state, history_epoch
            result['closed']=display_state(state)['closed'][-30:]
            # Acknowledgement proves who submitted the emergency order, even on older ledgers.
            # It is not evidence that every fill in a position came from that order.
            by_position = {row['id']: row for row in result['closed']}
            # An App-owned lot may settle at the same moment as the whole exchange position.
            for root, row in by_position.items():
                if state.get('intents', {}).get(root, {}).get('owned_accounting'):
                    row['owned_settlement'] = True
            by_command = {stable_id(root, 'missing-protection-close'): row for root, row in by_position.items()}
            for command, root in state.get('owned_exit_commands', {}).items():
                if root in by_position:
                    by_command[command] = by_position[root]
            if by_command:
                params = ','.join('?' for _ in by_command)
                for (command,) in db.execute(
                    f"SELECT id FROM exchange_commands WHERE id IN ({params}) AND phase='acknowledged' AND endpoint='/api/v5/trade/order'",
                    tuple(by_command),
                ):
                    by_command[command]['emergency_close_submitted'] = True
            result['statistics_started_at']=history_epoch(state).get('started_at')
            result.pop('statistics_history_epoch',None)
        for field in ('intents','previews','account_reference','close_commands','close_fractions','close_abandoned','statistics_return_basis','owned_receipts','owned_algo_receipts','owned_exit_commands','external_activity','foreign','shared_quantities','shared_quantity_errors','desktop_entry_usage'):
            result.pop(field,None)
        return result

    def run(self):
        while not self.stop_event.is_set():
            self.reconcile()
            self.stop_event.wait(5)

    def start(self):
        self.thread=threading.Thread(target=self.run,name='discipline-live-reconcile',daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=15)
        if self.readers is not None:
            self.readers.shutdown(wait=False)
