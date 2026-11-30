'use strict';
const test=require('node:test'), assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path'), vm=require('node:vm');
const paper=require('../../yoyo/monitor/static/monday-reclaim-paper.js');
const book=require('../../yoyo/monitor/static/reclaim-strategy-book.js');
const ledger=require('../../yoyo/monitor/static/touch-ledger.js');
const list=require('../../yoyo/monitor/static/monday-list-model.js');
const icons=require('../../yoyo/monitor/static/coin-icons.js');

const ROOT_DIR=path.resolve(__dirname,'../..');
function cloudFixture(){
  const time=1794584456851;
  const position={symbol:'ISRG-USDT-SWAP',side:1,status:'open',event_id:'cloud-A',entry_ms:time-60000,
    confirmed_ms:time-90000,entry_price:100,mark_price:102,initial_notional_usdt:100,remaining_qty:1,risk_distance:2};
  return {strategy_id:'live-cloud-v17',mode:'paper',heartbeat_ms:time,rule:{slots:9,leverage:1.5},
    account:{start_equity:1000,equity:1001,realized_pnl:1,leverage:1.5},positions:[position],
    recent_trades:[{...position,event_id:'cloud-B',status:'closed',exit_price:101,exit_ms:time,realized_pnl:1}],
    recent_decisions:[{...position,status:'opened'},{...position,status:'skipped',reason:'duplicate_symbol'}]};
}

function makeStubElement(tag='div'){
  const attrs=new Map(), cls=new Set(), listeners=new Map(), styleProps=new Map(), selectors=new Map();
  let html='', text='', parent=null;
  const el={
    tagName:tag.toUpperCase(), dataset:{}, hidden:false, open:false, disabled:false, scrollTop:0, value:'', inert:false,
    style:{setProperty:(k,v)=>styleProps.set(k,String(v)),removeProperty:k=>styleProps.delete(k),getPropertyValue:k=>styleProps.get(k)||''},
    classList:{
      add:c=>cls.add(c), remove:c=>cls.delete(c), contains:c=>cls.has(c),
      toggle:(c,v)=>v===undefined?(cls.has(c)?(cls.delete(c),false):(cls.add(c),true)):(v?(cls.add(c),true):(cls.delete(c),false))
    },
    setAttribute(k,v){
      attrs.set(k,String(v));
      if(k.startsWith('data-')){
        const prop=k.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase());
        el.dataset[prop]=String(v);
      }
    },
    getAttribute:k=>attrs.get(k)??null,
    hasAttribute:k=>attrs.has(k),
    addEventListener(type,fn){if(!listeners.has(type))listeners.set(type,[]);listeners.get(type).push(fn);},
    dispatch(type,ev={}){for(const fn of listeners.get(type)||[])fn({preventDefault(){},stopPropagation(){},button:0,pointerId:1,detail:1,...ev});},
    append(...nodes){for(const n of nodes)if(n&&typeof n==='object')el.children.push(n);},
    prepend(...nodes){for(const n of nodes.reverse())if(n&&typeof n==='object')el.children.unshift(n);},
    insertBefore(n){if(n&&typeof n==='object')el.children.push(n);},
    replaceChildren(...nodes){el.children.length=0;for(const n of nodes)if(n&&typeof n==='object')el.children.push(n);},
    scrollTo(){}, contains:()=>false, focus(){}, children:[],
    showModal(){el.open=true;}, close(){el.open=false;},
    showPopover(){el._popover=true;}, hidePopover(){el._popover=false;},
    matches:s=>s===':popover-open'?!!el._popover:false,
    getBoundingClientRect:()=>({top:0,left:0,right:120,bottom:100,width:120,height:40}),
    getAnimations:()=>[],
    closest:()=>null,
    querySelectorAll:()=>[],
    querySelector(s){if(!selectors.has(s))selectors.set(s,makeStubElement('div'));return selectors.get(s);},
    get parentElement(){if(!parent)parent=makeStubElement('div');return parent;},
    setPointerCapture(){},
    set innerHTML(v){html=String(v);}, get innerHTML(){return html;},
    set textContent(v){text=String(v);}, get textContent(){return text;},
    _selectors:selectors, _styleProps:styleProps, _attrs:attrs,
  };
  return el;
}

