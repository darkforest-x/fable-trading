'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const D=require('../../yoyo/monitor/static/chart-drawings.js');
test('drawing volume index patches only the live suffix and deterministically rebuilds old corrections',()=>{
 const rows=Array.from({length:720},(_,i)=>({time:i*60,volume:i+1})),index=new D.DataIndex(rows,60),prefix=index.vol[719];
 const revised=rows.slice();revised[719]={...rows[719],volume:900};
 const guarded=revised.map((row,i)=>i<718?new Proxy(row,{get(){throw Error('prefix should not be read on a certified tail update');}}):row);
 assert.equal(index.update(guarded,[719]),true);assert.equal(index.vol[719],prefix);assert.equal(index.vol[720],index.vol[719]+900);
 const appended=[...guarded,{time:720*60,volume:10}];assert.equal(index.update(appended,[720]),true);assert.equal(index.vol[720],prefix+900);assert.equal(index.vol[721],prefix+910);
 const sameOHLC=[...revised,{time:720*60,volume:10}].map(r=>({...r,close:123}));assert.equal(index.update(sameOHLC,[719,720]),false,'price-only revisions leave time and volume prefixes untouched');assert.equal(index.rows,sameOHLC);
 const history=sameOHLC.map(r=>({...r}));history[100].volume+=50;assert.equal(index.update(history),true);assert.equal(index.vol[101],sameOHLC[100].volume+50+index.vol[100]);
 assert.equal(index.gaps.at(-1),0);assert.equal(index.measure({time:100*60,price:1},{time:102*60,price:2}).complete,true);
});
const rows=Array.from({length:8},(_,i)=>({time:1000+i*60,volume:i*10,confirmed:true}));
test('measure preserves direction, exact time and inclusive contract volume in either time direction',()=>{
 const index=new D.DataIndex(rows,60),a={time:1060,price:100},b={time:1240,price:120};
 const m=index.measure(a,b);assert.equal(m.delta,20);assert.equal(m.percent,20);assert.equal(m.bars,3);assert.equal(m.count,4);assert.equal(m.seconds,180);assert.equal(m.volume,100);assert.equal(m.complete,true);
 const reverse=index.measure(b,a);assert.equal(reverse.delta,-20);assert.ok(Math.abs(reverse.percent+100/6)<1e-12);assert.equal(reverse.volume,100);assert.equal(reverse.seconds,180);
 assert.equal(index.measure({time:1000,price:1},{time:1000,price:2}).volume,0);
});
test('missing bars, unavailable volume and partial loaded coverage cannot masquerade as a complete interval',()=>{
 const a={time:1000,price:100},b={time:1240,price:90};
 const gap=new D.DataIndex(rows.filter((_,i)=>i!==2),60).measure(a,b);assert.equal(gap.complete,false);assert.equal(gap.count,4);assert.equal(gap.volume,80);
 const invalid=new D.DataIndex(rows.map((r,i)=>i===2?{...r,volume:null}:r),60).measure(a,b);assert.equal(invalid.volume,null);
 const outside=new D.DataIndex(rows,60).measure({time:400,price:100},b);assert.equal(outside.complete,false);
 const empty=new D.DataIndex([],60).measure(a,b);assert.equal(empty.volume,null);assert.equal(empty.complete,false);assert.equal(empty.count,0);
 assert.match(D.measurementText(gap)[3],/覆盖不完整/);assert.match(D.measurementText(invalid)[2],/—/);
});
test('stored timestamp anchors survive prepend, rolling history and timeframe changes without index drift',()=>{
 const full=new D.DataIndex(rows,60),rolled=new D.DataIndex(rows.slice(2),60),prepended=new D.DataIndex([{time:940,volume:10},...rows],60);
 for(const time of [1000,1030,1240,1540]){const logical=full.logical(time);assert.equal(full.timeAt(logical),time);assert.equal(rolled.logical(time),logical-2);assert.equal(prepended.logical(time),logical+1);}
 const coarse=new D.DataIndex([{time:1000,volume:10},{time:1300,volume:20},{time:1600,volume:30}],300);
 assert.equal(coarse.logical(1120),.4);assert.equal(coarse.timeAt(.4),1120);
 assert.equal(coarse.measure({time:1120,price:100},{time:1480,price:110}).complete,false);
});
test('a live last candle stays explicitly provisional, with volume recalculated on receipt',()=>{
 const a={time:1360,price:100},b={time:1420,price:101};
 const live=rows.map((r,i)=>i===7?{...r,confirmed:false,volume:80}:r);
 const m=new D.DataIndex(live,60).measure(a,b);assert.equal(m.volume,140);assert.equal(m.live,true);assert.match(D.measurementText(m)[3],/未收盘/);
});
test('channel boundaries stay parallel after screen-coordinate reprojection, including reversed baselines',()=>{
 for(const points of [[{x:10,y:50},{x:110,y:10},{x:60,y:10}],[{x:110,y:10},{x:10,y:50},{x:60,y:60}]]){
  const q=D.channelPoints(points);assert.equal(q[1].y-q[0].y,q[2].y-q[3].y);assert.equal(q[3].y-q[0].y,q[2].y-q[1].y);
  assert.equal(D.distance(points[2],q[3],q[2]),0);
 }
 assert.equal(D.channelPoints([{x:2,y:2},{x:2,y:10},{x:3,y:5}]),null);
});
test('local storage accepts only bounded well-formed price/time anchors and never silently replaces invalid records',()=>{
 const item={id:'1',type:'channel',points:[{time:1000,price:100},{time:1060,price:101},{time:1060,price:105}]};
 assert.deepEqual(D.decode(JSON.stringify({version:1,items:[item]})),[item]);assert.deepEqual(D.decode(null),[]);
 for(const data of [{version:2,items:[]},{version:1,items:[item,item]},{version:1,items:[{...item,type:'execute'}]},{version:1,items:[{...item,points:[{time:1000,price:0}]}]},{version:1,items:[{...item,points:[item.points[0],item.points[0],item.points[2]]}]}])assert.throws(()=>D.decode(JSON.stringify(data)));
 assert.throws(()=>D.decode('bad json'));assert.throws(()=>D.decode(JSON.stringify({version:1,items:Array.from({length:D.MAX+1},(_,i)=>({...item,id:String(i)}))})));
});
test('duration and sub-cent price differences remain meaningful without currency or tick-size guesses',()=>{
 assert.equal(D.duration(1555200),'18 天');assert.equal(D.duration(3660),'1 小时 1 分钟');assert.equal(D.duration(0),'0 分钟');
 const text=D.measurementText({delta:.00000002,percent:2,seconds:900,bars:1,count:2,volume:0,complete:true});assert.match(text[0],/0\.00000002/);assert.match(text[2],/0 张/);
});

