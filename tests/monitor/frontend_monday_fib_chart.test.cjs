'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {levels,prepare,validateMonthlyRanges,monthlyLines,withMonthlyLevels,monthlyEventFrame,validateMonthlyEvent,validateWeeklyTouchEvent,weeklyTouchEventFrame,
 validateAlarmEvent,alarmEventFrame,alarmWindow,alarmWindowTimes,candleIndex}=require('../../yoyo/monitor/static/monday-fib-chart.js');
const start=Date.parse('2026-10-19T04:00:00Z');
const row={symbol:'BTC-USDT-SWAP',high:83149.8,low:81166,upper:84375.7884,lower:79940.0116};
const anchorReply=url=>({...row,symbol:new URL(url,'http://test').searchParams.get('symbol'),timezone:'America/New_York',week:'2026-10-19',state:'ready',start_ms:start,end_ms:start+86400000,expires_ms:start+7*86400000,high_ms:start+3600000,low_ms:start+7200000});
const bar=(time,extra={})=>({time,open:82000,high:82100,low:81900,close:82050,volume:10,...extra});
const context=(symbol=row.symbol)=>({symbol,bar:'15m',timezone:'America/New_York',monday:{start_ms:start,end_ms:start+86400000},last_close_ms:start+1800000,candles:[bar(start-900000),bar(start),bar(start+900000)]});
test('chart uses monitor anchors and the exact mirrored nine price levels',()=>{
 const a=levels(row);assert.equal(a.length,9);assert.equal(a[0].price,row.upper);assert.equal(a[8].price,row.lower);
 for(const label of ['上 1.618','周一高','周一低','下 1.618'])assert.equal(a.find(x=>x.label===label).lineStyle,0);
 assert.ok(a.every(x=>x.axisLabelVisible===false),'reference levels must not widen the price axis');
 for(const label of ['上 1.618','周一高','周一低','下 1.618'])assert.equal(a.find(x=>x.label===label).inlinePriceVisible,true);
 for(const label of ['上 0.705','上 0.618','下 0.618','下 0.705'])assert.equal(a.find(x=>x.label===label).inlinePriceVisible,true,'optional Fibonacci lines retain their numeric prices');
 for(const [label,value] of [['中点 0.5',82157.9],['上 0.618',82391.9884],['下 0.618',81923.8116],['上 0.705',82564.579],['下 0.705',81751.221]])assert.ok(Math.abs(a.find(x=>x.label===label).price-value)<1e-7);
 assert.equal(levels({...row,high:null}).length,0);
});
test('chart retains native history, keeps closed candles, and rejects wrong identity or week',()=>{
 const c=context(),p=prepare(c,row,'2026-10-19');assert.equal(p.candles.length,3);assert.equal(c.candles.length,3);assert.equal(p.levels.length,9);
 assert.throws(()=>prepare(context('ETH-USDT-SWAP'),row,'2026-10-19'),/币种/);
 assert.throws(()=>prepare(c,row,'2026-10-12'),/周一区间/);
 assert.throws(()=>prepare({...c,last_close_ms:start+900000},row,'2026-10-19'),/K 线数据/);
 assert.throws(()=>prepare({...c,candles:[bar(start),bar(start)]},row,'2026-10-19'),/K 线数据/);
});
test('empty data never invents candles or reuses another symbol',()=>{
 const c={symbol:row.symbol,bar:'15m',timezone:'America/New_York',loading:true,candles:[]};assert.deepEqual(prepare(c,row,'2026-10-19').candles,[]);
 assert.throws(()=>prepare({...c,symbol:'ETH-USDT-SWAP'},row,'2026-10-19'),/币种/);
});

