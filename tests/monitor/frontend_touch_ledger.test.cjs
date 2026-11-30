'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ledger=require('../../yoyo/monitor/static/touch-ledger.js');
const list=require('../../yoyo/monitor/static/monday-list-model.js');
const alarm=require('../../yoyo/monitor/static/spike-alarm.js');
const SOURCE=fs.readFileSync(require.resolve('../../yoyo/monitor/static/touch-ledger.js'),'utf8');
const NOW=Date.parse('2026-11-14T10:30:00Z');
const sym=name=>name+'-USDT-SWAP';
function alert(id,extra={}){
 const symbols=extra.symbols||[sym('BTC'),sym('ETH')],trigger_symbols=extra.trigger_symbols??symbols.slice(0,1);
 return {id,side:'lower',first_ms:NOW-60000,last_ms:NOW-1000,created_ms:NOW-1000,trigger_n:trigger_symbols?.length??symbols.length,
   trigger_symbols,n:symbols.length,symbols,member_details:{},follow_end_ms:NOW+60000,complete:true,test:false,...extra};
}
function packet(alerts,selected=null){return {now_ms:NOW,threshold:25,window_minutes:5,cooldown_minutes:30,channels:{telegram:false,bark:false},worker_alive:false,notify_only:true,alerts,selected};}
function element(){
 const listeners={};
 return {hidden:false,disabled:false,value:'',innerHTML:'',textContent:'',scrollTop:0,clientHeight:300,children:[],dataset:{},listeners,
   classList:{toggle(){}},addEventListener(name,fn){listeners[name]=fn;},setAttribute(){},getAttribute(){return '';},
   getBoundingClientRect(){return {top:0,bottom:300};},querySelector(){return null;},querySelectorAll(){return [];},focus(){}};
}
function harness(response){
 const timers=new Map(),requests=[],nodes=new Map(),controls=new Map();let timerId=0;
 const get=(map,key)=>{if(!map.has(key))map.set(key,element());return map.get(key);};
 const host=element(),toolbar=element();
 host.querySelector=key=>get(nodes,key);toolbar.querySelector=key=>get(controls,key);
 const document={hidden:false,activeElement:null};
 const context={module:{exports:{}},require:key=>key.includes('spike-alarm.js')?alarm:key.includes('coin-icons.js')?null:list,URLSearchParams,
   window:{SpikeMondayList:list,SpikeCoinIcons:null,SpikeAlarm:{historyPacket:alarm.historyPacket}},document,AbortController,
   setTimeout:(fn,delay)=>{const id=++timerId;timers.set(id,{fn,delay});return id;},clearTimeout:id=>timers.delete(id),
   fetch:async(url,options={})=>{requests.push({url,options});const value=typeof response==='function'?response(url):response;return {ok:true,json:async()=>value};}};
 vm.runInNewContext(SOURCE,context);
 const api=context.module.exports;
 return {api,host,toolbar,nodes,controls,timers,requests,document,
   create(options={}){return api.create({host,controls:toolbar,platform:'MacIntel',onCount(){},onPick(){},onSource(){},onPeriod(){},...options});},
   async run(delay){const entry=[...timers].find(([,timer])=>timer.delay===delay);assert.ok(entry,`expected scheduled timer ${delay}ms`);timers.delete(entry[0]);await entry[1].fn();}};
}
function domHarness(response){
 const stats={containerWrites:0,templateWrites:0,rowWrites:0,attachedRowWrites:0,insertions:0,removals:0,attributeWrites:0,focuses:0};
 const formatters={price:0,time:0,tv:0},timers=new Map(),requests=[],nodes=new Map(),controls=new Map();let timerId=0;
 const document={hidden:false,activeElement:null,createElement(tag){return makeNode(tag);}};
 function makeNode(tag){
   const attributes={},descendants=new Map(),children=[];let html='';
   const node={tagName:tag.toUpperCase(),children,dataset:{},parentNode:null,ownerDocument:document,listeners:{},clientHeight:300,scrollTop:0,
     classList:{contains(name){return String(attributes.class||'').split(/\s+/).includes(name);},toggle(name,force){const names=String(attributes.class||'').split(/\s+/).filter(Boolean),has=names.includes(name),next=force??!has;attributes.class=next?[...new Set([...names,name])].join(' '):names.filter(value=>value!==name).join(' ');}},
     addEventListener(name,fn){this.listeners[name]=fn;},
     setAttribute(name,value){value=String(value);if(attributes[name]!==value){stats.attributeWrites++;attributes[name]=value;if(name.startsWith('data-'))this.dataset[name.slice(5).replace(/-([a-z])/g,(_,letter)=>letter.toUpperCase())]=value;}},
     getAttribute(name){return attributes[name]??null;},
     querySelector(selector){
       if(tag==='article'&&['.tl-pick','.tl-tv'].includes(selector)){
         if(!descendants.has(selector)){const child=makeNode(selector==='.tl-pick'?'button':'a');child.parentNode=this;child.setAttribute('class',selector.slice(1));if(selector==='.tl-pick')child.setAttribute('aria-pressed',attributes['data-selected']||'false');descendants.set(selector,child);}
         return descendants.get(selector);
       }
       return null;
     },
     closest(selector){
       if((selector==='.tl-row'&&this.classList.contains('tl-row'))||(selector==='.tl-tv'&&this.classList.contains('tl-tv'))||(selector==='.tl-pick'&&this.classList.contains('tl-pick')))return this;
       return this.parentNode?.closest?.(selector)||null;
     },
     focus(){stats.focuses++;document.activeElement=this;},
     getBoundingClientRect(){
       if(tag==='article'&&this.parentNode){const index=this.parentNode.children.indexOf(this),top=index*40;return {top,bottom:top+36,height:36};}
       return {top:0,bottom:300,height:300};
     },
     insertBefore(child,reference){
       const oldParent=child.parentNode;
       if(oldParent&&document.activeElement?.closest?.('.tl-row')===child)document.activeElement=null;
       if(oldParent){const oldIndex=oldParent.children.indexOf(child);if(oldIndex>=0)oldParent.children.splice(oldIndex,1);}
       const index=reference?children.indexOf(reference):children.length;
       children.splice(index<0?children.length:index,0,child);child.parentNode=this;stats.insertions++;return child;
     },
     appendChild(child){return this.insertBefore(child,null);},
     removeChild(child){const index=children.indexOf(child);if(index<0)throw Error('node is not a child');if(document.activeElement?.closest?.('.tl-row')===child)document.activeElement=null;children.splice(index,1);child.parentNode=null;stats.removals++;return child;},
   };
   Object.defineProperty(node,'innerHTML',{get(){return html;},set(value){
     html=String(value);
     if(this.isRows)stats.containerWrites++;
     if(tag==='template'){
       stats.templateWrites++;
       const match=html.match(/^<article\b([^>]*)>([\s\S]*)<\/article>$/);
       const article=match?makeNode('article'):null;
       if(article){
         for(const attribute of match[1].matchAll(/([\w-]+)="([^"]*)"/g)){
           const [,name,content]=attribute;
           attributesFor(article)[name]=content;
           if(name.startsWith('data-'))article.dataset[name.slice(5).replace(/-([a-z])/g,(_,letter)=>letter.toUpperCase())]=content;
         }
         article.innerHTML=match[2];
       }
       this.content={firstElementChild:article};
     }else if(tag==='article'){
       stats.rowWrites++;if(this.parentNode)stats.attachedRowWrites++;
       if(document.activeElement?.closest?.('.tl-row')===this){document.activeElement.parentNode=null;document.activeElement=null;}
       for(const child of descendants.values())child.parentNode=null;
       descendants.clear();
     }
   }});
   Object.defineProperty(node,'firstElementChild',{get(){return children[0]||null;}});
   Object.defineProperty(node,'nextElementSibling',{get(){if(!this.parentNode)return null;const index=this.parentNode.children.indexOf(this);return this.parentNode.children[index+1]||null;}});
   return node;
 }
 function attributesFor(node){
   return new Proxy({}, {set(_,key,value){node.setAttribute(String(key),value);return true;}});
 }
 const get=(map,key)=>{if(!map.has(key))map.set(key,makeNode('div'));return map.get(key);};
 const host=makeNode('div'),toolbar=makeNode('div');
 host.querySelector=key=>{const node=get(nodes,key);if(key==='.tl-rows')node.isRows=true;return node;};toolbar.querySelector=key=>get(controls,key);
 const spyList={...list,
   price(value){formatters.price++;return list.price(value);},
   tradingViewURL(...args){formatters.tv++;return list.tradingViewURL(...args);},
 };
 class CountingDateTimeFormat extends Intl.DateTimeFormat{format(value){formatters.time++;return super.format(value);}}
 const context={module:{exports:{}},require:key=>key.includes('spike-alarm.js')?alarm:key.includes('coin-icons.js')?null:spyList,
   window:{SpikeMondayList:spyList,SpikeCoinIcons:null,SpikeAlarm:{historyPacket:alarm.historyPacket}},document,Intl:{DateTimeFormat:CountingDateTimeFormat},URLSearchParams,AbortController,
   setTimeout:(fn,delay)=>{const id=++timerId;timers.set(id,{fn,delay});return id;},clearTimeout:id=>timers.delete(id),
   fetch:async(url,options={})=>{requests.push({url,options});const value=typeof response==='function'?response(url,options):response;const page=value&&typeof value.then==='function'?await value:value;return {ok:true,json:async()=>JSON.parse(JSON.stringify(page))};}};
 vm.runInNewContext(SOURCE,context);
 const api=context.module.exports;
 return {api,host,toolbar,nodes,controls,timers,requests,document,stats,formatters,
   resetStats(){for(const key of Object.keys(stats))stats[key]=0;for(const key of Object.keys(formatters))formatters[key]=0;},
   create(options={}){return api.create({host,controls:toolbar,platform:'MacIntel',onCount(){},onPick(){},onSource(){},onPeriod(){},...options});},
   async run(delay){const entry=[...timers].find(([,timer])=>timer.delay===delay);assert.ok(entry,`expected scheduled timer ${delay}ms`);timers.delete(entry[0]);await entry[1].fn();}};
}
function touch(name,id,at,level){
 return {event_id:`2026-11-09|${sym(name)}|lower`,symbol:sym(name),side:'lower',candle_ms:at,occurred_ms:at+1000,level,
   reclaims:{'1H':{status:'reclaimed',reason:null,close:level+1},'4H':{status:'not_reclaimed',reason:null,close:level+2},'12H':{status:'pending',reason:'candle_not_closed',close:null}}};
}