test('historical Binance volume is labelled in base units rather than OKX contracts',()=>{
 const m={delta:1,percent:1,seconds:300,bars:1,count:2,volume:100,complete:true};
 assert.match(D.measurementText(m,'基础币')[2],/100 基础币/);
 assert.match(D.measurementText(m)[2],/100 张/);
});

test('decode accepts single-point hline and hray drawings and rejects invalid point counts',()=>{
 for(const type of ['hline','hray']){
  const item={id:'h1',type,points:[{time:1000,price:105.5}]};
  assert.deepEqual(D.decode(JSON.stringify({version:1,items:[item]})),[item]);
  assert.throws(()=>D.decode(JSON.stringify({version:1,items:[{id:'bad',type,points:[{time:1000,price:105},{time:1060,price:106}]}]})));
 }
 assert.equal(D.toolsHTML(),'');
 const html=D.railHTML();
 for(const tool of ['select','trend','hray','hline','channel','fib','measure'])assert.match(html,new RegExp(`data-cd-tool="${tool}"`));
 for(const toggle of ['magnet','stay','lock','hide'])assert.match(html,new RegExp(`data-cd-toggle="${toggle}"`));
 assert.match(html,/data-cd-action="undo"/);
 assert.match(html,/data-cd-action="trash-menu"/);
 assert.match(html,/data-cd-action="delete"/);
 assert.match(html,/data-cd-action="clear"/);
});

function makeMockNode(tag='div'){
 const listeners=new Map(),children=[],attrs=new Map(),dataset={},classes=new Set();
 let html='';
 const node={
  tagName:tag.toUpperCase(),children,dataset,hidden:false,disabled:false,textContent:'',style:{},clientWidth:660,clientHeight:420,
  get className(){return [...classes].join(' ');},
  set className(v){classes.clear();for(const c of String(v||'').split(/\s+/).filter(Boolean))classes.add(c);},
  get innerHTML(){return html;},
  set innerHTML(v){
   html=String(v);
   if(html.includes('data-cd-title')){
    for(const [k,val] of [['cdTitle','title'],['cdHint','hint'],['cdAction','cancel']]){
     const c=makeMockNode('span');c.dataset[k]=val;children.push(c);
    }
   }
   if(html.includes('data-pa-tip')){
    const tip=makeMockNode('span');tip.dataset.paTip='';children.push(tip);
   }
  },
  classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),toggle:(c,v)=>{if(v===undefined)v=!classes.has(c);v?classes.add(c):classes.delete(c);return v;},contains:c=>classes.has(c)},
  setAttribute:(k,v)=>{attrs.set(k,String(v));},getAttribute:k=>attrs.get(k)??null,
  append(...items){for(const it of items)if(it&&typeof it==='object'){it.parentElement=node;children.push(it);}},
  remove(){},contains:x=>x===node||children.some(c=>c.contains?.(x)),matches:()=>false,
  addEventListener:(t,fn)=>{if(!listeners.has(t))listeners.set(t,[]);listeners.get(t).push(fn);},
  removeEventListener:(t,fn)=>{const a=listeners.get(t);if(a)listeners.set(t,a.filter(f=>f!==fn));},
  dispatch:(t,e={})=>{for(const fn of [...(listeners.get(t)||[])])fn({preventDefault(){},stopImmediatePropagation(){},stopPropagation(){},button:0,buttons:0,isPrimary:true,pointerId:1,key:'',target:node,...e});},
  closest:()=>null,focus(){},getBoundingClientRect:()=>({left:0,top:0,width:660,height:420}),
  querySelector:sel=>node.querySelectorAll(sel)[0]||null,
  querySelectorAll:sel=>{
   const out=[],match=(n,s)=>{
    if(s.startsWith('[data-')){
     const m=s.match(/^\[data-([a-z-]+)(?:="([^"]*)")?\]$/);if(!m)return false;
     const camel=m[1].replace(/-([a-z])/g,(_,c)=>c.toUpperCase());
     return camel in n.dataset&&(m[2]===undefined||n.dataset[camel]===m[2]);
    }
    if(s.startsWith('.'))return n.classList.contains(s.slice(1));
    return false;
   };
   const walk=n=>{for(const c of n.children||[]){for(const p of sel.split(','))if(match(c,p.trim()))out.push(c);walk(c);}};
   walk(node);return out;
  }
 };
 return node;
}

