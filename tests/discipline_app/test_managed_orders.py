"""GTC and scale-in lifecycle acceptance with a local stateful exchange."""
import copy
import uuid
from decimal import Decimal as D
import pytest
from test_live_book import Exchange, quote, ticket, enter
from yoyo.discipline_app.live_book import LiveBook
from yoyo.discipline_app.okx_execution import ExchangeUncertain, stable_id
from yoyo.discipline_app.policy import Policy, Rejected


class ManagedExchange(Exchange):
    def __init__(self, clock):
        super().__init__(clock)
        self.algo_timeout=False
        self.amend_timeout_sizes=set()
        self.fills=[]
        self.next_bill=1
    def get(self,path,**params):
        if path.endswith('/fills-history'):
            return copy.deepcopy([row for row in self.fills if row['ordId']==params.get('ordId')])
        return super().get(path,**params)
    def post(self,path,payload):
        if path.endswith('/order') and payload.get('attachAlgoOrds'):
            previous=copy.deepcopy(self.positions)
            if payload['ordType']=='limit':
                self.writes.append((path,copy.deepcopy(payload)))
                row=dict(payload,ordId=str(len(self.orders)+1),state='live',accFillSz='0',avgPx='',fee='0',feeCcy='USDT',cTime=str(int(self.clock()*1000)))
                self.orders[row['clOrdId']]=row
                return [dict(sCode='0',ordId=row['ordId'])]
            result=super().post(path,payload)
            if previous:
                old=previous[0];new=self.positions[-1]
                old['avgPx']=str((D(old['avgPx'])*D(old['pos'])+D(new['avgPx'])*D(new['pos']))/(D(old['pos'])+D(new['pos'])))
                old['pos']=str(D(old['pos'])+D(new['pos']));old['realizedPnl']=str(D(old['realizedPnl'])+D(new['realizedPnl']))
                self.positions=[old]
            return result
        if path.endswith('/order-algo'):
            self.writes.append((path,copy.deepcopy(payload)))
            row=dict(payload,algoId=str(len(self.algos)+1),state='live')
            self.algos[row['algoClOrdId']]=row
            if self.algo_timeout:
                self.algo_timeout=False
                raise ExchangeUncertain('fixture timeout after stop accepted')
            return [dict(sCode='0',algoId=row['algoId'])]
        if path.endswith('/amend-algos'):
            result=super().post(path,payload)
            if 'newSz' in payload:
                row=next(x for x in self.algos.values() if x['algoId']==payload['algoId'])
                row['sz']=payload['newSz']
                if payload['newSz'] in self.amend_timeout_sizes:
                    self.amend_timeout_sizes.remove(payload['newSz'])
                    raise ExchangeUncertain('fixture timeout after stop size accepted')
            return result
        if path.endswith('/cancel-order'):
            self.writes.append((path,copy.deepcopy(payload)))
            row=self.orders[payload['clOrdId']]
            row['state']='canceled'
            return [dict(sCode='0',ordId=row['ordId'])]
        return super().post(path,payload)
    def fill(self,cl_id,size,price='100'):
        row=self.orders[cl_id];previous=D(row['accFillSz']);size=D(size);px=D(price)
        increment=size-previous
        average=(previous*D(row['avgPx'] or '0')+(size-previous)*px)/size
        fill_fee=-increment*D('.01')*px*D('.0005')
        self.fills.append(dict(instId=row['instId'],ordId=row['ordId'],posSide=row['posSide'],side=row['side'],
            fillSz=str(increment),fillPx=str(px),fee=str(fill_fee),feeCcy='USDT',
            fillTime=str(int(self.clock()*1000)),tradeId=str(self.next_bill),billId=str(self.next_bill)))
        self.next_bill+=1
        total_fee=sum((D(fill['fee']) for fill in self.fills if fill['ordId']==row['ordId']),D(0))
        row.update(accFillSz=str(size),avgPx=str(average),fee=str(total_fee),state='filled' if size==D(row['sz']) else 'partially_filled')
        if self.positions:
            pos=self.positions[0];total=D(pos['pos'])+(size-previous)
            pos['avgPx']=str((D(pos['avgPx'])*D(pos['pos'])+px*(size-previous))/total);pos['pos']=str(total)
        else:
            pos=dict(instId=row['instId'],posSide=row['posSide'],pos=str(size-previous),mgnMode='cross',avgPx=price,posId='pos-1',realizedPnl=row['fee']);self.positions=[pos]
        if row['state']=='filled':
            for spec in row['attachAlgoOrds']:
                self.algos[spec['attachAlgoClOrdId']]=dict(spec,algoClOrdId=spec['attachAlgoClOrdId'],algoId=str(len(self.algos)+1),state='live',instId=row['instId'],posSide=row['posSide'],side='sell',sz=spec.get('sz',row['sz']))