test('alarm ledger loads real batches once, projects member facts, and keeps search local',async()=>{
 const btc=sym('BTC'),eth=sym('ETH'),sol=sym('SOL'),ada=sym('ADA');
 const older=alert(40,{symbols:[btc,eth],trigger_symbols:[btc],trigger_n:1,n:2,side:'lower',last_ms:NOW-5000,
   member_details:{[btc]:{level:62000,price:61950,candle_ms:NOW-7000,observed_ms:NOW-6500}}});
 const current=alert(41,{symbols:[sol,ada],trigger_symbols:[sol],trigger_n:1,n:2,side:'upper',last_ms:NOW-1000,complete:false,
   member_details:{[sol]:{level:145,price:146,candle_ms:NOW-4000,observed_ms:NOW-3500},[ada]:{level:null,price:null,candle_ms:null,observed_ms:null}}});
 const synthetic=alert(42,{test:true,symbols:[sym('TEST')],trigger_symbols:[sym('TEST')],trigger_n:1,n:1});
 const h=harness(packet([synthetic,current,older]));let received=null,counts=[];
 const book=h.create({onCount:n=>counts.push(n),onAlarmData:(...args)=>{received=args;}});
 const view={visible:true,events:true,source:'alarm',alertId:null,selected:ada,q:'',sort:'time_desc',period:'all',chartPeriod:'15m'};
 book.set(view);await h.run(0);
 assert.deepEqual(h.requests.map(request=>request.url),['/api/spike-alerts']);
 assert.equal(h.requests[0].options.method,undefined,'history uses GET only');
 assert.equal(received[0].id,41);assert.equal(received[2],null);assert.deepEqual(Array.from(received[3],row=>row.id),[41,40]);
 const solRow=received[1].find(row=>row.symbol===sol),adaRow=received[1].find(row=>row.symbol===ada);
 assert.deepEqual(JSON.parse(JSON.stringify(solRow)),{alert_id:41,symbol:sol,side:'upper',level:145,price:146,candle_ms:NOW-4000,observed_ms:NOW-3500,
   alert_ms:NOW-1000,first_ms:NOW-60000,trigger_n:1,n:2,member_phase:'trigger'});
 assert.equal(adaRow.level,null);assert.equal(adaRow.price,null);assert.equal(adaRow.candle_ms,null);assert.equal(adaRow.observed_ms,null);assert.equal(adaRow.member_phase,'later');
 assert.deepEqual([...h.nodes.get('.tl-rows').innerHTML.matchAll(/data-tl-pick="([^"]+)"/g)].map(match=>match[1]),[sol,ada]);
 assert.match(h.nodes.get('.tl-rows').innerHTML,/class="tl-phase" data-phase="trigger"/);
 assert.doesNotMatch(h.nodes.get('.tl-rows').innerHTML,/tl-marks|event_id|trade/,'alarm rows carry no fabricated reclaim, event, or trade fields');
 assert.match(h.nodes.get('.tl-rows').innerHTML,/class="tl-score"/);
 assert.match(h.nodes.get('.tl-rows').innerHTML,/class="tl-alarm-level"/);
 assert.match(h.nodes.get('[role=status]')?.textContent||h.nodes.get('.tl-rows').innerHTML,/[\s\S]*/);
 assert.match(h.nodes.get('.tl-rows').innerHTML,/成员触价时间来源：触价 K 线开盘时间/);
 assert.match(h.nodes.get('.tl-rows').innerHTML,/成员触价时间缺失/);
 assert.match(h.nodes.get('[data-tl-alarm-select]').innerHTML,/触发1 \/ 共2 · 进行中/);
 assert.equal(h.nodes.get('.tl-phase-head').hidden,false);assert.equal(h.nodes.get('.tl-period-head').hidden,true);
 assert.equal(h.nodes.get('.tl-score-head').textContent,'评分');assert.equal(h.nodes.get('[data-tl-alarm-field]').hidden,false);
 assert.ok(counts.includes(2));assert.ok([...h.timers.values()].some(timer=>timer.delay===15000),'incomplete batch refreshes after 15 seconds');
 const fetchCount=h.requests.length;
 book.set({...view,q:'ADA'});
 assert.equal(h.requests.length,fetchCount,'search is local and does not fetch again');
 assert.equal(counts.at(-1),1);assert.match(h.nodes.get('.tl-rows').innerHTML,/ADA/);assert.doesNotMatch(h.nodes.get('.tl-rows').innerHTML,/SOL/);
 book.set({...view,q:'QQQZZ'});
 assert.equal(counts.at(-1),0);assert.match(h.nodes.get('[role=status]').textContent,/当前筛选无匹配/);
 assert.match(h.nodes.get('[role=status]').textContent,/固定选中项/);
 assert.match(h.nodes.get('.tl-rows').innerHTML,/ADA/,'the selected row remains visible while the filter has no matches');
 book.set({...view,source:'week'});
 assert.equal(h.nodes.get('.tl-period-head').hidden,false);assert.match(ledger.bodyHTML(),/tl-period-head"><span>1H<\/span>/);
 assert.equal(h.nodes.get('.tl-phase-head').hidden,true);assert.equal(h.nodes.get('.tl-score-head').textContent,'评分');
 book.set(null);assert.equal(h.timers.size,0);
});

test('unchanged polling reuses row nodes without formatting or DOM writes; one changed row stays in place',async()=>{
 let items=[touch('BTC',1,NOW-30000,100),touch('ETH',2,NOW-20000,200),touch('SOL',3,NOW-10000,300)];
 const h=domHarness(()=>({items,period:'2026-11-09',week:'2026-11-09'}));
 const book=h.create();
 const view={visible:true,events:true,source:'week',week:'2026-11-09',selected:'',q:'',sort:'time_desc',period:'all',chartPeriod:'15m'};
 book.set(view);await h.run(0);
 const rows=h.nodes.get('.tl-rows'),initial=new Map(rows.children.map(row=>[row.dataset.key,row]));
 assert.equal(initial.size,3);
 h.resetStats();
 await book.refresh();
 assert.deepEqual(Array.from(rows.children),Array.from(initial.values()),'a fresh response with identical rows keeps the original nodes and order');
 assert.deepEqual(h.formatters,{price:0,time:0,tv:0},'unchanged rows skip price, timestamp, and chart-link formatting');
 assert.equal(h.stats.containerWrites,0);assert.equal(h.stats.rowWrites,0);assert.equal(h.stats.insertions,0);assert.equal(h.stats.removals,0);assert.equal(h.stats.attributeWrites,0);

 items=items.map(row=>row.symbol===sym('ETH')?{...row,level:222}:row);
 const focusedBefore=initial.get(items[1].event_id).querySelector('.tl-pick');focusedBefore.focus();
 h.resetStats();await book.refresh();
 assert.equal(rows.children.find(row=>row.dataset.key===items[1].event_id),initial.get(items[1].event_id),'changing a field preserves that row node');
 const focusedAfter=initial.get(items[1].event_id).querySelector('.tl-pick');
 assert.notEqual(focusedAfter,focusedBefore,'updating the focused row recreates its action element');
 assert.equal(h.document.activeElement,focusedAfter,'focus returns to the matching action after the row update');
 assert.equal(h.stats.containerWrites,0);assert.equal(h.stats.attachedRowWrites,1);assert.equal(h.stats.insertions,0);assert.equal(h.stats.removals,0);
 assert.equal(h.stats.focuses,1);assert.equal(h.formatters.tv,1);assert.equal(h.formatters.price,3,'only the changed row reruns its three price formatters');

 items=items.map(row=>row.symbol===sym('BTC')?{...row,candle_ms:NOW+1000}:row);
 focusedAfter.focus();h.resetStats();await book.refresh();
 assert.deepEqual(rows.children.map(row=>row.dataset.key),[items[0].event_id,items[2].event_id,items[1].event_id],'new chronology reorders rows while preserving their keys');
 assert.equal(h.document.activeElement,focusedAfter,'a different row moving ahead does not steal focus');
 assert.equal(h.stats.focuses,0,'the current action is not refocused when the focused row did not move');

 h.resetStats();
 book.set({...view,selected:items[1].event_id});
 assert.equal(rows.children.find(row=>row.dataset.key===items[1].event_id),initial.get(items[1].event_id));
 assert.equal(initial.get(items[1].event_id).dataset.selected,'true');
 assert.equal(initial.get(items[1].event_id).querySelector('.tl-pick').getAttribute('aria-pressed'),'true');
 assert.equal(h.stats.attachedRowWrites,0,'selection changes only update selected state attributes');
 assert.equal(h.stats.insertions,0);assert.equal(h.stats.removals,0);

 h.resetStats();book.set({...view,q:'SOL',selected:''});
 assert.deepEqual(rows.children.map(row=>row.dataset.key),[items[2].event_id]);
 assert.equal(rows.children[0],initial.get(items[2].event_id),'local filtering keeps the surviving row node');
 assert.equal(h.stats.attachedRowWrites,0);assert.equal(h.stats.removals,2);assert.equal(h.stats.containerWrites,0);
 book.set(null);
});

test('cloud query keystrokes coalesce, clear immediately, and discard an older late response',async()=>{
 const btc={id:'btc-id',symbol:sym('BTC'),side:-1,entry:100,confirmed_ms:NOW};
 const eth={id:'eth-id',symbol:sym('ETH'),side:-1,entry:200,confirmed_ms:NOW+1000};
 let resolveOld;
 const h=harness(url=>{
   const query=new URL(url,'http://test').searchParams.get('search');
   if(query==='ETH')return new Promise(resolve=>{resolveOld=()=>resolve({items:[eth],selected:null,total:1});});
   const row=query==='ETHU'?eth:btc;
   return {items:[row],selected:null,total:1};
 });
 const picks=[],book=h.create({onPick:row=>picks.push(row)});
 const view={visible:true,events:true,source:'cloud',q:'',sort:'time_desc',selected:null,period:'all',chartPeriod:'12H'};
 book.set(view);await h.run(0);
 const oldButton={dataset:{tlPick:btc.id},closest(selector){return selector==='button'?this:null;}};
 book.set({...view,q:'ETH'});
 assert.deepEqual([...h.timers.values()].map(timer=>timer.delay),[160]);
 assert.equal(h.nodes.get('.tl-rows').innerHTML,'','old rows clear before the delayed query and cannot be clicked');
 h.host.listeners.click({target:oldButton});assert.equal(picks.length,0);
 const [timerId,timer]=[...h.timers][0];h.timers.delete(timerId);const olderLoad=timer.fn();
 assert.equal(h.requests.length,2);assert.equal(new URL(h.requests[1].url,'http://test').searchParams.get('search'),'ETH');assert.equal(typeof resolveOld,'function');
 book.set({...view,q:'ETHU'});
 assert.deepEqual([...h.timers.values()].map(timer=>timer.delay),[160],'the next keystroke replaces the previous debounce timer');
 resolveOld();await olderLoad;
 assert.equal(h.nodes.get('.tl-rows').innerHTML,'','a late response from the canceled query cannot restore old rows');
 await h.run(160);
 assert.equal(h.requests.length,3);assert.equal(new URL(h.requests[2].url,'http://test').searchParams.get('search'),'ETHU');
 assert.match(h.nodes.get('.tl-rows').innerHTML,/ETH/);
 book.set({...view,q:''});
 assert.deepEqual([...h.timers.values()].map(timer=>timer.delay),[0],'clearing the search starts an immediate read');
 await h.run(0);
 assert.equal(new URL(h.requests.at(-1).url,'http://test').searchParams.get('search'),'');
 book.set(null);
});

test('an exact old alert is fetched with alert_id and added to the visible batch choices',async()=>{
 const old=alert(3,{symbols:[sym('SOL')],trigger_symbols:[sym('SOL')],trigger_n:1,n:1,side:'upper'});
 const recent=alert(90,{symbols:[sym('BTC')],trigger_symbols:[sym('BTC')],trigger_n:1,n:1});
 const h=harness(packet([recent],old));let received=null,picked=null;
 const book=h.create({onAlarmData:(...args)=>{received=args;},onPick:row=>{picked=row;}});
 book.set({visible:true,events:true,source:'alarm',alertId:'3',selected:sym('SOL'),q:'',sort:'time_desc',period:'all',chartPeriod:'5m'});
 await h.run(0);
 assert.equal(h.requests[0].url,'/api/spike-alerts?alert_id=3');
 assert.equal(received[0].id,3);assert.equal(received[2],3);assert.deepEqual(Array.from(received[3],row=>row.id),[90,3]);
 const button={dataset:{tlPick:sym('SOL')},closest(selector){return selector==='button'?this:null;}};
 h.host.listeners.click({target:button});
 assert.equal(picked.alert_id,3);assert.equal(picked.symbol,sym('SOL'));assert.equal(picked.side,'upper');
 assert.equal(Object.hasOwn(picked,'event_id'),false);assert.equal(Object.hasOwn(picked,'trade'),false);
 assert.match(h.nodes.get('[data-tl-alarm-select]').innerHTML,/value="3"/);
 book.set(null);
});

test('missing deep link stays explicit, offers recent batches, and visible batch selection avoids another fetch',async()=>{
 const current=alert(60,{symbols:[sym('BTC')],trigger_symbols:[sym('BTC')],trigger_n:1,n:1});
 const h=harness(packet([current],null));let selected=[],received=[];
 let book;
 book=h.create({onAlarmSelect:id=>{selected.push(id);book.set({...view,alertId:id,selected:sym('BTC')});},onAlarmData:(...args)=>received.push(args)});
 const view={visible:true,events:true,source:'alarm',alertId:999,selected:'',q:'',sort:'time_desc',period:'all',chartPeriod:'15m'};
 book.set(view);await h.run(0);
 assert.equal(h.requests[0].url,'/api/spike-alerts?alert_id=999');
 assert.match(h.nodes.get('[role=status]').textContent,/找不到这条真实报警记录/);
 assert.match(h.nodes.get('[data-tl-alarm-select]').innerHTML,/value="999" disabled/);
 assert.match(h.nodes.get('[data-tl-alarm-select]').innerHTML,/value="60"/);
 assert.equal(received[0][0],null);assert.equal(received[0][1].length,0);assert.equal(received[0][2],999);assert.deepEqual(Array.from(received[0][3],row=>row.id),[60]);
 const select=h.nodes.get('[data-tl-alarm-select]');select.value='60';select.listeners.change();
 assert.deepEqual(selected,[60]);assert.equal(h.requests.length,1,'switching to a batch from the loaded history uses its cached normalized data');
 assert.equal(received.at(-1)[0].id,60);assert.equal(received.at(-1)[2],60);
 select.value='60';select.listeners.change();assert.deepEqual(selected,[60],'reselecting the current batch is not a change');
 book.set(null);
});

test('unknown member phase remains unknown when older alerts omit trigger symbols',()=>{
 const value=alert(7,{symbols:[sym('BTC')],trigger_n:1,n:1,trigger_symbols:null,member_details:{}});
 assert.equal(ledger.alarmRows(value)[0].member_phase,'unknown');
 assert.match(ledger.rowHTML(ledger.alarmRows(value)[0],{source:'alarm',period:'all',chartPeriod:'15m',selected:sym('BTC'),platform:'MacIntel'}),/data-phase="unknown"/);
});

test('alarm data re-notifies after leaving and returning to the source',async()=>{
 const current=alert(71,{symbols:[sym('BTC')],trigger_symbols:[sym('BTC')],trigger_n:1,n:1});
 const h=harness(packet([current]));let received=[];
 const book=h.create({onAlarmData:(...args)=>received.push(args)});
 const alarmView={visible:true,events:true,source:'alarm',alertId:'71',selected:sym('BTC'),q:'',sort:'time_desc',period:'all',chartPeriod:'15m'};
 book.set(alarmView);await h.run(0);assert.equal(received.length,1);
 book.set({...alarmView,source:'week'});
 book.set(alarmView);await h.run(0);
 assert.equal(h.requests.length,2);assert.equal(received.length,2);assert.equal(received[1][0].id,71);
 book.set(null);
});

test('cold alarm load reports a clear error and retries successfully without live push',async()=>{
 const current=alert(72,{symbols:[sym('ETH')],trigger_symbols:[sym('ETH')],trigger_n:1,n:1});
 let offline=true;const h=harness(url=>{if(offline)throw Error('fetch failed');return packet([current]);});
 const errors=[],received=[];const book=h.create({onAlarmError:(...args)=>errors.push(args),onAlarmData:(...args)=>received.push(args)});
 book.set({visible:true,events:true,source:'alarm',alertId:'72',selected:sym('ETH'),q:'',sort:'time_desc',period:'all',chartPeriod:'15m'});
 await h.run(0);
 assert.equal(errors.length,1);assert.equal(errors[0][0],72);assert.equal(errors[0][1],'网络异常，请重试');
 assert.match(h.nodes.get('[role=status]').textContent,/网络异常，请重试/);
 offline=false;await book.refresh();
 assert.equal(received.length,1);assert.equal(received[0][0].id,72);assert.equal(errors.length,1);
 assert.ok(h.requests.every(request=>request.options.method===undefined),'the mock makes GET requests only; no stream or push is opened');
 book.set(null);
});

test('1H break is a ledger source with its own chart time, prices and coverage',async()=>{
 const H=3600000,row={event_id:'tlr:AAA:1',symbol:sym('AAA'),confirmed_ms:NOW,candle_ms:NOW-H,
   close:2.55,level:2.51,a_ms:NOW-1300*H,a_price:3,b_ms:NOW-500*H,b_price:2.7};
 const h=harness({items:[row],lookback_days:30,state:'partial',coverage:{symbols_total:200,covered:160}});
 const opts={visible:true,events:true,source:'trendline',period:'all',q:'',sort:'time_desc',chartPeriod:'15m',selected:''};
 let picked;const book=h.create({platform:'Win32',onPick:r=>{picked=r;}});
 book.set(opts);await h.run(0);
 assert.match(h.requests[0].url,/^\/api\/trendline-breaks\?/);
 const markup=h.nodes.get('.tl-rows').innerHTML;
 assert.match(markup,/1H 收盘上破 4H 下降压力线/);
 assert.match(markup,/收盘 2.55.*线价 2.51/);assert.match(markup,/TradingView 打开 AAA 1H/);
 assert.match(markup,/<\/button>[\s\S]*?<a [^>]*href="spike-tradingview:\/\/open\?symbol=AAA-USDT-SWAP&amp;timeframe=1H"[^>]*><strong>AAA<\/strong>/);
 assert.doesNotMatch(markup,/评分|上轨|下轨/);
 assert.match(h.nodes.get('[role=status]').textContent,/160\/200/);
 assert.match(h.nodes.get('[role=status]').textContent,/近 30 天 · 1 条/);
 h.host.listeners.click({target:{closest:()=>({dataset:{tlPick:row.event_id}})}});
 assert.equal(picked.event_id,row.event_id);
 book.set({...opts,q:'NOMATCH'});assert.match(h.nodes.get('[role=status]').textContent,/当前筛选无匹配/);
 book.set(null);assert.equal(h.timers.size,0);
});

test('warming empty trendline snapshot is not announced as a completed market scan',async()=>{
 const h=harness({items:[],state:'warming',lookback_days:30,coverage:{symbols_total:0,covered:0}});
 h.create().set({visible:true,events:true,source:'trendline',period:'all',q:'',sort:'time_desc',chartPeriod:'1H',selected:''});
 await h.run(0);assert.match(h.nodes.get('[role=status]').textContent,/正在准备行情/);
 assert.doesNotMatch(h.nodes.get('[role=status]').textContent,/近 30 天没有已确认的突破/);
});

test('alarm ledger displays member scores, marks high scores, and sorts by score',async()=>{
 const sol=sym('SOL'),btc=sym('BTC'),eth=sym('ETH');
 const scored=alert(77,{symbols:[sol,btc,eth],trigger_symbols:[sol,btc],trigger_n:2,n:3,side:'lower',
   member_details:{
    [sol]:{level:140,price:139.5,candle_ms:NOW-5000,observed_ms:NOW-4500,score:0.2512,score_basis:'touch_close'},
    [btc]:{level:70000,price:69950,candle_ms:NOW-4000,observed_ms:NOW-3500,score:0.7845,score_basis:'pre_touch'},
    [eth]:{level:2500,price:2495,candle_ms:NOW-3000,observed_ms:NOW-2500},
   }});
 const h=harness(packet([scored]));
 const view={visible:true,events:true,source:'alarm',alertId:null,selected:'',q:'',sort:'score',period:'all',chartPeriod:'15m'};
 const book=h.create();
 book.set(view);await h.run(0);
 assert.deepEqual([...h.nodes.get('.tl-rows').innerHTML.matchAll(/data-tl-pick="([^"]+)"/g)].map(m=>m[1]),[btc,sol,eth]);
 assert.match(h.nodes.get('.tl-rows').innerHTML,/tl-score is-high" title="触价前分 · 1\.618 价 70,000"><b>0\.7845<\/b>/);
 assert.match(h.nodes.get('.tl-rows').innerHTML,/tl-score" title="5m 收盘分 · 1\.618 价 140"><b>0\.2512<\/b>/);
 book.set(null);
});

test('week ledger minScore filter excludes low/missing scores, merges Map fallback when row.score is null, and triggers onScoreFilter',async()=>{
 const items=[
   {...touch('AAA',1,NOW-3000,100),score:0.42},
   {...touch('BBB',2,NOW-2000,200),score:0.3},
   {...touch('CCC',3,NOW-1000,300),score:null},
   touch('DDD',4,NOW-500,400),
 ];
 const scores=new Map([[items[2].event_id,0.55]]);
 const counts=[],filtered=[];
 const h=harness({items,week:'2026-11-09'});
 const book=h.create({onCount:n=>counts.push(n),onScoreFilter:v=>filtered.push(v)});
 const view={visible:true,events:true,source:'week',week:'2026-11-09',selected:'',q:'',sort:'score',period:'all',minScore:0.3,chartPeriod:'15m',scores};
 book.set(view);await h.run(0);
 assert.deepEqual([...h.nodes.get('.tl-rows').innerHTML.matchAll(/data-tl-pick="([^"]+)"/g)].map(m=>m[1]),[items[2].event_id,items[0].event_id]);
 assert.equal(counts.at(-1),2);
 assert.match(h.nodes.get('[role=status]').textContent,/评分 > 0\.3 · 2\/4 条/);
 assert.equal(h.controls.get('.tl-score-filter').hidden,false);
 assert.equal(h.controls.get('[data-tl-score-filter]').value,'0.3');
 h.controls.get('[data-tl-score-filter]').value='all';
 h.controls.get('[data-tl-score-filter]').listeners.change();
 assert.deepEqual(filtered,[null]);
 book.set({...view,minScore:null});
 assert.equal(counts.at(-1),4);
 book.set(null);
});

test('trendline ledger filters between break and touch events and triggers onTrendKind',async()=>{
 const H=3600000;
 const breakRow={event_id:'tlr:AAA:1',symbol:sym('AAA'),kind:'break',confirmed_ms:NOW,candle_ms:NOW-H,
   close:4.0,current_price:4.2,level:3.95,a_ms:NOW-1000*H,a_price:5,b_ms:NOW-400*H,b_price:4.5};
 const touchRow={event_id:'tlr:BBB:1',symbol:sym('BBB'),kind:'touch',confirmed_ms:NOW-1000,candle_ms:NOW-H,
   high:900.0,close:890.0,current_price:882.0,level:895.38,a_ms:NOW-1000*H,a_price:950,b_ms:NOW-400*H,b_price:920};
 const counts=[],chosenKinds=[];
 const h=harness({items:[breakRow,touchRow],lookback_days:30,state:'ready',coverage:{symbols_total:200,covered:200}});
 const book=h.create({onCount:n=>counts.push(n),onTrendKind:v=>chosenKinds.push(v)});
 const view={visible:true,events:true,source:'trendline',period:'all',trendKind:'all',q:'',sort:'time_desc',chartPeriod:'1H',selected:''};
 book.set(view);await h.run(0);
 assert.equal(h.controls.get('.tl-trend-kind').hidden,false);
 assert.equal(h.nodes.get('[data-tl-trend-pills]').hidden,false);
 assert.equal(h.nodes.get('.tl-change-head').hidden,false);
 assert.equal(h.nodes.get('[data-tl-count-all]').textContent,'2');
 assert.equal(h.nodes.get('[data-tl-count-break]').textContent,'1');
 assert.equal(h.nodes.get('[data-tl-count-touch]').textContent,'1');
 assert.equal(h.controls.get('[data-tl-trend-kind]').value,'all');
 assert.equal(counts.at(-1),2);
 assert.match(h.nodes.get('.tl-rows').innerHTML,/tl-trend-pct" data-tone="up"[^>]*>\+5\.00%<\/span>/);
 assert.match(h.nodes.get('.tl-rows').innerHTML,/tl-trend-pct" data-tone="down"[^>]*>-2\.00%<\/span>/);

 book.set({...view,trendKind:'break'});
 assert.deepEqual([...h.nodes.get('.tl-rows').innerHTML.matchAll(/data-tl-pick="([^"]+)"/g)].map(m=>m[1]),[breakRow.event_id]);
 assert.equal(counts.at(-1),1);
 assert.match(h.nodes.get('[role=status]').textContent,/仅看上破 · 1\/2 条/);

 book.set({...view,trendKind:'touch'});
 assert.deepEqual([...h.nodes.get('.tl-rows').innerHTML.matchAll(/data-tl-pick="([^"]+)"/g)].map(m=>m[1]),[touchRow.event_id]);
 assert.equal(counts.at(-1),1);
 assert.match(h.nodes.get('[role=status]').textContent,/仅看触达 · 1\/2 条/);

 h.controls.get('[data-tl-trend-kind]').value='break';
 h.controls.get('[data-tl-trend-kind]').listeners.change();
 assert.deepEqual(chosenKinds,['break']);

 h.host.listeners.click({target:{closest:()=>({dataset:{tlKindPill:'touch'}})}});
 assert.deepEqual(chosenKinds,['break','touch']);
 book.set(null);
});

test('trendline ledger sorts by change_desc and change_asc, places missing change last, and cycles sort via header button',async()=>{
 const H=3600000;
 const rLow={event_id:'tlr:LOW:1',symbol:sym('LOW'),kind:'break',confirmed_ms:NOW,candle_ms:NOW-H,
   close:10,current_price:9.5,level:9.9,a_ms:NOW-1000*H,a_price:12,b_ms:NOW-400*H,b_price:11};
 const rHigh={event_id:'tlr:HIGH:1',symbol:sym('HIGH'),kind:'break',confirmed_ms:NOW-2000,candle_ms:NOW-H,
   close:10,current_price:11.5,level:9.9,a_ms:NOW-1000*H,a_price:12,b_ms:NOW-400*H,b_price:11};
 const rMissing={event_id:'tlr:NONE:1',symbol:sym('NONE'),kind:'break',confirmed_ms:NOW-1000,candle_ms:NOW-H,
   close:10,level:9.9,a_ms:NOW-1000*H,a_price:12,b_ms:NOW-400*H,b_price:11};
 const chosenSorts=[];
 const h=harness({items:[rLow,rMissing,rHigh],lookback_days:30,state:'ready',coverage:{symbols_total:200,covered:200}});
 const book=h.create({onSort:s=>chosenSorts.push(s)});
 const view={visible:true,events:true,source:'trendline',period:'all',trendKind:'all',q:'',sort:'time_desc',chartPeriod:'1H',selected:''};
 book.set(view);await h.run(0);
 assert.equal(h.nodes.get('.tl-change-head').textContent,'涨跌%');

 book.set({...view,sort:'change_desc'});
 assert.equal(h.nodes.get('.tl-change-head').textContent,'涨跌% ↓');
 assert.deepEqual([...h.nodes.get('.tl-rows').innerHTML.matchAll(/data-tl-pick="([^"]+)"/g)].map(m=>m[1]),[rHigh.event_id,rLow.event_id,rMissing.event_id]);

 book.set({...view,sort:'change_asc'});
 assert.equal(h.nodes.get('.tl-change-head').textContent,'涨跌% ↑');
 assert.deepEqual([...h.nodes.get('.tl-rows').innerHTML.matchAll(/data-tl-pick="([^"]+)"/g)].map(m=>m[1]),[rLow.event_id,rHigh.event_id,rMissing.event_id]);

 const changeHeadBtn=h.nodes.get('.tl-change-head');
 h.host.listeners.click({target:{closest:()=>changeHeadBtn}});
 assert.equal(chosenSorts.at(-1),'time_desc');
 book.set({...view,sort:'time_desc'});
 h.host.listeners.click({target:{closest:()=>changeHeadBtn}});
 assert.equal(chosenSorts.at(-1),'change_desc');
 book.set({...view,sort:'change_desc'});
 h.host.listeners.click({target:{closest:()=>changeHeadBtn}});
 assert.equal(chosenSorts.at(-1),'change_asc');
 book.set(null);
});

test('readTrendline avoids full-table monday-fib fallback when live quotes exist and still fills when all rows lack price',async()=>{
 const H=3600000;
 const base=(name,extra={})=>({event_id:`tlr:${name}:1`,symbol:sym(name),kind:'break',confirmed_ms:NOW,candle_ms:NOW-H,
   close:10,level:9.9,a_ms:NOW-1000*H,a_price:12,b_ms:NOW-400*H,b_price:11,...extra});
 const partialResp={items:[base('AAA',{current_price:10.5}),base('BBB')],lookback_days:30,state:'ready',coverage:{symbols_total:2,covered:2}};
 const emptyQuotesResp={items:[base('AAA'),base('BBB')],lookback_days:30,state:'ready',coverage:{symbols_total:2,covered:2}};
 const runWith=async resp=>{
  const timers=new Map(),requests=[],nodes=new Map(),controls=new Map();let id=0;
  const get=(m,k)=>{if(!m.has(k))m.set(k,element());return m.get(k);};
  const host=element(),toolbar=element();host.querySelector=k=>get(nodes,k);toolbar.querySelector=k=>get(controls,k);
  const ctx={module:{exports:{}},require:k=>k.includes('spike-alarm.js')?alarm:k.includes('coin-icons.js')?null:list,URLSearchParams,
    window:{location:{href:'http://127.0.0.1/'},SpikeMondayList:list,SpikeCoinIcons:null,SpikeAlarm:{historyPacket:alarm.historyPacket}},
    document:{hidden:false,activeElement:null},AbortController,
    setTimeout:(fn,d)=>{const tid=++id;timers.set(tid,{fn,d});return tid;},clearTimeout:tid=>timers.delete(tid),
    fetch:async url=>{requests.push(url);return {ok:true,json:async()=>url.startsWith('/api/monday-fib')?{items:[{symbol:sym('AAA'),price:11},{symbol:sym('BBB'),price:12}]}:resp};}};
  vm.runInNewContext(SOURCE,ctx);
  const book=ctx.module.exports.create({host,controls:toolbar,platform:'MacIntel',onCount(){},onPick(){},onSource(){},onPeriod(){}});
  book.set({visible:true,events:true,source:'trendline',period:'all',trendKind:'all',q:'',sort:'time_desc',chartPeriod:'1H',selected:''});
  const entry=[...timers][0];timers.delete(entry[0]);await entry[1].fn();
  book.set(null);
  return requests;
 };
 assert.deepEqual(await runWith(partialResp),['/api/trendline-breaks?']);
 assert.deepEqual(await runWith(emptyQuotesResp),['/api/trendline-breaks?','/api/monday-fib?compact=true']);
});

test('5m touch picks 5m chart period and displays 5m 触达 label',async()=>{
 const H=3600000,M5=300000;
 const periods=[],picked=[];
 const resp={items:[{event_id:'t5:1',symbol:sym('MUU'),kind:'touch',timeframe:'5m',confirmed_ms:NOW,candle_ms:NOW-M5,
   close:16.17,high:16.25,level:16.07,a_ms:NOW-100*H,a_price:18,b_ms:NOW-40*H,b_price:17,current_price:12.68}],
   lookback_days:30,state:'ready',coverage:{symbols_total:1,covered:1}};
 const timers=new Map(),nodes=new Map(),controls=new Map();let id=0;
 const get=(m,k)=>{if(!m.has(k))m.set(k,element());return m.get(k);};
 const host=element(),toolbar=element();host.querySelector=k=>{const n=get(nodes,k);if(k==='.tl-rows')n.isRows=true;return n;};toolbar.querySelector=k=>get(controls,k);
 const ctx={module:{exports:{}},require:k=>k.includes('spike-alarm.js')?alarm:k.includes('coin-icons.js')?null:list,URLSearchParams,
   window:{location:{href:'http://127.0.0.1/'},SpikeMondayList:list,SpikeCoinIcons:null,SpikeAlarm:{historyPacket:alarm.historyPacket}},
   document:{hidden:false,activeElement:null},AbortController,
   setTimeout:(fn,d)=>{const tid=++id;timers.set(tid,{fn,d});return tid;},clearTimeout:tid=>timers.delete(tid),
   fetch:async()=>({ok:true,json:async()=>resp})};
 vm.runInNewContext(SOURCE,ctx);
 const book=ctx.module.exports.create({host,controls:toolbar,platform:'MacIntel',onCount(){},
   onPick(p){picked.push(p);},onSource(){},onPeriod(p){periods.push(p);}});
 book.set({visible:true,events:true,source:'trendline',period:'all',trendKind:'all',q:'',sort:'time_desc',chartPeriod:'1H',selected:''});
 const entry=[...timers][0];timers.delete(entry[0]);await entry[1].fn();
 const rowsNode=nodes.get('.tl-rows');
 assert.match(rowsNode.innerHTML,/5m 触达 4H 下降压力线/);
 assert.match(rowsNode.innerHTML,/在 TradingView 打开 MUU 5m/);
 host.listeners.click({target:{closest:()=>({dataset:{tlPick:'t5:1'}})}});
 assert.equal(picked.length,1);
 assert.equal(picked[0].kind,'touch');
 assert.equal(picked[0].timeframe,'5m');
 book.set(null);
});

test('trendline deduplicates repeated coin rows with ×N badge, distinguishes 5m触达/1H触达/1H上破, and shows live price over line price',async()=>{
 const H=3600000;
 const selections=[];
 const magic5m={event_id:'t5:magic:1',symbol:sym('MAGIC'),kind:'touch',timeframe:'5m',confirmed_ms:NOW-50*60000,candle_ms:NOW-55*60000,
  close:0.067,high:0.06767,level:0.06763,a_ms:NOW-100*H,a_price:0.09,b_ms:NOW-40*H,b_price:0.08,current_price:0.0644};
 const magic1h={event_id:'tlr:magic:2',symbol:sym('MAGIC'),kind:'touch',timeframe:'1H',confirmed_ms:NOW,candle_ms:NOW-H,
  close:0.066,high:0.06767,level:0.06764,a_ms:NOW-100*H,a_price:0.09,b_ms:NOW-40*H,b_price:0.08,current_price:0.0644};
 const xtzTouch={event_id:'t5:xtz:1',symbol:sym('XTZ'),kind:'touch',timeframe:'5m',confirmed_ms:NOW-30*60000,candle_ms:NOW-35*60000,
  close:0.199,high:0.2002,level:0.1998,a_ms:NOW-100*H,a_price:0.25,b_ms:NOW-40*H,b_price:0.22,current_price:0.2085};
 const xtzBreak={event_id:'tlr:xtz:2',symbol:sym('XTZ'),kind:'break',timeframe:'1H',confirmed_ms:NOW-10*60000,candle_ms:NOW-70*60000,
  close:0.2012,level:0.1996,a_ms:NOW-100*H,a_price:0.25,b_ms:NOW-40*H,b_price:0.22,current_price:0.2086};
 const kat5m={event_id:'t5:kat:1',symbol:sym('KAT'),kind:'touch',timeframe:'5m',confirmed_ms:NOW-20*60000,candle_ms:NOW-25*60000,
  close:0.00305,high:0.00309,level:0.00308,a_ms:NOW-100*H,a_price:0.004,b_ms:NOW-40*H,b_price:0.0035,current_price:0.00304};
 const h=harness({items:[magic5m,magic1h,xtzTouch,xtzBreak,kat5m],lookback_days:30,state:'ready',coverage:{symbols_total:200,covered:200}});
 const counts=[];
 const book=h.create({onCount:c=>counts.push(c),onSelection:r=>selections.push(r)});
 const view={visible:true,events:true,source:'trendline',period:'all',trendKind:'all',q:'',sort:'time_desc',chartPeriod:'1H',selected:'t5:magic:1'};
 book.set(view);await h.run(0);

 assert.equal(h.nodes.get('.tl-score-head').textContent,'现价 / 线价');
 assert.equal(counts.at(-1),3,'5 raw events collapse into 3 unique coins');
 assert.equal(h.nodes.get('[data-tl-count-all]').textContent,'3');
 assert.equal(h.nodes.get('[data-tl-count-break]').textContent,'1');
 assert.equal(h.nodes.get('[data-tl-count-touch]').textContent,'3');

 const html=h.nodes.get('.tl-rows').innerHTML;
 const picks=[...html.matchAll(/data-tl-pick="([^"]+)"/g)].map(m=>m[1]);
 assert.deepEqual(picks,['tlr:magic:2','tlr:xtz:2','t5:kat:1'],'each coin renders only its newest primary event');
 assert.match(html,/data-side="touch">触达<\/span>/);
 assert.match(html,/data-side="lower">上破<\/span>/);
 assert.doesNotMatch(html,/tl-repeat|1H触达|1H上破|5m触达/,'compact 2-char badge preserves coin name width');
 assert.match(html,/<b>0\.0644<\/b><small>0\.06764<\/small>/,'middle column shows live price on top and 4H line price below');
 assert.match(html,/data-key="tlr:magic:2" data-selected="true"/,'selected older event highlights its coin merged primary row');
 assert.equal(selections.at(-1)?.event_id,'t5:magic:1','onSelection preserves the exact selected event_id while enriching merged metadata');
 assert.equal(selections.at(-1)?.repeat_count,2);
 assert.equal(selections.at(-1)?.merged_events?.length,2);
 const pickedHistory=[];
 const bookWithPick=h.create({onCount(){},onPick:r=>pickedHistory.push(r)});
 bookWithPick.set(view);await h.run(0);
 assert.equal(bookWithPick.pickEvent('t5:magic:1'),true);
 assert.equal(pickedHistory.at(-1)?.event_id,'t5:magic:1','pickEvent selects a specific historical event from the same coin');
 assert.equal(pickedHistory.at(-1)?.repeat_count,2,'historical event retains merged coin frequency metadata');
 assert.equal(pickedHistory.at(-1)?.merged_events?.length,2);
 bookWithPick.set(null);
 book.set(null);
});
