"""Recoverable limit fills and scale-ins, using durable protection generations.

Each new fill is merged into the remaining position. A replacement stop is
verified before prior protection is retired. Order state comes only from OKX
receipts; cancellation acknowledgements never prove zero execution.
Source: OKX v5 place order/algo, cancel order and position history contracts.
"""
import copy
from decimal import Decimal
from .policy import (Policy, Rejected, dec, positive, floor_step,
                     normalize_take_profit_overrides, take_profit_targets,
                     resolve_take_profit_targets)
from .okx_execution import ExchangeRejected, ExchangeUncertain, protective_prices, stable_id


_ENTRY_CANCEL_REASONS = frozenset({
    'manual', 'stop_crossed', 'parent_closed', 'position_closed', 'protection_unverified',
    'take_profit_invalidated',
})


class ManagedOrders:
    def _cancel_entry(self, intent, *, reason):
        if reason not in _ENTRY_CANCEL_REASONS:
            raise ValueError('Unknown entry cancellation reason')
        identity = stable_id(intent['id'], 'cancel-entry')
        payload = dict(instId=intent['request']['symbol'], clOrdId=intent['payload']['clOrdId'])
        with self.transaction() as (db, state):
            prior = db.execute('SELECT id FROM exchange_commands WHERE id=?', (identity,)).fetchone()
            self.outbox.prepare(identity, '/api/v5/trade/cancel-order', payload, db=db)
            if not prior:
                # Record the first cause atomically with its durable command.
                # A retry must not rewrite history or invent a legacy cause.
                state['intents'][intent['id']]['cancel_requested'] = dict(reason=reason, time=self.clock())
                self.event(db, 'live_entry_cancel_requested', dict(id=intent['id'], symbol=payload['instId'], reason=reason))
        record = self.outbox.inspect(identity)
        if record['phase'] == 'attempted':
            rows = self.client.get('/api/v5/trade/order', **payload)
            if len(rows) != 1 or rows[0]['state'] not in ('filled', 'canceled'):
                raise ExchangeUncertain('撤单已提交，等待最终成交核对')
            self.outbox.resolve(identity, 'acknowledged', [dict(sCode='0', ordId=rows[0]['ordId'])])
        else:
            self.outbox.dispatch(identity, self.client)

    def _retained_stop_specs(self, root, parent, pos, instrument):
        """Return the current owned protection generation only if its SL covers the merged lot."""
        with self.read_transaction() as (_, state):
            owner = copy.deepcopy(state['intents'].get(root))
        if not owner:
            return None
        specs = (owner.get('protection_specs') or owner.get('owned_active_specs')
            or owner.get('payload', {}).get('attachAlgoOrds') or [])
        stops = [spec for spec in specs if spec.get('slTriggerPx')]
        if len(stops) != 1:
            return None
        try:
            stop = self._algo(stops[0]['attachAlgoClOrdId'], [])
        except ExchangeUncertain:
            # A transient read failure does not prove the verified stop was
            # canceled. Leave the fill unapplied and retry the same readback.
            raise
        except Rejected:
            return None
        direction = parent.get('direction')
        required = dec(pos['remaining']) / dec(instrument['contract_value'])
        trigger = dec(stop.get('slTriggerPx', '0'))
        old_trigger = dec(parent.get('stop', '0'))
        covers_size = ((not owner.get('owned_accounting') and stop.get('closeFraction') == '1')
            or dec(stop.get('sz', '0')) >= required)
        valid = (direction in (-1, 1) and covers_size and stop.get('state') == 'live'
            and stop.get('instId') == pos['symbol'] and stop.get('posSide') == pos['side']
            and stop.get('side') == ('sell' if pos['side'] == 'long' else 'buy')
            and stop.get('slOrdPx') == '-1' and stop.get('slTriggerPxType') == 'last'
            and trigger > 0
            and (trigger >= old_trigger if direction == 1 else trigger <= old_trigger))
        return (owner, copy.deepcopy(specs)) if valid else None

    def _commit_retained_fill(self, key, root, pos, order, total, delta, specs):
        """Commit a TP-invalid fill only after its unchanged owned stop is verified."""
        merging = dict(position=pos, specs=copy.deepcopy(specs),
            generation=stable_id(key, 'retained-fill-' + str(total.normalize())),
            created=self.clock(), filled=str(total), avg=order['avgPx'],
            fee=str(-dec(order['fee'])), delta=str(delta), retain_existing=True)
        with self.transaction() as (_, state):
            state['intents'][key]['merging'] = copy.deepcopy(merging)
            target = next((row for row in state['positions'] if row['id'] == root), None)
            if target is None:
                state['positions'].append(copy.deepcopy(pos))
            else:
                target['protection'] = 'awaiting-exchange'
        self._commit_merge(key, root, merging)

    @staticmethod
    def _decimal_text(value):
        """Serialize money and contract quantities without exponent notation."""
        return format(dec(value).normalize(), 'f')

    def _record_partial_cancel(self, key, order, filled):
        """Persist a terminal partial cancellation before resizing its stop."""
        with self.read_transaction() as (_, state):
            instrument = state['instruments'][order['instId']]
        average = positive(order.get('avgPx'), '成交均价')
        notional = average * filled * dec(instrument['contract_value'])
        filled_text = self._decimal_text(filled)
        with self.transaction() as (_, state):
            current = state['intents'][key]
            needs_sync = (current.get('partial_cancel_sync') != 'verified'
                or current.get('partial_cancel_filled_contracts') != filled_text)
            current.update(partial_cancelled=True,
                filled_notional=self._decimal_text(notional),
                partial_cancel_filled_contracts=filled_text,
                observed_fill={field: order[field] for field in
                    ('ordId', 'accFillSz', 'avgPx', 'fee', 'feeCcy', 'state', 'cTime')},
                error='订单部分成交，余单已撤；止损数量等待交易所回读确认')
            if needs_sync:
                current['partial_cancel_sync'] = 'pending'
                root = current.get('add_to') or key
                position = next((row for row in state['positions'] if row['id'] == root), None)
                if position is not None:
                    position['protection'] = 'awaiting-exchange'
        return needs_sync

    def _sync_partial_cancel_stop(self, intent, order):
        """Resize the active owned stop to the latest owned lot after GTC cancel.

        The durable amend ID is keyed by the active algo and target size. A
        second target is held while any size amend for that algo is ambiguous.
        """
        key = intent['id']
        root = intent.get('add_to') or key
        rows = self.client.get('/api/v5/account/positions')
        with self.read_transaction() as (_, state):
            current = copy.deepcopy(state['intents'][key])
            owner = copy.deepcopy(state['intents'][root])
            position = copy.deepcopy(next((row for row in state['positions'] if row['id'] == root), None))
            instrument = copy.deepcopy(state['instruments'][order['instId']])
        if position is None:
            raise Rejected('部分成交余单已撤，持仓保护归属等待核对')
        if position.get('protection_edit_pending') or any(
                update.get('status') == 'pending'
                for update in owner.get('protection_updates', {}).values()):
            raise ExchangeUncertain('持仓保护修改仍在核对，等待后再同步撤单余量')

        # This read resolves co-owned accounts to the App's own remaining lot.
        owned = self._owned_view(current, rows, instrument)
        if owned is None:
            # The App lot is already flat. The following aggregate pass settles
            # it and retires its existing algos through the normal cleanup path.
            with self.transaction() as (_, state):
                target = next((row for row in state['positions'] if row['id'] == root), None)
                if target is not None:
                    target['remaining'] = '0'
                    target['protection'] = 'awaiting-exchange'
                state['intents'][key]['partial_cancel_sync'] = 'verified'
            return
        if owned.get('mgnMode') != 'cross' or owned.get('instId') != position['symbol'] or owned.get('posSide') != position['side']:
            raise Rejected('部分成交后的自有持仓与止损保护归属不一致')
        if position.get('pos_id') and owned.get('posId') != position['pos_id']:
            raise Rejected('部分成交后的自有持仓编号变化，等待核对')
        remaining = dec(owned['pos']) * dec(instrument['contract_value'])
        contract_value = dec(instrument['contract_value'])
        target_size = remaining / contract_value
        contract_step = dec(instrument['step']) / contract_value
        if remaining <= 0 or floor_step(target_size, contract_step) != target_size:
            raise Rejected('部分成交后的自有剩余数量不能安全映射为止损数量')
        target_text = self._decimal_text(target_size)

        specs = (owner.get('protection_specs') or owner.get('owned_active_specs')
            or owner.get('payload', {}).get('attachAlgoOrds') or [])
        stops = [spec for spec in specs if spec.get('slTriggerPx')]
        if len(stops) != 1:
            raise Rejected('部分成交后的止损标识无法核对')
        stop_spec = stops[0]
        latest_position = dict(position, remaining=str(remaining), pos_id=owned.get('posId'))
        protected = copy.deepcopy(owner)
        if protected.get('aggregate'):
            protected['protection_specs'] = copy.deepcopy(specs)
            active_stop_id = protected['protection_specs'][0].get('attachAlgoClOrdId')
        else:
            protected['payload'] = copy.deepcopy(protected.get('payload') or {})
            protected['payload']['attachAlgoOrds'] = copy.deepcopy(specs)
            active_stop_id = protected['payload']['attachAlgoOrds'][0].get('attachAlgoClOrdId')
        if active_stop_id != stop_spec['attachAlgoClOrdId']:
            raise Rejected('部分成交后的当前止损代次无法核对')
        stop = self._preflight_protection_stop(protected, latest_position, [], instrument)
        current_size = dec(stop.get('sz') or '0')
        if current_size != target_size:
            amend_id = stable_id(stop['algoClOrdId'], 'partial-cancel-size-' + target_text)
            for pending in self.outbox.unresolved():
                payload = pending['payload']
                if (pending['endpoint'] == '/api/v5/trade/amend-algos'
                        and str(payload.get('algoId')) == str(stop['algoId'])
                        and 'newSz' in payload):
                    if pending['id'] != amend_id or dec(payload['newSz']) != target_size:
                        raise ExchangeUncertain('止损数量修改仍在核对，等待原修改回读后再更新')
            with self.transaction() as (_, state):
                state['intents'][key]['partial_cancel_sync'] = 'pending'
                target = next(row for row in state['positions'] if row['id'] == root)
                target.update(remaining=str(remaining), pnl=owned['realizedPnl'],
                    pos_id=owned['posId'], protection='awaiting-exchange')
            stop = self._amend(amend_id, stop, dict(newSz=target_text))
        stop = self._preflight_protection_stop(protected, latest_position, [stop], instrument)
        if dec(stop.get('sz') or '0') != target_size:
            raise Rejected('部分成交后的止损数量等待交易所回读确认')

        with self.transaction() as (_, state):
            owner = state['intents'][root]
            stored = owner.get('protection_specs')
            field = 'protection_specs' if stored else 'owned_active_specs'
            active_specs = copy.deepcopy(owner.get(field) or owner.get('payload', {}).get('attachAlgoOrds') or [])
            active = next((spec for spec in active_specs
                if spec.get('attachAlgoClOrdId') == stop['algoClOrdId']), None)
            if active is None:
                raise Rejected('已回读的止损不属于当前保护代次')
            active['sz'] = target_text
            owner[field] = active_specs
            target = next((row for row in state['positions'] if row['id'] == root), None)
            if target is None:
                raise Rejected('部分成交后的持仓已结束，等待结算核对')
            target.update(remaining=str(remaining), pnl=owned['realizedPnl'],
                pos_id=owned['posId'], protection='awaiting-exchange')
            state['intents'][key]['partial_cancel_sync'] = 'verified'

    def _managed_order(self, intent):
        key = intent['id']
        record = self.outbox.inspect(key)
        if record['phase'] in ('prepared', 'rejected'):
            # Never start an unsent entry from a background recovery.
            with self.transaction() as (db, state):
                if record['phase'] == 'prepared':
                    db.execute("UPDATE exchange_commands SET phase='rejected',receipt=? WHERE id=?", ('{"code":"unsent"}', key))
                current = state['intents'][key]
                current['phase'] = 'rejected'
                self.refund_entry(db, state, current)
                state['pending'] = [x for x in state['pending'] if x['id'] != key]
            return
        rows = self.client.get('/api/v5/trade/order', instId=intent['request']['symbol'], clOrdId=intent['payload']['clOrdId'])
        if len(rows) != 1:
            raise Rejected('等待原订单编号的交易所回执')
        order = rows[0]
        if any(order.get(f) != intent['payload'][f] for f in ('instId', 'clOrdId', 'side', 'posSide')):
            raise Rejected('订单回执与原指令不匹配')
        if record['phase'] == 'attempted':
            self.outbox.resolve(key, 'acknowledged', [dict(sCode='0', ordId=order['ordId'])])
        filled = dec(order['accFillSz'])
        if filled < dec(intent.get('applied_size', '0')) or filled > dec(intent['payload']['sz']):
            raise Rejected('累计成交数量异常，等待核对')
        terminal = order['state'] in ('filled', 'canceled')
        if filled > 0 and order.get('feeCcy') != 'USDT':
            raise Rejected('成交费用币种不匹配，暂停开仓')
        partial_cancelled = order['state'] == 'canceled' and filled > 0
        partial_cancel_needs_sync = False
        if partial_cancelled:
            partial_cancel_needs_sync = self._record_partial_cancel(key, order, filled)
        if filled > dec(intent.get('applied_size', '0')) or intent.get('merging'):
            self._merge_fill(intent, order)
        if partial_cancelled:
            with self.transaction() as (_, state):
                current = state['intents'][key]
                current['phase'] = 'filled'
                current['partial_cancelled'] = True
                if partial_cancel_needs_sync:
                    current['error'] = '订单部分成交，余单已撤；止损数量等待交易所回读确认'
            if partial_cancel_needs_sync:
                self._sync_partial_cancel_stop(intent, order)
        with self.transaction() as (db, state):
            current = state['intents'][key]
            if terminal:
                state['pending'] = [x for x in state['pending'] if x['id'] != key]
                current['phase'] = 'filled' if filled else 'cancelled'
                current['error'] = ('订单部分成交，余单已撤' if partial_cancelled else
                    None if filled else '订单未成交，已取消；本次不消耗开仓次数')
                if not filled:
                    self.refund_entry(db, state, current)
            else:
                current['phase'] = 'partially_filled' if filled else 'pending'
                current['error'] = None
                for pending in state['pending']:
                    if pending['id'] == key:
                        pending['filled_quantity'] = str(filled * dec(state['instruments'][order['instId']]['contract_value']))
                        ratio=(dec(current['payload']['sz'])-filled)/dec(current['payload']['sz'])
                        pending['plan']={**current['plan'],**{field:str(dec(current['plan'][field])*ratio) for field in ('quantity','notional','margin','risk','costs')}}
            # A parent that disappeared cannot silently become a new trade.
            parent = current.get('add_to')
            cancel_reason = None
            if not terminal and parent and not any(x['id'] == parent for x in state['positions']):
                cancel_reason = 'parent_closed'
            if not terminal and not cancel_reason:
                try:
                    q = self.quote(state, order['instId'])
                except Rejected:
                    # Missing market evidence blocks new entries; it does not
                    # invalidate an already accepted GTC order at the exchange.
                    pass
                else:
                    if (dec(q['last']) - dec(current['plan']['stop'])) * (1 if order['posSide'] == 'long' else -1) <= 0:
                        cancel_reason = 'stop_crossed'
        if cancel_reason:
            self._cancel_entry(intent, reason=cancel_reason)

    def _merge_fill(self, intent, order):
        from .scaling import merged_position
        key = intent['id']
        # A position may already be closed by the time the receipt is read.
        # Persist execution evidence independently of any current position.
        with self.transaction() as (_, state):
            state['intents'][key]['observed_fill'] = {field: order[field] for field in
                ('ordId', 'accFillSz', 'avgPx', 'fee', 'feeCcy', 'state', 'cTime')}
        with self.read_transaction() as (_, state):
            current = copy.deepcopy(state['intents'][key])
            instrument = state['instruments'][order['instId']]
            root = current.get('add_to') or key
            parent = next((copy.deepcopy(p) for p in state['positions'] if p['id'] == root), None)
        merging = current.get('merging')
        if merging and merging.get('retain_existing'):
            retained = self._retained_stop_specs(root, parent or merging['position'],
                merging['position'], instrument)
            if retained:
                merging['specs'] = retained[1]
                self._commit_merge(key, root, merging)
                return
            self._emergency_close(merging['position'], instrument)
            raise Rejected('止盈无法重建且原止损不再覆盖持仓，已提交减仓保护')
        if not merging:
            raw_rows = self.client.get('/api/v5/account/positions')
            raw = self._owned_view(current, raw_rows, instrument)
            if raw is None:
                self._recover_flat_fill(current, order, parent, instrument)
                return
            if raw.get('mgnMode') != 'cross':
                raise Rejected('成交后的持仓正在核对，暂停新开仓')
            total, previous = dec(order['accFillSz']), dec(current.get('applied_size', '0'))
            delta = total - previous
            quantity = delta * dec(instrument['contract_value'])
            price = (total * dec(order['avgPx']) - previous * dec(current.get('applied_avg', '0'))) / delta
            fee = -dec(order['fee']) - dec(current.get('applied_fee', '0'))
            policy = Policy.parse(current['policy'])
            actual = dec(raw['pos']) * dec(instrument['contract_value'])
            if not parent:
                if current.get('add_to') or previous:
                    raise Rejected('原持仓已变化，加仓成交等待人工核对')
                if actual != quantity:
                    raise Rejected('实际仓位与本次成交数量不一致')
                risk = quantity * ((price - dec(current['plan']['stop'])) * (1 if order['posSide']=='long' else -1) + price * (dec(policy.fee_rate) + dec(policy.slippage_rate))) + fee
                pos = dict(id=root, symbol=order['instId'], side=order['posSide'], direction=1 if order['posSide']=='long' else -1,
                    quantity=str(quantity), remaining=str(quantity), entry=str(price), stop=current['plan']['stop'], original_stop=current['plan']['stop'],
                    risk=str(risk), margin=str(quantity*price/dec(current['request']['leverage'])),
                    leverage=current['request']['leverage'], margin_mode='cross',
                    entry_fee=str(fee), pnl=order['fee'], breakeven=False, stages=[], opened=int(order['cTime'])/1000,
                    policy=current['policy'], policy_revision=current['policy_revision'], ord_id=order['ordId'], pos_id=raw['posId'], protection='awaiting-exchange')
            else:
                # Reductions while a limit waits must not be added back to the lot.
                base_remaining = actual - quantity
                if not 0 < base_remaining <= dec(parent['remaining']) or raw['posId'] != parent.get('pos_id'):
                    raise Rejected('加仓期间原持仓数量变化尚未核对')
                parent['remaining'] = str(base_remaining)
                pos = dict(parent, **merged_position(parent, quantity, price, fee, policy))
                pos['pnl'] = raw['realizedPnl']
            if abs(dec(raw['avgPx'])-dec(pos['entry'])) > dec(instrument['tick']):
                raise Rejected('加仓均价与交易所回执不一致')
            pos['entry'] = raw['avgPx']
            pos['pos_id'] = raw['posId']
            # Reserve total cash risk, including the actual entry fee, at every fill.
            pos['risk'] = str(actual * ((dec(pos['entry'])-dec(pos['stop']))*pos['direction'] + dec(pos['entry'])*(dec(policy.fee_rate)+dec(policy.slippage_rate))) + dec(pos['entry_fee']))
            budget = min(dec(current['plan'].get('merged_budget', current['plan']['budget'])), dec(state['account_equity'])*dec(policy.risk_fraction))
            if dec(pos['risk']) <= 0 or dec(pos['risk']) > budget:
                self._emergency_close(pos, instrument)
                raise Rejected('合并后的实际风险超出计划，已提交减仓保护')
            liquidation = dec(raw.get('liqPx') or '0')
            if liquidation and (dec(pos['stop'])-liquidation)*pos['direction'] <= 0:
                self._emergency_close(pos,instrument)
                raise Rejected('合并止损超出强平边界，已提交减仓保护')
            if parent and parent.get('protection_edit_pending'):
                if order['state'] not in ('filled','canceled'):
                    self._cancel_entry(current,reason='protection_unverified')
                retained = self._retained_stop_specs(root, parent, pos, instrument)
                if retained:
                    # Keep the observed cumulative fill durable, but leave
                    # applied_size untouched. Once the pending edit is read
                    # back, the normal merge path will rebuild every tier for
                    # the complete quantity under the latest confirmed parent.
                    return
                self._emergency_close(pos,instrument)
                raise Rejected('父仓保护修改尚未回读，已撤销余单并提交平仓保护')
            override_input=current['request'].get('take_profits')
            if parent and (override_input is None or previous > 0):
                override_input=parent.get('take_profit_overrides')
            reviewed_targets=(parent.get('take_profit_prices') if parent and previous > 0
                else current['plan'].get('take_profit_prices'))
            try:
                overrides=normalize_take_profit_overrides(override_input,policy,
                    pos['entry'],pos['side'],instrument['tick'])
                target_prices,frozen=resolve_take_profit_targets(pos['entry'],pos['quantity'],pos['risk'],
                    pos['entry_fee'],policy,pos['side'],instrument['tick'],overrides,reviewed_targets)
            except Rejected as tp_error:
                if order['state'] not in ('filled','canceled'):
                    self._cancel_entry(current,reason='take_profit_invalidated')
                retained = self._retained_stop_specs(root, parent or pos, pos, instrument)
                if retained:
                    # A stale or invalid TP request does not invalidate a
                    # verified stop. Keep the active generation in place and
                    # account for the fill; a later protection readback may
                    # repair the TP ladder without dropping stop coverage.
                    if not pos.get('take_profit_prices'):
                        active_specs=retained[1]
                        pos['take_profit_prices']=[spec.get('tpTriggerPx') for spec in active_specs
                            if spec.get('tpTriggerPx')]
                    if not pos.get('take_profit_overrides'):
                        pos['take_profit_overrides']=list(current['plan'].get('take_profit_overrides') or
                            [None]*len(policy.take_profits))
                    if not pos.get('take_profit_frozen'):
                        pos['take_profit_frozen']=list((parent or {}).get('take_profit_frozen') or
                            [False]*len(policy.take_profits))
                    pos['take_profit_error']=str(tp_error)
                    pos['protection_deferred']='take_profit_invalidated'
                    self._commit_retained_fill(key,root,pos,order,total,delta,retained[1])
                    return
                self._emergency_close(pos,instrument)
                raise Rejected('实际成交均价已使自选止盈失效，已提交撤销剩余委托和平仓保护') from None
            pos['take_profit_overrides']=overrides
            pos['take_profit_prices']=target_prices
            pos['take_profit_frozen']=frozen
            generation = stable_id(key, 'fill-'+str(total.normalize()))
            prices = protective_prices(pos['entry'],pos['quantity'],pos['risk'],pos['entry_fee'],policy,
                pos['side'],instrument['tick'],overrides,resolved_targets=target_prices)
            amounts=[];allocated=Decimal(0)
            for i,(_,fraction) in enumerate(policy.take_profits):
                amount=(actual-allocated if i==len(policy.take_profits)-1 else
                    floor_step(actual*dec(fraction),dec(instrument['step'])))
                amounts.append(amount);allocated+=amount
            specs = [dict(attachAlgoClOrdId=stable_id(generation,'stop'),sz=str(actual/dec(instrument['contract_value'])+(Decimal(0) if current.get('owned_accounting') else dec(current['payload']['sz'])-total)),slTriggerPx=pos['stop'],slOrdPx='-1',slTriggerPxType='last')]
            for i, amount in enumerate(amounts):
                specs.append(dict(attachAlgoClOrdId=stable_id(generation,'tp'+str(i)),sz=str(amount/dec(instrument['contract_value'])),tpTriggerPx=prices['targets'][i],tpOrdPx='-1',tpTriggerPxType='last',disabled=amount<dec(instrument['minimum'])))
            merging = dict(position=pos, specs=specs, generation=generation, created=self.clock(), filled=str(total), avg=order['avgPx'], fee=str(-dec(order['fee'])), delta=str(delta))
            with self.transaction() as (_, state):
                state['intents'][key]['merging'] = merging
                if not any(p['id']==root for p in state['positions']):
                    state['positions'].append(copy.deepcopy(pos))
                else:
                    next(p for p in state['positions'] if p['id']==root)['protection']='awaiting-exchange'
        pos, specs = merging['position'], merging['specs']
        current_positions=self.client.get('/api/v5/account/positions')
        if self._owned_view(current,current_positions,instrument) is None:
            if order['state'] not in ('filled','canceled'):
                self._cancel_entry(current, reason='position_closed')
            self._commit_merge(key,root,merging)
            return
        # Place and read back the new stop first. A timeout never resends it.
        for spec in specs:
            if spec.get('disabled'):
                continue
            identity = spec['attachAlgoClOrdId']
            payload = {k:v for k,v in spec.items() if k not in ('attachAlgoClOrdId','disabled')}
            payload.update(instId=pos['symbol'], tdMode='cross',posSide=pos['side'],side='sell' if pos['side']=='long' else 'buy',ordType='conditional',algoClOrdId=identity)
            self.outbox.prepare(identity, '/api/v5/trade/order-algo',payload)
            record=self.outbox.inspect(identity)
            if record['phase']=='attempted':
                row=self._algo(identity,[])
                self.outbox.resolve(identity,'acknowledged',[dict(sCode='0',algoId=row['algoId'])])
            else:
                self.outbox.dispatch(identity,self.client)
            row=self._algo(identity,[])
            fields=('instId','posSide','side','sz') + (('slTriggerPx','slOrdPx','slTriggerPxType') if 'slTriggerPx' in spec else ('tpTriggerPx','tpOrdPx','tpTriggerPxType'))
            if row['state']!='live' or any(str(row.get(f))!=str(payload[f]) and (f not in ('sz','slTriggerPx','tpTriggerPx') or dec(row.get(f,'0'))!=dec(payload[f])) for f in fields):
                raise Rejected('新的整仓保护尚未核对，保留原保护')
        with self.read_transaction() as (_, state):
            root_intent=state['intents'][root]
            retiring=list(root_intent.get('protection_specs', root_intent['payload']['attachAlgoOrds']))
            retiring+=current['payload']['attachAlgoOrds']
        new_ids={s['attachAlgoClOrdId'] for s in specs}
        for spec in retiring:
            identity=spec['attachAlgoClOrdId']
            if identity in new_ids or spec.get('disabled'):
                continue
            try:
                row=self._algo(identity,[])
            except ExchangeRejected as exc:
                # Attached orders do not exist before the parent fully fills.
                if exc.code=='51603' and order['state']!='filled':
                    continue
                raise
            if row['state']=='live':
                cancel_id=stable_id(merging['generation'],'retire-'+identity)
                self.outbox.prepare(cancel_id,'/api/v5/trade/cancel-algos',[dict(instId=pos['symbol'],algoId=row['algoId'])])
                self.outbox.dispatch(cancel_id,self.client)
                if self._algo(identity,[])['state']=='live':
                    raise Rejected('新保护已生效，等待旧保护撤销核对')
        self._commit_merge(key, root, merging)

    def _recover_flat_fill(self, current, order, parent, instrument):
        """Recover an executed lot already closed before local fill discovery.

        Never infer a zero fill from a missing current position. Close history
        must match the owned lifecycle and cumulative entered contract count.
        """
        if order['state'] not in ('filled', 'canceled'):
            self._cancel_entry(current, reason='position_closed')
            raise Rejected('仓位已归零，等待剩余开仓委托撤销核对')
        if current.get('add_to') and parent is None:
            raise Rejected('原持仓已结束，加仓成交需核对原仓位生命周期')
        key = current['id']
        root = current.get('add_to') or key
        total, previous = dec(order['accFillSz']), dec(current.get('applied_size', '0'))
        delta = total - previous
        with self.read_transaction() as (_, state):
            root_intent = copy.deepcopy(state['intents'][root])
        prior = dec(root_intent.get('total_filled_contracts',
            root_intent['payload']['sz'] if root != key and not root_intent.get('execution_version') else '0'))
        entered = prior + delta
        if current.get('owned_accounting'):
            history = self._owned_history(current)
        else:
            rows = self.client.get('/api/v5/account/positions-history', instType='SWAP', instId=order['instId'], limit='100')
            matching = [row for row in rows if row.get('posSide') == order['posSide']
                and int(row['uTime']) / 1000 >= root_intent['created'] and row.get('type') in ('2', '3', '6')
                and dec(row.get('closeTotalPos', '0')) == entered
                and (not parent or not parent.get('pos_id') or row['posId'] == parent['pos_id'])]
            if len(matching) != 1:
                raise Rejected('成交仓位已归零，等待完整净盈亏结算，暂停新开仓')
            history = matching[0]
        quantity = delta * dec(instrument['contract_value'])
        price = (total * dec(order['avgPx']) - previous * dec(current.get('applied_avg', '0'))) / delta
        fee = -dec(order['fee']) - dec(current.get('applied_fee', '0'))
        if parent:
            pos = copy.deepcopy(parent)
            base = dec(parent['remaining'])
            pos.update(quantity=str(base + quantity),
                entry=str((base * dec(parent['entry']) + quantity * price) / (base + quantity)),
                entry_fee=str(dec(parent['entry_fee']) * base / dec(parent['quantity']) + fee))
        else:
            pos = dict(id=root, symbol=order['instId'], side=order['posSide'],
                direction=1 if order['posSide'] == 'long' else -1,
                quantity=str(quantity), entry=str(price), stop=current['plan']['stop'],
                original_stop=current['plan']['stop'], risk=current['plan']['risk'],
                margin=current['plan']['margin'], leverage=current['request']['leverage'],
                margin_mode='cross', entry_fee=str(-dec(order['fee'])), pnl=order['fee'],
                breakeven=False, stages=[], opened=int(order['cTime']) / 1000,
                policy=current['policy'], policy_revision=current['policy_revision'], ord_id=order['ordId'])
        if history.get('openAvgPx'):
            pos['entry'] = history['openAvgPx']
        policy = Policy.parse(current['policy'])
        pos['margin'] = str(dec(pos['quantity']) * dec(pos['entry']) / pos['leverage'])
        cash_risk = dec(pos['quantity']) * ((dec(pos['entry']) - dec(pos['stop'])) * pos['direction']
            + dec(pos['entry']) * (dec(policy.fee_rate) + dec(policy.slippage_rate))) + dec(pos['entry_fee'])
        # A non-positive risk basis cannot produce a meaningful net-R statistic.
        # Settlement still uses the complete exchange PnL, never a fabricated R.
        pos['risk'] = str(max(Decimal(0), cash_risk))
        override_input=current['request'].get('take_profits')
        previous_fill=dec(current.get('applied_size','0'))
        if parent and (override_input is None or previous_fill > 0):
            override_input=parent.get('take_profit_overrides')
        try:
            overrides=normalize_take_profit_overrides(override_input,policy,
                current['plan']['entry'],pos['side'],instrument['tick'])
        except Rejected:
            overrides=[None]*len(policy.take_profits)
        active_prices=(parent.get('take_profit_prices') if parent and previous_fill > 0
            else current['plan'].get('take_profit_prices'))
        if active_prices is None:
            try:
                active_prices=take_profit_targets(current['plan']['entry'],current['plan']['quantity'],
                    current['plan']['risk'],dec(current['plan']['entry'])*dec(current['plan']['quantity'])*dec(policy.fee_rate),
                    policy,pos['side'],instrument['tick'],overrides)
            except Rejected:
                active_prices=[]
        pos['take_profit_overrides']=overrides
        pos['take_profit_prices']=active_prices
        pos['take_profit_frozen']=(parent.get('take_profit_frozen') if parent and previous_fill > 0
            else [False]*len(policy.take_profits))
        pos.update(remaining='0', pos_id=history['posId'], protection='awaiting-exchange')
        # Keep every owned protection ID until _settle has verified cleanup.
        specs = {s['attachAlgoClOrdId']: s for s in
            root_intent['payload']['attachAlgoOrds'] + root_intent.get('protection_specs', []) + current['payload']['attachAlgoOrds']}
        with self.transaction() as (db, state):
            live = state['intents'][key]
            if dec(live.get('applied_size', '0')) >= total:
                return
            live.update(applied_size=str(total), applied_avg=order['avgPx'], applied_fee=str(-dec(order['fee'])))
            state['pending'] = [p for p in state['pending'] if p['id'] != key]
            state['intents'][root].update(aggregate=True, total_filled_contracts=str(entered), protection_specs=list(specs.values()))
            target = next((p for p in state['positions'] if p['id'] == root), None)
            if target is None:
                state['positions'].append(pos)
            else:
                target.update(pos)
            self.event(db, 'live_flat_fill_recovered', dict(id=root, order=key, filled=str(total)))

    def _commit_merge(self, key, root, merging):
        pos,specs=merging['position'],merging['specs']
        with self.transaction() as (db, state):
            current=state['intents'][key]
            if not current.get('merging'):
                return
            root_intent=state['intents'][root]
            root_intent['aggregate']=True
            old_specs = root_intent.get('protection_history', []) + root_intent.get('protection_specs', root_intent['payload']['attachAlgoOrds'])
            root_intent['protection_history'] = list({s['attachAlgoClOrdId']:s for s in old_specs}.values())
            root_intent['protection_specs']=specs
            root_intent['protection_generation']=merging['generation']
            root_intent['total_filled_contracts']=str(dec(root_intent.get('total_filled_contracts', root_intent['payload']['sz'] if root!=key and not root_intent.get('execution_version') else '0'))+dec(merging['delta']))
            root_intent['plan']['budget']=str(max(dec(root_intent['plan']['budget']),dec(current['plan'].get('merged_budget',current['plan']['budget']))))
            current.update(applied_size=merging['filled'],applied_avg=merging['avg'],applied_fee=merging['fee'])
            current.pop('merging',None)
            target=next(p for p in state['positions'] if p['id']==root)
            target.update(pos, protection='awaiting-exchange')
            self.event(db,'live_position_rebased',dict(id=root,order=key,quantity=pos['quantity'],entry=pos['entry'],stop=pos['stop'],risk=pos['risk']))

    def _aggregate_position(self, intent, raw_positions, algos):
        with self.read_transaction() as (_,state):
            pos=next((copy.deepcopy(x) for x in state['positions'] if x['id']==intent['id']),None)
            instrument=state['instruments'][intent['request']['symbol']]
        if not pos:
            return
        raw=self._owned_view(intent,raw_positions,instrument)
        protected=copy.deepcopy(intent)
        protected['payload']['attachAlgoOrds']=intent['protection_specs']
        protected['payload']['sz']=intent['total_filled_contracts']
        if raw is None:
            with self.read_transaction() as (_,state):
                pending=[state['intents'][p['id']] for p in state['pending'] if p['symbol']==pos['symbol']]
            if pending:
                for pending_intent in pending:
                    self._cancel_entry(pending_intent, reason='position_closed')
                raise Rejected('仓位已归零，等待剩余开仓委托撤销')
            self._settle(protected,pos,algos)
            return
        remaining=dec(raw['pos'])*dec(instrument['contract_value'])
        if remaining>dec(pos['remaining']) or abs(dec(raw['avgPx'])-dec(pos['entry']))>dec(instrument['tick']) or raw.get('mgnMode')!='cross':
            raise Rejected('仓位与已核对成交不一致，暂停开仓')
        with self.transaction() as (_,state):
            target=next(x for x in state['positions'] if x['id']==pos['id'])
            target.update(remaining=str(remaining),pnl=raw['realizedPnl'])
            pos=copy.deepcopy(target)
        self._protect(protected,pos,algos,instrument)