test('rail tools support single-click hline, magnet OHLC snap, stay-in-mode, lock, hide and undo',()=>{
 const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
 const src=fs.readFileSync(path.join(__dirname,'../../yoyo/monitor/static/chart-drawings.js'),'utf8');
 const makeNode=makeMockNode;
 const root=makeNode('div'),docListeners=new Map(),storage=new Map();
 const canvas=makeNode('canvas');canvas.clientHeight=420;
 root.append(canvas);
 // populate rail buttons and toggles cleanly
 const mkBtn=(cls,ds)=>{const b=makeNode('button');if(cls)b.classList.add(cls);Object.assign(b.dataset,ds);b.closest=sel=>sel.includes('data-cd-')?b:null;root.append(b);return b;};
 const btnSelect=mkBtn('',{cdTool:'select'});const btnHline=mkBtn('',{cdTool:'hline'});const btnFib=mkBtn('',{cdTool:'fib'});const btnMagnet=mkBtn('',{cdToggle:'magnet'});
 const btnStay=mkBtn('',{cdToggle:'stay'});const btnLock=mkBtn('',{cdToggle:'lock'});const btnHide=mkBtn('',{cdToggle:'hide'});
 const btnUndo=mkBtn('',{cdAction:'undo'});const btnTrash=mkBtn('',{cdAction:'trash-menu'});
 const trashMenu=makeNode('div');trashMenu.classList.add('cd-trash-menu');trashMenu.hidden=true;root.append(trashMenu);
 const btnDelete=mkBtn('',{cdAction:'delete'});const btnClear=mkBtn('',{cdAction:'clear'});

 const ctx={
  window:{localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,String(v))},addEventListener(){}},
  document:{hidden:false,createElement:makeNode,addEventListener:(t,f)=>docListeners.set(t,f),removeEventListener(){}},
  performance:{now:()=>100},Number,Math,JSON,Array,Object,Map,Set,Date,Error,RegExp
 };
 ctx.window.window=ctx.window;
 vm.runInNewContext(src,ctx);
 const api=ctx.window.SpikeChartDrawings.create({root});
 // Mock LWC chart/series with linear scale: y = 300 - price, logical = x / 50
 const candles=[
  {time:1000,open:100,high:120,low:90,close:110,volume:5},
  {time:1060,open:110,high:140,low:105,close:130,volume:8},
  {time:1120,open:130,high:150,low:120,close:145,volume:12}
 ];
 const chartInst={
  canvas,rows:candles,
  chart:{
   options:()=>({handleScroll:true,handleScale:true,kineticScroll:{mouse:true,touch:true}}),applyOptions(){},
   timeScale:()=>({width:()=>600,height:()=>20,coordinateToLogical:x=>x/50,logicalToCoordinate:i=>i*50}),
   priceScale:()=>({width:()=>0})
  },
  series:{
   attachPrimitive(){},detachPrimitive(){},
   coordinateToPrice:y=>300-y,
   priceToCoordinate:p=>300-p
  }
 };
 api.attach(chartInst,{symbol:'BTC-USDT-SWAP',bar:'1m',source:'OKX'});
 // Toggle magnet + stay
 btnMagnet.closest=()=>btnMagnet;root.dispatch('click',{target:btnMagnet});
 btnStay.closest=()=>btnStay;root.dispatch('click',{target:btnStay});
 assert.equal(btnMagnet.getAttribute('aria-pressed'),'true');
 assert.equal(btnStay.getAttribute('aria-pressed'),'true');

 // Place hline near candle[1].high (140 -> y=160); click at x=50, y=152 (raw price 148, 8px from high 140 -> snaps to 140)
 btnHline.closest=()=>btnHline;root.dispatch('click',{target:btnHline});
 root.dispatch('pointerdown',{target:canvas,clientX:50,clientY:152});
 root.dispatch('pointerup',{target:canvas,clientX:50,clientY:152});
 assert.equal(api.state().items.length,1);
 assert.equal(api.state().items[0].type,'hline');
 assert.equal(api.state().items[0].points[0].price,140,'magnet should snap to nearest OHLC within 28px');
 assert.equal(api.state().mode,'hline','stay mode preserves active tool');

 // Toggle hide & check lock prevents move
 btnSelect.closest=()=>btnSelect;root.dispatch('click',{target:btnSelect});
 btnLock.closest=()=>btnLock;root.dispatch('click',{target:btnLock});
 root.dispatch('pointerdown',{target:canvas,clientX:200,clientY:160});
 root.dispatch('pointermove',{target:canvas,clientX:200,clientY:220});
 root.dispatch('pointerup',{target:canvas,clientX:200,clientY:220});
 assert.equal(api.state().items[0].points[0].price,140,'locked drawing cannot be dragged');

 btnHide.closest=()=>btnHide;root.dispatch('click',{target:btnHide});
 assert.equal(api.state().selected,null,'hide clears selection');
 btnHide.closest=()=>btnHide;root.dispatch('click',{target:btnHide});
 btnTrash.closest=()=>btnTrash;root.dispatch('click',{target:btnTrash});
 assert.equal(trashMenu.hidden,false);
 btnClear.closest=()=>btnClear;root.dispatch('click',{target:btnClear});
 assert.equal(api.state().items.length,0);
 assert.equal(btnUndo.disabled,false);
 btnUndo.closest=()=>btnUndo;root.dispatch('click',{target:btnUndo});
 assert.equal(api.state().items.length,1);

 // Shift + drag in select mode creates a measure drawing without revealing bottom .cd-status strip
 const beforeMeasureCount=api.state().items.length;
 root.dispatch('pointerdown',{target:canvas,clientX:50,clientY:180,shiftKey:true});
 root.dispatch('pointermove',{target:canvas,clientX:150,clientY:140,shiftKey:true});
 root.dispatch('pointerup',{target:canvas,clientX:150,clientY:140,shiftKey:true});
 assert.equal(api.state().items.length,beforeMeasureCount+1);
 const measured=api.state().items.at(-1);
 assert.equal(measured.type,'measure');
 assert.equal(api.state().selected,measured.id);
 const statusNode=root.children.find(c=>c.innerHTML?.includes?.('data-cd-title'));
 assert.equal(statusNode.hidden,true,'measure selection does not show the bottom banner');
 const mSummary=D.measurementText({delta:0.0034063083,percent:2.5762,seconds:1800,bars:6,count:7,volume:383578,complete:true});
 assert.equal(mSummary.length,3,'complete interval omits redundant endpoint boilerplate');
 assert.match(mSummary[0],/^\+2\.58% \(\+0\.00341\)$/);
 assert.match(mSummary[2],/Vol 383\.6K 张/);

 const railMarkup=D.railHTML();
 assert.match(railMarkup,/width="22" height="22"/,'rail buttons use enlarged 22px SVG icons');
 assert.match(railMarkup,/data-cd-tip="十字光标"/);
 assert.match(railMarkup,/data-cd-tip="测量（Shift\+拖拽）"/);
 assert.match(railMarkup,/data-cd-tip="撤销"/);
 assert.match(railMarkup,/data-cd-tip="删除 \/ 清空"/);
 assert.match(railMarkup,/data-cd-tip="斐波那契回撤"/);
 assert.doesNotMatch(railMarkup,/\stitle=/,'rail uses instant CSS hover tooltips rather than slow native title');

 // Fibonacci retracement math, decode validation, drag creation, canvas paint, hit selection & handle drag
 const fibUp=D.fibLevels(200,100);
 assert.equal(fibUp.find(l=>l.ratio===0).price,100);
 assert.ok(Math.abs(fibUp.find(l=>l.ratio===0.618).price-161.8)<1e-9);
 assert.ok(Math.abs(fibUp.find(l=>l.ratio===1.618).price-261.8)<1e-9);
 const fibDown=D.fibLevels(100,200);
 assert.ok(Math.abs(fibDown.find(l=>l.ratio===0.618).price-138.2)<1e-9);
 assert.ok(Math.abs(fibDown.find(l=>l.ratio===1.618).price-38.2)<1e-9);
 const fibSample={id:'fib-1',type:'fib',points:[{time:1000,price:200},{time:1120,price:100}]};
 assert.deepEqual(D.decode(JSON.stringify({version:1,items:[fibSample]})),[fibSample]);
 assert.throws(()=>D.decode(JSON.stringify({version:1,items:[{id:'fib-bad',type:'fib',points:[{time:1000,price:200}]}]})));

 btnLock.closest=()=>btnLock;root.dispatch('click',{target:btnLock}); // unlock
 btnStay.closest=()=>btnStay;root.dispatch('click',{target:btnStay}); // disable stay
 if(btnMagnet.getAttribute('aria-pressed')==='true'){btnMagnet.closest=()=>btnMagnet;root.dispatch('click',{target:btnMagnet});}
 btnFib.closest=()=>btnFib;root.dispatch('click',{target:btnFib});
 assert.equal(api.state().mode,'fib');
 const stripTitle=root.querySelector('[data-cd-title]');
 assert.match(stripTitle.textContent,/斐波那契回撤/);
 root.dispatch('pointerdown',{target:canvas,clientX:0,clientY:100}); // time 1000, price 200
 root.dispatch('pointermove',{target:canvas,clientX:100,clientY:200});
 root.dispatch('pointerup',{target:canvas,clientX:100,clientY:200}); // time 1120, price 100
 const fibItem=api.state().items.at(-1);
 assert.equal(fibItem.type,'fib');
 assert.equal(fibItem.points[0].price,200);
 assert.equal(fibItem.points[1].price,100);
 assert.equal(api.state().mode,'select');

 // Test paint renders horizontal Fib lines and labels
 const drawnText=[];
 const mockCtx={
   save(){},restore(){},beginPath(){},rect(){},clip(){},moveTo(){},lineTo(){},stroke(){},fill(){},arc(){},roundRect(){},fillRect(){},strokeRect(){},closePath(){},
   setLineDash(){},measureText:t=>({width:String(t).length*6}),
   fillText(txt){drawnText.push(String(txt));}
 };
 api.paint({context:mockCtx,mediaSize:{width:600,height:400}});
 assert.ok(drawnText.some(t=>t.includes('0.618 (161.8)')),'renders 0.618 price label');
 assert.ok(drawnText.some(t=>t.includes('1.618 (261.8)')),'renders 1.618 extension label');

 // Deselect then click on 0.618 line (away from endpoints) -> selects fibItem
 root.dispatch('pointerdown',{target:canvas,clientX:500,clientY:10});
 root.dispatch('pointerup',{target:canvas,clientX:500,clientY:10});
 assert.equal(api.state().selected,null);
 root.dispatch('pointerdown',{target:canvas,clientX:60,clientY:138.2});
 root.dispatch('pointerup',{target:canvas,clientX:60,clientY:138.2});
 assert.equal(api.state().selected,fibItem.id,'clicking a horizontal fib level selects the fib drawing');

 // Drag second handle from (100,200) to (100,220 -> price 80)
 root.dispatch('pointerdown',{target:canvas,clientX:100,clientY:200});
 root.dispatch('pointermove',{target:canvas,clientX:100,clientY:220});
 root.dispatch('pointerup',{target:canvas,clientX:100,clientY:220});
 assert.equal(api.state().items.find(d=>d.id===fibItem.id).points[1].price,80);
});

