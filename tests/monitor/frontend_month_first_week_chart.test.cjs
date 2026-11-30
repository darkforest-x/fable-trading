'use strict';
const test=require('node:test'), assert=require('node:assert/strict');
const ledger=require('../../yoyo/monitor/static/touch-ledger.js');
const paper=require('../../yoyo/monitor/static/monday-reclaim-paper.js');
const list=require('../../yoyo/monitor/static/monday-list-model.js');
const make=(coin,side,id,status)=>({symbol:coin+'-USDT-SWAP',side,occurred_ms:10000+id,candle_ms:9990,event_id:'2026-11|'+coin+'-USDT-SWAP|'+side,level:100,
  reclaims:Object.fromEntries(ledger.periods.map((p,i)=>[p,{status:status[i],reason:status[i]==='pending'?'candle_not_closed':null}]))});

test('real reclaim filters retain independently qualifying periods and both touches on one coin',()=>{
 const a=make('ABC','upper',1,['reclaimed','not_reclaimed','unavailable']);
 const b=make('ABC','lower',3,['pending','reclaimed','reclaimed']);
 const c=make('XYZ','lower',4,['unavailable','reclaimed','not_reclaimed']);
 const data=[a,b,c];
 assert.deepEqual(ledger.selectRows(data,'abc','all','time_desc'),[b,a]);
 assert.deepEqual(ledger.selectRows(data,'','4H','time_asc'),[b,c]);
 assert.deepEqual(ledger.selectRows(data,'','1H','time_desc'),[a]);
 assert.deepEqual(ledger.selectRows(data,'','12H','time_desc'),[b]);
 assert.deepEqual(data,[a,b,c]);
});
test('monthly event route retains exact symbol, month and side; Windows TV uses the selected interval',()=>{
 const a=make('ABC','upper',1,['reclaimed','not_reclaimed','unavailable']);
 const parsed=paper.route({ledger:'1',source:'month',reclaim:'12H',symbol:a.symbol,monthEvent:a.event_id});
 assert.equal(parsed.monthEvent,a.event_id);assert.equal(parsed.ledger,'1');
 assert.equal(paper.route({...parsed,symbol:'XYZ-USDT-SWAP'}).monthEvent,undefined);
 const cloud=paper.route({pane:'records',scope:'history',cloud:'v17:BTC-USDT-SWAP:1792400000000:short'});
 assert.equal(cloud.source,'cloud');assert.equal(cloud.cloud,'v17:BTC-USDT-SWAP:1792400000000:short');assert.equal(cloud.tab,'events');
 const html=ledger.rowHTML(a,{source:'month',period:'12H',selected:a.event_id,platform:'Win32',chartPeriod:'5m'});
 assert.match(html,/data-selected="true"/);assert.match(html,/spike-tradingview:.*timeframe=12H/);
 assert.match(html,/1H 已收回/);assert.match(html,/4H 未收回/);assert.match(html,/12H 缺数据/);
 for(const p of ['1m','2m','3m','5m','15m','1H','4H','12H'])assert.ok(list.tradingViewURL(a.symbol,'Windows',p).endsWith('timeframe='+p));
});
test('exact touch patrol links carry the event candle timestamp and the return hash',()=>{
 const event_id='2026-11-09|BTC-USDT-SWAP|lower',return_url='#signals?pane=reclaim&tab=events&source=week&event_id='+encodeURIComponent(event_id)+'&symbol=BTC-USDT-SWAP';
 const href=list.inspectionURL('BTC-USDT-SWAP','1H',{source:'week',event_id,candle_ms:1000,observed_ms:2000,return_url});
 const query=new URLSearchParams(href.split('?')[1]);
 assert.equal(query.get('touch_source'),'week');assert.equal(query.get('touch_event_id'),event_id);
 assert.equal(query.get('touch_ms'),'1000');assert.equal(query.get('touch_return'),return_url);
});

