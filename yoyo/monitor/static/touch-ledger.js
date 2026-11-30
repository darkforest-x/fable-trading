/* Shared 1.618 touch ledger. Only the visible source owns a polling request. */
(() => {
  'use strict';
  const list=typeof module!=='undefined'&&module.exports?require('./monday-list-model.js'):window.SpikeMondayList;
  const rawIcons=(()=>{if(typeof module!=='undefined'&&module.exports){try{return require('./coin-icons.js');}catch{return null;}}return typeof window!=='undefined'?window.SpikeCoinIcons:null;})();
  const icons=rawIcons&&typeof rawIcons.avatar==='function'?rawIcons:null;
  const periods=['1H','4H','12H'];
  const sources={week:'周一',month:'月首周',cloud:'12H 云带',trendline:'1H 突破 4H 趋势线',alarm:'全市场报警',paper:'策略记录'};
  const labels={reclaimed:'已收回',not_reclaimed:'未收回',pending:'待收盘',unavailable:'缺数据'};
  const timeFormat=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  const stampCache=new Map();
  function stamp(ms){
    if(!Number.isFinite(ms)||ms<=0)return '—';
    if(stampCache.has(ms))return stampCache.get(ms);
    const value=timeFormat.format(ms);
    if(stampCache.size>=2048)stampCache.delete(stampCache.keys().next().value);
    stampCache.set(ms,value);
    return value;
  }
  const {esc,price}=list;
  const isCloud=source=>source==='cloud';
  const isAlarm=source=>source==='alarm';
  const glyphs={reclaimed:'✓',not_reclaimed:'×',pending:'◷',checking:'…',unavailable:'–'};
  const meanings={...labels,checking:'核对中'};
  const option=(value,label)=>`<option value="${value}">${label}</option>`;
  function toolbar(){
    return `<label class="tl-select"><select aria-label="触价来源" data-tl-source>${Object.entries(sources).map(([key,name])=>option(key,name)).join('')}</select></label>
      <label class="tl-select tl-periods"><select aria-label="收回周期" data-tl-period>${option('all','全部触价')}${periods.map(p=>option(p,p+' 收回')).join('')}</select></label>
      <label class="tl-select tl-score-filter" hidden><select aria-label="评分筛选" data-tl-score-filter>${option('0.3','评分 > 0.3')}${option('all','全部评分')}</select></label>
      <label class="tl-select tl-trend-kind" hidden><select aria-label="突破类型" data-tl-trend-kind>${option('all','全部 (上破+触达)')}${option('break','仅看上破')}${option('touch','仅看触达')}</select></label>`;
  }
  function bodyHTML(){
    const key=Object.entries(meanings).map(([mark,label])=>`<span><b data-mark="${mark}">${glyphs[mark]}</b> ${label}</span>`).join('');
    return `<div class="tl-key" id="rp-touch-key" hidden>${key}</div>
      <label class="tl-select tl-alarm-batches" data-tl-alarm-field hidden><select aria-label="全市场报警批次" data-tl-alarm-select></select></label>
      <div class="tl-trend-pills" data-tl-trend-pills role="group" aria-label="突破类型快筛" hidden>
        <button type="button" class="tl-trend-pill is-active" data-tl-kind-pill="all" aria-pressed="true"><span>全部</span><small data-tl-count-all></small></button>
        <button type="button" class="tl-trend-pill" data-tl-kind-pill="break" aria-pressed="false"><i class="tl-dot is-break" aria-hidden="true"></i><span>上破</span><small data-tl-count-break></small></button>
        <button type="button" class="tl-trend-pill" data-tl-kind-pill="touch" aria-pressed="false"><i class="tl-dot is-touch" aria-hidden="true"></i><span>触达</span><small data-tl-count-touch></small></button>
      </div>
      <div class="tl-scroll">
        <div class="tl-columns"><span>合约 / 北京时间</span><span class="tl-period-head">${periods.map(period=>`<span>${period}</span>`).join('')}</span><span class="tl-phase-head" hidden>阶段</span><span class="tl-score-head">评分</span><button type="button" class="tl-change-head" data-tl-sort-change="1" title="点击按实时涨跌%排序" aria-label="按实时涨跌%排序" hidden>涨跌%</button><span class="tl-tv-head">TV</span></div>
        <div class="tl-rows"></div><button type="button" class="rp-more" data-tl-more hidden>再显示 50 条</button>
        <p role="status"></p><button type="button" data-tl-retry hidden>重新读取</button>
      </div>`;
  }
  function trendChangePct(row){
    if(Number.isFinite(row?.change_pct))return Number(row.change_pct);
    const isTouch=row?.kind==='touch';
    const ref=isTouch&&Number.isFinite(row?.high)&&row.high>0?Number(row.high):Number(row?.close);
    const cur=Number(row?.current_price);
    if(Number.isFinite(cur)&&cur>0&&Number.isFinite(ref)&&ref>0)return (cur/ref-1)*100;
    return null;
  }
  function formatPct(pct){
    if(!Number.isFinite(pct))return '—';
    const sign=pct>0.0005?'+':pct<-0.0005?'':'';
    return sign+pct.toFixed(2)+'%';
  }
  const eventTime=row=>row.candle_ms??row.occurred_ms??row.observed_ms;
  const rowKey=(row,source)=>isAlarm(source)?row.symbol:isCloud(source)?row.id:row.event_id;
  const rowSortKey=row=>String(row.event_id??row.id??row.symbol??'');
  const compareTime=(a,b,sort,timeOf)=>{
    const at=timeOf(a),bt=timeOf(b);
    if(at==null||bt==null)return at==null?(bt==null?0:1):-1;
    return (sort==='time_asc'?1:-1)*(at-bt);
  };
  const compareChange=(a,b,sort)=>{
    if(sort!=='change_desc'&&sort!=='change_asc')return 0;
    const ca=trendChangePct(a),cb=trendChangePct(b);
    if(ca===null||cb===null)return ca===null?(cb===null?0:1):-1;
    return (sort==='change_asc'?1:-1)*(ca-cb);
  };
  function finiteScore(row,scores){
    if(Number.isFinite(row?.score))return row.score;
    const value=scores?.get?.(row?.event_id);
    return Number.isFinite(value)?value:null;
  }
  const isTrendItem=row=>Boolean(row&&(row.kind==='break'||row.kind==='touch'||(Number.isFinite(row.a_ms)&&Number.isFinite(row.b_ms))));
  function dedupeTrendRows(items){
    if(!Array.isArray(items)||items.length<=1)return items||[];
    const bySymbol=new Map();
    for(const row of items){
      if(!row||typeof row.symbol!=='string')continue;
      const sym=row.symbol,isTouch=row.kind==='touch';
      let g=bySymbol.get(sym);
      if(!g){
        g={primary:row,count:1,breaks:isTouch?0:1,touches:isTouch?1:0,eventIds:row.event_id?[row.event_id]:[],events:[row]};
        bySymbol.set(sym,g);
      }else{
        g.count++;
        if(isTouch)g.touches++;else g.breaks++;
        if(row.event_id)g.eventIds.push(row.event_id);
        g.events.push(row);
        const p=g.primary,pt=p.confirmed_ms??p.candle_ms??0,rt=row.confirmed_ms??row.candle_ms??0;
        if(rt>pt||(rt===pt&&p.kind==='touch'&&!isTouch))g.primary=row;
      }
    }
    if(bySymbol.size===items.length)return items;
    const out=[];
    for(const g of bySymbol.values()){
      if(g.count>1){
        const ordered=g.events.slice().sort((a,b)=>((b.confirmed_ms??b.candle_ms??0)-(a.confirmed_ms??a.candle_ms??0))||(a.kind==='touch'&&b.kind!=='touch'?1:-1));
        out.push({...g.primary,repeat_count:g.count,break_count:g.breaks,touch_count:g.touches,merged_event_ids:g.eventIds,merged_events:ordered.slice(0,6)});
      }else out.push(g.primary);
    }
    return out;
  }
  function resolveTrendSelection(rawItems,deduped,selectedId){
    if(!selectedId)return null;
    const group=deduped.find(row=>row.event_id===selectedId||(Array.isArray(row.merged_event_ids)&&row.merged_event_ids.includes(selectedId)));
    const exact=Array.isArray(rawItems)?rawItems.find(row=>row.event_id===selectedId):null;
    if(group&&exact&&exact.event_id!==group.event_id){
      return group.repeat_count>1?{...exact,repeat_count:group.repeat_count,break_count:group.break_count,touch_count:group.touch_count,merged_event_ids:group.merged_event_ids,merged_events:group.merged_events}:exact;
    }
    return group||exact||null;
  }
  function selectRows(items,query,period,sort,scores,timeOf=eventTime,minScore=null,trendKind='all'){
    const q=query.trim().toUpperCase();
    const ranked=row=>finiteScore(row,scores)??-Infinity;
    const minCut=Number.isFinite(minScore)?minScore:null;
    const kindFilter=trendKind==='break'||trendKind==='touch'?trendKind:'all';
    const filtered=items.filter(row=>(!q||row.symbol.includes(q))&&(period==='all'||!row.reclaims||row.reclaims?.[period]?.status==='reclaimed')&&(minCut===null||ranked(row)>minCut)&&(kindFilter==='all'||(row.kind==='touch'?'touch':'break')===kindFilter));
    const pool=filtered.length>1&&isTrendItem(filtered[0])?dedupeTrendRows(filtered):filtered;
    return pool.sort((a,b)=>(sort==='score'?ranked(b)-ranked(a):0)||compareChange(a,b,sort)||compareTime(a,b,sort,timeOf)||rowSortKey(a).localeCompare(rowSortKey(b)));
  }
  function rowHTML(row,{source,period,chartPeriod,selected,platform,score}){
    const trend=source==='trendline',cloud=isCloud(source),alarm=isAlarm(source),id=rowKey(row,source),coin=row.symbol.replace(/-USDT-SWAP$/,'');
    const upper=cloud?row.side===-1:row.side==='upper';
    const isTouch=trend&&row.kind==='touch';
    const is5mTouch=isTouch&&(row.timeframe==='5m'||(Number.isFinite(row.confirmed_ms)&&Number.isFinite(row.candle_ms)&&row.confirmed_ms-row.candle_ms===300000));
    const tvPeriod=trend?(is5mTouch?'5m':'1H'):cloud?'12H':period==='all'?chartPeriod:period;
    const href=list.tradingViewURL(row.symbol,platform,tvPeriod),when=alarm?(row.candle_ms??row.observed_ms):cloud||trend?row.confirmed_ms:eventTime(row);
    const states=cloud||alarm||trend?[]:periods.map(p=>{
      const value=row.reclaims?.[p],status=value?.status||'unavailable';
      const mark=status==='pending'&&value.reason!=='candle_not_closed'?'checking':status;
      const description=p+' '+(meanings[mark]||meanings.unavailable);
      const detail=Number.isFinite(value?.close)?description+' · 收盘 '+price(value.close):description;
      return {mark,description,detail};
    });
    const trendPrice=isTouch&&Number.isFinite(row.high)?row.high:row.close;
    const changePct=trend?trendChangePct(row):null;
    const pctText=trend&&changePct!==null?formatPct(changePct):'—';
    const pctTone=changePct===null?'flat':changePct>0.0005?'up':changePct<-0.0005?'down':'flat';
    const curPriceText=trend&&Number.isFinite(row.current_price)?price(row.current_price):'';
    const trendPriceText=trend?price(trendPrice):'';
    const displayPriceText=trend?(curPriceText||trendPriceText):'';
    const side=trend?(isTouch?'触达':'上破'):upper?'上轨':'下轨',active=String(id)===String(selected),level=price(cloud?row.entry:row.level);
    const hasScore=Number.isFinite(score), scoreNum=hasScore?score.toFixed(4):'', scoreText=hasScore?'评分 '+scoreNum:'';
    const actualPrice=alarm?price(row.price):'';
    const phase=alarm?({trigger:'触发时',later:'后续',unknown:'未知'}[row.member_phase]||'未知'):'';
    const rowName=trend?[coin,isTouch?(is5mTouch?'5m 触达 4H 下降压力线':'1H 触达 4H 下降压力线'):'1H 收盘上破 4H 下降压力线',stamp(when)+' 北京',(isTouch?'触达 ':'收盘 ')+trendPriceText,'线价 '+level,curPriceText?'现价 '+curPriceText:'',changePct!==null?'涨跌 '+pctText:''].filter(Boolean).join('，'):[coin,side,alarm?'全市场报警成员':'触价 '+level,alarm&&actualPrice!=='—'?'实际触价 '+actualPrice:'',alarm?'成员阶段 '+phase:'',alarm?'成员触价时间 '+stamp(when):'',alarm?'报警时间 '+stamp(row.alert_ms):stamp(when),scoreText,...states.map(s=>s.description)].filter(Boolean).join('，');
    const avatar=icons?icons.avatar(coin,'tl-avatar rp-avatar'):'';
    if(trend)return `<article class="tl-row" data-key="${esc(id)}" data-selected="${active}">
      <button class="tl-pick" type="button" data-tl-pick="${esc(id)}" aria-label="查看图表，${esc(rowName)}" aria-pressed="${active}"></button>
      <div class="tl-trend-content">
        <span class="tl-pair">${avatar}<span class="tl-pair-body"><span class="tl-name"><a class="tl-tv tl-coin-link" tabindex="-1" href="${esc(href)}" ${href.startsWith('https:')?'target="_blank" rel="noopener noreferrer"':''} aria-label="在 TradingView 打开 ${esc(coin)} ${esc(tvPeriod)}"><strong>${esc(coin)}</strong><span aria-hidden="true">↗</span></a><span class="tl-side" data-side="${isTouch?'touch':'lower'}">${isTouch?'触达':'上破'}</span></span><small class="tl-time">${esc(stamp(when))}</small></span></span>
        <span class="tl-price tl-trend-price" title="${curPriceText?'现价 '+esc(curPriceText)+' · ':''}${isTouch?'触达价':'突破收盘'} ${esc(trendPriceText)} · 4H 线价 ${esc(level)}"><b>${esc(displayPriceText)}</b><small>${esc(level)}</small></span>
        <span class="tl-trend-pct" data-tone="${pctTone}" title="${curPriceText?'现价 '+esc(curPriceText)+' · ':''}较${isTouch?'触达':'突破'}价 ${esc(pctText)}">${esc(pctText)}</span>
      </div>
    </article>`;
    const memberTimeSource=row.candle_ms!=null?'触价 K 线开盘时间':row.observed_ms!=null?'实际观察时间':'成员触价时间缺失';
    return `<article class="tl-row" data-key="${esc(id)}" data-selected="${active}">
      <button class="tl-pick" type="button" data-tl-pick="${esc(id)}" aria-label="查看图表，${esc(rowName)}" aria-pressed="${active}">
        <span class="tl-pair">${avatar}<span class="tl-pair-body"><span class="tl-name"><strong>${esc(coin)}</strong><span class="tl-side" data-side="${upper?'upper':'lower'}">${cloud?(upper?'做空':'做多'):side}</span></span><small class="tl-time"${alarm?` title="成员触价时间来源：${esc(memberTimeSource)}；报警批次时间：${esc(stamp(row.alert_ms))}"`:''}>${esc(stamp(when))}</small></span></span>
        ${cloud||alarm||trend?'':`<span class="tl-marks">${states.map(s=>`<span data-mark="${esc(s.mark)}" title="${esc(s.detail)}">${glyphs[s.mark]||glyphs.unavailable}</span>`).join('')}</span>`}
        ${alarm?`<span class="tl-phase" data-phase="${esc(row.member_phase||'unknown')}" title="真实报警批次 ${esc(row.alert_id)} · 成员${esc(phase)}">${phase}</span>`:source==='month'?'':cloud?`<b class="tl-price">${esc(level)}</b>`:`<span class="tl-score${hasScore&&score>0.5?' is-high':''}" title="${row.score_basis==='pre_touch'?'触价前分':row.score_basis==='touch_close'?'5m 收盘分':'事件评分'}">${hasScore?`<b>${scoreNum}</b>`:'<em>—</em>'}</span>`}
        ${alarm?`<span class="tl-alarm-val"><span class="tl-score${hasScore&&score>0.5?' is-high':''}" title="${row.score_basis==='pre_touch'?'触价前分':row.score_basis==='touch_close'?'5m 收盘分':'模型评分'} · 1.618 价 ${esc(level)}">${hasScore?`<b>${scoreNum}</b>`:'<em>—</em>'}</span><small class="tl-alarm-level" title="1.618 价 ${esc(level)} · 实际触价 ${esc(actualPrice)}">${esc(level)}</small></span>`:''}
      </button>
      <a class="tl-tv" href="${esc(href)}" ${href.startsWith('https:')?'target="_blank" rel="noopener"':''}
         aria-label="在 TradingView 打开 ${esc(coin)} ${esc(tvPeriod)}" title="TradingView · ${esc(coin)} ${esc(tvPeriod)}">
         <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 3h4v4m0-4L7 9M7 4H4a1 1 0 0 0-1 1v7a1 1 0 0 0 1 1h7a1 1 0 0 0 1-1V9"/></svg>
      </a>
    </article>`;
  }

  function rowSignature(row,{source,period,chartPeriod,platform,score}){
    const key=rowKey(row,source),tvPeriod=isCloud(source)?'12H':period==='all'?chartPeriod:period;
    const common=[source,key,row.symbol,row.side,platform,tvPeriod];
    if(source==='trendline')return JSON.stringify([source,key,row.symbol,platform,row.kind||'break',row.timeframe||'',row.high??null,row.level,row.close,row.confirmed_ms,row.current_price??null,trendChangePct(row),row.repeat_count??1]);
    if(isCloud(source))return JSON.stringify([...common,row.entry,row.confirmed_ms]);
    if(isAlarm(source))return JSON.stringify([...common,row.level,row.price,row.candle_ms,row.observed_ms,row.alert_ms,row.alert_id,row.member_phase,row.score_basis??null,score??null]);
    return JSON.stringify([...common,row.level,row.candle_ms,row.occurred_ms,row.observed_ms,row.score_basis,score,
      periods.map(p=>{const value=row.reclaims?.[p];return [value?.status,value?.reason,value?.close];})]);
  }

  async function readPage(path,params,signal){
    const response=await fetch(path+'?'+params,{signal,credentials:'same-origin',cache:'no-store'});
    if(!response.ok)throw Error('读取失败');
    const page=await response.json();
    if(!Array.isArray(page.items))throw Error('数据格式异常');
    return page;
  }

  async function readTrendline(signal){
    const page=await readPage('/api/trendline-breaks',new URLSearchParams(),signal);
    if(!page.items.every(row=>row&&typeof row.event_id==='string'&&typeof row.symbol==='string'&&[row.confirmed_ms,row.candle_ms,row.close,row.level,row.a_ms,row.a_price,row.b_ms,row.b_price].every(Number.isFinite)))throw Error('突破记录格式异常');
    if(typeof window!=='undefined'&&window.location&&page.items.length&&page.items.every(row=>!Number.isFinite(row.current_price))){
      try{
        const fib=await fetch('/api/monday-fib?compact=true',{signal,credentials:'same-origin',cache:'no-store'});
        if(fib?.ok){
          const body=await fib.json();
          if(Array.isArray(body?.items)){
            const quotes=new Map(body.items.filter(r=>r&&typeof r.symbol==='string'&&Number.isFinite(r.price)&&r.price>0).map(r=>[r.symbol,Number(r.price)]));
            for(const row of page.items){
              if(!Number.isFinite(row.current_price)&&quotes.has(row.symbol)){
                row.current_price=quotes.get(row.symbol);
                const pct=trendChangePct(row);
                if(pct!==null)row.change_pct=Number(pct.toFixed(4));
              }
            }
          }
        }
      }catch{}
    }
    return page;
  }
  function trendStatus(page,count,filtered,trendKind='all',uniqueTotal=null){
    const c=page.coverage||{},span=page.lookback_days?'近 '+page.lookback_days+' 天':'近期';
    const kindTag=trendKind==='break'?'仅看上破':trendKind==='touch'?'仅看触达':'';
    const rawTotal=Array.isArray(page.items)?page.items.length:count;
    const total=Number.isFinite(uniqueTotal)?uniqueTotal:rawTotal;
    const countText=kindTag&&total>count?`${count}/${total}`:String(count);
    const checked=c.symbols_total?'已核对 '+(c.covered??0)+'/'+c.symbols_total+' 个合约':'';
    const coverage=[checked,c.gap_symbols?'有缺口 '+c.gap_symbols+' 个':'',c.insufficient_history?'历史较短 '+c.insufficient_history+' 个':'',c.errors?'读取失败 '+c.errors+' 个':''].filter(Boolean).join(' · ');
    const status={warming:'正在准备行情',running:'正在核对行情',scanning:'正在核对行情',partial:'部分行情待补齐',degraded:'部分行情待补齐',stopped:'监控已停止'}[page.state]||'';
    let label;
    if(count)label=[span,kindTag,countText+' 条'].filter(Boolean).join(' · ');
    else if(filtered)label='当前筛选无匹配';
    else if(page.state==='ready')label=span+'没有仍有效的突破';
    else label=c.covered?'已核对范围内暂无突破':'尚无可核实的突破记录';
    return [label,status,coverage].filter(Boolean).join(' · ');
  }
  async function readTouches({source,month,week},signal){
    const params=new URLSearchParams({kind:source==='month'?'month_first_week':'monday',limit:'1000'});
    if(source==='month'&&month)params.set('month',month);
    if(source==='week'&&week)params.set('week',week);
    let page=await readPage('/api/touch-reclaims',params,signal);
    const items=page.items.slice(),visited=new Set();
    params.set(source==='month'?'month':'week',page.period);
    while(page.truncated){
      const cursor=page.next_cursor;
      if(!cursor||visited.has(cursor))throw Error('分页游标异常');
      visited.add(cursor);
      params.set('after',cursor);
      page=await readPage('/api/touch-reclaims',params,signal);
      items.push(...page.items);
    }
    return {...page,items};
  }

  async function readCloud({q,sort,selected},target,signal){
    const params=new URLSearchParams({scope:'all',search:q,sort:sort==='time_asc'?'oldest':'newest'});
    if(selected){params.set('signal_id',String(selected));params.set('exact','1');}
    const items=[];
    let page;
    do{
      params.set('offset',String(items.length));
      params.set('limit',String(Math.min(target-items.length,1000)));
      page=await readPage('/api/cloud-signals',params,signal);
      items.push(...page.items);
    }while(page.items.length&&items.length<Math.min(target,page.total));
    const selectedRow=page.selected||null;
    if(selectedRow&&!items.some(row=>row.id===selectedRow.id))items.push(selectedRow);
    return {...page,selected:selectedRow,items};
  }
  function normalizedAlertId(value){
    if(Number.isSafeInteger(value)&&value>0)return value;
    if(typeof value==='string'&&/^[1-9]\d*$/.test(value)){
      const parsed=Number(value);if(Number.isSafeInteger(parsed))return parsed;
    }
    return null;
  }
  function alertHistoryPacket(value){
    const parser=typeof module!=='undefined'&&module.exports?require('./spike-alarm.js').historyPacket:window.SpikeAlarm?.historyPacket;
    if(typeof parser!=='function')throw Error('报警数据校验不可用');
    return parser(value);
  }
  function alarmRows(alert){
    if(!alert||alert.test)return [];
    const triggerSymbols=Array.isArray(alert.trigger_symbols)&&alert.trigger_symbols.length===alert.trigger_n&&new Set(alert.trigger_symbols).size===alert.trigger_symbols.length?new Set(alert.trigger_symbols):null;
    return alert.symbols.map(symbol=>{
      const detail=alert.member_details?.[symbol]||null;
      const member_phase=!triggerSymbols?'unknown':triggerSymbols.has(symbol)?'trigger':'later';
      const row={alert_id:alert.id,symbol,side:alert.side,level:detail?.level??null,price:detail?.price??null,
        candle_ms:detail?.candle_ms??null,observed_ms:detail?.observed_ms??null,alert_ms:alert.last_ms,first_ms:alert.first_ms,
        trigger_n:alert.trigger_n,n:alert.n,member_phase};
      if(Number.isFinite(detail?.score)){
        row.score=detail.score;
        if(detail.score_basis==='pre_touch'||detail.score_basis==='touch_close')row.score_basis=detail.score_basis;
      }
      return row;
    }).sort((a,b)=>(eventTime(a)??Infinity)-(eventTime(b)??Infinity)||a.symbol.localeCompare(b.symbol));
  }
  async function readAlarms(alertId,signal){
    const supplied=alertId!==undefined&&alertId!==null&&alertId!=='';
    const requested=normalizedAlertId(alertId),invalidRequested=supplied&&requested===null;
    const path=requested===null?'/api/spike-alerts':'/api/spike-alerts?alert_id='+encodeURIComponent(requested);
    const response=await fetch(path,{signal,credentials:'same-origin',cache:'no-store'});
    if(!response.ok)throw Error('读取全市场报警失败');
    let page;
    try{page=alertHistoryPacket(await response.json());}catch{throw Error('报警数据格式异常');}
    const recent=(page.alerts||[]).filter(row=>!row.test);
    const byId=new Map(recent.map(row=>[row.id,row]));
    if(page.selected&&!page.selected.test)byId.set(page.selected.id,page.selected);
    const batches=[...byId.values()].sort((a,b)=>b.id-a.id);
    let selected=null;
    if(!invalidRequested){
      selected=requested===null?batches[0]||null:
        page.selected?.id===requested&&!page.selected.test?page.selected:byId.get(requested)||null;
    }
    const unresolved=invalidRequested||(requested!==null&&!selected);
    const items=alarmRows(selected);
    return {alerts:recent,batches,selected,items,total:items.length,requestedId:supplied?(requested??alertId):null,unresolved,explicit:requested!==null};
  }
  function create({host,controls,onSource,onPeriod,onScoreFilter,onTrendKind,onSort,onPick,onCount,onSelection,onAlarmSelect,onAlarmData,onAlarmError,platform}){
    const scroll=host.querySelector('.tl-scroll'),rows=host.querySelector('.tl-rows'),status=host.querySelector('[role=status]'),more=host.querySelector('[data-tl-more]'),retry=host.querySelector('[data-tl-retry]');
    const sourceSelect=controls.querySelector('[data-tl-source]'),periodSelect=controls.querySelector('[data-tl-period]'),scoreFilterSelect=controls.querySelector('[data-tl-score-filter]'),trendKindSelect=controls.querySelector('[data-tl-trend-kind]');
    const periodField=controls.querySelector('.tl-periods'),scoreFilterField=controls.querySelector('.tl-score-filter'),trendKindField=controls.querySelector('.tl-trend-kind'),periodHead=host.querySelector('.tl-period-head'),phaseHead=host.querySelector('.tl-phase-head'),scoreHead=host.querySelector('.tl-score-head'),changeHead=host.querySelector('.tl-change-head');
    const alarmField=host.querySelector('[data-tl-alarm-field]'),alarmSelect=host.querySelector('[data-tl-alarm-select]');
    const trendPills=host.querySelector('[data-tl-trend-pills]'),countAllEl=host.querySelector('[data-tl-count-all]'),countBreakEl=host.querySelector('[data-tl-count-break]'),countTouchEl=host.querySelector('[data-tl-count-touch]');
    const keyButton=controls.querySelector('[data-tl-key]'),keyPanel=host.querySelector('.tl-key');
    let context=null,queryKey='',controller=null,requestTimeout=null,timer=null,generation=0,dataset=null,problem='',shown=50,lastMarkup='',lastBatchMarkup='',lastBatchSignature='',lastAlarmDataKey='',queuedRefresh=false,rowIndex=new Map(),rowMarkupCache=new Map(),lastCount=Symbol('unset'),lastSelected='',pendingSelectionScroll='';
    const setProperty=(node,key,value)=>{if(node&&node[key]!==value)node[key]=value;};
    const setText=(node,value)=>{if(node&&node.textContent!==value)node.textContent=value;};
    function cancel(){generation++;clearTimeout(timer);clearTimeout(requestTimeout);requestTimeout=null;controller?.abort();controller=null;queuedRefresh=false;}
    function notifyAlarmData(page,requestedId){
      const alert=page?.selected||null,items=page?.items||[],batches=page?.batches||[];
      const snapshot=JSON.stringify([alert?.id??null,alert?.first_ms??null,alert?.last_ms??null,alert?.ack_ms??null,alert?.side??null,
        alert?.trigger_n??null,alert?.trigger_symbols??null,alert?.n??null,alert?.complete??null,alert?.telegram??null,alert?.bark??null,
        items.map(row=>[row.symbol,row.level,row.price,row.candle_ms,row.observed_ms,row.member_phase,row.score??null,row.score_basis??null]),
        alert?null:requestedId,batches.map(row=>[row.id,row.first_ms,row.last_ms,row.ack_ms,row.side,row.trigger_n,row.trigger_symbols,row.n,row.symbols,row.complete,row.telegram,row.bark,
          Object.entries(row.member_details||{}).map(([symbol,detail])=>[symbol,detail.level,detail.price,detail.candle_ms,detail.observed_ms,detail.score??null,detail.score_basis??null])])]);
      if(snapshot===lastAlarmDataKey)return;
      lastAlarmDataKey=snapshot;
      onAlarmData?.(alert,items,requestedId,batches);
    }
    function paintAlarmSelect(){
      if(!alarmSelect)return;
      const batches=dataset?.batches||[];
      const selectedId=dataset?.selected?.id;
      const requested=context?.alertId;
      const missing=dataset?.unresolved&&requested!==undefined&&requested!==null&&requested!=='';
      const signature=JSON.stringify([dataset!==null,missing?requested:null,batches.map(alert=>[alert.id,alert.last_ms,alert.side,alert.trigger_n,alert.n,alert.complete])]);
      const value=String(selectedId??(missing?requested:''));
      if(signature===lastBatchSignature){setProperty(alarmSelect,'value',value);return;}
      const options=[];
      if(missing)options.push(`<option value="${esc(requested)}" disabled>报警 ${esc(requested)} · 不存在</option>`);
      for(const alert of batches){
        const side=alert.side==='upper'?'上轨':'下轨';
        const phase=alert.complete?'': ' · 进行中';
        options.push(`<option value="${alert.id}">${esc(stamp(alert.last_ms))} · ${side} · 触发${alert.trigger_n} / 共${alert.n}${phase}</option>`);
      }
      if(!options.length)options.push(`<option value="">${dataset?'暂无真实报警批次':'正在读取报警…'}</option>`);
      const markup=options.join('');
      if(markup!==lastBatchMarkup){alarmSelect.innerHTML=markup;lastBatchMarkup=markup;}
      lastBatchSignature=signature;
      setProperty(alarmSelect,'value',value);
    }
    function rowMarkup(row,options){
      const key=String(rowKey(row,options.source)),cacheKey=options.source+'\u0000'+key,signature=rowSignature(row,options);
      let cached=rowMarkupCache.get(cacheKey);
      if(!cached||cached.signature!==signature){
        cached={signature,html:rowHTML(row,{...options,selected:null})};
        rowMarkupCache.set(cacheKey,cached);
      }
      return {key,signature,html:cached.html,selected:key===String(options.selected)};
    }
    function selectedMarkup(html,selected){
      const value=String(selected);
      return html.replace(/data-selected="(?:true|false)"/,`data-selected="${value}"`)
        .replace(/aria-pressed="(?:true|false)"/,`aria-pressed="${value}"`);
    }
    function createRow(html){
      const owner=rows.ownerDocument||document;
      if(typeof owner?.createElement!=='function')return null;
      const template=owner.createElement('template');
      template.innerHTML=html;
      return template.content?.firstElementChild||null;
    }
    function markSelected(row,selected){
      const value=String(selected);
      if(row.dataset.selected!==value)row.setAttribute('data-selected',value);
      const button=row.querySelector('.tl-pick');
      if(button&&button.getAttribute('aria-pressed')!==value)button.setAttribute('aria-pressed',value);
    }
    function reconcileRows(rendered){
      const owner=rows.ownerDocument||document;
      if(typeof owner?.createElement!=='function'||typeof rows.insertBefore!=='function'||!rows.children){
        const markup=rendered.map(row=>selectedMarkup(row.html,row.selected)).join('');
        if(markup!==lastMarkup){rows.innerHTML=markup;lastMarkup=markup;}
        return new Map(Array.from(rows.children||[]).map(row=>[row.dataset.key,row]));
      }

      const oldNodes=Array.from(rows.children),oldByKey=new Map(oldNodes.map(row=>[row.dataset.key,row]));
      const desiredNodes=[],entries=[],nodeByKey=new Map();
      for(const item of rendered){
        let row=oldByKey.get(item.key);
        let needsContent=false,fresh=null;
        if(row){
          if(row.__tlSignature!==item.signature){
            fresh=createRow(item.html);needsContent=!!fresh;
          }
        }else{
          row=createRow(selectedMarkup(item.html,item.selected));
          if(row)row.__tlSignature=item.signature;
        }
        if(!row)continue;
        entries.push({item,row,needsContent,fresh});desiredNodes.push(row);nodeByKey.set(item.key,row);
      }
      const desiredKeys=new Set(entries.map(entry=>entry.item.key));
      const oldOrder=oldNodes.map(row=>row.dataset.key),desiredOrder=entries.map(entry=>entry.item.key);
      const structuralChanged=oldOrder.length!==desiredOrder.length||oldOrder.some((key,index)=>key!==desiredOrder[index]);
      const contentChanged=entries.some(entry=>entry.needsContent);
      const selectionChanged=entries.some(entry=>entry.needsContent||entry.row.dataset.selected!==String(entry.item.selected));
      if(!structuralChanged&&!contentChanged&&!selectionChanged)return nodeByKey;
      const focus=document.activeElement,focusedRow=focus?.closest?.('.tl-row');
      const focusKey=focusedRow?.parentNode===rows?focusedRow.dataset.key:null;
      const focusAction=focus?.closest?.('.tl-tv')?'.tl-tv':'.tl-pick';
      const layoutChanged=structuralChanged||contentChanged;
      const top=layoutChanged?scroll.scrollTop:0;
      const edge=layoutChanged?scroll.getBoundingClientRect().top:0;
      const anchor=layoutChanged&&top>1?oldNodes.find(row=>row.getBoundingClientRect().bottom>edge):null;
      const anchorKey=anchor?.dataset.key,offset=anchor?anchor.getBoundingClientRect().top-edge:0;

      for(const entry of entries){
        if(entry.needsContent){entry.row.innerHTML=entry.fresh.innerHTML;entry.row.__tlSignature=entry.item.signature;}
        if(entry.needsContent||entry.row.dataset.selected!==String(entry.item.selected))markSelected(entry.row,entry.item.selected);
      }
      for(const row of oldNodes)if(!desiredKeys.has(row.dataset.key))rows.removeChild(row);
      let cursor=rows.firstElementChild||rows.children[0]||null;
      for(const row of desiredNodes){
        if(row===cursor)cursor=cursor.nextElementSibling;
        else rows.insertBefore(row,cursor);
      }

      if(focusKey){
        const row=nodeByKey.get(focusKey),action=row?.querySelector(focusAction);
        const stillFocused=focus&&document.activeElement===focus&&focus.closest?.('.tl-row')===row&&row?.parentNode===rows;
        if(action&&!stillFocused)action.focus({preventScroll:true});
      }
      if(layoutChanged){
        const current=anchorKey&&nodeByKey.get(anchorKey);
        if(current)scroll.scrollTop+=current.getBoundingClientRect().top-edge-offset;
        else scroll.scrollTop=top;
      }
      return nodeByKey;
    }
    async function load(target=shown){
      if(!context||document.hidden)return;
      if(controller){if(isAlarm(context.source))queuedRefresh=true;return;}
      clearTimeout(timer);
      const request=new AbortController(),epoch=generation,cloud=isCloud(context.source),alarm=isAlarm(context.source);
      const timeout=requestTimeout=setTimeout(()=>request.abort(),20000);
      controller=request;more.disabled=true;
      try{
        const page=context.source==='trendline'?await readTrendline(request.signal):cloud?await readCloud(context,target,request.signal):alarm?await readAlarms(context.alertId,request.signal):await readTouches(context,request.signal);
        if(epoch!==generation)return;
        dataset=page;
        if(context.source==='trendline'&&context.selected){
          const deduped=dedupeTrendRows(page.items||[]);
          onSelection?.(resolveTrendSelection(page.items,deduped,context.selected),context,page.state);
        }
        if(cloud&&context.selected&&page.selected?.id===context.selected)onSelection?.(page.selected,context);
        if(alarm)notifyAlarmData(page,page.requestedId);
        if(cloud)shown=target;
        problem='';
      }catch(err){
        if(epoch===generation){
          const message=err.message||'网络异常';
          problem=request.signal.aborted?'读取超时':alarm&&!/报警|读取/.test(message)?'网络异常，请重试':message;
          if(alarm&&!dataset){lastAlarmDataKey='';onAlarmError?.(normalizedAlertId(context.alertId)??context.alertId??null,problem);}
        }
      }finally{
        clearTimeout(timeout);
        if(requestTimeout===timeout)requestTimeout=null;
        if(epoch===generation){
          controller=null;
          paint();
          if(queuedRefresh){queuedRefresh=false;timer=setTimeout(load,0);}
          else if(context.source==='trendline')timer=setTimeout(load,15000);
          else if(cloud)timer=setTimeout(load,60000);
          else if(alarm){
            const current=dataset?.selected;
            if(current&&!current.complete)timer=setTimeout(load,15000);
          }else timer=setTimeout(load,15000);
        }
      }
    }
    function paint(){
      if(!context)return;
      const {source,q,period,sort,chartPeriod,selected,scores,minScore,trendKind}=context,cloud=isCloud(source),alarm=isAlarm(source);
      setProperty(alarmField,'hidden',!alarm);
      if(alarm)paintAlarmSelect();
      const activeMinScore=source==='week'&&Number.isFinite(minScore)?minScore:null;
      const activeTrendKind=source==='trendline'&&(trendKind==='break'||trendKind==='touch')?trendKind:'all';
      let trendUniqueTotal=null;
      if(source==='trendline'){
        const rawItems=dataset?.items||[],qUp=q.trim().toUpperCase();
        const qItems=qUp?rawItems.filter(r=>r.symbol.includes(qUp)):rawItems;
        const allDedup=dedupeTrendRows(qItems);
        trendUniqueTotal=allDedup.length;
        if(trendPills){
          const breakDedup=dedupeTrendRows(qItems.filter(r=>r.kind!=='touch'));
          const touchDedup=dedupeTrendRows(qItems.filter(r=>r.kind==='touch'));
          setText(countAllEl,dataset?String(allDedup.length):'');
          setText(countBreakEl,dataset?String(breakDedup.length):'');
          setText(countTouchEl,dataset?String(touchDedup.length):'');
          const pillBtns=trendPills.querySelectorAll?.('[data-tl-kind-pill]')||[];
          for(const btn of pillBtns){
            const isAct=btn.dataset?.tlKindPill===activeTrendKind||btn.getAttribute?.('data-tl-kind-pill')===activeTrendKind;
            btn.classList?.toggle?.('is-active',isAct);
            btn.setAttribute?.('aria-pressed',String(isAct));
          }
        }
      }
      const found=cloud?dataset?.items||[]:selectRows(dataset?.items||[],q,period,sort,scores,source==='trendline'?row=>row.confirmed_ms:eventTime,activeMinScore,activeTrendKind),visible=found.slice(0,shown);
      // A deep-linked/selected event remains available while its existing
      // query filters stay intact. Keep it as one additional row if needed.
      const mergedMatch=source==='trendline'&&selected?found.find(row=>row.event_id===selected||(Array.isArray(row.merged_event_ids)&&row.merged_event_ids.includes(selected))):null;
      const effectiveSelected=mergedMatch?mergedMatch.event_id:selected;
      const selectedRow=cloud&&selected
        ?dataset?.selected||dataset?.items?.find(row=>String(row.id)===String(selected))
        :alarm&&selected?(dataset?.items||[]).find(row=>String(row.symbol)===String(selected))
        :mergedMatch?mergedMatch
        :!cloud&&!alarm&&['week','month','trendline'].includes(source)&&selected?(dataset?.items||[]).find(row=>row.event_id===selected):null;
      if(selectedRow&&!visible.some(row=>String(rowKey(row,source))===String(rowKey(selectedRow,source))||row.symbol===selectedRow.symbol&&source==='trendline'))visible.push(selectedRow);
      const rendered=visible.map(row=>rowMarkup(row,{source,period,chartPeriod,selected:effectiveSelected,platform,score:finiteScore(row,scores)}));
      rowIndex=new Map(visible.map(row=>[String(rowKey(row,source)),row]));
      const rowNodes=reconcileRows(rendered);
      if(pendingSelectionScroll&&pendingSelectionScroll===String(selectedRow?rowKey(selectedRow,source):'')){
        const selectedNode=rowNodes.get(pendingSelectionScroll);
        if(selectedNode){const box=selectedNode.getBoundingClientRect(),viewport=scroll.getBoundingClientRect();
          if(box.top<viewport.top||box.bottom>viewport.bottom)scroll.scrollTop+=box.top-viewport.top-(scroll.clientHeight-box.height)/2;
          pendingSelectionScroll='';
        }
      }
      const count=cloud?dataset?.total||0:found.length;
      const reportedCount=dataset?count:null;
      if(reportedCount!==lastCount){lastCount=reportedCount;onCount(reportedCount);}
      const pending=!cloud&&!alarm&&period!=='all'&&dataset?.items?.some(row=>
        row.symbol.includes(q.toUpperCase().trim())&&row.reclaims?.[period]?.reason?.startsWith('history_fetch_'));
      const filterActive=!!q.trim()||(!cloud&&!alarm&&(period!=='all'||activeMinScore!==null||activeTrendKind!=='all'));
      const matchedCount=cloud?dataset?.total||0:found.length;
      const noMatches=!!dataset&&filterActive&&matchedCount===0&&!pending;
      const selectedOutsideMatches=!!selectedRow&&(cloud
        ?matchedCount===0||!found.some(row=>String(rowKey(row,source))===String(rowKey(selectedRow,source)))
        :!found.some(row=>String(rowKey(row,source))===String(rowKey(selectedRow,source))));
      if(problem)setText(status,dataset?'更新失败 · 保留上次记录':`暂时无法读取${sources[source]||'触价'}记录 · ${problem}`);
      else if(!dataset)setText(status,alarm?'正在读取全市场报警…':source==='trendline'?'正在读取突破记录…':'正在读取触价…');
      else if(source==='trendline')setText(status,trendStatus(dataset,count,!!q.trim()||activeTrendKind!=='all',activeTrendKind,trendUniqueTotal));
      else if(alarm&&dataset.unresolved)setText(status,'找不到这条真实报警记录；请选择下面可用的批次。');
      else if(alarm&&!dataset.selected)setText(status,'暂无真实报警记录');
      else{
        if(alarm&&dataset.selected){
          const alert=dataset.selected,side=alert.side==='upper'?'上轨':'下轨';
          const summary=`全市场报警 · ${stamp(alert.last_ms)} · ${side} · 触发 ${alert.trigger_n}/${alert.n} · ${count} 个成员${alert.complete?'':' · 持续收集中'}`;
          setText(status,noMatches?`${summary} · 当前筛选无匹配${selectedOutsideMatches?'，仍显示固定选中项':''}`:summary);
        }else if(noMatches)setText(status,`当前筛选无匹配${selectedOutsideMatches?' · 仍显示固定选中项':''}`);
        else if(count){
          const totalItems=dataset?.items?.length||count;
          const countLabel=activeMinScore!==null&&totalItems>count?`${count}/${totalItems}`:String(count);
          setText(status,sources[source]+(activeMinScore!==null?` · 评分 > ${activeMinScore}`:'')+' · '+countLabel+' 条 · 北京时间'+(pending?' · 部分待核对':''));
        }
        else if(pending)setText(status,'正在核对已收盘 K 线…');
        else setText(status,'暂无触价记录');
      }
      setProperty(retry,'hidden',!problem);setProperty(more,'hidden',!dataset||visible.length>=count);setProperty(more,'disabled',!!controller);
    }
    function set(next){
      if(context?.source==='alarm'&&next?.source!=='alarm')lastAlarmDataKey='';
      const doc=host?.ownerDocument||(typeof document!=='undefined'?document:null);
      const active=next?.visible&&next.source!=='paper'&&!doc?.hidden;
      controls.hidden=!next?.events||next.source==='paper';
      const nextMinScore=next?.source==='week'&&Number.isFinite(next?.minScore)?next.minScore:null;
      const nextTrendKind=next?.source==='trendline'&&(next?.trendKind==='break'||next?.trendKind==='touch')?next.trendKind:'all';
      setProperty(sourceSelect,'value',next?.source||'week');
      setProperty(periodSelect,'value',next?.period||'all');
      setProperty(scoreFilterSelect,'value',nextMinScore===null?'all':String(nextMinScore));
      setProperty(trendKindSelect,'value',nextTrendKind);
      const hasReclaims=['week','month'].includes(next?.source);
      const alarm=isAlarm(next?.source),cloud=isCloud(next?.source);
      setProperty(periodHead,'hidden',!hasReclaims);
      phaseHead.hidden=!alarm;
      setText(scoreHead,next?.source==='trendline'?'现价 / 线价':cloud?'参考入场':'评分');
      setProperty(changeHead,'hidden',next?.source!=='trendline');
      if(changeHead){
        const isChangeDesc=next?.source==='trendline'&&next?.sort==='change_desc';
        const isChangeAsc=next?.source==='trendline'&&next?.sort==='change_asc';
        setText(changeHead,isChangeDesc?'涨跌% ↓':isChangeAsc?'涨跌% ↑':'涨跌%');
        changeHead.classList?.toggle?.('is-sorted',isChangeDesc||isChangeAsc);
        changeHead.setAttribute?.('aria-pressed',String(isChangeDesc||isChangeAsc));
      }
      setProperty(trendPills,'hidden',next?.source!=='trendline');
      setProperty(periodField,'hidden',!hasReclaims);setProperty(scoreFilterField,'hidden',next?.source!=='week');setProperty(trendKindField,'hidden',next?.source!=='trendline');setProperty(keyButton,'hidden',!hasReclaims);
      setProperty(alarmField,'hidden',next?.source!=='alarm');
      if(!active||!hasReclaims){
        keyPanel.hidden=true;
        keyButton.setAttribute('aria-expanded','false');
      }
      host.classList.toggle('is-cloud',next?.source==='cloud');
      host.classList.toggle('is-alarm',next?.source==='alarm');
      setProperty(host,'hidden',!next?.events||next.source==='paper');
      if(!active){if(context?.source==='alarm')lastAlarmDataKey='';if(context){cancel();context=null;}return;}
      const month=next.month||'',week=next.week||'';
      const alarmKey=isAlarm(next.source)?[next.alertId??null]:[];
      const key=JSON.stringify([next.source,month,week,...(isCloud(next.source)?[next.q,next.sort,next.selected]:alarmKey)]);
      const resume=!context;
      const cloudQueryOnly=!resume&&context?.source==='cloud'&&next.source==='cloud'&&context.q!==next.q
        &&context.sort===next.sort&&String(context.selected??'')===String(next.selected??'');
      const monthResolved=next.source==='month'&&context?.source==='month'&&dataset?.month===month;
      const weekResolved=next.source==='week'&&context?.source==='week'&&dataset?.week===week;
      const cachedBatch=isAlarm(next.source)&&Array.isArray(dataset?.batches)
        ?(normalizedAlertId(next.alertId)===null?dataset.batches[0]:dataset.batches.find(row=>row.id===normalizedAlertId(next.alertId))):null;
      const cachedAlarmResolved=key!==queryKey&&context?.source==='alarm'&&!!cachedBatch;
      const fetchChanged=key!==queryKey&&!monthResolved&&!weekResolved&&!cachedAlarmResolved;
      if(fetchChanged){cancel();dataset=null;queryKey=key;problem='';shown=50;rowMarkupCache.clear();scroll.scrollTop=0;}
      else if(cachedAlarmResolved){
        if(controller)cancel();else{clearTimeout(timer);timer=null;}
        const requestId=next.alertId??null,items=alarmRows(cachedBatch);
        dataset={...dataset,selected:cachedBatch,items,total:items.length,requestedId:normalizedAlertId(requestId)??requestId,unresolved:false,explicit:requestId!==null};
        queryKey=key;problem='';
      }
      else if(context&&(context.period!==next.period||context.q!==next.q||context.sort!==next.sort||(context.minScore??null)!==nextMinScore||(context.trendKind||'all')!==nextTrendKind)){shown=50;scroll.scrollTop=0;}
      queryKey=key;
      const selectedChanged=String(next.selected||'')!==lastSelected;
      if(selectedChanged){lastSelected=String(next.selected||'');pendingSelectionScroll=next.selected&&(['week','month','trendline'].includes(next.source)||isCloud(next.source)||isAlarm(next.source))?String(next.selected):'';}
      const changed=resume||fetchChanged||cachedAlarmResolved||!context||context.q!==next.q||context.sort!==next.sort||(context.minScore??null)!==nextMinScore||(context.trendKind||'all')!==nextTrendKind;
      const repaint=changed||!context||context.period!==next.period||context.chartPeriod!==next.chartPeriod||context.selected!==next.selected||context.scores!==next.scores;
      context={...next,minScore:nextMinScore,trendKind:nextTrendKind};
      if(cachedAlarmResolved)notifyAlarmData(dataset,dataset.requestedId);
      if(!resume&&!fetchChanged&&next.source==='trendline'&&selectedChanged&&next.selected&&dataset){
        const deduped=dedupeTrendRows(dataset.items||[]);
        onSelection?.(resolveTrendSelection(dataset.items,deduped,next.selected),next,dataset.state);
      }
      if(resume||fetchChanged){
        clearTimeout(timer);
        const delay=fetchChanged&&cloudQueryOnly&&String(next.q??'').trim()?160:0;
        timer=setTimeout(load,delay);
      }
      else if(cachedAlarmResolved&&dataset.selected&&!dataset.selected.complete)timer=setTimeout(load,15000);
      if(repaint)paint();
    }
    sourceSelect.addEventListener('change',()=>onSource(sourceSelect.value));
    periodSelect.addEventListener('change',()=>onPeriod(periodSelect.value));
    scoreFilterSelect?.addEventListener('change',()=>{
      const v=scoreFilterSelect.value;
      onScoreFilter?.(v==='all'?null:Number(v));
    });
    trendKindSelect?.addEventListener('change',()=>{
      const v=trendKindSelect.value;
      onTrendKind?.(v==='break'||v==='touch'?v:'all');
    });
    alarmSelect?.addEventListener('change',()=>{
      if(!context||!isAlarm(context.source))return;
      const id=normalizedAlertId(alarmSelect.value),current=dataset?.selected?.id??normalizedAlertId(context.alertId);
      if(id===null||id===current||!dataset?.batches?.some(row=>row.id===id))return;
      onAlarmSelect?.(id);
    });
    keyButton.addEventListener('click',()=>{
      keyPanel.hidden=!keyPanel.hidden;
      keyButton.setAttribute('aria-expanded',String(!keyPanel.hidden));
    });
    host.addEventListener('click',e=>{
      const b=e.target.closest('button');if(!b||!context)return;
      if(b===retry){load();return;}
      if(b===more){if(isCloud(context.source))load(shown+50);else{shown+=50;paint();}return;}
      if(b===changeHead||b.dataset?.tlSortChange==='1'||b.getAttribute?.('data-tl-sort-change')==='1'){
        const curSort=context.sort;
        const nextSort=curSort==='change_desc'?'change_asc':curSort==='change_asc'?'time_desc':'change_desc';
        onSort?.(nextSort);
        return;
      }
      const kindPill=b.dataset?.tlKindPill||b.getAttribute?.('data-tl-kind-pill');
      if(kindPill){
        const nextKind=kindPill==='break'||kindPill==='touch'?kindPill:'all';
        setProperty(trendKindSelect,'value',nextKind);
        onTrendKind?.(nextKind);
        return;
      }
      if(b.dataset.tlPick){const row=rowIndex.get(String(b.dataset.tlPick));if(row)onPick(row,context,b);}
    });
    function pickEvent(eventId){
      if(!context||!dataset?.items?.length||!eventId)return false;
      const deduped=dedupeTrendRows(dataset.items);
      const targetRow=resolveTrendSelection(dataset.items,deduped,String(eventId));
      if(!targetRow)return false;
      onPick?.(targetRow,context);
      return true;
    }
    return {set,refresh:load,pickEvent};
  }
  const api={toolbar,bodyHTML,create,selectRows,dedupeTrendRows,rowHTML,alarmRows,readAlarms,periods,sources,trendChangePct,formatPct};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else window.SpikeTouchLedger=api;
})();
