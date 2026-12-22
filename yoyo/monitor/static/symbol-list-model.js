/* Shared public instrument ordering. Fresh tickers rank first; stale snapshots keep last known volume order instead of collapsing to A-Z. */
(() => {
  'use strict';
  const rawNumber=(q,key)=>q&&q[key]!=null&&q[key]!==''&&Number.isFinite(Number(q[key]))?Number(q[key]):null;
  const number=(q,key,now=Date.now())=>q?.expires_ms>now?rawNumber(q,key):null;
  function rankedSymbols(symbols,quotes,order='default',query='',now=Date.now()){
    const rows=[...new Set(symbols)].filter(s=>s.replace('-USDT-SWAP','').toLowerCase().includes(query.trim().toLowerCase()));
    if(order==='default')return rows;
    const key=order==='volume'?'volume_usdt_24h':'change_24h_percent',direction=order==='losers'?1:-1;
    return rows.sort((a,b)=>{
      const qa=quotes.get(a),qb=quotes.get(b);
      const x=number(qa,key,now),y=number(qb,key,now);
      if(x!==null||y!==null){
        if(x===null||y===null)return x===null?1:-1;
        return direction*(x-y)||a.localeCompare(b);
      }
      const rx=rawNumber(qa,key),ry=rawNumber(qb,key);
      if(rx!==null||ry!==null){
        if(rx===null||ry===null)return rx===null?1:-1;
        return direction*(rx-ry)||a.localeCompare(b);
      }
      return a.localeCompare(b);
    });
  }
  function validateCatalog(data){
    const rows=data?.symbols;
    if(!Array.isArray(rows)||!rows.length||!rows.every(r=>r&&/^[A-Z0-9]{1,32}-USDT-SWAP$/.test(r.symbol))||new Set(rows.map(r=>r.symbol)).size!==rows.length)throw Error('币种列表返回格式不完整');
    return rows;
  }
  const api={rawNumber,number,rankedSymbols,validateCatalog};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else window.SpikeSymbolList=api;
})();
