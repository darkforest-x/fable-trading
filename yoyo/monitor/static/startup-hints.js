/* Start the selected read-only workspace while its code downloads. Responses
 * are single-use, short-lived and never persisted or shared between accounts.
 */
(() => {
  'use strict';
  function initialSymbol(items,pinned=''){
    // A pinned symbol may be an untouched favorite; never warm another coin.
    if(pinned)return (items||[]).find(row=>row.symbol===pinned)?.symbol;
    let best=null,latest=-Infinity;
    for(const row of items||[]){
      const events=Object.values(row.touches||{});if(!events.length)continue;
      const time=Math.max(...events.map(e=>(e?.source==='history'?e.candle_ms:e?.observed_ms)||0));
      if(time>latest||(time===latest&&row.symbol.localeCompare(best)<0)){best=row.symbol;latest=time;}
    }
    return best;
  }
  function paperSymbol(data,params){
    const pinned=params.get('symbol');if(pinned)return /^[A-Z0-9]{1,32}-USDT-SWAP$/.test(pinned)?pinned:null;
    const track=data?.tracks?.[['60','5','v3','v3add','spike','v3lock','allin3','v3add20','live-allin3','live-wick6x3','live-wick6x3mid','live-wick3x3','live-wick6x3hi','live-wick3x3far','live-breadth'].includes(params.get('track'))?params.get('track'):'spike'],id=params.get('trade');
    const rows=[...(track?.open||[]),...(track?.closed||[]),...(track?.latest_funded?[track.latest_funded]:[])].filter(p=>/^[A-Z0-9]{1,32}-USDT-SWAP$/.test(p.symbol)&&[1,-1].includes(p.side)&&Number.isFinite(p.fill_ms)&&p.fill_ms>0&&Number.isFinite(p.entry)&&p.entry>0);
    return (id?rows.find(p=>String(p.id)===id):rows.filter(p=>p.taken===1&&p.notional>0).sort((a,b)=>b.fill_ms-a.fill_ms||b.id-a.id)[0])?.symbol||(id?null:'BTC-USDT-SWAP');
  }
  if(typeof module!=='undefined')module.exports={initialSymbol,paperSymbol};
  if(typeof document==='undefined')return;
  const route=window.location.hash.slice(1).split('?');
  // The home route (empty hash or the retired market alias) is the 1.618 page fixed on BTC 15m (owner 2026-11-05).
  const home=!route[0]||route[0]==='market';
  const params=new URLSearchParams(home?'pane=reclaim&track=spike&period=15m&symbol=BTC-USDT-SWAP':route[1]||''),paper=home||route[0]==='signals'&&params.get('pane')==='reclaim';
  if((route[0]!=='monday-fib'&&!paper)||document.hidden)return;
  let versions={};try{versions=JSON.parse(document.getElementById('asset-versions')?.textContent||'{}');}catch{}
  const slots=new Map();let cancelled=false;
  function start(key,url){
    if(cancelled)return;
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),12000);
    const pending=fetch(url,{priority:'high',cache:'no-store',credentials:'same-origin',signal:controller.signal})
      .then(async response=>{if(!response.ok)return null;return {value:await response.json(),receivedAt:Date.now()};})
      .catch(()=>null).finally(()=>clearTimeout(timeout));
    slots.set(key,{pending,controller,startedAt:Date.now()});return pending;
  }
  function cancel(){cancelled=true;for(const slot of slots.values())slot.controller.abort();slots.clear();}
  function take(key,signal){
    const slot=slots.get(key);if(!slot)return null;slots.delete(key);
    if(Date.now()-slot.startedAt>15000||signal.aborted){slot.controller.abort();return null;}
    const abort=()=>slot.controller.abort();signal.addEventListener('abort',abort,{once:true});
    return slot.pending.finally(()=>signal.removeEventListener('abort',abort));
  }
  window.SpikeStartup={take};
  window.addEventListener('pagehide',cancel,{once:true});
  window.addEventListener('hashchange',()=>{const [view,query]=window.location.hash.slice(1).split('?');const herePaper=!view||view==='market'||view==='signals'&&new URLSearchParams(query||'').get('pane')==='reclaim';if(paper?!herePaper:view!=='monday-fib')cancel();});
  document.addEventListener('visibilitychange',()=>{if(document.hidden)cancel();});
  setTimeout(cancel,15000);
  if(paper){
    // Same account default as monday-reclaim-paper.js route(); the snapshot
    // then carries closed/today records for this account only.
    const track=['60','5','v3','v3add','spike','v3lock','allin3','v3add20','live-allin3','live-wick6x3','live-wick6x3mid','live-wick3x3','live-wick6x3hi','live-wick3x3far','live-breadth'].includes(params.get('track'))?params.get('track'):'spike';
    const snapshot=start('paper-snapshot:'+track,'/api/monday-reclaim-paper?list_period=today&track='+encodeURIComponent(track)+'&compact=1');
    function warmChart(symbol){
      if(!symbol)return;
      const candidate=params.get('period'),period=['1m','2m','3m','5m','15m','1H','4H','12H','1D'].includes(candidate)?candidate:'15m';
      start('levels:'+symbol,'/api/monday-fib/levels?symbol='+encodeURIComponent(symbol));
      start(symbol+'|'+period,'/api/monday-fib/candles?symbol='+encodeURIComponent(symbol)+'&period='+period+'&wait_ms=8000');
    }
    // Pinned markets are already identified before the account is available.
    // A trade bookmark may instead open its historical fill window.
    if(!params.get('trade')){
      if(params.has('symbol')&&params.get('symbol'))warmChart(paperSymbol(null,params));
      else snapshot?.then(packet=>{if(packet)warmChart(paperSymbol(packet.value,params));});
    }
  }else{
    start('monday-snapshot','/api/monday-fib/display')?.then(packet=>{
      const symbol=initialSymbol(packet?.value?.items,params.get('symbol')||'');
      if(!symbol||!/^[A-Z0-9]{1,32}-USDT-SWAP$/.test(symbol))return;
      let period='15m';try{period=window.localStorage.getItem('spike.monday.timeframe')||period;}catch{}
      if(!['1m','5m','15m','30m','1H','4H','1D'].includes(period))period='15m';
      start(symbol+'|'+period,'/api/monday-fib/candles?symbol='+encodeURIComponent(symbol)+'&period='+period+'&wait_ms=8000');
    });
  }
  const critical=['workspace-base.css','workspace-shell.css','workspace-polish.css','workspace-boot.js'];
  const signalsBundle=paper&&Array.isArray(versions.__bundles__?.signals)&&versions.__bundles__.signals.every(n=>typeof versions[n]==='string')?versions.__bundles__.signals:null;
  const page=paper?(signalsBundle||['monday-reclaim-paper.css','reclaim-chart.js','reclaim-watchlist.js','reclaim-analytics.js','reclaim-close.js','monday-reclaim-paper.js','signal-workspace.js']):['monday-fib.css','monday-quick.js','monday-fib.js'];
  const extra=signalsBundle?[]:['public-chart-cache.js','range-chart.js','monday-candle-feed.js','monday-fib-chart.js','monday-list-model.js'];
  const names=[...critical,...page,...extra,'/vision-assets/vendor/lightweight-charts.standalone.production.js'];
  for(const name of names){
    if(typeof versions[name]!=='string')continue;
    const link=document.createElement('link');link.rel='preload';link.as=name.endsWith('.css')?'style':'script';
    if(critical.includes(name))link.fetchPriority='high';
    link.href=(name.startsWith('/')?name:'/static/'+name)+'?v='+versions[name];
    document.head.append(link);
  }
})();