test('a local reclaim filter reuses the loaded month and closing cancels its scheduled poll',async()=>{
 const document={hidden:false,activeElement:null};
 const nodes=new Map();
 function element(selector){
   if(!nodes.has(selector))nodes.set(selector,{
     classList:{toggle(){}},setAttribute(){},children:[],scrollTop:0,innerHTML:'',getBoundingClientRect:()=>({top:0}),
     querySelector:element,querySelectorAll:()=>[],addEventListener(){},
   });
   return nodes.get(selector);
 }
 const timers=new Map(),calls=[];
 let id=0,total;
 const context={document,URLSearchParams,AbortController,module:{exports:{}},require:()=>list,
   setTimeout:(fn,delay)=>{timers.set(++id,{fn,delay});return id;},clearTimeout:key=>timers.delete(key),
   fetch:async(path,options)=>{
     calls.push([path,options.signal]);
     return {ok:true,json:async()=>({items:[make('ABC','lower',1,['reclaimed','not_reclaimed','pending'])],period:'2026-11',month:'2026-11'})};
   }};
 require('node:vm').runInNewContext(require('node:fs').readFileSync(require.resolve('../../yoyo/monitor/static/touch-ledger.js'),'utf8'),context);
 const book=context.module.exports.create({host:element('host'),controls:element('controls'),platform:'Win32',onCount:n=>total=n});
 const view={visible:true,events:true,source:'month',period:'all',q:'',sort:'time_desc',chartPeriod:'1H'};
 book.set(view);
 const [key,task]=[...timers][0];timers.delete(key);await task.fn();
 assert.equal(calls.length,1);assert.equal(total,1);
 book.set({...view,period:'4H'});assert.equal(total,0);
 book.set({...view,month:'2026-11',q:'ABC',sort:'time_asc'});assert.equal(total,1);
 assert.deepEqual([...timers.values()].map(t=>t.delay),[15000]);
 book.set(null);assert.equal(timers.size,0);
 await book.refresh();assert.equal(calls.length,1);
});

test('a cloud deep link fetches and retains its exact selected signal outside the current page',async()=>{
 const document={hidden:false,activeElement:null},nodes=new Map(),timers=new Map(),calls=[];let id=0,selected=null;
 function element(selector){if(!nodes.has(selector))nodes.set(selector,{classList:{toggle(){}},setAttribute(){},children:[],scrollTop:0,innerHTML:'',hidden:false,
  getBoundingClientRect:()=>({top:0,bottom:300}),querySelector:element,querySelectorAll:()=>[],addEventListener(){}});return nodes.get(selector);}
 const cloud={id:'v17:BTC-USDT-SWAP:1792400000000:short',symbol:'BTC-USDT-SWAP',side:-1,entry:100,confirmed_ms:1792400000000};
 const context={document,URLSearchParams,AbortController,module:{exports:{}},require:()=>list,
  setTimeout:(fn,delay)=>{timers.set(++id,{fn,delay});return id;},clearTimeout:key=>timers.delete(key),
  fetch:async(path)=>{calls.push(path);const url=new URL(path,'http://test');selected=url.searchParams.get('signal_id');return {ok:true,json:async()=>({items:[],selected:cloud,total:10})};}};
 require('node:vm').runInNewContext(require('node:fs').readFileSync(require.resolve('../../yoyo/monitor/static/touch-ledger.js'),'utf8'),context);
 let resolved=null;const book=context.module.exports.create({host:element('host'),controls:element('controls'),platform:'Win32',onCount(){},onSelection:row=>resolved=row});
 const view={visible:true,events:true,source:'cloud',period:'all',q:'ETH',sort:'time_desc',chartPeriod:'12H',selected:cloud.id};book.set(view);
 const [timer,task]=[...timers][0];timers.delete(timer);await task.fn();
 assert.equal(calls.length,1);const params=new URL(calls[0],'http://test').searchParams;
 assert.equal(params.get('signal_id'),cloud.id);assert.equal(params.get('exact'),'1');assert.equal(selected,cloud.id);
 assert.equal(resolved.id,cloud.id);assert.match(element('.tl-rows').innerHTML,/data-selected="true"/);
 book.set(null);assert.equal(timers.size,0);
});