const monthRange=(month,start,ready,expires,high,low)=>({month,start_ms:start,ready_ms:ready,expires_ms:expires,high,low,upper:high+.618*(high-low),lower:low-.618*(high-low)});
const october=monthRange('2026-10',Date.parse('2026-10-01T04:00:00Z'),Date.parse('2026-10-08T04:00:00Z'),Date.parse('2026-11-01T04:00:00Z'),120,90);
const november=monthRange('2026-11',Date.parse('2026-11-01T04:00:00Z'),Date.parse('2026-11-08T05:00:00Z'),Date.parse('2026-12-01T05:00:00Z'),140,105);
test('monthly levels validate ordered anchors and draw four distinct, low-clutter rays per visible month',()=>{
 const ranges=validateMonthlyRanges({symbol:row.symbol,ranges:[october,november]},row.symbol);
 const from=Date.parse('2026-10-20T00:00:00Z'),to=Date.parse('2026-11-12T00:00:00Z'),lines=monthlyLines(ranges,from,to);
 assert.deepEqual(lines.map(line=>line.label),['月首周高','月首周上 1.618','月首周下 1.618','月首周低','月首周高','月首周上 1.618','月首周下 1.618','月首周低']);
 assert.equal(lines[0].historical,true);assert.equal(lines[0].inlineNameVisible,false);
 assert.equal(lines[4].historical,false);assert.equal(lines[4].inlineNameVisible,true);
 assert.deepEqual(lines.slice(0,4).map(line=>line.start_ms),Array(4).fill(october.ready_ms));
 assert.deepEqual(lines.slice(4).map(line=>line.end_ms),Array(4).fill(november.expires_ms));
 assert.ok(lines.every(line=>line.lineStyle===0),'all monthly rails are solid');
 assert.throws(()=>validateMonthlyRanges({symbol:row.symbol,ranges:[november,october]},row.symbol),/顺序/);
});
test('weekly and monthly overlays share the canonical chart without changing weekly level semantics',()=>{
 const value={...context(),levels:[{label:'周一高',price:120,start_ms:start-3600000,end_ms:start+86400000}],level_window:{start_ms:start-3600000,end_ms:start+86400000}};
 const combined=withMonthlyLevels(value,[october,november]);
 assert.equal(combined.levels.length,5);
 assert.equal(combined.levels[0].label,'周一高');
 assert.ok(combined.levels.some(level=>level.label==='月首周上 1.618'));
 assert.equal(combined.level_window.start_ms,october.ready_ms);
 assert.equal(combined.level_window.end_ms,october.expires_ms);
});
function monthlyEvent(overrides={}){
 const eventTime=Date.parse('2026-11-12T12:00:00Z'),weekStart=eventTime-3*86400000,weekEnd=weekStart+86400000;
 const weekly={symbol:row.symbol,week:'2026-11-09',state:'ready',start_ms:weekStart,end_ms:weekEnd,expires_ms:weekStart+7*86400000,
  high:138,low:112,upper:138+.618*26,lower:112-.618*26,high_ms:weekStart+3600000,low_ms:weekStart+7200000};
 return {event_id:'2026-11|BTC-USDT-SWAP|upper',symbol:row.symbol,month:'2026-11',side:'upper',source:'live',level:weekly.upper,bar:'1H',
  anchor:november,candles:[bar(eventTime-3600000),bar(eventTime),bar(eventTime+3600000)],marker_ms:eventTime,
  observation_start_ms:eventTime,observation_end_ms:eventTime+60000,forming_time_ms:null,
  weekly_ranges:[{...weekly},{...weekly,week:'2026-11-16',start_ms:weekly.expires_ms,end_ms:weekly.expires_ms+86400000,expires_ms:weekly.expires_ms+7*86400000}],...overrides};
}
test('monthly event frame keeps exact marker and selects only the weekly range covering that event',()=>{
 const data=monthlyEvent(),frame=monthlyEventFrame(data,{symbol:row.symbol,eventId:data.event_id,period:'1H'});
 assert.equal(frame.marker_ms,data.marker_ms);assert.equal(frame.monthlyEvent.weekly_anchor.week,'2026-11-09');
 assert.deepEqual(frame.levels.slice(-4).map(level=>level.label),['月首周高','月首周上 1.618','月首周下 1.618','月首周低']);
 assert.ok(frame.levels.slice(0,-4).every(level=>level.week==='2026-11-09'));
 assert.equal(frame.levels.at(-3).start_ms,november.ready_ms);
 assert.equal(frame.level_window.end_ms,november.expires_ms);
 const withoutMonthly=monthlyEventFrame(data,{symbol:row.symbol,eventId:data.event_id,period:'1H',includeMonthly:false});
 assert.equal(withoutMonthly.levels.length,9);assert.ok(withoutMonthly.levels.every(level=>!level.monthly));
 assert.equal(withoutMonthly.marker_ms,data.marker_ms);assert.equal(withoutMonthly.monthlyEvent.event_id,data.event_id);
 assert.throws(()=>validateMonthlyEvent({...data,event_id:'other'},{symbol:row.symbol,eventId:data.event_id,period:'1H'}),/不匹配/);
 assert.throws(()=>validateMonthlyEvent({...data,marker_ms:data.marker_ms+1},{symbol:row.symbol,eventId:data.event_id,period:'1H'}),/标记/);
});
function weeklyTouchEvent(){
 const observed=Date.parse('2026-10-20T12:07:00Z'),step=900000,marker=Math.floor(observed/step)*step;
 const anchor={...anchorReply('http://test/?symbol='+row.symbol),week:'2026-10-19'};
 return {schema:1,symbol:row.symbol,source:'OKX',bar:'15m',entry_ms:observed,exit_ms:observed,paperHistory:true,
  candles:[bar(marker-step),bar(marker),bar(marker+step)],weekly_ranges:[anchor],now_ms:marker+3*step,last_close_ms:marker+3*step};
}
test('weekly touch chart derives its exact marker from candle_ms when history has no marker_ms',()=>{
 const event_id='2026-10-19|BTC-USDT-SWAP|upper',candleMs=Date.parse('2026-10-20T12:07:00Z'),data=weeklyTouchEvent();
 data.entry_ms=candleMs;data.exit_ms=candleMs;
 const normalized=validateWeeklyTouchEvent(data,{symbol:row.symbol,eventId:event_id,period:'15m',candleMs});
 const frame=weeklyTouchEventFrame(data,{symbol:row.symbol,eventId:event_id,period:'15m',candleMs});
 assert.equal(normalized.marker_ms,Math.floor(candleMs/900000)*900000);assert.equal(normalized.side,'upper');
 assert.equal(frame.marker_ms,normalized.marker_ms);assert.equal(frame.side,'upper');assert.equal(frame.week,'2026-10-19');
 assert.equal(frame.levels.length,9);assert.equal(frame.levels.every(level=>level.week==='2026-10-19'),true);
 assert.throws(()=>weeklyTouchEventFrame({...data,candles:data.candles.filter(c=>c.time!==normalized.marker_ms)},
   {symbol:row.symbol,eventId:event_id,period:'15m',candleMs}),/所在 K 线/);
});
test('alarm event shell and member timing preserve optional touch fields without inventing levels',()=>{
 const touch=Date.parse('2026-10-20T12:07:00Z'),alert=touch+5*60000,first=touch-2*60000,event={event_id:'49',symbol:row.symbol,side:'lower',
  candle_ms:touch,alert_ms:alert,first_ms:first,level:row.lower,alerts:[{id:49,side:'lower',last_ms:alert}]};
 const normalized=validateAlarmEvent(event,{symbol:row.symbol,eventId:'49',period:'15m'});
 assert.equal(normalized.level,row.lower);assert.deepEqual(alarmWindowTimes(event),{entryMs:first,exitMs:alert});
 assert.deepEqual(alarmWindowTimes({...event,comparison:true,candle_ms:alert}),{entryMs:alert,exitMs:alert});
 const noTime=validateAlarmEvent({...event,candle_ms:null,alert_ms:null,first_ms:null,level:null,alerts:[]},{symbol:row.symbol,eventId:'49',period:'15m'});
 assert.equal(noTime.level,null);assert.deepEqual(alarmWindowTimes(noTime),{entryMs:null,exitMs:null});
 const shell=validateAlarmEvent({event_id:'49',symbol:row.symbol,touch_detail_state:'loading'},{symbol:row.symbol,eventId:'49',period:'15m'});
 assert.equal(shell.side,undefined);assert.equal(shell.touch_detail_state,'loading');
 assert.throws(()=>validateAlarmEvent({...event,symbol:'ETH-USDT-SWAP'},{symbol:row.symbol,eventId:'49',period:'15m'}),/不匹配/);
 const data={...weeklyTouchEvent(),source:'OKX',timezone:'America/New_York'};
 const frame=alarmEventFrame(data,{symbol:row.symbol,event,period:'15m'});
 assert.equal(frame.alarmEvent.event_id,'49');assert.equal(frame.levels.find(level=>level.label==='下 1.618')?.price,data.weekly_ranges[0].lower);
 const noRanges=alarmEventFrame({...data,weekly_ranges:[]},{symbol:row.symbol,event:{...event,level:null},period:'15m'});
 assert.deepEqual(noRanges.levels,[],'missing historical weekly levels never create a placeholder price');
});
test('alarm point-window validation compares millisecond OHLC timestamps and maps chart rows in seconds',()=>{
 const step=900000,entry=Date.parse('2026-10-20T12:01:00Z'),exit=entry+step*3,anchor=anchorReply('/?symbol='+row.symbol),
  opens=[Math.floor(entry/step)*step,Math.floor(exit/step)*step],data={schema:1,symbol:row.symbol,source:'OKX',bar:'15m',native_bar:'15m',timezone:'America/New_York',
   entry_ms:entry,exit_ms:exit,paperHistory:true,candles:opens.map(time=>bar(time)),weekly_ranges:[anchor]};
 assert.equal(alarmWindow(data,{symbol:row.symbol,period:'15m',entryMs:entry,exitMs:exit}),data);
 assert.equal(candleIndex(data.candles.map(c=>({...c,time:c.time/1000})),exit,step),1);
 assert.throws(()=>alarmWindow({...data,candles:data.candles.slice(0,1)},{symbol:row.symbol,period:'15m',entryMs:entry,exitMs:exit}),/所在 K 线/);
});
function monthlyChartHarness(){
 const pending=[],rendered=[],markers=[],ranges=[],rayCalls=[],attached=[],detached=[],historyInstances=[],state={textContent:''},status={textContent:'',classList:{toggle(){}}};let request=0,stringifyCalls=0;
 const instance={rows:[],series:{setMarkers:value=>markers.push(value),attachPrimitive:value=>attached.push(value),detachPrimitive:value=>detached.push(value)},panel:{querySelector:()=>status},chart:{priceScale:()=>({applyOptions(){}}),timeScale:()=>({setVisibleLogicalRange:value=>ranges.push(value)})}};
 const mount={},retry={listeners:{},addEventListener(type,fn){this.listeners[type]=fn;},click(){this.listeners.click?.();}},caption={hidden:false,setAttribute(){}},host={innerHTML:'',replaceChildren(){},querySelector:s=>s==='[role=status]'?state:s==='.mf-chart-caption'?caption:s==='.mf-chart-mount'?mount:retry};
 const sandbox={
  document:{hidden:false,documentElement:{dataset:{theme:'dark'}}},
  window:{
   SpikeRangeChart:{mount:(h,data,view)=>{rendered.push({data,view});instance.rows=(data.candles||[]).map(c=>({...c,time:c.time/1000}));view.decorate?.(instance,data);return instance;},unmount(){}},
   SpikeChartHistory:{full:()=>true,create:options=>{historyInstances.push(options);return {merge:value=>value,observe(){},pause(){},resume(){},retry(){}};}},
   SpikeAlarm:{
    rayItems:(rows,alerts,step,selected)=>{rayCalls.push({rows,alerts,step,selected});return alerts.flatMap(a=>{const time=Math.floor(a.last_ms/step)*step/1000,i=rows.findIndex(c=>c.time===time);return i<0?[]:[{...a,ms:a.last_ms,time,price:rows[i].close,from:i,to:Math.min(i+72,rows.length-1),selected:a.id===selected}];});},
    AlertRays:class{constructor(owner){this.owner=owner;this.items=[];}}
   }
  },
  Intl,Date,AbortController,URLSearchParams,JSON:{parse:JSON.parse.bind(JSON),stringify:(...args)=>{stringifyCalls++;return JSON.stringify(...args);}},
  fetch:(url,options)=>new Promise(resolve=>pending.push({url,options,resolve})),setTimeout:()=>++request,clearTimeout(){}
 };
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 return {api:sandbox.window.SpikeMondayFibChart,pending,rendered,markers,ranges,rayCalls,attached,detached,historyInstances,state,status,host,retry,
  stringifyCalls:()=>stringifyCalls,settle:async()=>{for(let i=0;i<24;i++)await Promise.resolve();}};
}
function alarmChartData(event,period='15m'){
 const step={ '5m':300000,'15m':900000,'1H':3600000 }[period],anchor={...anchorReply('/?symbol='+row.symbol),week:'2026-10-19'};
 const middle=Math.floor(event.candle_ms/step)*step,times=Array.from({length:200},(_,i)=>middle+(i-40)*step),entryMs=Math.min(event.first_ms,event.candle_ms,event.alert_ms),
  exitMs=Math.max(event.first_ms,event.candle_ms,event.alert_ms);
 return {schema:1,symbol:row.symbol,source:'OKX',bar:period,native_bar:period,timezone:'America/New_York',entry_ms:entryMs,exit_ms:exitMs,paperHistory:true,
  candles:times.map(time=>bar(time)),weekly_ranges:[anchor],now_ms:times.at(-1)+step,last_close_ms:times.at(-1)+step};
}
test('alarm event uses point candles, normal history, exact touch/alarm markers and one 72-bar alarm ray',async()=>{
 const h=monthlyChartHarness(),touch=Date.parse('2026-10-20T12:07:00Z'),alert=touch+5*900000,first=touch-2*900000,
  event={event_id:'49',alert_id:49,symbol:row.symbol,side:'lower',candle_ms:touch,alert_ms:alert,first_ms:first,level:row.lower,
   alerts:[{id:44,side:'lower',last_ms:touch+900000},{id:49,side:'lower',last_ms:alert}]},data=alarmChartData(event);
 h.api.showAlarmEvent(h.host,row.symbol,event,{period:'15m',ma:true,internal:true});
 assert.match(h.pending[0].url,/monday-fib\/trade-candles\?/);assert.equal(new URL(h.pending[0].url,'http://test').searchParams.get('entry_ms'),String(first));
 assert.match(h.pending[0].url,/period=15m/);assert.equal(h.historyInstances[0].symbol,row.symbol);assert.equal(h.historyInstances[0].period,'15m');
 h.pending[0].resolve({ok:true,json:async()=>data});await h.settle();
 assert.equal(h.pending.length,1,'the historical context is fetched once for a stable event key');
 assert.equal(h.rendered.at(-1).view.ma,true);assert.equal(h.rendered.at(-1).view.bars,Infinity);
 assert.equal(h.rendered.at(-1).data.levels.find(level=>level.label==='下 1.618')?.price,row.lower);
 assert.equal(h.rayCalls.at(-1).selected,49);assert.equal(h.rayCalls.at(-1).step,900000);
 assert.equal(h.attached.length,1);assert.equal(h.attached[0].items.find(item=>item.selected)?.to-h.attached[0].items.find(item=>item.selected)?.from,72);
 assert.equal(typeof h.rendered.at(-1).view.onVisibleRange,'function','alarm views retain the standard bidirectional history observer');
 const marks=h.markers.at(-1);assert.ok(marks.some(mark=>mark.text==='1.618 触价'));
 assert.ok(marks.some(mark=>mark.text==='报警'));
 const oldRequestCount=h.pending.length;h.api.showAlarmEvent(h.host,row.symbol,event,{period:'15m',ma:true,internal:true});
 assert.equal(h.pending.length,oldRequestCount,'redrawing the same symbol/event/period does not repeat the point request');
 h.api.showAlarmEvent(h.host,row.symbol,event,{period:'5m',ma:true,internal:true});
 assert.equal(new URL(h.pending.at(-1).url,'http://test').searchParams.get('period'),'5m','period changes use a distinct correctly scoped point request');
 h.api.hide();
});
test('same-key alarm updates skip JSON serialization but detect in-place alert changes',async()=>{
 const h=monthlyChartHarness(),touch=Date.parse('2026-10-20T12:07:00Z'),alert=touch+5*900000,
  event={event_id:'49',alert_id:49,symbol:row.symbol,side:'lower',candle_ms:touch,alert_ms:alert,first_ms:touch,level:row.lower,
   alerts:[{id:49,side:'lower',last_ms:alert}]},data=alarmChartData(event);
 h.api.showAlarmEvent(h.host,row.symbol,event,{period:'15m'});h.pending[0].resolve({ok:true,json:async()=>data});await h.settle();
 const firstDraws=h.rendered.length,before=h.stringifyCalls();
 h.api.showAlarmEvent(h.host,row.symbol,event,{period:'15m'});
 assert.equal(h.stringifyCalls()-before,0,'a stable alarm update does not serialize the event or alert history');
 assert.equal(h.rendered.length,firstDraws,'a stable alarm update does not rerun chart decoration');
 event.alerts[0].last_ms=alert+900000;
 h.api.showAlarmEvent(h.host,row.symbol,event,{period:'15m'});
 assert.equal(h.rendered.length,firstDraws+1,'mutating the same alert row updates its ray and markers');
 assert.equal(h.stringifyCalls()-before,0);h.api.hide();
});
test('same-id alarm time updates abort stale windows and cache each period window independently',async()=>{
 const h=monthlyChartHarness(),touch=Date.parse('2026-10-20T12:07:00Z'),step=900000,
  event={event_id:'49',alert_id:49,symbol:row.symbol,side:'lower',candle_ms:touch,alert_ms:touch+step,first_ms:touch,level:row.lower,alerts:[]},oldData=alarmChartData(event);
 h.api.showAlarmEvent(h.host,row.symbol,event,{period:'15m'});const oldRequest=h.pending[0];
 event.candle_ms+=2*step;event.alert_ms+=2*step;event.first_ms+=2*step;
 h.api.showAlarmEvent(h.host,row.symbol,event,{period:'15m'});
 assert.equal(oldRequest.options.signal.aborted,true,'a changed event window cancels the in-flight old request');
 assert.equal(h.pending.length,2,'the new point window starts immediately');
 assert.equal(new URL(h.pending[1].url,'http://test').searchParams.get('entry_ms'),String(event.first_ms));
 h.pending[1].resolve({ok:true,json:async()=>alarmChartData(event)});await h.settle();
 const newDraws=h.rendered.length,newMarkerTimes=h.markers.at(-1).map(mark=>mark.time);
 assert.ok(newMarkerTimes.includes(Math.floor(event.candle_ms/step)*step/1000));
 oldRequest.resolve({ok:true,json:async()=>oldData});await h.settle();
 assert.equal(h.rendered.length,newDraws,'the retired response cannot repaint over the selected window');
 assert.deepEqual(h.markers.at(-1).map(mark=>mark.time),newMarkerTimes);
 h.api.hide();h.api.showAlarmEvent(h.host,row.symbol,event,{period:'15m'});await h.settle();
 assert.equal(h.pending.length,2,'the current symbol, period and point window restore from their own cache');h.api.hide();
});
test('same-object paper trade changes update chart drawings without full JSON comparisons',async()=>{
 const h=monthlyChartHarness(),api=h.api.create(),trade={id:17,symbol:row.symbol,side:1,fill_ms:start+900000,entry:82000,target:82500,
  taken:1,notional:100,stage:'open',asof_ms:start+1800000,be_from_ms:null,exits:[]},anchors=anchorReply('/?symbol='+row.symbol);
 api.show(h.host,row,'2026-10-19',{period:'15m',anchors,trade,trades:[trade]});
 h.pending[0].resolve({ok:true,json:async()=>context()});await h.settle();
 const firstDraws=h.rendered.length,before=h.stringifyCalls();
 api.show(h.host,row,'2026-10-19',{period:'15m',anchors,trade,trades:[trade]});
 assert.equal(h.stringifyCalls()-before,0,'polling paper positions does not serialize full trade objects');
 assert.equal(h.rendered.length,firstDraws,'identical render inputs keep the mounted chart untouched');
 trade.be_from_ms=start+2100000;
 api.show(h.host,row,'2026-10-19',{period:'15m',anchors,trade,trades:[trade]});
 assert.equal(h.rendered.length,firstDraws+1,'same-object protection updates trigger a redraw');
 anchors.high+=1;
 api.show(h.host,row,'2026-10-19',{period:'15m',anchors,trade,trades:[trade]});
 assert.equal(h.rendered.length,firstDraws+2,'same-object Monday anchor updates redraw the reference level');
 assert.equal(h.rendered.at(-1).data.levels.find(level=>level.label==='周一高')?.price,anchors.high);
 assert.equal(h.stringifyCalls()-before,0);api.hide();
});
test('alarm bootstrap contains a member touch later than the group alert and never treats a comparison as a member touch',()=>{
 const alert=Date.parse('2026-10-20T12:00:00Z'),late=alert+6*3600000,event={event_id:'50',symbol:row.symbol,side:'upper',candle_ms:late,alert_ms:alert,first_ms:alert-300000,level:null};
 assert.deepEqual(alarmWindowTimes(event),{entryMs:alert-300000,exitMs:late});
 assert.deepEqual(alarmWindowTimes({...event,comparison:true,candle_ms:alert}),{entryMs:alert,exitMs:alert});
 const h=monthlyChartHarness(),comparison={event_id:'51',symbol:row.symbol,side:'upper',candle_ms:alert,alert_ms:alert,first_ms:alert,level:null,comparison:true,alerts:[]};
 h.api.showAlarmEvent(h.host,row.symbol,comparison,{period:'15m'});assert.match(h.pending[0].url,/entry_ms=/);
 h.pending[0].resolve({ok:true,json:async()=>alarmChartData(comparison)});
 return h.settle().then(()=>{assert.deepEqual(JSON.parse(JSON.stringify(h.markers.at(-1).map(mark=>mark.text))),['报警对照']);assert.equal(h.rayCalls.length,0);h.api.hide();});
});
test('alarm loading/missing/error shells do not fetch candles and a same-id ready event starts one real request',async()=>{
 const h=monthlyChartHarness(),shell={event_id:'52',symbol:row.symbol,touch_detail_state:'loading'};
 h.api.showAlarmEvent(h.host,row.symbol,shell,{period:'15m'});assert.equal(h.pending.length,0);assert.match(h.state.textContent,/正在读取报警成员/);
 let retried=0;h.api.showAlarmEvent(h.host,row.symbol,{...shell,touch_detail_state:'error',retryDetail(){retried++;}},{period:'15m'});h.retry.click();
 assert.equal(retried,1);assert.equal(h.pending.length,0);assert.match(h.state.textContent,/正在读取报警成员/);
 h.api.showAlarmEvent(h.host,row.symbol,{...shell,touch_detail_state:'missing'},{period:'15m'});assert.equal(h.pending.length,0);
 const touch=Date.parse('2026-10-20T12:07:00Z'),event={event_id:'52',symbol:row.symbol,side:'upper',candle_ms:touch,alert_ms:touch,first_ms:touch,level:null,alerts:[]};
 h.api.showAlarmEvent(h.host,row.symbol,event,{period:'15m'});assert.equal(h.pending.length,1);assert.match(h.pending[0].url,/trade-candles/);h.api.hide();
});
test('live workspace toggles canonical monthly rails in place and keeps the weekly chart identity',async()=>{
 const h=monthlyChartHarness(),api=h.api.create(),anchors=anchorReply('/?symbol='+row.symbol);
 api.show(h.host,row,'2026-10-19',{anchors});assert.match(h.pending[0].url,/monday-fib\/candles\?/);
 h.pending[0].resolve({ok:true,json:async()=>context()});await h.settle();
 assert.equal(h.rendered.at(-1).data.levels.filter(level=>level.monthly).length,0);
 const monthLoad=api.setMonthly(true);assert.match(h.pending[1].url,/month-first-week-1618\/levels\?symbol=BTC-USDT-SWAP/);
 h.pending[1].resolve({ok:true,json:async()=>({symbol:row.symbol,ranges:[october,november]})});await monthLoad;await h.settle();
 let drawn=h.rendered.at(-1).data;assert.equal(drawn.symbol,row.symbol);assert.equal(drawn.levels.filter(level=>level.monthly).length,4);
 assert.deepEqual(JSON.parse(JSON.stringify(drawn.levels.filter(level=>level.monthly).map(level=>level.label))),['月首周高','月首周上 1.618','月首周下 1.618','月首周低']);
 await api.setMonthly(false);drawn=h.rendered.at(-1).data;assert.equal(drawn.levels.filter(level=>level.monthly).length,0);
 await api.setMonthly(true);assert.equal(h.pending.length,2,'a cached monthly range is reused when the source is toggled back on');
 assert.equal(h.rendered.at(-1).data.levels.filter(level=>level.monthly).length,4);api.hide();
});
test('switching to monthly before the first live candle response still loads the overlays',async()=>{
 const h=monthlyChartHarness(),api=h.api.create();
 api.show(h.host,row,'2026-10-19',{anchors:anchorReply('/?symbol='+row.symbol)});
 await api.setMonthly(true);
 h.pending[0].resolve({ok:true,json:async()=>context()});await h.settle();
 assert.match(h.pending[1].url,/month-first-week-1618\/levels/);
 h.pending[1].resolve({ok:true,json:async()=>({symbol:row.symbol,ranges:[october]})});
 await h.settle();assert.equal(h.rendered.at(-1).data.levels.filter(l=>l.monthly).length,4);api.hide();
});
test('canonical event chart uses the exact signal, eight labeled rails, first-week colors, and OHLC autoscale',async()=>{
 const h=monthlyChartHarness(),data=monthlyEvent({candles:[bar(Date.parse('2026-11-12T11:00:00Z'),{first_week:true}),bar(Date.parse('2026-11-12T12:00:00Z'),{first_week:false}),bar(Date.parse('2026-11-12T13:00:00Z'),{first_week:false})]});
 h.api.showMonthlyEvent(h.host,row.symbol,data.event_id,{period:'1H'});
 assert.match(h.pending[0].url,/event_id=2026-11%7CBTC-USDT-SWAP%7Cupper/);assert.match(h.pending[0].url,/period=1H/);
 h.pending[0].resolve({ok:true,json:async()=>data});await h.settle();
 const view=h.rendered.at(-1).view,drawn=h.rendered.at(-1).data;
 assert.equal(drawn.levels.length,8);assert.equal(view.scaleReferenceLevels,false);assert.equal(view.bars,Infinity);
 assert.deepEqual(JSON.parse(JSON.stringify(h.markers.at(-1))),[{time:data.marker_ms/1000,position:'aboveBar',shape:'arrowDown',color:'#b86542',text:'首周触价'}]);
 assert.deepEqual(JSON.parse(JSON.stringify(h.ranges.at(-1))),{from:0,to:2});assert.equal(view.candleColor(drawn.candles[0]),'#30D158');assert.equal(view.candleColor(drawn.candles[1]),'#8B9099');
 assert.match(h.status.textContent,/已标记/);h.api.hide();
});
test('monthly event mounts the workspace drawing tools before painting its trigger marker',async()=>{
 const h=monthlyChartHarness(),data=monthlyEvent(),bound=[];
 const api=h.api.create({monthly:true,decorate:(instance,frame)=>{
   bound.push([frame.symbol,frame.bar]);
   instance.series.setMarkers([]);
 }});
 api.showMonthlyEvent(h.host,row.symbol,data.event_id,{period:'1H'});
 h.pending[0].resolve({ok:true,json:async()=>data});await h.settle();
 assert.ok(bound.length>0);
 assert.ok(bound.every(([symbol,period])=>symbol===row.symbol&&period==='1H'));
 assert.equal(h.markers.at(-1)[0].time,data.marker_ms/1000);
 api.hide();
});
test('monthly event overlay can be hidden without losing its trigger marker or moving averages',async()=>{
 const h=monthlyChartHarness(),data=monthlyEvent();h.api.setMonthly(false);
 h.api.showMonthlyEvent(h.host,row.symbol,data.event_id,{period:'1H',ma:true});
 h.pending[0].resolve({ok:true,json:async()=>data});await h.settle();
 let drawn=h.rendered.at(-1).data,view=h.rendered.at(-1).view;
 assert.equal(drawn.levels.length,4);assert.ok(drawn.levels.every(level=>!level.monthly));
 assert.equal(view.ma,true);assert.equal(h.markers.at(-1).length,1);
 await h.api.setMonthly(true);drawn=h.rendered.at(-1).data;
 assert.equal(drawn.levels.filter(level=>level.monthly).length,4);assert.equal(h.markers.at(-1).length,1);h.api.hide();
});
test('weekly touch selection fetches candle_ms rather than delayed observed_ms and paints its candle marker',async()=>{
 const h=monthlyChartHarness(),observedMs=Date.parse('2026-10-20T12:07:00Z'),candleMs=observedMs-120000,data=weeklyTouchEvent();
 data.entry_ms=candleMs;data.exit_ms=candleMs;
 const event={source:'history',touch_source:'week',event_id:'2026-10-19|BTC-USDT-SWAP|upper',symbol:row.symbol,side:'upper',observed_ms:observedMs,candle_ms:candleMs,touch_detail_state:'ready'};
 const api=h.api.create();api.showTouchEvent(h.host,row.symbol,event,{period:'15m'});
 assert.match(h.pending[0].url,/monday-fib\/trade-candles/);assert.match(h.pending[0].url,new RegExp('entry_ms='+candleMs));
 h.pending[0].resolve({ok:true,json:async()=>data});await h.settle();
 const marker=Math.floor(candleMs/900000)*900000;
 assert.deepEqual(JSON.parse(JSON.stringify(h.markers.at(-1))),[{time:marker/1000,position:'aboveBar',shape:'arrowDown',color:'#b86542',text:'周触价'}]);
 assert.equal(h.rendered.at(-1).data.levels.length,4);assert.ok(h.rendered.at(-1).data.levels.every(level=>!level.monthly));
 assert.match(h.status.textContent,/已标记所选周触价/);api.hide();
});
test('same-object weekly touch time changes abort the old point request and repaint the new marker',async()=>{
 const h=monthlyChartHarness(),step=900000,oldTime=Date.parse('2026-10-20T12:07:00Z'),newTime=oldTime+3*step,
  event={source:'history',touch_source:'week',event_id:'2026-10-19|BTC-USDT-SWAP|upper',symbol:row.symbol,side:'upper',observed_ms:oldTime,candle_ms:oldTime,touch_detail_state:'ready'};
 const dataAt=candleMs=>{const data=weeklyTouchEvent(),marker=Math.floor(candleMs/step)*step;
  return {...data,entry_ms:candleMs,exit_ms:candleMs,candles:[bar(marker-step),bar(marker),bar(marker+step)]};};
 const api=h.api.create();api.showTouchEvent(h.host,row.symbol,event,{period:'15m'});const oldRequest=h.pending[0];
 event.candle_ms=newTime;event.observed_ms=newTime;api.showTouchEvent(h.host,row.symbol,event,{period:'15m'});
 assert.equal(oldRequest.options.signal.aborted,true);assert.equal(h.pending.length,2);
 assert.equal(new URL(h.pending[1].url,'http://test').searchParams.get('entry_ms'),String(newTime));
 h.pending[1].resolve({ok:true,json:async()=>dataAt(newTime)});await h.settle();
 const newDraws=h.rendered.length;assert.equal(h.markers.at(-1)[0].time,Math.floor(newTime/step)*step/1000);
 oldRequest.resolve({ok:true,json:async()=>dataAt(oldTime)});await h.settle();
 assert.equal(h.rendered.length,newDraws);assert.equal(h.markers.at(-1)[0].time,Math.floor(newTime/step)*step/1000);api.hide();
});
test('weekly touch cache is scoped by candle time when returning to a corrected event',async()=>{
 const h=monthlyChartHarness(),step=900000,oldTime=Date.parse('2026-10-20T12:07:00Z'),newTime=oldTime+4*step,
  event={source:'history',touch_source:'week',event_id:'2026-10-19|BTC-USDT-SWAP|upper',symbol:row.symbol,side:'upper',observed_ms:oldTime,candle_ms:oldTime,touch_detail_state:'ready'},
  other={source:'history',touch_source:'week',event_id:'2026-10-19|BTC-USDT-SWAP|lower',symbol:row.symbol,side:'lower',observed_ms:oldTime,candle_ms:oldTime,touch_detail_state:'ready'};
 const dataAt=candleMs=>{const data=weeklyTouchEvent(),marker=Math.floor(candleMs/step)*step;
  return {...data,entry_ms:candleMs,exit_ms:candleMs,candles:[bar(marker-step),bar(marker),bar(marker+step)]};};
 const api=h.api.create();api.showTouchEvent(h.host,row.symbol,event,{period:'15m'});
 h.pending[0].resolve({ok:true,json:async()=>dataAt(oldTime)});await h.settle();
 api.showTouchEvent(h.host,row.symbol,other,{period:'15m'});const otherRequest=h.pending[1];
 event.candle_ms=newTime;event.observed_ms=newTime;api.showTouchEvent(h.host,row.symbol,event,{period:'15m'});
 assert.equal(otherRequest.options.signal.aborted,true);assert.equal(h.pending.length,3,'the corrected candle time misses the prior event cache');
 assert.equal(new URL(h.pending[2].url,'http://test').searchParams.get('entry_ms'),String(newTime));
 h.pending[2].resolve({ok:true,json:async()=>dataAt(newTime)});await h.settle();
 assert.equal(h.markers.at(-1)[0].time,Math.floor(newTime/step)*step/1000);api.hide();
});
test('weekly touch loading and missing shells can transition to ready at the same candle time',async()=>{
 const step=900000,time=Date.parse('2026-10-20T12:07:00Z'),eventId='2026-10-19|BTC-USDT-SWAP|upper';
 for(const detailState of ['loading','missing']){
  const h=monthlyChartHarness(),api=h.api.create(),shell={source:'history',touch_source:'week',event_id:eventId,symbol:row.symbol,side:'upper',
   observed_ms:time,candle_ms:time,touch_detail_state:detailState};
  const data=weeklyTouchEvent(),marker=Math.floor(time/step)*step;
  data.entry_ms=time;data.exit_ms=time;data.candles=[bar(marker-step),bar(marker),bar(marker+step)];
  api.showTouchEvent(h.host,row.symbol,shell,{period:'15m'});assert.equal(h.pending.length,0);
  api.showTouchEvent(h.host,row.symbol,{...shell,touch_detail_state:'ready'},{period:'15m'});
  assert.equal(h.pending.length,1,`${detailState} to ready starts a history request even at the same candle time`);
  assert.equal(new URL(h.pending[0].url,'http://test').searchParams.get('entry_ms'),String(time));
  h.pending[0].resolve({ok:true,json:async()=>data});await h.settle();
  assert.equal(h.markers.at(-1)[0].time,marker/1000);api.hide();
 }
});
test('uncertain monthly event charts are fetched again after closing instead of cached without a marker',async()=>{
 const h=monthlyChartHarness(),data=monthlyEvent({marker_ms:null,candles:[bar(Date.parse('2026-11-12T11:00:00Z')),bar(Date.parse('2026-11-12T12:00:00Z'))]});
 h.api.showMonthlyEvent(h.host,row.symbol,data.event_id,{period:'1H'});h.pending[0].resolve({ok:true,json:async()=>data});await h.settle();
 assert.deepEqual(JSON.parse(JSON.stringify(h.markers.at(-1))),[]);h.api.hide();h.api.showMonthlyEvent(h.host,row.symbol,data.event_id,{period:'1H'});
 assert.equal(h.pending.length,2);h.api.hide();
});
test('leaving a monthly event clears only its trigger marker before reusing the chart for another symbol',async()=>{
 const h=monthlyChartHarness(),data=monthlyEvent();
 h.api.showMonthlyEvent(h.host,row.symbol,data.event_id,{period:'1H'});h.pending[0].resolve({ok:true,json:async()=>data});await h.settle();
 assert.equal(h.markers.at(-1).length,1);
 const other={...row,symbol:'ETH-USDT-SWAP'},anchors={...anchorReply('/?symbol=ETH-USDT-SWAP'),symbol:'ETH-USDT-SWAP'};
 h.api.show(h.host,other,'2026-10-19',{period:'1H',anchors});
 assert.deepEqual(JSON.parse(JSON.stringify(h.markers.at(-1))),[]);h.api.hide();
});
test('row chart makes only selected GETs, ignores retired replies and aborts on close',async()=>{
 const pending=[],draws=[],rendered=[],views=[],timers=new Map();let n=0;
 const makeHost=()=>{const state={textContent:''},mount={},button={addEventListener(){}};return {innerHTML:'',querySelector(s){return s==='[role=status]'?state:s==='.mf-chart-mount'?mount:button;}};};
 let range={from:10,to:50},autoScale=false,fits=0;
 const instance={rows:Array(400),chart:{priceScale:()=>({applyOptions:o=>autoScale=o.autoScale}),timeScale:()=>({getVisibleLogicalRange:()=>range,setVisibleLogicalRange:r=>range=r,fitContent:()=>fits++})}};
 const sandbox={document:{hidden:false},window:{SpikeRangeChart:{mount:(host,data,view)=>{views.push(view);draws.push(data.symbol);rendered.push(data);return instance;},unmount(){}}},Intl,Date,AbortController,fetch:(url,options)=>url.includes('/levels?')?Promise.resolve({ok:true,json:async()=>anchorReply(url)}):new Promise(resolve=>pending.push({url,options,resolve})),setTimeout(fn,ms){timers.set(++n,{fn,ms});return n;},clearTimeout(i){timers.delete(i);}};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 const api=sandbox.window.SpikeMondayFibChart,first=makeHost(),second=makeHost();api.show(first,row,'2026-10-19');
 assert.equal(pending.length,1);assert.equal(pending[0].options.method,undefined);assert.match(pending[0].url,/symbol=BTC-USDT-SWAP/);
 api.show(second,{...row,symbol:'ETH-USDT-SWAP'},'2026-10-19');assert.equal(pending[0].options.signal.aborted,true);
 pending[0].resolve({ok:true,json:async()=>context()});pending[1].resolve({ok:true,json:async()=>context('ETH-USDT-SWAP')});
 for(let i=0;i<12;i++)await Promise.resolve();assert.ok(draws.length&&draws.every(s=>s==='ETH-USDT-SWAP'));assert.equal(rendered.at(-1).levels.length,4);
 assert.equal(views.at(-1).ma,false);api.setMa(true);assert.equal(views.at(-1).ma,true);assert.deepEqual(range,{from:10,to:50});api.setMa(false);assert.equal(views.at(-1).ma,false);
 api.setInternal(true);assert.equal(rendered.at(-1).levels.length,9);api.setInternal(false);assert.equal(rendered.at(-1).levels.length,4);
 api.show(second,{...row,symbol:'ETH-USDT-SWAP'},'2026-10-19');assert.equal(pending.length,2);
 api.latest();assert.equal(range.to-range.from,40);assert.equal(range.to,409);assert.equal(autoScale,true);
 api.zoom(.8);assert.equal(range.to-range.from,32);assert.equal(range.to,409);
 api.zoom(1.25);assert.equal(range.to-range.from,40);api.zoom(Infinity);assert.equal(range.to-range.from,40);
 api.fit();assert.equal(fits,1);assert.equal(pending.length,2);assert.ok(draws.every(s=>s==='ETH-USDT-SWAP'));
 api.pause();assert.equal(timers.size,0);
 api.show(second,{...row,symbol:'ETH-USDT-SWAP'},'2026-10-19');assert.equal(pending.length,2);assert.equal(timers.size,1);
 api.hide();assert.equal(timers.size,0);
});

