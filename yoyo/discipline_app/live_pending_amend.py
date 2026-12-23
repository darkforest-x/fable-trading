"""Read-back verified amendments for this ledger's own live limit entries.

OKX v5 amend-order accepts ``newPx`` for an incomplete entry and
``attachAlgoOrds`` for its pre-attached TP/SL triggers. The ledger keeps the
same OKX order identity and records every write in its existing durable
execution journal. Acknowledgement alone is not proof of an applied change.
Source: https://www.okx.com/docs-v5/en/ (Amend order, attachAlgoOrds).
"""
import copy
import hashlib
import json
from decimal import Decimal
from decimal import Decimal

from .book import encoded
from .okx_execution import ExchangeRejected, ExchangeUncertain, stable_id
from .policy import Rejected, dec, positive, price_on_step


class LivePendingAmendments:
    """Mixin for exact, versioned edits to App-owned, still-open OKX limits."""

    def project_live_pending(self, state):
        """Return a read-only public projection; hide revision when not editable."""
        result = []
        intents = state.get('intents', {})
        for row in state.get('pending', []):
            intent = intents.get(row.get('id'))
            value = copy.deepcopy(row)
            if not isinstance(intent, dict):
                value['revision'] = None
                result.append(value)
                continue
            plan = row.get('plan') or intent.get('plan') or {}
            request = intent.get('request') or {}
            value.update(
                id=intent.get('id'), symbol=request.get('symbol', row.get('symbol')),
                side=request.get('side', row.get('side')),
                price=plan.get('entry', request.get('price', row.get('price'))),
                stop=plan.get('stop', row.get('stop')),
                take_profit_prices=copy.deepcopy(plan.get('take_profit_prices')),
                take_profit_overrides=copy.deepcopy(plan.get('take_profit_overrides')),
                quantity=plan.get('quantity', row.get('quantity')), expires=None,
                plan=copy.deepcopy(plan), add_to=intent.get('add_to') or plan.get('add_to'),
                revision=None)
            if self._pending_editable_in(state, intent, row):
                value['revision'] = self.pending_revision(intent)
            result.append(value)
        return result

    def pending_revision(self, intent):
        """Opaque version of the locally recorded terms that can be edited."""
        plan = intent.get('plan') or {}
        request = intent.get('request') or {}
        payload = intent.get('payload') or {}
        values = dict(
            id=intent.get('id'), symbol=request.get('symbol'), side=request.get('side'),
            kind=request.get('kind'), entry=plan.get('entry'), stop=plan.get('stop'),
            take_profit_prices=plan.get('take_profit_prices'),
            take_profit_overrides=plan.get('take_profit_overrides'),
            quantity=plan.get('quantity'), add_to=intent.get('add_to') or plan.get('add_to'),
            policy_revision=intent.get('policy_revision'),
            amend_sequence=intent.get('pending_amend_sequence', 0),
            client_order_id=payload.get('clOrdId'), exchange_order_id=self._entry_order_id(intent))
        return 'live-pending-v1:' + hashlib.sha256(encoded(values).encode()).hexdigest()

    def _entry_order_id(self, intent):
        """Obtain the original OKX ID only from the immutable entry receipt."""
        record = self.outbox.inspect(intent['id'])
        receipt = record.get('receipt')
        if (record.get('endpoint') != '/api/v5/trade/order' or record.get('phase') != 'acknowledged'
                or record.get('payload', {}).get('clOrdId') != intent['payload'].get('clOrdId')
                or not isinstance(receipt, list) or len(receipt) != 1 or not isinstance(receipt[0], dict)):
            return None
        return receipt[0].get('ordId')

    def _pending_editable_in(self, state, intent, row):
        try:
            unfilled = dec(row.get('filled_quantity', '0')) == 0
        except Rejected:
            return False
        if (not unfilled or not self.client.write_enabled or state.get('private_error')
                or not state.get('account_synced')
                or not 0 <= self.clock() - state.get('private_at', 0) <= 15
                or intent.get('phase') != 'pending'
                or intent.get('execution_version') != 2
                or intent.get('request', {}).get('kind') != 'limit'
                or (intent.get('payload') or {}).get('ordType') != 'limit'
                or intent.get('policy_revision') != state.get('policy_revision')
                or intent.get('pending_amendment')):
            return False
        try:
            return bool(self._entry_order_id(intent))
        except (KeyError, Rejected, TypeError):
            return False

    @staticmethod
    def _valid_request_id(key):
        if (not isinstance(key, str) or not 16 <= len(key) <= 80
                or not all(char.isalnum() or char in '-_' for char in key)):
            raise Rejected('请求编号无效')

    @staticmethod
    def _same_price(actual, expected):
        try:
            return dec(actual) == dec(expected)
        except Rejected:
            return False

    @staticmethod
    def _attached_by_id(order):
        rows = order.get('attachAlgoOrds')
        if not isinstance(rows, list):
            return None
        result = {}
        for row in rows:
            if not isinstance(row, dict):
                return None
            identity = row.get('attachAlgoClOrdId') or row.get('algoClOrdId')
            algo_id = row.get('attachAlgoId')
            if (not identity or identity in result or not algo_id
                    or str(algo_id) in {str(value.get('attachAlgoId')) for value in result.values()}):
                return None
            result[identity] = row
        return result

    def _order_matches_payload(self, order, payload):
        """Tri-state check of the order price, size, and every attached leg."""
        try:
            if (order.get('instId') != payload['instId']
                    or order.get('clOrdId') != payload['clOrdId']
                    or order.get('side') != payload['side']
                    or order.get('posSide') != payload['posSide']
                    or order.get('ordType') != 'limit'):
                return False
            if not self._same_price(order.get('px'), payload['px']):
                return False
            if dec(order.get('sz')) != dec(payload['sz']):
                return False
        except (KeyError, TypeError, Rejected):
            return None
        expected = payload.get('attachAlgoOrds') or []
        observed = self._attached_by_id(order)
        if observed is None:
            return None
        for spec in expected:
            identity = spec.get('attachAlgoClOrdId')
            actual = observed.get(identity)
            if actual is None:
                return False
            for field in ('slTriggerPx', 'tpTriggerPx', 'slOrdPx', 'tpOrdPx',
                          'slTriggerPxType', 'tpTriggerPxType', 'sz'):
                if field not in spec:
                    continue
                if field not in actual:
                    return None
                if field in ('slTriggerPx', 'tpTriggerPx', 'sz'):
                    if not self._same_price(actual[field], spec[field]):
                        return False
                elif str(actual[field]) != str(spec[field]):
                    return False
            if 'attachAlgoId' in spec:
                if str(actual.get('attachAlgoId')) != str(spec['attachAlgoId']):
                    return False
        if set(observed) != {spec.get('attachAlgoClOrdId') for spec in expected}:
            return False
        return True

    def _read_pending_order(self, intent):
        payload = intent.get('payload') or {}
        rows = self.client.get('/api/v5/trade/order', instId=payload.get('instId'),
                               clOrdId=payload.get('clOrdId'))
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise ExchangeUncertain('原挂单回读未唯一确认，改单暂停')
        order = rows[0]
        if (not order.get('ordId') or not payload.get('clOrdId')
                or any(order.get(k) != payload.get(k) for k in ('clOrdId', 'instId', 'side', 'posSide'))):
            raise ExchangeUncertain('OKX 挂单回读与原委托身份不符，改单暂停')
        expected_id = self._entry_order_id(intent)
        if expected_id and str(order['ordId']) != str(expected_id):
            raise ExchangeUncertain('交易所挂单编号与本地原单回执不一致，改单暂停')
        if not expected_id:
            raise ExchangeUncertain('本地原单回执缺少 OKX ordId，改单暂停')
        return order

    def _public_amend_result(self, identity, intent):
        plan = intent.get('plan') or {}
        return dict(id=identity, status='amended', mode=self.mode,
            revision=self.pending_revision(intent), price=plan.get('entry'),
            stop=plan.get('stop'), take_profit_prices=copy.deepcopy(plan.get('take_profit_prices')),
            quantity=plan.get('quantity'), expires=None)

    def amend_pending(self, key, identity, symbol, revision, target, price,
                      tier_index=None, *, confirmed_live=False):
        """Amend one pending entry or attached protection, with exact readback.

        ``confirmed_live`` is supplied only by the authenticated route after
        the desktop's explicit live confirmation. A timeout remains pending;
        the existing request is read back and is never blindly resent.
        """
        if confirmed_live is not True:
            raise Rejected('请在 App 明确确认本次实盘改单')
        self._valid_request_id(key)
        if target not in ('entry', 'stop', 'tier'):
            raise Rejected('改单目标无效')
        if (target == 'tier') != (tier_index is not None):
            raise Rejected('止盈档位编号与改单目标不匹配')
        if tier_index is not None and (type(tier_index) is not int or tier_index < 0):
            raise Rejected('止盈档位编号无效')
        requested_price = positive(price, '改单价格')
        command_id = stable_id(key, 'live-pending-amend')
        request_body = dict(action='live_pending_amend', id=identity, symbol=symbol,
            revision=revision, target=target, tier_index=tier_index,
            price=format(requested_price, 'f'))
        request_fingerprint = hashlib.sha256(encoded(request_body).encode()).hexdigest()

        with self.lock:
            with self.read_transaction() as (_, state):
                prior_intent = copy.deepcopy(state.get('intents', {}).get(identity))
            if not isinstance(prior_intent, dict):
                raise Rejected('实盘挂单不存在，可能已成交或撤销')
            prior_done = (prior_intent.get('pending_amendments') or {}).get(command_id)
            if prior_done:
                if prior_done.get('fingerprint') != request_fingerprint:
                    raise Rejected('同一请求编号不能用于不同改单')
                if prior_done.get('status') == 'verified':
                    if prior_done.get('exchange_order_state') != 'live':
                        raise ExchangeUncertain('改单已回读，但委托同期成交或结束；结果需刷新核对')
                    return copy.deepcopy(prior_done['result'])
                if prior_done.get('status') == 'rejected':
                    raise Rejected(prior_done.get('message') or 'OKX 拒绝了该改单，原挂单已保留')
            active_amendment = prior_intent.get('pending_amendment')
            if active_amendment:
                active_id = active_amendment.get('command_id')
                if active_id == command_id and active_amendment.get('fingerprint') != request_fingerprint:
                    raise Rejected('同一请求编号不能用于不同改单')
                self._resolve_pending_amendment(identity)
                with self.read_transaction() as (_, state):
                    current = copy.deepcopy(state.get('intents', {}).get(identity) or {})
                    done = (current.get('pending_amendments') or {}).get(active_id)
                    still_pending = bool(current.get('pending_amendment'))
                if active_id == command_id:
                    if done and done.get('status') == 'verified':
                        if done.get('exchange_order_state') != 'live':
                            raise ExchangeUncertain('改单已回读，但委托同期成交或结束；结果需刷新核对')
                        if current.get('phase') != 'pending':
                            raise ExchangeUncertain('改单回读期间委托已成交或结束，等待账本核对')
                        return copy.deepcopy(done['result'])
                    if done and done.get('status') == 'rejected':
                        raise Rejected(done.get('message') or 'OKX 拒绝了该改单，原挂单已保留')
                if still_pending:
                    raise ExchangeUncertain('此前改单仍未确认；不会发送第二个请求')
            exposure = {}
            if not self.reconcile(amend_exposure=exposure):
                raise Rejected('账户或挂单尚未完成核对，请稍后再试')

            with self.transaction() as (db, state):
                intent = state.get('intents', {}).get(identity)
                row = next((item for item in state.get('pending', []) if item.get('id') == identity), None)
                if not isinstance(intent, dict) or row is None:
                    raise Rejected('实盘挂单不存在，可能已成交或撤销')
                if symbol != intent.get('request', {}).get('symbol'):
                    raise Rejected('挂单币种已变化，请刷新后重试')
                if revision != self.pending_revision(intent):
                    raise Rejected('挂单已变化，请刷新后重试')
                if not self._pending_editable_in(state, intent, row):
                    raise Rejected('该实盘挂单当前不可改单，请刷新状态后重试')
                if intent.get('pending_amendment'):
                    raise ExchangeUncertain('此前改单仍在核对，不能提交第二个改单')
                if intent.get('policy_revision') != state.get('policy_revision'):
                    raise Rejected('交易规则版本已变化，不能沿用旧挂单计划')
                plan = copy.deepcopy(intent.get('plan') or {})
                request = copy.deepcopy(intent.get('request') or {})
                payload = copy.deepcopy(intent.get('payload') or {})
                if not plan.get('quantity') or not plan.get('take_profit_prices'):
                    raise Rejected('挂单风险或止盈计划不完整，不能改单')
                if intent.get('add_to') and target == 'stop':
                    raise Rejected('加仓挂单继承父仓止损，不能改单')
                instrument = state.get('instruments', {}).get(symbol)
                if not isinstance(instrument, dict) or instrument.get('tick') is None:
                    raise Rejected('合约价格精度缺失，不能改单')
                tick = positive(instrument['tick'], '最小价格单位')
                if not price_on_step(requested_price, tick, '改单价格'):
                    raise Rejected('改单价格不符合最小价格单位')
                quote = self.quote(state, symbol)
                direction = 1 if request.get('side') == 'long' else -1
                old_entry = positive(plan.get('entry') or request.get('price'), '委托价格')
                old_stop = positive(plan.get('stop'), '止损价格')
                old_targets = list(plan['take_profit_prices'])
                if len(old_targets) != len(self.policy(state).take_profits):
                    raise Rejected('止盈档位与当前规则不匹配，不能改单')

                if target == 'entry':
                    if requested_price == old_entry:
                        raise Rejected('改单价格与当前入场价相同，无需改单')
                    marketable = (positive(quote['ask']) <= requested_price if direction == 1
                                  else positive(quote['bid']) >= requested_price)
                    if marketable:
                        raise Rejected('改单价格已触及行情，不能改成可立即成交的委托')
                    request['price'] = format(requested_price, 'f')
                elif target == 'stop':
                    if requested_price == old_stop:
                        raise Rejected('改单价格与当前止损相同，无需改单')
                    if (requested_price - old_stop) * direction < 0:
                        raise Rejected('实盘挂单止损只能收紧，不能放宽')
                    if (old_entry - requested_price) * direction <= 0:
                        raise Rejected('止损必须留在入场价的不利一侧')
                    if (positive(quote['last']) - requested_price) * direction <= 0:
                        raise Rejected('止损价已被现价触及，不能提交此改单')
                    request['stop'] = format(requested_price, 'f')
                else:
                    if tier_index >= len(old_targets):
                        raise Rejected('止盈档位编号超出当前规则范围')
                    if requested_price == positive(old_targets[tier_index], '止盈价格'):
                        raise Rejected('改单价格与当前止盈相同，无需改单')
                    if (requested_price - positive(quote['last'])) * direction <= 0:
                        raise Rejected('止盈价已被现价触及，不能提交此改单')
                    old_targets[tier_index] = format(requested_price, 'f')

                current_stop = positive(request.get('stop') or old_stop, '止损价格')
                mark = positive(quote['last'])
                if (mark - current_stop) * direction <= 0:
                    raise Rejected('止损价已被现价触及，不能提交此改单')
                if any((positive(value, '止盈价格') - mark) * direction <= 0
                       for value in old_targets):
                    raise Rejected('止盈价已被现价触及，不能提交此改单')

                # Freeze the confirmed attached price ladder for this order.
                # Entry/stop moves therefore cannot silently edit any TP leg;
                # a direct tier drag changes only its selected price.
                request['take_profits'] = [format(positive(value, '止盈价格'), 'f')
                                           for value in old_targets]
                old_payload = copy.deepcopy(payload)
                next_payload = copy.deepcopy(payload)
                next_payload['px'] = format(requested_price, 'f') if target == 'entry' else payload['px']
                if target in ('stop', 'tier'):
                    spec_index = 0 if target == 'stop' else tier_index + 1
                    specs = copy.deepcopy(payload.get('attachAlgoOrds') or [])
                    if spec_index >= len(specs):
                        raise Rejected('挂单保护档位与已提交订单不一致')
                    spec = specs[spec_index]
                    if target == 'stop' and not spec.get('slTriggerPx'):
                        raise Rejected('挂单止损标识无法核对')
                    if target == 'tier' and not spec.get('tpTriggerPx'):
                        raise Rejected('挂单止盈标识无法核对')
                    if target == 'stop':
                        spec['slTriggerPx'] = format(requested_price, 'f')
                    else:
                        spec['tpTriggerPx'] = format(requested_price, 'f')
                    next_payload['attachAlgoOrds'] = specs

                # Rebase the price-dependent review values to the new terms,
                # then run every existing live preview check at the accepted
                # quantity. This retains current exposure, balance, leverage,
                # fee, account, and tier gates without freezing the old entry
                # price as an accidental extra risk limit.
                new_entry = positive(request.get('price') or plan['entry'], '委托价格')
                new_stop = positive(request.get('stop') or plan['stop'], '止损价格')
                leverage = positive(plan['leverage'], '杠杆')
                new_distance = (new_entry - new_stop) * direction
                if new_distance <= 0:
                    raise Rejected('改单后止损与入场方向无效')
                new_unit_cost = new_entry * (2 * dec(self.policy(state).fee_rate)
                    + dec(self.policy(state).slippage_rate))
                fixed_quantity = dec(plan['quantity'])
                reviewed = copy.deepcopy(plan)
                reviewed.update(quantity=str(fixed_quantity),
                    notional=str(fixed_quantity * new_entry),
                    margin=str(fixed_quantity * new_entry / leverage),
                    risk=str(fixed_quantity * (new_distance + new_unit_cost)))
                if 'reserved_notional' in plan:
                    reviewed['reserved_notional'] = str(fixed_quantity * max(positive(quote['last']), new_entry))
                updated_plan = self._preview_limit_amendment(state, intent, request, reviewed, exposure)
                if dec(updated_plan['quantity']) != dec(plan['quantity']):
                    raise Rejected('当前额度会影响原委托数量，请刷新后重试')
                if dec(updated_plan['leverage']) != dec(plan['leverage']):
                    raise Rejected('改单会改变已确认的交易所杠杆')
                # preview_in may canonicalize prices, while the exchange request
                # must carry exactly the value the user confirmed.
                updated_plan['entry'] = request.get('price', plan['entry'])
                updated_plan['stop'] = request.get('stop', plan['stop'])
                updated_plan['take_profit_overrides'] = copy.deepcopy(request['take_profits'])
                updated_plan['take_profit_prices'] = copy.deepcopy(request['take_profits'])

                order = self._read_pending_order(intent)
                if order.get('state') != 'live' or dec(order.get('accFillSz')) != 0:
                    raise Rejected('委托已部分成交或不再挂单，不能改单')
                current_match = self._order_matches_payload(order, old_payload)
                if current_match is not True:
                    raise ExchangeUncertain('交易所挂单或附加保护与账本不一致，改单暂停')
                observed = self._attached_by_id(order)
                if observed is None:
                    raise ExchangeUncertain('OKX 附加保护编号缺失或重复，改单暂停')
                for old_spec, new_spec in zip(old_payload.get('attachAlgoOrds', []),
                                              next_payload.get('attachAlgoOrds', [])):
                    actual_spec = observed.get(old_spec.get('attachAlgoClOrdId'))
                    if not isinstance(actual_spec, dict) or not actual_spec.get('attachAlgoId'):
                        raise ExchangeUncertain('OKX 未返回可核对的 attachAlgoId，改单暂停')
                    old_spec['attachAlgoId'] = str(actual_spec['attachAlgoId'])
                    new_spec['attachAlgoId'] = str(actual_spec['attachAlgoId'])

                exchange_body = dict(instId=symbol, ordId=order['ordId'],
                    cxlOnFail=False, reqId=stable_id(command_id, 'okx-amend'))
                if target == 'entry':
                    exchange_body.update(newPx=format(requested_price, 'f'), pxAmendType='0')
                else:
                    spec = next_payload['attachAlgoOrds'][0 if target == 'stop' else tier_index + 1]
                    current_attached = self._attached_by_id(order)
                    actual_spec = current_attached.get(spec['attachAlgoClOrdId']) if current_attached else None
                    if not isinstance(actual_spec, dict) or not actual_spec.get('attachAlgoId'):
                        raise ExchangeUncertain('OKX 未返回可核对的 attachAlgoId，保护改单暂停')
                    attached = dict(attachAlgoClOrdId=spec['attachAlgoClOrdId'],
                        attachAlgoId=str(actual_spec['attachAlgoId']))
                    if target == 'stop':
                        attached.update(newSlTriggerPx=format(requested_price, 'f'),
                            newSlOrdPx='-1', newSlTriggerPxType='last')
                    else:
                        attached.update(newTpTriggerPx=format(requested_price, 'f'),
                            newTpOrdPx='-1', newTpTriggerPxType='last', sz=spec['sz'])
                    exchange_body.update(newPx=order['px'], pxAmendType='0')
                    exchange_body['attachAlgoOrds'] = [attached]
                # The tier and order reads above can take longer than the
                # validity window. Never dispatch on expired evidence.
                self.quote(state, symbol)
                if not 0 <= self.clock() - state['private_at'] <= 15:
                    raise Rejected('实盘核对已过期，请刷新后重试')
                self.outbox.prepare(command_id, '/api/v5/trade/amend-order', exchange_body, db)
                amendment = dict(command_id=command_id, request_id=key,
                    fingerprint=request_fingerprint, status='pending', target=target,
                    tier_index=tier_index, desired_price=format(requested_price, 'f'),
                    old_payload=old_payload, next_payload=next_payload,
                    next_request=request, next_plan=updated_plan,
                    created=self.clock())
                intent['pending_amendment'] = amendment
                self.event(db, 'live_pending_amend_started', dict(id=identity, command_id=command_id,
                    symbol=symbol, target=target, tier_index=tier_index,
                    price=format(requested_price, 'f')))

            try:
                record = self.outbox.inspect(command_id)
                if record['phase'] == 'prepared':
                    self.outbox.dispatch(command_id, self.client)
            except (ExchangeRejected, ExchangeUncertain):
                # Use the original order readback even after a lost receipt.
                pass

            self._resolve_pending_amendment(identity)
            with self.read_transaction() as (_, state):
                current = copy.deepcopy(state.get('intents', {}).get(identity) or {})
                done = (current.get('pending_amendments') or {}).get(command_id)
            if done and done.get('status') == 'rejected':
                raise Rejected(done.get('message') or 'OKX 拒绝了该改单，原挂单已保留')
            if done and done.get('status') == 'verified':
                if (current.get('phase') != 'pending'
                        or done.get('exchange_order_state') != 'live'):
                    raise ExchangeUncertain('改单回读期间委托已成交或结束，等待账本核对')
                return copy.deepcopy(done['result'])
            raise ExchangeUncertain('改单已发送但交易所尚未确认结果；等待原委托回读')

    def _resolve_pending_amendment(self, identity):
        """Read back an attempted amend; commit only the exact confirmed state."""
        with self.read_transaction() as (_, state):
            intent = copy.deepcopy(state.get('intents', {}).get(identity))
        amendment = (intent or {}).get('pending_amendment')
        if not amendment:
            return 'clear'
        command_id = amendment['command_id']
        record = self.outbox.inspect(command_id)
        if record['phase'] == 'prepared':
            with self.transaction() as (db, state):
                db.execute("UPDATE exchange_commands SET phase='rejected',receipt=?,updated=? WHERE id=? AND phase='prepared'",
                    (encoded({'code': 'unsent'}), self.clock(), command_id))
                current = state['intents'][identity]
                live = current.get('pending_amendment') or {}
                if live.get('command_id') == command_id:
                    self._finish_pending_amendment(db, state, identity, live,
                        status='rejected', message='改单尚未发送，原挂单未变化')
            return 'rejected'
        try:
            order = self._read_pending_order(intent)
        except (ExchangeRejected, Rejected) as exc:
            raise ExchangeUncertain('原挂单回读失败，改单结果仍待核对') from exc
        desired_match = self._order_matches_payload(order, amendment['next_payload'])
        old_match = self._order_matches_payload(order, amendment['old_payload'])
        if desired_match is True:
            readback_state = order.get('state')
            if readback_state == 'live' and not self._same_price(order.get('accFillSz'), '0'):
                readback_state = 'partially_filled'
            if record['phase'] == 'rejected':
                raise ExchangeUncertain('OKX 回执与挂单状态冲突，改单结果待人工核对')
            if record['phase'] == 'attempted':
                try:
                    self.outbox.resolve(command_id, 'acknowledged',
                        [dict(sCode='0', ordId=order['ordId'], readback='verified')])
                except Rejected:
                    record = self.outbox.inspect(command_id)
                    if record['phase'] != 'acknowledged':
                        raise ExchangeUncertain('改单回执持久化失败，等待原请求核对')
            with self.transaction() as (db, state):
                current = state['intents'].get(identity)
                live = current.get('pending_amendment') if current else None
                if not live or live.get('command_id') != command_id:
                    return 'clear'
                live['readback_state'] = readback_state
                self._finish_pending_amendment(db, state, identity, live, status='verified')
            return 'verified'
        if old_match is True and record['phase'] == 'rejected':
            with self.transaction() as (db, state):
                current = state['intents'].get(identity)
                live = current.get('pending_amendment') if current else None
                if live and live.get('command_id') == command_id:
                    self._finish_pending_amendment(db, state, identity, live,
                        status='rejected', message='OKX 拒绝了该改单，原挂单已保留')
            return 'rejected'
        if old_match is True and order.get('state') in ('filled', 'canceled'):
            if record['phase'] == 'attempted':
                self.outbox.resolve(command_id, 'rejected',
                    {'code': 'terminal-before-amend', 'ordId': order['ordId']})
            with self.transaction() as (db, state):
                current = state['intents'].get(identity)
                live = current.get('pending_amendment') if current else None
                if live and live.get('command_id') == command_id:
                    self._finish_pending_amendment(db, state, identity, live,
                        status='rejected', message='挂单在改单生效前已成交或撤销，保留原条款')
            return 'rejected'
        if desired_match is None or old_match is None:
            raise ExchangeUncertain('OKX 未返回完整挂单保护字段，改单结果仍待核对')
        if old_match is True:
            raise ExchangeUncertain('改单尚未反映到挂单回读；原请求仍在核对，不会重发')
        raise ExchangeUncertain('挂单现状既不匹配原价也不匹配改单目标，暂停后续执行')

    def _finish_pending_amendment(self, db, state, identity, amendment, *, status, message=None):
        intent = state['intents'][identity]
        command_id = amendment['command_id']
        history = intent.setdefault('pending_amendments', {})
        prior = history.get(command_id)
        if prior and prior.get('status') in ('verified', 'rejected'):
            return
        if status == 'verified':
            prior_quantity = dec((intent.get('plan') or {}).get('quantity', '0'))
            intent['plan'] = copy.deepcopy(amendment['next_plan'])
            intent['request'] = copy.deepcopy(amendment['next_request'])
            intent['payload'] = copy.deepcopy(amendment['next_payload'])
            intent['pending_amend_sequence'] = int(intent.get('pending_amend_sequence', 0)) + 1
            for row in state.get('pending', []):
                if row.get('id') == identity:
                    current_plan = row.get('plan') or {}
                    remaining_quantity = dec(current_plan.get('quantity') or prior_quantity or '0')
                    fraction = (remaining_quantity / prior_quantity
                                if prior_quantity > 0 else Decimal(1))
                    remaining_plan = copy.deepcopy(intent['plan'])
                    for field in ('quantity', 'notional', 'margin', 'risk', 'costs',
                                  'reserved_notional', 'reserved_fee'):
                        if field in remaining_plan:
                            remaining_plan[field] = str(dec(remaining_plan[field]) * fraction)
                    for field in ('symbol', 'side', 'kind', 'price', 'stop', 'take_profits',
                                  'sizing_mode', 'leverage', 'client_surface', 'balance_multiple'):
                        if field in intent['request']:
                            row[field] = copy.deepcopy(intent['request'][field])
                    row['plan'] = remaining_plan
            result = self._public_amend_result(identity, intent)
        else:
            result = None
        saved = dict(fingerprint=amendment['fingerprint'], status=status,
            result=result, message=message, command_id=command_id,
            exchange_order_state=amendment.get('readback_state'))
        history[command_id] = saved
        intent.pop('pending_amendment', None)
        event_body = dict(id=identity, command_id=command_id, status=status,
            target=amendment.get('target'), tier_index=amendment.get('tier_index'))
        if message:
            event_body['message'] = message
        if result:
            event_body.update(price=result.get('price'), stop=result.get('stop'),
                take_profit_prices=result.get('take_profit_prices'), revision=result.get('revision'))
        self.event(db, 'live_pending_amend_resolved', event_body)

    def _managed_order(self, intent):
        if not intent.get('pending_amendment'):
            return super()._managed_order(intent)
        try:
            self._resolve_pending_amendment(intent['id'])
        except ExchangeUncertain:
            order = self._read_pending_order(intent)
            if (order.get('state') in ('live', 'partially_filled')
                    and dec(order.get('accFillSz', '0')) > 0):
                # Keep the amend fenced, but let ManagedOrders apply every
                # newly observed partial fill and protect it using the last
                # confirmed terms. If the amend later reads back as applied,
                # update only the remaining pending projection.
                with self.read_transaction() as (_, state):
                    current = copy.deepcopy(state.get('intents', {}).get(intent['id']))
                return super()._managed_order(current or intent)
            raise
        with self.read_transaction() as (_, state):
            current = state.get('intents', {}).get(intent['id']) or {}
            if current.get('pending_amendment'):
                raise ExchangeUncertain('挂单改单仍在回读核对，暂停成交同步')
            updated = copy.deepcopy(current)
        return super()._managed_order(updated or intent)