test('hovering axis alert [+] button or right price scale keeps horizontal crosshair dashed line active',()=>{
 const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
 const src=fs.readFileSync(path.join(__dirname,'../../yoyo/monitor/static/chart-drawings.js'),'utf8');
 const makeNode=makeMockNode;
 const root=makeNode('div'),canvas=makeNode('canvas');
 root.append(canvas);
 const crosshairCalls=[],clears=[];
 const chartInst={
  canvas,rows:[{time:1000,open:100,high:120,low:90,close:110,volume:5},{time:1060,open:110,high:140,low:105,close:130,volume:8}],
  chart:{
   options:()=>({handleScroll:true,handleScale:true,kineticScroll:{mouse:true,touch:true}}),applyOptions(){},
   setCrosshairPosition:(p,t,s)=>crosshairCalls.push({p,t,s}),
   clearCrosshairPosition:()=>clears.push(true),
   timeScale:()=>({width:()=>600,height:()=>20,coordinateToLogical:x=>x/50,logicalToCoordinate:i=>i*50}),
   priceScale:()=>({width:()=>0})
  },
  series:{attachPrimitive(){},detachPrimitive(){},coordinateToPrice:y=>300-y,priceToCoordinate:p=>300-p}
 };
 const ctx={
  window:{localStorage:{getItem:()=>null,setItem(){}},fetch:async()=>({ok:true,json:async()=>({items:[]})}),addEventListener(){},removeEventListener(){}},
  document:{hidden:false,createElement:makeNode,addEventListener(){},removeEventListener(){}},
  performance:{now:()=>100},Number,Math,JSON,Array,Object,Map,Set,Date,Error,RegExp,setInterval:()=>1,clearInterval(){}
 };
 ctx.window.window=ctx.window;
 vm.runInNewContext(src,ctx);
 const api=ctx.window.SpikeChartDrawings.create({root});
 api.attach(chartInst,{symbol:'BTC-USDT-SWAP',bar:'1m',source:'OKX'});
 const btn=canvas.children.find(c=>c.classList?.contains('pa-axis-btn'));
 assert.ok(btn,'axis button created');

 // Move over main plot at x=50 (bar time 1060), y=140 (price 160)
 root.dispatch('pointermove',{target:canvas,clientX:50,clientY:140});
 assert.equal(btn.hidden,false);
 assert.equal(btn.style.top,'140px');
 assert.equal(crosshairCalls.length,0,'native canvas crosshair handles plot hover');

 // Cursor enters the floating [+] button (which fires canvas mouseleave -> btn mouseenter)
 btn.dispatch('pointerenter');
 btn.dispatch('mouseenter');
 assert.equal(crosshairCalls.length,2);
 assert.deepEqual(crosshairCalls.at(-1),{p:160,t:1060,s:chartInst.series},'restores native crosshair at locked price & bar');

 // Micro-movement while hovering [+] keeps price & position locked rather than jittering away
 root.dispatch('pointermove',{target:btn,clientX:595,clientY:144});
 assert.equal(btn.style.top,'140px');

 // Leaving [+] to outside the canvas clears pinned crosshair and hides button
 btn.dispatch('mouseleave',{relatedTarget:root});
 assert.equal(btn.hidden,true);
 assert.ok(clears.length>=1);

 // Moving onto right price scale (x=620 > 600) activates fallback crosshair dashed line when setCrosshairPosition is absent
 delete chartInst.chart.setCrosshairPosition;
 root.dispatch('pointermove',{target:canvas,clientX:620,clientY:150});
 const segments=[];
 const mockCtx={save(){},restore(){},beginPath(){},rect(){},clip(){},moveTo(x,y){this._x=x;this._y=y;},lineTo(x,y){segments.push([this._x,this._y,x,y]);},stroke(){},setLineDash(){},measureText:()=>({width:20}),fillText(){}};
 api.paint({context:mockCtx,mediaSize:{width:600,height:400}});
 assert.ok(segments.some(seg=>seg[0]===0&&seg[2]===600&&seg[1]===150&&seg[3]===150),'fallback horizontal dashed line spans full chart');

 // Dragging canvas with primary button held (buttons:1) hides axis button once and skips getBoundingClientRect
 let rectReads=0;
 const origRect=canvas.getBoundingClientRect;
 canvas.getBoundingClientRect=()=>{rectReads++;return origRect();};
 root.dispatch('pointermove',{target:canvas,clientX:200,clientY:120,buttons:1});
 assert.equal(btn.hidden,true,'holding mouse button to pan hides floating [+] button');
 assert.equal(rectReads,0,'panning with buttons:1 skips getBoundingClientRect measurement');
 api.destroy();
});