for(const [period,step] of [['12H',43200000],['1D',86400000]])test(`${period} validates native UTC identity and retains context beyond NY Monday`,()=>{
 const day=Date.parse('2026-10-18T00:00:00Z');
 const d={...context(),bar:period,native_bar:period+'utc',last_close_ms:day+4*step,candles:[bar(day),bar(day+step)]};
 assert.equal(prepare(d,row,'2026-10-19',period).candles.length,2);
 assert.deepEqual(prepare(d,row,'2026-10-19',period).levels,levels(row));
 assert.throws(()=>prepare(d,row,'2026-10-19','5m'),/周期/);
 assert.throws(()=>prepare({...d,native_bar:period},row,'2026-10-19',period),/周期/);
 assert.throws(()=>prepare({...d,last_close_ms:day+step},row,'2026-10-19',period),/K 线数据/);
});
test('rapid timeframe switching aborts old loads and keeps responses and cache isolated',async()=>{
 const pending=[],draws=[];const state={textContent:''},mount={},button={addEventListener(){}};
 const host={innerHTML:'',replaceChildren(){},querySelector:s=>s==='[role=status]'?state:s==='.mf-chart-mount'?mount:button};
 const sandbox={document:{hidden:false},window:{SpikeRangeChart:{mount:(h,d)=>{if(d.candles.length)draws.push(d.bar);},unmount(){}}},Intl,Date,AbortController,fetch:(url,options)=>url.includes('/levels?')?Promise.resolve({ok:true,json:async()=>anchorReply(url)}):new Promise(resolve=>pending.push({url,options,resolve})),setTimeout:()=>1,clearTimeout(){}};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 const api=sandbox.window.SpikeMondayFibChart;
 api.show(host,row,'2026-10-19',{period:'15m'});api.show(host,row,'2026-10-19',{period:'5m'});
 assert.equal(pending[0].options.signal.aborted,true);assert.match(pending[1].url,/period=5m/);
 pending[1].resolve({ok:true,json:async()=>({...context(),bar:'5m'})});
 pending[0].resolve({ok:true,json:async()=>context()});for(let i=0;i<12;i++)await Promise.resolve();
 assert.ok(draws.length&&draws.every(s=>s==='5m'));
 api.show(host,row,'2026-10-19',{period:'1H'});assert.match(pending[2].url,/period=1H/);
 api.show(host,row,'2026-10-19',{period:'5m'});assert.ok(draws.every(s=>s==='5m'));assert.equal(pending[2].options.signal.aborted,true);api.hide();
});

