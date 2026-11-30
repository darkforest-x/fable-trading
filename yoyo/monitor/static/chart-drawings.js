/* Display-only drawings, adapted from Stitch 9fcc51e5d9214869872995f628e3d4aa.
 * LWC 4.2 coordinates are transient; stored points use UTC seconds and prices.
 * OKX candle volume is contracts (r[5]), not quote-currency turnover. Prefix
 * sums include both endpoint candles; partial coverage is explicitly marked.
 * No trading API, candle mutation, autoscale contribution or background timer.
 */
(() => {
  'use strict';
  const finite=Number.isFinite,MAX=100,PREFIX='spike:chart-drawings:v1:';
  const labels={select:'选择',trend:'趋势线',hray:'水平射线',hline:'水平线',channel:'平行通道',fib:'斐波那契回撤',long:'多头预测',short:'空头预测',measure:'测量'};
  const isPos=type=>type==='long'||type==='short';
  const singleClick=type=>type==='hray'||type==='hline'||isPos(type);
  const needPoints=type=>type==='channel'||isPos(type)?3:(type==='hray'||type==='hline')?1:2;
  const FIB_LEVELS=[
    {ratio:0,label:'0',color:'#788291'},
    {ratio:0.236,label:'0.236',color:'#ef4444'},
    {ratio:0.382,label:'0.382',color:'#f59e0b'},
    {ratio:0.5,label:'0.5',color:'#10b981'},
    {ratio:0.618,label:'0.618',color:'#1684ed'},
    {ratio:0.786,label:'0.786',color:'#0ea5e9'},
    {ratio:1,label:'1',color:'#788291'},
    {ratio:1.618,label:'1.618',color:'#a855f7'}
  ];
  function fibLevels(aPrice,bPrice){
    if(!finite(aPrice)||!finite(bPrice))return [];
    const span=aPrice-bPrice;
    return FIB_LEVELS.map(lv=>({ratio:lv.ratio,label:lv.label,color:lv.color,price:bPrice+span*lv.ratio}));
  }
  const PREFS_KEY='spike.chart.drawings.prefs.v1';
  const copy=value=>JSON.parse(JSON.stringify(value));
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  const pointOK=p=>p&&finite(p.time)&&p.time>0&&p.time<1e12&&finite(p.price)&&p.price>0&&p.price<1e15;
  function decode(raw){
    if(raw==null)return [];
    const data=JSON.parse(raw);
    if(data?.version!==1||!Array.isArray(data.items)||data.items.length>MAX)throw Error('invalid_drawings');
    const ids=new Set();
    for(const d of data.items){
      if(!d||typeof d.id!=='string'||d.id.length>80||ids.has(d.id)||!['measure','trend','channel','hray','hline','fib','long','short'].includes(d.type)||!Array.isArray(d.points)||d.points.length!==needPoints(d.type)||!d.points.every(pointOK)||(d.type==='channel'&&d.points[0].time===d.points[1].time))throw Error('invalid_drawing');
      if(d.type==='long'&&!(d.points[1].time>d.points[0].time&&d.points[1].price>d.points[0].price&&d.points[0].price>d.points[2].price))throw Error('invalid_drawing');
      if(d.type==='short'&&!(d.points[1].time>d.points[0].time&&d.points[2].price>d.points[0].price&&d.points[0].price>d.points[1].price))throw Error('invalid_drawing');
      ids.add(d.id);
    }
    return data.items.map(d=>({id:d.id,type:d.type,points:d.points.map(p=>({time:p.time,price:p.price}))}));
  }
  function lower(rows,time){let a=0,b=rows.length;while(a<b){const m=(a+b)>>>1;if(rows[m].time<time)a=m+1;else b=m;}return a;}
  class DataIndex {
    constructor(rows,step){
      this.step=step;this.rebuild(rows);
    }
    rebuild(rows){
      this.rows=rows;this.vol=[0];this.missing=[0];this.gaps=[0];this.times=[];this.volumes=[];this.states=[];
      rows.forEach((r,i)=>this.append(r,i));
    }
    append(r,i){
      const valid=finite(r.volume)&&r.volume>=0;this.times.push(r.time);this.volumes.push(r.volume);this.states.push([r.confirmed,r.live]);
      this.vol.push(this.vol[i]+(valid?r.volume:0));this.missing.push(this.missing[i]+Number(!valid));this.gaps.push(this.gaps[i]+Number(i>0&&r.time-this.rows[i-1].time!==this.step));
    }
    rebuildFrom(rows,start){
      this.rows=rows;this.vol.length=start+1;this.missing.length=start+1;this.gaps.length=start+1;
      this.times.length=start;this.volumes.length=start;this.states.length=start;
      for(let i=start;i<rows.length;i++)this.append(rows[i],i);
    }
    update(rows,changedRows){
      const oldLength=this.rows.length,nextLength=rows.length;
      if(nextLength<oldLength){this.rebuild(rows);return true;}
      const certified=Array.isArray(changedRows),indices=certified?changedRows:Array.from({length:Math.min(oldLength,nextLength)},(_,i)=>i);
      let start=Infinity,paintChanged=nextLength!==oldLength;
      for(const i of indices){
        if(i<0||i>=nextLength)continue;
        if(i>=oldLength){start=Math.min(start,oldLength);paintChanged=true;continue;}
        const row=rows[i],timeVolumeChanged=!Object.is(this.times[i],row.time)||!Object.is(this.volumes[i],row.volume),state=[row.confirmed,row.live];
        if(timeVolumeChanged){start=Math.min(start,i);paintChanged=true;}
        else if(!Object.is(this.states[i][0],state[0])||!Object.is(this.states[i][1],state[1]))paintChanged=true;
        this.states[i]=state;
      }
      if(nextLength>oldLength)start=Math.min(start,oldLength);
      this.rows=rows;
      if(Number.isFinite(start))this.rebuildFrom(rows,start);
      return paintChanged;
    }
    timeAt(i){const rows=this.rows,n=rows.length;if(!n||!finite(i))return null;
      if(i<=0)return rows[0].time+i*this.step;if(i>=n-1)return rows[n-1].time+(i-n+1)*this.step;
      const a=Math.floor(i);return rows[a].time+(rows[a+1].time-rows[a].time)*(i-a);
    }
    logical(time){const r=this.rows,n=r.length;if(!n||!finite(time))return null;
      if(time<=r[0].time)return (time-r[0].time)/this.step;
      if(time>=r[n-1].time)return n-1+(time-r[n-1].time)/this.step;
      const b=lower(r,time),a=b-1;return a+(time-r[a].time)/(r[b].time-r[a].time);
    }
    measure(a,b){
      const from=Math.min(a.time,b.time),to=Math.max(a.time,b.time),lo=lower(this.rows,from),end=lower(this.rows,to),hi=end+Number(this.rows[end]?.time===to),count=hi-lo;
      const complete=count>0&&this.rows[lo]?.time===from&&this.rows[hi-1]?.time===to&&this.gaps[hi]-this.gaps[lo+1]===0;
      return {delta:b.price-a.price,percent:a.price>0?(b.price-a.price)/a.price*100:null,seconds:to-from,bars:Math.max(0,count-1),count,
        volume:count&&this.missing[hi]===this.missing[lo]?this.vol[hi]-this.vol[lo]:null,complete,
        live:count>0&&this.rows.slice(hi-1,hi).some(r=>r.confirmed===false||r.live===true)};
    }
  }
  function channelPoints(p){
    if(p.length<3||Math.abs(p[1].x-p[0].x)<.01)return null;
    const offset=p[2].y-(p[0].y+(p[1].y-p[0].y)*(p[2].x-p[0].x)/(p[1].x-p[0].x));
    return [p[0],p[1],{x:p[1].x,y:p[1].y+offset},{x:p[0].x,y:p[0].y+offset}];
  }
  function distance(p,a,b){const dx=b.x-a.x,dy=b.y-a.y,t=clamp(((p.x-a.x)*dx+(p.y-a.y)*dy)/(dx*dx+dy*dy||1),0,1);return Math.hypot(p.x-a.x-t*dx,p.y-a.y-t*dy);}
  const amountFormatters=new Map();
  const fmtAmount=digits=>{
    let fmt=amountFormatters.get(digits);
    if(!fmt){fmt=new Intl.NumberFormat('en-US',{maximumFractionDigits:digits});amountFormatters.set(digits,fmt);}
    return fmt;
  };
  const amount=v=>{
    if(!finite(v))return '—';
    const abs=Math.abs(v);
    if(abs===0)return '0';
    if(abs>=100)return fmtAmount(2).format(v);
    if(abs>=1)return fmtAmount(4).format(v);
    const decimals=clamp(-Math.floor(Math.log10(abs))+2,2,10);
    return fmtAmount(decimals).format(Number(v.toFixed(decimals)));
  };
  const compactVolume=v=>{
    if(!finite(v))return '—';
    const abs=Math.abs(v);
    if(abs>=1e9)return (v/1e9).toFixed(abs>=1e11?0:2).replace(/\.0+$/,'')+'B';
    if(abs>=1e6)return (v/1e6).toFixed(abs>=1e8?0:2).replace(/\.0+$/,'')+'M';
    if(abs>=1e3)return (v/1e3).toFixed(1).replace(/\.0$/,'')+'K';
    return v.toLocaleString('en-US',{maximumFractionDigits:2});
  };
  function duration(seconds){const parts=[];for(const [unit,size] of [['天',86400],['小时',3600],['分钟',60],['秒',1]]){const n=Math.floor(seconds/size);if(n){parts.push(n+' '+unit);seconds-=n*size;}if(parts.length===2)break;}return parts.join(' ')||'0 分钟';}
  function measurementText(m,unit='张'){
    const pct=finite(m.percent)?(m.percent>0?'+':'')+m.percent.toFixed(2)+'%':'';
    const dlt=(m.delta>0?'+':'')+amount(m.delta);
    const head=pct?`${pct} (${dlt})`:dlt;
    const span=`${m.bars} 根 · ${duration(m.seconds)}`;
    const vol=`Vol ${compactVolume(m.volume)} ${unit}`;
    const lines=[head,span,vol];
    if(!m.complete)lines.push(`仅 ${m.count} 根 · 覆盖不完整`);
    else if(m.live)lines.push('最新 K 未收盘');
    return lines;
  }
  function positionMetrics(type,points){
    if(!Array.isArray(points)||points.length<3)return null;
    const entry=points[0]?.price,target=points[1]?.price,stop=points[2]?.price;
    if(!finite(entry)||!finite(target)||!finite(stop)||entry<=0)return null;
    const isShort=type==='short';
    const reward=Math.max(0,isShort?entry-target:target-entry);
    const risk=Math.max(0,isShort?stop-entry:entry-stop);
    const rewardPct=reward/entry*100,riskPct=risk/entry*100;
    const rr=risk>0?reward/risk:0;
    const targetText=`目标 ${amount(target)} · +${amount(reward)} (+${rewardPct.toFixed(2)}%)`;
    const stopText=`止损 ${amount(stop)} · -${amount(risk)} (-${riskPct.toFixed(2)}%)`;
    const rrText=`${amount(entry)} · 盈亏比 ${rr.toFixed(2)}`;
    return {entry,target,stop,reward,risk,rewardPct,riskPct,rr,targetText,stopText,rrText};
  }
  function posHandles(pts){
    if(!pts||pts.length<3||pts.some(p=>!p))return null;
    const x0=pts[0].x,x1=Math.max(pts[1].x,x0+24);
    return [
      {x:x0,y:pts[0].y},
      {x:x0,y:pts[1].y},
      {x:x0,y:pts[2].y},
      {x:x1,y:pts[0].y}
    ];
  }
  const toolOrder=['select','trend','hray','hline','channel','fib','long','short','measure'];
  const toolLabels={select:'光标选择',trend:'趋势线',hray:'水平射线',hline:'水平线',channel:'平行通道',fib:'斐波那契回撤',long:'多头预测',short:'空头预测',measure:'测量'};
  const FAVS_KEY='spike.chart.drawings.favs.v1';
  const DEFAULT_FAVS=['long','short','measure','trend'];
  const SHEET_CATEGORIES=[
    {id:'all',label:'全部'},
    {id:'favorites',label:'收藏'},
    {id:'measure',label:'预测和测量'},
    {id:'lines',label:'线条'},
    {id:'channels',label:'通道与斐波'}
  ];
  const SHEET_TOOLS=[
    {id:'long',label:'多头预测',cat:'measure',keys:'多头预测 做多 仓位 盈亏比 long'},
    {id:'short',label:'空头预测',cat:'measure',keys:'空头预测 做空 仓位 盈亏比 short'},
    {id:'measure',label:'价格与周期测量',cat:'measure',keys:'测量 尺子 价格 周期 涨跌 measure'},
    {id:'trend',label:'趋势线',cat:'lines',keys:'趋势线 斜线 线段 trend line'},
    {id:'hray',label:'水平射线',cat:'lines',keys:'水平射线 射线 hray ray'},
    {id:'hline',label:'水平线',cat:'lines',keys:'水平线 支撑 阻力 hline'},
    {id:'channel',label:'平行通道',cat:'channels',keys:'平行通道 通道 channel'},
    {id:'fib',label:'斐波那契回撤',cat:'channels',keys:'斐波那契 回撤 黄金分割 fib 1.618 0.618'},
    {id:'select',label:'十字光标',cat:'lines',keys:'十字光标 选择 光标 select cursor'}
  ];
  const icons={
    select:'M12 3v18M3 12h18',
    trend:'M4 19 20 5M4 16v3h3M17 5h3v3',
    hray:'M4 12h16M4 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 1 0 0-5zM16 9l4 3-4 3',
    hline:'M3 12h18M9.5 12a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0z',
    channel:'M3 15 18 4M6 20 21 9M5 17.5l14-11',
    fib:'M4 5.5h1.4M8.6 5.5H20M7 3.9a1.6 1.6 0 1 0 0 3.2 1.6 1.6 0 1 0 0-3.2M4 10h16M4 14.5h16M4 19h11.4M18.6 19H20M17 17.4a1.6 1.6 0 1 0 0 3.2 1.6 1.6 0 1 0 0-3.2',
    long:'M5 4h14v9H5zM5 13h14v6H5zM3.5 13h17M12 10.5V6.5M9.8 8.5 12 6.3l2.2 2.2',
    short:'M5 5h14v6H5zM5 11h14v9H5zM3.5 11h17M12 13.5v4M9.8 15.5 12 17.7l2.2-2.2',
    measure:'m3 16 13-13 5 5-13 13Z M8 11l3 3 M11 8l3 3 M14 5l3 3',
    magnet:'M6 5v7a6 6 0 0 0 12 0V5M6 5h3v7a3 3 0 0 0 6 0V5h3M6 8h3M15 8h3',
    stay:'m17 3 4 4-11 11-4 1 1-4L17 3ZM14 6l4 4M4 21h7',
    lock:'M7 11V8a5 5 0 0 1 10 0v3M5 11h14v9H5zM12 15v2',
    hide:'M2 12s3.8-6.5 10-6.5S22 12 22 12s-3.8 6.5-10 6.5S2 12 2 12ZM12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z',
    undo:'M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11',
    trash:'M4 7h16M10 4h4M6 7l1 13h10l1-13M10 11v6M14 11v6',
    star:'M12 2.6l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.4 6.2 20.5l1.1-6.5-4.7-4.6 6.5-.9L12 2.6Z'
  };
  const railBtn=(attrs,icon,label,tip=label,extra='',inner='')=>`<button type="button" ${attrs} aria-label="${label}" data-cd-tip="${tip}"${extra}><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[icon]}"/></svg>${inner}</button>`;
  function railHTML(){
    return `<aside class="cd-rail" aria-label="TradingView 绘图工具栏"><div class="cd-rail-group">${railBtn('data-cd-tool="select" aria-pressed="true"','select','十字光标')}${railBtn('data-cd-tool="trend" aria-pressed="false"','trend','趋势线')}${railBtn('data-cd-tool="hray" aria-pressed="false"','hray','水平射线')}${railBtn('data-cd-tool="hline" aria-pressed="false"','hline','水平线')}${railBtn('data-cd-tool="channel" aria-pressed="false"','channel','平行通道')}${railBtn('data-cd-tool="fib" aria-pressed="false"','fib','斐波那契回撤')}${railBtn('data-cd-tool="long" aria-pressed="false"','long','多头预测','多头预测（1:3）')}${railBtn('data-cd-tool="short" aria-pressed="false"','short','空头预测','空头预测（1:3）')}${railBtn('data-cd-tool="measure" aria-pressed="false"','measure','价格与周期测量','测量（Shift+拖拽）')}</div><span class="cd-rail-sep" aria-hidden="true"></span><div class="cd-rail-group">${railBtn('data-cd-toggle="magnet" aria-pressed="false"','magnet','弱磁铁吸附 (OHLC)')}${railBtn('data-cd-toggle="stay" aria-pressed="false"','stay','保持连续绘图')}${railBtn('data-cd-toggle="lock" aria-pressed="false"','lock','锁定全部绘图')}${railBtn('data-cd-toggle="hide" aria-pressed="false"','hide','隐藏全部绘图')}</div><span class="cd-rail-sep" aria-hidden="true"></span><div class="cd-rail-group cd-rail-bottom">${railBtn('data-cd-action="undo" disabled','undo','撤销绘图操作','撤销')}<div class="cd-trash-wrap">${railBtn('data-cd-action="trash-menu" aria-haspopup="menu" aria-expanded="false" disabled','trash','删除或清空绘图','删除 / 清空')}<div class="cd-trash-menu" role="menu" hidden><button type="button" role="menuitem" data-cd-action="delete" disabled>删除所选绘图</button><button type="button" role="menuitem" data-cd-action="clear" disabled>清空当前币种绘图</button></div></div></div></aside>`;
  }
  function mobileSheetCardHTML(tool,favs,activeMode){
    const fav=favs.includes(tool.id);
    const active=activeMode===tool.id;
    return `<div class="cd-sheet-card${active?' is-active':''}" data-cd-card="${tool.id}">
      <button type="button" class="cd-sheet-tool" data-cd-tool="${tool.id}" aria-pressed="${active}">
        <span class="cd-sheet-icon is-${tool.id}" aria-hidden="true"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[tool.id]}"/></svg></span>
        <span class="cd-sheet-name">${tool.label}</span>
      </button>
      <button type="button" class="cd-sheet-fav${fav?' is-fav':''}" data-cd-fav="${tool.id}" aria-pressed="${fav}" aria-label="${fav?'取消收藏':'收藏'}${tool.label}">
        <svg viewBox="0 0 24 24" width="14" height="14" fill="${fav?'currentColor':'none'}" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true"><path d="${icons.star}"/></svg>
      </button>
    </div>`;
  }
  function filterSheetTools({category='all',query='',favs=DEFAULT_FAVS}={}){
    const q=String(query||'').trim().toLowerCase();
    return SHEET_TOOLS.filter(t=>{
      if(q)return t.label.toLowerCase().includes(q)||t.keys.toLowerCase().includes(q)||t.id.includes(q);
      if(category==='favorites')return favs.includes(t.id);
      if(category==='all')return true;
      return t.cat===category;
    });
  }
  function mobileSheetHTML({category='all',query='',favs=DEFAULT_FAVS,mode='select',prefs={}}={}){
    const tools=filterSheetTools({category,query,favs});
    const grid=tools.length
      ? tools.map(t=>mobileSheetCardHTML(t,favs,mode)).join('')
      : `<div class="cd-sheet-empty">${query?'没有找到匹配的绘图工具':'还没有收藏绘图工具，点击右上角星标可添加'}</div>`;
    const cats=SHEET_CATEGORIES.map(c=>`<button type="button" class="cd-sheet-cat" data-cd-sheet-cat="${c.id}" aria-pressed="${!query&&category===c.id}">${c.label}</button>`).join('');
    const ctrl=(id,icon,label)=>`<button type="button" class="cd-sheet-ctrl" data-cd-toggle="${id}" aria-pressed="${!!prefs[id]}"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[icon]}"/></svg><span>${label}</span></button>`;
    return `<div class="cd-sheet-handle-wrap" data-cd-sheet-drag><span class="cd-sheet-handle" aria-hidden="true"></span></div>
      <header class="cd-sheet-header" data-cd-sheet-drag><h3>绘图</h3><button type="button" class="cd-sheet-close" data-cd-sheet-action="close" aria-label="关闭绘图面板"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></header>
      <div class="cd-sheet-search"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16.2 16.2 4.3 4.3"/></svg><input type="search" value="${String(query||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}" placeholder="搜索" aria-label="搜索绘图工具" autocomplete="off" data-cd-sheet-search><button type="button" class="cd-sheet-search-clear" data-cd-sheet-action="clear-search" aria-label="清空搜索"${query?'':' hidden'}>×</button></div>
      <nav class="cd-sheet-cats" role="tablist" aria-label="绘图工具分类">${cats}</nav>
      <div class="cd-sheet-grid" data-cd-sheet-grid>${grid}</div>
      <div class="cd-sheet-controls" aria-label="绘图控制">${ctrl('magnet','magnet','弱磁铁吸附')}${ctrl('stay','stay','连续绘图')}${ctrl('lock','lock','锁定绘图')}${ctrl('hide','hide','隐藏绘图')}<button type="button" class="cd-sheet-ctrl is-danger" data-cd-action="clear"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons.trash}"/></svg><span>清空绘图</span></button></div>`;
  }
  function toolsHTML(){return '';}
  class Primitive {
    constructor(owner){this.owner=owner;this.view={zOrder:()=> 'top',renderer:()=>({draw:target=>target.useMediaCoordinateSpace(scope=>owner.paint(scope))})};}
    attached({requestUpdate}){this.requestUpdate=requestUpdate;}
    detached(){this.requestUpdate=null;}
    paneViews(){return [this.view];}updateAllViews(){}
  }
  function create({root,onTool=()=>{},onSymbol=null}){
    let instance=null,index=new DataIndex([],900),symbol='',volumeUnit='张',mode='select',posTool='long',posOpen=false,items=[],selected=null,draft=null,preview=null,gesture=null,backup=null,undo=[],warning='',blocked=false,suppressUntil=0,dead=false,trashOpen=false,snapPoint=null,tempMagnet=false,lastCanvasCursor='';
    const readPrefs=()=>{try{const raw=JSON.parse(window.localStorage.getItem(PREFS_KEY)||'{}');return {magnet:!!raw.magnet,stay:!!raw.stay,lock:!!raw.lock,hide:!!raw.hide};}catch{return {magnet:false,stay:false,lock:false,hide:false};}};
    const savePrefs=()=>{try{window.localStorage.setItem(PREFS_KEY,JSON.stringify(prefs));}catch{}};
    let prefs=readPrefs();
    const readFavs=()=>{try{const raw=JSON.parse(window.localStorage.getItem(FAVS_KEY)||'null');if(Array.isArray(raw))return raw.filter(id=>Object.hasOwn(labels,id));}catch{}return [...DEFAULT_FAVS];};
    const saveFavs=()=>{try{window.localStorage.setItem(FAVS_KEY,JSON.stringify(favs));}catch{}};
    let favs=readFavs(),sheetOpen=false,sheetCat='all',sheetQuery='',sheetBackdrop=null,sheetEl=null,sheetDrag=null;
    function ensureMobileSheet(){
      if(sheetEl||typeof document?.createElement!=='function')return;
      sheetBackdrop=document.createElement('div');
      sheetBackdrop.className='cd-mobile-backdrop';
      sheetBackdrop.hidden=true;
      sheetBackdrop.addEventListener('click',()=>setMobileSheet(false));
      sheetEl=document.createElement('section');
      sheetEl.className='cd-mobile-sheet';
      sheetEl.setAttribute('role','dialog');
      sheetEl.setAttribute('aria-modal','true');
      sheetEl.setAttribute('aria-label','绘图工具');
      sheetEl.hidden=true;
      sheetEl.addEventListener('input',e=>{
        const inp=e.target?.closest?.('[data-cd-sheet-search]');
        if(!inp)return;
        sheetQuery=inp.value||'';
        updateMobileSheetGrid();
      });
      sheetEl.addEventListener('pointerdown',e=>{
        if(!e.target?.closest?.('[data-cd-sheet-drag]')||e.target?.closest?.('button'))return;
        sheetDrag={id:e.pointerId,y0:e.clientY,dy:0};
        sheetEl.classList.add('is-dragging');
      });
      sheetEl.addEventListener('pointermove',e=>{
        if(!sheetDrag||e.pointerId!==sheetDrag.id)return;
        const dy=Math.max(0,e.clientY-sheetDrag.y0);
        sheetDrag.dy=dy;
        sheetEl.style.transform=dy?`translateY(${dy}px)`:'';
      });
      const endSheetDrag=e=>{
        if(!sheetDrag||(e.pointerId!=null&&e.pointerId!==sheetDrag.id))return;
        const shouldClose=sheetDrag.dy>64;
        sheetDrag=null;
        sheetEl.classList.remove('is-dragging');
        sheetEl.style.transform='';
        if(shouldClose)setMobileSheet(false);
      };
      sheetEl.addEventListener('pointerup',endSheetDrag);
      sheetEl.addEventListener('pointercancel',endSheetDrag);
      root.append(sheetBackdrop,sheetEl);
    }
    function updateMobileSheetGrid(){
      if(!sheetEl)return;
      const grid=sheetEl.querySelector?.('[data-cd-sheet-grid]');
      if(!grid)return;
      const tools=filterSheetTools({category:sheetCat,query:sheetQuery,favs});
      grid.innerHTML=tools.length
        ? tools.map(t=>mobileSheetCardHTML(t,favs,mode)).join('')
        : `<div class="cd-sheet-empty">${sheetQuery?'没有找到匹配的绘图工具':'还没有收藏绘图工具，点击右上角星标可添加'}</div>`;
      const clearBtn=sheetEl.querySelector?.('[data-cd-sheet-action="clear-search"]');
      if(clearBtn)clearBtn.hidden=!sheetQuery;
      sheetEl.querySelectorAll?.('[data-cd-sheet-cat]').forEach(b=>b.setAttribute('aria-pressed',String(!sheetQuery&&b.dataset.cdSheetCat===sheetCat)));
      syncRail();
    }
    function renderMobileSheet(){
      if(!sheetEl)return;
      sheetEl.innerHTML=mobileSheetHTML({category:sheetCat,query:sheetQuery,favs,mode,prefs});
      syncRail();
    }
    function setMobileSheet(open){
      const next=Boolean(open);
      if(next)ensureMobileSheet();
      sheetOpen=next;
      if(sheetBackdrop)sheetBackdrop.hidden=!next;
      if(sheetEl){
        if(next)renderMobileSheet();
        sheetEl.hidden=!next;
        sheetEl.classList.toggle('is-open',next);
      }
      root.classList?.toggle?.('is-cd-sheet-open',next);
      syncRail();
    }
    function toggleFav(id){
      if(!Object.hasOwn(labels,id))return;
      const idx=favs.indexOf(id);
      if(idx>=0)favs.splice(idx,1);
      else favs.push(id);
      saveFavs();
      updateMobileSheetGrid();
    }
    function snappedPrice(rawPrice,p,barIndex){
      const magnetOn=prefs.magnet||tempMagnet;
      if(!magnetOn||!instance||!Number.isFinite(rawPrice)||barIndex<0||barIndex>=index.rows.length){snapPoint=null;return rawPrice;}
      const row=index.rows[barIndex];if(!row){snapPoint=null;return rawPrice;}
      let best=rawPrice,minDist=28,matched=false;
      for(const v of [row.open,row.high,row.low,row.close]){
        if(!Number.isFinite(v))continue;
        const y=instance.series.priceToCoordinate(v);
        if(Number.isFinite(y)){const dist=Math.abs(y-p.y);if(dist<minDist){minDist=dist;best=v;matched=true;}}
      }
      snapPoint=matched?{time:row.time,price:best}:null;
      return best;
    }
    const memory=new Map();let primitive=null,lockedOptions=null,published='';
    const hasAlertApi=typeof window!=='undefined'&&typeof window.fetch==='function';
    const PA_SEEN_KEY='spike.price_alerts.seen_ms.v1';
    let alertItems=[],hoverAlertPrice=null,hoverChartTime=null,hoverAxisBtn=false,hoverOnScale=false,crosshairPinned=false,draggingAlert=null,alertBoxes=new Map(),seenTriggered=null,alertPollTimer=null,axisBtn=null,toastEl=null,paTab='alerts',paSearchOpen=false,paQuery='',paSort='newest',paMenuOpen=false,paCreateOpen=false,paEditId=null,paHostEl=null,lastAlertSig='',lastCrosshairUpdate='',moveRaf=0,pendingHoverEvent=null,lastBtnState={hidden:true,top:'',right:'',tip:''};
    const scheduleLater=(fn,ms)=>typeof setTimeout==='function'?setTimeout(fn,ms):0;
    const cancelLater=id=>{if(id&&typeof clearTimeout==='function')clearTimeout(id);};
    function escHTML(x){return String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
    function playAlertBeep(){
      try{
        const Ctx=window.AudioContext||window.webkitAudioContext;if(!Ctx)return;
        const ctx=new Ctx(),now=ctx.currentTime;
        for(const [freq,offset] of [[880,0],[1174.66,0.14]]){
          const osc=ctx.createOscillator(),gain=ctx.createGain();
          osc.type='sine';osc.frequency.setValueAtTime(freq,now+offset);
          gain.gain.setValueAtTime(0.0001,now+offset);
          gain.gain.exponentialRampToValueAtTime(0.14,now+offset+0.02);
          gain.gain.exponentialRampToValueAtTime(0.0001,now+offset+0.12);
          osc.connect(gain);gain.connect(ctx.destination);
          osc.start(now+offset);osc.stop(now+offset+0.13);
        }
      }catch{}
    }
    function showAlertToast(text){
      if(!hasAlertApi)return;
      if(!toastEl&&typeof document?.createElement==='function'){
        toastEl=document.createElement('div');toastEl.className='pa-toast';toastEl.hidden=true;
        root.append(toastEl);
      }
      if(!toastEl)return;
      toastEl.textContent=text;toastEl.hidden=false;
      try{clearTimeout(toastEl._timer);toastEl._timer=setTimeout(()=>{if(toastEl)toastEl.hidden=true;},4500);}catch{}
    }
    function syncAxisCrosshair(active){
      if(!instance?.chart||!instance?.series)return;
      if(active&&finite(hoverAlertPrice)&&hoverAlertPrice>0){
        const t=hoverChartTime??index.rows.at(-1)?.time;
        if(finite(t)&&typeof instance.chart.setCrosshairPosition==='function'){
          try{instance.chart.setCrosshairPosition(hoverAlertPrice,t,instance.series);crosshairPinned=true;}catch{crosshairPinned=false;}
        }else crosshairPinned=false;
        if(!crosshairPinned||typeof instance.chart.setCrosshairPosition!=='function'){
          const key=`1|${hoverAlertPrice}`;
          if(lastCrosshairUpdate!==key){lastCrosshairUpdate=key;primitive?.requestUpdate?.();}
        }else if(lastCrosshairUpdate!==''){lastCrosshairUpdate='';primitive?.requestUpdate?.();}
      }else{
        if(crosshairPinned){
          crosshairPinned=false;
          try{instance.chart.clearCrosshairPosition?.();}catch{}
        }
        if(lastCrosshairUpdate!==''){lastCrosshairUpdate='';primitive?.requestUpdate?.();}
      }
    }
    function hideAxisBtn(){
      hoverAxisBtn=false;hoverOnScale=false;pendingHoverEvent=null;
      if(moveRaf&&typeof cancelAnimationFrame==='function'){cancelAnimationFrame(moveRaf);moveRaf=0;}
      if(axisBtn&&!lastBtnState.hidden){axisBtn.hidden=true;lastBtnState.hidden=true;}
      else if(axisBtn)axisBtn.hidden=true;
      syncAxisCrosshair(false);
    }
    function ensureAxisBtn(){
      if(!hasAlertApi||!instance?.canvas||typeof document?.createElement!=='function')return null;
      if(!axisBtn){
        axisBtn=document.createElement('button');
        axisBtn.type='button';axisBtn.className='pa-axis-btn';axisBtn.hidden=true;
        axisBtn.setAttribute('aria-label','在此价位添加自定义警报');
        axisBtn.innerHTML='<span class="pa-axis-plus" aria-hidden="true">+</span><span class="pa-axis-tip" role="tooltip"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2M5 3 2 6m20 0-3-3"/></svg><span data-pa-tip>添加警报</span><kbd>⌥A</kbd></span>';
        axisBtn.addEventListener('pointerdown',e=>{e.stopPropagation();});
        axisBtn.addEventListener('pointerenter',()=>{hoverAxisBtn=true;syncAxisCrosshair(true);});
        axisBtn.addEventListener('mouseenter',()=>{hoverAxisBtn=true;syncAxisCrosshair(true);});
        const onBtnLeave=e=>{
          hoverAxisBtn=false;
          if(!instance?.canvas?.contains?.(e?.relatedTarget))hideAxisBtn();
          else syncAxisCrosshair(false);
        };
        axisBtn.addEventListener('pointerleave',onBtnLeave);
        axisBtn.addEventListener('mouseleave',onBtnLeave);
        axisBtn.addEventListener('click',e=>{
          e.preventDefault();e.stopPropagation();
          if(symbol&&finite(hoverAlertPrice)&&hoverAlertPrice>0)createPriceAlert(symbol,hoverAlertPrice);
        });
      }
      if(axisBtn.parentElement!==instance.canvas)instance.canvas.append(axisBtn);
      return axisBtn;
    }
    const paCoinBase=s=>String(s||'').replace(/-USDT-SWAP$/,'');
    const paCoinFull=s=>{const b=paCoinBase(s);return b?b+'USDT.P':'BTCUSDT.P';};
    const paPalette=['#3b82f6','#6366f1','#0ea5e9','#10b981','#f59e0b','#8b5cf6'];
    const paCoinTone=coin=>{let h=0;for(const ch of coin)h=(h*31+ch.charCodeAt(0))>>>0;return paPalette[h%paPalette.length];};
    const paClock=ms=>{if(!finite(ms))return '';try{return new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(ms));}catch{return '';}};
    const readSeenAlertMs=()=>{try{return Math.max(0,Number(window.localStorage?.getItem?.(PA_SEEN_KEY)||0)||0);}catch{return 0;}};
    const writeSeenAlertMs=ms=>{try{window.localStorage?.setItem?.(PA_SEEN_KEY,String(ms));}catch{}};
    const unreadLogCount=()=>{const seen=readSeenAlertMs();return alertItems.filter(a=>a.status==='triggered'&&Number(a.triggered_ms||a.created_ms||0)>seen).length;};
    const markLogsSeen=()=>{const maxTs=alertItems.filter(a=>a.status==='triggered').reduce((m,a)=>Math.max(m,Number(a.triggered_ms||a.created_ms||0)),0);if(maxTs>readSeenAlertMs())writeSeenAlertMs(maxTs);};
    function syncAlertBadges(){
      if(typeof root?.querySelectorAll!=='function')return;
      const n=unreadLogCount(),txt=n>99?'99+':String(n);
      root.querySelectorAll('[data-pa-rail-badge],[data-pa-tab-badge]').forEach(el=>{
        el.textContent=txt;el.hidden=n<=0;
      });
    }
    function selectAlertSymbol(sym){
      if(!sym)return;
      if(typeof onSymbol==='function'){onSymbol(sym);return;}
      if(typeof window.location==='object'){
        const params=new URLSearchParams(window.location.hash.replace(/^#signals\??/,''));
        params.set('pane','reclaim');params.set('symbol',sym);
        window.location.hash='#signals?'+params.toString();
      }
    }
    async function bulkAlertAction(kind){
      if(!hasAlertApi)return;
      paMenuOpen=false;
      const trig=alertItems.filter(a=>a.status==='triggered');
      if(kind==='restart-triggered'){
        await Promise.allSettled(trig.map(a=>window.fetch('/api/price-alerts/'+encodeURIComponent(a.id),{method:'PATCH',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({target_price:a.target_price,note:a.note||''})})));
        if(trig.length)showAlertToast(`⏰ 已重启 ${trig.length} 条已触发警报`);
      }else if(kind==='clear-triggered'){
        await Promise.allSettled(trig.map(a=>window.fetch('/api/price-alerts/'+encodeURIComponent(a.id),{method:'DELETE',credentials:'same-origin'})));
        if(trig.length)showAlertToast(`已清理 ${trig.length} 条已触发记录`);
      }else if(kind==='clear-all'){
        const all=[...alertItems];
        await Promise.allSettled(all.map(a=>window.fetch('/api/price-alerts/'+encodeURIComponent(a.id),{method:'DELETE',credentials:'same-origin'})));
        if(all.length)showAlertToast('已清空全部自定义价格警报');
      }
      await syncPriceAlerts();
    }
    function ensureAlertPanel(host){
      if(paHostEl===host||!host)return;
      paHostEl=host;
      host.className='rp-tv-view rp-tv-view-alerts pa-panel';
      const svgIcon=(d,sz=15)=>`<svg width="${sz}" height="${sz}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
      host.innerHTML=`
        <header class="pa-head">
          <div class="pa-seg" role="tablist" aria-label="价格警报视图">
            <button type="button" role="tab" data-pa-tab="alerts" aria-selected="true">警报</button>
            <button type="button" role="tab" data-pa-tab="logs" aria-selected="false">日志<span class="pa-tab-badge" data-pa-tab-badge hidden></span></button>
          </div>
          <div class="pa-toolbar">
            <button type="button" class="pa-icon-btn pa-add-icon" data-pa-action="toggle-create" aria-expanded="false" aria-label="创建价格警报" title="为当前币种创建价格警报">${svgIcon('M12 5v14M5 12h14',16)}</button>
            <div class="pa-toolbar-right">
              <button type="button" class="pa-icon-btn" data-pa-action="toggle-search" aria-pressed="false" aria-label="搜索警报" title="搜索警报">${svgIcon('M21 21l-4.35-4.35M10.5 17a6.5 6.5 0 1 1 0-13 6.5 6.5 0 0 1 0 13Z')}</button>
              <button type="button" class="pa-icon-btn" data-pa-action="cycle-sort" aria-label="切换排序" title="排序：最新动态">${svgIcon('M7 20V4m-4 4 4-4 4 4M17 4v16m-4-4 4 4 4-4')}</button>
              <div class="pa-menu-wrap">
                <button type="button" class="pa-icon-btn" data-pa-action="toggle-menu" aria-haspopup="menu" aria-expanded="false" aria-label="更多操作" title="更多操作"><svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg></button>
                <div class="pa-more-menu" role="menu" data-pa-menu hidden>
                  <button type="button" role="menuitem" data-pa-bulk="restart-triggered">重新启用全部已触发</button>
                  <button type="button" role="menuitem" data-pa-bulk="clear-triggered">清除已触发记录</button>
                  <button type="button" role="menuitem" data-pa-bulk="clear-all" class="is-danger">清空全部警报</button>
                </div>
              </div>
            </div>
          </div>
          <div class="pa-search-row" data-pa-search-row hidden>
            <input type="search" data-pa-search placeholder="搜索币种或备注…" maxlength="60" autocomplete="off" aria-label="搜索价格警报">
            <button type="button" class="pa-search-clear" data-pa-action="clear-search" aria-label="清空搜索" hidden>×</button>
          </div>
          <form class="pa-create-box" data-pa-create-form hidden>
            <div class="pa-create-top"><strong data-pa-create-sym>BTCUSDT.P</strong><small data-pa-create-ref></small></div>
            <div class="pa-create-fields">
              <select data-pa-form-dir aria-label="触发条件"><option value="auto">自动方向</option><option value="above">上穿 ≥</option><option value="below">下穿 ≤</option></select>
              <input type="number" step="any" min="0" data-pa-form-price placeholder="目标价格" aria-label="目标价格" required>
            </div>
            <div class="pa-create-foot">
              <input type="text" maxlength="60" data-pa-form-note placeholder="备注（可选）" aria-label="警报备注">
              <button type="button" class="pa-btn-ghost" data-pa-action="cancel-create">取消</button>
              <button type="submit" class="pa-btn-primary">创建</button>
            </div>
          </form>
        </header>
        <div class="pa-scroll" data-pa-scroll></div>`;
      host.addEventListener('click',e=>{
        const tabBtn=e.target.closest?.('[data-pa-tab]');
        if(tabBtn){
          paTab=tabBtn.dataset.paTab==='logs'?'logs':'alerts';paMenuOpen=false;paEditId=null;
          if(paTab==='logs')markLogsSeen();
          renderAlertLedger(false);return;
        }
        const actEl=e.target.closest?.('[data-pa-action]');
        if(actEl){
          const act=actEl.dataset.paAction;
          if(act==='toggle-create'){
            paCreateOpen=!paCreateOpen;paMenuOpen=false;
            if(paCreateOpen){
              const priceIn=host.querySelector('[data-pa-form-price]'),ref=instance?.rows?.at(-1)?.close;
              if(priceIn&&finite(ref)&&ref>0)priceIn.value=String(Number(ref.toPrecision(8)));
              const dirSel=host.querySelector('[data-pa-form-dir]');if(dirSel)dirSel.value='auto';
            }
            renderAlertLedger(false);
            if(paCreateOpen)host.querySelector('[data-pa-form-price]')?.focus?.();
            return;
          }
          if(act==='cancel-create'){paCreateOpen=false;renderAlertLedger(false);return;}
          if(act==='toggle-search'){
            paSearchOpen=!paSearchOpen;paMenuOpen=false;
            if(!paSearchOpen)paQuery='';
            renderAlertLedger(false);
            if(paSearchOpen)host.querySelector('[data-pa-search]')?.focus?.();
            return;
          }
          if(act==='clear-search'){paQuery='';const si=host.querySelector('[data-pa-search]');if(si){si.value='';si.focus?.();}renderAlertLedger(false);return;}
          if(act==='cycle-sort'){paSort=paSort==='newest'?'symbol':paSort==='symbol'?'triggered':'newest';paMenuOpen=false;renderAlertLedger(false);return;}
          if(act==='toggle-menu'){paMenuOpen=!paMenuOpen;renderAlertLedger(false);return;}
          if(act==='cancel-edit'){paEditId=null;renderAlertLedger(false);return;}
          if(act==='save-edit'){
            const row=e.target.closest?.('[data-pa-id]'),id=Number(row?.dataset?.paId),input=row?.querySelector?.('[data-pa-edit-price]'),val=Number(input?.value);
            if(id&&finite(val)&&val>0){const item=alertItems.find(x=>x.id===id);paEditId=null;updatePriceAlert(id,val,null,item?.note);}
            return;
          }
        }
        const bulk=e.target.closest?.('[data-pa-bulk]');
        if(bulk){bulkAlertAction(bulk.dataset.paBulk);return;}
        const restartBtn=e.target.closest?.('[data-pa-restart]');
        if(restartBtn){
          e.preventDefault();
          const id=Number(restartBtn.dataset.paRestart),item=alertItems.find(x=>x.id===id);
          if(item)updatePriceAlert(id,item.target_price,null,item.note);
          return;
        }
        const editBtn=e.target.closest?.('[data-pa-edit]');
        if(editBtn){
          e.preventDefault();
          const id=Number(editBtn.dataset.paEdit);
          paEditId=paEditId===id?null:id;
          renderAlertLedger(false);
          if(paEditId){const inp=host.querySelector(`[data-pa-id="${id}"] [data-pa-edit-price]`);inp?.focus?.();inp?.select?.();}
          return;
        }
        const delBtn=e.target.closest?.('[data-pa-del]');
        if(delBtn){e.preventDefault();deletePriceAlert(Number(delBtn.dataset.paDel));return;}
        const pickBtn=e.target.closest?.('[data-pa-sym]');
        if(pickBtn){e.preventDefault();selectAlertSymbol(pickBtn.dataset.paSym);}
      });
      host.addEventListener('input',e=>{
        if(e.target?.matches?.('[data-pa-search]')){paQuery=e.target.value||'';renderAlertRows(host);}
      });
      host.addEventListener('submit',e=>{
        if(e.target?.matches?.('[data-pa-create-form]')){
          e.preventDefault();
          const pVal=Number(host.querySelector('[data-pa-form-price]')?.value);
          const dVal=host.querySelector('[data-pa-form-dir]')?.value||'auto';
          const nVal=host.querySelector('[data-pa-form-note]')?.value||'';
          if(finite(pVal)&&pVal>0){
            paCreateOpen=false;
            const noteEl=host.querySelector('[data-pa-form-note]');if(noteEl)noteEl.value='';
            createPriceAlert(symbol||'BTC-USDT-SWAP',pVal,dVal==='auto'?null:dVal,nVal);
            renderAlertLedger(false);
          }
        }
      });
      host.addEventListener('keydown',e=>{
        if(e.key==='Enter'&&e.target?.matches?.('[data-pa-edit-price]')){
          e.preventDefault();
          e.target.closest?.('[data-pa-id]')?.querySelector?.('[data-pa-action="save-edit"]')?.click?.();
        }else if(e.key==='Escape'){
          if(paEditId!==null){paEditId=null;renderAlertLedger(false);}
          else if(paCreateOpen){paCreateOpen=false;renderAlertLedger(false);}
          else if(paMenuOpen){paMenuOpen=false;renderAlertLedger(false);}
        }
      });
    }
    function renderAlertRows(host){
      const scroll=host?.querySelector?.('[data-pa-scroll]');
      if(!scroll)return;
      const q=paQuery.trim().toLowerCase();
      let rows=paTab==='logs'?alertItems.filter(a=>a.status==='triggered'):[...alertItems];
      if(q)rows=rows.filter(a=>paCoinFull(a.symbol).toLowerCase().includes(q)||paCoinBase(a.symbol).toLowerCase().includes(q)||String(a.note||'').toLowerCase().includes(q));
      if(paTab==='logs'||paSort==='triggered'){
        rows.sort((a,b)=>(Number(b.triggered_ms||0)-Number(a.triggered_ms||0))||(Number(b.created_ms||0)-Number(a.created_ms||0)));
      }else if(paSort==='symbol'){
        rows.sort((a,b)=>paCoinBase(a.symbol).localeCompare(paCoinBase(b.symbol))||(Number(b.created_ms||0)-Number(a.created_ms||0)));
      }else{
        rows.sort((a,b)=>Math.max(Number(b.triggered_ms||0),Number(b.created_ms||0))-Math.max(Number(a.triggered_ms||0),Number(a.created_ms||0)));
      }
      if(!rows.length){
        const emptyMsg=q?'未找到匹配的价格警报':paTab==='logs'?'暂无触发日志':'暂无价格警报 · 点击 + 或移至 K 线右轴点 + 添加';
        scroll.innerHTML=`<div class="pa-empty"><p>${escHTML(emptyMsg)}</p></div>`;
        return;
      }
      scroll.innerHTML=rows.map(a=>{
        const coin=paCoinBase(a.symbol),full=paCoinFull(a.symbol),isTrig=a.status==='triggered';
        const dirWord=a.direction==='below'?'下穿':'上穿',priceStr=amount(a.target_price);
        const trigStr=finite(a.triggered_price)?amount(a.triggered_price):priceStr;
        const ts=paClock(isTrig?a.triggered_ms:a.created_ms);
        const tone=paCoinTone(coin),monogram=coin.slice(0,2);
        const statusHTML=paTab==='logs'
          ?`<span class="pa-status is-triggered">触发价 ${escHTML(trigStr)}</span>`
          :isTrig
            ?`<span class="pa-status is-triggered">停止 — 已触发</span>`
            :`<span class="pa-status is-active"><i class="pa-dot" aria-hidden="true"></i>监控中</span>`;
        const editRowHTML=paEditId===a.id
          ?`<div class="pa-row-edit"><input type="number" step="any" min="0" data-pa-edit-price value="${escHTML(String(a.target_price))}" aria-label="修改 ${escHTML(coin)} 警报价"><button type="button" class="pa-btn-primary" data-pa-action="save-edit">保存</button><button type="button" class="pa-btn-ghost" data-pa-action="cancel-edit">取消</button></div>`
          :'';
        const noteHTML=a.note?`<small class="pa-row-note">${escHTML(a.note)}</small>`:'';
        return `<article class="pa-row" data-status="${escHTML(a.status)}" data-pa-id="${escHTML(a.id)}">
          <div class="pa-row-main">
            <button type="button" class="pa-row-pick" data-pa-sym="${escHTML(a.symbol)}" title="切换到 ${escHTML(full)} K 线">
              <div class="pa-row-title"><span>${escHTML(full)} ${escHTML(dirWord)} ${escHTML(priceStr)}</span>${noteHTML}</div>
              <div class="pa-row-sub"><span class="pa-avatar" style="background:${tone}" aria-hidden="true">${escHTML(monogram)}</span><span>${escHTML(full)}</span><span aria-hidden="true">·</span>${statusHTML}${ts?`<span aria-hidden="true">·</span><time>${escHTML(ts)}</time>`:''}</div>
            </button>
            <div class="pa-row-actions">
              ${isTrig?`<button type="button" class="pa-row-btn" data-pa-restart="${escHTML(a.id)}" aria-label="重新启用 ${escHTML(coin)} 警报" title="重新启用监控"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6"/></svg></button>`
                :`<button type="button" class="pa-row-btn" data-pa-edit="${escHTML(a.id)}" aria-label="修改 ${escHTML(coin)} 警报价格" title="修改目标价"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9M16.5 3.5a2.1 2.1 0 1 1 3 3L7 19l-4 1 1-4Z"/></svg></button>`}
              <button type="button" class="pa-row-btn is-del" data-pa-del="${escHTML(a.id)}" aria-label="删除 ${escHTML(coin)} 警报" title="删除">×</button>
            </div>
          </div>${editRowHTML}
        </article>`;
      }).join('');
    }
    function renderAlertLedger(viewActivated=false){
      syncAlertBadges();
      if(!hasAlertApi||typeof root?.querySelector!=='function')return;
      const host=root.querySelector('[data-rp-view="price-alerts"]');
      if(!host)return;
      ensureAlertPanel(host);
      if(viewActivated&&paTab==='logs')markLogsSeen();
      syncAlertBadges();
      host.querySelectorAll('[data-pa-tab]').forEach(b=>b.setAttribute('aria-selected',String(b.dataset.paTab===paTab)));
      const searchBtn=host.querySelector('[data-pa-action="toggle-search"]');
      if(searchBtn)searchBtn.setAttribute('aria-pressed',String(paSearchOpen));
      const searchRow=host.querySelector('[data-pa-search-row]');
      if(searchRow)searchRow.hidden=!paSearchOpen;
      const clearBtn=host.querySelector('[data-pa-action="clear-search"]');
      if(clearBtn)clearBtn.hidden=!paQuery;
      const sortBtn=host.querySelector('[data-pa-action="cycle-sort"]');
      if(sortBtn){
        const sortLabel={newest:'排序：最新动态',symbol:'排序：合约名称',triggered:'排序：最近触发'}[paSort];
        sortBtn.title=sortLabel;sortBtn.setAttribute('aria-label',sortLabel);
        sortBtn.setAttribute('aria-pressed',String(paSort!=='newest'));
      }
      const addBtn=host.querySelector('[data-pa-action="toggle-create"]');
      if(addBtn){addBtn.setAttribute('aria-expanded',String(paCreateOpen));addBtn.setAttribute('aria-pressed',String(paCreateOpen));}
      const createForm=host.querySelector('[data-pa-create-form]');
      if(createForm){
        createForm.hidden=!paCreateOpen;
        const cSym=host.querySelector('[data-pa-create-sym]'),cRef=host.querySelector('[data-pa-create-ref]');
        if(cSym)cSym.textContent=paCoinFull(symbol||'BTC-USDT-SWAP');
        const refVal=instance?.rows?.at(-1)?.close;
        if(cRef)cRef.textContent=finite(refVal)&&refVal>0?`现价 ${amount(refVal)}`:'';
      }
      const menuBtn=host.querySelector('[data-pa-action="toggle-menu"]'),menuEl=host.querySelector('[data-pa-menu]');
      if(menuBtn)menuBtn.setAttribute('aria-expanded',String(paMenuOpen));
      if(menuEl){
        menuEl.hidden=!paMenuOpen;
        const trigCount=alertItems.filter(a=>a.status==='triggered').length;
        menuEl.querySelectorAll('[data-pa-bulk="restart-triggered"],[data-pa-bulk="clear-triggered"]').forEach(b=>{b.disabled=!trigCount;});
        const clearAllBtn=menuEl.querySelector('[data-pa-bulk="clear-all"]');if(clearAllBtn)clearAllBtn.disabled=!alertItems.length;
      }
      renderAlertRows(host);
    }
    function nextAlertPollMs(){
      const activeAlerts=alertItems.some(a=>a.status==='active');
      const panelVisible=Boolean(paHostEl&&!paHostEl.hidden);
      return activeAlerts||panelVisible?10000:30000;
    }
    function scheduleAlertPoll(){
      cancelLater(alertPollTimer);alertPollTimer=null;
      if(!hasAlertApi||dead||!instance||document.hidden)return;
      alertPollTimer=scheduleLater(()=>{alertPollTimer=null;syncPriceAlerts();},nextAlertPollMs());
    }
    async function syncPriceAlerts(){
      if(!hasAlertApi||dead||document.hidden)return;
      try{
        const r=await window.fetch('/api/price-alerts',{credentials:'same-origin',cache:'no-store'});
        if(!r.ok)return;
        const data=await r.json();
        if(!Array.isArray(data?.items))return;
        const sig=JSON.stringify(data.items);
        if(sig===lastAlertSig&&seenTriggered!==null){
          const activePanel=paHostEl&&!paHostEl.hidden&&paTab==='logs';
          if(activePanel)markLogsSeen();
          return;
        }
        lastAlertSig=sig;
        const trigNow=new Set(data.items.filter(a=>a.status==='triggered').map(a=>a.id));
        if(seenTriggered!==null){
          for(const a of data.items){
            if(a.status==='triggered'&&!seenTriggered.has(a.id)){
              playAlertBeep();
              const coin=paCoinBase(a.symbol);
              showAlertToast(`⏰ 价格警报触发：${coin} 已${a.direction==='below'?'下穿':'上穿'} ${amount(a.target_price)}`);
            }
          }
        }
        seenTriggered=trigNow;
        alertItems=data.items;
        const activePanel=paHostEl&&!paHostEl.hidden&&paTab==='logs';
        if(activePanel)markLogsSeen();
        renderAlertLedger(false);
        primitive?.requestUpdate?.();
      }catch{}
      finally{scheduleAlertPoll();}
    }
    async function createPriceAlert(sym,targetPrice,direction=null,note=''){
      if(!hasAlertApi||!sym||!finite(targetPrice)||targetPrice<=0)return;
      const ref=instance?.rows?.at(-1)?.close;
      try{
        const body={symbol:sym,target_price:Number(targetPrice.toPrecision(8)),reference_price:finite(ref)?ref:null};
        if(direction==='above'||direction==='below')body.direction=direction;
        if(String(note||'').trim())body.note=String(note).trim().slice(0,80);
        const r=await window.fetch('/api/price-alerts',{
          method:'POST',credentials:'same-origin',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify(body),
        });
        if(!r.ok)return;
        const data=await r.json();
        if(Array.isArray(data?.items)){alertItems=data.items;lastAlertSig=JSON.stringify(alertItems);scheduleAlertPoll();}
        renderAlertLedger(false);
        primitive?.requestUpdate?.();
        const coin=paCoinBase(sym);
        showAlertToast(`⏰ 已在 ${coin} 添加警报 ${amount(targetPrice)}（可上下拖动改价）`);
      }catch{}
    }
    async function updatePriceAlert(id,targetPrice,direction=null,note=undefined){
      if(!hasAlertApi||!id||!finite(targetPrice)||targetPrice<=0)return;
      const ref=instance?.rows?.at(-1)?.close;
      try{
        const body={target_price:Number(targetPrice.toPrecision(8)),reference_price:finite(ref)?ref:null};
        if(direction==='above'||direction==='below')body.direction=direction;
        if(note!==undefined)body.note=String(note||'').trim().slice(0,80);
        const r=await window.fetch('/api/price-alerts/'+encodeURIComponent(id),{
          method:'PATCH',credentials:'same-origin',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify(body),
        });
        if(!r.ok)return;
        const data=await r.json();
        if(Array.isArray(data?.items)){alertItems=data.items;lastAlertSig=JSON.stringify(alertItems);scheduleAlertPoll();}
        renderAlertLedger(false);
        primitive?.requestUpdate?.();
        const coin=paCoinBase(symbol||'');
        showAlertToast(`⏰ 已更新 ${coin?coin+' ':''}警报价为 ${amount(targetPrice)}`);
      }catch{}
    }
    async function deletePriceAlert(id){
      if(!hasAlertApi||!id)return;
      alertItems=alertItems.filter(a=>a.id!==id);lastAlertSig=JSON.stringify(alertItems);scheduleAlertPoll();
      renderAlertLedger(false);
      primitive?.requestUpdate?.();
      try{
        const r=await window.fetch('/api/price-alerts/'+encodeURIComponent(id),{method:'DELETE',credentials:'same-origin'});
        if(r.ok){
          const data=await r.json();
          if(Array.isArray(data?.items)){alertItems=data.items;lastAlertSig=JSON.stringify(alertItems);scheduleAlertPoll();}
          renderAlertLedger(false);
          primitive?.requestUpdate?.();
        }
      }catch{}
    }
    function hitAlert(p){
      if(!hasAlertApi||!instance||prefs.hide)return null;
      const active=alertItems.filter(a=>a.symbol===symbol&&a.status==='active');
      for(const a of active){
        const box=alertBoxes.get(a.id);
        const y=instance.series.priceToCoordinate(a.target_price);
        if(y==null)continue;
        if(box&&p.x>=box.delLeft&&p.x<=box.delRight&&p.y>=box.top&&p.y<=box.bottom){
          return {action:'delete',alert:a};
        }
        if(Math.abs(p.y-y)<=7||(box&&p.x>=box.left&&p.x<=box.right&&p.y>=box.top&&p.y<=box.bottom)){
          return {action:'drag',alert:a};
        }
      }
      return null;
    }
    const strip=document.createElement('div');strip.className='cd-status rp-glass';strip.hidden=true;
    strip.innerHTML=`<div><b data-cd-title></b><span data-cd-hint role="status"></span></div><button type="button" class="cd-float-icon" data-cd-toggle="lock" aria-label="锁定绘图" aria-pressed="false"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons.lock}"/></svg></button><button type="button" class="cd-float-icon is-danger" data-cd-action="delete" aria-label="删除所选绘图"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons.trash}"/></svg></button><button type="button" class="cd-float-done" data-cd-action="cancel">退出绘图</button>`;
    const announcement=document.createElement('span');announcement.className='cd-sr';announcement.setAttribute('aria-live','polite');strip.append(announcement);root.append(strip);
    const state=()=>({mode,selected,items:copy(items),draft:copy(draft),symbol,warning,snapPoint:copy(snapPoint)});
    function positionFloatingStrip(choice){
      const floating=Boolean(choice&&mode==='select'&&choice.type!=='measure');
      strip.classList.toggle('is-floating',floating);
      if(!floating||!instance){
        if(strip.style.left)strip.style.left='';
        if(strip.style.top)strip.style.top='';
        return;
      }
      const pts=choice.points.map(project).filter(Boolean);
      if(!pts.length){strip.style.left='';strip.style.top='';return;}
      const s=dimensions();
      let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
      for(const p of pts){if(p.x<minX)minX=p.x;if(p.x>maxX)maxX=p.x;if(p.y<minY)minY=p.y;if(p.y>maxY)maxY=p.y;}
      if(choice.type==='hline'){minX=s.width*0.35;maxX=s.width*0.65;}
      else if(choice.type==='hray'){maxX=Math.min(s.width-24,minX+180);}
      const cx=clamp(Math.round(s.left+(minX+maxX)/2),96,Math.max(96,s.left+s.width-96));
      const aboveY=Math.round(minY-40);
      const belowY=Math.round(maxY+10);
      const ty=aboveY>=8?aboveY:clamp(belowY,8,Math.max(8,s.height-38));
      const leftPx=`${cx}px`,topPx=`${ty}px`;
      if(strip.style.left!==leftPx)strip.style.left=leftPx;
      if(strip.style.top!==topPx)strip.style.top=topPx;
    }
    const syncRail=()=>{
      const choice=items.find(d=>d.id===selected);
      if(trashOpen&&!choice&&!items.length)trashOpen=false;
      root.querySelectorAll('[data-cd-tool]').forEach(b=>{b.disabled=!index.rows.length;b.setAttribute('aria-pressed',String(b.dataset.cdTool===mode));});
      root.querySelectorAll('[data-cd-action="pos-menu"]').forEach(b=>{
        b.disabled=!index.rows.length;
        b.setAttribute('aria-pressed',String(isPos(mode)));
        b.setAttribute('aria-expanded',String(posOpen));
        const p=b.querySelector?.('path');if(p)p.setAttribute('d',icons[posTool]);
      });
      root.querySelectorAll('.cd-pos-menu').forEach(m=>{m.hidden=!posOpen;});
      root.querySelectorAll('[data-cd-toggle]').forEach(b=>{b.setAttribute('aria-pressed',String(!!prefs[b.dataset.cdToggle]));});
      root.querySelectorAll('[data-cd-action="delete"]').forEach(b=>b.disabled=!choice);
      root.querySelectorAll('[data-cd-action="clear"]').forEach(b=>b.disabled=!items.length);
      root.querySelectorAll('[data-cd-action="undo"]').forEach(b=>{
        b.disabled=!undo.length;
        if(b.dataset?.rp==='mobile-undo')b.hidden=!undo.length;
      });
      root.querySelectorAll('[data-rp-action="mobile-draw"]').forEach(b=>{
        b.setAttribute('aria-expanded',String(sheetOpen));
        b.setAttribute('aria-pressed',String(sheetOpen||mode!=='select'));
      });
      root.querySelectorAll('[data-cd-card]').forEach(c=>c.classList?.toggle?.('is-active',c.dataset.cdCard===mode));
      root.querySelectorAll('[data-cd-action="trash-menu"]').forEach(b=>{b.disabled=!choice&&!items.length;b.setAttribute('aria-expanded',String(trashOpen));});
      root.querySelectorAll('.cd-trash-menu').forEach(m=>{m.hidden=!trashOpen;});
    };
    const publish=(invalidate=true)=>{
      const active=mode!=='select',choice=items.find(d=>d.id===selected);
      const choiceMetrics=choice&&isPos(choice.type)?positionMetrics(choice.type,choice.points):null;
      const text=choice?.type==='measure'?measurementText(index.measure(...choice.points),volumeUnit).join('；'):choiceMetrics?[choiceMetrics.targetText,choiceMetrics.rrText,choiceMetrics.stopText].join('；'):'';
      if(trashOpen&&!choice&&!items.length)trashOpen=false;
      const key=JSON.stringify([mode,posTool,posOpen,!!gesture,selected,draft?.points.length,!!index.rows.length,items.length,undo.length,warning,text,prefs.magnet,prefs.stay,prefs.lock,prefs.hide,trashOpen]);
      // Candle ticks still invalidate the canvas primitive, but unchanged tool
      // chrome must not rebuild text nodes or invalidate the page's layout.
      if(invalidate)primitive?.requestUpdate?.();
      positionFloatingStrip(choice);
      if(key===published)return;published=key;
      const showMeasureOnly=mode==='measure'||(choice?.type==='measure'&&!active);
      root.classList.toggle('is-drawing',active||!!gesture);
      strip.hidden=(!active||mode==='measure')&&(!choice||showMeasureOnly)&&!warning;
      syncRail();
      strip.querySelector('[data-cd-title]').textContent=active?labels[mode]+(singleClick(mode)?(isPos(mode)?' · 1:3 单击放置':' · 单击放置'):' · '+(draft?.points.length||0)+' / '+needPoints(mode)):choice?(choiceMetrics?`${labels[choice.type]} · 1:${choiceMetrics.rr.toFixed(2)}`:labels[choice.type]):'绘图';
      strip.querySelector('[data-cd-hint]').textContent=warning||(active?(singleClick(mode)?(isPos(mode)?'点击入场位置生成 1:3 盈亏框；后可拖止盈/止损边或整框平移':'点击图表价位放置；方向键＋Enter 也可绘制'):mode==='channel'&&draft?.points.length===2?'点第三点确定通道宽度':draft?'点终点；Esc 取消':'拖动或点选起点、终点；方向键＋Enter 也可绘制'):choice?(prefs.lock?'已锁定拖动 · Delete 删除':isPos(choice.type)?'拖上下边调止盈止损 · 拖右边改宽度 · 拖框内平移 · Delete 删除':'拖端点改形状 · 拖线条整体平移 · Delete 删除'):'');
      strip.querySelector('[data-cd-action="cancel"]').textContent=active?'取消':'完成';
      if(announcement.textContent!==text)announcement.textContent=text;
    };
    const BLOCKING_EVENTS=['mousedown','touchstart','touchmove','touchend','wheel'];
    let nativeBound=false;
    function syncNativeListeners(active){
      const next=Boolean(active);
      if(next===nativeBound)return;
      nativeBound=next;
      for(const name of BLOCKING_EVENTS){
        if(next)root.addEventListener(name,native,{capture:true,passive:false});
        else root.removeEventListener(name,native,true);
      }
    }
    function lock(value){
      syncNativeListeners(value);
      if(!instance)return;
      if(value&&!lockedOptions){const o=instance.chart.options();lockedOptions=copy({handleScroll:o.handleScroll,handleScale:o.handleScale,kineticScroll:o.kineticScroll});instance.chart.applyOptions({handleScroll:false,handleScale:false,kineticScroll:{mouse:false,touch:false}});}
      if(!value&&lockedOptions){instance.chart.applyOptions(lockedOptions);lockedOptions=null;}
      instance.canvas.classList.toggle('cd-placing',value);
    }
    function save(){
      if(blocked)warning='本地绘图暂不可读取；新增绘图仅本页保留，原内容未改';
      else try{window.localStorage.setItem(PREFIX+symbol,JSON.stringify({version:1,items}));warning='';}catch{warning='浏览器未允许保存；绘图仅在本次页面保留';}
      memory.set(symbol,{items:copy(items),blocked,warning});while(memory.size>40)memory.delete(memory.keys().next().value);
    }
    function checkpoint(){undo.push(copy(items));if(undo.length>20)undo.shift();}
    function cancel(){
      if(gesture&&backup)items=backup;
      if(gesture&&instance?.canvas.hasPointerCapture?.(gesture.id))instance.canvas.releasePointerCapture(gesture.id);
      gesture=null;backup=null;draft=preview=null;snapPoint=null;tempMagnet=false;mode='select';selected=null;posOpen=false;lock(false);publish();
    }
    function choose(value){
      if(!index.rows.length||!Object.hasOwn(labels,value))return;
      if(isPos(value))posTool=value;
      cancel();if(value!=='select'){hideAxisBtn();if(prefs.hide){prefs.hide=false;savePrefs();}}mode=value;lock(mode!=='select');publish();onTool();instance?.canvas.focus({preventScroll:true});
    }
    function project(point){
      if(!instance)return null;const logical=index.logical(point.time);if(logical==null)return null;
      const scale=instance.chart.timeScale(),floor=Math.floor(logical),a=scale.logicalToCoordinate(floor),b=scale.logicalToCoordinate(floor+1),y=instance.series.priceToCoordinate(point.price);
      return a==null||b==null||y==null?null:{x:a+(b-a)*(logical-floor),y};
    }
    function dimensions(rect=null){return {width:instance.chart.timeScale().width(),height:(rect?.height??instance.canvas.clientHeight)-instance.chart.timeScale().height(),left:instance.chart.priceScale('left').width()};}
    function pixel(e){if(!instance)return null;const rect=instance.canvas.getBoundingClientRect(),s=dimensions(rect);const p={x:e.clientX-rect.left-s.left,y:e.clientY-rect.top};return p.x>=0&&p.x<s.width&&p.y>=0&&p.y<s.height?p:null;}
    function at(p,measuring=mode==='measure'){
      const logical=instance?.chart.timeScale().coordinateToLogical(p.x),price=instance?.series.coordinateToPrice(p.y);
      if(!finite(logical)||!finite(price)||price<=0||!index.rows.length)return null;
      const i=measuring?clamp(Math.round(logical),0,index.rows.length-1):Math.round(logical),time=index.timeAt(i),snapped=snappedPrice(price,p,i);
      return pointOK({time,price:snapped})?{time,price:snapped}:null;
    }
    function defaultPositionPoints(type,entryPoint){
      let spanBars=8;
      const scale=instance?.chart?.timeScale?.();
      const c0=scale?.logicalToCoordinate?.(0),c1=scale?.logicalToCoordinate?.(1);
      if(finite(c0)&&finite(c1)&&Math.abs(c1-c0)>0.5)spanBars=clamp(Math.round(140/Math.abs(c1-c0)),4,24);
      const endTime=entryPoint.time+spanBars*index.step;
      let risk=entryPoint.price*0.015;
      const y0=instance?.series?.priceToCoordinate?.(entryPoint.price);
      const pOff=finite(y0)?instance?.series?.coordinateToPrice?.(y0+42):null;
      if(finite(pOff)&&Math.abs(pOff-entryPoint.price)>0)risk=clamp(Math.abs(pOff-entryPoint.price),entryPoint.price*0.001,entryPoint.price*0.15);
      const reward=risk*3;
      const isShort=type==='short';
      const targetPrice=isShort?entryPoint.price-reward:entryPoint.price+reward;
      const stopPrice=isShort?entryPoint.price+risk:entryPoint.price-risk;
      return [
        {time:entryPoint.time,price:entryPoint.price},
        {time:endTime,price:targetPrice},
        {time:entryPoint.time,price:stopPrice}
      ];
    }
    function hit(p){
      if(prefs.hide)return null;
      for(const d of [...items].sort((a,b)=>Number(a.id===selected)-Number(b.id===selected)).reverse()){
        const pts=d.points.map(project);if(pts.some(v=>!v))continue;
        if(isPos(d.type)){
          const hs=posHandles(pts);
          const hIdx=hs?hs.findIndex(v=>Math.hypot(p.x-v.x,p.y-v.y)<=12):-1;
          if(hIdx>=0)return {id:d.id,handle:hIdx,cursor:hIdx===0?'move':hIdx===3?'ew-resize':'ns-resize'};
          const x0=Math.min(pts[0].x,pts[1].x),x1=Math.max(pts[0].x,pts[1].x,x0+24),y0=Math.min(pts[1].y,pts[2].y),y1=Math.max(pts[1].y,pts[2].y);
          if(p.x>=x0-6&&p.x<=x1+6){
            if(Math.abs(p.y-pts[1].y)<=7)return {id:d.id,handle:1,cursor:'ns-resize'};
            if(Math.abs(p.y-pts[2].y)<=7)return {id:d.id,handle:2,cursor:'ns-resize'};
            if(Math.abs(p.x-x1)<=7&&p.y>=y0-6&&p.y<=y1+6)return {id:d.id,handle:3,cursor:'ew-resize'};
            if(p.y>=y0-6&&p.y<=y1+6)return {id:d.id,handle:-1,cursor:'move'};
          }
          continue;
        }
        const handle=pts.findIndex(v=>Math.hypot(p.x-v.x,p.y-v.y)<=12);if(handle>=0)return {id:d.id,handle,cursor:'pointer'};
        if(d.type==='hline'){if(Math.abs(p.y-pts[0].y)<=8)return {id:d.id,handle:0,cursor:'ns-resize'};continue;}
        if(d.type==='hray'){if(p.x>=pts[0].x-8&&Math.abs(p.y-pts[0].y)<=8)return {id:d.id,handle:-1,cursor:'move'};continue;}
        let edges=[[pts[0],pts[1]]];
        if(d.type==='measure'){const [a,b]=pts,c={x:a.x,y:b.y},e={x:b.x,y:a.y};edges=[[a,c],[c,b],[b,e],[e,a]];}
        if(d.type==='channel'){const q=channelPoints(pts);if(q)edges=[[q[0],q[1]],[q[2],q[3]]];}
        if(d.type==='fib'){
          const x0=Math.min(pts[0].x,pts[1].x),x1=Math.max(pts[0].x,pts[1].x,x0+110);
          for(const lv of fibLevels(d.points[0].price,d.points[1].price)){
            const y=instance?.series?.priceToCoordinate?.(lv.price)??(pts[1].y+(pts[0].y-pts[1].y)*lv.ratio);
            if(finite(y))edges.push([{x:x0,y},{x:x1,y}]);
          }
        }
        if(edges.some(([a,b])=>distance(p,a,b)<9))return {id:d.id,handle:-1,cursor:'move'};
      }return null;
    }
    function completeDrawing(nextDraft){
      if(items.length>=MAX){warning='当前币种已保存 100 个绘图，请先删除部分绘图';cancel();return;}
      checkpoint();items.push(nextDraft);selected=nextDraft.id;draft=preview=null;
      if(!prefs.stay){mode='select';lock(false);}else lock(true);
      save();
    }
    function accept(point){
      if(!draft){
        const pts=isPos(mode)?defaultPositionPoints(mode,point):[point];
        const next={id:Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,10),type:mode,points:pts};
        if(singleClick(mode)){warning='';completeDrawing(next);publish();return;}
        draft=next;preview=point;publish();return;
      }
      const p=draft.points;
      if(p.length===1&&point.time===p[0].time&&Math.abs(point.price-p[0].price)<1e-12)return;
      if(mode==='channel'&&p.length===1&&point.time===p[0].time){warning='通道基线的两点请选在不同 K 线上';publish();return;}
      if(mode==='channel'&&p.length===2){const q=channelPoints([...p,point].map(project));if(!q||Math.abs(q[3].y-q[0].y)<2){warning='请点在基线之外，确定通道宽度';publish();return;}}
      p.push(point);preview=point;warning='';
      if(p.length===needPoints(mode))completeDrawing(draft);
      publish();
    }
    const consume=e=>{e.preventDefault();e.stopImmediatePropagation();};
    const inside=e=>instance?.canvas.contains(e.target);
    function down(e){
      if(!inside(e)||e.button!==0)return;
      if(posOpen)posOpen=false;
      tempMagnet=Boolean(e.ctrlKey||e.metaKey);
      if(e.isPrimary===false){if(mode!=='select'||gesture){consume(e);cancel();}return;}
      const p=pixel(e);if(!p)return;
      if(mode==='select'){
        const alertHit=hitAlert(p);
        if(alertHit){
          consume(e);
          if(alertHit.action==='delete'){deletePriceAlert(alertHit.alert.id);return;}
          draggingAlert={id:alertHit.alert.id,pointerId:e.pointerId,price:alertHit.alert.target_price,moved:false};
          lock(true);instance.canvas.setPointerCapture?.(e.pointerId);primitive?.requestUpdate?.();return;
        }
      }
      if(mode!=='select'){
        const point=at(p);if(!point)return;consume(e);
        const single=singleClick(mode);
        gesture={id:e.pointerId,start:p,first:!draft,single,pointer:e.pointerType,moved:false};
        if(!draft)accept(point);
        if(!single)preview=point;
        lock(mode!=='select');
        instance.canvas.setPointerCapture?.(e.pointerId);
        publish();
      }else{
        const found=hit(p);
        if(!found){
          if(e.shiftKey){
            const point=at(p,true);
            if(point){consume(e);selected=null;mode='measure';draft=null;gesture={id:e.pointerId,start:p,first:true,single:false,pointer:e.pointerType,moved:false};accept(point);preview=point;lock(true);instance.canvas.setPointerCapture?.(e.pointerId);publish();return;}
          }
          if(selected){selected=null;publish();}return;
        }
        consume(e);selected=found.id;
        if(prefs.lock){gesture=null;publish();return;}
        backup=copy(items);gesture={id:e.pointerId,start:p,startPoint:at(p),handle:found.handle,moved:false};
        lock(true);instance.canvas.setPointerCapture?.(e.pointerId);publish();
      }
    }
    function syncHoverCursor(p){
      if(!instance?.canvas?.style)return;
      const h=p&&items.length&&mode==='select'&&!gesture?hit(p):null;
      const next=h?(prefs.lock?'default':(h.cursor||'pointer')):'';
      if(lastCanvasCursor!==next){instance.canvas.style.cursor=next;lastCanvasCursor=next;}
    }
    function processHover(e){
      if(!instance||!hasAlertApi||gesture||mode!=='select')return;
      const rect=instance.canvas.getBoundingClientRect?.();
      if(!rect)return;
      const s=dimensions(rect),cw=instance.canvas.clientWidth??rect.width??0;
      const y=e.clientY-rect.top,x=e.clientX-rect.left;
      const plotP=(x>=s.left&&x<s.left+s.width&&y>=0&&y<s.height)?{x:x-s.left,y}:null;
      syncHoverCursor(plotP);
      const btn=ensureAxisBtn();
      if(!btn)return;
      if(hoverAxisBtn){syncAxisCrosshair(true);return;}
      if(x>=s.left&&x<=cw&&y>=8&&y<=s.height-8){
        const onScale=x>=s.left+s.width,wasOnScale=hoverOnScale;
        hoverOnScale=onScale;
        if(!(e.buttons>0)){
          const hp=instance.series.coordinateToPrice(y);
          if(finite(hp)&&hp>0){
            hoverAlertPrice=hp;
            if(!onScale){
              const l=instance.chart.timeScale().coordinateToLogical(x-s.left);
              const rowIdx=finite(l)?clamp(Math.round(l),0,index.rows.length-1):-1;
              if(rowIdx>=0&&index.rows[rowIdx])hoverChartTime=index.rows[rowIdx].time;
              crosshairPinned=false;
            }
            const rightW=Math.max(46,cw-s.left-s.width);
            const topStr=`${Math.round(y)}px`,rightStr=`${Math.max(4,Math.round(rightW-10))}px`;
            const coin=String(symbol||'').replace(/-USDT-SWAP$/,'')+'USDT.P';
            const tipStr=`以 ${amount(hp)} 在 ${coin} 上添加警报`;
            if(lastBtnState.hidden){btn.hidden=false;lastBtnState.hidden=false;}
            if(lastBtnState.top!==topStr){btn.style.top=topStr;lastBtnState.top=topStr;}
            if(lastBtnState.right!==rightStr){btn.style.right=rightStr;lastBtnState.right=rightStr;}
            if(lastBtnState.tip!==tipStr){
              const tip=btn.querySelector?.('[data-pa-tip]');
              if(tip){
                const c=tip.firstChild;
                if(c&&c.nodeType===3&&!c.nextSibling)c.nodeValue=tipStr;
                else tip.textContent=tipStr;
              }
              lastBtnState.tip=tipStr;
            }
            if(onScale)syncAxisCrosshair(true);
            else if(wasOnScale)syncAxisCrosshair(false);
          }else hideAxisBtn();
        }
      }else if(!btn.matches?.(':hover'))hideAxisBtn();
    }
    function move(e){
      if(!instance)return;
      tempMagnet=Boolean(e.ctrlKey||e.metaKey);
      if(draggingAlert&&e.pointerId===draggingAlert.pointerId){
        const p=pixel(e);if(!p)return;
        consume(e);
        const nextPrice=instance.series.coordinateToPrice(p.y);
        if(finite(nextPrice)&&nextPrice>0){
          draggingAlert.price=nextPrice;draggingAlert.moved=true;
          primitive?.requestUpdate?.();
        }
        return;
      }
      if(hasAlertApi&&!gesture&&mode==='select'){
        if((e.buttons||0)>0){
          if(moveRaf&&typeof cancelAnimationFrame==='function'){cancelAnimationFrame(moveRaf);moveRaf=0;}
          pendingHoverEvent=null;
          if(!lastBtnState.hidden)hideAxisBtn();
          return;
        }
        if(typeof requestAnimationFrame==='function'){
          pendingHoverEvent={clientX:e.clientX,clientY:e.clientY,buttons:e.buttons};
          if(!moveRaf)moveRaf=requestAnimationFrame(()=>{moveRaf=0;const ev=pendingHoverEvent;pendingHoverEvent=null;if(ev)processHover(ev);});
        }else processHover(e);
      }else if(!hasAlertApi&&!gesture&&mode==='select'&&items.length&&!(e.buttons>0)){
        syncHoverCursor(pixel(e));
      }
      if(gesture&&e.pointerId!==gesture.id)return;
      if(!gesture&&mode==='select')return;
      const p=pixel(e);if(!p)return;
      if(gesture){consume(e);gesture.moved ||= Math.hypot(p.x-gesture.start.x,p.y-gesture.start.y)>5;}
      const point=at(p,mode==='measure'||items.find(d=>d.id===selected)?.type==='measure');if(!point)return;
      if(mode!=='select'){preview=point;primitive?.requestUpdate?.();}
      else if(gesture?.moved&&!prefs.lock){
        const d=items.find(d=>d.id===selected);if(!d)return;
        const orig=backup?.find(x=>x.id===selected)?.points||d.points;
        if(isPos(d.type)){
          const eps=Math.max(d.points[0].price*1e-4,1e-8);
          if(gesture.handle===0){
            const lo=d.type==='short'?d.points[1].price+eps:d.points[2].price+eps;
            const hi=d.type==='short'?d.points[2].price-eps:d.points[1].price-eps;
            const nextEntry=clamp(point.price,lo,hi);
            const nextTime=Math.min(point.time,d.points[1].time-index.step);
            if(nextTime>0&&hi>lo){d.points=[{time:nextTime,price:nextEntry},{...d.points[1]},{time:nextTime,price:d.points[2].price}];primitive?.requestUpdate?.();}
          }else if(gesture.handle===1){
            const nextTp=d.type==='short'?clamp(point.price,eps,d.points[0].price-eps):Math.max(d.points[0].price+eps,point.price);
            d.points=[{...d.points[0]},{time:d.points[1].time,price:nextTp},{...d.points[2]}];primitive?.requestUpdate?.();
          }else if(gesture.handle===2){
            const nextSl=d.type==='short'?Math.max(d.points[0].price+eps,point.price):clamp(point.price,eps,d.points[0].price-eps);
            d.points=[{...d.points[0]},{...d.points[1]},{time:d.points[0].time,price:nextSl}];primitive?.requestUpdate?.();
          }else if(gesture.handle===3){
            const nextEnd=Math.max(d.points[0].time+index.step,point.time);
            d.points=[{...d.points[0]},{time:nextEnd,price:d.points[1].price},{...d.points[2]}];primitive?.requestUpdate?.();
          }else if(gesture.handle===-1&&gesture.startPoint){
            const dt=Math.round((index.logical(point.time)||0)-(index.logical(gesture.startPoint.time)||0))*index.step;
            const dp=point.price-gesture.startPoint.price;
            if(orig[0].time+dt>0&&orig[0].price+dp>eps&&orig[1].price+dp>eps&&orig[2].price+dp>eps){
              d.points=[{time:orig[0].time+dt,price:orig[0].price+dp},{time:orig[1].time+dt,price:orig[1].price+dp},{time:orig[0].time+dt,price:orig[2].price+dp}];
              primitive?.requestUpdate?.();
            }
          }
        }else if(gesture.handle>=0){
          const next=copy(d);next.points[gesture.handle]=point;
          if(d.type!=='channel'||next.points[0].time!==next.points[1].time){d.points=next.points;primitive?.requestUpdate?.();}
        }else if(gesture.handle===-1&&gesture.startPoint){
          const dt=Math.round((index.logical(point.time)||0)-(index.logical(gesture.startPoint.time)||0))*index.step;
          const dp=point.price-gesture.startPoint.price;
          if(orig.every(pt=>pt.time+dt>0&&pt.price+dp>1e-8)){
            d.points=orig.map(pt=>({time:pt.time+dt,price:pt.price+dp}));
            primitive?.requestUpdate?.();
          }
        }
        positionFloatingStrip(d);
      }
    }
    function up(e){
      if(draggingAlert&&draggingAlert.pointerId===e.pointerId){
        consume(e);suppressUntil=performance.now()+350;
        const d=draggingAlert;draggingAlert=null;
        if(instance?.canvas.hasPointerCapture?.(e.pointerId))instance.canvas.releasePointerCapture(e.pointerId);
        lock(false);
        if(d.moved&&finite(d.price)&&d.price>0){
          const item=alertItems.find(a=>a.id===d.id);
          if(item)item.target_price=d.price;
          updatePriceAlert(d.id,d.price);
        }
        primitive?.requestUpdate?.();
        return;
      }
      if(!gesture||gesture.id!==e.pointerId)return;consume(e);suppressUntil=performance.now()+500;
      const g=gesture,p=pixel(e);gesture=null;if(instance?.canvas.hasPointerCapture?.(e.pointerId))instance.canvas.releasePointerCapture(e.pointerId);
      if(mode!=='select'&&!g.single){
        const point=p&&at(p);if(point&&(!g.first||g.moved))accept(point);
      }else if(g.moved&&(g.handle>=0||g.handle===-1)&&!prefs.lock){undo.push(backup);if(undo.length>20)undo.shift();save();}
      snapPoint=null;tempMagnet=false;backup=null;lock(mode!=='select');publish();
    }
    function abort(e){if(gesture&&(!e||e.pointerId===gesture.id)){suppressUntil=performance.now()+500;cancel();}}
    // Suppress the completing click/double-click only. A fresh pan or wheel
    // gesture must work immediately after cancel/finish, without a dead period.
    const native=e=>{if(inside(e)&&(mode!=='select'||gesture||(['click','dblclick'].includes(e.type)&&performance.now()<suppressUntil)))consume(e);};
    function key(e){
      if(e.key==='Escape'&&sheetOpen){consume(e);setMobileSheet(false);return;}
      if(e.target.closest?.('input,select,textarea,[contenteditable=true]'))return;
      if(hasAlertApi&&e.altKey&&(e.code==='KeyA'||e.key==='a'||e.key==='A'||e.key==='å')&&symbol){
        const pVal=finite(hoverAlertPrice)&&hoverAlertPrice>0?hoverAlertPrice:instance?.rows?.at(-1)?.close;
        if(finite(pVal)&&pVal>0){consume(e);createPriceAlert(symbol,pVal);return;}
      }
      if(e.key==='Escape'&&(trashOpen||posOpen)){trashOpen=false;posOpen=false;publish(false);return;}
      if(e.key==='Escape'&&(mode!=='select'||selected||gesture)){consume(e);cancel();return;}
      if((e.key==='Delete'||e.key==='Backspace')&&selected){consume(e);action('delete');return;}
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'&&undo.length&&inside(e)){consume(e);action('undo');return;}
      if(mode==='select'||!inside(e)||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Enter'].includes(e.key))return;
      consume(e);const s=dimensions(),p=preview&&project(preview)||{x:s.width/2,y:s.height/2};
      if(e.key==='Enter'){const value=preview||at(p);if(value)accept(value);return;}
      const step=e.shiftKey?30:8;p.x=clamp(p.x+(e.key==='ArrowRight'?step:e.key==='ArrowLeft'?-step:0),0,s.width-1);p.y=clamp(p.y+(e.key==='ArrowDown'?step:e.key==='ArrowUp'?-step:0),0,s.height-1);preview=at(p);primitive?.requestUpdate?.();
    }
    function action(value){
      trashOpen=false;posOpen=false;
      if(value==='cancel'){cancel();return;}
      if(value==='delete'&&selected){checkpoint();items=items.filter(d=>d.id!==selected);selected=null;}
      else if(value==='clear'&&items.length){checkpoint();items=[];selected=null;}
      else if(value==='undo'&&undo.length){items=undo.pop();selected=null;}
      else return;
      draft=preview=null;mode='select';gesture=null;lock(false);save();publish();
    }
    function togglePref(name){
      if(!Object.hasOwn(prefs,name))return;
      trashOpen=false;posOpen=false;
      prefs[name]=!prefs[name];
      savePrefs();
      if(name==='hide'&&prefs.hide){selected=null;if(mode!=='select'){draft=preview=null;mode='select';lock(false);}}
      publish();
    }
    function click(e){
      const b=e.target.closest?.('[data-cd-fav],[data-cd-sheet-cat],[data-cd-sheet-action],[data-cd-tool],[data-cd-toggle],[data-cd-action]');
      if(!b||!root.contains(b)){if(trashOpen||posOpen){trashOpen=false;posOpen=false;publish(false);}return;}
      e.preventDefault();
      if(b.dataset?.cdFav){e.stopPropagation();toggleFav(b.dataset.cdFav);return;}
      if(b.dataset?.cdSheetCat){sheetCat=b.dataset.cdSheetCat;sheetQuery='';const inp=sheetEl?.querySelector?.('[data-cd-sheet-search]');if(inp)inp.value='';updateMobileSheetGrid();return;}
      if(b.dataset?.cdSheetAction==='clear-search'){sheetQuery='';const inp=sheetEl?.querySelector?.('[data-cd-sheet-search]');if(inp){inp.value='';inp.focus?.({preventScroll:true});}updateMobileSheetGrid();return;}
      if(b.dataset?.cdSheetAction==='close'){setMobileSheet(false);return;}
      const fromSheet=Boolean(sheetOpen&&sheetEl?.contains?.(b));
      if(b.dataset?.cdTool){trashOpen=false;posOpen=false;choose(b.dataset.cdTool);if(fromSheet)setMobileSheet(false);return;}
      if(b.dataset?.cdToggle){togglePref(b.dataset.cdToggle);return;}
      if(b.dataset?.cdAction==='pos-menu'){
        trashOpen=false;
        if(!isPos(mode)){choose(posTool);posOpen=true;publish(false);}
        else{posOpen=!posOpen;publish(false);}
        return;
      }
      if(b.dataset?.cdAction==='trash-menu'){posOpen=false;if(selected||items.length){trashOpen=!trashOpen;publish(false);}return;}
      if(b.dataset?.cdAction){
        action(b.dataset.cdAction);
        if(fromSheet&&b.dataset.cdAction==='clear')setMobileSheet(false);
      }
    }
    const onCanvasLeave=()=>{if(!axisBtn?.matches?.(':hover'))hideAxisBtn();};
    function attach(next,data){
      volumeUnit=data.source==='Binance'?'基础币':'张';
      if(dead)return;
      if(instance!==next){
        detach();instance=next;primitive=new Primitive(api);next.series.attachPrimitive(primitive);next.drawingLayer={destroy:detach};
        next.canvas?.addEventListener?.('mouseleave',onCanvasLeave);
        if(hasAlertApi){
          ensureAxisBtn();
          if(!alertPollTimer)syncPriceAlerts();
        }
      }
      if(symbol!==data.symbol){cancel();symbol=data.symbol;undo=[];warning='';blocked=false;
        if(memory.has(symbol)){const cached=memory.get(symbol);items=copy(cached.items);blocked=cached.blocked;warning=cached.warning;}else try{items=decode(window.localStorage.getItem(PREFIX+symbol));}catch{items=[];warning='本地绘图暂不可读取；新增绘图仅本页保留，原内容未改';blocked=true;}
        if(hasAlertApi)renderAlertLedger();
      }
      const step=({'1m':60,'2m':120,'3m':180,'5m':300,'15m':900,'30m':1800,'1H':3600,'4H':14400,'12H':43200,'1D':86400})[data.bar]||900;
      let changed=true;
      if(index.step!==step){cancel();index=new DataIndex(next.rows,step);}
      else changed=next.rowDelta?.changedRows?index.update(next.rows,next.rowDelta.changedRows):index.update(next.rows);
      publish(changed);
    }
    function detach(){if(!instance)return;hideAxisBtn();hoverChartTime=null;instance.canvas?.removeEventListener?.('mouseleave',onCanvasLeave);cancel();instance.series.detachPrimitive?.(primitive);instance.drawingLayer=null;instance=null;primitive=null;index=new DataIndex([],900);publish();}
    function paint({context:ctx,mediaSize:s}){
      const pending=draft&&{...draft,points:preview&&draft.points.length<needPoints(draft.type)?[...draft.points,preview]:draft.points};
      const posGhost=!draft&&isPos(mode)&&preview?{id:'__preview__',type:mode,points:defaultPositionPoints(mode,preview)}:null;
      const visible=prefs.hide?(pending?[pending]:posGhost?[posGhost]:[]):[...items,...(pending?[pending]:posGhost?[posGhost]:[])];
      const shapes=visible;
      const isDark=typeof document!=='undefined'&&(document.documentElement?.dataset?.theme==='dark'||document.documentElement?.getAttribute?.('data-theme')==='dark');
      ctx.save();ctx.beginPath();ctx.rect(0,0,s.width,s.height);ctx.clip();ctx.lineJoin='round';
      const line=(a,b)=>{ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();};
      for(const d of shapes){
        const pts=d.points.map(project);if(pts.some(p=>!p)||!pts.length)continue;
        const active=d.id===selected||d===pending||d===posGhost,isDown=d.type==='measure'&&d.points[1]?.price<d.points[0].price;
        const tone=d.type==='measure'?(isDown?'#F23645':'#0071E3'):'#1684ed';
        ctx.strokeStyle=tone;ctx.fillStyle=tone;ctx.lineWidth=active?1.75:1.4;ctx.setLineDash([]);
        if(d.type==='hline'){
          const y=pts[0].y;line({x:0,y},{x:s.width,y});
          if(y>=10&&y<=s.height-10){
            const tag=amount(d.points[0].price);ctx.font='600 11px -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif';
            const tw=ctx.measureText(tag).width+10,tx=Math.max(4,s.width-tw-8),ty=clamp(y-18,4,s.height-18);
            ctx.fillStyle=active?tone:'rgba(22,132,237,.88)';ctx.beginPath();ctx.roundRect(tx,ty,tw,16,4);ctx.fill();
            ctx.fillStyle='#fff';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(tag,tx+tw/2,ty+8);ctx.fillStyle=tone;
          }
        }else if(d.type==='hray'){
          const p0=pts[0];if(p0.x<s.width)line(p0,{x:s.width,y:p0.y});
          if(!active){ctx.beginPath();ctx.arc(p0.x,p0.y,3,0,Math.PI*2);ctx.fill();}
        }else if(d.type==='channel'&&pts.length===3){const q=channelPoints(pts);if(q){ctx.globalAlpha=.10;ctx.beginPath();q.forEach((p,i)=>i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));ctx.closePath();ctx.fill();ctx.globalAlpha=1;line(q[0],q[1]);line(q[2],q[3]);ctx.setLineDash([5,5]);line({x:q[0].x,y:(q[0].y+q[3].y)/2},{x:q[1].x,y:(q[1].y+q[2].y)/2});ctx.setLineDash([]);}}
        else if(isPos(d.type)&&pts.length===3){
          const [p0,p1,p2]=pts,m=positionMetrics(d.type,d.points);
          const x0=Math.min(p0.x,p1.x),x1=Math.max(p0.x,p1.x,x0+24);
          if(m&&x1>=0&&x0<=s.width){
            const left=clamp(x0,0,s.width),right=clamp(x1,0,s.width),w=Math.max(0,right-left);
            const yEntry=p0.y,yTp=p1.y,ySl=p2.y;
            const tpTop=Math.min(yEntry,yTp),tpH=Math.abs(yTp-yEntry);
            const slTop=Math.min(yEntry,ySl),slH=Math.abs(ySl-yEntry);
            const alphaScale=d.id==='__preview__'?0.68:1;
            ctx.save();
            ctx.fillStyle='#089981';ctx.globalAlpha=(active?0.22:0.16)*alphaScale;
            ctx.fillRect(left,tpTop,w,tpH);
            ctx.strokeStyle='#089981';ctx.lineWidth=active?1.6:1.2;ctx.globalAlpha=(active?0.92:0.75)*alphaScale;
            line({x:left,y:yTp},{x:right,y:yTp});
            ctx.globalAlpha=(active?0.45:0.26)*alphaScale;ctx.lineWidth=1;
            line({x:left,y:tpTop},{x:left,y:tpTop+tpH});line({x:right,y:tpTop},{x:right,y:tpTop+tpH});
            ctx.fillStyle='#F23645';ctx.globalAlpha=(active?0.22:0.16)*alphaScale;
            ctx.fillRect(left,slTop,w,slH);
            ctx.strokeStyle='#F23645';ctx.lineWidth=active?1.6:1.2;ctx.globalAlpha=(active?0.92:0.75)*alphaScale;
            line({x:left,y:ySl},{x:right,y:ySl});
            ctx.globalAlpha=(active?0.45:0.26)*alphaScale;ctx.lineWidth=1;
            line({x:left,y:slTop},{x:left,y:slTop+slH});line({x:right,y:slTop},{x:right,y:slTop+slH});
            ctx.strokeStyle=active?'#1684ed':(isDark?'rgba(226,232,240,.82)':'rgba(71,85,105,.76)');
            ctx.lineWidth=active?1.5:1.15;ctx.globalAlpha=0.95*alphaScale;
            line({x:left,y:yEntry},{x:right,y:yEntry});
            const uiFont='-apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", sans-serif';
            ctx.font='600 11px '+uiFont;ctx.textAlign='center';ctx.textBaseline='middle';
            const cx=(left+right)/2;
            const drawPill=(text,cy,bg)=>{
              const tw=clamp(Math.ceil(ctx.measureText(text).width+16),64,Math.max(64,s.width-12)),th=20;
              const px=clamp(Math.round(cx-tw/2),6,Math.max(6,s.width-tw-6));
              const py=clamp(Math.round(cy),4,Math.max(4,s.height-th-4));
              ctx.globalAlpha=0.94*alphaScale;ctx.fillStyle=bg;
              ctx.beginPath();ctx.roundRect(px,py,tw,th,5);ctx.fill();
              ctx.globalAlpha=alphaScale;ctx.fillStyle='#fff';
              ctx.fillText(text,px+tw/2,py+th/2,tw-10);
            };
            const isShort=d.type==='short';
            const rrPillY=tpH>=28?(isShort?yEntry+4:yEntry-24):yEntry-10;
            if(active){
              const tpPillY=isShort?yTp+4:yTp-24;
              const slPillY=isShort?ySl-24:ySl+4;
              drawPill(m.targetText,tpPillY,'#089981');
              drawPill(m.stopText,slPillY,'#F23645');
              drawPill(m.rrText,rrPillY,m.rr>=1?'#089981':'#64748b');
            }else{
              drawPill(`盈亏比 ${m.rr.toFixed(2)}`,rrPillY,m.rr>=1?'#089981':'#64748b');
            }
            ctx.restore();
          }
        }
        else if(pts.length>=2){const [a,b]=pts;if(d.type==='measure'){
          const left=Math.min(a.x,b.x),top=Math.min(a.y,b.y),bottom=Math.max(a.y,b.y),width=Math.abs(b.x-a.x),height=Math.abs(b.y-a.y);
          ctx.globalAlpha=active?.10:.06;ctx.fillRect(left,top,width,height);
          ctx.globalAlpha=active?.8:.5;ctx.lineWidth=1;ctx.setLineDash([3,3]);ctx.strokeRect(left,top,width,height);
          ctx.globalAlpha=.35;ctx.setLineDash([2,3]);line(a,b);ctx.setLineDash([]);ctx.globalAlpha=1;ctx.lineWidth=active?1.75:1.4;
          if(Math.max(a.x,b.x)>=0&&left<s.width&&bottom>=0&&top<s.height){
            const info=measurementText(index.measure(...d.points),volumeUnit);
            const uiFont='-apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", sans-serif';
            const headline=info[0],metaLine=info[1]+' · '+info[2],warnLine=info[3]||'';
            if(active){
              ctx.font='600 12.5px '+uiFont;const w0=ctx.measureText(headline).width;
              ctx.font='500 10.5px '+uiFont;const w1=ctx.measureText(metaLine).width,w2=warnLine?ctx.measureText(warnLine).width:0;
              const padX=12,w=clamp(Math.ceil(Math.max(w0,w1,w2)+padX*2+6),126,s.width-16),h=warnLine?58:44;
              const placeBelow=isDown?(bottom+h+14<=s.height):(top-h-10<8);
              const x=clamp((a.x+b.x-w)/2,8,s.width-w-8),y=clamp(placeBelow?bottom+8:top-h-8,8,s.height-h-8);
              ctx.save();
              ctx.shadowColor=isDark?'rgba(0,0,0,.45)':'rgba(15,23,42,.15)';ctx.shadowBlur=14;ctx.shadowOffsetY=5;
              ctx.fillStyle=isDark?'rgba(18,22,31,.86)':'rgba(255,255,255,.92)';
              ctx.beginPath();ctx.roundRect(x,y,w,h,9);ctx.fill();
              ctx.shadowBlur=0;ctx.shadowOffsetY=0;
              ctx.strokeStyle=isDark?'rgba(255,255,255,.15)':'rgba(15,23,42,.11)';ctx.lineWidth=1;ctx.stroke();
              ctx.fillStyle=tone;ctx.beginPath();ctx.roundRect(x+4,y+7,2.5,h-14,1.5);ctx.fill();
              ctx.textAlign='left';ctx.textBaseline='middle';
              ctx.fillStyle=isDark?'#f4f7fb':'#0f172a';ctx.font='600 12.5px '+uiFont;ctx.fillText(headline,x+13,y+14,w-20);
              ctx.fillStyle=isDark?'rgba(218,226,238,.74)':'rgba(51,65,85,.78)';ctx.font='500 10.5px '+uiFont;ctx.fillText(metaLine,x+13,y+31,w-20);
              if(warnLine){ctx.fillStyle='#f59e0b';ctx.fillText(warnLine,x+13,y+46,w-20);}
              ctx.restore();
            }else{
              const tag=`${headline} · ${info[1]}`;
              ctx.font='600 10.5px '+uiFont;
              const w=clamp(Math.ceil(ctx.measureText(tag).width+18),80,s.width-16),h=22;
              const placeBelow=isDown?(bottom+h+10<=s.height):(top-h-8<8);
              const x=clamp((a.x+b.x-w)/2,8,s.width-w-8),y=clamp(placeBelow?bottom+6:top-h-6,8,s.height-h-8);
              ctx.save();
              ctx.fillStyle=isDark?'rgba(18,22,31,.72)':'rgba(255,255,255,.82)';
              ctx.beginPath();ctx.roundRect(x,y,w,h,6);ctx.fill();
              ctx.strokeStyle=isDark?'rgba(255,255,255,.12)':'rgba(15,23,42,.10)';ctx.lineWidth=1;ctx.stroke();
              ctx.fillStyle=tone;ctx.beginPath();ctx.roundRect(x+3,y+4,2,h-8,1);ctx.fill();
              ctx.fillStyle=isDark?'#e2e8f0':'#1e293b';ctx.textAlign='left';ctx.textBaseline='middle';ctx.fillText(tag,x+9,y+h/2,w-14);
              ctx.restore();
            }
          }
        }else if(d.type==='fib'){
          const levels=fibLevels(d.points[0].price,d.points[1].price).map(lv=>({...lv,y:instance?.series?.priceToCoordinate?.(lv.price)??(b.y+(a.y-b.y)*lv.ratio)})).filter(lv=>finite(lv.y));
          const x0=Math.min(a.x,b.x),x1=Math.max(a.x,b.x,x0+120);
          if(x1>=0&&x0<=s.width&&levels.length){
            const left=clamp(x0,0,s.width),right=clamp(x1,0,s.width),spanW=Math.max(0,right-left);
            ctx.save();
            ctx.globalAlpha=active?.09:.06;
            for(let i=1;i<levels.length;i++){
              if(levels[i].ratio>1)continue;
              const yTop=Math.min(levels[i-1].y,levels[i].y),yBot=Math.max(levels[i-1].y,levels[i].y);
              if(yBot<0||yTop>s.height)continue;
              ctx.fillStyle=levels[i].color;ctx.fillRect(left,yTop,spanW,yBot-yTop);
            }
            ctx.globalAlpha=.8;ctx.strokeStyle=active?tone:'#788291';ctx.lineWidth=active?1.35:1;ctx.setLineDash([4,4]);line(a,b);
            ctx.setLineDash([]);
            const drawnYs=[],showLabel=new Set();
            for(const r of [0.618,1.618,0.5,0.382,0,1,0.236,0.786]){
              const lv=levels.find(x=>x.ratio===r);
              if(!lv||lv.y<12||lv.y>s.height-4)continue;
              if(drawnYs.every(y=>Math.abs(y-lv.y)>=12)){drawnYs.push(lv.y);showLabel.add(r);}
            }
            ctx.font='600 10.5px -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", sans-serif';
            ctx.textAlign='left';ctx.textBaseline='bottom';
            for(const lv of levels){
              if(lv.y<-16||lv.y>s.height+16)continue;
              const keyLv=lv.ratio===0||lv.ratio===0.5||lv.ratio===0.618||lv.ratio===1||lv.ratio===1.618;
              ctx.globalAlpha=active?.95:(keyLv?.88:.74);
              ctx.strokeStyle=active&&lv.ratio===0.618?tone:lv.color;
              ctx.lineWidth=(active?1.45:1.1)+(keyLv?.25:0);
              line({x:left,y:lv.y},{x:right,y:lv.y});
              if(spanW>=36&&showLabel.has(lv.ratio)){
                ctx.globalAlpha=isDark?.96:.92;
                ctx.fillStyle=active&&lv.ratio===0.618?tone:lv.color;
                ctx.fillText(`${lv.label} (${amount(lv.price)})`,left+4,lv.y-2,Math.max(24,spanW-8));
              }
            }
            ctx.restore();
          }
        }else line(a,b);}
        if(active&&d.id!=='__preview__'){
          const handlePts=isPos(d.type)?(posHandles(pts)||[]):pts;
          for(const p of handlePts){ctx.beginPath();ctx.arc(p.x,p.y,4,0,Math.PI*2);ctx.fillStyle=isDark?'#0f141c':'#fff';ctx.fill();ctx.strokeStyle=tone;ctx.lineWidth=1.5;ctx.stroke();}
        }
      }
      if(mode!=='select'&&preview){const p=project(preview);if(p){ctx.strokeStyle='#1684ed88';ctx.lineWidth=1;ctx.setLineDash([3,4]);line({x:0,y:p.y},{x:s.width,y:p.y});line({x:p.x,y:0},{x:p.x,y:s.height});if(mode==='hray'&&p.x<s.width){ctx.strokeStyle='#1684edcc';ctx.setLineDash([5,4]);line(p,{x:s.width,y:p.y});}}}
      if(snapPoint&&(mode!=='select'||gesture)){
        const sp=project(snapPoint);
        if(sp&&sp.x>=0&&sp.x<=s.width&&sp.y>=0&&sp.y<=s.height){
          ctx.save();
          ctx.strokeStyle='#0ea5e9';ctx.fillStyle='rgba(14,165,233,0.18)';ctx.lineWidth=1.75;ctx.setLineDash([]);
          ctx.beginPath();ctx.arc(sp.x,sp.y,6,0,Math.PI*2);ctx.fill();ctx.stroke();
          ctx.beginPath();ctx.arc(sp.x,sp.y,2,0,Math.PI*2);ctx.fillStyle='#0ea5e9';ctx.fill();
          ctx.restore();
        }
      }
      if(selected&&mode==='select')positionFloatingStrip(items.find(d=>d.id===selected));
      alertBoxes.clear();
      if(hasAlertApi&&!prefs.hide&&instance?.series){
        const activeAlerts=alertItems.filter(a=>a.symbol===symbol&&a.status==='active');
        for(const a of activeAlerts){
          const priceVal=draggingAlert?.id===a.id?draggingAlert.price:a.target_price;
          const y=instance.series.priceToCoordinate(priceVal);
          if(y==null||y<6||y>s.height-6)continue;
          const isDrag=draggingAlert?.id===a.id;
          ctx.save();
          ctx.strokeStyle=isDrag?'#fbbf24':'#f59e0b';
          ctx.lineWidth=isDrag?1.8:1.35;
          ctx.setLineDash([6,4]);
          line({x:0,y},{x:s.width,y});
          ctx.setLineDash([]);
          const label=`⏰ ${a.direction==='below'?'≤':'≥'} ${amount(priceVal)}`;
          ctx.font='600 11px -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif';
          const textW=ctx.measureText(label).width;
          const pillW=Math.ceil(textW+30),pillH=20;
          const px=Math.max(8,s.width-pillW-34),py=clamp(Math.round(y-pillH/2),4,s.height-pillH-4);
          ctx.fillStyle=isDark?'rgba(24,28,38,.92)':'rgba(255,255,255,.94)';
          ctx.beginPath();ctx.roundRect(px,py,pillW,pillH,6);ctx.fill();
          ctx.strokeStyle=isDrag?'#fbbf24':'rgba(245,158,11,.65)';
          ctx.lineWidth=1.1;ctx.stroke();
          ctx.fillStyle=isDark?'#fbbf24':'#d97706';
          ctx.textAlign='left';ctx.textBaseline='middle';
          ctx.fillText(label,px+7,py+pillH/2);
          const delX=px+pillW-18;
          ctx.fillStyle=isDark?'rgba(255,255,255,.65)':'rgba(15,23,42,.55)';
          ctx.textAlign='center';
          ctx.fillText('×',delX+8,py+pillH/2);
          ctx.restore();
          alertBoxes.set(a.id,{left:px,right:px+pillW,top:py,bottom:py+pillH,delLeft:delX,delRight:px+pillW});
        }
      }
      if(hasAlertApi&&!prefs.hide&&instance?.series&&(hoverAxisBtn||hoverOnScale)&&finite(hoverAlertPrice)&&(!crosshairPinned||typeof instance?.chart?.setCrosshairPosition!=='function')){
        const py=instance.series.priceToCoordinate(hoverAlertPrice);
        if(finite(py)&&py>=4&&py<=s.height-4){
          ctx.save();
          ctx.strokeStyle=isDark?'rgba(203,213,225,.65)':'rgba(19,23,34,.55)';
          ctx.lineWidth=1;
          ctx.setLineDash([4,4]);
          line({x:0,y:py},{x:s.width,y:py});
          ctx.restore();
        }
      }
      ctx.restore();
    }
    root.addEventListener('pointerdown',down,true);root.addEventListener('pointermove',move,true);root.addEventListener('pointerup',up,true);root.addEventListener('pointercancel',abort,true);root.addEventListener('keydown',key,true);root.addEventListener('click',click);
    for(const name of ['click','dblclick'])root.addEventListener(name,native,{capture:true,passive:false});
    const outside=e=>{
      if(trashOpen&&!e.target.closest?.('.cd-trash-wrap')){trashOpen=false;publish(false);}
      if(posOpen&&!e.target.closest?.('.cd-pos-wrap')){posOpen=false;publish(false);}
      if(paMenuOpen&&!e.target.closest?.('.pa-menu-wrap')){paMenuOpen=false;renderAlertLedger(false);}
    };document.addEventListener('pointerdown',outside);
    const blur=()=>{if(mode!=='select'||gesture)cancel();};window.addEventListener('blur',blur);
    const visibility=()=>{if(document.hidden){cancelLater(alertPollTimer);alertPollTimer=null;blur();}else if(hasAlertApi&&!dead&&instance){syncPriceAlerts();}};document.addEventListener('visibilitychange',visibility);
    function livePriceAnchor(){
      const rows=instance?.rows?.length?instance.rows:index.rows;
      if(!instance?.series||!instance?.chart||!rows?.length)return null;
      const last=rows[rows.length-1];
      if(!last||!finite(last.close))return null;
      const rawY=instance.series.priceToCoordinate(last.close);
      if(!finite(rawY))return null;
      const rect=instance.canvas?.getBoundingClientRect?.();
      const offsetTop=finite(rect?.top)?rect.top:0;
      const scaleWidth=Number(instance.chart.priceScale?.('right')?.width?.())||56;
      const height=Math.max(0,(instance.canvas?.clientHeight||0)-(Number(instance.chart.timeScale?.()?.height?.())||26));
      return {y:rawY+offsetTop,scaleWidth,height:height+offsetTop,price:last.close};
    }
    const api={attach,cancel,choose,state,paint,project,action,syncPriceAlerts,renderAlertLedger,livePriceAnchor,openMobileSheet:()=>setMobileSheet(true),closeMobileSheet:()=>setMobileSheet(false),toggleMobileSheet:()=>setMobileSheet(!sheetOpen),isMobileSheetOpen:()=>sheetOpen,destroy(){cancelLater(alertPollTimer);alertPollTimer=null;if(moveRaf&&typeof cancelAnimationFrame==='function'){cancelAnimationFrame(moveRaf);moveRaf=0;}pendingHoverEvent=null;syncNativeListeners(false);axisBtn?.remove?.();toastEl?.remove?.();sheetBackdrop?.remove?.();sheetEl?.remove?.();paHostEl=null;detach();dead=true;strip.remove();root.removeEventListener('pointerdown',down,true);root.removeEventListener('pointermove',move,true);root.removeEventListener('pointerup',up,true);root.removeEventListener('pointercancel',abort,true);root.removeEventListener('keydown',key,true);root.removeEventListener('click',click);for(const name of ['click','dblclick'])root.removeEventListener(name,native,true);document.removeEventListener('pointerdown',outside);window.removeEventListener('blur',blur);document.removeEventListener('visibilitychange',visibility);}};
    publish();return api;
  }
  const api={DataIndex,channelPoints,FIB_LEVELS,fibLevels,positionMetrics,posHandles,distance,decode,duration,measurementText,toolsHTML,railHTML,mobileSheetHTML,filterSheetTools,SHEET_TOOLS,SHEET_CATEGORIES,toolLabels,create,PREFIX,MAX};
  if(typeof module!=='undefined')module.exports=api;
  if(typeof window!=='undefined')window.SpikeChartDrawings=api;
})();