test('pointermove over main plot skips primitive redraw and identical price-alert polls avoid redundant updates',async()=>{
 const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
 const src=fs.readFileSync(path.join(__dirname,'../../yoyo/monitor/static/chart-drawings.js'),'utf8');
 const root=makeMockNode('div'),canvas=makeMockNode('canvas');
 root.append(canvas);
 let redraws=0;
 const items=[{id:1,symbol:'BTC-USDT-SWAP',target_price:200,direction:'above',status:'active',created_ms:1000}];
 const chartInst={
  canvas,rows:[{time:1000,open:100,high:120,low:90,close:110,volume:5}],
  chart:{options:()=>({}),applyOptions(){},setCrosshairPosition(){},clearCrosshairPosition(){},
    timeScale:()=>({width:()=>600,height:()=>20,coordinateToLogical:x=>x/50,logicalToCoordinate:i=>i*50}),priceScale:()=>({width:()=>0})},
  series:{attachPrimitive(p){p.attached({requestUpdate:()=>{redraws++;}});},detachPrimitive(){},coordinateToPrice:y=>300-y,priceToCoordinate:p=>300-p}
 };
 const ctx={
  window:{localStorage:{getItem:()=>null,setItem(){}},fetch:async()=>({ok:true,json:async()=>({items})}),addEventListener(){},removeEventListener(){}},
  document:{hidden:false,createElement:makeMockNode,addEventListener(){},removeEventListener(){}},
  performance:{now:()=>100},Number,Math,JSON,Array,Object,Map,Set,Date,Error,RegExp,setInterval:()=>1,clearInterval(){},setTimeout:()=>1,clearTimeout(){}
 };
 ctx.window.window=ctx.window;
 vm.runInNewContext(src,ctx);
 const api=ctx.window.SpikeChartDrawings.create({root});
 api.attach(chartInst,{symbol:'BTC-USDT-SWAP',bar:'1m',source:'OKX'});
 await new Promise(r=>setImmediate(r));
 const initialRedraws=redraws;
 for(let x=40;x<240;x+=20)root.dispatch('pointermove',{target:canvas,clientX:x,clientY:120});
 assert.equal(redraws,initialRedraws,'hovering main plot never triggers full primitive redraws');
 await api.syncPriceAlerts();
 assert.equal(redraws,initialRedraws,'unchanged /api/price-alerts response skips redundant redraws');
 api.destroy();
});