test('closed candle scheduling follows server boundaries and retries incomplete tails',()=>{
 const {refreshDelay,PERIODS}=require('../../yoyo/monitor/static/monday-fib-chart.js');
 for(const [period,step] of Object.entries(PERIODS)){
  const boundary=Math.floor(start/step)*step,now=boundary+5000;
  const ready={...context(),now_ms:now,last_close_ms:boundary};
  assert.equal(refreshDelay(ready,period),step-5000+1500);
  assert.equal(refreshDelay({...ready,last_close_ms:boundary-step},period),3000);
  assert.equal(refreshDelay({...ready,loading:true},period),1500);
  assert.equal(refreshDelay({...ready,error:'offline'},period),10000);
 }
});
test('loading marks the retry control busy while empty-data and failure states keep retry available',async()=>{
 const pending=[],attrs=new Map(),state={textContent:''},caption={hidden:false,setAttribute:(k,v)=>attrs.set(k,v)},mount={},retry={hidden:false,addEventListener(){}};
 const host={innerHTML:'',querySelector:s=>s==='[role=status]'?state:s==='.mf-chart-caption'?caption:s==='.mf-chart-mount'?mount:retry};
 const sandbox={document:{hidden:false},window:{SpikeRangeChart:{mount(){return {};},unmount(){}}},Intl,Date,AbortController,fetch:(url,options)=>url.includes('/month-first-week-1618/levels?')?Promise.resolve({ok:true,json:async()=>({symbol:row.symbol,ranges:[]})}):new Promise(resolve=>pending.push({url,options,resolve})),setTimeout:()=>1,clearTimeout(){}};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 const api=sandbox.window.SpikeMondayFibChart,anchors=anchorReply('/?symbol='+row.symbol),settle=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};
 api.show(host,row,'2026-10-19',{anchors});assert.equal(retry.hidden,true);assert.equal(attrs.get('aria-busy'),'true');
 pending[0].resolve({ok:true,json:async()=>({...context(),candles:[]})});await settle();
 assert.equal(retry.hidden,false);assert.equal(attrs.get('aria-busy'),'false');assert.match(state.textContent,/暂无此周期 K 线/);
 api.retry();assert.equal(retry.hidden,true);assert.equal(attrs.get('aria-busy'),'true');
 pending[1].resolve({ok:false,json:async()=>({detail:'offline'})});await settle();
 assert.equal(retry.hidden,false);assert.equal(attrs.get('aria-busy'),'false');assert.match(state.textContent,/可重新加载/);api.hide();
});

