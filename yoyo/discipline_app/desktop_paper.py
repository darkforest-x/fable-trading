"""Persistent local paper ledger for the Spike Desktop account.

This adapter reuses ``Book`` for paper fills, fees, protection, settlement and
SQLite durability. Desktop balance multiples add a 10x/5x per-contract cap and
37x account-wide cap; they are not exchange leverage. This module has no
exchange client and never sends network or order requests.
"""
import copy
import hashlib
import json
import time
import uuid
from decimal import Decimal

from .book import Book, encoded
from .policy import Policy, Rejected, desktop_auto_stop, dec, floor_step, positive, price_on_step
from .scaling import remaining_risk


class DesktopPaperBook(Book):
    """The isolated, durable 2,000 USDT paper account used by Spike Desktop."""

    mode = 'paper'
    account_id = 'desktop-paper'
    account_multiple = Decimal('37')
    preview_ttl_seconds = 45

    def __init__(self, path, clock=time.time):
        super().__init__(path, clock, initial_equity='2000')
        with self.connect() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS desktop_request_fences(
                request_id TEXT PRIMARY KEY, created REAL NOT NULL)''')
        with self.read_transaction() as (_, state):
            initialized = state.get('policy') is not None
        if not initialized:
            self.configure(Policy().with_exposure_sizing())
        with self.transaction() as (_, state):
            state.setdefault('previews', {})

    def entry_limit(self, state):
        """Desktop does not inherit the mobile three-entry daily cap."""
        # Book also consults this hook when a pending order crosses midnight.
        return state['daily']['entries'] + 1

    def entry_guard(self, state, exclude_pending=None, add_to=None, *,
                    enforce_daily_entry_limit=True, enforce_position_limit=True):
        """Keep loss/daily guards, while removing the mobile count limits."""
        return super().entry_guard(state, exclude_pending, add_to,
            enforce_daily_entry_limit=False, enforce_position_limit=False)

    @staticmethod
    def _validate_request_id(key):
        if (not isinstance(key, str) or not 16 <= len(key) <= 80
                or not all(char.isalnum() or char in '-_' for char in key)):
            raise Rejected('请求编号无效')

    def _desktop_multiple(self, request):
        if request.get('client_surface') != 'desktop':
            raise Rejected('此账户只接受 Spike Desktop 票据')
        if request.get('sizing_mode') != 'exposure' or dec(request.get('fraction'), '仓位比例') != 1:
            raise Rejected('桌面票据必须使用 exposure 模式和 1 倍份额')
        if dec(request.get('leverage'), '杠杆') != 1:
            raise Rejected('桌面余额倍数不是交易所杠杆，请保持 leverage=1')
        raw = request.get('balance_multiple')
        if not isinstance(raw, str):
            raise Rejected('请填写本次余额倍数')
        multiple = positive(raw, '本次余额倍数')
        if multiple > self.account_multiple:
            raise Rejected('本次余额倍数不得超过账户总上限 37')
        return multiple

    @staticmethod
    def _symbol_multiple(symbol):
        return Decimal('10') if symbol in ('BTC-USDT-SWAP', 'ETH-USDT-SWAP') else Decimal('5')

    @staticmethod
    def _marked_price(state, symbol, fallback):
        quote = state.get('quotes', {}).get(symbol)
        try:
            return positive(quote['last']) if quote else positive(fallback)
        except (KeyError, TypeError, Rejected):
            return positive(fallback)

    def _usage_in(self, state, symbol=None, exclude_pending=None):
        symbol_used = Decimal(0)
        account_used = Decimal(0)
        pending_fee = Decimal(0)
        for position in state.get('positions', []):
            mark = self._marked_price(state, position['symbol'], position['entry'])
            amount = mark * dec(position['remaining'])
            account_used += amount
            if position['symbol'] == symbol:
                symbol_used += amount
        for order in state.get('pending', []):
            if order['id'] == exclude_pending:
                continue
            plan = order.get('plan') or {}
            entry = positive(plan.get('entry') or order.get('price') or '0')
            mark = self._marked_price(state, order['symbol'], entry)
            amount = max(mark, entry) * dec(plan['quantity'])
            account_used += amount
            if order['symbol'] == symbol:
                symbol_used += amount
            pending_fee += amount * dec(self.policy(state).fee_rate)
        return symbol_used, account_used, pending_fee

    def _entry_limits_in(self, state, symbol):
        instrument = state.get('instruments', {}).get(symbol) if isinstance(symbol, str) else None
        if not isinstance(symbol, str) or not symbol.endswith('-USDT-SWAP') or not instrument:
            return dict(supported=False, reason='请选择有效的 USDT 永续合约')
        if not instrument.get('tradable', True):
            return dict(supported=False, reason='当前合约不可开仓')
        balance = dec(state['cash'])
        symbol_used, account_used, _ = self._usage_in(state, symbol)
        return dict(supported=True, reason=None, balance_basis='cashBal', balance=str(balance),
            symbol=symbol, symbol_used_notional=str(symbol_used),
            account_used_notional=str(account_used),
            symbol_cap_multiple=str(self._symbol_multiple(symbol)), account_cap_multiple='37')

    def entry_limits(self, symbol):
        with self.read_transaction() as (_, state):
            return self._entry_limits_in(state, symbol)

    def _desktop_capacity(self, state, symbol, exclude_pending=None):
        """Return raw and fee-reserved room under coin and whole-account caps."""
        limits = self._entry_limits_in(state, symbol)
        if not limits['supported']:
            raise Rejected(limits.get('reason') or '余额额度无法核对')
        balance = dec(limits['balance'])
        coin_multiple = dec(limits['symbol_cap_multiple'])
        symbol_used, account_used, pending_fee = self._usage_in(state, symbol, exclude_pending)
        account_multiple = self.account_multiple
        raw_room = max(Decimal(0), min(
            coin_multiple * balance - symbol_used,
            account_multiple * balance - account_used))
        fee_rate = dec(self.policy(state).fee_rate)
        coin_room_after_fees = max(Decimal(0),
            coin_multiple * balance - symbol_used - coin_multiple * pending_fee) / (1 + coin_multiple * fee_rate)
        account_room_after_fees = max(Decimal(0),
            account_multiple * balance - account_used - account_multiple * pending_fee) / (1 + account_multiple * fee_rate)
        return raw_room, min(coin_room_after_fees, account_room_after_fees)

    def quantity_limit(self, state, symbol, entry, side, leverage, exclude_pending=None):
        """Recheck both desktop notional caps at each paper fill."""
        raw_room, after_fees = self._desktop_capacity(state, symbol, exclude_pending)
        if raw_room <= 0 or after_fees <= 0:
            return Decimal(0)
        mark = self._marked_price(state, symbol, entry)
        unit = max(mark, positive(entry))
        return after_fees / unit

    def _sizing_inputs(self, state, request, *, fixed_quantity=None):
        multiple = self._desktop_multiple(request)
        symbol = request.get('symbol')
        limits = self._entry_limits_in(state, symbol)
        if not limits['supported']:
            raise Rejected(limits.get('reason') or '桌面余额额度无法核对')
        balance = positive(limits['balance'], 'USDT 现金余额')
        raw_room, after_fees = self._desktop_capacity(state, symbol)
        quote = self.quote(state, symbol)
        if request.get('side') not in ('long', 'short'):
            raise Rejected('方向无效')
        direction = 1 if request.get('side') == 'long' else -1
        if request.get('kind') == 'limit':
            entry = positive(request.get('price'), '委托价格')
        else:
            field = 'ask' if direction == 1 else 'bid'
            entry = positive(quote[field]) * (1 + direction * dec(self.policy(state).slippage_rate))
        mark = positive(quote['last'])
        if fixed_quantity is not None:
            # Only an amendment can supply the quantity from the stored order.
            # Revalue that quantity at today's mark, not the initial UI slider.
            reserve = fixed_quantity * max(mark, entry)
            if reserve > min(raw_room, after_fees):
                raise Rejected('按原委托数量改单将超过剩余额度')
            return direction, entry, mark, reserve, fixed_quantity * entry
        requested_input = balance * multiple
        if requested_input > raw_room:
            raise Rejected('本次余额倍数超过该币或全账户剩余额度，请降低倍数后重新预览')
        requested_reserve = min(requested_input, after_fees)
        if requested_reserve <= 0:
            raise Rejected('余额扣除开仓费预留后无剩余额度')
        requested_at_entry = requested_reserve * entry / max(mark, entry)
        return direction, entry, mark, requested_input, requested_at_entry

    def _size_desktop(self, state, request, reviewed_plan=None, *, fixed_quantity=None):
        symbol = request.get('symbol')
        _, _, mark, requested_input, requested_at_entry = self._sizing_inputs(
            state, request, fixed_quantity=fixed_quantity)
        normalized = {key: value for key, value in request.items()
                      if key not in ('client_surface', 'balance_multiple')}
        candidate = next((pos for pos in state['positions'] if pos['symbol'] == symbol), None)
        leverage = (dec(candidate['leverage']) if candidate else
                    self.policy(state).target_leverage(symbol, state['instruments'][symbol]))
        result = super().preview_in(state, normalized, reviewed_plan,
            leverage_override=leverage, requested_exposure_notional=requested_at_entry,
            include_policy_exposure=False, desktop_balance=True)
        reserved_unit = max(mark, dec(result['entry']))
        result.update(requested_reserved_notional=str(requested_input),
            reserved_notional=str(reserved_unit * dec(result['quantity'])),
            reserved_fee=str(reserved_unit * dec(result['quantity']) * dec(self.policy(state).fee_rate)))
        if reviewed_plan is not None:
            for field in ('quantity', 'notional', 'margin', 'risk', 'reserved_notional'):
                if dec(result[field]) > dec(reviewed_plan[field]):
                    raise Rejected('行情变化使本单超出已确认计划，请重新预览')
            if dec(result['leverage']) != dec(reviewed_plan['leverage']):
                raise Rejected('合约杠杆变化使本单超出已确认计划，请重新预览')
            old_targets = reviewed_plan.get('take_profit_prices')
            new_targets = result.get('take_profit_prices')
            old_overrides = reviewed_plan.get('take_profit_overrides')
            new_overrides = result.get('take_profit_overrides')
            if (old_targets is not None and new_targets is not None
                    and old_overrides is not None and new_overrides is not None
                    and (len(old_targets) != len(new_targets) or len(old_overrides) != len(new_overrides)
                         or any(value is not None and dec(old_targets[index]) != dec(new_targets[index])
                                for index, value in enumerate(old_overrides)))):
                raise Rejected('行情变化使止盈目标偏离预览，请重新预览')
        return result

    def preview_in(self, state, request, reviewed_plan=None):
        if 'client_surface' in request or 'balance_multiple' in request:
            return self._size_desktop(state, request, reviewed_plan)
        return super().preview_in(state, request, reviewed_plan)

    def preview(self, request):
        with self.transaction() as (_, state):
            plan = self._size_desktop(state, request)
            previews = state.setdefault('previews', {})
            state['previews'] = {key: value for key, value in previews.items()
                                 if value.get('expires', 0) > self.clock()}
            if len(state['previews']) >= 20:
                state['previews'].pop(next(iter(state['previews'])))
            identity = uuid.uuid4().hex
            state['previews'][identity] = dict(request=request, plan=plan,
                expires=self.clock() + self.preview_ttl_seconds,
                revision=state['policy_revision'])
            return dict(plan=plan, policy_revision=state['policy_revision'],
                mode=self.mode, preview_id=identity,
                entry_limits=self._entry_limits_in(state, request.get('symbol')))

    def auto_stop(self, request):
        """Calculate a cost-aware 1R stop using the requested paper exposure."""
        with self.read_transaction() as (_, state):
            _, entry, _, _, requested_at_entry = self._sizing_inputs(state, request)
            symbol = request['symbol']
            limits = self._entry_limits_in(state, symbol)
            existing = next((pos for pos in state['positions'] if pos['symbol'] == symbol), None)
            if existing:
                plan = self._size_desktop(state, dict(request, stop=existing['stop']))
                return dict(stop=plan['stop'], plan=plan,
                    policy_revision=state['policy_revision'], entry_limits=limits)
            instrument = state['instruments'][symbol]
            unit_cost = entry * (2 * dec(self.policy(state).fee_rate) + dec(self.policy(state).slippage_rate))
            collateral_limit = self.available_entry_quantity_limit(state, entry,
                self.policy(state).target_leverage(symbol, instrument), unit_cost)
            quantity = floor_step(min(requested_at_entry / entry, collateral_limit), positive(instrument['step']))
            if quantity < positive(instrument['minimum']):
                raise Rejected('剩余仓位额度低于最小委托量')
            def suggestion(size):
                return desktop_auto_stop(self.policy(state), self.equity(state), entry, size,
                                         instrument['tick'], request)
            stop = suggestion(quantity)
            plan = self._size_desktop(state, dict(request, stop=str(stop)))
            if dec(plan['quantity']) < quantity:
                adjusted = suggestion(plan['quantity'])
                if adjusted != stop:
                    plan = self._size_desktop(state, dict(request, stop=str(adjusted)))
            return dict(stop=plan['stop'], plan=plan,
                policy_revision=state['policy_revision'], entry_limits=limits)

    def enter(self, key, request, revision, preview_id=None, confirmed_live=False):
        self._validate_request_id(key)
        if confirmed_live:
            raise Rejected('服务当前为模拟模式，不接受实盘确认')
        if not isinstance(preview_id, str) or not preview_id:
            raise Rejected('模拟开仓必须绑定有效预览，请重新预览')
        fingerprint = hashlib.sha256(encoded([request, revision, preview_id]).encode()).hexdigest()
        with self.transaction() as (db, state):
            previous = db.execute('SELECT fingerprint,body FROM receipts WHERE key=?', (key,)).fetchone()
            if previous:
                if previous[0] != fingerprint:
                    raise Rejected('同一请求编号不能用于不同指令')
                return json.loads(previous[1])
            fenced = db.execute('SELECT 1 FROM desktop_request_fences WHERE request_id=?', (key,)).fetchone()
            if fenced:
                return dict(id=key, status='cancelled', mode=self.mode,
                    message='请求未送达，已停止等待；本次没有发送开仓委托')
            saved = state.get('previews', {}).get(preview_id)
            if (not saved or saved.get('consumed_by') or saved.get('expires', 0) <= self.clock()
                    or saved.get('request') != request or saved.get('revision') != revision
                    or revision != state['policy_revision']):
                raise Rejected('模拟预览已过期或参数变化，请重新预览')
            sized = self._size_desktop(state, request, saved['plan'])
            self.entry_guard(state, add_to=sized.get('add_to'))
            self.day(state)
            order = dict(id=key, **request, plan=sized, created=self.clock(),
                expires=self.clock() + self.policy(state).pending_ttl_seconds,
                entry_day=state['daily']['key'])
            state['daily']['entries'] += 1
            if request['kind'] == 'market':
                self.fill(db, state, order, dec(sized['entry']))
                status = 'filled'
            else:
                state['pending'].append(order)
                status = 'pending'
            saved['consumed_by'] = key
            result = dict(id=key, status=status, mode=self.mode, plan=sized)
            db.execute('INSERT INTO receipts VALUES(?,?,?)', (key, fingerprint, encoded(result)))
            self.event(db, 'desktop_paper_entry_accepted', dict(id=key, status=status,
                request=request, plan=sized))
            return result

    def _request_status_in(self, db, state, key):
        row = db.execute('SELECT body FROM receipts WHERE key=?', (key,)).fetchone()
        if not row:
            fenced = db.execute('SELECT 1 FROM desktop_request_fences WHERE request_id=?', (key,)).fetchone()
            if fenced:
                return dict(id=key, status='cancelled', mode=self.mode,
                    message='请求未送达，已停止等待；本次没有发送开仓委托')
            return dict(id=key, status='not_found', mode=self.mode)
        result = json.loads(row[0])
        if any(position['id'] == key for position in state.get('positions', [])):
            result['status'] = 'filled'
        elif any(order['id'] == key for order in state.get('pending', [])):
            result['status'] = 'pending'
        elif any(position['id'] == key for position in state.get('closed', [])):
            result['status'] = 'closed'
        elif result.get('status') == 'pending':
            for (body,) in db.execute("SELECT body FROM journal WHERE kind IN ('pending_cancelled','pending_cancelled_by_guard')"):
                event = json.loads(body)
                if event.get('id') == key:
                    result.update(status='cancelled', message=event.get('reason') or '已手动撤单')
                    break
            else:
                for (body,) in db.execute("SELECT body FROM journal WHERE kind='paper_scale_in'"):
                    if json.loads(body).get('order_id') == key:
                        result['status'] = 'filled'
                        break
        return result

    def request_status(self, key, fence_missing=False):
        self._validate_request_id(key)
        if not fence_missing:
            with self.read_transaction() as (db, state):
                return self._request_status_in(db, state, key)
        with self.transaction() as (db, state):
            result = self._request_status_in(db, state, key)
            if result['status'] == 'not_found':
                db.execute('INSERT OR IGNORE INTO desktop_request_fences VALUES(?,?)', (key, self.clock()))
                self.event(db, 'desktop_request_fenced', dict(id=key))
                return dict(id=key, status='cancelled', mode=self.mode,
                    message='请求未送达，已停止等待；本次没有发送开仓委托')
            return result

    @staticmethod
    def _recent_cancellations(db):
        """Join cancellations to their original tickets, including pre-upgrade orders."""
        rows = db.execute("""SELECT time, body FROM journal
            WHERE kind IN ('pending_cancelled', 'pending_cancelled_by_guard')
            ORDER BY seq DESC LIMIT 5""").fetchall()
        if not rows:
            return []
        cancellations = [(at, json.loads(body)) for at, body in rows]
        missing = {event['id'] for _, event in cancellations}
        tickets = {}
        amendments = {}
        for kind, body in db.execute("""SELECT kind, body FROM journal
                WHERE kind IN ('desktop_paper_entry_accepted', 'desktop_pending_amended')
                ORDER BY seq DESC"""):
            event = json.loads(body)
            if kind == 'desktop_pending_amended':
                if event.get('id') in missing:
                    amendments.setdefault(event['id'], event['plan']['entry'])
                continue
            if event.get('id') in missing and event.get('status') == 'pending':
                tickets[event['id']] = event['request']
                missing.remove(event['id'])
                if not missing:
                    break
        result = []
        for at, event in cancellations:
            ticket = tickets.get(event['id'])
            if ticket:
                result.append(dict(id=event['id'], symbol=ticket['symbol'], side=ticket['side'],
                    price=amendments.get(event['id'], ticket['price']), time=at,
                    reason=event.get('reason') or '已手动撤单'))
        return result

    @staticmethod
    def pending_revision(order):
        """Return an opaque token for the current amendable pending order."""
        plan = order.get('plan') or {}
        values = dict(id=order.get('id'), symbol=order.get('symbol'), side=order.get('side'),
            kind=order.get('kind'), price=order.get('price'), stop=plan.get('stop'),
            take_profit_prices=plan.get('take_profit_prices'), quantity=plan.get('quantity'),
            expires=order.get('expires'), add_to=plan.get('add_to'),
            parent_snapshot=plan.get('parent_snapshot'), plan=plan)
        digest = hashlib.sha256(encoded(values).encode()).hexdigest()
        return 'paper-pending-v1:' + digest

    def amend_pending(self, key, identity, symbol, revision, target, price, tier_index=None):
        """Atomically amend one pending paper price while preserving its identity and size."""
        self._validate_request_id(key)
        if target not in ('entry', 'stop', 'tier'):
            raise Rejected('改单目标无效')
        if (target == 'tier') != (tier_index is not None):
            raise Rejected('止盈档位编号与改单目标不匹配')
        if tier_index is not None and (type(tier_index) is not int or tier_index < 0):
            raise Rejected('止盈档位编号无效')
        raw_price = positive(price, '改单价格')
        request_payload = dict(action='amend_pending', id=identity, symbol=symbol,
            revision=revision, target=target, tier_index=tier_index, price=str(raw_price))

        def execute(db, state):
            order = next((item for item in state.get('pending', []) if item.get('id') == identity), None)
            if order is None:
                raise Rejected('挂单不存在，可能已成交、撤销或被替换')
            if order.get('symbol') != symbol:
                raise Rejected('挂单币种已变化，请刷新后重试')
            if self.clock() >= order.get('expires', 0):
                raise Rejected('挂单已过期，不能改单')
            if revision != self.pending_revision(order):
                raise Rejected('挂单已变化，请刷新后重试')
            if order.get('kind') != 'limit':
                raise Rejected('只有限价挂单可以改单')

            plan = order.get('plan')
            if not isinstance(plan, dict) or not plan.get('quantity'):
                raise Rejected('挂单计划不完整，不能改单')
            add_to = plan.get('add_to')
            if target == 'stop' and add_to:
                raise Rejected('加仓挂单继承父仓止损，不能改单')

            instrument = state.get('instruments', {}).get(symbol)
            if not isinstance(instrument, dict) or instrument.get('tick') is None:
                raise Rejected('合约价格精度缺失，不能改单')
            tick = positive(instrument['tick'], '最小价格单位')
            if not price_on_step(raw_price, tick, '改单价格'):
                raise Rejected('改单价格不符合最小价格单位')
            quote = self.quote(state, symbol)
            direction = 1 if order.get('side') == 'long' else -1

            request = {name: order[name] for name in (
                'symbol', 'side', 'kind', 'price', 'stop', 'fraction', 'sizing_mode',
                'leverage', 'client_surface', 'balance_multiple') if name in order}
            overrides = plan.get('take_profit_overrides')
            if not isinstance(overrides, list):
                overrides = order.get('take_profits')
            if overrides is not None:
                request['take_profits'] = list(overrides)

            if target == 'entry':
                marketable = (positive(quote['ask']) <= raw_price if direction == 1
                              else positive(quote['bid']) >= raw_price)
                if marketable:
                    raise Rejected('改单价格已触及行情，不能改成可立即成交的委托')
                request['price'] = format(raw_price, 'f')
            elif target == 'stop':
                request['stop'] = format(raw_price, 'f')
            else:
                policy = self.policy(state)
                if tier_index >= len(policy.take_profits):
                    raise Rejected('止盈档位与当前规则不匹配')
                count = len(policy.take_profits)
                if not isinstance(overrides, list) or len(overrides) != count:
                    overrides = [None] * count
                overrides[tier_index] = format(raw_price, 'f')
                request['take_profits'] = overrides

            # The book's normal entry preview rejects a same-symbol pending
            # order. Exclude only this order while running all existing checks.
            order_index = state['pending'].index(order)
            state['pending'].pop(order_index)
            reviewed = copy.deepcopy(plan)
            reviewed_quantity = dec(plan['quantity'])
            new_entry = positive(request['price'], '委托价格')
            new_stop = positive(plan['stop'] if add_to else request['stop'], '止损价格')
            new_leverage = positive(plan['leverage'], '杠杆')
            new_mark = self._marked_price(state, symbol, new_entry)
            new_distance = (new_entry - new_stop) * direction
            new_unit_cost = new_entry * (2 * dec(self.policy(state).fee_rate)
                + dec(self.policy(state).slippage_rate))
            # Keep the original base quantity as the sole old-plan ceiling.
            # Rebase price-dependent limits so the normal preview can check
            # the amended entry and stop against today's risk and cash limits.
            reviewed.update(quantity=str(reviewed_quantity),
                notional=str(reviewed_quantity * new_entry),
                margin=str(reviewed_quantity * new_entry / new_leverage),
                risk=str(reviewed_quantity * (new_distance + new_unit_cost)),
                reserved_notional=str(max(new_mark, new_entry) * reviewed_quantity))
            if target == 'tier':
                reviewed_overrides = list(reviewed.get('take_profit_overrides') or [None] * len(overrides))
                reviewed_targets = list(reviewed.get('take_profit_prices') or [])
                if len(reviewed_overrides) != len(overrides) or len(reviewed_targets) != len(overrides):
                    state['pending'].insert(order_index, order)
                    raise Rejected('止盈档位与已保存计划不匹配')
                reviewed_overrides[tier_index] = format(raw_price, 'f')
                reviewed_targets[tier_index] = format(raw_price, 'f')
                reviewed['take_profit_overrides'] = reviewed_overrides
                reviewed['take_profit_prices'] = reviewed_targets
            try:
                updated_plan = self._size_desktop(state, request, reviewed, fixed_quantity=reviewed_quantity)
            finally:
                state['pending'].insert(order_index, order)

            if dec(updated_plan['quantity']) != dec(plan['quantity']):
                raise Rejected('剩余额度变化会影响原委托数量，请刷新后重试')

            order.update(request)
            order['price'] = updated_plan['entry']
            order['stop'] = updated_plan['stop']
            order['take_profits'] = updated_plan.get('take_profit_overrides')
            order['plan'] = updated_plan
            new_revision = self.pending_revision(order)
            self.event(db, 'desktop_pending_amended', dict(id=identity, symbol=symbol,
                target=target, tier_index=tier_index, price=format(raw_price, 'f'),
                revision=new_revision, plan=updated_plan, expires=order['expires']))
            return dict(id=identity, status='amended', mode=self.mode, revision=new_revision,
                price=updated_plan['entry'], stop=updated_plan['stop'],
                take_profit_prices=updated_plan.get('take_profit_prices'),
                quantity=updated_plan['quantity'], expires=order['expires'])

        return self.command(key, request_payload, execute)

    def desktop_snapshot(self, symbol):
        """Return the desktop projection for one selected market contract."""
        def chart_policy(policy):
            return dict(slippage_rate=policy.slippage_rate, fee_rate=policy.fee_rate,
                        risk_fraction=policy.risk_fraction, take_profits=policy.take_profits)

        with self.read_transaction() as (db, state):
            quote = state.get('quotes', {}).get(symbol)
            instrument = state.get('instruments', {}).get(symbol)
            policy = self.policy(state)
            limits = self._entry_limits_in(state, symbol)
            # Read-only sizing inputs for mouse drags. No preview or order is
            # created. A missing leverage tier must not hide existing positions.
            if limits['supported']:
                limits['fee_adjusted_room'] = str(self._desktop_capacity(state, symbol)[1])
                try:
                    leverage = policy.target_leverage(symbol, instrument)
                except (KeyError, Rejected):
                    pass
                else:
                    reserve = 1 / leverage + 2 * dec(policy.fee_rate) + dec(policy.slippage_rate)
                    limits['collateral_notional'] = str(self.available_entry_funds(state) / reserve)
            positions = []
            for position in state.get('positions', []):
                projected = {key: position[key]
                    for key in ('id', 'symbol', 'side', 'stop', 'entry', 'remaining', 'quantity', 'entry_fee')}
                projected['policy'] = chart_policy(Policy.parse(position['policy']))
                position_instrument = state.get('instruments', {}).get(position['symbol'])
                projected.update(take_profit_prices=self.protection_prices(state, position),
                    stages=list(position.get('stages') or []),
                    close_step=(str(position_instrument['step'])
                        if isinstance(position_instrument, dict) and position_instrument.get('step') is not None
                        else None),
                    close_minimum=(str(position_instrument['minimum'])
                        if isinstance(position_instrument, dict) and position_instrument.get('minimum') is not None
                        else None),
                    protection_revision=self.protection_revision(state, position))
                positions.append(projected)
            snapshot = dict(mode=self.mode, account_id=self.account_id,
                policy_revision=state['policy_revision'], server_time=self.clock(),
                cooldown_until=state['cooldown_until'], loss_streak=state['loss_streak'],
                private_error=state.get('quote_error'),
                entry_limits=limits,
                positions=positions,
                pending_ttl_seconds=policy.pending_ttl_seconds,
                recent_cancellations=self._recent_cancellations(db),
                pending=[dict(id=order.get('id'), symbol=order.get('symbol'), side=order.get('side'),
                    price=order.get('price'), entry=(order.get('plan') or {}).get('entry', order.get('price')),
                    stop=(order.get('plan') or {}).get('stop', order.get('stop')),
                    take_profit_prices=(order.get('plan') or {}).get('take_profit_prices'),
                    take_profit_overrides=(order.get('plan') or {}).get('take_profit_overrides'),
                    revision=self.pending_revision(order),
                    quantity=(order.get('plan') or {}).get('quantity'),
                    add_to=(order.get('plan') or {}).get('add_to'), expires=order.get('expires'))
                    for order in state.get('pending', [])],
                quotes=({symbol: {key: quote[key] for key in ('bid', 'ask', 'last', 'time')}} if quote else {}),
                instruments=({symbol: {key: instrument[key] for key in ('tick', 'tradable', 'step', 'minimum') if key in instrument}}
                             if instrument else {}),
                policy=chart_policy(policy),
                equity=str(self.equity(state)))
            selected_positions = [position for position in state.get('positions', [])
                                  if position['symbol'] == symbol]
            if selected_positions:
                position = selected_positions[0]
                snapshot['scale_in_remaining_budget'] = str(max(
                    Decimal(0), self.equity(state) * dec(policy.risk_fraction)
                    - remaining_risk(position, policy)))
            return snapshot

    def history(self, limit=100, offset=0):
        """Return persisted desktop-paper opening lifecycles in reverse time order.

        A position keeps one ID across same-symbol scale-ins. Rebuild the
        lifetime opening notional and partial-close realized PnL from the fill
        journal, which remains complete even though the state snapshot exposes
        only a short recent-closed window. A read transaction keeps that replay
        and the current open/closed projection on one committed ledger revision.
        """
        if type(limit) is not int or not 1 <= limit <= 500:
            raise Rejected('历史分页数量无效')
        if type(offset) is not int or offset < 0:
            raise Rejected('历史分页位置无效')

        with self.read_transaction() as (db, state):
            records = {}
            rows = db.execute("""SELECT seq, time, kind, body FROM journal
                WHERE kind IN ('paper_fill', 'paper_scale_in', 'paper_reduce')
                ORDER BY seq ASC""").fetchall()
            for sequence, timestamp, kind, raw_body in rows:
                event = json.loads(raw_body)
                if kind == 'paper_fill':
                    identity = event.get('id')
                    if not isinstance(identity, str) or not identity or identity in records:
                        continue
                    quantity = dec(event['quantity'])
                    entry = dec(event['entry'])
                    records[identity] = dict(
                        id=identity,
                        symbol=event['symbol'],
                        side=event['side'],
                        opened=int(event.get('opened', timestamp)),
                        opened_sequence=sequence,
                        quantity=quantity,
                        notional=quantity * entry,
                        entry_fee=dec(event.get('entry_fee', '0')),
                        remaining=quantity,
                        baseline_quantity=quantity,
                        baseline_entry_fee=dec(event.get('entry_fee', '0')),
                        realized_pnl=Decimal(0),
                        exit_quantity=Decimal(0),
                        exit_notional=Decimal(0),
                        had_reduction=False,
                        close_time=None,
                    )
                    continue

                identity = event.get('position_id') if kind == 'paper_scale_in' else event.get('id')
                record = records.get(identity)
                if record is None:
                    continue

                if kind == 'paper_scale_in':
                    quantity = dec(event['quantity'])
                    price = dec(event['price'])
                    position = event['position']
                    record['quantity'] += quantity
                    record['notional'] += quantity * price
                    record['entry_fee'] += dec(event.get('fee', '0'))
                    record['remaining'] = dec(position['remaining'])
                    record['baseline_quantity'] = dec(position['quantity'])
                    record['baseline_entry_fee'] = dec(position.get('entry_fee', '0'))
                    continue

                quantity = dec(event['quantity'])
                if quantity > record['remaining'] or quantity > record['baseline_quantity']:
                    continue
                allocated_entry_fee = (record['baseline_entry_fee'] * quantity
                    / record['baseline_quantity'])
                record['realized_pnl'] += dec(event['pnl']) - allocated_entry_fee
                record['exit_quantity'] += quantity
                record['exit_notional'] += quantity * dec(event['price'])
                record['remaining'] -= quantity
                record['had_reduction'] = True
                if record['remaining'] == 0:
                    record['close_time'] = int(timestamp)

            active = {position['id']: position for position in state.get('positions', [])}
            closed = {position['id']: position for position in state.get('closed', [])}
            items = []
            for identity, record in records.items():
                closed_position = closed.get(identity)
                active_position = active.get(identity)
                if closed_position is not None:
                    status = 'closed'
                    closed_at = int(closed_position['closed'])
                    realized_pnl = dec(closed_position['pnl'])
                elif active_position is not None:
                    status = 'partial' if record['had_reduction'] else 'open'
                    closed_at = None
                    realized_pnl = record['realized_pnl'] if record['had_reduction'] else None
                elif record['remaining'] == 0:
                    status = 'closed'
                    closed_at = record['close_time']
                    realized_pnl = record['realized_pnl']
                else:
                    status = 'partial' if record['had_reduction'] else 'open'
                    closed_at = None
                    realized_pnl = record['realized_pnl'] if record['had_reduction'] else None

                entry = record['notional'] / record['quantity']
                exit_price = (record['exit_notional'] / record['exit_quantity']
                    if record['exit_quantity'] else None)
                items.append(dict(
                    id=identity,
                    symbol=record['symbol'],
                    side=record['side'],
                    opened=record['opened'],
                    closed=closed_at,
                    entry=format(entry, 'f'),
                    notional=format(record['notional'], 'f'),
                    entry_fee=format(record['entry_fee'], 'f'),
                    realized_pnl=(format(realized_pnl, 'f') if realized_pnl is not None else None),
                    exit=format(exit_price, 'f') if exit_price is not None else None,
                    status=status,
                ))

            items.sort(key=lambda item: (item['opened'], records[item['id']]['opened_sequence']),
                reverse=True)
            total = len(items)
            return dict(mode=self.mode, account_id=self.account_id, total=total,
                items=items[offset:offset + limit])

    def close_quantity(self, key, identity, symbol, protection_revision, quantity):
        """Reduce one paper position by an exact, already-sized base quantity."""
        request = dict(action='close_quantity', id=identity, symbol=symbol,
            protection_revision=protection_revision, quantity=quantity)

        def execute(db, state):
            pos = next((item for item in state.get('positions', []) if item['id'] == identity), None)
            if pos is None:
                raise Rejected('持仓不存在')
            if symbol != pos['symbol']:
                raise Rejected('持仓币种已变化，请刷新后重试')
            if protection_revision != self.protection_revision(state, pos):
                raise Rejected('持仓保护已变化，请刷新后重试')

            amount = positive(quantity, '平仓数量')
            remaining = positive(pos['remaining'], '剩余仓位')
            if amount > remaining:
                raise Rejected('平仓数量超过当前剩余仓位')

            # The legacy mobile full-close path closes the exact remainder,
            # including a non-step tail left by historical fills. Keep that
            # behavior only when the caller explicitly supplies the remainder.
            full_close = amount == remaining
            instrument = state.get('instruments', {}).get(pos['symbol'])
            if not full_close:
                if not isinstance(instrument, dict) or 'step' not in instrument or 'minimum' not in instrument:
                    raise Rejected('合约数量规则缺失，暂不能部分平仓')
                step = positive(instrument['step'], '最小数量单位')
                minimum = positive(instrument['minimum'], '最小委托量')
                if not price_on_step(amount, step, '平仓数量'):
                    raise Rejected('平仓数量不符合最小数量单位')
                left = remaining - amount
                if amount < minimum:
                    raise Rejected('本次平仓低于最小数量')
                if left < minimum:
                    raise Rejected('平仓后余仓低于最小数量')
                if not price_on_step(left, step, '平仓后余仓'):
                    raise Rejected('平仓后余仓不符合最小数量单位')

            quote = self.quote(state, pos['symbol'])
            self.reduce(db, state, pos, amount,
                dec(quote['bid'] if pos['direction'] == 1 else quote['ask']), 'manual')
            return dict(id=identity,
                status='closed' if full_close else 'reduced',
                quantity=str(amount), remaining=pos['remaining'], mode=self.mode)

        return self.command(key, request, execute)