test('independent price-alerts sidebar separates alerts from market alarms, updates unread badge, and supports logs/restart/jump',async ()=>{
 const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
 const src=fs.readFileSync(path.join(__dirname,'../../yoyo/monitor/static/chart-drawings.js'),'utf8');
 const storage=new Map();
 const panelHost=makeMockNode('div');panelHost.dataset.rpView='price-alerts';
 const scrollNode=makeMockNode('div');scrollNode.dataset.paScroll='';
 const tabAlerts=makeMockNode('button');tabAlerts.dataset.paTab='alerts';
 const tabLogs=makeMockNode('button');tabLogs.dataset.paTab='logs';
 const tabBadge=makeMockNode('span');tabBadge.dataset.paTabBadge='';tabBadge.hidden=true;
 const railBadge=makeMockNode('span');railBadge.dataset.paRailBadge='';railBadge.hidden=true;
 const formPrice=makeMockNode('input');formPrice.dataset.paFormPrice='';
 const formDir=makeMockNode('select');formDir.dataset.paFormDir='';formDir.value='auto';
 const formNote=makeMockNode('input');formNote.dataset.paFormNote='';formNote.value='';
 const searchIn=makeMockNode('input');searchIn.dataset.paSearch='';
 const createBox=makeMockNode('form');createBox.dataset.paCreateForm='';createBox.hidden=true;
 const menuBox=makeMockNode('div');menuBox.dataset.paMenu='';menuBox.hidden=true;
 const btnClearTrig=makeMockNode('button');btnClearTrig.dataset.paBulk='clear-triggered';
 menuBox.append(btnClearTrig);
 Object.defineProperty(panelHost,'innerHTML',{
  get:()=>panelHost._html||'',
  set:v=>{
   panelHost._html=String(v);
   if(panelHost._html.includes('data-pa-scroll')){
    panelHost.children.length=0;
    panelHost.append(tabAlerts,tabLogs,tabBadge,searchIn,createBox,formDir,formPrice,formNote,menuBox,scrollNode);
   }
  }
 });
 const marketHost=makeMockNode('div');marketHost.className='tl-body';
 const root=makeMockNode('div');root.dataset.eventSource='alarm';
 const canvas=makeMockNode('canvas');
 root.append(canvas,marketHost,panelHost,railBadge);

 let fakeAlerts=[
  {id:1,symbol:'ETH-USDT-SWAP',target_price:1788.81,direction:'above',note:'',status:'triggered',created_ms:1000,triggered_ms:2000,triggered_price:1790.5},
  {id:2,symbol:'SOL-USDT-SWAP',target_price:180.5,direction:'below',note:'回踩支撑',status:'active',created_ms:3000,triggered_ms:null,triggered_price:null}
 ];
 const fetchCalls=[];
 const pickedSymbols=[];
 const ctx={
  window:{
   localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,String(v))},
   fetch:async (url,opts={})=>{
    fetchCalls.push({url,method:opts.method||'GET',body:opts.body?JSON.parse(opts.body):null});
    if((opts.method||'GET')==='PATCH'&&url.endsWith('/1')){
     fakeAlerts=fakeAlerts.map(a=>a.id===1?{...a,status:'active',triggered_ms:null,triggered_price:null}:a);
    }else if((opts.method||'GET')==='DELETE'&&url.endsWith('/2')){
     fakeAlerts=fakeAlerts.filter(a=>a.id!==2);
    }
    return {ok:true,json:async()=>({items:fakeAlerts})};
   },
   addEventListener(){},removeEventListener(){}
  },
  document:{hidden:false,createElement:makeMockNode,addEventListener(){},removeEventListener(){}},
  performance:{now:()=>100},Number,Math,JSON,Array,Object,Map,Set,Date,Error,RegExp,Intl,setInterval:()=>1,clearInterval(){},setTimeout:()=>1,clearTimeout(){}
 };
 ctx.window.window=ctx.window;
 vm.runInNewContext(src,ctx);
 const api=ctx.window.SpikeChartDrawings.create({root,onSymbol:s=>pickedSymbols.push(s)});
 api.attach({
  canvas,rows:[{time:1000,open:100,high:120,low:90,close:110,volume:5}],
  chart:{options:()=>({}),applyOptions(){},timeScale:()=>({width:()=>600,height:()=>20,coordinateToLogical:()=>0,logicalToCoordinate:()=>0}),priceScale:()=>({width:()=>0})},
  series:{attachPrimitive(){},detachPrimitive(){},coordinateToPrice:y=>300-y,priceToCoordinate:p=>300-p}
 },{symbol:'BTC-USDT-SWAP',bar:'1m',source:'OKX'});
 await new Promise(r=>setImmediate(r));

 // 1. Market alarm container remains clean (no injected .pa-ledger-section)
 assert.equal(marketHost.children.length,0,'custom alerts must not inject into market alarm tl-body');

 // 2. Unread badge shows "1" on rail & 日志 tab, and panel renders both active + triggered status
 assert.equal(railBadge.hidden,false);
 assert.equal(railBadge.textContent,'1');
 assert.equal(tabBadge.hidden,false);
 assert.equal(tabBadge.textContent,'1');
 assert.match(scrollNode.innerHTML,/SOLUSDT\.P 下穿 180\.5/);
 assert.match(scrollNode.innerHTML,/监控中/);
 assert.match(scrollNode.innerHTML,/ETHUSDT\.P 上穿 1,788\.81/);
 assert.match(scrollNode.innerHTML,/停止 — 已触发/);
 assert.match(scrollNode.innerHTML,/回踩支撑/);

 // 3. Switching to 日志 tab marks triggered alerts seen and clears unread badges
 tabLogs.closest=sel=>sel==='[data-pa-tab]'?tabLogs:null;
 panelHost.dispatch('click',{target:tabLogs});
 assert.equal(railBadge.hidden,true);
 assert.equal(tabBadge.hidden,true);
 assert.match(scrollNode.innerHTML,/触发价 1,790\.5/);
 assert.doesNotMatch(scrollNode.innerHTML,/SOLUSDT\.P/);

 // 4. Clicking row jumps chart via onSymbol callback
 tabAlerts.closest=sel=>sel==='[data-pa-tab]'?tabAlerts:null;
 panelHost.dispatch('click',{target:tabAlerts});
 const symBtn=makeMockNode('button');symBtn.dataset.paSym='ETH-USDT-SWAP';
 symBtn.closest=sel=>sel==='[data-pa-sym]'?symBtn:null;
 panelHost.dispatch('click',{target:symBtn});
 assert.deepEqual(pickedSymbols,['ETH-USDT-SWAP']);

 // 5. Restarting triggered alert sends PATCH and sets status back to active
 const restartBtn=makeMockNode('button');restartBtn.dataset.paRestart='1';
 restartBtn.closest=sel=>sel==='[data-pa-restart]'?restartBtn:null;
 panelHost.dispatch('click',{target:restartBtn});
 await new Promise(r=>setImmediate(r));
 await new Promise(r=>setImmediate(r));
 assert.ok(fetchCalls.some(c=>c.method==='PATCH'&&c.url==='/api/price-alerts/1'));
 assert.doesNotMatch(scrollNode.innerHTML,/停止 — 已触发/);

 api.destroy();
});