test('late anchor replies cannot paint a retired symbol and pending anchors draw no rays',async()=>{
 const pending=[],rendered=[];const state={textContent:''},mount={},button={addEventListener(){}};
 const host={innerHTML:'',replaceChildren(){},querySelector:s=>s==='[role=status]'?state:s==='.mf-chart-mount'?mount:button};
 const sandbox={document:{hidden:false},window:{SpikeRangeChart:{mount:(h,d)=>{rendered.push(d);},unmount(){}}},Intl,Date,AbortController,fetch:(url,options)=>url.includes('/month-first-week-1618/levels?')?Promise.resolve({ok:true,json:async()=>({symbol:new URL(url,'http://test').searchParams.get('symbol'),ranges:[]})}):new Promise(resolve=>pending.push({url,options,resolve})),setTimeout:()=>1,clearTimeout(){}};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 const api=sandbox.window.SpikeMondayFibChart,settle=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};
 api.show(host,row,'2026-10-19');
 const first=[...pending];first.find(p=>p.url.includes('/candles?')).resolve({ok:true,json:async()=>context()});await settle();
 assert.equal(rendered.at(-1).levels.length,0,'waiting for anchors must not draw chart-wide placeholder lines');
 api.show(host,{...row,symbol:'ETH-USDT-SWAP'},'2026-10-19');
 const second=pending.slice(2);
 second.find(p=>p.url.includes('/candles?')).resolve({ok:true,json:async()=>context('ETH-USDT-SWAP')});
 second.find(p=>p.url.includes('/levels?')).resolve({ok:true,json:async()=>anchorReply('/?symbol=ETH-USDT-SWAP')});await settle();
 const count=rendered.length;
 first.find(p=>p.url.includes('/levels?')).resolve({ok:true,json:async()=>anchorReply('/?symbol=BTC-USDT-SWAP')});await settle();
 assert.equal(rendered.length,count);assert.equal(rendered.at(-1).symbol,'ETH-USDT-SWAP');
 assert.equal(rendered.at(-1).levels.length,4);assert.equal(rendered.at(-1).levels[0].start_ms,start+3600000);api.hide();
});