@pytest.fixture
def managed(tmp_path):
    now=[1792332000.0];clock=lambda:now[0]
    ex=ManagedExchange(clock);book=LiveBook(tmp_path/'book.db',ex,clock,initial_policy=Policy())
    quote(book);assert book.reconcile()
    return book,ex,now


def test_gtc_waits_and_zero_fill_cancel_refunds_once(managed):
    book,ex,_=managed
    result,key,_=enter(book,ticket(kind='limit',price='99'))
    assert result['status']=='pending'
    assert list(ex.orders.values())[0]['ordType']=='limit'
    assert book.snapshot()['daily']['entries']==1
    assert book.cancel(uuid.uuid4().hex,key)['status']=='cancelled'
    assert book.snapshot()['daily']['entries']==0
    book.cancel(uuid.uuid4().hex,key);book.reconcile()
    assert book.snapshot()['daily']['entries']==0
    assert len([x for x in ex.writes if x[0].endswith('cancel-order')])==1
    events = [e for e in book.events() if e['kind'] == 'live_entry_cancel_requested']
    assert len(events) == 1 and events[0]['body']['reason'] == 'manual'


def test_market_auto_tp_can_recalculate_after_one_tick_without_manual_override(managed):
    book,_,_=managed
    request=ticket()
    reviewed=book.preview(request)
    quote(book,'100.01')
    recalculated=book.preview(request)
    assert reviewed['plan']['take_profit_prices'] != recalculated['plan']['take_profit_prices']
    receipt=book.enter(uuid.uuid4().hex,request,reviewed['policy_revision'],reviewed['preview_id'],True)
    assert receipt['status']=='filled'


@pytest.mark.parametrize('failure', ['missing', 'stale', 'future', 'restart'])
def test_resting_limit_survives_unavailable_quotes(managed, failure):
    book, ex, now = managed
    _, key, _ = enter(book, ticket(kind='limit', price='99'))
    order = next(iter(ex.orders.values()))
    before = len(ex.writes)
    if failure == 'missing':
        with book.transaction() as (_, state):
            state['quotes'].clear()
    elif failure == 'future':
        with book.transaction() as (_, state):
            state['quotes']['BTC-USDT-SWAP']['time'] = now[0] + 1
    else:
        now[0] += 16
        book.market_failed('Synthetic unavailable public feed')
        if failure == 'restart':
            book = LiveBook(book.path, ex, lambda: now[0])
    for _ in range(3):
        assert book.reconcile(), book.snapshot()['private_error']
    assert len(ex.writes) == before
    assert order['state'] == 'live'
    assert [p['id'] for p in book.snapshot()['pending']] == [key]
    assert book.snapshot()['daily']['entries'] == 1
    # A missing feed still prevents new entries without canceling accepted ones.
    with pytest.raises(Rejected, match='行情'):
        if failure == 'future':
            book.quote(book.snapshot(), 'BTC-USDT-SWAP')
        else:
            book.preview(ticket(symbol='ETH-USDT-SWAP'))
    quote(book)
    assert book.reconcile()
    assert order['state'] == 'live' and len(ex.writes) == before


def test_partially_filled_limit_keeps_remainder_and_stop_when_quote_stales(managed):
    book, ex, now = managed
    _, key, _ = enter(book, ticket(kind='limit', price='100'))
    order = next(iter(ex.orders.values()))
    ex.fill(order['clOrdId'], '10')
    assert book.reconcile()
    before = len(ex.writes)
    now[0] += 16
    # Price-based breakeven management still waits for fresh market evidence.
    assert not book.reconcile()
    assert '行情' in book.snapshot()['private_error']
    assert len(ex.writes) == before
    assert order['state'] == 'partially_filled'
    assert book.snapshot()['pending'][0]['id'] == key
    assert all(a['state'] == 'live' for a in ex.algos.values())
    quote(book)
    assert book.reconcile()
    assert book.snapshot()['positions'][0]['protection'] == 'exchange-verified'