test('long and short position boxes default to 1:3 R/R, support direct rail buttons, full-edge resize, body pan, magnet snap ring and floating toolbar',()=>{
 const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
 const src=fs.readFileSync(path.join(__dirname,'../../yoyo/monitor/static/chart-drawings.js'),'utf8');
 const html=D.railHTML();
 assert.match(html,/data-cd-tool="long"/);
 assert.match(html,/data-cd-tool="short"/);
 assert.match(html,/data-cd-tip="多头预测（1:3）"/);
 assert.match(html,/data-cd-tip="空头预测（1:3）"/);
 assert.doesNotMatch(html,/class="cd-pos-menu"/,'rail uses direct top-level long/short buttons without popup menu');

 // Decode validation for long and short 3-point items
 const validLong={id:'l1',type:'long',points:[{time:1000,price:100},{time:1240,price:130},{time:1000,price:90}]};
 const validShort={id:'s1',type:'short',points:[{time:1000,price:100},{time:1240,price:70},{time:1000,price:110}]};
 assert.deepEqual(D.decode(JSON.stringify({version:1,items:[validLong,validShort]})),[validLong,validShort]);
 // Reject inverted long (target <= entry or stop >= entry) or inverted short
 assert.throws(()=>D.decode(JSON.stringify({version:1,items:[{id:'bad1',type:'long',points:[{time:1000,price:100},{time:1240,price:90},{time:1000,price:80}]}]})));
 assert.throws(()=>D.decode(JSON.stringify({version:1,items:[{id:'bad2',type:'short',points:[{time:1000,price:100},{time:1240,price:120},{time:1000,price:110}]}]})));

 const root=makeMockNode('div'),storage=new Map();
 const canvas=makeMockNode('canvas');canvas.clientHeight=420;
 root.append(canvas);
 const mkBtn=(cls,ds)=>{const b=makeMockNode('button');if(cls)b.classList.add(cls);Object.assign(b.dataset,ds);b.closest=sel=>sel.includes('data-cd-')?b:null;root.append(b);return b;};
 const btnLong=mkBtn('',{cdTool:'long'});
 const btnShort=mkBtn('',{cdTool:'short'});
 const btnTrend=mkBtn('',{cdTool:'trend'});

 const ctx={
  window:{localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,String(v))},addEventListener(){}},
  document:{hidden:false,createElement:makeMockNode,addEventListener(){},removeEventListener(){}},
  performance:{now:()=>100},Number,Math,JSON,Array,Object,Map,Set,Date,Error,RegExp
 };
 ctx.window.window=ctx.window;
 vm.runInNewContext(src,ctx);
 const api=ctx.window.SpikeChartDrawings.create({root});
 // Linear scale: y = 300 - price, logical = x / 50 (step = 60s)
 const candles=[
  {time:1000,open:100,high:120,low:90,close:110,volume:5},
  {time:1060,open:110,high:140,low:105,close:130,volume:8},
  {time:1120,open:130,high:150,low:120,close:145,volume:12}
 ];
 api.attach({
  canvas,rows:candles,
  chart:{
   options:()=>({handleScroll:true,handleScale:true,kineticScroll:{mouse:true,touch:true}}),applyOptions(){},
   timeScale:()=>({width:()=>600,height:()=>20,coordinateToLogical:x=>x/50,logicalToCoordinate:i=>i*50}),
   priceScale:()=>({width:()=>0})
  },
  series:{attachPrimitive(){},detachPrimitive(){},coordinateToPrice:y=>300-y,priceToCoordinate:p=>300-p}
 },{symbol:'BTC-USDT-SWAP',bar:'1m',source:'OKX'});

 // Click direct top-level long button -> enters 'long' mode immediately
 btnLong.closest=()=>btnLong;root.dispatch('click',{target:btnLong});
 assert.equal(api.state().mode,'long');

 // Single-click on canvas at x=50 (time=1060), y=100 (price=200) -> places 1:3 long position box
 root.dispatch('pointerdown',{target:canvas,clientX:50,clientY:100});
 root.dispatch('pointerup',{target:canvas,clientX:50,clientY:100});
 assert.equal(api.state().items.length,1);
 const longItem=api.state().items[0];
 assert.equal(longItem.type,'long');
 assert.equal(longItem.points[0].price,200);
 const mLong=D.positionMetrics('long',longItem.points);
 assert.ok(Math.abs(mLong.rr-3)<1e-6,'default long position R/R must be 1:3');
 assert.match(mLong.rrText,/盈亏比 3\.00/);
 assert.match(mLong.targetText,/^目标 /);
 assert.match(mLong.stopText,/^止损 /);

 // Floating mini action bar tracks selected item
 const statusNode=root.children.find(c=>c.innerHTML?.includes?.('data-cd-title'));
 assert.equal(statusNode.classList.contains('is-floating'),true,'selected drawing activates floating mini toolbar');
 assert.ok(statusNode.style.left.endsWith('px')&&statusNode.style.top.endsWith('px'),'floating toolbar positions near selected shape');

 // Drag along the middle of the top target edge (x=120, away from left corner handle x=50!) to price=280 (y=20)
 const yTp=300-longItem.points[1].price;
 root.dispatch('pointerdown',{target:canvas,clientX:120,clientY:yTp});
 root.dispatch('pointermove',{target:canvas,clientX:120,clientY:20});
 root.dispatch('pointerup',{target:canvas,clientX:120,clientY:20});
 assert.equal(api.state().items[0].points[1].price,280,'dragging anywhere along target horizontal edge updates target price');

 // Drag along the middle of the bottom stop edge (x=120, y=300-stopPrice) to price=160 (y=140)
 const ySl=300-api.state().items[0].points[2].price;
 root.dispatch('pointerdown',{target:canvas,clientX:120,clientY:ySl});
 root.dispatch('pointermove',{target:canvas,clientX:120,clientY:140});
 root.dispatch('pointerup',{target:canvas,clientX:120,clientY:140});
 assert.equal(api.state().items[0].points[2].price,160,'dragging anywhere along stop horizontal edge updates stop price');
 // Now entry=200, target=280 (+80), stop=160 (-40) -> R/R = 2.00
 assert.equal(D.positionMetrics('long',api.state().items[0].points).rr,2);

 // Drag interior of the box (x=100, y=80 -> price=220) to (x=150, y=70 -> +1 bar (+60s), +10 price)
 root.dispatch('pointerdown',{target:canvas,clientX:100,clientY:80});
 root.dispatch('pointermove',{target:canvas,clientX:150,clientY:70});
 root.dispatch('pointerup',{target:canvas,clientX:150,clientY:70});
 const panned=api.state().items[0];
 assert.equal(panned.points[0].time,1120,'body drag pans entry time by +1 bar');
 assert.equal(panned.points[0].price,210,'body drag pans entry price by +10');
 assert.equal(panned.points[1].price,290,'body drag pans target price by +10');
 assert.equal(panned.points[2].price,170,'body drag pans stop price by +10');
 assert.equal(D.positionMetrics('long',panned.points).rr,2,'body drag preserves R/R ratio');

 // Draw a trend line using Ctrl temporary magnet snap (magnet pref is false, ctrlKey is true)
 btnTrend.closest=()=>btnTrend;root.dispatch('click',{target:btnTrend});
 // At x=0 (candle[0].high=120 -> y=180), pointermove with ctrlKey:true at y=174 snaps to 120 and sets snapPoint
 root.dispatch('pointermove',{target:canvas,clientX:0,clientY:174,ctrlKey:true});
 assert.deepEqual(api.state().snapPoint,{time:1000,price:120},'Ctrl key temporarily enables OHLC magnet snap');
 root.dispatch('pointerdown',{target:canvas,clientX:0,clientY:174,ctrlKey:true});
 root.dispatch('pointermove',{target:canvas,clientX:100,clientY:146,ctrlKey:true}); // candle[2].high=150 -> y=150
 root.dispatch('pointerup',{target:canvas,clientX:100,clientY:146,ctrlKey:true});
 const trendItem=api.state().items.at(-1);
 assert.equal(trendItem.type,'trend');
 assert.equal(trendItem.points[0].price,120);
 assert.equal(trendItem.points[1].price,150);

 // Drag the middle of the trend line body (x=50, y=165 -> price=135) to (x=100, y=155 -> +1 bar (+60s), +10 price)
 root.dispatch('pointerdown',{target:canvas,clientX:50,clientY:165});
 root.dispatch('pointermove',{target:canvas,clientX:100,clientY:155});
 root.dispatch('pointerup',{target:canvas,clientX:100,clientY:155});
 const movedTrend=api.state().items.find(d=>d.id===trendItem.id);
 assert.deepEqual(movedTrend.points,[{time:1060,price:130},{time:1180,price:160}],'dragging trend line body translates both endpoints together');

 // Select short tool directly and place a 1:3 short position box at x=50 (time=1060), y=100 (price=200)
 btnShort.closest=()=>btnShort;root.dispatch('click',{target:btnShort});
 assert.equal(api.state().mode,'short');
 root.dispatch('pointerdown',{target:canvas,clientX:50,clientY:100});
 root.dispatch('pointerup',{target:canvas,clientX:50,clientY:100});
 const shortItem=api.state().items.at(-1);
 assert.equal(shortItem.type,'short');
 assert.ok(shortItem.points[2].price>shortItem.points[0].price&&shortItem.points[0].price>shortItem.points[1].price);
 assert.ok(Math.abs(D.positionMetrics('short',shortItem.points).rr-3)<1e-6,'default short position R/R must be 1:3');

 // Verify canvas paint renders full 3 pills for selected shortItem, and compact 1 pill for unselected longItem
 const drawnText=[];
 const mockCtx={
  save(){},restore(){},beginPath(){},rect(){},clip(){},moveTo(){},lineTo(){},stroke(){},fill(){},arc(){},roundRect(){},fillRect(){},strokeRect(){},closePath(){},
  setLineDash(){},measureText:t=>({width:String(t).length*6}),
  fillText(txt){drawnText.push(String(txt));}
 };
 api.paint({context:mockCtx,mediaSize:{width:600,height:400}});
 assert.ok(drawnText.some(t=>t.includes('盈亏比 3.00')),'renders 1:3 R/R pill on canvas');
 assert.ok(drawnText.some(t=>t.startsWith('目标 ')),'renders target pill for selected box');
 assert.ok(drawnText.some(t=>t.startsWith('止损 ')),'renders stop pill for selected box');
 assert.ok(drawnText.includes('盈亏比 2.00'),'unselected long box renders only compact center R/R pill');
});