function cachedChart(){
 const pending=[],restores=[],levelRestores=[],rendered=[],saved=[];
 const shared={candles:new Map(),levels:new Map(),saveCandles:v=>saved.push(v),saveLevels(){},restoreCandles:key=>new Promise(resolve=>restores.push({key,resolve})),restoreLevels:key=>new Promise(resolve=>levelRestores.push({key,resolve}))};
 const host=()=>{const state={textContent:''},caption={},mount={};return {innerHTML:'',replaceChildren(){},querySelector:s=>s==='[role=status]'?state:s==='.mf-chart-caption'?caption:s==='.mf-chart-mount'?mount:{addEventListener(){}}};};
 const sandbox={document:{hidden:false},window:{SpikePublicChartCache:shared,SpikeRangeChart:{mount:(h,d)=>rendered.push(d),unmount(){}}},Intl,Date,AbortController,setTimeout:()=>1,clearTimeout(){},fetch:(url,options)=>url.includes('/month-first-week-1618/levels?')?Promise.resolve({ok:true,json:async()=>({symbol:new URL(url,'http://test').searchParams.get('symbol'),ranges:[]})}):new Promise(resolve=>pending.push({url,options,resolve}))};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 return {api:sandbox.window.SpikeMondayFibChart,pending,restores,levelRestores,rendered,saved,host,settle:async()=>{for(let i=0;i<20;i++)await Promise.resolve();}};
}
test('disk history paints before HTTP, remains marked stale through empty loading replies, and never enters persistence again',async()=>{
 const h=cachedChart(),anchors=anchorReply('/?symbol='+row.symbol);
 h.api.show(h.host(),row,'2026-10-19',{anchors});
 assert.equal(h.pending.length,1,'provided Monday anchors avoid a duplicate levels GET');
 h.restores[0].resolve(context());await h.settle();
 assert.equal(h.rendered.at(-1).candles.length,3);assert.equal(h.rendered.at(-1).stale,true);
 h.pending[0].resolve({ok:true,json:async()=>({...context(),candles:[],loading:true})});await h.settle();
 assert.equal(h.rendered.at(-1).candles.length,3);assert.equal(h.rendered.at(-1).stale,true);assert.equal(h.saved.length,0);h.api.hide();
});
test('late disk reads cannot overwrite fresh HTTP candles or a different selected coin',async()=>{
 const h=cachedChart(),host=h.host();h.api.show(host,row,'2026-10-19',{anchors:anchorReply('/?symbol='+row.symbol)});
 const fresh={...context(),candles:[{...bar(start),close:82080}]};
 h.pending[0].resolve({ok:true,json:async()=>fresh});await h.settle();const n=h.rendered.length;
 h.restores[0].resolve(context());await h.settle();assert.equal(h.rendered.length,n);assert.equal(h.rendered.at(-1).candles[0].close,82080);assert.ok(!h.rendered.at(-1).stale);
 h.api.show(host,{...row,symbol:'ETH-USDT-SWAP'},'2026-10-19');h.api.show(host,{...row,symbol:'SOL-USDT-SWAP'},'2026-10-19');const m=h.rendered.length;
 h.restores[1].resolve(context('ETH-USDT-SWAP'));await h.settle();assert.equal(h.rendered.length,m);assert.equal(h.rendered.at(-1).symbol,'SOL-USDT-SWAP');h.api.hide();
});
test('independent page charts reuse fresh public history without re-fetching it or sharing paper overlays',async()=>{
 const h=cachedChart(),a=h.api,b=a.create(),anchors=anchorReply('/?symbol='+row.symbol);
 a.show(h.host(),row,'2026-10-19',{anchors,trade:{id:5}});
 h.pending[0].resolve({ok:true,json:async()=>({...context(),now_ms:start+1800000})});await h.settle();
 b.show(h.host(),row,'2026-10-19',{anchors});
 assert.equal(h.pending.length,1);assert.equal(h.rendered.at(-1).candles.length,3);assert.equal(h.rendered.at(-1).paperTrade,null);
 a.hide();b.hide();
});
test('Monday restores exact cached anchor rays and retains them when their revalidation fails',async()=>{
 const h=cachedChart();h.api.show(h.host(),row,'2026-10-19');
 h.restores[0].resolve(context());h.levelRestores[0].resolve(anchorReply('/?symbol='+row.symbol));await h.settle();
 assert.equal(h.rendered.at(-1).levels.length,4);assert.equal(h.rendered.at(-1).levels[0].start_ms,start+3600000);
 h.pending.find(p=>p.url.includes('/levels?')).resolve({ok:false});
 h.pending.find(p=>p.url.includes('/candles?')).resolve({ok:true,json:async()=>context()});await h.settle();
 assert.equal(h.rendered.at(-1).levels.length,4);h.api.hide();
});

test('prior completed rays stop exactly at the new Monday while candles remain current',()=>{
 const previous=anchorReply('/levels?symbol=BTC-USDT-SWAP'),next=start+7*86400000;
 const c={...context(),monday:{start_ms:next,end_ms:next+86400000,expires_ms:next+7*86400000},last_close_ms:next+1800000,candles:[bar(next-900000),bar(next)]};
 const a={...previous,display_previous:true,current_week:'2026-10-26'};
 const result=prepare(c,{symbol:row.symbol,state:'developing'},'2026-10-26','15m',a);
 assert.equal(result.levels.length,9);assert.equal(result.level_window.start_ms,start);assert.equal(result.level_window.end_ms,next);
 assert.equal(result.monday.start_ms,next);assert.equal(result.monday.complete,false);assert.equal(result.candles.length,2);
 assert.throws(()=>prepare(c,row,'2026-10-26','15m',previous),/锚点/);
 assert.throws(()=>prepare(c,row,'2026-10-26','15m',{...a,expires_ms:next+1}),/锚点/);
});

test('a developing anchor response keeps live candles visible without a false error',async()=>{
 const messages={textContent:''},draws=[];const host={querySelector:s=>s==='[role=status]'?messages:{addEventListener(){}},replaceChildren(){}};
 const sandbox={document:{hidden:false},window:{SpikeRangeChart:{mount:(h,d)=>{draws.push(d);},unmount(){}}},Intl,Date,AbortController,setTimeout:()=>1,clearTimeout(){},fetch:async url=>({ok:true,json:async()=>url.includes('/levels?')?{symbol:row.symbol,week:'2026-10-19',state:'developing'}:context()})};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 sandbox.window.SpikeMondayFibChart.show(host,{symbol:row.symbol,state:'developing'},'2026-10-19');
 for(let i=0;i<25;i++)await Promise.resolve();
 assert.ok(draws.length>0);assert.equal(draws.at(-1).levels.length,0);assert.equal(messages.textContent,'');sandbox.window.SpikeMondayFibChart.hide();
});