@pytest.mark.parametrize(('side', 'price', 'stop'), [('long', '99', '95'), ('short', '101', '105')])
def test_only_fresh_stop_cross_cancels_and_final_receipt_refunds(managed, side, price, stop):
    book, ex, now = managed
    _, key, _ = enter(book, ticket(kind='limit', side=side, price=price, stop=stop))
    order = next(iter(ex.orders.values()))
    before = len(ex.writes)
    # Even a crossed price cannot authorize cancellation when its timestamp is stale.
    now[0] += 16
    with book.transaction() as (_, state):
        state['quotes']['BTC-USDT-SWAP']['last'] = stop
    assert book.reconcile()
    assert order['state'] == 'live' and len(ex.writes) == before
    quote(book, stop)
    assert book.reconcile()
    assert order['state'] == 'canceled'
    # The cancel acknowledgement is not yet a terminal execution receipt.
    assert book.snapshot()['pending'][0]['id'] == key
    assert book.snapshot()['daily']['entries'] == 1
    reopened = LiveBook(book.path, ex, lambda: now[0])
    assert reopened.reconcile()
    assert not reopened.snapshot()['pending']
    assert reopened.snapshot()['daily']['entries'] == 0
    # A later manual retry must retain the original automatic cause.
    reopened.cancel(uuid.uuid4().hex, key)
    assert len(ex.writes) == before + 1
    events = [e for e in reopened.events() if e['kind'] == 'live_entry_cancel_requested']
    assert len(events) == 1 and events[0]['body']['reason'] == 'stop_crossed'
    with reopened.read_transaction() as (_, state):
        assert state['intents'][key]['cancel_requested']['reason'] == 'stop_crossed'


def test_missing_parent_still_cancels_scale_in_without_quote(managed):
    book, ex, _ = managed
    _, root, _ = enter(book)
    _, key, _ = enter(book, ticket(kind='limit', price='99'))
    with book.transaction() as (_, state):
        assert state['intents'][key]['add_to'] == root
        state['positions'].clear()
        state['quotes'].clear()
        intent = copy.deepcopy(state['intents'][key])
    book._managed_order(intent)
    assert ex.orders[intent['payload']['clOrdId']]['state'] == 'canceled'
    events = [e for e in book.events() if e['kind'] == 'live_entry_cancel_requested']
    assert len(events) == 1 and events[0]['body']['reason'] == 'parent_closed'


def test_legacy_cancel_retry_does_not_invent_a_reason(managed):
    book, ex, _ = managed
    _, key, _ = enter(book, ticket(kind='limit', price='99'))
    with book.read_transaction() as (_, state):
        intent = state['intents'][key]
    command = stable_id(key, 'cancel-entry')
    book.outbox.prepare(command, '/api/v5/trade/cancel-order',
        dict(instId=intent['request']['symbol'], clOrdId=intent['payload']['clOrdId']))
    book.outbox.dispatch(command, ex)
    book.cancel(uuid.uuid4().hex, key)
    with book.read_transaction() as (_, state):
        assert 'cancel_requested' not in state['intents'][key]
    assert not any(e['kind'] == 'live_entry_cancel_requested' for e in book.events())


def test_partial_gtc_has_stop_then_final_fill_rebases_once(managed):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()));half=D(order['sz'])//2
    ex.fill(order['clOrdId'],half)
    assert book.reconcile(),book.snapshot()['private_error']
    pos=book.snapshot()['positions'][0]
    assert D(pos['remaining'])==half*D('.01')
    assert pos['protection']=='exchange-verified'
    assert book.snapshot()['pending']
    assert book.snapshot()['daily']['entries']==1
    ex.fill(order['clOrdId'],order['sz'])
    assert book.reconcile(),book.snapshot()['private_error']
    assert len(book.snapshot()['positions'])==1
    assert not book.snapshot()['pending']
    assert D(book.snapshot()['positions'][0]['quantity'])==D(order['sz'])*D('.01')
    count=len(ex.writes);assert book.reconcile();assert len(ex.writes)==count


def test_partial_gtc_preserves_custom_tp_and_rebuilds_automatic_tier(managed):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100',take_profits=[None,'120']))
    order=next(iter(ex.orders.values()))
    half=D(order['sz'])//2
    ex.fill(order['clOrdId'],half)
    assert book.reconcile(),book.snapshot()['private_error']
    pos=book.snapshot()['positions'][0]
    assert pos['take_profit_overrides']==[None,'120']
    assert pos['take_profit_prices'][1]=='120'
    live_targets=[row for row in ex.algos.values() if row['state']=='live' and 'tpTriggerPx' in row]
    assert len(live_targets)==2
    assert D(live_targets[1]['tpTriggerPx'])==D('120')

    ex.fill(order['clOrdId'],order['sz'])
    assert book.reconcile(),book.snapshot()['private_error']
    final=book.snapshot()['positions'][0]
    assert not book.snapshot()['pending']
    assert final['take_profit_overrides']==[None,'120']
    assert final['take_profit_prices'][1]=='120'
    assert len([row for row in ex.algos.values() if row['state']=='live' and 'tpTriggerPx' in row])==2