test('mobile drawing bottom sheet filters categories/search, persists favorites, selects real tools and syncs mobile undo',()=>{
 const html=D.mobileSheetHTML({category:'all',query:'',favs:['long','trend'],mode:'trend',prefs:{magnet:true}});
 assert.match(html,/<h3>绘图<\/h3>/);
 assert.match(html,/data-cd-sheet-search/);
 assert.match(html,/data-cd-sheet-cat="measure"/);
 assert.match(html,/data-cd-tool="long"/);
 assert.match(html,/data-cd-fav="long"/);
 assert.match(html,/data-cd-toggle="magnet" aria-pressed="true"/);
 assert.equal(D.SHEET_TOOLS.length,9,'sheet exposes only the 9 real implemented tools (8 drawings + select)');

 // Filter by category & query
 assert.deepEqual(D.filterSheetTools({category:'measure'}).map(t=>t.id),['long','short','measure']);
 assert.deepEqual(D.filterSheetTools({category:'channels'}).map(t=>t.id),['channel','fib']);
 assert.deepEqual(D.filterSheetTools({category:'favorites',favs:['fib','hline']}).map(t=>t.id),['hline','fib']);
 assert.deepEqual(D.filterSheetTools({category:'lines',query:'斐波'}).map(t=>t.id),['fib'],'search ignores active category tab');
 assert.deepEqual(D.filterSheetTools({query:'short'}).map(t=>t.id),['short']);

 // Runtime bottom sheet interaction + mobile undo visibility + livePriceAnchor
 const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
 const src=fs.readFileSync(path.join(__dirname,'../../yoyo/monitor/static/chart-drawings.js'),'utf8');
 const storage=new Map();
 const root=makeMockNode('section'),canvas=makeMockNode('canvas');
 canvas.clientWidth=390;canvas.clientHeight=680;
 root.append(canvas);
 const mobileUndo=makeMockNode('button');
 Object.assign(mobileUndo.dataset,{cdAction:'undo',rp:'mobile-undo'});
 mobileUndo.hidden=true;
 const mobileDrawBtn=makeMockNode('button');
 Object.assign(mobileDrawBtn.dataset,{rpAction:'mobile-draw'});
 root.append(mobileUndo,mobileDrawBtn);
 const ctx={
  window:{localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,String(v))},addEventListener(){},removeEventListener(){}},
  document:{hidden:false,createElement:makeMockNode,addEventListener(){},removeEventListener(){}},
  performance:{now:()=>100},Number,Math,JSON,Array,Object,Map,Set,Date,Error,RegExp
 };
 ctx.window.window=ctx.window;
 vm.runInNewContext(src,ctx);
 const api=ctx.window.SpikeChartDrawings.create({root});
 api.attach({
  canvas,rows:[{time:1000,open:100,high:120,low:90,close:110,volume:5},{time:1060,open:110,high:130,low:105,close:125,volume:7}],
  chart:{
   options:()=>({handleScroll:true,handleScale:true,kineticScroll:{mouse:true,touch:true}}),applyOptions(){},
   timeScale:()=>({width:()=>330,height:()=>24,coordinateToLogical:x=>x/50,logicalToCoordinate:i=>i*50}),
   priceScale:side=>({width:()=>side==='right'?60:0})
  },
  series:{attachPrimitive(){},detachPrimitive(){},coordinateToPrice:y=>300-y,priceToCoordinate:p=>300-p}
 },{symbol:'BTC-USDT-SWAP',bar:'15m',source:'OKX'});

 // livePriceAnchor exposes right-axis Y coordinate for countdown badge
 const anchor=api.livePriceAnchor();
 assert.deepEqual({...anchor},{y:175,scaleWidth:60,height:656,price:125});

 // Open sheet, toggle favorite (stays open & persists), then pick a tool (closes sheet)
 api.openMobileSheet();
 assert.equal(api.isMobileSheetOpen(),true);
 assert.equal(mobileDrawBtn.getAttribute('aria-expanded'),'true');
 const favFib=makeMockNode('button');favFib.dataset.cdFav='fib';favFib.closest=()=>favFib;
 root.append(favFib);
 root.dispatch('click',{target:favFib});
 assert.equal(api.isMobileSheetOpen(),true,'toggling favorite keeps drawing sheet open');
 assert.ok(JSON.parse(storage.get('spike.chart.drawings.favs.v1')).includes('fib'));

 // Clicking tool button inside sheet chooses tool and closes sheet
 const sheetEl=root.children.find(c=>c.className==='cd-mobile-sheet'||c.classList?.contains?.('cd-mobile-sheet'));
 const pickHline=makeMockNode('button');pickHline.dataset.cdTool='hline';pickHline.closest=()=>pickHline;
 sheetEl.append(pickHline);
 root.dispatch('click',{target:pickHline});
 assert.equal(api.state().mode,'hline');
 assert.equal(api.isMobileSheetOpen(),false,'picking a tool from mobile sheet dismisses sheet');

 // Placing hline populates undo stack and reveals mobile undo button
 assert.equal(mobileUndo.hidden,true);
 root.dispatch('pointerdown',{target:canvas,clientX:50,clientY:175});
 root.dispatch('pointerup',{target:canvas,clientX:50,clientY:175});
 assert.equal(api.state().items.length,1);
 assert.equal(mobileUndo.hidden,false,'mobile undo button appears once undo stack is non-empty');
 assert.equal(mobileUndo.disabled,false);
 api.destroy();
});