test('historical replay isolates source, trade, timeframe, cancellation and cache from live feeds',async()=>{
 const pending=[],drawn=[],timers=new Map();let sequence=0,feeds=0;
 const status={textContent:''},caption={},mount={};const host={innerHTML:'',replaceChildren(){},querySelector:s=>s==='[role=status]'?status:s==='.mf-chart-caption'?caption:s==='.mf-chart-mount'?mount:{addEventListener(){}}};
 const sandbox={document:{hidden:false},window:{SpikeMondayCandleFeed:{create(){feeds++;}},SpikeRangeChart:{mount:(h,d)=>drawn.push(d),unmount(){}}},Intl,Date,AbortController,URLSearchParams,
  setTimeout(fn,ms){timers.set(++sequence,{fn,ms});return sequence;},clearTimeout:i=>timers.delete(i),fetch:(url,options)=>new Promise(resolve=>pending.push({url,options,resolve}))};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 const api=sandbox.window.SpikeMondayFibChart,settle=async()=>{for(let n=0;n<20;n++)await Promise.resolve();};
 const trade={id:1,symbol:'AAAUSDT',entry_ms:start,exit_ms:start+900000};
 const reply=(id,period='15m')=>({schema:1,track:'allin3',trade_id:id,symbol:'AAAUSDT',source:'Binance',bar:period,backtestTrade:{...trade,id},candles:[bar(start)],weekly_ranges:[]});
 api.showReplay(host,'allin3',trade);api.showReplay(host,'allin3',{...trade,id:2});assert.equal(pending[0].options.signal.aborted,true);
 pending[1].resolve({ok:true,json:async()=>reply(2)});pending[0].resolve({ok:true,json:async()=>reply(1)});await settle();
 assert.equal(drawn.at(-1).trade_id,2);assert.equal(feeds,0);assert.equal(timers.size,0);
 api.showReplay(host,'allin3',{...trade,id:2},{period:'5m'});api.pause();assert.equal(pending[2].options.signal.aborted,true);
 pending[2].resolve({ok:true,json:async()=>reply(2,'5m')});await settle();assert.equal(drawn.at(-1).candles.length,0);
 api.showReplay(host,'allin3',{...trade,id:2},{period:'5m'});assert.equal(pending.length,4);
 pending[3].resolve({ok:true,json:async()=>({...reply(2,'5m'),source:'OKX'})});await settle();assert.match(status.textContent,/不匹配/);
 api.retry();pending[4].resolve({ok:true,json:async()=>reply(2,'5m')});await settle();assert.equal(drawn.at(-1).bar,'5m');
 api.showReplay(host,'allin3',{...trade,id:2},{period:'15m'});assert.equal(pending.length,5);assert.equal(drawn.at(-1).bar,'15m');
 api.hide();assert.equal(timers.size,0);
});

test('closed paper charts freeze OKX entry windows, cancel stale trades and never start live feeds',async()=>{
 const pending=[],drawn=[],views=[];let feeds=0;
 const status={textContent:''},caption={},mount={};
 const host={innerHTML:'',replaceChildren(){},querySelector:s=>s==='[role=status]'?status:s==='.mf-chart-caption'?caption:s==='.mf-chart-mount'?mount:{addEventListener(){}}};
 const sandbox={document:{hidden:false},window:{SpikeMondayCandleFeed:{create(){feeds++;}},SpikeRangeChart:{mount:(h,d,v)=>{views.push(v);drawn.push(d);},unmount(){}}},Intl,Date,AbortController,URLSearchParams,
  setTimeout:()=>1,clearTimeout(){},fetch:(url,options)=>new Promise(resolve=>pending.push({url,options,resolve}))};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 const api=sandbox.window.SpikeMondayFibChart,settle=async()=>{for(let n=0;n<20;n++)await Promise.resolve();};
 const trade={id:1,symbol:'SOFI-USDT-SWAP',fill_ms:start,exit_ms:start+900000,stage:'closed'};
 const reply=t=>({schema:1,source:'OKX',symbol:t.symbol,bar:'15m',entry_ms:t.fill_ms,exit_ms:t.exit_ms,paperHistory:true,candles:[bar(start)],weekly_ranges:[]});
 api.showReplay(host,'spike',trade,{paper:true});
 assert.match(pending[0].url,/monday-fib\/trade-candles\?/);assert.match(pending[0].url,/entry_ms=/);
 const other={...trade,id:2,symbol:'HOOD-USDT-SWAP'};api.showReplay(host,'spike',other,{paper:true});
 assert.equal(pending[0].options.signal.aborted,true);
 pending[1].resolve({ok:true,json:async()=>reply(other)});pending[0].resolve({ok:true,json:async()=>reply(trade)});await settle();
 assert.equal(drawn.at(-1).symbol,other.symbol);assert.equal(drawn.at(-1).paperTrade.id,2);
 assert.equal(drawn.at(-1).paperHistory,true);assert.equal(feeds,0);
 assert.equal(views.at(-1).compactReplay,true);assert.equal(views.at(-1).scaleReferenceLevels,false);
 assert.equal(views.at(-1).displayWindow.from,start-12*900000);assert.equal(views.at(-1).displayWindow.to,other.exit_ms+13*900000);
 api.showReplay(host,'spike',other,{paper:true,ma:true});assert.equal(pending.length,2);
 api.showReplay(host,'spike',other,{paper:true,period:'5m'});api.pause();assert.equal(pending[2].options.signal.aborted,true);
 api.showReplay(host,'spike',other,{paper:true});assert.equal(drawn.at(-1).bar,'15m');assert.equal(feeds,0);
 api.hide();
});

test('appearance updates repaint only their factory instance without fetching or changing candles',async()=>{
 const appearance=require('../../yoyo/monitor/static/monday-chart-appearance.js'),cloud=require('../../yoyo/monitor/static/cloud-candle-colors.js');
 const pending=[],rendered=[],views=[];let viewport={from:10,to:50};
 const chartInstance={chart:{timeScale:()=>({getVisibleLogicalRange:()=>viewport})}};
 const sandbox={document:{hidden:false,documentElement:{dataset:{theme:'light'}}},window:{SpikeMondayChartAppearance:appearance,SpikeCloudCandleColors:cloud,
  SpikeRangeChart:{mount:(host,data,view)=>{rendered.push(data);views.push(view);return chartInstance;},unmount(){}}},Intl,Date,AbortController,
  setTimeout:()=>1,clearTimeout(){},fetch:(url,options)=>new Promise(resolve=>pending.push({url,options,resolve}))};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 const api=sandbox.window.SpikeMondayFibChart.create(),isolated=sandbox.window.SpikeMondayFibChart.create(),host={innerHTML:'',replaceChildren(){},querySelector:s=>s==='[role=status]'?{textContent:''}:{addEventListener(){}}};
 const anchors=anchorReply('/?symbol='+row.symbol),palette=appearance.normalize({candleEnabled:true,candleColors:{up:'#ABCDEF'},lines:{'上 1.618':{color:'#112233',width:3,style:'dot'}}});
 api.setAppearance(palette);api.show(host,row,'2026-10-19',{anchors});assert.equal(pending.length,1);
 const snapshot={...context(),current_price:82077};pending[0].resolve({ok:true,json:async()=>snapshot});for(let i=0;i<24;i++)await Promise.resolve();
 assert.equal(rendered.at(-1).current_price,82077);assert.deepEqual(rendered.at(-1).candles,snapshot.candles);
 assert.equal(rendered.at(-1).levels.find(level=>level.label==='上 1.618').color,'#112233');
 assert.equal(rendered.at(-1).levels.find(level=>level.label==='周一高').color,'#9399A2');
 assert.equal(views.at(-1).candleColor({time:Date.parse('2026-11-03T17:00:00Z')/1000,open:1,close:2}),'#ABCDEF');
 const requests=pending.length;viewport={from:22,to:62};
 api.setAppearance(appearance.normalize({lines:{'下 1.618':{color:'#AABBCC',width:2,style:'dash'}}}));
 assert.equal(pending.length,requests,'style changes never request candles or anchors');
 assert.deepEqual(chartInstance.chart.timeScale().getVisibleLogicalRange(),{from:22,to:62},'style changes do not reset the viewport');
 assert.equal(views.at(-1).candleColor,undefined,'disabling custom colors restores series defaults');
 assert.equal(rendered.at(-1).current_price,82077);
 assert.equal(rendered.at(-1).levels.find(level=>level.label==='上 1.618').color,'#17191D');
 assert.equal(rendered.at(-1).levels.find(level=>level.label==='下 1.618').lineStyle,2);
 const other={...row,symbol:'ETH-USDT-SWAP'},otherHost={...host};
 isolated.show(otherHost,other,'2026-10-19',{anchors:anchorReply('/?symbol='+other.symbol)});
 pending.at(-1).resolve({ok:true,json:async()=>context(other.symbol)});for(let i=0;i<24;i++)await Promise.resolve();
 assert.equal(views.at(-1).candleColor,undefined,'another chart factory does not inherit appearance');
 assert.equal(rendered.at(-1).levels.find(level=>level.label==='上 1.618').color,'#c93248');
 api.hide();isolated.hide();
});