def test_partial_fill_freezes_reviewed_auto_tier_when_actual_price_would_cross_custom_tp(managed):
    book,ex,_=managed
    request=ticket(kind='limit',price='100')
    automatic=book.preview(request)['plan']['take_profit_prices']
    custom=str(D(automatic[0])+D('.50'))
    request['take_profits']=[None,custom]
    _,_,preview=enter(book,request)
    reviewed=preview['plan']['take_profit_prices']
    order=next(iter(ex.orders.values()))
    half=D(order['sz'])//2
    ex.fill(order['clOrdId'],half,price='101')
    assert book.reconcile(),book.snapshot()['private_error']
    position=book.snapshot()['positions'][0]
    assert position['take_profit_prices']==reviewed
    assert position['take_profit_overrides']==[None,custom]
    assert position['take_profit_frozen']==[True,False]


def test_later_fill_inherits_verified_position_page_stop_and_tp_edit(managed):
    book,ex,_=managed
    request=ticket(kind='limit',price='100',take_profits=[None,'120'])
    _,root,_=enter(book,request)
    order=next(iter(ex.orders.values()))
    half=D(order['sz'])//2
    ex.fill(order['clOrdId'],half)
    assert book.reconcile(),book.snapshot()['private_error']

    changed=book.change_protection(uuid.uuid4().hex,root,stop='96',take_profits=[None,'118'])
    assert changed['status']=='verified'
    edited=book.snapshot()['positions'][0]
    assert edited['stop']=='96' and edited['take_profit_overrides']==[None,'118']
    assert not edited['protection_edit_pending']

    ex.fill(order['clOrdId'],order['sz'])
    assert book.reconcile(),book.snapshot()['private_error']
    final=book.snapshot()['positions'][0]
    assert final['stop']=='96'
    assert final['take_profit_overrides']==[None,'118']
    assert final['take_profit_prices'][1]=='118'
    active= [row for row in ex.algos.values() if row['state']=='live']
    assert any('slTriggerPx' in row and D(row['slTriggerPx'])==D('96') for row in active)
    assert any('tpTriggerPx' in row and D(row['tpTriggerPx'])==D('118') for row in active)


def test_fill_during_unresolved_parent_protection_edit_keeps_full_stop_without_closing(managed):
    book,ex,_=managed
    _,root,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()))
    half=D(order['sz'])//2
    ex.fill(order['clOrdId'],half)
    assert book.reconcile(),book.snapshot()['private_error']
    with book.transaction() as (_,state):
        next(row for row in state['positions'] if row['id']==root)['protection_edit_pending']=True
        pending_spec=state['intents'][root]['protection_specs'][2]
        pending_algo=ex.algos[pending_spec['attachAlgoClOrdId']]
        desired=str(D(pending_algo['tpTriggerPx'])+D('.01'))
        state['intents'][root]['protection_updates']={'pending-edit':{
            'status':'pending','fields':{'tp1':{'status':'pending',
                'command_id':'pending-tp-amend-command',
                'algo_cl_ord_id':pending_algo['algoClOrdId'],
                'algo_id':pending_algo['algoId'],
                'desired':desired}}}}
    book.outbox.prepare('pending-tp-amend-command','/api/v5/trade/amend-algos',{
        'instId':pending_algo['instId'],'algoId':pending_algo['algoId'],
        'reqId':'pending-tp-amend','cxlOnFail':False,
        'newTpTriggerPx':desired,'newTpOrdPx':'-1'})
    with book.transaction() as (db,_):
        db.execute("UPDATE exchange_commands SET phase='attempted' WHERE id=?",
            ('pending-tp-amend-command',))
    before=len([row for path,row in ex.writes if path.endswith('/order-algo')])
    ex.fill(order['clOrdId'],order['sz'])
    book.reconcile()
    algo_writes=[row for path,row in ex.writes if path.endswith('/order-algo')]
    assert len(algo_writes)==before
    assert not any(row.get('ordType')=='market' for path,row in ex.writes if path.endswith('/order'))
    position=book.snapshot()['positions'][0]
    assert D(position['quantity'])==half*D('.01')
    assert position['protection_edit_pending'] is True
    stop=next(row for row in ex.algos.values() if row.get('slTriggerPx') and row['state']=='live')
    assert D(stop['sz'])>=D(order['sz'])
    with book.read_transaction() as (_,state):
        deferred=state['intents'][root]
    assert D(deferred['applied_size'])==half
    assert D(deferred['observed_fill']['accFillSz'])==D(order['sz'])

    with book.transaction() as (_,state):
        position=next(row for row in state['positions'] if row['id']==root)
        position['protection_edit_pending']=False
        state['intents'][root]['protection_updates']['pending-edit']['status']='verified'
        state['intents'][root]['protection_updates']['pending-edit']['fields']['tp1']['status']='verified'
    assert book.reconcile(),book.snapshot()['private_error']
    final=book.snapshot()['positions'][0]
    assert D(final['quantity'])==D(order['sz'])*D('.01')
    assert D(final['remaining'])==D(final['quantity'])
    active=[row for row in ex.algos.values() if row['state']=='live']
    assert sum((D(row['sz']) for row in active if row.get('tpTriggerPx')),D(0))==D(order['sz'])
    assert not any(row.get('ordType')=='market' for path,row in ex.writes if path.endswith('/order'))