test('live-cloud-v17 projects forward snapshot, routes, filters, summarizes and renders without manual close',()=>{
  const raw=cloudFixture();
  assert.ok(paper.SELECTABLE_TRACKS.includes('live-cloud-v17'));
  assert.equal(paper.TRACKS.includes('live-cloud-v17'),false);

  const first=paper.projectCloudForward(raw,1794584456851);
  const second=paper.projectCloudForward(raw,1794584456851);
  assert.equal(first.track.open.length,raw.positions.length);
  assert.ok(first.track.closed.length>0);
  assert.ok(first.meta.signals.some(s=>s.status==='opened'));
  assert.ok(first.meta.signals.some(s=>s.status==='skipped'));
  assert.deepEqual(first.track.open.map(r=>r.id),second.track.open.map(r=>r.id),'cloud IDs must remain deterministic across refreshes');
  for(const pos of first.track.open){
    assert.ok(Number.isInteger(pos.id)&&pos.id>0);
    assert.equal(pos.taken,1);
    assert.ok(pos.notional>0&&pos.entry>0&&pos.fill_ms>0);
  }

  const parsed=paper.route({track:'live-cloud-v17',tab:'closed',ledger:'1'});
  assert.equal(parsed.track,'live-cloud-v17');
  assert.equal(parsed.tab,'closed');
  assert.equal(parsed.ledger,'1');

  const stats=paper.summary(first.track,'live-cloud-v17');
  assert.equal(stats.equity,raw.account.equity);
  assert.equal(stats.pnl,raw.account.realized_pnl);
  assert.equal(stats.count,first.track.closed.length);

  const envelope={now_ms:raw.heartbeat_ms,tracks:{'live-cloud-v17':first.track},'live-cloud-v17':first.meta};
  const baseState=paper.route({track:'live-cloud-v17',scope:'all',sort:'time_desc'});
  assert.equal(paper.rows(envelope,{...baseState,tab:'open'}).length,first.track.open.length);
  assert.equal(paper.rows(envelope,{...baseState,tab:'closed'}).length,first.track.closed.length);
  assert.equal(paper.rows(envelope,{...baseState,tab:'events'}).length,first.meta.signals.length);
  const filtered=paper.rows(envelope,{...baseState,tab:'open',q:'ISRG'});
  assert.equal(filtered.length,1);

  for(const [tab,row] of [['open',first.track.open[0]],['closed',first.track.closed[0]],['events',first.meta.signals[0]]]){
    const html=paper.cloudRowHTML(row,{...baseState,tab,trade:tab==='open'?String(row.id):''},raw.heartbeat_ms,{platform:'MacIntel'});
    assert.match(html,/class="rp-col-price"/);
    assert.match(html,tab==='events'?/class="rp-col-status"/: /class="rp-col-val/);
    assert.doesNotMatch(html,/data-rp-close/,'independent cloud positions must not render manual close controls');
    assert.doesNotMatch(html,/rp-row-detail|rp-record-bottom/,'ledger rows stay compact without inline expansion');
    const detail=paper.detailHTML(row,{...baseState,tab,trade:tab==='open'?String(row.id):''},raw.heartbeat_ms,{platform:'MacIntel'});
    if(tab==='closed') assert.match(detail,/data-rp-focus="chart" data-rp-trade=/);
    else assert.match(detail,row.event_id?/cloud=.*exact=1/:/cloudSymbol=/);
  }

  const rules=paper.rulesHTML(envelope,'live-cloud-v17');
  assert.match(rules,/初始资金 1,000\.00 USDT/);
  assert.match(rules,/最多 9 个独立仓位，1\.5 倍杠杆/);
  assert.match(rules,/2R 减仓 2\/3/);
});

test('regular paper rows include compact three-column price/value cells while keeping score contract',()=>{
  const row={
    id:101,symbol:'BTC-USDT-SWAP',side:1,stage:'open',taken:1,score:.6123,
    entry:50000,mark:51000,target:52000,backstop:48000,level:50000,
    candle_ms:1794571200000,fill_ms:1794571200000,unrealized_bp:200,notional:1000,margin_usdt:200
  };
  const html=paper.rowHTML(row,{track:'spike',tab:'open',scope:'all',period:'15m',trade:'101'},1794579600000);
  assert.match(html,/class="rp-col-price">51,000<\/span>/);
  assert.match(html,/class="rp-col-val rp-positive">\+2\.00%<\/span>/);
  assert.match(html,/<span class="rp-score is-high"[^>]*><small>评分<\/small><strong>0\.6123<\/strong><\/span>/);
});

test('touch ledger separates contract, event time, ordered reclaim periods and score',()=>{
  const body=ledger.bodyHTML();
  assert.match(body,/<span>合约 \/ 北京时间<\/span><span class="tl-period-head"><span>1H<\/span><span>4H<\/span><span>12H<\/span><\/span>/);
  assert.match(body,/<span class="tl-score-head">评分<\/span>/);

  const row={
    symbol:'DNA-USDT-SWAP',side:'upper',occurred_ms:1794545160000,candle_ms:1794545100000,
    event_id:'2026-11|DNA-USDT-SWAP|upper',level:0.1743182,
    reclaims:{'1H':{status:'reclaimed',reason:null},'4H':{status:'not_reclaimed',reason:null},'12H':{status:'unavailable',reason:null}}
  };
  const html=ledger.rowHTML(row,{source:'week',period:'all',chartPeriod:'5m',selected:row.event_id,platform:'MacIntel',score:.6671});
  assert.match(html,/<span class="tl-pair">[\s\S]*<span class="tl-marks"><span data-mark="reclaimed" title="1H 已收回">✓<\/span><span data-mark="not_reclaimed" title="4H 未收回">×<\/span><span data-mark="unavailable" title="12H 缺数据">–<\/span><\/span>/);
  assert.match(html,/<small class="tl-time">[^<]+<\/small>/);
  assert.match(html,/<span class="tl-score is-high"[^>]*><b>0\.6671<\/b><\/span>/);
});

test('reclaim strategy heatmap keeps regular months legible under +90 outlier and picker separates cloud select from booklet',async()=>{
  const monthly=Array.from({length:11},(_,i)=>[`2024-${String(i+1).padStart(2,'0')}`,5+i]).concat([['2024-12',90]]);
  const hm=book.heatmapHTML({points:[],monthly,yearly:[['2024',190]],meta:{track:'live-cloud-v17'}});
  const alphas=[...hm.matchAll(/--cell-alpha:([0-9.]+)/g)].map(m=>Number(m[1]));
  assert.equal(alphas.length,13);
  assert.ok(alphas[0]>=0.15,`expected regular 5% cell alpha >= 0.15 under +90 outlier, got ${alphas[0]}`);

  const hmZero=book.heatmapHTML({points:[],monthly:[['2025-06',-0.02],['2025-07',-1.2]],yearly:[['2025',-1.2]],meta:{track:'live-cloud-v17'}});
  assert.doesNotMatch(hmZero,/>-0</);
  assert.match(hmZero,/class="is-flat rs-month-cell"[^>]*><button[^>]*data-history-month="2025-06"[^>]*>0<\/button>/);
  const bookCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/reclaim-strategy-book.css'),'utf8');
  assert.match(bookCss,/\[data-cloud-pnl\]/);

  const src=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/reclaim-strategy-book.js'),'utf8');
  const created=[];
  const root=makeStubElement(), body=makeStubElement('body'), docEl=makeStubElement('html');
  const windowObj={
    localStorage:{getItem:()=>null,setItem(){}}, addEventListener(){}, matchMedia:()=>({matches:false}),
    SpikeBreadthBooklet:null, SpikeCloudBookRoute:{read:()=>null,write(){}}, SpikeYoloPreviewSheet:{bindOutside(){}},
    SpikeStrategyBacktest:{valid:()=>true}, SpikeRuntime:{createRequests:()=>({json:async()=>({}),cancel(){}})},
    IntersectionObserver:class{observe(){}disconnect(){}}, ResizeObserver:class{observe(){}disconnect(){}}, MutationObserver:class{observe(){}disconnect(){}},
    navigator:{userAgent:'Node'}
  };
  const ctx={
    window:windowObj, navigator:windowObj.navigator, localStorage:windowObj.localStorage,
    document:{body,documentElement:docEl,activeElement:null,hidden:false,createElement:tag=>{const e=makeStubElement(tag);created.push(e);return e;},addEventListener(){}},
    fetch:async()=>({ok:true,json:async()=>({strategy_id:'live-cloud-v17',mode:'paper',heartbeat_ms:1000,account:{realized_pnl:-22.85}})}),
    matchMedia:windowObj.matchMedia, IntersectionObserver:windowObj.IntersectionObserver, ResizeObserver:windowObj.ResizeObserver, MutationObserver:windowObj.MutationObserver,
    requestAnimationFrame:()=>1, cancelAnimationFrame(){}, setTimeout, clearTimeout, setInterval, clearInterval,
    innerWidth:1280, innerHeight:800, URL, URLSearchParams, module:undefined
  };
  Object.assign(ctx,windowObj);
  vm.runInNewContext(src,ctx);

  const selected=[];
  ctx.window.SpikeStrategyBook.create({
    root, tracks:paper.TRACKS, getTrack:()=>'spike', getSnapshot:()=>null, getPnl:()=>0,
    renderRules:()=>'', createFeed:()=>({setActive(){},refresh(){}}),
    onSelect:t=>selected.push(t), onBacktest:()=>{}
  });
  root.querySelector('[data-rp="track"]').dispatch('click');
  await new Promise(r=>setImmediate(r));

  const picker=created.find(e=>e.id==='rs-account-picker');
  const cloudPnl=picker.querySelector('[data-cloud-pnl]');
  assert.equal(cloudPnl.textContent,'−22.85');
  assert.match(cloudPnl.title,/快照待刷新/);
  assert.equal(cloudPnl.className,'rp-negative');

  const selectBtn=makeStubElement('button');
  selectBtn.dataset.strategySelect='live-cloud-v17';
  selectBtn.closest=s=>s==='button'?selectBtn:null;
  picker.dispatch('click',{target:selectBtn});
  assert.deepEqual(selected,['live-cloud-v17']);
  assert.equal(created.find(e=>e.tagName==='DIALOG').open,false);

  const bookBtn=makeStubElement('button');
  bookBtn.dataset.strategyBook='spike';
  bookBtn.closest=s=>s==='button'?bookBtn:null;
  picker.dispatch('click',{target:bookBtn});
  await new Promise(r=>setImmediate(r));
  assert.equal(created.find(e=>e.tagName==='DIALOG').open,true);
});

test('cloud-v17 sheet wraps direction conditions in collapsible details and shows research badge',async()=>{
  const sheetMod=await import('../../yoyo/monitor/static/strategy-booklet/cloud-v17/sheet.js');
  const sections={
    '#rs-overview':{}, '#rs-rules':{}, '#rs-sources':{},
    '#rs-research':{querySelectorAll:()=>[]}, '#rs-forward':{},
    '[data-cloud-replay]':{addEventListener(){}}, '[data-cloud-refresh]':{addEventListener(){}}, '[data-cloud-forward]':{}
  };
  const fetchJSON=async url=>JSON.parse(fs.readFileSync(url.startsWith('file:')?new URL(url):path.join(ROOT_DIR,'yoyo/monitor',url.replace(/^\//,'')),'utf8'));
  const prevDoc=global.document;
  global.document={hidden:true};
  try{
    const sheet=sheetMod.cloudSheet({
      el:sel=>sections[sel], fetchJSON, isCurrent:()=>true, setupHistory(){},
      esc:v=>String(v), tableHTML:(h,r)=>`<table>${h.length}/${r.length}</table>`, openReplay(){}
    });
    await sheet.show({});
    sheet.dispose();
  }finally{global.document=prevDoc;}

  assert.match(sections['#rs-rules'].innerHTML,/<details class="rs-detail-table" open><summary>入场与方向条件<\/summary>/);
  assert.match(sections['#rs-research'].innerHTML,/<div class="rs-section-title"><h2>历史回测<\/h2><span class="rs-badge">独立回测 · 小时盯市<\/span><\/div>/);
});

test('V2 slim sidebar supports drag & keyboard width clamping, persistence, collapse/reopen and valid CSS layout rules',async()=>{
  const src=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/monday-reclaim-paper.js'),'utf8');
  const root=makeStubElement('div'), body=makeStubElement('body');
  const views=['ledger','tracks','analytics','alarm','account'].map(v=>{
    const node=root.querySelector(`[data-rp="view-${v}"]`);
    node.dataset.rpView=v;
    return node;
  });
  const baseQsa=root.querySelectorAll;
  root.querySelectorAll=s=>s==='[data-rp-view]'?views:baseQsa(s);
  const storageMap=new Map([['spike.reclaim.sidebarWidth','340']]);
  let timerSeq=0;
  const timers=new Map();
  const shownBooks=[];
  const embeddedCalls=[];
  const cloudStub={
    openEmbedded:(sym,onClose,mount,record,hooks)=>{embeddedCalls.push({type:'open',sym,record,hooks,onClose});},
    closeEmbedded:()=>{const open=embeddedCalls.findLast(c=>c.type==='open'&&!c.closed);if(open){open.closed=true;open.onClose?.();}embeddedCalls.push({type:'close'});},
    setPeriod:p=>embeddedCalls.push({type:'period',p}),
    getPeriod:()=>{const p=[...embeddedCalls].reverse().find(c=>c.type==='period');return p?p.p:'12H';},
    focusChart:()=>embeddedCalls.push({type:'focus'}),
    latestChart:()=>embeddedCalls.push({type:'latest'}),
    toggleSettings:anchor=>embeddedCalls.push({type:'settings',anchor}),
    isSettingsOpen:()=>false,
    closeSettings:()=>{}
  };
  const windowObj={
    localStorage:{getItem:k=>storageMap.get(k)??null,setItem:(k,v)=>storageMap.set(k,String(v))},
    addEventListener(){}, matchMedia:()=>({matches:false}),
    SpikeMondayList:list, SpikeCoinIcons:icons, SpikeTouchLedger:ledger,
    SpikeRuntime:{createRequests:()=>({json:async url=>url.includes('forward.json')?cloudFixture():{paper_only:true,strategy:'monday_1618_limit_reclaim_v2',now_ms:1794584456851,signals:[],tracks:{60:{open:[],closed:[]},5:{open:[],closed:[]},spike:{open:[],closed:[]}}},cancel(){}})},
    SpikeMondayChartSettings:{html:()=>'',create:()=>({getState:()=>({monthlyEnabled:true,maEnabled:false}),activeCount:()=>0,setValue(){}})},
    SpikeChartDrawings:{toolsHTML:()=>'',railHTML:()=>'<aside class="cd-rail"></aside>',create:()=>({attach(){}})},
    SpikeYoloPreviewSheet:{bindOutside(){},bind:()=>({reset(){}})},
    SpikeReclaimChart:{create:()=>({setActive(){},resetFocus(){},applyAppearance(){},show(){},showHistory(){},showMonthEvent(){},showReplay(){},fit(){},latest(){}}),select:()=>null,valid:()=>false},
    SpikeReclaimClose:{create:()=>({hide(){}})},
    SpikeReclaimWatchlist:{create:()=>({setActive(){},refresh(){},setOpen(){},isOpen:()=>false,render(){}}),holdingTrack:(t,s,cur)=>cur,coinTrade:()=>null},
    SpikeReclaimAnalytics:{create:()=>({setActive(){},refresh(){},setOpen(){},isOpen:()=>false,setTrack(){}})},
    SpikeStrategyBacktest:{create:()=>({setActive(){},setOpen(){},isOpen:()=>false}),valid:()=>false},
    SpikeStrategyBook:{create:()=>({sync(){},close(){},show:t=>shownBooks.push(t),getOrder:()=>[],setActive(){}})},
    SpikeCloudSignals:cloudStub,
    SpikeChartFocus:{bind:()=>({reset(){}}),revealControl(){}},
    SpikeNavigation:{route:()=>({pane:'reclaim',track:'spike',tab:'open',ledger:'1'}),sync(){}}
  };
  const ctx={
    window:windowObj, navigator:{platform:'MacIntel'}, localStorage:windowObj.localStorage, matchMedia:windowObj.matchMedia,
    ResizeObserver:class{observe(){}disconnect(){}},
    document:{body,hidden:false,getElementById:id=>id==='monday-reclaim-paper'?root:makeStubElement(),addEventListener(){}},
    setTimeout:fn=>{const id=++timerSeq;timers.set(id,fn);return id;}, clearTimeout:id=>timers.delete(id),
    AbortController, URL, URLSearchParams, module:undefined
  };
  Object.assign(ctx,windowObj);
  vm.runInNewContext(src,ctx);

  const paperCtrl=ctx.window.SpikeReclaimPaper;
  paperCtrl.restore({pane:'reclaim',track:'spike',tab:'open',ledger:'1'});
  paperCtrl.setActive(true);
  await new Promise(r=>setImmediate(r));
  assert.equal(root._styleProps.get('--rp-sidebar-width'),'340px');
  assert.equal(body.classList.contains('reclaim-ledger-open'),true);

  assert.match(root.innerHTML,/class="rp-sidebar-resizer"[^>]*aria-valuemin="220" aria-valuemax="480"/);
  assert.match(root.innerHTML,/class="rp-sidebar-ear"/);
  assert.match(root.innerHTML,/class="rp-sidebar-reopen"/);
  assert.match(root.innerHTML,/class="rp-tv-rail"/);
  assert.match(root.innerHTML,/class="rp-tv-footer"/);
  assert.match(root.innerHTML,/data-rp-action="filter"/);

  const search=root.querySelector('[data-rp="search"]');
  const heading=root.querySelector('.rp-ledger-heading');
  const searchAction=action=>{
    const button=root.querySelector('[data-rp-action="'+action+'"]');
    button.dataset.rpAction=action;
    button.closest=selector=>selector==='button'?button:null;
    root.dispatch('click',{target:button});
  };
  searchAction('search');
  search.value='SOL';search.dispatch('input',{target:search});
  assert.equal(paperCtrl.route().q,'SOL');
  assert.equal(root.querySelector('[data-rp-action="clear-search"]').hidden,false);
  searchAction('clear-search');
  assert.equal(paperCtrl.route().q,'');
  assert.equal(heading.classList.contains('is-searching'),true);
  search.value='MISSING';search.dispatch('input',{target:search});
  searchAction('search');
  assert.equal(paperCtrl.route().q,'');
  assert.equal(heading.classList.contains('is-searching'),false);

  const resizer=root.querySelector('[data-rp-action="sidebar-resize"]');
  resizer.dispatch('pointerdown',{clientX:900,pointerId:2});
  resizer.dispatch('pointermove',{clientX:800,pointerId:2});
  resizer.dispatch('pointerup',{pointerId:2});
  assert.equal(root._styleProps.get('--rp-sidebar-width'),'440px');
  assert.equal(storageMap.get('spike.reclaim.sidebarWidth'),'440');

  resizer.dispatch('pointerdown',{clientX:500,pointerId:3});
  resizer.dispatch('pointermove',{clientX:50,pointerId:3});
  resizer.dispatch('pointerup',{pointerId:3});
  assert.equal(root._styleProps.get('--rp-sidebar-width'),'480px');

  resizer.dispatch('keydown',{key:'ArrowRight'});
  assert.equal(root._styleProps.get('--rp-sidebar-width'),'464px');

  resizer.dispatch('pointerdown',{clientX:200,pointerId:4});
  resizer.dispatch('pointermove',{clientX:900,pointerId:4});
  resizer.dispatch('pointerup',{pointerId:4});
  assert.equal(root._styleProps.get('--rp-sidebar-width'),'220px');
  assert.equal(resizer.getAttribute('aria-valuenow'),'220');

  // Switching to live-cloud-v17 hides incompatible history paging and renders cloud positions.
  paperCtrl.restore({pane:'reclaim',track:'live-cloud-v17',tab:'open',ledger:'1'});
  await paperCtrl.refresh();
  await new Promise(r=>setImmediate(r));
  assert.equal(root.querySelector('[data-rp="error"]').hidden,true);
  assert.equal(root.querySelector('[data-rp-action="history"]').hidden,true);
  assert.match(root.querySelector('[data-rp="rows"]').innerHTML,/ISRG-USDT-SWAP/);

  // Header tabs switch tab while tool rail hosts independent signals + ledger + helper views; layout switcher moved into indicator popover.
  assert.doesNotMatch(root.innerHTML,/data-rp-rail="/);
  assert.doesNotMatch(root.innerHTML,/rp-indicator-quick|data-rp-action="monthly"/,'月首周与六均线快捷按钮应已收口至指标面板');
  assert.doesNotMatch(root.innerHTML,/rp-layout-switch|rp-signal-link/,'顶栏 区间/云带 与冗余信号快捷入口应已收口到指标里');
  assert.match(root.innerHTML,/class="rp-indicator-label">指标</);
  assert.match(root.innerHTML,/class="rp-tv-rail"[\s\S]*data-rp-action="tv-signals"[\s\S]*data-rp-action="tv-ledger"[\s\S]*data-rp-action="tv-price-alerts"[\s\S]*data-rp-action="tv-tracks"[\s\S]*data-rp-action="analytics"[\s\S]*data-rp-action="tv-alarm"[\s\S]*data-rp-action="tv-book"[\s\S]*data-rp-action="tv-account"[\s\S]*data-rp-action="indicators"/);
  const railSlice=root.innerHTML.match(/<aside class="rp-tv-rail"[\s\S]*?<\/aside>/)?.[0]||'';
  for(const tip of ['行情信号','模拟账户','价格警报','策略列表','统计分析','全市场报警','策略小册','账户与规则','指标与设置','收起侧边栏'])assert.match(railSlice,new RegExp(`data-rp-tip="${tip}"`));
  assert.doesNotMatch(railSlice,/\stitle=/);
  const mobileNavSlice=root.innerHTML.match(/<nav class="rp-mobile-nav"[\s\S]*?<\/nav>/)?.[0]||'';
  for(const mTab of ['chart','signals','ledger','tracks','more'])assert.match(mobileNavSlice,new RegExp(`data-rp-mobile="${mTab}"`));
  assert.match(root.innerHTML,/data-rp-view="price-alerts"/);
  assert.doesNotMatch(root.innerHTML,/pa-ledger-section/);
  const priceAlertsToolBtn=makeStubElement('button');
  priceAlertsToolBtn.dataset.rpAction='tv-price-alerts';
  priceAlertsToolBtn.closest=s=>s==='button'?priceAlertsToolBtn:null;
  root.dispatch('click',{target:priceAlertsToolBtn});
  assert.equal(root.dataset.sidebarView,'price-alerts');
  assert.equal(root.querySelector('[data-rp="view-price-alerts"]').hidden,false);
  assert.equal(root.querySelector('[data-rp="view-ledger"]').hidden,true);
  assert.doesNotMatch(root.querySelector('[data-rp="rows"]').innerHTML,/rp-row-detail|rp-record-bottom/);
  assert.equal(root.querySelector('[data-rp="selection-detail"]').hidden,false);
  assert.match(root.querySelector('[data-rp="sel-body"]').innerHTML,/ISRG-USDT-SWAP|cloudSymbol=/);

  const accountToolBtn=makeStubElement('button');
  accountToolBtn.dataset.rpAction='tv-account';
  accountToolBtn.closest=s=>s==='button'?accountToolBtn:null;
  root.dispatch('click',{target:accountToolBtn});
  assert.equal(root.dataset.sidebarView,'account');
  assert.equal(root.querySelector('[data-rp="view-ledger"]').hidden,true);
  assert.equal(root.querySelector('[data-rp="view-account"]').hidden,false);
  const ledgerToolBtn=makeStubElement('button');
  ledgerToolBtn.dataset.rpAction='tv-ledger';
  ledgerToolBtn.closest=s=>s==='button'?ledgerToolBtn:null;
  root.dispatch('click',{target:ledgerToolBtn});
  assert.equal(root.dataset.sidebarView,'ledger');
  assert.equal(root.querySelector('[data-rp="view-ledger"]').hidden,false);
  assert.equal(root.querySelector('[data-rp="view-account"]').hidden,true);
  assert.equal(root.querySelector('.rp-tv-track').hidden,false);
  assert.equal(root.querySelector('.rp-ledger-tabs').hidden,false);
  assert.equal(root.querySelector('[data-rp="event-source"]').parentElement.hidden,true);
  assert.equal(root.querySelector('.rp-record-scroll').hidden,false);

  // Clicking 触价 inside 模拟账户 (ledger) must keep the header/tabs on ledger instead of hijacking to 周一触价.
  const tabEventsBtn=makeStubElement('button');
  tabEventsBtn.dataset.rpTab='events';
  tabEventsBtn.closest=s=>s==='button'?tabEventsBtn:null;
  root.dispatch('click',{target:tabEventsBtn});
  assert.equal(root.dataset.sidebarView,'ledger');
  assert.equal(paperCtrl.route().tab,'events');
  assert.equal(paperCtrl.route().source,'paper');
  assert.equal(root.querySelector('.rp-tv-track').hidden,false);
  assert.equal(root.querySelector('.rp-ledger-tabs').hidden,false);
  assert.equal(root.querySelector('[data-rp="event-source"]').parentElement.hidden,true);

  const tabClosedBtn=makeStubElement('button');
  tabClosedBtn.dataset.rpTab='closed';
  tabClosedBtn.closest=s=>s==='button'?tabClosedBtn:null;
  root.dispatch('click',{target:tabClosedBtn});
  assert.equal(paperCtrl.route().tab,'closed');
  assert.equal(root.dataset.sidebarView,'ledger');

  // Switching to 行情信号 (signals) hides account tabs/track picker and preserves chosen public source across round-trips.
  const signalsToolBtn=makeStubElement('button');
  signalsToolBtn.dataset.rpAction='tv-signals';
  signalsToolBtn.closest=s=>s==='button'?signalsToolBtn:null;
  root.dispatch('click',{target:signalsToolBtn});
  assert.equal(root.dataset.sidebarView,'signals');
  assert.equal(root.querySelector('[data-rp="view-ledger"]').hidden,false);
  assert.equal(root.querySelector('.rp-ledger-tabs').hidden,true);
  assert.equal(root.querySelector('.rp-tv-track').hidden,true);
  assert.equal(root.querySelector('[data-rp="event-source"]').parentElement.hidden,false);
  assert.equal(root.querySelector('.rp-record-scroll').hidden,true);

  const eventSourceSel=root.querySelector('[data-rp="event-source"]');
  eventSourceSel.value='trendline';
  eventSourceSel.dispatch('change',{target:eventSourceSel});
  assert.equal(paperCtrl.route().source,'trendline');
  assert.equal(root.dataset.sidebarView,'signals');

  root.dispatch('click',{target:ledgerToolBtn});
  assert.equal(root.dataset.sidebarView,'ledger');
  assert.equal(paperCtrl.route().tab,'closed');
  root.dispatch('click',{target:signalsToolBtn});
  assert.equal(root.dataset.sidebarView,'signals');
  assert.equal(paperCtrl.route().source,'trendline');

  root.dispatch('click',{target:ledgerToolBtn});
  assert.equal(root.dataset.sidebarView,'ledger');

  const infoPop=root.querySelector('[data-rp="tv-info-pop"]');
  assert.equal(infoPop.hidden,true);
  const infoBtn=makeStubElement('button');
  infoBtn.dataset.rpAction='tv-info';
  infoBtn.closest=s=>s==='button'?infoBtn:null;
  root.dispatch('click',{target:infoBtn});
  assert.equal(infoPop.hidden,false);
  root.dispatch('click',{target:infoBtn});
  assert.equal(infoPop.hidden,true);

  const filterBtn=makeStubElement('button');
  filterBtn.dataset.rpAction='filter';
  filterBtn.closest=s=>s==='button'?filterBtn:null;
  root.dispatch('click',{target:filterBtn});
  assert.equal(root.querySelector('.rp-ledger-heading').classList.contains('is-filters-open'),true);
  assert.equal(filterBtn.getAttribute('aria-pressed'),'true');

  const bookBtn=makeStubElement('button');
  bookBtn.dataset.rpAction='tv-book';
  bookBtn.closest=s=>s==='button'?bookBtn:null;
  root.dispatch('click',{target:bookBtn});
  assert.deepEqual(shownBooks,['live-cloud-v17']);

  // Collapse via ear/close button updates body.reclaim-ledger-open, and reopen restores it.
  const closeTarget=makeStubElement('button');
  closeTarget.dataset.rpAction='close-records';
  closeTarget.closest=s=>s==='button'?closeTarget:null;
  root.dispatch('click',{target:closeTarget});
  assert.equal(body.classList.contains('reclaim-ledger-open'),false);

  const reopenTarget=makeStubElement('button');
  reopenTarget.dataset.rpAction='records';
  reopenTarget.closest=s=>s==='button'?reopenTarget:null;
  root.dispatch('click',{target:reopenTarget});
  assert.equal(body.classList.contains('reclaim-ledger-open'),true);

  paperCtrl.setActive(false);
  assert.equal(body.classList.contains('reclaim-ledger-open'),false);

  // Unified topbar + left drawing rail + no USDT on pair labels + cloud-layout toggle contracts.
  assert.doesNotMatch(root.innerHTML,/data-rp="track-pill"|rp-track-chip/);
  assert.doesNotMatch(root.innerHTML,/rp-order-trigger|rp-order-panel/);
  assert.match(root.innerHTML,/class="cd-rail"/);
  assert.doesNotMatch(root.querySelector('[data-rp="symbol-label"]').innerHTML,/USDT/);
  assert.doesNotMatch(root.querySelector('[data-rp="watermark"]').textContent,/USDT/);
  assert.doesNotMatch(root.querySelector('[data-rp="mini-info"]').innerHTML,/\/USDT/);

  paperCtrl.setActive(true);
  await new Promise(r=>setImmediate(r));
  const cloudBtn=makeStubElement('button');cloudBtn.dataset.rpAction='cloud-layout';cloudBtn.closest=s=>s==='button'?cloudBtn:null;
  root.dispatch('click',{target:cloudBtn});
  assert.equal(root.classList.contains('is-cloud-layout'),true);
  assert.equal(embeddedCalls.some(c=>c.type==='open'),true);
  assert.equal(root.querySelector('[data-rp-action="cloud-layout"]').getAttribute('aria-pressed'),'true');
  assert.equal(root.querySelector('[data-rp-action="range-layout"]').getAttribute('aria-pressed'),'false');
  assert.equal(root.querySelector('.rp-bar-tools [data-rp-action="indicators"]').classList.contains('is-cloud'),true);

  const p4h=makeStubElement('button');p4h.dataset.rpPeriod='4H';p4h.closest=s=>s==='button'?p4h:null;
  root.dispatch('click',{target:p4h});
  const fitBtn=makeStubElement('button');fitBtn.dataset.rpAction='fit';fitBtn.closest=s=>s==='button'?fitBtn:null;
  root.dispatch('click',{target:fitBtn});
  const latestBtn=makeStubElement('button');latestBtn.dataset.rpAction='latest';latestBtn.closest=s=>s==='button'?latestBtn:null;
  root.dispatch('click',{target:latestBtn});
  const indBtn=makeStubElement('button');indBtn.dataset.rpAction='indicators';indBtn.closest=s=>s==='button'?indBtn:null;
  root.dispatch('click',{target:indBtn});
  assert.equal(embeddedCalls.some(c=>c.type==='period'&&c.p==='4H'),true);
  assert.equal(embeddedCalls.some(c=>c.type==='focus'),true);
  assert.equal(embeddedCalls.some(c=>c.type==='latest'),true);
  assert.equal(embeddedCalls.some(c=>c.type==='settings'),true);
  assert.equal(body.classList.contains('reclaim-ledger-open'),true);

  const rangeBtn=makeStubElement('button');rangeBtn.dataset.rpAction='range-layout';rangeBtn.closest=s=>s==='button'?rangeBtn:null;
  root.dispatch('click',{target:rangeBtn});
  assert.equal(root.classList.contains('is-cloud-layout'),false);
  assert.equal(root.querySelector('[data-rp-action="range-layout"]').getAttribute('aria-pressed'),'true');
  assert.equal(root.querySelector('[data-rp-action="cloud-layout"]').getAttribute('aria-pressed'),'false');
  paperCtrl.setActive(false);

  // CSS contract checks: TradingView tokens live in monday-reclaim-paper.css with 42px Grid,
  // 5-in-1 views, not_reclaimed/checking marks, .rp-tv-selection-detail, no legacy .rp-recent/.rp-wallpaper{right},
  // and balanced braces in all modified stylesheets.
  const paperCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/monday-reclaim-paper.css'),'utf8');
  assert.doesNotMatch(paperCss,/\.rp-track-chip/);
  assert.doesNotMatch(paperCss,/\.rp-layout-switch|\.rp-signal-link/);
  assert.match(paperCss,/grid-template-columns:\s*repeat\(5,\s*minmax\(0,\s*1fr\)\)/);
  assert.match(paperCss,/#monday-reclaim-paper\s*\{[\s\S]*?--tv-bg:/);
  assert.match(paperCss,/html\[data-theme=dark\]\s+#monday-reclaim-paper\s*\{[\s\S]*?--tv-bg:/);
  assert.match(paperCss,/grid-template-rows:\s*42px\s+minmax\(0,\s*1fr\);/);
  assert.match(paperCss,/\.rp-periods\s*\{[^}]*flex:\s*0\s+1\s+auto;\s*min-width:\s*0;/);
  assert.match(paperCss,/#monday-reclaim-paper\.is-chart-focused:not\(\.is-replay\):not\(\.is-cloud-layout\)\s+\.rp-chart-stage\s*\{[^}]*position:\s*fixed;[^}]*inset:\s*0;/);
  assert.match(paperCss,/\.rp-mobile-nav/);

  const css=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/touch-ledger.css'),'utf8');
  const drawingsCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/chart-drawings.css'),'utf8');
  const cloudCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/cloud-signals.css'),'utf8');
  const alarmCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/spike-alarm.css'),'utf8');
  const mcsCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/monday-chart-settings.css'),'utf8');
  const controlsCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/chart-controls.css'),'utf8');
  assert.doesNotMatch(drawingsCss,/\.cd-tools/);
  assert.match(drawingsCss,/\.cd-rail/);
  assert.match(cloudCss,/#cloud-signal-wallpaper\s*:is\(\.cs-drawer-head,\.cs-plan,\.cs-history-status,\.cs-dock\)\s*\{\s*display:\s*none\s*!important/);
  assert.match(cloudCss,/#monday-reclaim-paper\.is-cloud-layout\.is-chart-focused:not\(\.is-replay\)\s+#cloud-signal-wallpaper\s*\{[^}]*inset:\s*0!important;/);
  assert.doesNotMatch(cloudCss,/\.is-cloud-layout\s+\.rp-bar-tools\s+:is\([^)]*\.rp-more-periods/);
  assert.match(cloudCss,/\.cs-mode-group[\s\S]*\.cs-mode-switch/);
  assert.match(mcsCss,/\.mcs-mode-group[\s\S]*\.mcs-mode-switch/);
  assert.match(css,/\[data-sidebar-view=signals\]\s+#rp-record-panel\s+:is\(\.rp-ledger-tabs,\s*\.rp-tv-track\)\s*\{\s*display:\s*none\s*!important;/);
  assert.match(css,/\[data-sidebar-view=ledger\]\s+#rp-record-panel\s+:is\(\.rp-event-source,\s*\.tl-controls,\s*\.tl-body\)\s*\{\s*display:\s*none\s*!important;/);
  assert.match(css,/#monday-reclaim-paper:not\(\.is-paper-history\)\[data-sidebar-view=ledger\]\s+#rp-record-panel\s+\.rp-ledger-top\s*\{[^}]*flex-wrap:\s*wrap;/);
  assert.match(css,/#monday-reclaim-paper\[data-sidebar-view=ledger\]\s+#rp-record-panel\s+\.rp-tv-track\s*\{[^}]*display:\s*inline-flex;/);
  assert.doesNotMatch(css,/data-mark=unreclaimed/);
  assert.match(css,/\[data-mark=not_reclaimed\]/);
  assert.match(css,/\[data-mark=checking\]/);
  assert.match(css,/\.rp-ledger-top\s*>\s*button\.rp-ledger-close-btn\s*\{\s*display:\s*none;/);
  assert.match(css,/\.rp-ledger-top\s*>\s*button:not\(\.rp-tv-track\):not\(\.rp-ledger-close-btn\)/);
  assert.doesNotMatch(css,/#rp-record-panel\s+\[data-rp-action=close-records\]\s*\{\s*display:\s*none;/);
  assert.doesNotMatch(css,/body\.reclaim-ledger-open\s+[^\n]*\.rp-wallpaper\s*\{/);
  assert.doesNotMatch(css,/\.rp-recent/);
  assert.match(css,/\.rp-tv-view/);
  assert.match(css,/\.rp-tv-rail button\[data-rp-tip\]::after/);
  assert.doesNotMatch(css,/(?:\.rp-coin a|\.tl-coin-link)\s*\{[^}]*pointer-events:\s*auto/i,'inline coin labels must never intercept row clicks to open external TradingView');
  assert.match(css,/\.rp-record-main:has\(\.rp-col-val\)\s+\.rp-score\s*\{\s*display:\s*none;/,'compact open/closed rows do not wrap score onto a second row');
  assert.match(css,/\[data-event-source=month\]\s+#rp-record-panel\s+\.tl-body\s+:is\(\.tl-pick,\s*\.tl-columns\)\s*\{\s*grid-template-columns:\s*minmax\(0,\s*1fr\)\s+64px;/);
  assert.match(css,/\[data-event-source=cloud\]\s+#rp-record-panel\s+\.tl-body\s+:is\(\.tl-pick,\s*\.tl-columns\)\s*\{\s*grid-template-columns:\s*minmax\(0,\s*1fr\)\s+86px;/);
  assert.match(css,/\[data-event-source=trendline\]\s+#rp-record-panel\s+\.tl-body\s+:is\(\.tl-pick,\s*\.tl-columns\)/);
  assert.match(css,/\.rp-tv-selection-detail/);
  assert.match(css,/\.tl-pair\s*\{[^}]*display:\s*flex;\s*flex-direction:\s*row;\s*flex-wrap:\s*nowrap;/);
  assert.match(css,/\.tl-avatar\.rp-avatar/);
  assert.match(css,/body\.reclaim-ledger-open\s+#monday-reclaim-paper\.has-ledger\.is-cloud-layout\s+#cloud-signal-wallpaper\s*\{/);
  assert.match(css,/@media\s*\(max-width:\s*700px\)\s*\{/);
  for(const [name,srcText] of [['monday-reclaim-paper.css',paperCss],['touch-ledger.css',css],['chart-drawings.css',drawingsCss],['cloud-signals.css',cloudCss],['spike-alarm.css',alarmCss],['monday-chart-settings.css',mcsCss],['chart-controls.css',controlsCss]]){
    let depth=0;
    for(const ch of srcText){if(ch==='{')depth++;else if(ch==='}')depth--;assert.ok(depth>=0,`unexpected } in ${name}`);}
    assert.equal(depth,0,`unbalanced braces in ${name}`);
  }
});

test('strategy backtest replay hides docked sidebar, aligns theme toggle inside topbar, and avoids TV watermark collision', () => {
  const backtestCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/strategy-backtest.css'),'utf8');
  const ledgerCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/touch-ledger.css'),'utf8');
  const navCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/spike-navigation.css'),'utf8');
  const paperCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/monday-reclaim-paper.css'),'utf8');
  const paperJs=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/monday-reclaim-paper.js'),'utf8');

  assert.match(backtestCss,/#monday-reclaim-paper\.is-replay\s+:is\([^)]*\.rp-mobile-nav[^)]*\)\{display:none!important;\}/);
  assert.match(backtestCss,/#monday-reclaim-paper\.is-backtest\s+#rp-record-panel\{display:none!important;\}/);
  assert.match(ledgerCss,/#monday-reclaim-paper:not\(\.is-paper-history\):not\(\.is-backtest\)\s+#rp-record-panel\s*\{/);
  assert.match(ledgerCss,/#monday-reclaim-paper:not\(\.is-paper-history\):not\(\.is-backtest\):not\(\[data-mobile-tab="chart"\]\)\s+#rp-record-panel\s*\{/);
  assert.match(paperCss,/#monday-reclaim-paper:not\(\.is-replay\):not\(\[data-mobile-tab="chart"\]\)\s+\.rp-bar-tools\s*\{/);
  assert.match(paperCss,/#monday-reclaim-paper:not\(\.is-replay\):not\(\[data-mobile-tab="chart"\]\)\s+\.rp-chart-stage\s*\{/);
  assert.match(paperJs,/function\s+syncBodyLedger\(\)\{\s*const\s+open=pageActive&&recordsOpen&&!root\.classList\.contains\('is-replay'\);/);
  assert.match(paperJs,/inlineCoinLink=event\.target\.closest\('\.rp-coin a,\.tl-coin-link'\)/);
  assert.match(paperJs,/\['1m','3m','5m','15m','1H','4H','12H','1D'\]\.map/);

  assert.match(backtestCss,/#monday-reclaim-paper\.is-replay\s+\.bt-mode\{[^}]*padding:0\s+64px\s+0\s+calc\(var\(--spike-nav-left\)\s*\+\s*124px\)/);
  assert.match(navCss,/body\.reclaim-paper-active\s+button\.theme-toggle\.spike-corner-theme\{top:6px;right:12px;z-index:110\}/);
  assert.match(navCss,/body\.reclaim-paper-active\s+button\.theme-toggle\.spike-corner-theme\{top:4px;right:10px\}/);
  assert.match(backtestCss,/#monday-reclaim-paper\.is-replay\s+\.cv-readout\{top:10px;bottom:auto;/);

  // Paper history sidebar preserves shared header/tabs/columns/Liquid Glass styling without stray not(.is-paper-history) blocks
  assert.doesNotMatch(ledgerCss,/#monday-reclaim-paper:not\(\.is-paper-history\)\s+#rp-record-panel\s+\.(?:rp-tv-main\b|rp-ledger-top\s*[,{]|rp-ledger-tabs\b|rp-record-sort\b|rp-columns\b)/);
  assert.match(ledgerCss,/#monday-reclaim-paper\.is-paper-history\s+#rp-record-panel\s+\.rp-ledger-top\s*>\s*button\.rp-ledger-close-btn/);
  assert.match(paperJs,/if\(pinned\?\.stage==='closed'\)\{state\.period=window\.SpikeStrategyBacktest\.periodFor\(\{entry_ms:pinned\.fill_ms,exit_ms:pinned\.exit_ms\},state\.period\);if\(state\.tab==='events'\)state\.tab='closed';\}/);

  const bookCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/reclaim-strategy-book.css'),'utf8');
  assert.doesNotMatch(backtestCss,/\.rs-account-row\s+\[data-strategy-backtest\]/);
  assert.match(bookCss,/\.rs-columns\s*\{[^}]*display:\s*grid;/);
  assert.match(bookCss,/\[data-strategy-select\]\[aria-pressed=true\]\s*\{[^}]*background:\s*transparent;/);
  assert.match(bookCss,/\.rs-account-row\s+:is\(\[data-strategy-book\],\s*\[data-strategy-backtest\]\)\s*\{[^}]*width:\s*22px;/);
  for(const [name,srcText] of [['strategy-backtest.css',backtestCss],['spike-navigation.css',navCss],['reclaim-strategy-book.css',bookCss]]){
    let depth=0;
    for(const ch of srcText){if(ch==='{')depth++;else if(ch==='}')depth--;assert.ok(depth>=0,`unexpected } in ${name}`);}
    assert.equal(depth,0,`unbalanced braces in ${name}`);
  }
  const alarmCss=fs.readFileSync(path.join(ROOT_DIR,'yoyo/monitor/static/spike-alarm.css'),'utf8');
  for(const [name,srcText] of [['monday-reclaim-paper.css',paperCss],['spike-navigation.css',navCss],['spike-alarm.css',alarmCss],['strategy-backtest.css',backtestCss]]){
    assert.doesNotMatch(srcText,/:has\(#monday-reclaim-paper/,`${name} must avoid global body:has(#monday-reclaim-paper...) style recalc triggers`);
  }
  assert.match(paperJs,/reclaim-replay-active/);
  assert.match(paperJs,/reclaim-chart-focused/);
  assert.match(paperJs,/sortWrap\.dataset\.sort=sortVal/);
});