test('compact paper replay keeps muted gray rails when chart appearance is customized',async()=>{
 const appearance=require('../../yoyo/monitor/static/monday-chart-appearance.js'),pending=[],rendered=[],views=[];
 const sandbox={document:{hidden:false,documentElement:{dataset:{theme:'dark'}}},window:{SpikeMondayChartAppearance:appearance,
  SpikeRangeChart:{mount:(host,data,view)=>{rendered.push(data);views.push(view);return {};},unmount(){}}},Intl,Date,AbortController,URLSearchParams,setTimeout:()=>1,clearTimeout(){},
  fetch:(url,options)=>new Promise(resolve=>pending.push({url,options,resolve}))};
 vm.runInNewContext(fs.readFileSync('yoyo/monitor/static/monday-fib-chart.js','utf8'),sandbox);
 const api=sandbox.window.SpikeMondayFibChart.create(),host={innerHTML:'',replaceChildren(){},querySelector:s=>s==='[role=status]'?{textContent:''}:{addEventListener(){}}};
 api.setAppearance(appearance.normalize({lines:{'上 1.618':{color:'#FA0011',width:3,style:'dot'},'周一高':{color:'#00CCAA',width:2,style:'dash'}}}));
 const trade={id:9,symbol:'AAAUSDT',fill_ms:start,exit_ms:start+900000,week:'2026-10-19',stage:'closed'};
 api.showReplay(host,'spike',trade,{paper:true});
 const weekly={...row,symbol:trade.symbol,week:trade.week,state:'ready',start_ms:start,end_ms:start+86400000,expires_ms:start+7*86400000,high_ms:start+3600000,low_ms:start+7200000};
 pending[0].resolve({ok:true,json:async()=>({schema:1,source:'OKX',symbol:trade.symbol,bar:'15m',entry_ms:trade.fill_ms,exit_ms:trade.exit_ms,paperHistory:true,candles:[bar(start)],weekly_ranges:[weekly]})});
 for(let i=0;i<24;i++)await Promise.resolve();
 const levels=rendered.at(-1).levels;assert.equal(views.at(-1).compactReplay,true);assert.equal(views.at(-1).scaleReferenceLevels,false);
 assert.deepEqual([levels.find(level=>level.label==='上 1.618').color,levels.find(level=>level.label==='上 1.618').lineWidth],['#8196ac70',1]);
 assert.deepEqual([levels.find(level=>level.label==='周一高').color,levels.find(level=>level.label==='周一高').lineWidth],['#8196ac55',1]);
 assert.equal(levels.find(level=>level.label==='上 1.618').startMarkerVisible,false);
 api.hide();
});

test('live range view uses 80 initial bars and disables reference-level y-axis stretching',async()=>{
 const h=monthlyChartHarness(),api=h.api.create();
 api.show(h.host,row,'2026-10-19',{anchors:anchorReply('/?symbol='+row.symbol)});
 h.pending[0].resolve({ok:true,json:async()=>context()});await h.settle();
 const view=h.rendered.at(-1).view;
 assert.equal(view.initialBars,80);
 assert.equal(view.scaleReferenceLevels,false);
 api.hide();
});

test('1H breakout uses the confirming candle, with a line on the original 4H anchor coordinates',()=>{
 const {trendFrame,trendPoints}=require('../../yoyo/monitor/static/monday-fib-chart.js');
 const H=3600000,t=400*H,symbol='AAA-USDT-SWAP',event={symbol,candle_ms:t,confirmed_ms:t+H,
   close:10.5,level:10,a_ms:0,a_price:14,b_ms:200*H,b_price:12};
 const data={symbol,state:'ready',bar:'1H',source:'OKX',candles:[{time:t,close:10.5}]};
 assert.equal(trendFrame(data,event,'1H').marker_ms,t);
 assert.deepEqual(trendPoints([{time:(t-H)/1000},{time:t/1000},{time:(t+H)/1000}],event),[{time:(t-H)/1000,value:10.01},{time:t/1000,value:10}]);
 assert.throws(()=>trendFrame({...data,candles:[{time:t,close:9}]},event,'1H'),/收盘价/);
 assert.throws(()=>trendFrame({...data,candles:[]},event,'1H'),/已收盘/);
 assert.throws(()=>trendFrame({...data,symbol:'ZZZ-USDT-SWAP'},event,'1H'),/不匹配/);
});


test('5m touch uses 5m candle and allows viewing on 1H without false close mismatch',()=>{
 const {trendFrame,trendPoints}=require('../../yoyo/monitor/static/monday-fib-chart.js');
 const H=3600000,M5=300000,t=1790000100000;
 const event={event_id:'tlr:touch5:1',symbol:'MUU-USDT-SWAP',kind:'touch',timeframe:'5m',
   candle_ms:t,confirmed_ms:t+M5,level:16.07,close:16.01,high:16.25,
   a_ms:t-100*H,a_price:18,b_ms:t-40*H,b_price:17};
 const data5={state:'ready',source:'OKX',bar:'5m',symbol:'MUU-USDT-SWAP',candles:[{time:t-M5,open:15.8,high:15.9,low:15.7,close:15.85},{time:t,open:15.85,high:16.25,low:15.8,close:16.01}]};
 assert.equal(trendFrame(data5,event,'5m').marker_ms,t);
 assert.throws(()=>trendFrame({...data5,candles:[{time:t,close:15.5}]},event,'5m'),/收盘价/);
 assert.throws(()=>trendFrame(data5,{...event,kind:'break',timeframe:'5m'},'5m'),/不匹配/);
 assert.throws(()=>trendFrame(data5,{...event,high:16.0,close:15.9},'5m'),/不匹配/);
 const h1CandleTime=Math.floor(t/H)*H;
 const data1h={state:'ready',source:'OKX',bar:'1H',symbol:'MUU-USDT-SWAP',candles:[{time:h1CandleTime,open:15.5,high:16.25,low:15.4,close:15.9}]};
 assert.equal(trendFrame(data1h,event,'1H').marker_ms,h1CandleTime);
 assert.ok(trendPoints(data5.candles.map(c=>({time:c.time/1000})),event).length>=2);
});

test('showTrendEvent reuses mount without unmounting, renders progressive first frame before slow wait_ms=4000 candles, and serves instant LRU cache on revisit',async()=>{
 const h=monthlyChartHarness(),api=h.api.create(),H=3600000,t=Date.parse('2026-11-12T12:00:00Z');
 const evA={event_id:'tlr:AAA:1',symbol:'AAA-USDT-SWAP',kind:'break',timeframe:'1H',candle_ms:t,confirmed_ms:t+H,close:10.5,level:10.0,a_ms:t-100*H,a_price:14,b_ms:t-40*H,b_price:12};
 const evB={event_id:'tlr:BBB:1',symbol:'BBB-USDT-SWAP',kind:'touch',timeframe:'1H',candle_ms:t,confirmed_ms:t+H,close:20.1,high:20.5,level:20.4,a_ms:t-100*H,a_price:25,b_ms:t-40*H,b_price:22};
 const pageA={state:'ready',source:'OKX',bar:'1H',symbol:'AAA-USDT-SWAP',candles:[{time:t-H,open:10,high:10.2,low:9.8,close:10.1,volume:100},{time:t,open:10.1,high:10.6,low:10.0,close:10.5,volume:120}]};
 const pageB={state:'ready',source:'OKX',bar:'1H',symbol:'BBB-USDT-SWAP',candles:[{time:t-H,open:20,high:20.2,low:19.8,close:20.0,volume:100},{time:t,open:20.0,high:20.5,low:19.9,close:20.1,volume:120}]};

 api.showTrendEvent(h.host,evA,{period:'1H'});
 assert.equal(h.pending.length,3,'starts history, live-candles, and candles?wait_ms=4000');
 const histA=h.pending.find(r=>r.url.includes('/history?'));
 const tipA=h.pending.find(r=>r.url.includes('/live-candles?'));
 const slowA=h.pending.find(r=>r.url.includes('wait_ms=4000'));
 histA.resolve({ok:true,json:async()=>pageA});
 tipA.resolve({ok:true,json:async()=>({symbol:'AAA-USDT-SWAP',bar:'1H',closed_candles:[]})});
 await h.settle();
 assert.equal(h.rendered.at(-1)?.data?.symbol,'AAA-USDT-SWAP','renders first frame immediately before wait_ms=4000 settles');
 slowA.resolve({ok:true,json:async()=>pageA});
 await h.settle();

 const firstMount=h.host.querySelector('.mf-chart-mount');
 api.showTrendEvent(h.host,evB,{period:'1H'});
 assert.equal(h.host.querySelector('.mf-chart-mount'),firstMount,'switching trendline coin reuses the same chart mount node');
 const histB=h.pending.slice(3).find(r=>r.url.includes('/history?'));
 const tipB=h.pending.slice(3).find(r=>r.url.includes('/live-candles?'));
 const slowB=h.pending.slice(3).find(r=>r.url.includes('wait_ms=4000'));
 histB.resolve({ok:true,json:async()=>pageB});
 tipB.resolve({ok:true,json:async()=>({symbol:'BBB-USDT-SWAP',bar:'1H',closed_candles:[]})});
 slowB.resolve({ok:true,json:async()=>pageB});
 await h.settle();
 assert.equal(h.rendered.at(-1)?.data?.symbol,'BBB-USDT-SWAP');

 const requestsBeforeRevisit=h.pending.length;
 api.showTrendEvent(h.host,evA,{period:'1H'});
 assert.equal(h.pending.length,requestsBeforeRevisit,'revisiting a cached trendline event renders from LRU cache with zero network requests');
 assert.equal(h.rendered.at(-1)?.data?.symbol,'AAA-USDT-SWAP');
 api.hide();
});