def test_invalid_tp_rebase_retains_a_verified_full_position_stop(managed):
    book,ex,_=managed
    request=ticket(kind='limit',price='100')
    _,root,_=enter(book,request)
    order=next(iter(ex.orders.values()))
    half=D(order['sz'])//2
    ex.fill(order['clOrdId'],half,price='98')
    quote(book,'98')
    assert book.reconcile(),book.snapshot()['private_error']
    assert book.change_protection(uuid.uuid4().hex,root,take_profits=['98.50',None])['status']=='verified'
    active_before=len([row for path,row in ex.writes if path.endswith('/order-algo')])

    # A later fill at the accepted limit raises the aggregate entry past the
    # owner-confirmed TP. The stop already covers the full order quantity.
    ex.fill(order['clOrdId'],order['sz'],price='100')
    book.reconcile()

    assert not any(row.get('ordType')=='market' for path,row in ex.writes if path.endswith('/order'))
    assert len([row for path,row in ex.writes if path.endswith('/order-algo')])==active_before
    position=book.snapshot()['positions'][0]
    assert position['id']==root
    assert D(position['quantity'])==D(order['sz'])*D('.01')
    assert D(position['entry'])>D(position['take_profit_overrides'][0])
    assert position['protection_deferred']=='take_profit_invalidated'
    assert not position['protection_editable']
    stop=next(row for row in ex.algos.values() if row.get('slTriggerPx') and row['state']=='live')
    assert D(stop['sz'])>=D(order['sz'])
    with book.read_transaction() as (_,state):
        intent=state['intents'][root]
    assert D(intent['applied_size'])==D(order['sz'])


def test_scale_in_replaces_protection_only_after_new_stop_is_verified(managed):
    book,ex,_=managed
    _,root,_=enter(book)
    old=book.snapshot()['positions'][0]
    _,child,_=enter(book)
    state=book.snapshot()
    assert not state['private_error'],state['private_error']
    assert len(state['positions'])==1 and state['positions'][0]['id']==root
    assert D(state['positions'][0]['quantity'])>D(old['quantity'])
    assert state['positions'][0]['stop']==old['stop']
    assert D(state['positions'][0]['risk'])<=D(state['equity'])*D('.05')
    assert state['daily']['entries']==2
    new_stop=next(i for i,(path,payload) in enumerate(ex.writes) if path.endswith('order-algo') and 'slTriggerPx' in payload)
    cancel=next(i for i,(path,_) in enumerate(ex.writes) if path.endswith('cancel-algos'))
    assert new_stop<cancel
    count=len(ex.writes);assert book.reconcile();assert len(ex.writes)==count


def test_ambiguous_replacement_stop_is_not_sent_twice(managed):
    book,ex,_=managed
    enter(book);ex.algo_timeout=True
    result,_,_=enter(book)
    assert book.snapshot()['private_error']
    assert book.reconcile(),book.snapshot()['private_error']
    stops=[p for path,p in ex.writes if path.endswith('order-algo') and 'slTriggerPx' in p]
    assert len(stops)==1
    assert book.snapshot()['positions'][0]['protection']=='exchange-verified'


def test_partial_cancel_does_not_refund_opening(managed):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()));ex.fill(order['clOrdId'],'10')
    assert book.reconcile(),book.snapshot()['private_error']
    book.cancel(uuid.uuid4().hex,key)
    assert book.snapshot()['daily']['entries']==1
    assert len(book.snapshot()['positions'])==1


def test_restart_recovers_ambiguous_generation_and_keeps_one_position(managed):
    book,ex,now=managed
    _,root,_=enter(book);ex.algo_timeout=True
    _,child,_=enter(book)
    reopened=LiveBook(book.path,ex,lambda:now[0])
    assert reopened.reconcile(),reopened.snapshot()['private_error']
    assert len(reopened.snapshot()['positions'])==1
    assert reopened.snapshot()['positions'][0]['id']==root
    assert len([p for path,p in ex.writes if path.endswith('order-algo') and 'slTriggerPx' in p])==1


def test_merged_close_settles_once_with_total_entered_contracts(managed):
    book,ex,now=managed
    _,root,_=enter(book);enter(book)
    total=sum(D(o['sz']) for o in ex.orders.values() if o.get('attachAlgoOrds'))
    ex.positions=[]
    ex.history=[dict(instId='BTC-USDT-SWAP',posSide='long',posId='pos-1',type='2',uTime=str(int(now[0]*1000)),closeTotalPos=str(total),realizedPnl='3',fee='-.1')]
    for _ in range(5):book.reconcile()
    assert not book.snapshot()['positions']
    assert len(book.snapshot()['closed'])==1
    assert book.snapshot()['discipline']['entries_bonus']==1
    book.reconcile()
    assert book.snapshot()['discipline']['entries_bonus']==1


def test_partial_fill_stop_covers_remaining_limit_quantity(managed):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()));ex.fill(order['clOrdId'],'10')
    assert book.reconcile(),book.snapshot()['private_error']
    stop=next(row for row in ex.algos.values() if row.get('slTriggerPx') and row['state']=='live')
    assert D(stop['sz'])==D(order['sz'])
    pending=book.snapshot()['pending'][0]
    assert D(pending['plan']['quantity'])==(D(order['sz'])-10)*D('.01')


def test_terminal_partial_cancel_resizes_stop_and_records_filled_notional(managed):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()))
    filled=D(order['sz'])/2
    ex.fill(order['clOrdId'],str(filled))
    order['state']='canceled'

    assert book.reconcile(),book.snapshot()['private_error']

    stop=next(row for row in ex.algos.values() if row.get('slTriggerPx'))
    assert D(stop['sz'])==filled
    assert not book.snapshot()['pending']
    assert book.snapshot()['positions'][0]['protection']=='exchange-verified'
    with book.read_transaction() as (_,state):
        intent=state['intents'][key]
    assert intent['phase']=='filled'
    assert intent['partial_cancelled'] is True
    assert D(intent['filled_notional'])==D(order['avgPx'])*filled*D('.01')
    assert '部分成交' in intent['error'] and '余单已撤' in intent['error']
    amendments=[payload for path,payload in ex.writes if path.endswith('amend-algos') and 'newSz' in payload]
    assert len(amendments)==1 and D(amendments[0]['newSz'])==filled
    count=len(ex.writes)
    assert book.reconcile() and len(ex.writes)==count


def test_cancel_after_observed_partial_fill_resizes_stop(managed):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()))
    filled=D(order['sz'])/2
    ex.fill(order['clOrdId'],str(filled))
    assert book.reconcile(),book.snapshot()['private_error']
    initial_stop=next(row for row in ex.algos.values() if row.get('slTriggerPx'))
    assert D(initial_stop['sz'])==D(order['sz'])

    result=book.cancel(uuid.uuid4().hex,key)

    assert result['status']=='filled'
    stop=next(row for row in ex.algos.values() if row.get('slTriggerPx') and row['state']=='live')
    assert D(stop['sz'])==filled
    assert book.snapshot()['positions'][0]['protection']=='exchange-verified'
    assert not book.snapshot()['pending']
    assert book.snapshot()['daily']['entries']==1


def test_ambiguous_partial_cancel_stop_amend_survives_restart_without_resend(managed):
    book,ex,now=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()))
    filled=D(order['sz'])/2
    ex.fill(order['clOrdId'],str(filled))
    order['state']='canceled'
    ex.amend_timeout_sizes.add(str(filled))

    assert not book.reconcile()
    assert book.snapshot()['positions'][0]['protection']=='awaiting-exchange'
    assert book.snapshot()['pending'][0]['id']==key
    with book.read_transaction() as (_,state):
        intent=state['intents'][key]
        assert intent['phase']=='filled' and intent['partial_cancelled'] is True
        assert intent['partial_cancel_sync']=='pending'
    attempts=[payload for path,payload in ex.writes if path.endswith('amend-algos') and 'newSz' in payload]
    assert len(attempts)==1

    reopened=LiveBook(book.path,ex,lambda:now[0])
    assert reopened.reconcile(),reopened.snapshot()['private_error']
    assert not reopened.snapshot()['pending']
    assert reopened.snapshot()['positions'][0]['protection']=='exchange-verified'
    attempts=[payload for path,payload in ex.writes if path.endswith('amend-algos') and 'newSz' in payload]
    assert len(attempts)==1


def test_verified_partial_cancel_does_not_shrink_later_scale_in_protection(managed):
    book,ex,_=managed
    _,root,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()))
    filled=D(order['sz'])/2
    ex.fill(order['clOrdId'],str(filled))
    assert book.reconcile(),book.snapshot()['private_error']
    book.cancel(uuid.uuid4().hex,root)
    before=book.snapshot()['positions'][0]
    stop=next(row for row in ex.algos.values() if row.get('slTriggerPx') and row['state']=='live')
    assert D(stop['sz'])==filled

    _,child,_=enter(book)
    after=book.snapshot()['positions'][0]
    active_stop=next(row for row in ex.algos.values() if row.get('slTriggerPx') and row['state']=='live')
    assert D(after['remaining'])>D(before['remaining'])
    assert D(active_stop['sz'])==D(after['remaining'])/D('.01')
    count=len(ex.writes)
    assert book.reconcile() and len(ex.writes)==count
    with book.read_transaction() as (_,state):
        assert state['intents'][root]['partial_cancel_sync']=='verified'
        assert state['intents'][child]['add_to']==root


def test_partial_cancel_shared_position_resizes_only_owned_stop(managed):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    # This fixture begins with the exchange position already co-owned, so the
    # app must use its fill ledger instead of attributing the whole hedge lot.
    with book.transaction() as (_,state):
        state['intents'][key]['owned_accounting']=True
    order=next(iter(ex.orders.values()))
    filled=D(order['sz'])/2
    ex.fill(order['clOrdId'],str(filled))
    ex.positions[0]['pos']=str(D(ex.positions[0]['pos'])+D('40'))
    order['state']='canceled'

    assert book.reconcile(),book.snapshot()['private_error']

    stop=next(row for row in ex.algos.values() if row.get('slTriggerPx') and row['state']=='live')
    assert D(stop['sz'])==filled
    assert D(ex.positions[0]['pos'])==filled+D('40')
    with book.read_transaction() as (_,state):
        assert state['intents'][key]['owned_accounting'] is True
        assert state['intents'][key]['partial_cancel_sync']=='verified'


def test_shared_partial_cancel_still_blocks_when_replacement_tp_is_missing(managed):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()))
    filled=D(order['sz'])/2
    ex.fill(order['clOrdId'],str(filled))
    assert book.reconcile(),book.snapshot()['private_error']
    tp=next(row for row in ex.algos.values() if row.get('tpTriggerPx'))
    ex.algos.pop(tp['algoClOrdId'])
    ex.positions[0]['pos']=str(D(ex.positions[0]['pos'])+D('40'))
    order['state']='canceled'

    assert not book.reconcile()
    assert book.snapshot()['pending'][0]['id']==key
    assert book.snapshot()['positions'][0]['protection']=='awaiting-exchange'


def test_fill_closed_before_first_sync_recovers_from_history_once(managed):
    book,ex,now=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()));ex.fill(order['clOrdId'],order['sz'])
    ex.positions=[]
    ex.history=[dict(instId='BTC-USDT-SWAP',posSide='long',posId='pos-1',type='2',
        uTime=str(int(now[0]*1000)),closeTotalPos=order['sz'],openAvgPx='100',realizedPnl='-3',fee='-.1')]
    for _ in range(6):book.reconcile()
    state=book.snapshot()
    assert not state['positions'] and not state['pending']
    assert len(state['closed'])==1 and state['daily']['entries']==1
    closed=state['closed'][0]
    expected=D(closed['quantity'])*(D('100')-D(closed['stop'])+D('100')*D('.0015'))-D(order['fee'])
    assert D(closed['risk'])==expected
    assert not state['private_error']
    assert not any(path.endswith('order-algo') for path,_ in ex.writes)
    count=len(ex.writes);book.reconcile()
    assert len(ex.writes)==count and len(book.snapshot()['closed'])==1


def test_unrecorded_partial_fill_flat_cancels_remainder_before_history(managed):
    book,ex,now=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()));ex.fill(order['clOrdId'],'10');ex.positions=[]
    assert not book.reconcile()
    assert order['state']=='canceled'
    with book.read_transaction() as (_,state):
        assert state['intents'][key]['observed_fill']['accFillSz']=='10'
    reopened=LiveBook(book.path,ex,lambda:now[0])
    ex.history=[dict(instId='BTC-USDT-SWAP',posSide='long',posId='pos-1',type='2',
        uTime=str(int(now[0]*1000)),closeTotalPos='10',openAvgPx='100',realizedPnl='-1',fee='-.1')]
    assert reopened.reconcile(),reopened.snapshot()['private_error']
    assert len(reopened.snapshot()['closed'])==1
    assert reopened.snapshot()['daily']['entries']==1
    assert len([x for x in ex.writes if x[0].endswith('cancel-order')])==1


def test_flat_scale_in_cannot_reopen_a_missing_parent(managed):
    book,ex,now=managed
    _,root,_=enter(book)
    _,child,_=enter(book,ticket(kind='limit',price='100'))
    order=list(ex.orders.values())[-1];ex.fill(order['clOrdId'],order['sz']);ex.positions=[]
    with book.transaction() as (_,state):
        state['positions']=[]
        state['intents'][root]['phase']='closed'
    assert not book.reconcile()
    assert not book.snapshot()['positions'] and not book.snapshot()['closed']
    with book.read_transaction() as (_,state):
        assert not state['intents'][child].get('applied_size')


def test_nonpositive_recovered_r_does_not_break_cash_statistics():
    from yoyo.discipline_app.statistics import trade_summary
    summary=trade_summary([dict(pnl='2',risk='0')])
    assert summary['net_pnl']=='2' and summary['average_net_r'] is None


def test_verified_limit_allows_another_symbol_with_shared_reservation(managed):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    assert book.snapshot()['blockers']==[]
    second=ticket(symbol='ETH-USDT-SWAP',kind='limit',price='100')
    result,other,_=enter(book,second)
    assert result['status']=='pending' and key!=other
    assert len(book.snapshot()['pending'])==2
    assert book.snapshot()['daily']['entries']==2
    with book.read_transaction() as (_,state):
        used=sum(D(p['plan']['margin']) for p in state['pending'])
        assert used<=D(state['account_equity'])*D('.1')
    with pytest.raises(Rejected,match='同币种已有挂单'):
        book.preview(second)


@pytest.mark.parametrize('phase',['prepared','attempted'])
def test_unknown_limit_receipt_still_blocks_other_symbol(managed,phase):
    book,ex,_=managed
    _,key,_=enter(book,ticket(kind='limit',price='100'))
    with book.transaction() as (db,_):
        db.execute('UPDATE exchange_commands SET phase=? WHERE id=?',(phase,key))
    with book.transaction() as (_,state):
        with pytest.raises(Rejected,match='委托结果尚未核对'):
            book.preview_in(state,ticket(symbol='ETH-USDT-SWAP'))


def test_verified_limit_does_not_bypass_daily_or_position_limits(managed):
    book,ex,_=managed
    enter(book,ticket(kind='limit',price='100'))
    with book.transaction() as (_,state):
        state['daily']['entries']=book.entry_limit(state)
        with pytest.raises(Rejected,match='今日开仓次数'):
            book.preview_in(state,ticket(symbol='ETH-USDT-SWAP'))
        state['daily']['entries']=1
        state['policy']['max_positions']=1
        with pytest.raises(Rejected,match='持仓与挂单数量'):
            book.preview_in(state,ticket(symbol='ETH-USDT-SWAP'))


def test_legacy_verified_limit_does_not_bypass_exhausted_major_margin(managed):
    book,ex,_=managed
    with book.transaction() as (_,state):
        state['policy']['major_allowance_scope']='shared'
    enter(book,ticket(kind='limit',price='100'))
    with book.transaction() as (_,state):
        state['pending'][0]['plan']['margin']=str(book.equity(state)*D('.1'))
        with pytest.raises(Rejected):
            book.preview_in(state,ticket(symbol='ETH-USDT-SWAP'))


def test_partially_filled_limit_needs_verified_position_protection(managed):
    book,ex,_=managed
    enter(book,ticket(kind='limit',price='100'))
    order=next(iter(ex.orders.values()))
    ex.fill(order['clOrdId'],'10')
    assert book.reconcile()
    with book.transaction() as (_,state):
        assert state['positions'][0]['protection']=='exchange-verified'
        assert book.preview_in(state,ticket(symbol='ETH-USDT-SWAP'))['quantity']
        state['positions'][0]['protection']='pending'
        with pytest.raises(Rejected,match='持仓保护尚未核对'):
            book.preview_in(state,ticket(symbol='ETH-USDT-SWAP'))
