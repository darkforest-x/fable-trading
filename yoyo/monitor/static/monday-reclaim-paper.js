/* Monday limit-reclaim independent paper accounts.
 * Contract: monday_reclaim_paper.py snapshot(); position allocation owns P&L,
 * signal.taken only records the score gate. API equity excludes floating P&L.
 * Design: Stitch 9b7f625827da4e60a41b5bf1361c7829 (synthetic examples only).
 * Rollover/one-row ledger: Stitch 6798eaf559a24559819826c8c01df7e7.
 * Compact ledger/scores: Stitch 77f940d44558444db5ef189e93e9dce0.
 * Four accounts/pending adds: Stitch 571f390de49b49fcbf11ae0c054d3c95.
 * Fifth account/order scores: Stitch f56301aa72694cb58f4450afb088c191.
 * Sixth account/profit lock: Stitch 071103a8b81847049747df436aeec779.
 * Seventh account/capital refills: Stitch b218f8c044f442c7bb5650a93a42d7f3.
 * Eighth account/dynamic margin: Stitch a4e9abe06abd4685af45da545b6003d1.
 * Today/history drawer: Stitch 678fa6592e6b4343a02a3a4b745a55b5.
 * Historical trade framing: Stitch 069bd922d6c148638f3c3e85648a7394.
 * Unified replay layout: Stitch 051be7f411404315b5acb109f5d456b3.
 * Sorting icon: Stitch 0ee14c4f3aba409ebba1ea8c88e85516 (owner: no extra row).
 */
(() => {
  'use strict';
  const list=typeof module!=='undefined'&&module.exports?require('./monday-list-model.js'):window.SpikeMondayList;
  const rawIcons=(()=>{if(typeof module!=='undefined'&&module.exports){try{return require('./coin-icons.js');}catch{return null;}}return typeof window!=='undefined'?window.SpikeCoinIcons:null;})();
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const icons=rawIcons&&typeof rawIcons.avatar==='function'?rawIcons:{avatar:(value,cls='rp-avatar')=>`<span class="${esc(cls)} is-fallback" aria-hidden="true">${esc(String(value||'').slice(0,2).toUpperCase())}</span>`};
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const numberFormats=new Map();
  function num(value,digits=2){
    if(!finite(value))return '—';
    if(!numberFormats.has(digits))numberFormats.set(digits,new Intl.NumberFormat('en-US',{minimumFractionDigits:digits,maximumFractionDigits:digits}));
    return numberFormats.get(digits).format(value);
  }
  const signed = (value, digits=2) => finite(value) ? `${value > 0 ? '+' : ''}${num(value,digits)}` : '—';
  const bp = value => finite(value) ? `${signed(value/100)}%` : '—';
  const priceFormat=new Intl.NumberFormat('en-US',{maximumSignificantDigits:9});
  const price=value=>finite(value)?priceFormat.format(value):'—';
  const tone = value => !finite(value) || value === 0 ? '' : value > 0 ? 'rp-positive' : 'rp-negative';
  const dateFormat = new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
  const date = value => finite(value) && value > 0 && !Number.isNaN(new Date(value).getTime()) ? dateFormat.format(new Date(value)) : '—';
  const validSymbol = value => /^[A-Z0-9]{1,32}-USDT-SWAP$/.test(String(value || ''));
  const base = value => validSymbol(value) ? value.slice(0,-10) : String(value || '未知合约');
  const funded = row => row.taken === 1 && finite(row.notional) && row.notional > 0;
  const dayStart = ms => Math.floor((ms+28800000)/86400000)*86400000-28800000;
  const heldSignals = data => new Set(Object.values(data.tracks||{}).flatMap(t=>t.open||[])
    .filter(p=>funded(p)&&['pending_confirm','breakeven'].includes(p.stage)&&p.fill_ms>0&&p.entry>0&&(p.remaining_notional??p.notional)>0)
    .map(p=>p.signal_id));
  const TRACKS = ['60','5','v3','v3add','spike','v3lock','allin3','v3add20','live-allin3','live-wick6x3','live-wick6x3mid','live-wick3x3','live-wick6x3hi','live-wick3x3far','live-breadth','live-tl4h-combo','live-tl4h-l3','live-tl4h-b3'];
  const CLOUD='live-cloud-v17', BREADTH_EMA='breadth-ema20';
  const isCloudTrack = key => key===CLOUD || key===BREADTH_EMA;
  const isCloudRow = row => row?.track===CLOUD||row?.cloud===true||row?.track===BREADTH_EMA;
  const SELECTABLE_TRACKS = [...TRACKS,BREADTH_EMA,CLOUD];
  const BACKTEST_TRACKS = [...TRACKS,BREADTH_EMA,CLOUD];
  const CLOUD_SKIP_REASONS = {
    signal_contract_not_rankable_at_same_close:'合约未进可排序池',
    insufficient_rankable_universe:'可排序池不足',
    not_selected_by_priority:'同确认优先级未入选',
    slots_full:'仓位已满',
    regime_inactive:'ETH/BTC 逆向门禁关闭',
    duplicate_symbol:'同币持仓中',
  };
  function cloudId(key){
    let h=2166136261;
    const s=String(key||'');
    for(let i=0;i<s.length;i++){h^=s.charCodeAt(i);h=Math.imul(h,16777619);}
    return (h>>>0)||1;
  }
  function projectCloudForward(raw, nowMs=Date.now()) {
    if (!raw || raw.strategy_id!==CLOUD || raw.mode!=='paper' || !raw.account || typeof raw.account!=='object') {
      throw Error('云带策略前向快照格式不完整');
    }
    const acct=raw.account, rule=raw.rule||{};
    const asOf=finite(raw.heartbeat_ms)?raw.heartbeat_ms:nowMs;
    const mapTrade=(item,idx,closedFlag)=>{
      const side=item?.side===1||item?.side===-1?item.side:0;
      const entry=Number(item?.entry_price), mark=Number(item?.mark_price), stop=Number(item?.stop_price);
      const riskDist=Number(item?.risk_distance), notional=Number(item?.initial_notional_usdt), qty=Number(item?.remaining_qty);
      const hasEntry=finite(entry)&&entry>0, hasMark=finite(mark)&&mark>0;
      const target=hasEntry&&finite(riskDist)&&riskDist>0&&side?entry+2*side*riskDist:null;
      const unrealizedPnl=!closedFlag&&hasEntry&&hasMark&&side&&finite(qty)?(mark-entry)*side*qty+(finite(item?.realized_pnl)?item.realized_pnl:0):null;
      const unrealizedBp=!closedFlag&&hasEntry&&hasMark&&side?((mark-entry)*side/entry)*10000:null;
      const exitPrice=Number(item?.exit_price), realized=Number(item?.realized_pnl);
      const netBp=closedFlag&&finite(notional)&&notional>0&&finite(realized)?(realized/notional)*10000:null;
      const remaining=closedFlag?0:(finite(qty)&&hasEntry?qty*(hasMark?mark:entry):notional);
      return {
        id:cloudId(item?.event_id||`${item?.symbol}-${item?.entry_ms}-${idx}`),
        event_id:String(item?.event_id||''),
        track:CLOUD,
        cloud:true,
        symbol:String(item?.symbol||''),
        side,
        taken:1,
        stage:closedFlag?'closed':'open',
        notional:finite(notional)?notional:0,
        remaining_notional:finite(remaining)?remaining:0,
        margin_usdt:finite(item?.margin_usdt)?item.margin_usdt:null,
        leverage:finite(item?.leverage)?item.leverage:rule.leverage??acct.leverage??null,
        entry:hasEntry?entry:null,
        mark:hasMark?mark:null,
        target,
        backstop:finite(stop)?stop:null,
        exit_price:closedFlag&&finite(exitPrice)?exitPrice:null,
        fill_ms:finite(item?.entry_ms)?item.entry_ms:null,
        decision_ms:finite(item?.target_2r_expiry_ms)?item.target_2r_expiry_ms:item?.confirmed_ms??null,
        confirmed_ms:finite(item?.confirmed_ms)?item.confirmed_ms:null,
        minute_protection_until_ms:finite(item?.minute_protection_until_ms)?item.minute_protection_until_ms:null,
        exit_ms:closedFlag&&finite(item?.exit_ms)?item.exit_ms:null,
        reason:closedFlag?(item?.exit_reason||''):null,
        pnl:closedFlag&&finite(realized)?realized:null,
        realized_pnl:finite(realized)?realized:null,
        unrealized_pnl:unrealizedPnl,
        unrealized_bp:unrealizedBp,
        net_bp:netBp,
      };
    };
    const open=(Array.isArray(raw.positions)?raw.positions:[]).filter(p=>p&&typeof p.symbol==='string'&&p.status!=='closed').map((p,i)=>mapTrade(p,i,false));
    const seen=new Set();
    const closed=(Array.isArray(raw.recent_trades)?raw.recent_trades:[])
      .filter(t=>t&&typeof t.symbol==='string'&&t.status==='closed')
      .filter(t=>{const k=t.event_id||`${t.symbol}-${t.entry_ms}-${t.exit_ms}`;if(seen.has(k))return false;seen.add(k);return true;})
      .map((t,i)=>mapTrade(t,i,true));
    const bps=closed.map(t=>t.net_bp).filter(finite);
    const meanNetBp=bps.length?bps.reduce((a,b)=>a+b,0)/bps.length:null;
    const wins=closed.filter(t=>finite(t.pnl)&&t.pnl>0).length;
    const signals=(Array.isArray(raw.recent_decisions)?raw.recent_decisions:[])
      .filter(d=>d&&typeof d.symbol==='string')
      .map(d=>({
        id:cloudId(`${d.symbol}-${d.confirmed_ms}-${d.side}-${d.status}`),
        event_id:typeof d.event_id==='string'?d.event_id:[...open,...closed].find(p=>p.symbol===d.symbol&&p.side===d.side&&p.confirmed_ms===d.confirmed_ms)?.event_id||'',
        track:CLOUD,
        cloud:true,
        symbol:d.symbol,
        side:d.side===1||d.side===-1?d.side:0,
        candle_ms:finite(d.confirmed_ms)?d.confirmed_ms:null,
        observed_ms:finite(d.first_observed_ms)?d.first_observed_ms:d.source_detected_ms??null,
        level:finite(d.entry_price)?d.entry_price:null,
        entry:finite(d.entry_price)?d.entry_price:null,
        status:d.status||'skipped',
        reason:d.reason||'',
        taken:d.status==='opened'?1:0,
      }));
    return {
      track:{
        rule:CLOUD,
        start_equity:finite(acct.start_equity)?acct.start_equity:null,
        equity:finite(acct.equity)?acct.equity:null,
        realized_pnl:finite(acct.realized_pnl)?acct.realized_pnl:null,
        unrealized_pnl:finite(acct.unrealized_pnl)?acct.unrealized_pnl:null,
        net_pnl:finite(acct.net_pnl)?acct.net_pnl:null,
        slot_count:acct.slot_count??rule.slots??null,
        open_position_count:acct.open_position_count??open.length,
        leverage:acct.leverage??rule.leverage??null,
        heartbeat_ms:asOf,
        open,
        closed,
        record_closed:closed,
        stats:{taken_closed:closed.length,wins,mean_net_bp:meanNetBp},
      },
      meta:{...rule,account:acct,heartbeat_ms:asOf,signals},
    };
  }
  function projectBreadthEmaForward(raw, nowMs=Date.now()) {
    if (!raw || raw.strategy!==BREADTH_EMA || raw.mode!=='paper' || !raw.account || typeof raw.account!=='object') {
      throw Error('全市场下轨反弹前向快照格式不完整');
    }
    const acct=raw.account, asOf=finite(raw.heartbeat_ms)?raw.heartbeat_ms:nowMs;
    const positions=Array.isArray(acct.recent_positions)?acct.recent_positions:[];
    const mapPos=(item,idx,closedFlag)=>{
      const rawSym=String(item?.symbol||'').replace(/USDT$/,'');
      const symbol=rawSym?`${rawSym}-USDT-SWAP`:'BTC-USDT-SWAP';
      const entry=Number(item?.entry), hasEntry=finite(entry)&&entry>0;
      const mark=symbol==='BTC-USDT-SWAP'&&finite(raw.market?.btc_close)?Number(raw.market.btc_close):null;
      const unrealizedBp=!closedFlag&&hasEntry&&finite(mark)?((mark-entry)/entry)*10000:null;
      return {
        id:cloudId(`${item?.branch}-${symbol}-${item?.entry_ms}-${idx}`),
        event_id:`${item?.branch||'ALT'}-${symbol}-${item?.entry_ms||idx}`,
        track:BREADTH_EMA,
        cloud:true,
        symbol,
        side:1,
        taken:1,
        stage:closedFlag?'closed':'open',
        notional:item?.branch?.startsWith('BTC')?500:25,
        remaining_notional:closedFlag?0:(item?.branch?.startsWith('BTC')?500:25),
        entry:hasEntry?entry:null,
        mark:finite(mark)?mark:null,
        exit_price:closedFlag&&finite(item?.exit)?Number(item.exit):(closedFlag&&hasEntry?entry:null),
        fill_ms:finite(item?.entry_ms)?item.entry_ms:null,
        confirmed_ms:finite(item?.entry_ms)?item.entry_ms:null,
        decision_ms:finite(item?.exit_ms)?item.exit_ms:(finite(item?.entry_ms)?item.entry_ms+21600000:null),
        exit_ms:closedFlag&&finite(item?.exit_ms)?item.exit_ms:null,
        reason:closedFlag?'time_6d':null,
        pnl:closedFlag&&finite(item?.pnl)?Number(item.pnl):0,
        realized_pnl:finite(item?.pnl)?Number(item.pnl):0,
        unrealized_pnl:null,
        unrealized_bp:unrealizedBp,
        net_bp:closedFlag&&finite(item?.net_bp)?Number(item.net_bp):null,
      };
    };
    const open=positions.filter(p=>p&&p.exit_ms==null).map((p,i)=>mapPos(p,i,false));
    const closed=positions.filter(p=>p&&p.exit_ms!=null).map((p,i)=>mapPos(p,i,true));
    const startEq=finite(acct.start_equity)?acct.start_equity:1000;
    const eq=finite(acct.equity)?acct.equity:startEq;
    const pnl=eq-startEq;
    return {
      track:{
        rule:BREADTH_EMA,
        start_equity:startEq,
        equity:eq,
        realized_pnl:pnl,
        unrealized_pnl:0,
        net_pnl:pnl,
        open_position_count:acct.open_positions??open.length,
        heartbeat_ms:asOf,
        open,
        closed,
        record_closed:closed,
        stats:{taken_closed:closed.length,wins:closed.filter(t=>finite(t.pnl)&&t.pnl>0).length,mean_net_bp:null},
      },
      meta:{account:acct,heartbeat_ms:asOf,signals:[]},
    };
  }
  const SORTS = {score:'评分优先',time_desc:'时间：最新优先',time_asc:'时间：最早优先',change_desc:'涨跌%：由高到低',change_asc:'涨跌%：由低到高'};
  const defaultSortFor = (tab='open', source='') => (source === 'week' || source === 'alarm' || (tab === 'events' && (!source || source === 'paper'))) ? 'score' : 'time_desc';
  const recordSort = (value, fallback='score') => Object.hasOwn(SORTS,value) ? value : fallback;
  const trackLabel = key => ({60:'60m',5:'5m',v3:'v3',v3add:'v3add',spike:'spike',v3lock:'v3lock',allin3:'allin3',v3add20:'v3add20','live-allin3':'live-allin3','live-wick6x3':'live-wick6x3','live-wick6x3mid':'live-wick6x3mid','live-wick3x3':'live-wick3x3','live-wick6x3hi':'live-wick6x3hi','live-wick3x3far':'live-wick3x3far','live-breadth':'live-breadth','live-tl4h-combo':'live-tl4h-combo','live-tl4h-l3':'live-tl4h-l3','live-tl4h-b3':'live-tl4h-b3','breadth-ema20':'全市场下轨反弹',[CLOUD]:'云带 v1.7 · 12H 逆向'}[key] || '未知策略');
  const isAllinTrack = key => ['allin3','live-allin3'].includes(key);
  const isWickTrack = key => ['live-wick6x3','live-wick6x3mid','live-wick3x3','live-wick6x3hi','live-wick3x3far'].includes(key);
  // Owner 2026-11-08, Stitch 2762455ffefe4f5a9784c2e2e0fd4db5: the breadth account is booked by breadth_paper.py
  // (SOL funded, BTC/ETH comparison rows, six-day exit); its rows carry track 9260 and signal rows carry breadth=true.
  const BREADTH_ID = 9260;
  const isBreadthTrack = key => key==='live-breadth';
  const isBreadthRow = row => row?.track===BREADTH_ID||row?.breadth===true;
  // Owner 2026-11-23 / 2026-11-30, Stitch b68a20f625754c90bcb269e72f43844c: 4H trendline L3/S1/B3 forward paper accounts.
  const TL4H_TRACKS = ['live-tl4h-combo','live-tl4h-l3','live-tl4h-b3'];
  const TL4H_IDS = [9360,9460,9560];
  const isTl4hTrack = key => TL4H_TRACKS.includes(key);
  const isTl4hRow = row => TL4H_IDS.includes(row?.track)||row?.tl4h===true;
  const TL4H_STATUS = {qualified:'已达标',low_liquidity:'24h量不足5M',filtered:'云带未共振',no_recent_alarm:'72h内无急跌报警',stablecoin:'稳定币排除',burst_cap_24h:'24h限开2笔已满',slots_full:'满仓6槽',duplicate_symbol:'同币持仓中',depleted:'净值不足'};
  const TL4H_REASON = {btc_4h_bear:'BTC 4H 云带空头',own_1h_bear:'本币 1H 云带空头',no_recent_alarm:'72h内无全局急跌报警',stablecoin:'稳定币排除',risk_out_of_bounds:'止损越界(非1%–25%)',burst_cap_24h:'24h限开2笔已满',slots_full:'满仓6槽',duplicate_symbol:'同币持仓中',depleted:'净值不足'};
  const BREADTH_STATUS = {taken:'已开仓',closed:'已平仓',followers:'观察期有新币 · 取消',busy:'已有持仓 · 跳过',out_of_band:'币数不在区间',watching:'观察中',entering:'等待开仓价',price_missing:'缺少开仓价'};
  const BREADTH_TONE = {taken:'is-open',closed:'is-open',followers:'is-muted',busy:'is-warn',out_of_band:'is-muted',watching:'is-watch',entering:'is-watch',price_missing:'is-muted'};
  const span = ms => {if(!finite(ms))return '—';const m=Math.max(0,Math.round(ms/60000)),d=Math.floor(m/1440),h=Math.floor(m%1440/60);return d?`${d}天${h}小时`:h?`${h}小时${m%60}分`:`${m%60}分`;};
  // Owner 2026-11-06 performance pass: the snapshot carries closed/today
  // records only for the requested account; another account's lists arrive
  // with the next read and must not be shown as "no records" meanwhile.
  const detailPending = (data,key) => !!data?.detail_track && data.detail_track!==key;
  const signalRows = (data,key,today=false) => isCloudTrack(key) ? data?.[CLOUD]?.signals||[] : isBreadthTrack(key) ? data?.['live-breadth']?.signals||[] : isTl4hTrack(key) ? data?.[key]?.signals||[] : key==='live-allin3' ? (today?data?.live_record_signals??data?.live_signals:data?.live_signals)||[] : (today?data?.record_signals??data?.signals:data?.signals)||[];
  const isAddTrack = key => ['v3add','v3add20'].includes(key);
  const marginLeverage = (data,key) => ['spike','allin3','v3add20','live-allin3','live-wick6x3','live-wick6x3mid','live-wick3x3','live-wick6x3hi','live-wick3x3far',...TL4H_TRACKS].includes(key) ? data?.[key]?.leverage : isCloudTrack(key) ? (data?.[CLOUD]?.leverage??data?.tracks?.[CLOUD]?.leverage) : null;
  const orderLabel = value => Number.isInteger(value) && value >= 0 && value <= 4 ? `排列 ${value}/4` : '排列 —';
  function targetLabel(row, track='60', config={min_score:.5,far_score:.6}) {
    if (isCloudTrack(track) || isCloudRow(row)) return '2R / 12H EMA 交叉';
    if (isBreadthTrack(track) || isBreadthRow(row)) return '6天到期';
    if (isTl4hTrack(track) || isTl4hRow(row)) return row?.side === -1 ? '5R 限价 / 336h' : '1H 云带翻红 / 240h';
    if (isAllinTrack(track) || [5060,7060].includes(row.track)) return '对侧 1.618';
    if (['v3','v3add','v3lock','v3add20'].includes(track) || [1060,2060,2061,4060,6060,6061].includes(row.track)) {
      if (!finite(row.score)) return '止盈目标';
      if (row.score >= config.far_score) return '对侧 1.618';
      if (row.score >= config.min_score) return '区间 0.618';
    }
    return row.side === 1 ? '周一低点' : row.side === -1 ? '周一高点' : '周一目标';
  }
  const stopPrice = row => row.be_from_ms ? (finite(row.be_price)?row.be_price:row.entry) : row.backstop;
  const legLabel = row => row.parent_id ? `加仓 · 主单 #${row.parent_id}` : `主单 #${row.id}`;
  const sideLabel = row => row.side === 1 ? '做多' : row.side === -1 ? '做空' : '方向未知';
  const reason = (value,track) => ({target:'到达目标',breakeven:track===4060?'利润锁止损':'保本止损',backstop:'兜底止损',reclaimed_inside_be:track===4060?'收回但未越过利润锁价':'收回但未越过保本价',failed_reclaim:'确认未收回',manual:'手动平仓',time_6d:'第6天平仓',stop:'信号止损',ema_flip:'12H EMA 交叉平仓',double_limit:'2倍加价止盈',take_profit_2r:'2R 部分止盈',sl:'触碰止损',h1_cloud:'1H 云带翻红平仓',tp_5r:'5R 限价止盈',time_240h:'240h 到期平仓',time_336h:'336h 到期平仓'}[value] || '未知退出原因');
  function stage(row, now) {
    if (isCloudRow(row)) return row.stage === 'closed' ? reason(row.reason,row.track) : finite(row.minute_protection_until_ms)&&now<row.minute_protection_until_ms ? '首小时保护期' : '云带持仓中';
    if (isBreadthRow(row)) return row.stage === 'closed' ? '第6天平仓' : `持有中 · 剩 ${span(row.decision_ms-now)}`;
    if (isTl4hRow(row)) return row.stage === 'closed' ? reason(row.reason,row.track) : row.stage === 'skipped' ? (TL4H_STATUS[row.reason]||'已跳过') : `${row.tag||'4H趋势线'} 持仓中 · 剩 ${span(row.decision_ms-now)}`;
    if (row.stage === 'closed') return reason(row.reason,row.track);
    if (row.stage === 'breakeven') return finite(row.be_price)?(row.track===4060?'利润锁保护已启用':'保本保护已启用'):'入场价止损已启用';
    if (row.stage === 'pending_confirm') return finite(row.decision_ms) && row.decision_ms <= now ? '等待确认结算' : '等待收盘确认';
    return '状态待核对';
  }
  function signalStatus(row) {
    if (isCloudRow(row)) return row.status==='opened' ? '已开仓' : CLOUD_SKIP_REASONS[row.reason] || row.reason || '已跳过';
    if (row.breadth === true) return BREADTH_STATUS[row.status] || '状态待核对';
    if (row.tl4h === true) return TL4H_STATUS[row.status] || row.reason || '状态待核对';
    if (row.status === 'excluded') return '排除币种';
    if (row.status === 'feature_error') return '特征读取失败';
    if (row.status === 'pending_score') return '等待触及K线收盘评分';
    if (row.status === 'scored') return row.taken === 1 ? '通过评分' : '未通过评分';
    return '状态待核对';
  }
  function allocation(row) {
    if (funded(row)) return '计入资金';
    const label={no_capacity:'额度不足',no_slot:'仓位已满',comparison:'对照',order_missing:'排列分缺失',busy:'已有资金仓位'}[row.note]
      || (/^order_[0-4]$/.test(row.note||'')?'排列分不足':'不计入资金');
    return `影子 · ${label}`;
  }
  function parseTouchEventId(source,value){
    if(!['week','month'].includes(source)||typeof value!=='string'||value.length>96)return null;
    const parts=value.split('|');if(parts.length!==3||!validSymbol(parts[1])||!['upper','lower'].includes(parts[2]))return null;
    if(source==='month')return /^\d{4}-(0[1-9]|1[0-2])$/.test(parts[0])?{period:parts[0],symbol:parts[1],side:parts[2]}:null;
    if(!/^\d{4}-\d{2}-\d{2}$/.test(parts[0]))return null;
    const stamp=Date.parse(parts[0]+'T00:00:00Z');
    return Number.isFinite(stamp)&&new Date(stamp).toISOString().slice(0,10)===parts[0]&&new Date(stamp).getUTCDay()===1
      ?{period:parts[0],symbol:parts[1],side:parts[2]}:null;
  }
  const PUBLIC_SOURCES=['week','month','trendline','cloud','alarm'];
  function sidebarViewForRoute(params={},next={}){
    if(next.alarm_tab)return 'account';
    if(params.view==='signals')return 'signals';
    if(params.view==='ledger')return 'ledger';
    if(PUBLIC_SOURCES.includes(next.source)||params.monthEvent||params.cloud)return 'signals';
    if(next.source==='paper'||(next.tab&&next.tab!=='events')||next.trade||next.history==='1')return 'ledger';
    return 'signals';
  }
  function route(params={}) {
    const extra={};
    let source=PUBLIC_SOURCES.includes(params.source)?params.source:params.source==='paper'?'paper':'';
    let eventId=typeof params.event_id==='string'?params.event_id:'';
    const cloudId=typeof params.cloud==='string'&&params.cloud.length>0&&params.cloud.length<=240?params.cloud:'';
    // Old links used monthEvent and sometimes omitted source entirely.
    if(!eventId&&typeof params.monthEvent==='string'){eventId=params.monthEvent;if(!source)source='month';}
    const parsedTouch=parseTouchEventId(source,eventId),touch=parsedTouch&&(!validSymbol(params.symbol)||params.symbol===parsedTouch.symbol)?parsedTouch:null;
    if(touch){extra.source=source;extra.event_id=eventId;extra.symbol=touch.symbol;extra.tab='events';if(params.ledger!=='0')extra.ledger='1';if(source==='month')extra.monthEvent=eventId;}
    else if(cloudId&&(source==='cloud'||!source)){extra.source='cloud';extra.cloud=cloudId;extra.tab='events';if(params.ledger!=='0')extra.ledger='1';}
    else if(source==='trendline'&&(!params.tab||params.tab==='events')){
      extra.source=source;extra.tab='events';if(params.ledger!=='0')extra.ledger='1';
      if(validSymbol(params.symbol)&&eventId.length<=220&&/^[\w:.|/-]+$/.test(eventId))extra.event_id=eventId;
    }
    else if(source==='alarm'&&(!params.tab||params.tab==='events')){
      extra.source='alarm';extra.tab='events';
      if(params.ledger!=='0')extra.ledger='1';
      if(['overview','notifications'].includes(params.alarm_tab))extra.alarm_tab=params.alarm_tab;
      const id=String(params.alert_id||'');
      if(!extra.alarm_tab&&/^[1-9]\d*$/.test(id)&&Number.isSafeInteger(Number(id))){
        extra.alert_id=id;
        if(validSymbol(params.alarm_symbol))extra.alarm_symbol=params.alarm_symbol;
      }
    }
    else if(['month','week','paper','cloud'].includes(source))extra.source=source;
    if(extra.source!=='trendline'&&['1H','4H','12H'].includes(params.reclaim))extra.reclaim=params.reclaim;
    if(extra.source==='trendline'&&['break','touch'].includes(params.trend_kind))extra.trend_kind=params.trend_kind;
    if((!extra.source||extra.source==='week')&&params.min_score==='all')extra.min_score='all';
    if(params.ledger==='1')extra.ledger='1';
    const period=extra.alarm_symbol&&['5m','15m','1H','4H'].includes(params.alarm_period)?params.alarm_period:params.period||(extra.source==='trendline'?'1H':undefined);
    const resolvedTrack = SELECTABLE_TRACKS.includes(params.track) ? params.track : 'spike';
    const resolvedTab = extra.tab || (['open','closed','events'].includes(params.tab) ? params.tab : 'open');
    const fallbackSort = defaultSortFor(resolvedTab, extra.source);
    const rawSort = recordSort(params.sort, fallbackSort);
    const sort = extra.source!=='trendline'&&(rawSort==='change_desc'||rawSort==='change_asc') ? fallbackSort : rawSort;
    return {...extra,track:resolvedTrack,tab:resolvedTab,
      sort,
      history:!['alarm','trendline'].includes(extra.source)&&params.history==='1'&&['closed','events'].includes(resolvedTab)&&TRACKS.includes(resolvedTrack)?'1':'',
      scope:['funded','shadow','all'].includes(params.scope) ? params.scope : 'funded',q:String(params.q || '').slice(0,80),period:['1m','2m','3m','5m','15m','30m','1H','4H','12H','1D'].includes(period)?period:'15m',trade:!['alarm','trendline'].includes(extra.source)&&/^\d+$/.test(String(params.trade||''))?String(params.trade):'',symbol:extra.alarm_symbol||(touch?touch.symbol:(validSymbol(params.symbol)?params.symbol:''))};
  }
  function signalChartLink(symbol,eventId){
    if(!validSymbol(symbol))return '';
    return '#signals?'+new URLSearchParams({pane:'records',scope:'history',...(eventId?{cloud:eventId,exact:'1'}:{cloudSymbol:symbol})});
  }
  function chartLink(symbol, track) {
    return validSymbol(symbol) ? '#monday-fib?' + new URLSearchParams({symbol,timeframe:track === '5' ? '5m' : '1H'}) : '#monday-fib';
  }
  function validate(data) {
    const records=value=>Array.isArray(value) && value.every(row=>row && typeof row==='object' && !Array.isArray(row) && typeof row.symbol==='string');
    if (data?.paper_only !== true || data?.strategy !== 'monday_1618_limit_reclaim_v2' || !finite(data.now_ms) || !records(data.signals)
      || (data.record_signals!==undefined&&!records(data.record_signals))
      || !['60','5'].every(key => data.tracks?.[key])
      || !SELECTABLE_TRACKS.every(key => !data.tracks?.[key] || (records(data.tracks[key].open) && records(data.tracks[key].closed)
        && (data.tracks[key].record_closed===undefined||records(data.tracks[key].record_closed))
        && (data.tracks[key].pending_adds === undefined || records(data.tracks[key].pending_adds))
        && (!isAllinTrack(key) || data.tracks[key].refills===undefined || finite(refillTotal(data.tracks[key].refills)))))) {
      throw Error('模拟盘返回格式不完整，请稍后重试');
    }
    return data;
  }
  // Refill cash is distinct from the stake-budget denominator (start * stakes).
  // Never infer complete realized P&L from the paginated closed-position list.
  function refillTotal(refills) {
    return Array.isArray(refills)&&refills.every(r=>r&&finite(r.equity_before)&&finite(r.equity_after))
      ? refills.reduce((sum,r)=>sum+r.equity_after-r.equity_before,0) : null;
  }
  function summary(track, key=track?.rule) {
    const stats=track?.stats || {}, count=stats.taken_closed;
    if (isCloudTrack(key)) {
      return {equity:track?.equity,start:track?.start_equity,
        pnl:finite(track?.realized_pnl)?track.realized_pnl:finite(track?.equity)&&finite(track?.start_equity)?track.equity-track.start_equity:null,
        count,winRate:finite(count)&&count>0&&finite(stats.wins)?stats.wins/count*100:null,
        wins:stats.wins,mean:stats.mean_net_bp};
    }
    const added=isAllinTrack(key)?refillTotal(track?.refills):0;
    return {equity:track?.equity,start:track?.start_equity,
      pnl:finite(track?.equity) && finite(track?.start_equity) && finite(added) ? track.equity-track.start_equity-added : null,
      count,winRate:finite(count) && count>0 && finite(stats.wins) ? stats.wins/count*100 : null,
      wins:stats.wins,mean:stats.mean_net_bp};
  }
  function matchingRows(data,state,held=state.tab==='events'?heldSignals(data):null) {
    const source = state.tab === 'events' ? signalRows(data,state.track,true) : state.tab==='closed' ? data.tracks[state.track]?.record_closed??data.tracks[state.track]?.closed??[] : data.tracks[state.track]?.open||[];
    const query=state.q.trim().toUpperCase(),start=dayStart(data.now_ms);
    return source.filter(row => (!query || String(row.symbol).toUpperCase().includes(query))
      && (state.tab==='open'||isBreadthTrack(state.track)||isCloudTrack(state.track)||isTl4hTrack(state.track)||(state.tab==='events'&&held.has(row.id))||row[state.tab==='events'?'candle_ms':'exit_ms']>=start&&row[state.tab==='events'?'candle_ms':'exit_ms']<start+86400000)
      && (state.tab === 'events' || state.scope === 'all' || (state.scope === 'funded' ? funded(row) : !funded(row))));
  }
  function rows(data,state,held){
    return matchingRows(data,state,held).sort((a,b)=>compareRecords(a,b,state));
  }
  // Use the displayed event clock, never ingestion time; IDs break ties just
  // like the history SQL so separately fetched pages retain the same order.
  function compareRecords(a,b,state) {
    const sort=recordSort(state.sort, defaultSortFor(state.tab, state.source)),direction=sort==='time_asc'?1:-1;
    const field=state.tab==='events'?'candle_ms':state.tab==='closed'?'exit_ms':'fill_ms';
    const time=(Number(finite(b[field]))-Number(finite(a[field])))
      || (finite(a[field])&&finite(b[field])?direction*(a[field]-b[field]):0)
      || (isBreadthTrack(state.track)?Number(funded(b))-Number(funded(a)):0)
      || direction*(Number(a.id)-Number(b.id));
    return sort==='score' ? (Number(finite(b.score))-Number(finite(a.score)))
      || (finite(a.score)&&finite(b.score)?b.score-a.score:0) || time : time;
  }
  const HISTORY_SORTS = new Set(['score','time_desc','time_asc']);
  const isCancelledError = error => Boolean(error && (error.name === 'AbortError' || error.message === 'cancelled'));
  function historyContext(state, data, held=new Set()) {
    if (!state || !state.history || !data || !['events','closed'].includes(state.tab) || !TRACKS.includes(state.track)) return null;
    const sort = HISTORY_SORTS.has(state.sort) ? state.sort : defaultSortFor(state.tab, 'paper');
    const scope = ['funded','shadow','all'].includes(state.scope) ? state.scope : 'funded';
    return {track:state.track,tab:state.tab,scope,sort,q:String(state.q||'').trim(),day:dayStart(data.now_ms),held:Array.from(held).sort().join(',')};
  }
  // History is fetched only while visible; changing filters cancels stale pages.
  function createHistory({read,cancel=()=>{},change=()=>{}}) {
    let key='',context=null,epoch=0,pending=null;
    let state={rows:[],total:0,has_more:false,loaded:false,busy:false,error:null};
    const emit=next=>{state={...state,...next};change(state);};
    function load(more=false) {
      if(!context||pending||more&&!state.has_more)return pending||Promise.resolve();
      const revision=epoch,offset=more?state.rows.length:0,args={...context,offset,limit:50};
      emit({busy:true,error:null});
      const task=Promise.resolve().then(()=>revision===epoch&&context?read(args):null).then(page=>{
        if(revision!==epoch)return;
        if(!Array.isArray(page?.rows)||!page.rows.every(r=>r&&typeof r.symbol==='string')||!Number.isInteger(page.total)||page.total<0||typeof page.has_more!=='boolean')throw Error('历史记录格式不完整');
        const combined=more?[...state.rows,...page.rows]:page.rows;
        emit({rows:Array.from(new Map(combined.map(r=>[r.id,r])).values()),total:page.total,has_more:page.has_more,loaded:true,busy:false,error:null});
      }).catch(error=>{if(revision===epoch){if(isCancelledError(error))emit({busy:false});else emit({error:error instanceof TypeError?'网络暂时不可用':error.message||'读取失败',busy:false});}})
        .finally(()=>{if(pending===task)pending=null;});
      pending=task;return task;
    }
    return {load,getState:()=>state,select(next){
      const nextKey=next?JSON.stringify(next):'';if(key===nextKey)return;
      key=nextKey;context=next;epoch++;pending=null;cancel();
      state={rows:[],total:0,has_more:false,loaded:false,busy:false,error:null};
      if(next)load();
    }};
  }
  // One visible page owns the GET, timer and cancellation generation. Failed
  // reads retain the last successful snapshot; late responses cannot revive it.
  function createFeed({read,cancel=()=>{},change=()=>{},schedule=setTimeout,unschedule=clearTimeout,interval=10000,validateData=validate}) {
    let active=false, epoch=0, pending=null, timer=null, selection=null;
    let state={data:null,error:null,busy:false};
    const emit=next=>{state={...state,...next};change(state);};
    function refresh() {
      if (!active) return Promise.resolve();
      if (pending) return pending;
      unschedule(timer);timer=null;
      const revision=epoch;
      const task=Promise.resolve().then(()=>active && revision===epoch ? read() : null)
        .then(data=>{if(active && revision===epoch)emit({data:validateData(data),error:null,busy:false});})
        .catch(error=>{if(active && revision===epoch){if(isCancelledError(error))emit({busy:false});else emit({error:error instanceof TypeError ? '网络暂时不可用' : error?.message || '读取失败，请稍后重试',busy:false});}})
        .finally(()=>{if(pending!==task)return;pending=null;if(active)timer=schedule(refresh,typeof interval==='function'?interval():interval);});
      pending=task;emit({busy:true});return task;
    }
    // An explicit account switch supersedes its in-flight detail read. Other
    // refreshes of the same account continue sharing the existing promise.
    function select(value){
      if(selection===value)return;
      selection=value;
      if(!active)return;
      epoch++;
      if(pending){pending=null;cancel();}
      return refresh();
    }
    return {refresh,select,getState:()=>state,setActive(value){
      if(active===value)return;active=value;epoch++;unschedule(timer);timer=null;
      if(!active){pending=null;cancel();emit({busy:false});}else refresh();
    }};
  }
  function coinHTML(row, platform='',subtitle='',period='15m') {
    const symbol=base(row.symbol), href=list.tradingViewURL(row.symbol,platform,period);
    return `<span class="rp-coin">${icons.avatar(symbol)}<span><a href="${esc(href)}" tabindex="-1" data-rp-focus="tv" ${href.startsWith('https:')?'target="_blank"':''} rel="noopener noreferrer" aria-label="在 TradingView 打开 ${esc(symbol)}">${esc(symbol)} <span aria-hidden="true">↗</span></a><small>${subtitle||sideLabel(row)+' · 永续'}</small></span></span>`;
  }
  const cell=(label,value,cls='')=>`<span class="rp-cell ${cls}"><small>${esc(label)}</small><strong>${value}</strong></span>`;
  const detail=(label,value)=>`<div><dt>${esc(label)}</dt><dd>${value}</dd></div>`;
  function capitalLabel(track) {
    return `第 ${num(track?.stakes,0)} 份本金 · ${num(track?.multiple)}×`;
  }
  function capitalHTML(track) {
    return cell('本金份数',`${num(track?.stakes,0)} 份`)+cell('累计本金（份额）',`${num(track?.injected)} USDT`)
      +cell('本金倍数',`${num(track?.multiple)}×`);
  }
  function refillsHTML(track) {
    if(!track)return '';
    const refills=track.refills;
    const body=refillTotal(refills)===null?'<p>补充本金记录暂不可用</p>':!refills.length?'<p>尚无补充本金记录</p>'
      :refills.slice().sort((a,b)=>b.ms-a.ms||b.id-a.id).map(r=>`<article class="rp-refill"><small>${date(r.ms)} · 北京时间 · 交易 #${esc(r.position_id)}</small><dl>${detail('补前净值',`${num(r.equity_before)} USDT`)+detail('补后净值',`${num(r.equity_after)} USDT`)+detail('补充本金 · 净入账',`${signed(r.equity_after-r.equity_before)} USDT`)}</dl></article>`).join('');
    return `<details class="rp-rules rp-refills"><summary>补充本金记录 · ${Array.isArray(refills)?refills.length:'—'} 笔</summary>${body}<p>净入账额为补后减补前，不计入交易盈亏。累计本金按每份初始资金 × 本金份数计算，倍数为净值 ÷ 累计本金。</p></details>`;
  }
  // Highlight the raw model score, independently of the execution score gate.
  function scoreHTML(score) {
    const known=finite(score), high=known&&score>0.5;
    const rounded=known?num(score,4):'—';
    const label=known&&score!==0.5&&rounded==='0.5000'?String(score):rounded;
    return `<span class="rp-score${high?' is-high':''}" title="${known?`入场评分 ${esc(score)}`:'暂无评分'} · 大于 0.5 高亮"><small>评分</small><strong>${esc(label)}</strong></span>`;
  }
  // Pending adds have zero allocated notional. The parent's original notional
  // is the original v3add ceiling; v3add20 recomputes sizing when the add fills.
  function pendingHTML(track, state, now, config={}) {
    if (!isAddTrack(state.track) || state.tab !== 'open' || state.scope === 'shadow' || !track) return '';
    const pending=(track.pending_adds||[]).filter(p=>p.symbol.toUpperCase().includes(state.q.trim().toUpperCase()));
    return `<section class="rp-pending" aria-label="待成交加仓"><h3>待成交加仓 <span>${pending.length}</span></h3><p>未入场 · 不计入持仓和盈亏</p>${pending.length?pending.map(p=>{
      const parent=track.open.find(row=>row.id===p.parent_id);
      return `<article class="rp-pending-order"><header><button type="button" data-rp-symbol="${esc(p.symbol)}">${esc(base(p.symbol))} <small>${sideLabel(p)}</small></button><span>主单 #${esc(p.parent_id)}</span></header><dl>${detail('挂单限价',price(p.entry))+(state.track==='v3add20'?detail('成交名义本金',`成交时净值 ÷ ${num(config?.slots,0)} × ${num(config?.leverage,0)}`):detail('计划本金上限',parent&&finite(parent.notional)?`${num(parent.notional)} USDT`:'—'))+detail('有效截止 · 北京',date(p.decision_ms))}</dl><small>${p.decision_ms<=now?'等待后台结算':'主单确认收盘前有效'} · ${state.track==='v3add20'?'按成交时净值重算，满仓或保证金不足则取消':'成交金额受剩余额度限制'}</small></article>`;
    }).join(''):'<p>当前没有待成交加仓单</p>'}</section>`;
  }
  function rulesHTML(data, key) {
    if (isCloudTrack(key)) {
      const rule=data?.[CLOUD]||{}, t=data?.tracks?.[key];
      return `<p>${trackLabel(key)} · 独立前向模拟账户，单独记账，初始资金 ${num(t?.start_equity??rule.start_equity_usdt)} USDT。</p>
      <p>基于 OKX 12H EMA20/EMA50 云带逆向信号，叠加 ETH/BTC 30 天逆向门禁与 90 天同周期可排序合约池（≥ 10 币）。最多 ${num(t?.slot_count??rule.slots??9,0)} 个独立仓位，${num(t?.leverage??rule.leverage??1.5,1)} 倍杠杆，单币小时总名义上限 20%。</p>
      <p>入场采用公网盘口实时买一/卖一模拟成交，首小时受 1 分钟连续保护监控；固定信号止损，前 12 小时触达 2R 减仓 2/3，其余随确认 12H EMA20/EMA50 交叉平仓。计 Taker 0.05% / Maker 0.02%，不计资金费，仅前向模拟，不下真单。</p>`;
    }
    if (isTl4hTrack(key)) {
      const cfg=data?.[key]||{}, t=data?.tracks?.[key], isCombo=key==='live-tl4h-combo', isB3=key==='live-tl4h-b3';
      if (isB3) {
        return `<p>${trackLabel(key)} · 独立模拟对照账户，单独记账，初始资金 ${num(t?.start_equity??cfg.start_equity)} USDT。</p>
      <p>三步共振做多（B3）：① 真实下轨急跌全局报警（5m ≥ 25 币）确认后 ${num(cfg.alarm_window_h??72,0)}h 内；② BTC 4H EMA20 > EMA50 绿云确认企稳；③ OKX USDT 永续（24h 成交额 ≥ ${num((cfg.min_vol24h_usdt??5000000)/1e4,0)} 万 USDT，排除稳定币与 BTC）1H 收盘首次上破 V1.9 4H 压力线（前低止损宽幅 1%–25%，同小时按成交额优先），1H 云带翻红或满 ${num(cfg.l3_max_hold_h??240,0)}h 退出。</p>
      <p>仓位管理：等风险 ${num(cfg.risk_pct??1.2,1)}%/笔，滚动 24h 限开 ${num(cfg.burst_cap_24h??2,0)} 笔，最多 ${num(cfg.slots??6,0)} 个并发槽位，单槽名义上限 ${num(cfg.max_slot_notional_x??0.75,2)}x 权益，${num(cfg.leverage??3,0)} 倍杠杆。手续费按 OKX Lv1（Taker 0.05%/边），仅前向模拟，不下真单。</p>`;
      }
      return `<p>${trackLabel(key)} · 独立模拟账户，单独记账，初始资金 ${num(t?.start_equity??cfg.start_equity)} USDT。</p>
      <p>基于 OKX V1.9 4H 主下降压力线（流动性过滤：24h 成交额 ≥ ${num((cfg.min_vol24h_usdt??5000000)/1e4,0)} 万 USDT，排除 BTC）。L3 做多：1H 收盘首次上破 4H 压力线，且本币 1H EMA20 > EMA50、BTC 4H EMA20 > EMA50，前 11 根 1H 低点止损（夹在 0.4%–6.5%），1H 云带翻红或满 ${num(cfg.l3_max_hold_h??240,0)}h 退出。${isCombo?`S1 做空：4H 确认上破后 30 根 4H 内冲高 ≤ 6.5% 且 4H 收盘收回线下方开空，高点止损（0.4%–6.5%），${num(cfg.s1_tp_r??5,0)}R 限价止盈或满 ${num(cfg.s1_max_hold_h??336,0)}h 退出。`:'本账户仅跑纯净 L3 做多，与 live-tl4h-combo 共享多头信号作前向对照，不做空 S1。'}</p>
      <p>仓位管理：等风险 ${num(cfg.risk_pct??1.5,1)}%/笔，最多 ${num(cfg.slots??6,0)} 个并发槽位，单槽名义上限 ${num(cfg.max_slot_notional_x??0.75,2)}x 权益，${num(cfg.leverage??3,0)} 倍杠杆，同币不重开，单笔亏损按槽位保证金封顶。手续费按 OKX Lv1（Maker 0.02% / Taker 0.05%），不含滑点与资金费。仅前向模拟，不下真单。</p>`;
    }
    if (isBreadthTrack(key)) {
      const b=data?.['live-breadth'], t=data?.tracks?.[key];
      return `<p>live-breadth · 独立模拟账户，单独记账，初始资金 ${num(t?.start_equity)} USDT。</p>
      <p>同一根 UTC 5 分钟 K 线里有 ${num(b?.count_min,0)}–${num(b?.count_max,0)} 个 OKX 币首次碰到周一下轨 1.618，之后 ${num(b?.observe_minutes,0)} 分钟没有新币碰下轨，就按 OKX 1 分钟开盘价买入 SOL（计入资金，${num(b?.leverage,0)} 倍，用全部已实现净值）；BTC、ETH 以同样金额记作对照，不改变净值。${num(b?.hold_days,0)} 天后按 1 分钟开盘价平仓，不设止损。持有期间出现的新信号记为“已有持仓 · 跳过”。</p>
      <p>研究口径是币安 50–99 个币；本机只能读取 OKX，31–62 按两边重叠一周的计数比约 0.63 换算，只是近似。Taker ${num(b?.taker_bp/100)}%（单边），不计滑点和资金费。模拟运行，不下真单。</p>
      <p>研究依据：与同币、同等跌幅和 30 天趋势的急跌相比，SOL 六天多赚约 9 个百分点（区间 +2.6 至 +15.8）；BTC、ETH 的优势没有通过。这一档是看过结果后选出的，需要前向检验。</p>`;
    }
    const track=data?.tracks?.[key], v3=['v3','v3add','v3lock','v3add20'].includes(key), spike=key==='spike', allin=isAllinTrack(key), wick=isWickTrack(key), wk=data?.[key], sp=data?.spike, ai=data?.[key], config=data?.v3, sizing=v3?config?.sizing:data?.sizing;
    const add20=key==='v3add20', addConfig=data?.[key], lock=key==='v3lock', protection=lock?'利润锁价':'保本价';
    const offset=lock?data?.v3lock?.breakeven_offset_bp:data?.breakeven_offset_bp;
    const baseAllocation=v3
      ? `单笔名义本金按评分线性分配：净值 × min(${num(sizing?.fraction*100)}% × (分数 − ${num(sizing?.cut,4)}) / ${num(sizing?.mean_excess,4)}, ${num(sizing?.cap*100)}%)`
      : `每笔最多按当时净值的 ${num(sizing?.fraction*100,0)}% 分配名义本金`;
    const allocationRule=add20
      ? `最多 ${num(addConfig?.slots,0)} 笔资金仓位（主单与已成交加仓合计），${num(addConfig?.leverage,0)} 倍杠杆；每笔成交保证金为成交时已实现净值 ÷ ${num(addConfig?.slots,0)}，名义本金为保证金 × ${num(addConfig?.leverage,0)}；总保证金不超过净值。每笔亏损按该笔保证金封顶，分批平仓按对应份额封顶；主单遇到满仓或保证金不足时保留为影子单`
      :allin
      ? `同一时间仅持有 1 笔资金仓位；开仓保证金为当时全部已实现净值，名义本金为净值 × ${num(ai?.leverage,0)}；单笔亏损按保证金封顶，分批平仓按对应份额封顶`
      :wick
      ? `最多 ${num(wk?.slots,0)} 个资金仓位，${num(wk?.leverage,0)} 倍杠杆；开仓保证金为当时已实现净值 ÷ ${num(wk?.slots,0)}，名义本金为保证金 × ${num(wk?.leverage,0)}；总保证金不超过净值，单笔亏损按该笔保证金封顶`
      :spike
      ? `最多 ${num(sp?.slots,0)} 个资金仓位，${num(sp?.leverage,0)} 倍杠杆；开仓保证金为当时已实现净值 ÷ ${num(sp?.slots,0)}，名义本金为保证金 × ${num(sp?.leverage,0)}；单笔亏损按该笔保证金封顶`
      : `${baseAllocation}，总名义敞口上限 ${num(data?.sizing?.gross,1)} 倍，按剩余额度分配`;
    const wickTarget=key==='live-wick6x3mid'
      ?`触价 5 分钟收盘价到 1.618 的向外距离按该 1.618 价位计算。距离大于 0 且小于 ${num(wk?.midpoint_max_beyond_pct,1)}% 时，整仓止盈取纽约周一高低点的中点；达到该分界时及以上，多单取周一低点，空单取周一高点。`
      :'做多目标为周一低点，做空目标为周一高点。';
    const targets=wick?`${wickTarget}初始止损距开仓价 ${num(wk?.stop_pct,0)}%（多单向下、空单向上），确认收回后移到 1.618。`:allin?`目标为对侧 1.618；确认前设 ${num(ai?.backstop_pct,0)}% 价格兜底止损。`:v3?`分数 ${num(config?.min_score,2)} 至 ${num(config?.far_score,2)}（不含）目标为区间 0.618；从 ${num(config?.far_score,2)} 起目标为对侧 1.618；低于门槛的影子记录仍以近侧周一边界为目标。确认前设 ${num(config?.backstop_pct,0)}% 兜底止损。`:`做多目标为周一低点，做空目标为周一高点。${spike?`确认前设 ${num(sp?.backstop_pct,0)}% 兜底止损。`:''}`;
    return `<p>${trackLabel(key)} · 独立模拟策略。各策略分别记账，初始资金各 ${num(track?.start_equity)} USDT；${allocationRule}。影子记录不占用资金、不改变净值。</p>
      ${wick?`<p>触价那根 5 分钟 K 线收盘时：评分 ≥ ${num(wk?.min_score,2)}、收盘仍在 1.618 外且插出去的部分收回不到 ${num(wk?.max_recovery*100,0)}%、离 1.618 不到 ${num(wk?.max_beyond_pct,0)}%，按收盘价市价开仓（吃单 + 0.10% 滑点）。${wk?.boost?`评分 ≥ ${num(wk.boost_from_score,2)} 时保证金放大 ${num(wk.boost,1)} 倍（观察账户：该阈值由 2025–26 回测事后选出，未经检验）。`:''}${wk?.min_beyond_pct?`只做收盘离 1.618 至少 ${num(wk.min_beyond_pct,1)}% 的单（观察账户：该门槛由回测事后发现，两段时间都成立，待前向检验）。`:''}触价后下一根 1 小时 K 线收盘仍未回到 1.618 以内则市价平；回到以内则止损移到 1.618。仓位已满或保证金不足时保留为影子单。</p>`:''}
      ${allin?`<p>入场分 ≥ ${num(ai?.min_score)} 才记录交易；已有资金仓位时，后续达标触价保留为影子单。完全平仓后净值低于 ${num(ai?.blowup_below,0)} USDT，后台恢复至 ${num(track?.start_equity)} USDT，本金份数加 1，并记录补充本金。累计本金按每份初始资金 × 本金份数计算，本金倍数为净值 ÷ 累计本金，不是交易收益率。已实现交易盈亏剔除补充本金净入账额。</p>`:''}
      ${spike?`<p>入场分 ≥ ${num(sp?.min_score,2)} 且均线排列分 ≥ ${num(sp?.min_order,0)} 才可占用资金仓位。排列分来源 OKX · 15m，按触价时已闭合的 K 线计算，满分 4。高分信号因排列分不足、排列分缺失或仓位已满而未分配资金时，保留为影子单；入场分不足仅保留触价记录。币安排列线尚未接入。</p>`:''}
      ${wick?`<p>收盘价市价入场；${targets}确认周期 ${num(track?.confirm_minutes,0)} 分钟，以 1.618（不是入场价）判断是否收回；收回后止损移到 1.618，不加偏移。</p>`:`<p>1.618 限价入场；${targets}确认周期 ${num(track?.confirm_minutes,0)} 分钟。确认收盘未收回入场价则退出；已收回但未越过${protection}，也在该收盘退出。收回且越过后，止损移至${isAddTrack(key)?'主单':''}入场价向盈利方向偏移 ${num(offset/100)}%（多加、空减）。旧单以实际记录的保护价为准，${lock?'利润锁':'保本'}退出仍有成交费用。</p>`}
      ${isAddTrack(key)?`<p>分数从 ${num(addConfig?.from_score,2)} 起，在主单入场价逆向 ${num(addConfig?.drawdown_pct,0)}% 挂一次加仓，${add20?'加仓成交时按当时净值重新计算保证金和名义本金，占用独立仓位；满仓或保证金不足则取消。':'名义本金上限为主单原始名义本金。'}主单确认收盘前有效。加仓共用主单的确认、保本、兜底和目标。主单提前结束会取消未成交加仓；同分钟先触及加仓再触及兜底时，按后台路径结算。待成交单单列，不计入持仓和盈亏；主单与已成交加仓分别计笔。</p>`:''}
      <p>Maker ${num(data?.fees_bp?.maker/100)}% / Taker ${num(data?.fees_bp?.taker/100)}%（单边）；退出滑点情景 ${num(data?.fees_bp?.report_slippage/100)}%。成交费用以每条记录为准。</p>
      <p>${key==='live-allin3'?'live- 标识触价前规则；当前为模拟账户。评分只读取触价5m开始前已收盘数据；非目标退出的10bp滑点计入净盈亏。':isWickTrack(key)?'live- 标识收盘后可执行的规则；当前为模拟账户，不下真单。按触价5m收盘评分，收盘后市价入场、不回记；开仓和非目标退出各计0.10%滑点。':'原模拟策略按触价5m收盘评分，按回测回记入场。'}所选策略入场分数门槛 ${num(wick?wk?.min_score:allin?ai?.min_score:spike?sp?.min_score:v3?config?.min_score:data?.model?.threshold,4)}，分数不代表胜率。${key==='live-allin3'?'触价列表显示本策略独立触价前评分，门槛0.6':'触价列表共用原始信号，其评分结果按 v2 门槛 '+num(data?.model?.threshold,4)+' 显示'}，资金分配以各策略交易记录为准。模型训练截止 ${esc(data?.model?.trained_before||'—')}；训练行情与当前 OKX 行情存在来源差异。BTC、ETH、XAU、XAG、PAXG、XAUT 仅记录触价。</p>
      <p>统计为所选策略全部已结束资金交易；已结束与触价列表默认显示北京时间今日，往日记录从历史入口按页读取；跨日未平仓触价保留在今日，筛选不改变累计统计。部分平仓立即计入已实现盈亏，已平仓统计仅计完全结束的每笔持仓；策略净值不含浮动盈亏。</p>`;
  }
  const toSwapSymbol=value=>{
    const s=String(value||'').trim().toUpperCase().replace(/[^A-Z0-9-]/g,'');
    if(!s)return '';
    const swap=validSymbol(s)?s:`${s.replace(/-USDT-SWAP$/,'')}-USDT-SWAP`;
    return validSymbol(swap)?swap:'';
  };
  const favoriteButtonHTML=(symbol,favorite)=>`<button type="button" data-rp-favorite="${esc(symbol)}" data-rp-focus="favorite" class="rp-detail-favorite" aria-pressed="${favorite}" aria-label="${favorite?'取消收藏':'收藏'} ${esc(base(symbol))}"><svg width="16" height="16" viewBox="0 0 24 24" fill="${favorite?'currentColor':'none'}" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9Z"/></svg><span>${favorite?'已收藏':'收藏币种'}</span></button>`;
  const breadthTagsHTML=(items,toneCls='')=>items.map(s=>{
    const swap=toSwapSymbol(s);
    if(!swap)return '';
    return `<button type="button" class="rp-breadth-pill${toneCls?' '+toneCls:''}" data-rp-symbol="${esc(swap)}" title="切换主图查看 ${esc(base(swap))} 周一 1.618 K 线">${icons.avatar(base(swap),'rp-avatar rp-avatar-xs')}<span>${esc(base(swap))}</span></button>`;
  }).filter(Boolean).join('');
  function breadthRowHTML(row, state, now, platform='') {
    const event=state.tab==='events', closed=state.tab==='closed', isFunded=funded(row), key=`${state.track}-${state.tab}-${row.id}`;
    if (event) {
      const selected=String(state.breadthId||'')===String(row.id);
      const timeText=date(row.candle_ms), countText=finite(row.n)?`${num(row.n,0)} 币`:'—';
      const newText=finite(row.new_n)&&row.new_n>0?`+${num(row.new_n,0)} 新增`:row.status==='watching'&&finite(row.decision_ms)&&row.decision_ms>now?`剩 ${esc(span(row.decision_ms-now))}`:'碰周一下轨';
      return `<article class="rp-record rp-breadth-signal" data-rp-record="${esc(key)}" data-breadth-id="${esc(row.id)}" data-symbol="${esc(row.symbol)}" data-status="${esc(row.status)}" data-selected="${selected}"><div class="rp-record-main"><button type="button" class="rp-row-select rp-breadth-select" data-rp-breadth="${esc(row.id)}" data-rp-focus="select" aria-pressed="${selected}" aria-label="查看 ${timeText} 全市场下轨宽度详情"></button><span class="rp-breadth-when"><strong>${timeText}</strong><small>${esc(base(row.symbol))} ${row.status==='taken'?'实盘':'事件'}</small></span><span class="rp-breadth-count"><strong>${countText}</strong><small class="${finite(row.new_n)&&row.new_n>0?'rp-negative':''}">${esc(newText)}</small></span><span class="rp-breadth-chip ${BREADTH_TONE[row.status]||'is-muted'}">${esc(signalStatus(row))}</span></div></article>`;
    }
    const value=closed?(isFunded?`${signed(row.pnl)} <small>USDT</small>`:`${bp(row.net_bp)} · 不计入资金`):bp(row.unrealized_bp);
    const tag=`<span class="rp-breadth-tag${isFunded?' is-funded':''}">${esc(allocation(row))}</span>`;
    const selected=state.trade===String(row.id), toneClass=closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp);
    const colPrice=closed?price(row.exit_price):price(row.mark??row.entry);
    return `<article class="rp-record rp-breadth-position" data-rp-record="${esc(key)}" data-symbol="${esc(row.symbol)}" data-selected="${selected}"><div class="rp-record-main"><button type="button" class="rp-row-select" data-rp-trade="${esc(row.id)}" data-rp-focus="select" aria-pressed="${selected}" aria-label="查看 ${esc(base(row.symbol))} ${closed?'历史交易':'持仓'} K 线"></button>${coinHTML(row,platform,`${tag} · <span class="${toneClass}">${date(closed?row.exit_ms:row.fill_ms)}</span>`,state.period)}<span class="rp-col-price">${colPrice}</span><span class="rp-col-val ${toneClass}">${value}</span></div></article>`;
  }
  function cloudRowHTML(row, state, now, {platform='',carried=false}={}) {
    const event=state.tab==='events', closed=state.tab==='closed', isFunded=funded(row), key=`${state.track}-${state.tab}-${row.id}`;
    const value=closed ? (isFunded?`${signed(row.pnl)} <small>USDT</small>`:'影子') : bp(row.unrealized_bp);
    const selected=event?state.symbol===row.symbol:state.trade===String(row.id);
    const selectAttr=event?`data-rp-symbol="${esc(row.symbol)}"`:`data-rp-trade="${esc(row.id)}"`;
    const midPrice=event?price(row.entry??row.level):closed?price(row.exit_price):price(row.mark??row.entry);
    const rightVal=event?`<span class="rp-col-status">${esc(signalStatus(row))}</span>`:`<span class="rp-col-val ${closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp)}">${value}</span>`;
    const sub=`<span class="${row.side===1?'rp-positive':row.side===-1?'rp-negative':''}">${sideLabel(row)}</span> · ${event?date(row.candle_ms):`<span class="${closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp)}">${date(closed?row.exit_ms:row.fill_ms)}</span>`}${carried?'<span class="rp-held-tag">持仓</span>':''}`;
    return `<article class="rp-record rp-cloud-record" data-rp-record="${esc(key)}" data-symbol="${esc(row.symbol)}" data-selected="${selected}"><div class="rp-record-main"><button type="button" class="rp-row-select" ${selectAttr} data-rp-focus="select" aria-pressed="${selected}" aria-label="查看 ${esc(base(row.symbol))} ${event?'信号':'持仓'} K 线"></button>${coinHTML(row,platform,sub,state.period)}<span class="rp-col-price">${midPrice}</span>${rightVal}</div></article>`;
  }
  function tl4hRowHTML(row, state, now, {platform='',carried=false}={}) {
    const event=state.tab==='events', closed=state.tab==='closed', isFunded=funded(row), key=`${state.track}-${state.tab}-${row.id}`;
    const value=closed ? (isFunded?`${signed(row.pnl)} <small>USDT</small>`:'跳过') : bp(row.unrealized_bp);
    const selected=event?state.symbol===row.symbol:state.trade===String(row.id);
    const selectAttr=event?`data-rp-symbol="${esc(row.symbol)}"`:`data-rp-trade="${esc(row.id)}"`;
    const midPrice=event?price(row.entry??row.level):closed?price(row.exit_price??row.entry):price(row.mark??row.entry);
    const rightVal=event?`<span class="rp-col-status">${esc(signalStatus(row))}</span>`:`<span class="rp-col-val ${closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp)}">${value}</span>`;
    const leg=row.tag?`${esc(row.tag)} · `:'';
    const sub=`<span class="${row.side===1?'rp-positive':row.side===-1?'rp-negative':''}">${leg}${sideLabel(row)}</span> · ${event?date(row.candle_ms):`<span class="${closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp)}">${date(closed?row.exit_ms:row.fill_ms)}</span>`}${carried?'<span class="rp-held-tag">持仓</span>':''}`;
    return `<article class="rp-record rp-cloud-record" data-rp-record="${esc(key)}" data-symbol="${esc(row.symbol)}" data-selected="${selected}"><div class="rp-record-main"><button type="button" class="rp-row-select" ${selectAttr} data-rp-focus="select" aria-pressed="${selected}" aria-label="查看 ${esc(base(row.symbol))} ${event?'4H趋势线信号':'持仓'} K 线"></button>${coinHTML(row,platform,sub,row.side===-1?'4H':'1H')}<span class="rp-col-price">${midPrice}</span>${rightVal}</div></article>`;
  }
  function rowHTML(row, state, now, {platform='',carried=false}={}) {
    if (isBreadthRow(row)) return breadthRowHTML(row, state, now, platform);
    if (isCloudRow(row)) return cloudRowHTML(row, state, now, {platform,carried});
    if (isTl4hRow(row)) return tl4hRowHTML(row, state, now, {platform,carried});
    const event=state.tab==='events', closed=state.tab==='closed', isFunded=funded(row);
    const key=`${state.track}-${state.tab}-${row.id}`;
    const value=closed ? (isFunded?`${signed(row.pnl)} <small>USDT</small>`:'不计入资金') : bp(row.unrealized_bp);
    const selected=event?state.symbol===row.symbol:state.trade===String(row.id);
    const selectAttr=event?`data-rp-symbol="${esc(row.symbol)}"`:`data-rp-trade="${esc(row.id)}"`;
    const orderMeta=event||state.track==='spike'?`<span class="rp-order-meta" title="OKX · 15m · 触价时排列分">${esc(orderLabel(row.ema_order))}${!event&&!isFunded?` · ${esc(allocation(row))}`:''}</span>`:!event&&['allin3','v3add20','live-allin3','live-wick6x3','live-wick6x3mid','live-wick3x3','live-wick6x3hi','live-wick3x3far'].includes(state.track)&&!isFunded?`<span class="rp-order-meta">${esc(allocation(row))}</span>`:'';
    const valTone=event?'':closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp);
    const colPrice=event?price(row.level):closed?price(row.exit_price??row.entry):price(row.mark??row.entry);
    const colVal=event?'':`<span class="rp-col-val ${valTone}">${closed?(isFunded?signed(row.pnl):'影子'):value}</span>`;
    const sub=`<span class="${row.side===1?'rp-positive':row.side===-1?'rp-negative':''}">${sideLabel(row)}</span>${!event&&isAddTrack(state.track)?` · ${esc(legLabel(row))}`:''} · ${date(event?row.candle_ms:closed?row.exit_ms:row.fill_ms)}${carried?'<span class="rp-held-tag">持仓</span>':''}${orderMeta}`;
    return `<article class="rp-record" data-rp-record="${esc(key)}" data-symbol="${esc(row.symbol)}" data-selected="${selected}"><div class="rp-record-main"><button type="button" class="rp-row-select" ${selectAttr} data-rp-focus="select" aria-pressed="${selected}" aria-label="查看 ${esc(base(row.symbol))} ${event?'触价':'开仓'} K 线"></button>${coinHTML(row,platform,sub,state.period)}<span class="rp-col-price">${colPrice}</span>${colVal}${scoreHTML(row.score)}</div></article>`;
  }
  function detailHTML(row, state, now, {favorite=false,platform=''}={}) {
    if (!row) return '';
    const event=state.tab==='events', closed=state.tab==='closed', isFunded=funded(row);
    if (isBreadthRow(row)) {
      if (event) {
        const syms=Array.isArray(row.symbols)?row.symbols:[];
        const newSyms=Array.isArray(row.new_symbols)?row.new_symbols:[];
        const fields=cell('触发窗口 · 北京',date(row.candle_ms))+cell('首次碰下轨',finite(row.n)?`${num(row.n,0)} 个币`:'—')+cell('观察期新增',finite(row.new_n)?`${row.new_n>0?'+':''}${num(row.new_n,0)} 个币`:'0 个币')+cell('事件状态',esc(signalStatus(row)));
        const more=detail('观察结束 · 北京',date(row.decision_ms))+detail('实盘执行','SOL-USDT-SWAP（1 倍全仓）')+detail('对照跟踪','BTC · ETH 同额影子记录')+detail('筛选门槛','同一 5m K 线 31–62 币首碰下轨，30 分钟无新增');
        const allBlock=syms.length?`<div class="rp-breadth-pool"><small>首次碰下轨币种（${syms.length} 个 · 点击看图）</small><div class="rp-breadth-tags">${breadthTagsHTML(syms)}</div></div>`:`<div class="rp-breadth-pool"><small>该历史事件未附带全部币种明细 · 快捷查看基准币</small><div class="rp-breadth-tags">${breadthTagsHTML(['SOL','BTC','ETH'])}</div></div>`;
        const newBlock=newSyms.length?`<div class="rp-breadth-pool is-new-pool"><small>30 分钟观察期新增碰下轨（${newSyms.length} 个）</small><div class="rp-breadth-tags">${breadthTagsHTML(newSyms,'is-new')}</div></div>`:'';
        return `<div class="rp-detail-fields">${fields}</div>${allBlock}${newBlock}<dl class="rp-detail-dl">${more}</dl>`;
      }
      const value=closed?(isFunded?`${signed(row.pnl)} USDT`:`${bp(row.net_bp)} · 不计入资金`):bp(row.unrealized_bp);
      const held=Math.min(1,Math.max(0,(now-row.fill_ms)/Math.max(1,row.decision_ms-row.fill_ms)));
      const progress=closed?'':`<div class="rp-hold-progress"><span style="--rp-hold:${(held*100).toFixed(1)}%" aria-hidden="true"></span><small>持有 ${esc(span(now-row.fill_ms))} / 6天</small><small>到期 ${date(row.decision_ms)} 平仓</small></div>`;
      const fields=cell('买入价',price(row.entry))+cell('6天到期',date(row.decision_ms))+cell('模拟状态',esc(stage(row,now)))+cell(closed?'已实现盈亏':'参考浮动收益',value,closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp))+cell(closed?'平仓时间 · 北京':'买入时间 · 北京',date(closed?row.exit_ms:row.fill_ms));
      const more=detail('名义本金',isFunded?`${num(row.notional)} USDT · 1 倍`:'对照记录，不占用资金')+detail('止损','不设 · 第 6 天按 1 分钟开盘价平仓')+(closed?detail('平仓价格',price(row.exit_price))+detail('毛收益',bp(row.gross_bp))+detail('手续费',finite(row.fee_bp)?`${num(row.fee_bp/100)}%`:'—')+detail('净收益',bp(row.net_bp)):detail('后台参考报价',price(row.mark)));
      const tvHref=list.tradingViewURL(row.symbol,platform,state.period);
      return `<div class="rp-sel-toolbar">${favoriteButtonHTML(row.symbol,favorite)}<div class="rp-breadth-tags">${breadthTagsHTML(['SOL','BTC','ETH'])}</div></div>${progress}<div class="rp-detail-fields">${fields}</div><dl class="rp-detail-dl">${more}</dl><div class="rp-sel-links">${closed?`<button type="button" class="rp-chart-link" data-rp-focus="chart" data-rp-trade="${esc(row.id)}">查看开仓时段 K 线 ↗</button>`:`<button type="button" class="rp-chart-link" data-rp-symbol="${esc(row.symbol)}">主图查看 ${esc(base(row.symbol))} ↗</button>`}<a class="rp-chart-link is-tv" href="${esc(tvHref)}" ${tvHref.startsWith('https:')?'target="_blank"':''} rel="noopener noreferrer">TradingView ↗</a></div>`;
    }
    if (isCloudRow(row)) {
      const value=closed?(isFunded?`${signed(row.pnl)} USDT`:'不计入资金'):bp(row.unrealized_bp);
      const fields=event?cell('参考开仓价',price(row.entry??row.level))+cell('策略方向',esc(sideLabel(row)))+cell('信号结果',esc(signalStatus(row)))+cell('12H 确认 · 北京',date(row.candle_ms))
        :cell('开仓均价',price(row.entry))+cell('退出目标',targetLabel(row,state.track))+cell('模拟状态',`${esc(stage(row,now))}<small class="rp-allocation">${esc(allocation(row))}</small>`)+cell(closed?'已实现盈亏':'参考浮动收益',value,closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp))+cell(closed?'退出时间 · 北京':'12H 确认 · 北京',date(closed?row.exit_ms:row.confirmed_ms));
      const more=event?detail('初次观测',date(row.observed_ms))+detail('决策结果',esc(signalStatus(row)))+(row.reason?detail('原因说明',esc(row.reason)):'')
        :detail('入场时间',date(row.fill_ms))+detail('12H 确认收盘',date(row.confirmed_ms))+detail('名义本金',`${num(row.notional)} USDT${finite(row.leverage)?` · ${num(row.leverage,1)}×`:''}`)+detail('固定信号止损',finite(row.backstop)?price(row.backstop):'—')
          +(closed?detail('退出价格',price(row.exit_price))+detail('净收益',bp(row.net_bp))+detail('净盈亏',`${signed(row.pnl)} USDT`):detail('最新估值价',price(row.mark))+detail('参考浮动盈亏',finite(row.unrealized_pnl)?`${signed(row.unrealized_pnl)} USDT`:'—')+detail('2R 减仓窗止',date(row.decision_ms)));
      const tvHref=list.tradingViewURL(row.symbol,platform,'12H');
      return `<div class="rp-sel-toolbar">${favoriteButtonHTML(row.symbol,favorite)}</div><div class="rp-detail-fields">${fields}</div><dl class="rp-detail-dl">${more}</dl><div class="rp-sel-links">${closed?`<button type="button" class="rp-chart-link" data-rp-focus="chart" data-rp-trade="${esc(row.id)}">查看开仓时段 K 线 ↗</button>`:`<a class="rp-chart-link" data-rp-focus="chart" href="${esc(signalChartLink(row.symbol,row.event_id)||chartLink(row.symbol,state.track))}">${row.event_id?'本次 12H 云带信号':'该合约最近的 12H 信号'} ↗</a>`}<a class="rp-chart-link is-tv" href="${esc(tvHref)}" ${tvHref.startsWith('https:')?'target="_blank"':''} rel="noopener noreferrer">TradingView ↗</a></div>`;
    }
    if (isTl4hRow(row)) {
      const value=closed?(isFunded?`${signed(row.pnl)} USDT`:'跳过 · 不计入资金'):bp(row.unrealized_bp);
      const tf=row.side===-1?'4H':'1H';
      const volText=finite(row.vol24h_usdt)?`${num(row.vol24h_usdt/1e4,0)} 万 USDT`:'—';
      const reasonText=row.reason?(TL4H_REASON[row.reason]||row.reason):'';
      const fields=event
        ?cell('4H 压力线参考价',price(row.entry??row.level))+cell('策略腿',`${esc(row.tag||'4H趋势线')} · ${esc(sideLabel(row))}`)+cell('信号结果',esc(signalStatus(row)))+cell('确认时间 · 北京',date(row.candle_ms))
        :cell('开仓价',price(row.entry))+cell('退出目标',targetLabel(row,state.track))+cell('模拟状态',`${esc(stage(row,now))}<small class="rp-allocation">${esc(allocation(row))}</small>`)+cell(closed?'已实现盈亏':'参考浮动收益',value,closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp))+cell(closed?'平仓时间 · 北京':'开仓时间 · 北京',date(closed?row.exit_ms:row.fill_ms));
      const more=event
        ?detail('24h 成交额',volText)+detail('固定止损',`${price(row.stop)}${finite(row.stop_pct)?` (${num(row.stop_pct,2)}%)`:''}`)+(finite(row.target)?detail('5R 限价止盈',price(row.target)):'')+(row.btc_bull!=null?detail('BTC 4H 云带',row.btc_bull?'绿云多头':'红云空头'):'')+(row.own_bull!=null?detail('本币 1H 云带',row.own_bull?'绿云多头':'红云空头'):'')+(reasonText?detail('原因说明',esc(reasonText)):'')
        :detail('策略腿',`${esc(row.tag||'4H趋势线')} · ${esc(sideLabel(row))}`)+detail('名义本金',isFunded?`${num(row.notional)} USDT${finite(row.margin_usdt)?` (保证金 ${num(row.margin_usdt)}U · 3×)`:''}`:'跳过记录，不占用资金')+detail('固定止损',`${price(row.backstop)}${finite(row.stop_pct)?` (${num(row.stop_pct,2)}%)`:''}`)+(finite(row.target)?detail('5R 限价止盈',price(row.target)):'')+detail('最长持仓到期',date(row.decision_ms))
          +(closed?detail('退出价格',price(row.exit_price))+detail('毛收益',bp(row.gross_bp))+detail('手续费',finite(row.fee_bp)?`${num(row.fee_bp/100)}%`:'—')+detail('净收益',bp(row.net_bp))+detail('净盈亏',`${signed(row.pnl)} USDT`):detail('最新估值价',price(row.mark))+detail('参考浮动盈亏',finite(row.unrealized_pnl)?`${signed(row.unrealized_pnl)} USDT`:'—'));
      const tvHref=list.tradingViewURL(row.symbol,platform,tf);
      return `<div class="rp-sel-toolbar">${favoriteButtonHTML(row.symbol,favorite)}</div><div class="rp-detail-fields">${fields}</div><dl class="rp-detail-dl">${more}</dl><div class="rp-sel-links">${closed?`<button type="button" class="rp-chart-link" data-rp-focus="chart" data-rp-trade="${esc(row.id)}">查看开仓时段 K 线 ↗</button>`:`<button type="button" class="rp-chart-link" data-rp-symbol="${esc(row.symbol)}">主图查看 ${esc(base(row.symbol))} ↗</button>`}<a class="rp-chart-link is-tv" href="${esc(tvHref)}" ${tvHref.startsWith('https:')?'target="_blank"':''} rel="noopener noreferrer">TradingView ↗</a></div>`;
    }
    const value=closed?(isFunded?`${signed(row.pnl)} USDT`:'不计入资金'):bp(row.unrealized_bp);
    const fields=event?cell('触及 1.618',price(row.level))+cell(targetLabel(row),price(row.target))+cell('评分结果',esc(signalStatus(row)))+cell('入场分数',finite(row.score)?num(row.score,4):'—')+cell('触价时间 · 北京',date(row.candle_ms))
      :cell(row.parent_id?'加仓入场价':'1.618 入场价',price(row.entry))+cell(targetLabel(row,state.track,state.v3),price(row.target))+cell('模拟状态',`${esc(stage(row,now))}<small class="rp-allocation">${esc(allocation(row))}</small>`)+cell(closed?'已实现盈亏':'参考浮动收益',value,closed?(isFunded?tone(row.pnl):''):tone(row.unrealized_bp))+cell(closed?'退出时间 · 北京':'确认时间 · 北京',date(closed?row.exit_ms:row.decision_ms));
    const more=event?detail('观测时间',date(row.observed_ms))+detail('归属周一',esc(row.week))+detail('周一高点',price(row.high))+detail('周一低点',price(row.low))+detail('评分说明','通过评分表示满足入场门槛，是否计入资金以对应轨道的交易记录为准。')+(row.error?detail('读取错误',esc(row.error)):'')
      :detail('入场时间',date(row.fill_ms))+detail('确认时间',date(row.decision_ms))+detail('名义本金',isFunded?`${num(row.notional)} USDT`:'影子记录，不占用资金')+detail('保护止损',row.be_from_ms?`${price(stopPrice(row))} · ${date(row.be_from_ms)} 起生效`:finite(row.backstop)?`${price(row.backstop)} · 确认前兜底`:'未启用入场价止损')+(isAddTrack(state.track)?detail('交易关联',esc(legLabel(row))):'')+(row.parent_id?detail('主单确认参考价',price(row.reclaim_ref)):'')+(closed?detail('退出价格',price(row.exit_price))+detail('毛收益',bp(row.gross_bp))+detail('手续费',finite(row.fee_bp)?`${num(row.fee_bp/100)}%`:'—')+detail('净收益',bp(row.net_bp))+detail('滑点情景净收益',bp(row.net_slip_bp)):detail('后台参考报价',price(row.mark))+detail('入场分数',finite(row.score)?num(row.score,4):'—'))+(row.note?detail('记录说明',esc(funded(row)?row.note:allocation(row))):'');
    const orderInfo=detail('触价时均线排列',`${esc(orderLabel(row.ema_order))} · OKX · 15m`);
    const closeButton=!event&&!closed&&isFunded&&finite(row.remaining_notional)&&row.remaining_notional>0?`<div class="rp-position-actions"><span>持仓 ${num(row.remaining_notional)} USDT${row.remaining_notional<row.notional?` · 已减 ${num((1-row.remaining_notional/row.notional)*100,1)}%`:''}</span><button type="button" data-rp-close="${esc(row.id)}" aria-label="模拟平仓 ${esc(base(row.symbol))}">平仓</button></div>`:'';
    const exits=Array.isArray(row.exits)&&row.exits.length?`<div class="rp-exits"><strong>逐笔平仓</strong>${row.exits.map(x=>`<p>${date(x.exit_ms)} · ${esc(reason(x.reason,row.track))} · ${price(x.notional/row.entry)} ${esc(base(row.symbol))}<br>成交 ${price(x.price)} · 净盈亏 ${signed(x.pnl)} USDT</p>`).join('')}</div>`:'';
    const tvHref=list.tradingViewURL(row.symbol,platform,state.period);
    return `${closeButton}<div class="rp-sel-toolbar">${favoriteButtonHTML(row.symbol,favorite)}<a class="rp-sel-patrol" href="${esc(list.inspectionURL(row.symbol,state.period))}" data-rp-focus="patrol">巡检 K 线详情 ↗</a></div><div class="rp-detail-fields">${fields}</div><dl class="rp-detail-dl">${orderInfo}${more}</dl>${exits}<div class="rp-sel-links">${closed?`<button type="button" class="rp-chart-link" data-rp-focus="chart" data-rp-trade="${esc(row.id)}">查看开仓时段 K 线 ↗</button>`:`<a class="rp-chart-link" data-rp-focus="chart" href="${esc(chartLink(row.symbol,state.track))}">查看 ${esc(base(row.symbol))} 的 1.618 图表 ↗</a>`}<a class="rp-chart-link is-tv" href="${esc(tvHref)}" ${tvHref.startsWith('https:')?'target="_blank"':''} rel="noopener noreferrer">TradingView ↗</a></div>`;
  }
  const eventLabels={week:'周一触价',month:'月首周触价',cloud:'12H 云带',trendline:'1H 突破 4H 趋势线',alarm:'全市场报警'};
  function publicRecordNote(source){
    if(source==='trendline')return '近 30 天内，突破后先涨到突破收盘价的 110%，后续跌破前低也保留。达到目标前先跌破前低就移出。前低取突破当根及前 10 根 1H 的最低价。';
    if(source==='cloud')return '按 12H 云带信号确认时间记录。';
    return '按币种显示首次触及 1.618 的记录；收回状态以对应周期的收盘价核对。';
  }
  function strategyProcessing(row,currentTrack){
    const state=row.touch_detail_state, result=row.processing;
    if(state==='error'||state==='missing'){
      return `<p role="status" class="rp-event-status">${state==='missing'?'未找到这次触价':'事件读取失败'} <button type="button" data-rp-touch-retry>重新读取</button></p>`;
    }
    if(!result)return '<p role="status" class="rp-event-status">正在读取策略记录…</p>';
    if(result.status==='not_applicable')return '';
    const outcomes={funded:'资金开仓',shadow:'影子记录',pending_fill:'等待成交',no_record:'无处理记录'};
    const notes={no_slot:'仓位已满',no_capacity:'保证金不足',busy:'已有持仓',order_missing:'排列分缺失'};
    const accounts=Array.isArray(result.accounts)?result.accounts:[];
    const recorded=accounts.filter(a=>a.status!=='no_record');
    const missing=accounts.filter(a=>a.status==='no_record');
    const statuses={identity_mismatch:'账本时间与触价不一致',pending_score:'等待触价 5m 收盘评分',feature_error:'评分读取失败',excluded:'策略排除该合约',unavailable:'策略账本暂不可用'};
    function accountLine(a){
      const note=a.status==='shadow'&&(notes[a.note]||(/^order_[0-4]$/.test(a.note)?'排列分不足':''));
      const link=Number.isSafeInteger(a.position_id)&&a.position_id>0&&TRACKS.includes(a.track)&&a.stage&&a.stage!=='pending_fill'
        ?'#signals?'+new URLSearchParams({pane:'reclaim',track:a.track,tab:a.stage==='closed'?'closed':'open',scope:a.status==='shadow'?'shadow':'funded',trade:String(a.position_id),period:'5m',ledger:'1'}):'';
      const name=esc(trackLabel(a.track));
      return `<div class="rp-event-outcome" data-outcome="${esc(a.status)}">${link?`<a href="${esc(link)}" aria-label="${name} 本笔模拟明细">${name} ↗</a>`:`<span>${name}</span>`}<b>${esc(outcomes[a.status]||'状态待核对')}${note?' · '+esc(note):''}</b></div>`;
    }
    const pinned=accounts.find(a=>a.track===currentTrack);
    const visible=[...new Set([pinned,...recorded.filter(a=>a.track.startsWith('live-')),...recorded].filter(Boolean))].slice(0,4);
    const rest=[...recorded,...missing].filter(a=>!visible.includes(a));
    return `<section class="rp-event-processing"><h4>本次策略处理</h4>
      ${statuses[result.status]?`<p role="status">${statuses[result.status]}</p>`:''}
      ${visible.length?`<div class="rp-event-outcomes">${visible.map(accountLine).join('')}</div>`:''}${rest.length?`<details data-event-accounts><summary>其余 ${rest.length} 个账户 · 无记录 ${rest.filter(a=>a.status==='no_record').length}</summary><div class="rp-event-outcomes">${rest.map(accountLine).join('')}</div></details>`:''}
      ${!accounts.length&&!statuses[result.status]?'<p>无处理记录</p>':''}</section>`;
  }
  function touchDetailHTML(row, {source='week',score=null,period='15m',favorite=false,platform='',currentTrack='',returnUrl=''}={}) {
    if (!row) return '';
    const cloud=source==='cloud', upper=cloud?row.side===-1:row.side==='upper', coin=base(row.symbol);
    const when=cloud?row.confirmed_ms:(row.candle_ms??row.occurred_ms??row.observed_ms);
    const lvl=price(cloud?row.entry:row.level), tvHref=list.tradingViewURL(row.symbol,platform,cloud?'12H':period);
    if(source==='alarm'){
      const phase={trigger:'触发时已纳入',later:'后续新增'}[row.member_phase]||'报警成员';
      const when=row.observed_ms??row.candle_ms;
      const alarmScoreLabel=row.score_basis==='pre_touch'?'触价前分':row.score_basis==='touch_close'?'5m 收盘分':'模型评分';
      return `<div class="rp-event-facts"><span>${alarmScoreLabel} <b>${finite(row.score)?num(row.score,4):'—'}</b></span><span>1.618 价 <b>${price(row.level)}</b></span><span>${finite(when)?date(when)+' 北京':'触价时间未记录'}</span></div>
        <div class="rp-event-facts"><span>${phase}${finite(row.price)?' · 实际触价 <b>'+price(row.price)+'</b>':''}</span><span>报警 ${date(row.alert_ms)} 北京</span></div>
        <div class="rp-event-actions">${favoriteButtonHTML(row.symbol,favorite)}<a href="${esc(tvHref)}" ${tvHref.startsWith('https:')?'target="_blank"':''} rel="noopener noreferrer">TradingView ↗</a></div>`;
    }
    const labels={reclaimed:'已收回',not_reclaimed:'未收回',pending:'待收盘',unavailable:'缺数据'};
    const reclaimCells=cloud?'':`<div class="rp-touch-reclaims">${['1H','4H','12H'].map(p=>{
      const v=row.reclaims?.[p], st=v?.status||'unavailable';
      const label=st==='pending'&&v?.reason!=='candle_not_closed'?'核对中':labels[st]||labels.unavailable;
      const title=`${p} ${label}${finite(v?.close)?` · 收盘 ${price(v.close)}`:''}`;
      return `<span class="rp-reclaim-pill" data-mark="${esc(st==='pending'&&v?.reason!=='candle_not_closed'?'checking':st)}" title="${esc(title)}"><b>${p}</b> ${esc(label)}</span>`;
    }).join('')}</div>`;
    const processing=row.processing;
    const eventScore=processing?processing.score:(Object.hasOwn(row,'score')?row.score:score);
    const basis=processing?.score_basis||row.score_basis;
    const scoreLabel=basis==='pre_touch'?'触价前分':basis==='touch_close'?'5m 收盘分':'事件评分';
    const pre=processing?.pre_touch_score;
    const scoreHTML=source==='week'?`<div class="rp-event-scores"><span>${scoreLabel} <b>${finite(eventScore)?num(eventScore,4):'—'}</b></span>${finite(pre)?`<span>live-allin3 触价前分 <b>${num(pre,4)}</b></span>`:''}</div>`:'';
    const patrol=list.inspectionURL(row.symbol,period,{source,event_id:row.event_id,candle_ms:row.candle_ms,observed_ms:when,return_url:returnUrl});
    const cloudLink=signalChartLink(row.symbol,row.id);
    const label=cloud?'参考入场':'触价';
    const recorded=!cloud&&finite(row.observed_ms)&&finite(when)&&Math.floor(row.observed_ms/60000)!==Math.floor(when/60000)
      ?`<small>记录于 ${date(row.observed_ms)} 北京</small>`:'';
    const unread=['missing','error'].includes(row.touch_detail_state);
    if(unread&&!finite(row.level))return strategyProcessing(row,currentTrack);
    return `<div class="rp-event-facts"><span>${label} <b>${lvl}</b></span><span>${date(when)} 北京</span>${recorded}</div>
      ${scoreHTML}${reclaimCells}${source==='week'||row.touch_detail_state==='error'||row.touch_detail_state==='missing'?strategyProcessing(row,currentTrack):''}
      <div class="rp-event-actions">${favoriteButtonHTML(row.symbol,favorite)}<a href="${esc(cloud?cloudLink:patrol)}" data-rp-focus="patrol">${cloud?'云带图表':'巡检 K 线'} ↗</a><a href="${esc(tvHref)}" ${tvHref.startsWith('https:')?'target="_blank"':''} rel="noopener noreferrer">TradingView ↗</a></div>`;

  }
  const MOBILE_PERIOD_LABELS={'1m':'1分钟','2m':'2分钟','3m':'3分钟','5m':'5分钟','15m':'15分钟','30m':'30分钟','1H':'1小时','4H':'4小时','12H':'12小时','1D':'1天'};
  const PERIOD_STEP_SEC={'1m':60,'2m':120,'3m':180,'5m':300,'15m':900,'30m':1800,'1H':3600,'4H':14400,'12H':43200,'1D':86400};
  function formatBarCountdown(period,nowMs=Date.now()){
    const step=PERIOD_STEP_SEC[period];
    if(!step||!finite(nowMs))return '';
    const nowSec=Math.floor(nowMs/1000);
    const rem=Math.max(0,(Math.floor(nowSec/step)+1)*step-nowSec);
    const h=Math.floor(rem/3600),m=Math.floor((rem%3600)/60),s=rem%60;
    const pad=n=>String(n).padStart(2,'0');
    return h>0?`${pad(h)}:${pad(m)}:${pad(s)}`:`${pad(m)}:${pad(s)}`;
  }
  const api={isBreadthTrack,isBreadthRow,isCloudTrack,isCloudRow,isTl4hTrack,isTl4hRow,CLOUD,SELECTABLE_TRACKS,projectCloudForward,breadthRowHTML,cloudRowHTML,tl4hRowHTML,detailHTML,touchDetailHTML,span,finite,esc,num,signed,bp,price,funded,detailPending,orderLabel,marginLeverage,TRACKS,trackLabel,targetLabel,stopPrice,stage,signalStatus,allocation,route,chartLink,signalChartLink,validate,summary,refillTotal,capitalLabel,capitalHTML,refillsHTML,rows,dayStart,heldSignals,historyContext,createHistory,createFeed,rowHTML,pendingHTML,rulesHTML,publicRecordNote,MOBILE_PERIOD_LABELS,formatBarCountdown};
  if(typeof module!=='undefined' && module.exports){module.exports=api;return;}
  const root=document.getElementById('monday-reclaim-paper');
  if(!root)return;
  const isMobile=()=>{const fn=typeof matchMedia==='function'?matchMedia:window.matchMedia;return !!(fn&&fn('(max-width:700px)').matches);};
  let state=route(), pageActive=false, mounted=false, shown=50, signature='', refillSignature='', selSignature='', chart=null, chartSettings=null, pinned=null, ma=false, internal=false, indicatorsOpen=false, recordsOpen=false, sheet=null, watch=null, chartSymbol='', closer=null, analytics=null,preferences=null,platform='',focus=null,book=null,drawings=null,backtest=null,replay=null,liveState=null;
  let signalSource=PUBLIC_SOURCES.includes(state.source)?state.source:'week',lastNonAlarmSignalSource=signalSource==='alarm'?'week':signalSource,ledgerTab=state.tab&&['events','open','closed'].includes(state.tab)?state.tab:'open';
  let sidebarView=sidebarViewForRoute({},state), primaryView=sidebarView==='ledger'?'ledger':'signals', mobileTab='chart', lastListMobileTab='signals', moreSub='analytics', selDetailCollapsed=true, chosenBreadthId='', chosenTouchRow=null;
  let mobileLegendCollapsed=false, mobilePeriodSheetOpen=false, mobileMoreSheetOpen=false, countdownTimer=null;
  let storedLedger=null;
  const ledgerPreference='spike.reclaim.ledgerOpen';
  try{storedLedger=window.sessionStorage.getItem(ledgerPreference);}catch{}
  let keepLedgerOpen=storedLedger!=null?storedLedger==='1':!isMobile();
  if(keepLedgerOpen)state.ledger='1';
  const MIN_SIDEBAR=220,MAX_SIDEBAR=480,DEFAULT_SIDEBAR=308,SIDEBAR_KEY='spike.reclaim.sidebarWidth';
  let sidebarWidth=DEFAULT_SIDEBAR;
  const clampSidebarWidth=v=>{const n=Number(v);return Number.isFinite(n)?Math.round(Math.min(MAX_SIDEBAR,Math.max(MIN_SIDEBAR,n))):DEFAULT_SIDEBAR;};
  try{const saved=window.localStorage.getItem(SIDEBAR_KEY);if(saved!=null)sidebarWidth=clampSidebarWidth(saved);}catch{}
  function applySidebarWidth(width,persist=false){
    sidebarWidth=clampSidebarWidth(width);
    const px=`${sidebarWidth}px`;
    root.style.setProperty('--rp-sidebar-width',px);
    document.body?.style?.setProperty('--rp-sidebar-width',px);
    root.querySelector('[data-rp-action="sidebar-resize"]')?.setAttribute('aria-valuenow',String(sidebarWidth));
    if(persist){try{window.localStorage.setItem(SIDEBAR_KEY,String(sidebarWidth));}catch{}}
  }
  function syncBodyLedger(){
    const open=pageActive&&recordsOpen&&!root.classList.contains('is-replay');
    document.body?.classList?.toggle('reclaim-ledger-open',open);
    const activeVisible=Boolean(pageActive&&!root.hidden);
    document.body?.classList?.toggle('reclaim-replay-active',Boolean(activeVisible&&root.classList.contains('is-replay')));
    document.body?.classList?.toggle('reclaim-chart-focused',Boolean(activeVisible&&root.classList.contains('is-chart-focused')));
  }
  let touchList=null,chosenTouch='',sourceHint='',touchDetailController=null,touchDetailEpoch=0,touchDetailKey='',touchDetailTimer=null;
  let scoreRows=null,touchScores=null;
  function activeSignalSource(){return PUBLIC_SOURCES.includes(state.source)?state.source:signalSource;}
  function touchSource(){return sidebarView==='signals'?activeSignalSource():'paper';}
  function cancelTouchDetail(){touchDetailEpoch++;clearTimeout(touchDetailTimer);touchDetailTimer=null;touchDetailController?.abort();touchDetailController=null;}
  function scheduleTouchRefresh(source,eventId,seed){
    clearTimeout(touchDetailTimer);touchDetailTimer=null;
    if(!pageActive||document.hidden||state.source!==source||state.event_id!==eventId)return;
    touchDetailTimer=setTimeout(()=>{
      touchDetailTimer=null;
      if(pageActive&&!document.hidden&&state.source===source&&state.event_id===eventId)requestTouchEvent(source,eventId,seed,true);
    },15000);
  }
  function clearTouchSelection(clearRoute=true){
    cancelTouchDetail();touchDetailKey='';chosenTouch='';chosenTouchRow=null;
    if(clearRoute){delete state.event_id;delete state.cloud;}
  }
  function requestTouchEvent(source,eventId,seed=null,force=false){
    const parts=parseTouchEventId(source,eventId);if(!parts)return;
    const key=source+'|'+eventId;
    if(!force&&key===touchDetailKey&&(chosenTouchRow?.touch_detail_state==='ready'||chosenTouchRow?.touch_detail_state==='loading'))return;
    cancelTouchDetail();const epoch=touchDetailEpoch;touchDetailKey=key;chosenTouch=eventId;
    const keepReady=!!(force&&chosenTouchRow?.event_id===eventId&&chosenTouchRow.touch_detail_state==='ready');
    chosenTouchRow=keepReady?chosenTouchRow:{...(seed||{}),touch_source:source,event_id:eventId,symbol:parts.symbol,side:parts.side,
      ...(source==='week'?{week:parts.period}:{month:parts.period}),touch_detail_state:'loading',touch_detail_error:''};
    const controller=new AbortController();touchDetailController=controller;
    const query=new URLSearchParams({source,event_id:eventId});
    fetch('/api/touch-event?'+query,{signal:controller.signal,credentials:'same-origin',cache:'no-store'})
      .then(async response=>{
        let data=null;try{data=await response.json();}catch{/* The status below remains explicit. */}
        if(!response.ok){const error=Error(data?.detail||'触价记录暂不可用');error.status=response.status;throw error;}
        if(data?.source!==source||data?.event_id!==eventId||data?.event?.event_id!==eventId||data.event.symbol!==parts.symbol||data.event.side!==parts.side||!finite(data.event.candle_ms)||!finite(data.event.level))throw Error('触价记录与所选身份不匹配');
        return data;
      })
      .then(data=>{
        if(epoch!==touchDetailEpoch||touchDetailKey!==key||controller.signal.aborted||state.source!==source||state.event_id!==eventId)return;
        chosenTouchRow={...data.event,touch_source:source,event_id:eventId,processing:data.processing||null,touch_detail_state:'ready',touch_detail_error:''};
        scheduleTouchRefresh(source,eventId,chosenTouchRow);
        render(feed.getState());
      })
      .catch(error=>{
        if(epoch!==touchDetailEpoch||touchDetailKey!==key||controller.signal.aborted||state.source!==source||state.event_id!==eventId)return;
        if(keepReady){
          chosenTouchRow={...chosenTouchRow,touch_detail_refresh_error:error.message||'触价记录更新失败'};
          scheduleTouchRefresh(source,eventId,chosenTouchRow);
          render(feed.getState());
          return;
        }
        chosenTouchRow={...(chosenTouchRow||seed||{}),touch_source:source,event_id:eventId,symbol:parts.symbol,side:parts.side,
          ...(source==='week'?{week:parts.period}:{month:parts.period}),touch_detail_state:error.status===404?'missing':'error',
          touch_detail_error:error.message||'触价记录读取失败'};
        render(feed.getState());
      })
      .finally(()=>{if(touchDetailController===controller)touchDetailController=null;});
  }
  let olderPositionKey='',olderPositionStatus='',olderPositionRequest=null;
  function readOlderPosition(track,id,enabled){
    const key=enabled?track+'|'+id:'';
    if(olderPositionKey===key)return;
    olderPositionRequest?.abort();
    olderPositionKey=key;olderPositionStatus='';
    if(!enabled)return;
    const controller=new AbortController();
    olderPositionRequest=controller;olderPositionStatus='读取模拟成交中…';
    fetch('/api/monday-reclaim-paper/positions/'+id+'?'+new URLSearchParams({track}),{signal:controller.signal,cache:'no-store'})
      .then(async response=>{
        if(!response.ok)throw Error(response.status===404?'未找到该账户的模拟记录':'模拟成交读取失败，请刷新重试');
        const result=await response.json(),row=result.position;
        if(result.paper_only!==true||result.track!==track||String(row?.id)!==id||!validSymbol(row.symbol))throw Error('模拟成交身份不匹配');
        if(!controller.signal.aborted&&state.trade===id&&state.track===track)pinned=row;
      })
      .catch(error=>{if(!controller.signal.aborted)olderPositionStatus=error.message;})
      .finally(()=>{if(!controller.signal.aborted&&pageActive)render(feed.getState());});
  }
  const requests=window.SpikeRuntime.createRequests();
  const cloudRequests=window.SpikeRuntime.createRequests();
  const historyRequests=window.SpikeRuntime.createRequests();
  const history=createHistory({read:({day,held,...params})=>historyRequests.json('/api/monday-reclaim-paper/history?'+new URLSearchParams(params)),cancel:()=>historyRequests.cancel(),change:()=>render(feed.getState())});
  let startupRead=null,cloudLayout=false,cloudSymbol='';
  const feed=createFeed({read:async()=>{
    const c=new AbortController();startupRead=c;
    const trackKey=state.track;
    try{
      const pending=window.SpikeStartup?.take('paper-snapshot:'+trackKey,c.signal),warm=pending?await pending:null;
      if(c.signal.aborted)throw Error('cancelled');
      if(trackKey===BREADTH_EMA){
        const [base,breadthRaw]=await Promise.all([requests.json('/api/monday-reclaim-paper?list_period=today&track=spike&compact=1'),cloudRequests.json('/static/strategy-booklet/breadth-ema20-forward.json')]);
        const projected=projectBreadthEmaForward(breadthRaw,base?.now_ms);
        return {...base,tracks:{...base.tracks,[BREADTH_EMA]:projected.track},[BREADTH_EMA]:projected.meta};
      }
      const basePromise=warm?.value?Promise.resolve(warm.value):requests.json('/api/monday-reclaim-paper?list_period=today&track='+encodeURIComponent(state.track)+'&compact=1');
      if(!isCloudTrack(trackKey))return await basePromise;
      const [base,cloudRaw]=await Promise.all([basePromise,cloudRequests.json('/static/strategy-booklet/live-cloud-v17-forward.json')]);
      const projected=projectCloudForward(cloudRaw,base?.now_ms);
      return {...base,tracks:{...base.tracks,[CLOUD]:projected.track},[CLOUD]:projected.meta};
    }finally{if(startupRead===c)startupRead=null}
  },cancel:()=>{startupRead?.abort();startupRead=null;requests.cancel();cloudRequests.cancel();},change:render,interval:()=>(pageActive&&(sidebarView==='ledger'||(recordsOpen&&(sidebarView==='tracks'||(sidebarView==='signals'&&touchSource()==='week')))))?10000:20000});
  const el=id=>root.querySelector(`[data-rp="${id}"]`);
  let alarmStreamIds=null;
  function syncAlarmBadge(info={}){
    if(info.ids!=null){
      const changed=alarmStreamIds!==null&&alarmStreamIds!==info.ids;
      alarmStreamIds=info.ids;
      if(changed&&alarmSelected()&&pageActive&&!document.hidden)touchList?.refresh();
    }
    for(const node of root.querySelectorAll('[data-rp-action="alarm"], [data-rp-action="tv-alarm"], [data-rp-more="alarm"]')){
      if(info.connection)node.dataset.connection=info.connection;
      if(info.tone)node.dataset.tone=info.tone;
      if(info.audio)node.dataset.sound=info.audio;
      if(info.activeCount!=null)node.dataset.alerts=String(info.activeCount);
    }
  }
  function alarmSelected(){return sidebarView==='signals'&&activeSignalSource()==='alarm';}
  function clearAlarmRoute(){
    delete state.alert_id;delete state.alarm_tab;delete state.alarm_symbol;delete state.alarm_period;
  }
  let alarmBatch=null,alarmRows=[],alarmBatches=[],alarmMember=null,alarmLookup='loading',alarmLookupError='';
  function clearAlarmSelection(){
    alarmBatch=null;alarmRows=[];alarmBatches=[];alarmMember=null;alarmLookup='loading';alarmLookupError='';
  }
  function resolveAlarmMember(){
    if(!alarmBatch||!state.alarm_symbol||String(alarmBatch.id)!==state.alert_id)return null;
    let row=alarmRows.find(member=>member.symbol===state.alarm_symbol);
    const comparison=!row&&['BTC-USDT-SWAP','ETH-USDT-SWAP'].includes(state.alarm_symbol);
    if(comparison)row={symbol:state.alarm_symbol,side:alarmBatch.side,alert_id:alarmBatch.id,
      alert_ms:alarmBatch.last_ms,first_ms:alarmBatch.first_ms,comparison:true};
    if(!row)return null;
    const alerts=alarmBatches.filter(batch=>batch.symbols.includes(row.symbol)).map(({id,side,last_ms})=>({id,side,last_ms}));
    return {...row,event_id:String(row.alert_id)+'|'+row.symbol,alerts};
  }
  function rejectAlarmData(requestedId,message){
    if(!alarmSelected()||String(requestedId||'')!==String(state.alert_id||''))return;
    alarmLookup='error';alarmLookupError=message||'报警记录读取失败';render(feed.getState());
  }
  function acceptAlarmData(alert,rows,requestedId,batches){
    if(!alarmSelected()||String(requestedId||'')!==String(state.alert_id||''))return;
    alarmLookup=alert?'ready':'missing';alarmLookupError='';alarmBatch=alert;alarmRows=rows||[];alarmBatches=batches||[];
    alarmMember=resolveAlarmMember();
    render(feed.getState());
  }
  function selectAlarmBatch(id){
    if(!Number.isSafeInteger(id)||id<=0)return;
    clearAlarmSelection();clearAlarmRoute();clearTouchSelection();state.alert_id=String(id);state.symbol='';
    sync();render(feed.getState());
  }
  function selectAlarmMember(row){
    state.alert_id=String(row.alert_id);state.alarm_symbol=row.symbol;state.symbol=row.symbol;
    state.trade='';pinned=null;
    alarmMember=resolveAlarmMember();
    if(cloudLayout)setCloudLayout(false);
    chart.resetFocus();
    finishEventPick();
  }
  function finishEventPick(){
    if(isMobile()){
      setMobileTab('chart');
      root.querySelector('[data-rp-mobile="chart"]')?.focus({preventScroll:true});
    }
    sync();render(feed.getState());
  }
  function selectSource(source){
    if(!PUBLIC_SOURCES.includes(source))return;
    if(cloudLayout)setCloudLayout(false);
    leaveBacktest(false);clearTouchSelection();clearAlarmRoute();clearAlarmSelection();
    signalSource=source;if(source!=='alarm')lastNonAlarmSignalSource=source;
    sidebarView='signals';primaryView='signals';
    state.trade='';pinned=null;state.source=source;state.tab='events';state.history='';delete state.reclaim;
    if(source!=='week')delete state.min_score;
    if(source!=='trendline'){delete state.trend_kind;if(state.sort==='change_desc'||state.sort==='change_asc')state.sort='time_desc';}
    if(source==='trendline')state.period='1H';
    shown=50;
    root.querySelector('.rp-ledger-heading')?.classList.remove('is-filters-open');
    showSearch(Boolean(state.q));
    const filter=root.querySelector('[data-rp-action="filter"]');filter.setAttribute('aria-expanded','false');filter.setAttribute('aria-pressed','false');
    sync();
    if(recordsOpen){
      setSidebarView('signals');
      el('event-source').focus({preventScroll:true});
    }else render(feed.getState());
  }
  function openAlarmLedger(){
    if(recordsOpen&&sidebarView==='signals'&&alarmSelected()){
      selectSource(lastNonAlarmSignalSource||'week');
      return;
    }
    if(!alarmSelected()||sidebarView!=='signals')selectSource('alarm');
    delete state.alarm_tab;sync();
    setSidebarView('signals');if(!recordsOpen)setRecords(true,false,{view:'signals'});
  }
  function activatePrimaryContext(view){
    if(view==='signals'){
      const nextSource=PUBLIC_SOURCES.includes(signalSource)?signalSource:'week';
      signalSource=nextSource;if(nextSource!=='alarm')lastNonAlarmSignalSource=nextSource;
      if(state.source!==nextSource||state.tab!=='events'||state.history||state.trade){
        state.source=nextSource;state.tab='events';state.history='';state.trade='';pinned=null;
        if(nextSource!=='alarm'){clearAlarmRoute();clearAlarmSelection();}
        if(nextSource!=='week')delete state.min_score;
        if(nextSource!=='trendline'){delete state.trend_kind;if(state.sort==='change_desc'||state.sort==='change_asc')state.sort='time_desc';}
        if(nextSource==='trendline')state.period='1H';
        sync();
      }
      return;
    }
    if(view==='ledger'){
      const nextTab=['events','open','closed'].includes(ledgerTab)?ledgerTab:'open';
      ledgerTab=nextTab;
      clearTouchSelection();clearAlarmRoute();clearAlarmSelection();
      const invalidHistory=Boolean(state.history&&(nextTab==='open'||!TRACKS.includes(state.track)));
      if(state.tab!==nextTab||invalidHistory||(nextTab==='events'&&state.source!=='paper')||(nextTab!=='events'&&PUBLIC_SOURCES.includes(state.source))){
        const wasEvents=state.tab==='events';
        state.tab=nextTab;
        if(invalidHistory)state.history='';
        if(nextTab==='events')state.source='paper';else delete state.source;
        delete state.reclaim;delete state.min_score;delete state.trend_kind;
        if(nextTab!=='events'&&(wasEvents||state.sort==='change_desc'||state.sort==='change_asc'))state.sort='time_desc';
        else if(state.sort==='change_desc'||state.sort==='change_asc')state.sort=defaultSortFor(nextTab, state.source);
        sync();
      }
    }
  }
  function setSidebarView(view='signals'){
    const allowed=['signals','ledger','price-alerts','tracks','analytics','account'];
    sidebarView=allowed.includes(view)?view:'signals';
    if(sidebarView==='signals'||sidebarView==='ledger')primaryView=sidebarView;
    if(['price-alerts','analytics','account'].includes(sidebarView))moreSub=sidebarView;
    if(sidebarView==='signals'||sidebarView==='ledger')activatePrimaryContext(sidebarView);
    root.dataset.sidebarView=sidebarView;
    root.querySelectorAll('[data-rp-view]').forEach(node=>{
      const on=node.dataset.rpView===sidebarView||(node.dataset.rpView==='ledger'&&sidebarView==='signals');
      node.hidden=!on;
      node.inert=!on;
    });
    const railMap={signals:'tv-signals',ledger:'tv-ledger','price-alerts':'tv-price-alerts',tracks:'tv-tracks',analytics:'analytics',alarm:'tv-alarm',account:'tv-account'};
    for(const [v,action] of Object.entries(railMap)){
      const btn=root.querySelector(`.rp-tv-rail [data-rp-action="${action}"]`);
      const on=recordsOpen&&(v==='alarm'?sidebarView==='signals'&&alarmSelected():v==='signals'?sidebarView==='signals'&&!alarmSelected():sidebarView===v);
      btn?.classList?.toggle('is-tool-active',on);
      btn?.setAttribute('aria-pressed',String(on));
    }
    root.querySelector('[data-rp-action="alarm"]')?.setAttribute('aria-pressed',String(recordsOpen&&sidebarView==='signals'&&alarmSelected()));
    root.querySelectorAll('[data-rp-more]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.rpMore===moreSub)));
    const subnav=el('more-subnav');
    if(subnav)subnav.hidden=!['price-alerts','analytics','account'].includes(sidebarView);
    analytics?.setOpen(Boolean(pageActive&&recordsOpen&&sidebarView==='analytics'),false);
    if(pageActive&&sidebarView==='account'&&state.alarm_tab&&el('alarm-preferences')){
      el('alarm-preferences').open=true;window.SpikeAlarm?.openPanel?.(true,state.alarm_tab);
    }
    if(recordsOpen&&sidebarView==='price-alerts')drawings?.renderAlertLedger?.(true);
    if(recordsOpen&&sidebarView==='tracks')book?.sync?.();
    if(recordsOpen&&(sidebarView==='ledger'||sidebarView==='signals'))render(feed.getState());
    syncMobileNav();
  }
  function syncMobileBackdrop(){
    const bd=el('mobile-sheet-backdrop');
    if(!bd)return;
    const anyOpen=Boolean(isMobile()&&(mobilePeriodSheetOpen||mobileMoreSheetOpen||indicatorsOpen));
    bd.hidden=!anyOpen;
  }
  function setMobilePeriodSheet(open){
    const next=Boolean(open);
    if(next){
      mobileMoreSheetOpen=false;
      if(indicatorsOpen)setIndicators(false);
      drawings?.closeMobileSheet?.();
      watch?.setOpen?.(false,false);
    }
    mobilePeriodSheetOpen=next;
    const sheetNode=el('period-sheet');
    if(sheetNode){sheetNode.hidden=!next;sheetNode.classList.toggle('is-open',next);}
    root.querySelector('[data-rp-action="mobile-period-sheet"]')?.setAttribute('aria-expanded',String(next));
    syncMobileMoreSheetDom();
    syncMobileBackdrop();
  }
  function syncMobileMoreSheetDom(){
    const sheetNode=el('more-sheet');
    if(!sheetNode)return;
    sheetNode.hidden=!mobileMoreSheetOpen;
    sheetNode.classList.toggle('is-open',mobileMoreSheetOpen);
    root.querySelector('[data-rp-action="mobile-more-sheet"]')?.setAttribute('aria-expanded',String(mobileMoreSheetOpen));
    const dark=document.documentElement?.dataset?.theme==='dark';
    const themeLabel=el('mobile-theme-label');
    if(themeLabel)themeLabel.textContent=dark?'切换浅色':'切换深色';
    const tvLink=el('mobile-more-tv');
    if(tvLink)tvLink.href=chartSymbol?list.tradingViewURL(chartSymbol,platform,state.period):'#monday-fib';
  }
  function setMobileMoreSheet(open){
    const next=Boolean(open);
    if(next){
      mobilePeriodSheetOpen=false;
      if(indicatorsOpen)setIndicators(false);
      drawings?.closeMobileSheet?.();
      watch?.setOpen?.(false,false);
      const pSheet=el('period-sheet');
      if(pSheet){pSheet.hidden=true;pSheet.classList.remove('is-open');}
      root.querySelector('[data-rp-action="mobile-period-sheet"]')?.setAttribute('aria-expanded','false');
    }
    mobileMoreSheetOpen=next;
    syncMobileMoreSheetDom();
    syncMobileBackdrop();
  }
  function closeAllMobileSheets(){
    let closed=false;
    if(mobilePeriodSheetOpen){mobilePeriodSheetOpen=false;const s=el('period-sheet');if(s){s.hidden=true;s.classList.remove('is-open');}root.querySelector('[data-rp-action="mobile-period-sheet"]')?.setAttribute('aria-expanded','false');closed=true;}
    if(mobileMoreSheetOpen){mobileMoreSheetOpen=false;syncMobileMoreSheetDom();closed=true;}
    if(drawings?.isMobileSheetOpen?.()){drawings.closeMobileSheet();closed=true;}
    if(indicatorsOpen&&isMobile()){setIndicators(false);closed=true;}
    syncMobileBackdrop();
    return closed;
  }
  function syncMobileLegend(){
    const inCloud=cloudLayout&&!replay;
    const sym=chartSymbol?base(chartSymbol):'BTC';
    const activePeriod=inCloud?(window.SpikeCloudSignals?.getPeriod?.()||'12H'):state.period;
    const periodText=MOBILE_PERIOD_LABELS[activePeriod]||activePeriod;
    replace('tv-legend-icon',chartSymbol?icons.avatar(sym,'rp-avatar rp-tv-legend-avatar'):'');
    const symEl=el('tv-legend-symbol');if(symEl)symEl.textContent=chartSymbol?`${sym}USDT`:'选择合约';
    const descEl=el('tv-legend-desc');if(descEl)descEl.textContent=replay?'历史回测':root.classList.contains('is-paper-history')?'前向模拟':'永续合约';
    replace('tv-dock-icon',chartSymbol?icons.avatar(sym,'rp-avatar rp-tv-dock-avatar'):'');
    const dockSym=el('tv-dock-symbol');if(dockSym)dockSym.textContent=chartSymbol?`${sym}USDT`:'选择币种';
    const dockTf=el('tv-dock-period');if(dockTf)dockTf.textContent=periodText;
    const lines=[];
    if(inCloud){
      lines.push('SPIKE 云带 · 12H EMA20/50');
    }else{
      if(chartSettings?.getState?.()?.monthlyEnabled)lines.push('月首周 1.618');
      if(ma)lines.push('六均线 SMA/EMA');
      if(internal)lines.push('周一 1.618 区间点位');
      if(!lines.length)lines.push('周一 1.618 区间');
    }
    const indEl=el('tv-legend-indicators');
    if(indEl)indEl.innerHTML=lines.map(t=>`<span>${esc(t)}</span>`).join('');
    root.classList.toggle('is-mobile-legend-collapsed',mobileLegendCollapsed);
    root.querySelector('[data-rp-action="mobile-legend-toggle"]')?.setAttribute('aria-expanded',String(!mobileLegendCollapsed));
  }
  function updateMobileCountdown(){
    const badge=el('mobile-countdown');
    if(!badge)return;
    const active=Boolean(pageActive&&!document.hidden&&isMobile()&&mobileTab==='chart'&&!root.classList.contains('is-replay'));
    if(!active){badge.hidden=true;return;}
    const activePeriod=(cloudLayout&&!replay)?(window.SpikeCloudSignals?.getPeriod?.()||'12H'):state.period;
    const text=formatBarCountdown(activePeriod,Date.now());
    const anchor=drawings?.livePriceAnchor?.();
    if(!text||!anchor||anchor.y<20||anchor.y>anchor.height-16){badge.hidden=true;return;}
    badge.textContent=text;
    badge.style.top=`${Math.round(anchor.y+10)}px`;
    badge.style.width=`${Math.max(46,Math.round(anchor.scaleWidth-2))}px`;
    badge.hidden=false;
  }
  function syncMobileCountdownTimer(){
    const shouldRun=Boolean(pageActive&&!document.hidden&&isMobile()&&mobileTab==='chart'&&!root.classList.contains('is-replay'));
    if(shouldRun&&!countdownTimer){
      updateMobileCountdown();
      countdownTimer=setInterval(updateMobileCountdown,1000);
    }else if(!shouldRun&&countdownTimer){
      clearInterval(countdownTimer);countdownTimer=null;
      const badge=el('mobile-countdown');if(badge)badge.hidden=true;
    }else if(shouldRun){
      updateMobileCountdown();
    }
  }
  function syncMobileNav(){
    mobileTab=!recordsOpen?'chart':sidebarView==='tracks'?'tracks':sidebarView==='signals'?'signals':sidebarView==='ledger'?'ledger':'more';
    if(mobileTab!=='chart')lastListMobileTab=mobileTab;
    root.dataset.mobileTab=mobileTab;
    root.querySelectorAll('[data-rp-mobile]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.rpMobile===mobileTab)));
    const mini=root.querySelector('[data-rp-action="mobile-open-chart"]');
    if(mini)mini.hidden=!(isMobile()&&recordsOpen&&(mobileTab==='signals'||mobileTab==='ledger'));
    const pageTitle=el('mobile-page-title');
    if(pageTitle)pageTitle.textContent=mobileTab==='tracks'?'策略':mobileTab==='more'?'更多':'';
    if(mobileTab!=='chart')closeAllMobileSheets();
    syncMobileCountdownTimer();
  }
  function setMobileTab(tab){
    if(tab==='chart'){
      if(recordsOpen)setRecords(false,false,{persist:false});
      return;
    }
    if(!['signals','ledger','tracks','more'].includes(tab))return;
    closeAllMobileSheets();
    lastListMobileTab=tab;
    if((tab==='signals'||tab==='ledger')&&state.alarm_tab){delete state.alarm_tab;sync();}
    const view=tab==='more'?moreSub:tab;
    if(recordsOpen)setSidebarView(view);
    else setRecords(true,false,{persist:false,view});
  }
  function openSidebarView(view){
    if(!recordsOpen)setRecords(true,false,{view});
    else setSidebarView(sidebarView===view&&view!=='ledger'&&view!=='signals'?primaryView:view);
  }
  function mount(){
    if(mounted)return;mounted=true;
    let storage;try{storage=window.localStorage;}catch{}
    preferences=list.createListPreferences(storage);platform=navigator.userAgentData?.platform||navigator.platform||'';
    const chartIcon=path=>`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>`;
    const chartSettingsHTML=window.SpikeMondayChartSettings.html(window.SpikeChartDrawings.toolsHTML?.()||'');
    const alarmBellSVG='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>';
    const closeSheetSVG='<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>';
    const mobilePeriodGrid=(list)=>list.map(p=>`<button type="button" class="rp-sheet-tf-btn" data-rp-period="${p}" aria-pressed="false"><b>${esc(MOBILE_PERIOD_LABELS[p]||p)}</b><small>${esc(p)}</small></button>`).join('');
    root.innerHTML=`<div class="rp-bar-left"><button type="button" class="rp-symbol-trigger" data-rp-action="watch" aria-controls="rp-watch-panel" aria-expanded="false"><span class="rp-symbol-icon" data-rp="symbol-icon"></span><strong data-rp="symbol-label">选择币种</strong><span aria-hidden="true">⌄</span></button><span class="rp-context-score" data-rp="symbol-score" hidden aria-live="polite"><small>评分</small><b></b></span></div>
      <nav class="rp-bar-tools" aria-label="模拟盘图表工具"><div class="rp-periods" role="group" aria-label="图表周期">${['1m','3m','5m','15m','1H','4H','12H','1D'].map(p=>`<button type="button" data-rp-period="${p}" aria-pressed="false">${p}</button>`).join('')}</div><label class="rp-more-periods" title="更多周期"><span data-rp="extra-period" hidden></span><span aria-hidden="true">⌄</span><select data-rp="period" aria-label="K 线周期">${['1m','2m','3m','5m','15m','30m','1H','4H','12H','1D'].map(v=>`<option value="${v}">${v}</option>`).join('')}</select></label><span class="rp-bar-sep" aria-hidden="true"></span><div class="rp-indicators"><button type="button" data-rp-action="indicators" title="指标与图表设置" aria-label="指标与图表设置" aria-controls="rp-indicator-panel" aria-expanded="false"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="3" fill="var(--tv-surface,var(--rp-canvas))"/><circle cx="15" cy="17" r="3" fill="var(--tv-surface,var(--rp-canvas))"/></svg><span class="rp-indicator-label">指标</span><span data-rp="indicator-count" hidden></span></button></div><span class="rp-bar-sep" aria-hidden="true"></span><button type="button" data-rp-action="fit" title="显示全部已加载 K 线" aria-label="显示全部 K 线">${chartIcon('M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5')}</button><button type="button" data-rp-action="latest" title="回到最新 K 线" aria-label="回到最新 K 线">${chartIcon('m5 5 8 7-8 7m14-14v14')}</button><button type="button" data-rp-action="follow" aria-pressed="true" aria-label="跟随最新单" title="跟随最新单">${chartIcon('M20 7v5h-5M4 17v-5h5M6 7a7 7 0 0 1 12-1l2 6M4 12l2 6a7 7 0 0 0 12-1')}</button></nav>
      <div class="rp-bar-right"><button type="button" class="theme-toggle rp-tv-theme" data-theme-toggle aria-label="切换浅色或深色" title="切换浅色或深色"></button><button type="button" class="rp-alarm-btn" data-rp-action="alarm" aria-label="全市场报警记录" title="全市场报警记录" aria-pressed="false" data-connection="connecting" data-tone="wait">${alarmBellSVG}<span class="rp-alarm-dot" aria-hidden="true"></span></button><button type="button" class="rp-sidebar-reopen" data-rp-action="records" aria-controls="rp-record-panel" aria-expanded="false" aria-label="切换右侧工作区" title="切换右侧工作区">${chartIcon('M4 3h16a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm11 0v18')}</button></div>
      <div class="rp-workspace">
        ${window.SpikeChartDrawings.railHTML?.()||''}
        <div class="rp-chart-stage">
          <div class="rp-wallpaper" data-rp="chart"></div>
          <div class="bt-mode" data-rp="backtest-mode" hidden><strong>历史回测</strong><select data-rp="backtest-track" aria-label="回测策略">${BACKTEST_TRACKS.map(t=>`<option value="${t}">${trackLabel(t)}</option>`).join('')}</select><button type="button" data-rp-action="backtest-list" aria-controls="strategy-backtest-panel" aria-expanded="false">交易列表</button><button type="button" data-rp-action="backtest-exit">返回行情 ↗</button></div>
          <section class="bt-summary" data-rp="backtest-summary" aria-label="所选回测交易" hidden></section>
          <div class="rp-watermark" aria-hidden="true" data-rp="watermark"></div>
          <p class="rp-chart-notice rp-glass" data-rp="chart-notice" role="status" hidden></p>
          <div class="rp-alert rp-glass" data-rp="error" role="alert" hidden></div>
          <span class="rp-chart-foot">逐周 1.618 区间 · 开平仓按实际成交标记</span>
          <section id="rp-indicator-panel" class="rp-indicator-panel rp-glass mcs-panel" aria-label="指标与图表设置" aria-hidden="true" inert><div class="rp-mobile-sheet-handle-wrap" aria-hidden="true"><span class="rp-mobile-sheet-handle"></span></div><header class="rp-mobile-sheet-head"><h3>指标与设置</h3><button type="button" class="rp-mobile-sheet-close" data-rp-action="close-mobile-sheets" aria-label="关闭指标与设置">${closeSheetSVG}</button></header>${chartSettingsHTML}</section>
        </div>
        <section id="rp-record-panel" class="rp-records rp-glass" aria-label="模拟交易簿" aria-hidden="true" inert>
          <div class="rp-sidebar-resizer" data-rp-action="sidebar-resize" role="separator" aria-orientation="vertical" aria-label="拖动调整侧边栏宽度" aria-valuemin="220" aria-valuemax="480" aria-valuenow="${sidebarWidth}" tabindex="0"></div>
          <button type="button" class="rp-sidebar-ear" data-rp-action="close-records" aria-label="收起侧边栏" title="收起侧边栏">›</button>
          <div class="rp-tv-main">
            <header class="rp-mobile-page-head" data-rp="mobile-page-head"><h2 data-rp="mobile-page-title">策略</h2><div class="rp-mobile-page-actions"><button type="button" class="theme-toggle rp-mobile-head-only" data-theme-toggle aria-label="切换浅色或深色" title="切换浅色或深色"></button><button type="button" class="rp-alarm-btn rp-mobile-head-only" data-rp-action="alarm" aria-label="全市场报警记录" title="全市场报警记录" aria-pressed="false" data-connection="connecting" data-tone="wait">${alarmBellSVG}<span class="rp-alarm-dot" aria-hidden="true"></span></button><button type="button" class="rp-mobile-head-only rp-mobile-cmd-btn" data-rp-action="open-command" aria-label="SPIKE 全部页面" title="SPIKE 全部页面"><svg width="16" height="16" viewBox="0 0 18 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true"><path d="M10.8 1.5L2 12.8H8.5L7.2 22.5L16 11.2H9.5L10.8 1.5Z"/></svg></button></div></header>
            <div class="rp-more-subnav" data-rp="more-subnav" hidden><button type="button" data-rp-more="price-alerts" aria-pressed="false">价格警报</button><button type="button" data-rp-more="analytics" aria-pressed="true">统计分析</button><button type="button" data-rp-more="alarm" aria-pressed="false">全市场报警</button><button type="button" data-rp-more="account" aria-pressed="false">账户与规则</button></div>
            <div class="rp-tv-view" data-rp-view="ledger" data-rp="view-ledger">
              <header class="rp-record-heading rp-ledger-heading" data-yd-sheet-drag>
                <div class="rp-ledger-top"><label class="rp-event-source" hidden><select data-rp="event-source" aria-label="记录来源">${Object.entries(eventLabels).map(([key,label])=>`<option value="${key}">${esc(label)}</option>`).join('')}</select><small data-rp="event-period"></small><small data-rp="event-count"></small></label><button type="button" class="rp-tv-track" data-rp-action="tv-track" title="切换策略"><b data-rp="tv-track-label">spike</b><span aria-hidden="true">▾</span></button><div class="rp-ledger-tabs" role="group" aria-label="记录类型">${[['events','触价'],['open','持仓'],['closed','已结束']].map(([tab,label])=>`<button type="button" data-rp-tab="${tab}" aria-pressed="false">${label}<span data-rp="count-${tab}"></span></button>`).join('')}</div><div class="rp-search" id="rp-ledger-search" hidden><input type="search" placeholder="搜索币种" aria-label="按币种搜索交易簿" maxlength="80" autocomplete="off" data-rp="search"><button type="button" data-rp-action="clear-search" aria-label="清空搜索" title="清空搜索" hidden>${chartIcon('m6 6 12 12M18 6 6 18')}</button></div><button type="button" data-rp-action="search" aria-controls="rp-ledger-search" aria-label="搜索币种" aria-expanded="false" title="搜索币种"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg></button><button type="button" data-rp-action="filter" aria-controls="rp-ledger-filters" aria-label="筛选与数据源" title="筛选与数据源" aria-pressed="false" aria-expanded="false"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 5h18l-7 8v5l-4 2v-7L3 5Z"/></svg></button><label class="rp-record-sort" title="排序 · 评分优先"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M7 20V4m-4 4 4-4 4 4M17 4v16m-4-4 4 4 4-4"/></svg><select aria-label="记录排序" data-rp="sort">${Object.entries(SORTS).map(([value,label])=>`<option value="${value}">${label}</option>`).join('')}</select></label><button type="button" data-rp-action="history" aria-label="历史记录" title="历史记录" aria-pressed="false"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 10a9 9 0 1 1 1.5 7M3 4v6h6M12 7v5l3 2"/></svg></button><button type="button" class="theme-toggle rp-mobile-head-only" data-theme-toggle aria-label="切换浅色或深色" title="切换浅色或深色"></button><button type="button" class="rp-alarm-btn rp-mobile-head-only" data-rp-action="alarm" aria-label="全市场报警记录" title="全市场报警记录" aria-pressed="false" data-connection="connecting" data-tone="wait">${alarmBellSVG}<span class="rp-alarm-dot" aria-hidden="true"></span></button><button type="button" class="rp-ledger-close-btn" data-rp-action="close-records" aria-label="收起交易簿">×</button></div>
                <div class="rp-ledger-options" id="rp-ledger-filters">
                  <div data-rp="touch-controls" class="tl-controls" hidden>${window.SpikeTouchLedger.toolbar()}<button type="button" data-tl-key title="收回状态说明" aria-label="收回状态说明" aria-controls="rp-touch-key" aria-expanded="false">${chartIcon('M12 16v-5m0-3v.1M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0')}</button></div>
                  <label class="rp-scope" data-rp="scope-label" title="记录资金范围"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="3"/><circle cx="15" cy="17" r="3"/></svg><select aria-label="记录资金范围" data-rp="scope"><option value="funded">计入资金</option><option value="shadow">影子记录</option><option value="all">全部记录</option></select></label><div class="rp-ledger-period"><span data-rp="list-period">今日 · 北京时间</span><button type="button" data-rp-action="today" hidden>← 返回今日</button></div>
                </div>
              </header>
              <div class="tl-body" data-rp="touch-body" hidden>${window.SpikeTouchLedger.bodyHTML()}</div><div class="rp-record-scroll"><div class="rp-columns" data-rp="columns" aria-hidden="true"><span>币种</span><span>参考价</span><span data-rp="val-col">盈亏%</span></div><p data-rp="history-error" class="rp-history-error" role="status" hidden></p><button type="button" data-rp-action="retry-history" class="rp-more" hidden>重试读取历史</button><div data-rp="rows" class="rp-rows"></div><button type="button" data-rp-action="more" class="rp-more" hidden>再显示 50 条</button><div data-rp="pending"></div></div>
              <section class="rp-tv-selection-detail" data-rp="selection-detail" aria-label="选中标的信息与操作" hidden><header class="rp-sel-head"><div class="rp-sel-heading"><strong data-rp="sel-title">选中详情</strong><small data-rp="sel-meta"></small></div><button type="button" class="rp-sel-toggle" data-rp-action="toggle-sel-detail" aria-expanded="true" aria-label="折叠或展开选中详情">⌄</button></header><div class="rp-sel-body" data-rp="sel-body"></div></section>
              <div id="rp-tv-info-pop" class="rp-tv-info-pop" data-rp="tv-info-pop" hidden><p class="rp-record-caption" data-rp="caption"></p><p class="rp-footnote" data-rp="record-note"></p><div class="rp-tv-info-foot"><button type="button" data-rp-action="tv-account">账户与规则详情 ↗</button><button type="button" data-rp-action="tv-info" aria-label="关闭说明">收起</button></div></div>
              <footer class="rp-tv-footer" data-rp="tv-footer"><div class="rp-tv-foot-left" data-rp="tv-foot-info"><b>—</b><small>—</small></div><div class="rp-tv-foot-actions"><a class="rp-tv-foot-btn" data-rp="tv-foot-link" href="#monday-fib" target="_blank" rel="noopener noreferrer" title="在 TradingView 打开" aria-label="在 TradingView 打开">${chartIcon('M14 4h6v6M10 14 20 4M19 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h5')}</a><button type="button" class="rp-tv-foot-btn" data-rp-action="tv-book" title="打开策略小册" aria-label="打开策略小册">${chartIcon('M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20')}</button><button type="button" class="rp-tv-foot-btn" data-rp-action="tv-info" aria-expanded="false" aria-controls="rp-tv-info-pop" title="口径与统计说明" aria-label="口径与统计说明">${chartIcon('M12 16v-5m0-3v.1M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0')}</button></div></footer>
            </div>
            <div class="rp-tv-view rp-tv-view-alerts" data-rp-view="price-alerts" data-rp="view-price-alerts" hidden></div>
            <div class="rp-tv-view rp-tv-view-tracks" data-rp-view="tracks" data-rp="view-tracks" hidden></div>
            <div class="rp-tv-view rp-tv-view-analytics" data-rp-view="analytics" data-rp="view-analytics" hidden></div>
            <div class="rp-tv-view rp-tv-view-account" data-rp-view="account" data-rp="view-account" hidden>
              <header class="rp-view-head"><div><h3 data-rp="account-label">spike 模拟</h3><small class="rp-capital-status" data-rp="capital" hidden title="净值 ÷ 累计本金，不是交易收益率"></small></div><button type="button" class="rp-view-book-btn" data-rp-action="tv-book">策略小册 ↗</button></header>
              <div class="rp-account-scroll">
                <div class="rp-account-hero"><div><span>已实现净值</span><strong><b data-rp="equity">—</b> <small>USDT</small></strong></div><div class="rp-account-pnl" data-rp="pnl"></div></div>
                <section data-rp="metrics" class="rp-metrics"></section>
                <p class="rp-account-status" data-rp="status" role="status"></p>
                <div data-rp="refills"></div>
                <details class="rp-rules" data-rp="alarm-preferences"><summary>报警与通知设置</summary><div data-rp="alarm-settings"></div></details>
                <details class="rp-rules" open><summary>规则与统计口径</summary><div data-rp="rules"></div></details>
              </div>
            </div>
          </div>
          <aside class="rp-tv-rail" aria-label="侧边栏快捷工具">
            <button type="button" class="is-tool-active" data-rp-action="tv-signals" data-rp-tip="行情信号" aria-label="行情信号" aria-pressed="true">${chartIcon('M4 12h2.5l2.5-6 4 12 2.5-6H20')}</button>
            <button type="button" data-rp-action="tv-ledger" data-rp-tip="模拟账户" aria-label="模拟账户" aria-pressed="false">${chartIcon('M4 6h16M4 12h16M4 18h10')}</button>
            <button type="button" data-rp-action="tv-price-alerts" data-rp-tip="价格警报" aria-label="自定义价格警报" aria-pressed="false">${chartIcon('M12 13v-3.5m0 3.5 2.2 1.4M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16ZM5.2 4.8 3 7m15.8-2.2L21 7')}<span class="pa-rail-badge" data-pa-rail-badge hidden></span></button>
            <button type="button" data-rp-action="tv-tracks" data-rp-tip="策略列表" aria-label="策略列表" aria-pressed="false">${chartIcon('M4 7h12M4 12h16M4 17h10 M18 5l2 2-2 2')}</button>
            <button type="button" data-rp-action="analytics" aria-controls="rp-analysis-panel" data-rp-tip="统计分析" aria-label="统计分析" aria-pressed="false">${chartIcon('M4 20V10m6 10V4m6 16v-8m4 8v-4')}</button>
            <button type="button" data-rp-action="tv-alarm" data-rp-tip="全市场报警" aria-label="全市场报警与通知" aria-pressed="false" data-connection="connecting" data-tone="wait"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg><span class="rp-alarm-dot" aria-hidden="true"></span></button>
            <button type="button" data-rp-action="tv-book" data-rp-tip="策略小册" aria-label="策略小册">${chartIcon('M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20')}</button>
            <button type="button" data-rp-action="tv-account" data-rp-tip="账户与规则" aria-label="账户统计与规则" aria-pressed="false">${chartIcon('M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2M9 5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2M9 5h6M9 12h6M9 16h4')}</button>
            <span class="rp-tv-rail-sep" aria-hidden="true"></span>
            <button type="button" data-rp-action="indicators" aria-controls="rp-indicator-panel" data-rp-tip="指标与设置" aria-label="指标与图表设置" aria-expanded="false">${chartIcon('M4 7h16M4 17h16M9 4v6M15 14v6')}</button>
            <button type="button" class="rp-tv-rail-fold" data-rp-action="close-records" data-rp-tip="收起侧边栏" aria-label="收起侧边栏">›</button>
          </aside>
        </section>
      </div>
      <div class="rp-tv-mobile-hud" aria-label="移动端图表浮层">
        <div class="rp-tv-mobile-legend" data-rp="tv-mobile-legend">
          <div class="rp-tv-legend-row1">
            <span class="rp-tv-legend-icon" data-rp="tv-legend-icon"></span>
            <strong data-rp="tv-legend-symbol">BTCUSDT</strong>
            <span class="rp-tv-legend-desc" data-rp="tv-legend-desc">永续合约</span>
            <span class="rp-tv-live-dot" aria-hidden="true"></span>
            <span class="rp-tv-legend-score" data-rp="tv-legend-score" hidden><b></b></span>
          </div>
          <div class="rp-tv-legend-indicators" data-rp="tv-legend-indicators"></div>
          <button type="button" class="rp-tv-legend-toggle" data-rp-action="mobile-legend-toggle" aria-expanded="true" aria-label="折叠或展开图例">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 15 6-6 6 6"/></svg>
          </button>
        </div>
        <button type="button" class="rp-tv-mobile-dismiss" data-rp-action="mobile-dismiss-chart" aria-label="收起图表返回列表" title="返回列表">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>
        </button>
        <button type="button" class="rp-tv-mobile-undo" data-cd-action="undo" data-rp="mobile-undo" aria-label="撤销绘图" title="撤销绘图" hidden>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>
        </button>
        <div class="rp-tv-mobile-countdown" data-rp="mobile-countdown" aria-hidden="true" hidden></div>
      </div>
      <div class="rp-tv-mobile-dock" role="toolbar" aria-label="移动端图表操作栏">
        <div class="rp-tv-dock-left">
          <button type="button" class="rp-tv-dock-symbol" data-rp-action="watch" aria-controls="rp-watch-panel" aria-expanded="false" aria-label="切换合约">
            <span class="rp-tv-dock-icon" data-rp="tv-dock-icon"></span>
            <strong data-rp="tv-dock-symbol">BTCUSDT</strong>
          </button>
          <button type="button" class="rp-tv-dock-tf" data-rp-action="mobile-period-sheet" aria-controls="rp-mobile-period-sheet" aria-expanded="false" aria-label="切换时间周期">
            <span data-rp="tv-dock-period">15分钟</span>
          </button>
        </div>
        <div class="rp-tv-dock-right">
          <button type="button" class="rp-tv-dock-btn" data-rp-action="mobile-draw" aria-label="绘图工具" aria-expanded="false" aria-pressed="false">
            <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4Z"/></svg>
          </button>
          <button type="button" class="rp-tv-dock-btn" data-rp-action="indicators" aria-controls="rp-indicator-panel" aria-label="指标与图表设置" aria-expanded="false">
            <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 16l5-5 4 4 9-9"/><path d="M16 6h5v5"/></svg>
          </button>
          <button type="button" class="rp-tv-dock-btn" data-rp-action="mobile-more-sheet" aria-controls="rp-mobile-more-sheet" aria-label="更多图表操作" aria-expanded="false">
            <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/></svg>
          </button>
        </div>
      </div>
      <div class="rp-mobile-sheet-backdrop" data-rp="mobile-sheet-backdrop" hidden></div>
      <section id="rp-mobile-period-sheet" class="rp-mobile-sheet" data-rp="period-sheet" role="dialog" aria-modal="true" aria-label="选择 K 线周期" hidden>
        <div class="rp-mobile-sheet-handle-wrap" aria-hidden="true"><span class="rp-mobile-sheet-handle"></span></div>
        <header class="rp-mobile-sheet-head"><h3>时间周期</h3><button type="button" class="rp-mobile-sheet-close" data-rp-action="close-mobile-sheets" aria-label="关闭时间周期">${closeSheetSVG}</button></header>
        <div class="rp-mobile-sheet-body">
          <div class="rp-sheet-sec-label">分钟</div>
          <div class="rp-sheet-tf-grid">${mobilePeriodGrid(['1m','2m','3m','5m','15m','30m'])}</div>
          <div class="rp-sheet-sec-label">小时与日线</div>
          <div class="rp-sheet-tf-grid">${mobilePeriodGrid(['1H','4H','12H','1D'])}</div>
        </div>
      </section>
      <section id="rp-mobile-more-sheet" class="rp-mobile-sheet" data-rp="more-sheet" role="dialog" aria-modal="true" aria-label="更多图表操作" hidden>
        <div class="rp-mobile-sheet-handle-wrap" aria-hidden="true"><span class="rp-mobile-sheet-handle"></span></div>
        <header class="rp-mobile-sheet-head"><h3>更多</h3><button type="button" class="rp-mobile-sheet-close" data-rp-action="close-mobile-sheets" aria-label="关闭更多操作">${closeSheetSVG}</button></header>
        <div class="rp-mobile-sheet-body">
          <div class="rp-sheet-more-grid">
            <button type="button" class="rp-sheet-more-card" data-rp-action="fit">${chartIcon('M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5')}<span>适配全图</span></button>
            <button type="button" class="rp-sheet-more-card" data-rp-action="latest">${chartIcon('m5 5 8 7-8 7m14-14v14')}<span>回到最新</span></button>
            <button type="button" class="rp-sheet-more-card" data-rp-action="follow" aria-pressed="true">${chartIcon('M20 7v5h-5M4 17v-5h5M6 7a7 7 0 0 1 12-1l2 6M4 12l2 6a7 7 0 0 0 12-1')}<span>跟随最新单</span></button>
            <button type="button" class="rp-sheet-more-card" data-theme-toggle>${chartIcon('M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z')}<span data-rp="mobile-theme-label">切换主题</span></button>
            <button type="button" class="rp-sheet-more-card" data-rp-action="tv-price-alerts">${chartIcon('M12 13v-3.5m0 3.5 2.2 1.4M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16ZM5.2 4.8 3 7m15.8-2.2L21 7')}<span>价格警报</span></button>
            <button type="button" class="rp-sheet-more-card" data-rp-action="alarm">${alarmBellSVG}<span>全市场报警</span></button>
          </div>
          <div class="rp-sheet-sec-label">主图模式</div>
          <div class="rp-sheet-mode-row" role="group" aria-label="主图模式">
            <button type="button" data-rp-action="range-layout" aria-pressed="true">周一 1.618 区间</button>
            <button type="button" data-rp-action="cloud-layout" aria-pressed="false">SPIKE 12H 云带</button>
          </div>
          <div class="rp-sheet-sec-label">导航与工具</div>
          <div class="rp-sheet-more-list">
            <button type="button" data-rp-mobile-go="signals"><span>行情信号列表</span><span aria-hidden="true">›</span></button>
            <button type="button" data-rp-mobile-go="ledger"><span>模拟账户账本</span><span aria-hidden="true">›</span></button>
            <button type="button" data-rp-mobile-go="tracks"><span>策略列表</span><span aria-hidden="true">›</span></button>
            <button type="button" data-rp-action="tv-book"><span>打开策略小册</span><span aria-hidden="true">›</span></button>
            <a data-rp="mobile-more-tv" href="#monday-fib" target="_blank" rel="noopener noreferrer"><span>在 TradingView 打开</span><span aria-hidden="true">↗</span></a>
            <button type="button" data-rp-action="open-command"><span>SPIKE 全部页面与工作区</span><span aria-hidden="true">⌘K</span></button>
          </div>
        </div>
      </section>
      <button type="button" class="rp-mobile-mini-chart" data-rp-action="mobile-open-chart" hidden><span data-rp="mini-info"></span><span class="rp-mini-arrow" aria-hidden="true">⌃</span></button>
      <nav class="rp-mobile-nav" aria-label="移动端主导航"><button type="button" data-rp-mobile="chart" aria-pressed="true"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 17l6-6 4 4 8-8"/><path d="M17 7h4v4"/></svg><span>图表</span></button><button type="button" data-rp-mobile="signals" aria-pressed="false"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 12h2.5l2.5-6 4 12 2.5-6H20"/></svg><span>信号</span></button><button type="button" data-rp-mobile="ledger" aria-pressed="false"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h10"/></svg><span>账户</span></button><button type="button" data-rp-mobile="tracks" aria-pressed="false"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg><span>策略</span></button><button type="button" data-rp-mobile="more" aria-pressed="false"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/></svg><span>更多</span><span class="rp-alarm-dot" aria-hidden="true"></span></button></nav>`;
    el('tv-info-pop').hidden=true;
    applySidebarWidth(sidebarWidth,false);
    const resizer=root.querySelector('[data-rp-action="sidebar-resize"]');
    let dragResize=null;
    resizer?.addEventListener('pointerdown',event=>{
      if(event.button!==0)return;
      event.preventDefault();
      resizer.setPointerCapture?.(event.pointerId);
      dragResize={id:event.pointerId,startX:event.clientX,startW:sidebarWidth};
      root.classList.add('is-resizing');
    });
    resizer?.addEventListener('pointermove',event=>{
      if(!dragResize||event.pointerId!==dragResize.id)return;
      applySidebarWidth(dragResize.startW+(dragResize.startX-event.clientX),false);
    });
    const endResize=event=>{
      if(!dragResize||(event.pointerId!=null&&event.pointerId!==dragResize.id))return;
      dragResize=null;root.classList.remove('is-resizing');applySidebarWidth(sidebarWidth,true);
    };
    resizer?.addEventListener('pointerup',endResize);
    resizer?.addEventListener('pointercancel',endResize);
    resizer?.addEventListener('keydown',event=>{
      if(event.key==='ArrowLeft'){event.preventDefault();applySidebarWidth(sidebarWidth+16,true);}
      else if(event.key==='ArrowRight'){event.preventDefault();applySidebarWidth(sidebarWidth-16,true);}
    });
    const btSummary=el('backtest-summary');
    if(btSummary&&typeof ResizeObserver==='function'){
      const heights=new ResizeObserver(entries=>{
        const measured=entries.map(entry=>(entry.borderBoxSize?.[0]||entry.borderBoxSize)?.blockSize??entry.target.getBoundingClientRect().height);
        for(const height of measured){const value=`${height}px`;if(root.style.getPropertyValue('--bt-summary-height')!==value)root.style.setProperty('--bt-summary-height',value);}
      });
      heights.observe(btSummary);
    }
    drawings=window.SpikeChartDrawings.create({root,onTool:()=>setIndicators(false),onSymbol:sym=>{if(!sym)return;delete state.alarm_symbol;alarmMember=null;leaveBacktest(false);clearTouchSelection();state.symbol=sym;state.trade='';pinned=null;chart.resetFocus();if(isMobile())setMobileTab('chart');sync();render(feed.getState());}});
    chart=window.SpikeReclaimChart.create(el('chart'),text=>{el('chart-notice').textContent=text;el('chart-notice').hidden=!text;},drawings,(trade,track)=>{if(replay?.track===track&&replay.row.id===trade.id){replay.row={...replay.row,fills:trade.fills};replace('backtest-summary',window.SpikeStrategyBacktest.summaryHTML(replay.row));}});
    chartSettings=window.SpikeMondayChartSettings.create({panel:root.querySelector('.rp-indicator-panel'),storage,onChange:value=>{
      chart.setAppearance?.(value);
      chart.setMonthly?.(value.monthlyEnabled);
      root.querySelector('[data-rp-action="monthly"]')?.setAttribute('aria-checked',String(value.monthlyEnabled));
      if(chartSettings){const count=Number(ma)+Number(internal)+chartSettings.activeCount();el('indicator-count').textContent=String(count);el('indicator-count').hidden=!count;}
    }});
    sheet=window.SpikeYoloPreviewSheet.bind({panel:root.querySelector('.rp-records'),isOpen:()=>recordsOpen,dismiss:()=>setRecords(false)});
    touchList=window.SpikeTouchLedger.create({
      host:el('touch-body'),controls:el('touch-controls'),platform,
      onCount:count=>{
        el('count-events').textContent=count==null?'…':String(count);
        el('event-count').textContent=count==null?'…':count+(alarmSelected()?' 币':' 条');
      },
      onSource:selectSource,onAlarmSelect:selectAlarmBatch,onAlarmData:acceptAlarmData,onAlarmError:rejectAlarmData,
      onPeriod:period=>{if(period==='all')delete state.reclaim;else state.reclaim=period;sync();render(feed.getState());},
      onScoreFilter:min=>{if(min==null)state.min_score='all';else delete state.min_score;shown=50;sync();render(feed.getState());},
      onTrendKind:kind=>{if(kind==='break'||kind==='touch')state.trend_kind=kind;else delete state.trend_kind;shown=50;sync();render(feed.getState());},
      onSort:nextSort=>{state.sort=recordSort(nextSort);shown=50;sync();render(feed.getState());},
      onPick:(row,context)=>{
        if(context.source==='alarm'){selectAlarmMember(row);return;}
        leaveBacktest(false);state.symbol=row.symbol;state.trade='';pinned=null;
        if(context.source==='trendline'){
          if(cloudLayout)setCloudLayout(false);
          const is5mTouch=row.kind==='touch'&&(row.timeframe==='5m'||(Number.isFinite(row.confirmed_ms)&&Number.isFinite(row.candle_ms)&&row.confirmed_ms-row.candle_ms===300000));
          clearTouchSelection();state.source='trendline';state.event_id=row.event_id;state.period=is5mTouch?'5m':'1H';
          chosenTouchRow=row;chosenTouch=row.event_id;chart.resetFocus();finishEventPick();return;
        }
        if(context.source==='cloud'){
          clearTouchSelection();chosenTouch=String(row.id);chosenTouchRow={...row,touch_source:'cloud',touch_detail_state:'ready'};state.cloud=chosenTouch;delete state.event_id;state.source='cloud';chartSymbol=row.symbol;
          if(cloudLayout)openCloud(row);else setCloudLayout(true,row);
          finishEventPick();return;
        }
        if(cloudLayout)setCloudLayout(false);
        state.source=context.source;state.event_id=row.event_id;chosenTouch=row.event_id;
        if(state.reclaim)state.period=state.reclaim;
        chart.resetFocus();requestTouchEvent(context.source,row.event_id,row);finishEventPick();
      },
      onSelection:(row,context,status)=>{
        if(context.source==='trendline'){
          if(state.source!==context.source||!state.event_id||state.event_id!==context.selected)return;
          if(row&&(row.symbol!==state.symbol||(row.event_id!==state.event_id&&!(Array.isArray(row.merged_event_ids)&&row.merged_event_ids.includes(state.event_id)))))row=null;
          const next=row||{event_id:state.event_id,symbol:state.symbol,...(['warming','running','scanning'].includes(status)?{loading:true}:{missing:true})};
          if(chosenTouchRow?.event_id===next.event_id
            &&!!chosenTouchRow.missing===!!next.missing
            &&!!chosenTouchRow.loading===!!next.loading
            &&chosenTouchRow.current_price===next.current_price
            &&chosenTouchRow.change_pct===next.change_pct
            &&chosenTouchRow.close===next.close
            &&chosenTouchRow.high===next.high
            &&chosenTouchRow.level===next.level
            &&(chosenTouchRow.repeat_count||1)===(next.repeat_count||1))return;
          chosenTouchRow=next;render(feed.getState());return;
        }
        if(context.source!=='cloud'||String(state.cloud||'')!==String(row.id))return;
        const needsOpen=!chosenTouchRow||String(chosenTouchRow.id)!==String(row.id),changed=needsOpen||chosenTouchRow.symbol!==row.symbol||chosenTouchRow.confirmed_ms!==row.confirmed_ms;
        chosenTouch=String(row.id);chosenTouchRow={...row,touch_source:'cloud',touch_detail_state:'ready'};state.symbol=row.symbol;chartSymbol=row.symbol;
        if(needsOpen&&!cloudLayout)setCloudLayout(true,row);
        if(changed){sync();render(feed.getState());}
      },
    });
    el('alarm-preferences').addEventListener('toggle',()=>{
      window.SpikeAlarm?.openPanel?.(el('alarm-preferences').open,state.alarm_tab||null);
    });
    el('event-source').addEventListener('change',e=>selectSource(e.target.value));
    closer=window.SpikeReclaimClose.create({root,onChanged:()=>{feed.refresh();watch?.refresh();analytics?.refresh();}});
    el('mobile-sheet-backdrop')?.addEventListener('click',()=>closeAllMobileSheets());
    watch=window.SpikeReclaimWatchlist.create({root,createFeed,onScore:score=>{const hideScore=!!replay||!!state.event_id||alarmSelected()||!score;const node=el('symbol-score');node.hidden=hideScore;node.classList.toggle('is-high',!!score?.high);node.querySelector('b').textContent=score?.text||'';node.title=score?.title||'';node.setAttribute('aria-label',score?.title||'');const legScore=el('tv-legend-score');if(legScore){legScore.hidden=hideScore;legScore.classList.toggle('is-high',!!score?.high);legScore.querySelector('b').textContent=score?.text||'';}},getContext:()=>({track:feed.getState().data?.tracks[state.track],signals:signalRows(feed.getState().data,state.track),symbol:chartSymbol,period:state.period}),onOpen:()=>{backtest?.setOpen(false,false);closeAllMobileSheets();},onPeriodChange:period=>{sourceHint=period;if(sidebarView==='signals'&&['week','month'].includes(touchSource())){clearTouchSelection();signalSource=period;lastNonAlarmSignalSource=period;state.source=period;sync();render(feed.getState());}},onSelect:(symbol,options={})=>{leaveBacktest(false);clearTouchSelection();sourceHint=options.period==='month'?'month':'week';state.track=window.SpikeReclaimWatchlist.holdingTrack(feed.getState().data?.tracks,symbol,state.track,book.getOrder());if(alarmSelected()){
      const row=alarmRows.find(r=>r.symbol===symbol);
      if(row){selectAlarmMember(row);return;}
      if(alarmBatch&&['BTC-USDT-SWAP','ETH-USDT-SWAP'].includes(symbol)){selectAlarmMember({alert_id:alarmBatch.id,symbol});return;}
      delete state.alarm_symbol;alarmMember=null;
    }
    state.symbol=symbol;state.trade='';shown=50;pinned=null;chart.resetFocus();sync();render(feed.getState());}});
    analytics=window.SpikeReclaimAnalytics.create({root,host:el('view-analytics'),createFeed,onOpen:()=>{backtest?.setOpen(false,false);watch?.setOpen(false,false);},onClose:()=>setSidebarView(primaryView),onTrack:selectTrack});
    backtest=window.SpikeStrategyBacktest.create({root,onOpen:()=>{watch?.setOpen(false,false);},onSelect:value=>{
      if(cloudLayout)setCloudLayout(false);
      if(!replay)liveState={...state};const raw=value.options||value.replayOptions||value,source=raw.replay_source||raw.source;
      const options=source==='breadth-ema20'?{replay_source:source,event_id:raw.event_id||value.row.event_id,scope:raw.scope||value.row.scope||''}:{};
      replay={track:value.track,row:value.row,options};if(TRACKS.includes(value.track))state.track=value.track;state.trade='';state.symbol=value.row.symbol.replace(/USDT$/,'-USDT-SWAP');state.period=window.SpikeStrategyBacktest.periodFor(value.row,state.period);pinned=null;chart.resetFocus();render(feed.getState());
    }});
    book=window.SpikeStrategyBook.create({root,host:el('view-tracks'),tracks:TRACKS,getTrack:()=>state.track,getSnapshot:()=>feed.getState().data,getPnl:t=>summary(feed.getState().data?.tracks?.[t],t).pnl,renderRules:rulesHTML,createFeed,onSelect:selectTrack,onPicked:()=>{setSidebarView('ledger');if(isMobile())setMobileTab('ledger');},onBacktest:(track,row,options)=>{focus?.reset();backtest.open(track,row,options);}});
    el('backtest-track').addEventListener('change',event=>{if(root.classList.contains('is-paper-history')){if(state.tab==='events')state.tab='closed';selectTrack(event.target.value);setRecords(true);}else backtest.open(event.target.value);});
    el('period').addEventListener('change',event=>{if(cloudLayout&&!replay){window.SpikeCloudSignals?.setPeriod?.(event.target.value);syncLayoutControls();return;}const next=event.target.value;state.period=replay?.track===CLOUD?'12H':(replay&&isTl4hTrack(replay.track)&&!['1H','4H','12H','1D'].includes(next))?'1H':next;sync();render(feed.getState());});
    focus=window.SpikeChartFocus.bind(root);
    function stepActiveListByKey(event){
      if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key)||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey||event.defaultPrevented)return;
      if(!pageActive||root.hidden||!recordsOpen||root.classList.contains('is-replay')||root.classList.contains('is-drawing'))return;
      if(sidebarView!=='signals'&&sidebarView!=='ledger')return;
      if(event.target?.closest?.('input,select,textarea,[contenteditable=true],dialog[open],.rp-indicator-panel,.rp-watch-panel'))return;
      const focusedBtn=event.target?.closest?.('[data-tl-pick],.rp-row-select');
      const group=focusedBtn?.closest?.('.tl-rows,.rp-rows')||(!el('touch-body').hidden?el('touch-body').querySelector('.tl-rows'):root.querySelector('.rp-record-scroll .rp-rows'));
      if(!group)return;
      const buttons=Array.from(group.querySelectorAll('[data-tl-pick],.rp-row-select'));
      if(!buttons.length)return;
      const last=buttons.length-1;
      let i=focusedBtn?buttons.indexOf(focusedBtn):buttons.findIndex(b=>b.getAttribute('aria-pressed')==='true');
      let next;
      if(i<0)next=event.key==='ArrowUp'||event.key==='End'?last:0;
      else next={Home:0,End:last,ArrowDown:Math.min(i+1,last),ArrowUp:Math.max(i-1,0)}[event.key];
      event.preventDefault();event.stopPropagation();
      const targetBtn=buttons[next];
      targetBtn.focus?.({preventScroll:true});
      targetBtn.scrollIntoView?.({block:'nearest',inline:'nearest'});
      if(next!==i||targetBtn.getAttribute('aria-pressed')!=='true')targetBtn.click?.();
    }
    el('view-ledger').addEventListener('keydown',stepActiveListByKey);
    document.addEventListener('keydown',event=>{if(!el('view-ledger').contains(event.target))stepActiveListByKey(event);});
    root.addEventListener('keydown',event=>{if(event.key!=='Escape'||event.defaultPrevented||document.querySelector('dialog[open], [popover]:popover-open'))return;if(mobilePeriodSheetOpen||mobileMoreSheetOpen){event.preventDefault();event.stopPropagation();closeAllMobileSheets();}else if(recordsOpen&&root.querySelector('.rp-ledger-heading')?.classList.contains('is-searching')){event.preventDefault();event.stopPropagation();setSearch(false);}else if(cloudLayout&&!replay&&window.SpikeCloudSignals?.isSettingsOpen?.()){event.preventDefault();event.stopPropagation();window.SpikeCloudSignals.closeSettings();syncLayoutControls();}else if(indicatorsOpen){event.preventDefault();event.stopPropagation();setIndicators(false,true);}else if(recordsOpen&&sidebarView!=='ledger'&&sidebarView!=='signals'){event.preventDefault();event.stopPropagation();setSidebarView(primaryView);}else if(recordsOpen){event.preventDefault();event.stopPropagation();setRecords(false);}});
    document.addEventListener('pointerdown',event=>{if(!focus?.hidden&&indicatorsOpen&&!event.target.closest('.rp-indicators,.rp-indicator-panel,.rp-tv-dock-right'))setIndicators(false);},true);
    root.addEventListener('focusin',event=>{if(!focus?.hidden&&indicatorsOpen&&!event.target.closest('.rp-indicators,.rp-indicator-panel,.rp-tv-dock-right'))setIndicators(false);});
    root.addEventListener('click',event=>{
      const inlineCoinLink=event.target.closest('.rp-coin a,.tl-coin-link');
      if(inlineCoinLink){
        event.preventDefault();
        (inlineCoinLink.closest('[data-rp-record]')?.querySelector('.rp-row-select')||inlineCoinLink.closest('.tl-row')?.querySelector('.tl-pick'))?.click();
        return;
      }
      const record=event.target.closest('[data-rp-record]');
      if(record&&!event.target.closest('a,button,input,select')){record.querySelector('.rp-row-select')?.click();return;}
      const button=event.target.closest('button');if(!button)return;
      if(button.dataset.rpPeriod){
        if(mobilePeriodSheetOpen)setMobilePeriodSheet(false);
        if(cloudLayout&&!replay){window.SpikeCloudSignals?.setPeriod?.(button.dataset.rpPeriod);syncLayoutControls();return;}
        const next=button.dataset.rpPeriod;state.period=(replay?.track===CLOUD&&replay?.row?.origin!=='paper')?'12H':(replay&&isTl4hTrack(replay.track)&&replay?.row?.origin!=='paper'&&!['1H','4H','12H','1D'].includes(next))?'1H':next;sync();render(feed.getState());return;
      }
      if(button.dataset.rpMobileGo){
        closeAllMobileSheets();
        setMobileTab(button.dataset.rpMobileGo);
        return;
      }
      if(button.dataset.rpMobile){
        const tab=button.dataset.rpMobile;
        setMobileTab(tab);
        if((tab==='signals'||tab==='ledger')&&event.detail===0){
          const selected=root.querySelector('.tl-body:not([hidden]) .tl-pick[aria-pressed=true],.rp-record-scroll:not([hidden]) .rp-row-select[aria-pressed=true]');
          selected?.focus({preventScroll:true});
          selected?.scrollIntoView({block:'nearest',inline:'nearest'});
        }
        return;
      }
      if(button.dataset.rpMore){if(button.dataset.rpMore==='alarm')openAlarmLedger();else setSidebarView(button.dataset.rpMore);return;}
      if(button.dataset.rpFavorite){preferences.toggle(button.dataset.rpFavorite);watch?.refreshPreferences();render(feed.getState());return;}
      if(button.dataset.rpBreadth){
        leaveBacktest(false);chosenBreadthId=button.dataset.rpBreadth;
        const hit=rows(feed.getState().data,state).find(r=>String(r.id)===chosenBreadthId);
        if(hit?.symbol)state.symbol=hit.symbol;
        state.trade='';pinned=null;chart.resetFocus();sync();render(feed.getState());return;
      }
      if(button.hasAttribute('data-rp-touch-retry')){requestTouchEvent(state.source,state.event_id,chosenTouchRow,true);return;}
      if(button.dataset.rpTrendEvent){touchList?.pickEvent?.(button.dataset.rpTrendEvent);return;}
      if(button.dataset.rpSymbol){delete state.alarm_symbol;alarmMember=null;leaveBacktest(false);clearTouchSelection();state.symbol=button.dataset.rpSymbol;state.trade='';pinned=null;chart.resetFocus();if(isMobile()&&button.closest('.rp-tv-selection-detail'))setMobileTab('chart');sync();render(feed.getState());return;}
      if(button.dataset.rpClose){const data=feed.getState().data,p=data?.tracks[state.track]?.open.find(p=>String(p.id)===button.dataset.rpClose);if(p)closer.open({...p,margin_leverage:marginLeverage(data,state.track)});return;}
      if(button.dataset.rpTab){
        const nextTab=button.dataset.rpTab;
        if(!['events','open','closed'].includes(nextTab))return;
        const prevTab=state.tab;
        ledgerTab=nextTab;
        clearAlarmRoute();clearAlarmSelection();clearTouchSelection();
        state.tab=nextTab;
        if(nextTab==='open')state.history='';
        if(nextTab==='events')state.source='paper';else delete state.source;
        // Keep open/closed position lists ordered by newest time unless user explicitly sorted them.
        if(prevTab==='events'&&nextTab!=='events'&&state.sort==='score')state.sort='time_desc';
        else if(prevTab!=='events'&&nextTab==='events'&&state.sort==='time_desc')state.sort='score';
        shown=50;
        if(sidebarView!=='ledger')setSidebarView('ledger');
        else{sync();render(feed.getState());}
        return;
      }
      if(button.dataset.rpTrade){if(cloudLayout)setCloudLayout(false);leaveBacktest(false);clearTouchSelection();state.symbol='';state.trade=button.dataset.rpTrade;pinned=window.SpikeReclaimChart.select(feed.getState().data?.tracks[state.track],state.trade,history.getState().rows.find(p=>String(p.id)===state.trade));if(pinned?.stage==='closed'){state.period=window.SpikeStrategyBacktest.periodFor({entry_ms:pinned.fill_ms,exit_ms:pinned.exit_ms},state.period);if(state.tab==='events')state.tab='closed';}ledgerTab=state.tab;primaryView='ledger';sidebarView='ledger';chart.resetFocus();if(isMobile()&&button.closest('.rp-tv-selection-detail'))setMobileTab('chart');sync();setSidebarView('ledger');return;}
      const action=button.dataset.rpAction;
      const fromMoreSheet=Boolean(mobileMoreSheetOpen&&button.closest?.('#rp-mobile-more-sheet'));
      if(fromMoreSheet&&action!=='mobile-more-sheet')setMobileMoreSheet(false);
      if(button.hasAttribute?.('data-theme-toggle')&&fromMoreSheet){setTimeout(syncMobileMoreSheetDom,0);return;}
      if(action==='close-mobile-sheets'){closeAllMobileSheets();return;}
      if(action==='mobile-dismiss-chart'){closeAllMobileSheets();setMobileTab(lastListMobileTab||'signals');return;}
      if(action==='mobile-legend-toggle'){mobileLegendCollapsed=!mobileLegendCollapsed;syncMobileLegend();return;}
      if(action==='mobile-period-sheet'){setMobilePeriodSheet(!mobilePeriodSheetOpen);return;}
      if(action==='mobile-more-sheet'){setMobileMoreSheet(!mobileMoreSheetOpen);return;}
      if(action==='mobile-draw'){
        const willOpen=!drawings?.isMobileSheetOpen?.();
        if(willOpen){setMobilePeriodSheet(false);setMobileMoreSheet(false);if(indicatorsOpen)setIndicators(false);watch?.setOpen?.(false,false);}
        drawings?.toggleMobileSheet?.();
        return;
      }
      if(action==='open-command'){closeAllMobileSheets();document.getElementById('workspace-search')?.click();return;}
      if(action==='range-layout'){setCloudLayout(false);setIndicators(false);return;}
      if(action==='cloud-layout'){setCloudLayout(true);setIndicators(false);return;}
      if(action==='mobile-open-chart'){setMobileTab('chart');return;}
      if(action==='toggle-sel-detail'){selDetailCollapsed=!selDetailCollapsed;render(feed.getState());return;}
      if(action==='tv-track'||action==='tv-tracks'){openSidebarView('tracks');return;}
      if(action==='tv-signals'){
        if(recordsOpen&&sidebarView==='signals'&&alarmSelected()){selectSource(lastNonAlarmSignalSource||'week');return;}
        if(!recordsOpen||sidebarView!=='signals')openSidebarView('signals');
        else root.querySelector('.tl-body:not([hidden]) .tl-scroll')?.scrollTo?.({top:0,behavior:window.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
        return;
      }
      if(action==='tv-ledger'){
        if(!recordsOpen||sidebarView!=='ledger')openSidebarView('ledger');
        else root.querySelector('.rp-record-scroll')?.scrollTo?.({top:0,behavior:window.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
        return;
      }
      if(action==='tv-info'){const pop=el('tv-info-pop'),btn=root.querySelector('.rp-tv-foot-actions [data-rp-action="tv-info"]');if(pop){const open=pop.hidden;pop.hidden=!open;btn?.setAttribute('aria-expanded',String(open));}return;}
      if(action==='tv-book'){book?.show?.(alarmSelected()?'breadth-ema20':state.track);return;}
      if(action==='tv-account'){openSidebarView('account');return;}
      if(action==='tv-price-alerts'){openSidebarView('price-alerts');return;}
      if(action==='alarm'||action==='tv-alarm'){openAlarmLedger();return;}
      if(action==='analytics'){openSidebarView('analytics');return;}
      if(action==='filter'){
        const heading=root.querySelector('.rp-ledger-heading');
        const next=!heading.classList.contains('is-filters-open');
        heading.classList.toggle('is-filters-open',next);
        button.setAttribute('aria-pressed',String(next));
        button.setAttribute('aria-expanded',String(next));
        return;
      }
      if(action==='history'||action==='today'){state.history=action==='today'||state.history?'':'1';if(state.history&&!TRACKS.includes(state.track))state.history='';if(state.history&&state.tab==='open'){state.tab='closed';ledgerTab='closed';}shown=50;sync();render(feed.getState());return;}
      if(action==='retry-history'){history.load(history.getState().loaded);return;}
      if(action==='clear-search'){updateSearch('');el('search').focus({preventScroll:true});return;}
      if(action==='search'){setSearch(!root.querySelector('.rp-ledger-heading').classList.contains('is-searching'));return;}
      if(action==='watch'){watch.toggle();return;}
      if(action==='records'){setRecords(!recordsOpen);return;}
      if(action==='close-records'){setRecords(false);return;}
      if(action==='fit'){if(cloudLayout&&!replay){window.SpikeCloudSignals?.focusChart?.();return;}if(root.classList.contains('is-replay')){chart.resetFocus();render(feed.getState());}else chart.fit();return;}
      if(action==='latest'){if(cloudLayout&&!replay){window.SpikeCloudSignals?.latestChart?.();return;}chart.latest();return;}
      if(action==='indicators'){if(cloudLayout&&!replay){window.SpikeCloudSignals?.toggleSettings?.(button);syncLayoutControls();return;}setIndicators(!indicatorsOpen);return;}
      if(action==='monthly'){chartSettings?.setMonthlyEnabled(!chartSettings.getState().monthlyEnabled);return;}
      if(action==='ma'){ma=!ma;render(feed.getState());return;}
      if(action==='internal'){internal=!internal;render(feed.getState());return;}
      if(action==='backtest-list'){if(root.classList.contains('is-paper-history')){if(!recordsOpen&&state.tab==='events')state.tab='closed';setSidebarView('ledger');setRecords(!recordsOpen);}else backtest.setOpen(true);return;}
      if(action==='backtest-exit'){if(root.classList.contains('is-paper-history')){state.symbol=chartSymbol;state.trade='';pinned=null;chart.resetFocus();}else leaveBacktest();sync();render(feed.getState());return;}
      if(action==='follow'){delete state.alarm_symbol;alarmMember=null;leaveBacktest(false);clearTouchSelection();chosenBreadthId='';state.symbol='';state.trade='';pinned=null;chart.resetFocus();sync();render(feed.getState());return;}
      if(action==='more'){if(state.history)history.load(true);else{shown+=50;render(feed.getState());}}
    });
    el('scope').addEventListener('change',event=>{state.scope=event.target.value;shown=50;sync();render(feed.getState());});
    el('sort').addEventListener('change',event=>{state.sort=recordSort(event.target.value);shown=50;root.querySelector('.rp-record-scroll').scrollTop=0;sync();render(feed.getState());});
    el('search').addEventListener('input',event=>updateSearch(event.target.value));
    root.addEventListener('error',event=>{if(event.target.tagName==='IMG')event.target.hidden=true;},true);
    setSidebarView(sidebarView);
  }
  function leaveBacktest(restore=true){
    if(replay&&cloudLayout)setCloudLayout(false);
    if(replay&&restore&&liveState)state={...liveState};if(replay?.track==='breadth-ema20')backtest?.clearReplayLink();if(replay?.track===CLOUD)window.SpikeCloudBookRoute?.write(null);replay=null;liveState=null;backtest?.setOpen(false,false);chart?.resetFocus();
  }
  function selectTrack(track){
    if(!SELECTABLE_TRACKS.includes(track))return;
    const wasReplay=!!replay,fromSignals=sidebarView==='signals'||alarmSelected();
    leaveBacktest(false);
    if(track===state.track&&!wasReplay&&!fromSignals)return;
    clearAlarmRoute();clearAlarmSelection();clearTouchSelection();
    if(fromSignals&&!['events','open','closed'].includes(ledgerTab))ledgerTab='open';
    primaryView='ledger';
    state.track=track;state.trade='';chosenBreadthId='';
    if(!TRACKS.includes(track)||state.tab==='open')state.history='';
    pinned=null;shown=50;
    if(sidebarView!=='ledger')setSidebarView('ledger');
    else{activatePrimaryContext('ledger');sync();render(feed.getState());}
  }
  function updateSearch(query){
    if(state.q===query)return;
    state.q=query;shown=50;
    sync();render(feed.getState());
  }
  function showSearch(value){
    const heading=root.querySelector('.rp-ledger-heading'),button=heading.querySelector('[data-rp-action="search"]');
    heading.classList.toggle('is-searching',value);heading.querySelector('.rp-search').hidden=!value;
    button.setAttribute('aria-expanded',String(value));button.setAttribute('aria-label',value?'收起搜索':'搜索币种');
    button.title=value?'收起搜索':'搜索币种';
    return button;
  }
  function setSearch(value){
    const button=showSearch(value);
    if(!value)updateSearch('');
    (value?el('search'):button).focus({preventScroll:true});
  }
  function setIndicators(value,focus=false){
    if(value&&isMobile()){
      mobilePeriodSheetOpen=false;mobileMoreSheetOpen=false;
      const pSheet=el('period-sheet');if(pSheet){pSheet.hidden=true;pSheet.classList.remove('is-open');}
      syncMobileMoreSheetDom();
      drawings?.closeMobileSheet?.();
      watch?.setOpen?.(false,false);
    }
    indicatorsOpen=value;const panel=root.querySelector('.rp-indicator-panel');if(!panel)return;
    panel.classList.toggle('is-open',value);panel.inert=!value;panel.setAttribute('aria-hidden',String(!value));
    root.querySelectorAll('[data-rp-action="indicators"]').forEach(t=>t.setAttribute('aria-expanded',String(value)));
    syncMobileBackdrop();
    const trigger=root.querySelector('.rp-bar-tools [data-rp-action="indicators"]');
    if(focus)trigger?.focus({preventScroll:true});
  }
  function setRecords(value,focus=true,{persist=true,view=sidebarView}={}){
    if(persist&&value!==keepLedgerOpen){
      keepLedgerOpen=value;
      try{window.sessionStorage.setItem(ledgerPreference,value?'1':'0');}catch{}
    }
    if(value){
      backtest?.setOpen(false,false);
      watch?.setOpen(false,false);
      state.ledger='1';
    }else{
      delete state.ledger;
      history.select(null);
      if(!alarmSelected()||!state.alarm_symbol)touchList?.set(null);
    }
    sheet?.reset();
    recordsOpen=value;
    const panel=root.querySelector('.rp-records');
    const historical=root.classList.contains('is-paper-history');
    const trigger=root.querySelector('[data-rp-action="records"]');
    root.classList.toggle('has-ledger',value);
    root.classList.toggle('has-history-list',value&&historical);
    panel.classList.toggle('is-open',value);
    panel.inert=!value;
    panel.setAttribute('aria-hidden',String(!value));
    trigger?.setAttribute('aria-expanded',String(value));
    trigger?.classList?.toggle('is-tool-active',value);
    if(historical)root.querySelector('[data-rp-action="backtest-list"]').setAttribute('aria-expanded',String(value));
    sync();syncBodyLedger();setSidebarView(view);
    if(value&&sidebarView!=='ledger'&&sidebarView!=='signals')render(feed.getState());
    if(!value&&focus){
      const target=historical?root.querySelector('[data-rp-action="backtest-list"]'):isMobile()?root.querySelector('[data-rp-mobile="chart"]'):trigger;
      target?.focus({preventScroll:true});
    }
  }
  const forAll=(sel,fn)=>{const nodes=root.querySelectorAll(sel);if(nodes?.length)nodes.forEach(fn);else{const one=root.querySelector(sel);if(one)fn(one);}};
  function syncLayoutControls(){
    const inCloud=cloudLayout&&!replay;
    forAll('[data-rp-action="range-layout"]',b=>b.setAttribute('aria-pressed',String(!inCloud)));
    forAll('[data-rp-action="cloud-layout"]',b=>b.setAttribute('aria-pressed',String(inCloud)));
    forAll('[data-rp-action="indicators"]',b=>b.classList?.toggle('is-cloud',inCloud));
    root.querySelector('.rp-bar-tools [data-rp-action="indicators"]')?.classList?.toggle('is-cloud',inCloud);
    if(inCloud){
      const p=window.SpikeCloudSignals?.getPeriod?.()||'12H';
      const periodButtons=root.querySelectorAll('[data-rp-period]');
      const barPeriodButtons=root.querySelectorAll('.rp-bar-tools [data-rp-period]');
      periodButtons.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.rpPeriod===p)));
      const activeBtn=Array.from(barPeriodButtons.length?barPeriodButtons:periodButtons).find(b=>b.dataset.rpPeriod===p);
      if(activeBtn)window.SpikeChartFocus?.revealControl?.(activeBtn);
      const extraPeriod=el('extra-period');
      if(extraPeriod){extraPeriod.hidden=!!activeBtn;if(!extraPeriod.hidden)extraPeriod.textContent=p;}
      const periodSelect=el('period');if(periodSelect)periodSelect.value=p;
      const countEl=el('indicator-count');if(countEl)countEl.hidden=true;
      const cloudSettingsOpen=Boolean(window.SpikeCloudSignals?.isSettingsOpen?.());
      forAll('[data-rp-action="indicators"]',b=>b.setAttribute('aria-expanded',String(cloudSettingsOpen)));
      const foot=root.querySelector('.rp-chart-foot');if(foot)foot.textContent='OKX · 12H 信号 · 多空参考线、支撑阻力与云带';
    }
    syncMobileLegend();
  }
  function openCloud(record=null){
    if(!chartSymbol||!window.SpikeCloudSignals)return;
    cloudSymbol=chartSymbol;
    window.SpikeCloudSignals.openEmbedded(chartSymbol,()=>{cloudLayout=false;cloudSymbol='';root.classList.remove('is-cloud-layout');syncBodyLedger();syncLayoutControls();chart?.setActive(pageActive&&!document.hidden);if(pageActive)render(feed.getState());},root,record,{onChart:(inst,frame)=>drawings?.attach(inst,frame),onPeriod:()=>syncLayoutControls(),onSettingsChange:()=>syncLayoutControls()});
    syncLayoutControls();
  }
  function setCloudLayout(value,record=null){
    if(value===cloudLayout||!chartSymbol)return;
    if(value){focus?.reset();setIndicators(false);watch?.setOpen(false,false);if(!replay)backtest?.setOpen(false,false);cloudLayout=true;root.classList.add('is-cloud-layout');syncBodyLedger();chart?.setActive(false);openCloud(record||(state.source==='cloud'&&state.cloud?chosenTouchRow:null));syncLayoutControls();}
    else window.SpikeCloudSignals?.closeEmbedded();
  }
  function sync(){const params={...state};delete params.monthEvent;
    if(!params.ledger&&(alarmSelected()||(sidebarView==='signals'&&state.tab==='events'&&(state.event_id||state.cloud))))params.ledger='0';
    window.SpikeNavigation?.sync('signals',{pane:'reclaim',...params});}
  // Compare the last rendered source; serializing the DOM also includes user-opened
  // disclosures and browser-normalized image markup.
  const renderedMarkup=new WeakMap();
  function replace(id,html){
    const node=el(id);if(!node)return;
    if(renderedMarkup.get(node)===html)return;
    node.innerHTML=html;
    renderedMarkup.set(node,html);
  }
  function renderSelectionDetail({data,items,track,selected,publicTouches,breadth,cloud,source}){
    const box=el('selection-detail');if(!box)return;
    let title='选中详情', meta='', body='';
    if(publicTouches){
      if(source==='alarm'){
        if(alarmMember&&!alarmMember.comparison){
          title=base(alarmMember.symbol)+(alarmMember.side==='lower'?' · 下轨报警':' · 上轨报警');
          body=touchDetailHTML(alarmMember,{source,period:state.period,favorite:preferences?.has(alarmMember.symbol),platform});
        }else if(alarmMember?.comparison){
          title=base(alarmMember.symbol)+' · 对照行情';body='<div class="rp-event-facts"><span>报警 '+date(alarmMember.alert_ms)+' 北京</span><span>该币未列入本批触价成员</span></div>';
        }else if(state.alarm_symbol&&alarmBatch&&!alarmMember){
          title=base(state.alarm_symbol);body='<p role="status">这个币种不在本次报警中。</p>';
        }
      }else if(source==='trendline'&&chosenTouchRow&&!chosenTouchRow.missing&&!chosenTouchRow.loading){
        const row=chosenTouchRow,isTouch=row.kind==='touch',touchTf=(row.timeframe==='5m'||(finite(row.confirmed_ms)&&finite(row.candle_ms)&&row.confirmed_ms-row.candle_ms===300000))?'5m':'1H',refVal=isTouch&&finite(row.high)?row.high:row.close;
        const pctVal=finite(row.change_pct)?row.change_pct:(finite(row.current_price)&&row.current_price>0&&finite(refVal)&&refVal>0?(row.current_price/refVal-1)*100:null);
        const pctLabel=pctVal!==null?(pctVal>0.0005?'+':'')+pctVal.toFixed(2)+'%':'';
        const pctCls=pctVal===null?'':pctVal>0.0005?'is-pos':pctVal<-0.0005?'is-neg':'';
        title=base(row.symbol)+(isTouch?' · '+touchTf+' 触达压力线':' · 1H 收盘上破')+(pctLabel?' · '+pctLabel:'');
        body='<div class="rp-event-facts"><span>'+esc(date(row.confirmed_ms))+' 北京</span><span>'+(isTouch?'触达':'收盘')+' <b>'+esc(price(refVal))+'</b></span>'+(finite(row.current_price)?'<span>现价 <b>'+esc(price(row.current_price))+'</b>'+(pctLabel?' <em class="'+pctCls+'">('+esc(pctLabel)+')</em>':'')+'</span>':'')+'<span>4H 压力线 <b>'+esc(price(row.level))+'</b></span>'+(finite(row.prebreak_low)?'<span title="当根及前 10 根 1H 的最低价">前低 <b>'+esc(price(row.prebreak_low))+'</b></span>':'')+'</div>';
      }else if(source!=='trendline'&&chosenTouchRow){
        const coin=base(chosenTouchRow.symbol), upper=source==='cloud'?chosenTouchRow.side===-1:chosenTouchRow.side==='upper';
        const sigRow=touchScores?touchScores.get(`${chosenTouchRow.week||''}|${chosenTouchRow.symbol}|${chosenTouchRow.side}`):null;
        title=`${coin} · ${source==='cloud'?'12H 云带':(source==='month'?'月首周':'周一')+(upper?'上轨触价':'下轨触价')}`;
        meta='';
        body=touchDetailHTML(chosenTouchRow,{source,score:sigRow??null,period:state.period,favorite:preferences?.has(chosenTouchRow.symbol),platform,currentTrack:state.track,returnUrl:location.hash});
      }
    }else if(breadth&&state.tab==='events'){
      const hit=items.find(r=>String(r.id)===String(chosenBreadthId))||items[0]||null;
      if(hit){
        if(!chosenBreadthId)chosenBreadthId=String(hit.id);
        title=`全市场宽度 · ${date(hit.candle_ms)}`;
        meta=`${finite(hit.n)?`${num(hit.n,0)} 币首碰`:'待读取'} · ${signalStatus(hit)}`;
        body=detailHTML(hit,{...state,tab:'events'},data?.now_ms||Date.now(),{platform});
      }
    }else{
      const selectedTrade=state.trade&&(items.find(r=>String(r.id)===String(state.trade))||(track?.open||[]).find(r=>String(r.id)===String(state.trade))||(track?.closed||[]).find(r=>String(r.id)===String(state.trade))||selected);
      const row=state.trade?selectedTrade:(state.symbol&&items.find(r=>r.symbol===state.symbol))
        ||(state.tab!=='events'&&selected&&selected.stage!==undefined?selected:null)
        ||(state.tab==='events'&&items.find(r=>r.symbol===chartSymbol))
        ||items[0]||null;
      if(row){
        const ev=state.tab==='events';
        title=`${base(row.symbol)} · ${ev?(cloud?'12H 信号':isTl4hRow(row)?'4H 趋势线信号':'触价详情'):row.stage==='closed'?'已结束明细':'持仓明细'}`;
        meta=ev?signalStatus(row):`${sideLabel(row)} · ${stage(row,data?.now_ms||Date.now())}`;
        body=detailHTML(row,{...state,v3:data?.v3},{...(data||{}),now_ms:data?.now_ms||Date.now()}.now_ms,{favorite:preferences?.has(row.symbol),platform});
      }
    }
    box.hidden=!body;
    box.classList.toggle('is-collapsed',selDetailCollapsed);
    const toggle=root.querySelector('[data-rp-action="toggle-sel-detail"]');
    toggle?.setAttribute('aria-expanded',String(!selDetailCollapsed));
    const selBody=el('sel-body');if(selBody)selBody.hidden=selDetailCollapsed;
    if(!body){selSignature='';return;}
    const nextSig=JSON.stringify([title,meta,body]);
    if(nextSig!==selSignature){
      el('sel-title').textContent=title;
      el('sel-meta').textContent=meta;
      const expanded=el('sel-body').querySelector('[data-event-accounts]')?.open&&el('sel-body').dataset.eventId===chosenTouchRow?.event_id;
      replace('sel-body',body);
      el('sel-body').dataset.eventId=chosenTouchRow?.event_id||'';
      const accounts=el('sel-body').querySelector('[data-event-accounts]');
      if(accounts&&expanded)accounts.open=true;
      selSignature=nextSig;
    }
  }
  function render(current){
    if(!pageActive)return;mount();
    if(feed.select(state.track))return;
    const {data,error,busy}=current, track=data?.tracks?.[state.track], stats=summary(track,state.track);
    const cloudReplay=replay?.track===CLOUD;if(cloudReplay)state.period='12H';
    const tl4hReplay=Boolean(replay&&isTl4hTrack(replay.track));if(tl4hReplay&&!['1H','4H','12H','1D'].includes(state.period))state.period='1H';
    const pendingDetail=detailPending(data,state.track);
    if(pendingDetail&&!busy&&!error)feed.refresh();
    root.setAttribute('aria-busy',String(busy && !data));
    el('account-label').textContent=trackLabel(state.track)+' 模拟';
    const missingTrack=data&&!track;
    const worker=data?.worker, workerIssue=worker && (worker.alive!==true || worker.error);
    el('status').textContent=data ? `${error?'上次记录':'更新于'} ${date(data.now_ms)} · 北京时间 · ${workerIssue?'后台需要检查':busy?'同步中…':'每 10 秒同步'}${worker?.queue>0?` · 等待处理 ${worker.queue} 条`:''}` : busy?'正在读取模拟盘…':'尚未读取到模拟盘数据';
    el('error').hidden=!error && !workerIssue && !missingTrack;
    el('error').textContent=error ? `同步失败：${error}。${data?'保留上次记录，正在自动重试。':'正在自动重试。'}` : workerIssue ? `后台状态异常：${worker.error || '处理线程未运行'}。当前展示已保存的记录。` : missingTrack ? `${trackLabel(state.track)} 策略暂未返回，无法显示该策略数据。` : '';
    book?.sync();
    el('tv-track-label').textContent=trackLabel(state.track)+' · 策略模拟';
    root.querySelector('.rp-tv-track')?.setAttribute('title',`${trackLabel(state.track)} · 切换策略`);
    root.querySelectorAll('[data-rp-tab]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.rpTab===state.tab)));
    const breadth=isBreadthTrack(state.track),cloud=isCloudTrack(state.track),tl4h=isTl4hTrack(state.track),inSignals=sidebarView==='signals',inLedger=sidebarView==='ledger',publicTouches=inSignals,currentSource=activeSignalSource();
    const sidebarTitle={'price-alerts':'价格警报',tracks:'策略',analytics:'统计分析',account:'账户与规则'}[sidebarView];
    root.querySelector('.rp-records').setAttribute('aria-label',sidebarTitle||(inSignals?eventLabels[currentSource]:trackLabel(state.track)+' 模拟账户'));
    for(const [tab,name] of [['events','触价'],['open','持仓'],['closed','已结束']]){
      const button=root.querySelector('[data-rp-tab="'+tab+'"]');
      if(button?.firstChild?.nodeType===3)button.firstChild.nodeValue=name;
      if(button)button.title=trackLabel(state.track)+' · 模拟'+name;
    }
    root.querySelector('.rp-ledger-tabs').hidden=!inLedger;
    el('event-count').hidden=!inSignals;
    el('event-source').parentElement.hidden=!inSignals;
    el('event-source').value=currentSource;
    root.querySelector('.rp-tv-track').hidden=!inLedger;
    root.dataset.eventSource=inSignals?currentSource:'';
    drawings?.renderAlertLedger?.();
    const selectedPeriod=inSignals&&['week','month'].includes(currentSource)?state.event_id?.split('|')[0]:'';
    el('event-period').textContent=inSignals?(selectedPeriod||(currentSource==='week'?'本周':currentSource==='month'?'本月':'')):trackLabel(state.track)+' · 模拟';
    if((cloud||!TRACKS.includes(state.track)||state.tab==='open')&&state.history)state.history='';
    const filter=root.querySelector('[data-rp-action="filter"]');
    filter.hidden=inSignals&&['cloud','alarm'].includes(currentSource);
    filter.classList.toggle('is-active',inSignals?Boolean(state.reclaim||(currentSource==='week'&&state.min_score!=='all')||(currentSource==='trendline'&&(state.trend_kind==='break'||state.trend_kind==='touch'))):inLedger&&state.tab!=='events'&&state.scope!=='funded');
    if(filter.hidden&&filter.getAttribute('aria-expanded')==='true'){
      root.querySelector('.rp-ledger-heading').classList.remove('is-filters-open');
      filter.setAttribute('aria-expanded','false');filter.setAttribute('aria-pressed','false');
    }
    if(el('search').value!==state.q)el('search').value=state.q;
    if(state.q&&el('search').parentElement.hidden)showSearch(true);
    root.querySelector('[data-rp-action="clear-search"]').hidden=!state.q;
    root.querySelector('[data-rp-action="search"]').classList.toggle('has-query',!!state.q);
    root.querySelector('[data-rp-action="history"]').setAttribute('aria-pressed',String(!!state.history));
    root.querySelector('[data-rp-action="history"]').setAttribute('aria-label',state.history?'返回今日记录':'历史记录');
    root.querySelector('[data-rp-action="today"]').hidden=!inLedger||!state.history;
    el('list-period').textContent=inSignals
      ?currentSource==='week'?(selectedPeriod||'本周')+' · 北京时间':currentSource==='month'?(selectedPeriod||'本月')+' · 北京时间':'近期记录 · 北京时间'
      :state.history?'历史 · 今日之前':state.tab==='open'?'当前持仓':(breadth||cloud||tl4h)?'近期记录 · 北京时间':'今日 · 北京时间';
    el('scope').value=state.scope;el('scope-label').hidden=!inLedger||state.tab==='events';
    root.querySelector('[data-rp-action="history"]').hidden=!inLedger||cloud;
    const timeSortOnly=(inSignals&&!['week','alarm'].includes(currentSource))||(inLedger&&state.tab!=='events'&&(breadth||cloud||tl4h));
    const isTrendSource=inSignals&&currentSource==='trendline';
    el('sort').querySelector('option[value="score"]').hidden=timeSortOnly;
    const optChgDesc=el('sort').querySelector('option[value="change_desc"]');
    const optChgAsc=el('sort').querySelector('option[value="change_asc"]');
    if(optChgDesc)optChgDesc.hidden=!isTrendSource;
    if(optChgAsc)optChgAsc.hidden=!isTrendSource;
    if(!isTrendSource&&(state.sort==='change_desc'||state.sort==='change_asc'))state.sort=defaultSortFor(state.tab, state.source);
    el('sort').value=timeSortOnly&&state.sort==='score'?'time_desc':state.sort;
    const sortVal=el('sort').value,sortWrap=el('sort').parentElement;
    sortWrap.title='排序 · '+SORTS[sortVal];
    sortWrap.dataset.time=String(sortVal!=='score');
    sortWrap.dataset.sort=sortVal;
    const selected=replay||alarmSelected()||publicTouches&&touchSource()==='trendline'?null:state.symbol&&!state.trade?window.SpikeReclaimWatchlist.coinTrade(track,state.symbol):window.SpikeReclaimChart.select(track,state.trade,pinned||history.getState().rows.find(p=>String(p.id)===state.trade));if(state.trade&&selected)pinned=selected;
    readOlderPosition(state.track,state.trade,Boolean(data&&track&&state.trade&&!selected&&TRACKS.includes(state.track)&&!breadth&&!replay));
    chartSymbol=state.symbol||selected?.symbol||(state.trade?'':'BTC-USDT-SWAP');
    const historical=!!state.trade&&selected?.stage==='closed',replaying=!!replay||historical;
    root.classList.toggle('is-backtest',!!replay);root.classList.toggle('is-paper-history',historical);root.classList.toggle('is-replay',replaying);root.classList.toggle('is-cloud-replay',cloudReplay);root.classList.toggle('has-history-list',historical&&recordsOpen);syncBodyLedger();
    el('backtest-mode').hidden=!replaying;el('backtest-summary').hidden=!replaying;
    el('backtest-mode').querySelector('strong').textContent=replay?.row?.origin==='paper'?(replay.row.status==='open'?'前向模拟 · 持仓中':'前向模拟 · OKX'):cloudReplay?'OKX · 12H 历史回测':tl4hReplay?'OKX · 4H 趋势线回测':historical?'前向模拟 · 已结束':'历史回测';
    el('backtest-track').setAttribute('aria-label',historical?'历史交易策略':'回测策略');el('backtest-summary').setAttribute('aria-label',historical?'所选历史交易':'所选回测交易');
    const listButton=root.querySelector('[data-rp-action="backtest-list"]');listButton.setAttribute('aria-controls',historical?'rp-record-panel':'strategy-backtest-panel');listButton.setAttribute('aria-expanded',String(historical?recordsOpen:backtest?.isOpen()));
    if(replay){el('backtest-track').value=replay.track;replace('backtest-summary',window.SpikeStrategyBacktest.summaryHTML(replay.row));}
    else if(historical){el('backtest-track').value=state.track;replace('backtest-summary',window.SpikeStrategyBacktest.summaryHTML(window.SpikeReclaimChart.paperReplayTrade(selected),{source:'OKX',mode:'前向模拟',costNote:funded(selected)?'已扣手续费':'影子记录 · 不计入净值',funded:funded(selected)}));}
    const breadthTrackOption=el('backtest-track').querySelector('option[value="breadth-ema20"]');breadthTrackOption.hidden=historical;breadthTrackOption.disabled=historical;
    const liveBreadthOption=el('backtest-track').querySelector('option[value="live-breadth"]');liveBreadthOption.hidden=!historical;liveBreadthOption.disabled=!historical;
    const fitButton=root.querySelector('[data-rp-action="fit"]');fitButton.setAttribute('aria-label',replaying?'定位交易':'显示全部 K 线');fitButton.title=replaying?'显示开仓、平仓及附近 K 线':'显示全部已加载 K 线';
    analytics?.setTrack(state.track);
    if(cloudLayout){if(cloudSymbol!==chartSymbol)openCloud(state.source==='cloud'&&state.cloud?chosenTouchRow:null);}
    else if(replay)chart.showReplay(replay.track,replay.row,state.period,cloudReplay?false:ma,cloudReplay?false:internal,false,replay.options||replay.replayOptions||(replay.replay_source?replay:{}));
    else if(state.event_id&&state.symbol&&!state.trade&&['week','month'].includes(state.source)){
      const event=chosenTouchRow?.event_id===state.event_id?chosenTouchRow:{source:state.source,event_id:state.event_id,symbol:chartSymbol,touch_detail_state:'loading'};
      if(state.source==='month')chart.showMonthEvent(chartSymbol,state.event_id,state.period,ma,internal);
      else chart.showTouchEvent?.(chartSymbol,event,state.period,ma,internal);
    }
    else if(publicTouches&&touchSource()==='trendline'&&state.event_id&&state.symbol){
      chart.showTrendEvent(chartSymbol,chosenTouchRow?.event_id===state.event_id?chosenTouchRow:{event_id:state.event_id,symbol:chartSymbol,loading:true},state.period,ma);
    }
    else if(historical)chart.showHistory(state.track,selected,state.period,ma,internal);
    else if(alarmSelected()&&state.alarm_symbol){
      if(alarmMember)chart.showAlarmEvent(chartSymbol,alarmMember,state.period,ma,internal);
      else chart.showAlarmEvent(chartSymbol,{symbol:chartSymbol,event_id:state.alert_id+'|'+chartSymbol,
        touch_detail_state:alarmBatch?'missing':alarmLookup,touch_detail_error:alarmLookupError,retryDetail:()=>touchList?.refresh()},state.period,ma,internal);
    }
    else if(alarmSelected()||publicTouches&&touchSource()==='trendline')chart.show(null,state.period,ma,chartSymbol,internal,[]);
    else chart.show(selected?{...selected,asof_ms:data?.now_ms}:null,state.period,ma,chartSymbol,internal,[...(track?.open||[]),...(track?.closed||[]),...(pinned&&!track?.closed?.some(p=>p.id===pinned.id)?[pinned]:[])].filter(p=>funded(p)&&p.symbol===chartSymbol));
    watch?.render();if(replay)el('symbol-score').hidden=true;el('period').value=state.period;el('period').disabled=cloudReplay;
    el('period').querySelectorAll('option').forEach(opt=>{const ok=!tl4hReplay||['1H','4H','12H','1D'].includes(opt.value);opt.disabled=!ok;opt.hidden=!ok;});
    if(!selected&&state.trade){el('chart-notice').textContent=olderPositionStatus||'该交易不在当前返回记录中。';el('chart-notice').hidden=false;}
    root.querySelectorAll('[data-rp-action="ma"]').forEach(button=>button.setAttribute('aria-checked',String(ma)));
    root.querySelector('[data-rp-action="internal"]')?.setAttribute('aria-checked',String(internal));
    root.querySelector('[data-rp-action="monthly"]')?.setAttribute('aria-checked',String(!!chartSettings?.getState().monthlyEnabled));
    const inCloud=cloudLayout&&!replay;
    const activeSettings=Number(ma)+Number(internal)+(chartSettings?.activeCount()||0);
    if(!inCloud){el('indicator-count').textContent=String(activeSettings);el('indicator-count').hidden=!activeSettings;forAll('[data-rp-action="indicators"]',b=>b.setAttribute('aria-expanded',String(indicatorsOpen)));}
    const followPressed=String(!replay&&!state.trade&&!state.symbol),followLabel=historical?'返回实时':'跟随最新单';
    forAll('[data-rp-action="follow"]',b=>{b.setAttribute('aria-pressed',followPressed);b.setAttribute('aria-label',followLabel);b.title=followLabel;});
    const periodButtons=root.querySelectorAll('[data-rp-period]');
    const barPeriodButtons=root.querySelectorAll('.rp-bar-tools [data-rp-period]');
    const extraPeriod=el('extra-period');
    root.querySelector('.rp-more-periods').hidden=cloudReplay;root.querySelector('.rp-indicators').hidden=cloudReplay;
    if(!inCloud){
      extraPeriod.hidden=Array.from(barPeriodButtons.length?barPeriodButtons:periodButtons).some(b=>b.dataset.rpPeriod===state.period);
      if(!extraPeriod.hidden)extraPeriod.textContent=state.period;
      periodButtons.forEach(b=>{
        const p=b.dataset.rpPeriod;
        b.hidden=(cloudReplay&&p!=='12H')||(tl4hReplay&&!['1H','4H','12H','1D'].includes(p));
        b.disabled=cloudReplay||(tl4hReplay&&!['1H','4H','12H','1D'].includes(p));
        const pressed=String(p===state.period);
        if(b.getAttribute('aria-pressed')!==pressed){
          b.setAttribute('aria-pressed',pressed);
          if(pressed==='true'&&b.closest?.('.rp-bar-tools'))window.SpikeChartFocus.revealControl(b);
        }
      });
    }
    replace('symbol-icon',chartSymbol?icons.avatar(base(chartSymbol),'rp-avatar rp-bar-avatar'):'');
    replace('symbol-label',chartSymbol?esc(base(chartSymbol)):'选择币种');
    if(!inCloud)root.querySelector('.rp-chart-foot').textContent=cloudReplay?'OKX · 12H · EMA20/EMA50 与周轨按冻结信号绘制 · 退出保留原 1H 时段':tl4hReplay?'OKX · 4H 趋势线回测 · 紫斜线为 4H 主下降压力线 · 蓝/橙为 1H EMA20/50 · 红虚线止损 / 绿虚线 5R 止盈':replay?'历史回测 · 标线为原成交价及原周期成交区间':historical?'前向模拟 · 开平仓时段 · OKX':alarmMember?(alarmMember.comparison?'全市场报警 · 对照行情 · OKX':'全市场报警 · '+date(alarmMember.alert_ms)+' 北京 · OKX'):inSignals&&currentSource==='trendline'?'OKX · 5m 触达 / 1H 上破 · 4H 下降压力线':state.event_id&&eventLabels[state.source]?`${eventLabels[state.source]} · 触价所在 K 线 · OKX`:'逐周 1.618 区间 · 开平仓按实际成交标记';
    el('watermark').textContent=chartSymbol?base(chartSymbol):'';
    syncLayoutControls();
    const allin=isAllinTrack(state.track);
    el('view-account')?.classList?.toggle('has-capital',allin);
    el('capital').hidden=!allin;el('capital').textContent=allin?capitalLabel(track):'';
    const refillMarkup=allin?refillsHTML(track):'';
    if(refillMarkup!==refillSignature){
      const refillOpen=el('refills').querySelector('details')?.open;
      replace('refills',refillMarkup);refillSignature=refillMarkup;
      if(refillOpen&&el('refills').querySelector('details'))el('refills').querySelector('details').open=true;
    }
    replace('equity',num(stats.equity));replace('pnl',`<b class="${tone(stats.pnl)}">${signed(stats.pnl)}</b>`);
    const equityLabel=cloud?'账户净值':'净值';
    const alarmInfo=alarmSelected();
    if(alarmInfo){
      const batch=alarmBatch,desc=batch?(batch.side==='lower'?'急跌':'急涨')+' · '+batch.n+' 币':'全市场报警';
      replace('tv-foot-info',`<b>${esc(desc)}</b><small>${batch?date(batch.last_ms)+' 北京':''}</small>`);
      el('tv-foot-info').title=desc;
      const receipt=s=>({sent:'已送达',pending:'待发送',failed:'失败',no_channel:'未配置',disabled:'已关闭',unknown:'未知'}[s]||'未确认');
      el('caption').textContent=batch?`触发窗口 ${date(batch.first_ms)} 至 ${date(batch.last_ms)} 北京 · 触发时 ${batch.trigger_n} 币，合计 ${batch.n} 币。`:'选择一条全市场报警。';
      el('record-note').textContent=batch?`${batch.ack_ms?'已确认 '+date(batch.ack_ms):'未确认'} · Telegram ${receipt(batch.telegram)} · Bark ${receipt(batch.bark)}`:'';
    }else replace('tv-foot-info',`<b>${esc(trackLabel(state.track))}</b><small>${equityLabel} ${track?num(stats.equity)+'U':'—'} <em class="${tone(stats.pnl)}">${track?signed(stats.pnl):''}</em>${cloud&&finite(track?.slot_count)?` · ${num(track.open?.length||0,0)}/${num(track.slot_count,0)}`:''}</small>`);
    const mobileContext=publicTouches?eventLabels[touchSource()]:trackLabel(state.track)+' · 模拟';
    const miniPeriod=MOBILE_PERIOD_LABELS[state.period]||state.period;
    replace('mini-info',`${chartSymbol?icons.avatar(base(chartSymbol),'rp-avatar rp-avatar-xs'):''}<b>${esc(chartSymbol?`${base(chartSymbol)}USDT`:'选择币种')}</b><span class="rp-mini-sep">·</span><em>${esc(mobileContext)}</em>${publicTouches?`<span class="rp-mini-sep">·</span><small>${esc(miniPeriod)}</small>`:track?`<span class="rp-mini-sep">·</span><small class="${tone(stats.pnl)}">净值 ${num(stats.equity)}U</small>`:''}`);
    if(!alarmInfo)el('tv-foot-info')?.setAttribute('title',`${trackLabel(state.track)} · 策略模拟 · ${equityLabel} ${num(stats.equity)} USDT · ${signed(stats.pnl)}${cloud&&finite(track?.slot_count)?` · 仓位 ${num(track.open?.length||0,0)}/${num(track.slot_count,0)}`:''}`);
    const footLink=el('tv-foot-link');if(footLink)footLink.href=chartSymbol?list.tradingViewURL(chartSymbol,platform,state.period):'#monday-fib';
    replace('metrics',cell('已实现交易盈亏',`${signed(stats.pnl)} USDT`,tone(stats.pnl))+cell('累计已平仓',`${num(stats.count,0)} 笔`)+cell('已平仓胜率',finite(stats.winRate)?`${num(stats.winRate,1)}%`:'—')+cell('平均单笔净收益',bp(stats.mean),tone(stats.mean))+cell('初始资金',`${num(stats.start)} USDT`)+(allin?capitalHTML(track):''));
    replace('rules',rulesHTML(data,state.track));
    syncMobileNav();
    // Closed drawers retain their DOM but do no record formatting or image work.
    const needTrendRow=publicTouches&&touchSource()==='trendline'&&state.event_id&&(!chosenTouchRow||chosenTouchRow.loading);
    if(!recordsOpen&&!needTrendRow&&chosenTouchRow&&publicTouches&&touchSource()==='trendline')touchList.set(null);
    if(!recordsOpen&&!(alarmSelected()&&state.alarm_symbol)&&!needTrendRow)return;
    const source=touchSource();
    root.querySelector('.rp-record-scroll').hidden=publicTouches;
    replace('columns',state.tab==='events'?(breadth?'<span>触发时间</span><span>触达宽度</span><span>状态</span>':`<span>币种</span><span>参考价</span><span>${(cloud||tl4h)?'状态':'评分'}</span>`):state.tab==='closed'?'<span>币种</span><span>平仓价</span><span>盈亏</span>':'<span>币种</span><span>现价</span><span>浮盈%</span>');
    const signals=publicTouches&&source==='week'&&data?data.signals:null;
    if(signals!==scoreRows){scoreRows=signals;touchScores=signals&&new Map(signals.map(r=>[r.week+'|'+r.symbol+'|'+(r.side===1?'lower':'upper'),r.score]));}
    touchList.set({visible:publicTouches&&pageActive&&!document.hidden,events:state.tab==='events',source,
      week:source==='week'?(state.event_id?.split('|')[0]||chosenTouchRow?.week||''):'',
      month:source==='month'?(state.event_id?.split('|')[0]||chosenTouchRow?.month||''):'',
      alertId:state.alert_id||null,q:state.q,sort:state.sort,period:state.reclaim||'all',minScore:source==='week'&&state.min_score!=='all'?0.3:null,trendKind:source==='trendline'&&(state.trend_kind==='break'||state.trend_kind==='touch')?state.trend_kind:'all',chartPeriod:state.period,selected:source==='alarm'?state.alarm_symbol:['week','month','trendline'].includes(source)?state.event_id:source==='cloud'?(state.cloud||chosenTouch):chosenTouch,scores:touchScores});
    if(inSignals){
      if(source!=='alarm'){
        el('caption').textContent=eventLabels[source]+' · 北京时间';
        el('record-note').textContent=publicRecordNote(source);
      }
      history.select(null);
      renderSelectionDetail({data,items:[],track,selected,publicTouches:true,breadth,cloud,source});
      return;
    }
    const held=data?heldSignals(data):new Set();
    const pastContext=!document.hidden?historyContext(state,data,held):null;
    const archive=!!pastContext;
    history.select(pastContext);
    const past=history.getState();
    const items=archive?past.rows:data&&!(state.tab==='closed'&&pendingDetail)?rows(data,state,held):[];
    const visible=archive?items:items.slice(0,shown);
    for(const tab of ['open','closed','events']){
      let count='—';
      if(archive&&tab!=='open')count=tab===state.tab&&past.loaded?String(past.total):'';
      else if(data&&!(tab==='closed'&&pendingDetail)){
        count=String(tab===state.tab&&!archive?items.length:matchingRows(data,{...state,tab},held).length);
      }
      el('count-'+tab).textContent=count;
    }
    el('history-error').hidden=!archive||!past.error;
    el('history-error').textContent=past.error?`历史读取失败：${past.error}。${past.loaded?'已保留加载的记录。':''}`:'';
    root.querySelector('[data-rp-action="retry-history"]').hidden=!archive||!past.error;
    el('caption').textContent=archive?(past.busy?'正在读取历史…':past.loaded?`历史${state.tab==='events'?((breadth||cloud||tl4h)?'信号':'触价'):'已结束'} · ${SORTS[state.sort]} · 已显示 ${items.length} / ${past.total} 条`:'历史记录待读取'):!data?(error?'记录暂时不可用':'正在读取记录…'):`${state.tab==='open'?'当前持仓':(breadth||cloud||tl4h)?(state.tab==='events'?'近期信号':'近期已结束'):state.tab==='events'?'今日触价 · 含跨日持仓':'今日已结束'} · ${SORTS[state.sort]} · ${items.length} 条`;
    preferences?.read();
    const rowSignature=visible.length ? visible.map(row=>rowHTML(row,{...state,v3:data.v3,trade:String(selected?.id||state.trade),symbol:chartSymbol,breadthId:chosenBreadthId},data.now_ms,{favorite:preferences?.has(row.symbol),platform,carried:state.tab==='events'&&row.candle_ms<dayStart(data.now_ms)&&held.has(row.id)})).join('')
      : `<div class="rp-empty"><span aria-hidden="true">${data?'◌':'⋯'}</span><strong>${archive?(past.busy?'正在读取历史':past.error?'历史暂时无法读取':state.q?'没有匹配的历史记录':'暂无历史记录'):!data?(error?'暂时无法读取':'正在读取模拟盘'):missingTrack?'该策略暂不可用':state.tab==='closed'&&pendingDetail?'正在读取记录':state.q?'没有匹配的币种':state.tab==='open'?'当前没有持仓':state.tab==='closed'?'当前没有已结束记录':(breadth||cloud||tl4h)?'还没有信号':'还没有触价记录'}</strong><p>${data?(state.q?'换一个币种或清空搜索。':state.scope==='shadow'&&state.tab!=='events'?'未计入资金的模拟交易会出现在这里。':'后台产生新记录后会自动更新。'):'请稍候，数据会自动重试同步。'}</p></div>`;
    if(rowSignature!==signature){
      const container=el('rows');
      const focused=document.activeElement,focusedRow=focused?.closest?.('[data-rp-record]')?.dataset.rpRecord,focusKind=focused?.dataset?.rpFocus;
      const scroll=container.parentElement,top=scroll.scrollTop;
      container.innerHTML=rowSignature;
      if(focusedRow&&focusKind)Array.from(container.querySelectorAll('[data-rp-record]')).find(node=>node.dataset.rpRecord===focusedRow)?.querySelector(`[data-rp-focus="${focusKind}"]`)?.focus({preventScroll:true});
      scroll.scrollTop=top;
      signature=rowSignature;
    }
    root.querySelector('[data-rp-action="more"]').hidden=archive?!past.has_more:items.length<=shown;
    root.querySelector('[data-rp-action="more"]').disabled=archive&&past.busy;
    replace('pending',archive?'':pendingHTML(track,state,data?.now_ms,data?.v3add20));
    el('record-note').textContent=cloud ? 'OKX · 12H EMA20/EMA50 逆向 · 独立策略 · 最多 9 仓 × 1.5 倍杠杆 · 净值含持仓浮盈，已扣除 Taker 0.05% / Maker 0.02% 手续费。' : tl4h ? (state.track==='live-tl4h-combo' ? 'OKX · 4H 主下降压力线（L3 1H云带多 + S1 4H假突破空）· 24h量≥500万U · 等风险 1.5%/笔 · 最多 6 槽 · 3倍杠杆 · Maker 0.02% / Taker 0.05% · 仅模拟' : state.track==='live-tl4h-b3' ? 'OKX · 4H 主下降压力线三步共振（急跌报警72h + BTC 4H绿云 + 1H突破）· 排除稳定币 · 等风险 1.2%/笔 · 24h限开2笔 · 最多 6 槽 · Taker 0.05% · 仅模拟' : 'OKX · 4H 主下降压力线（纯 L3 1H云带多对照底座）· 24h量≥500万U · 等风险 1.5%/笔 · 最多 6 槽 · 3倍杠杆 · Maker 0.02% / Taker 0.05% · 仅模拟') : breadth ? (state.tab==='events' ? '同一根5分钟K 31–62 个 OKX 币首次碰周一下轨、之后30分钟无新币才开仓；31–62 是币安 50–99 的近似换算。' : '同一根5分钟K 31–62 个币首次碰周一下轨，之后30分钟无新币 → 买入 SOL，6天后按开盘价平仓；BTC/ETH 只作对照 · OKX 计数为近似换算') : state.tab==='events' ? '共用触价记录 · 评分结果为 v2 门槛；评分 > 0.5 高亮，非胜率。各策略是否入场请看其持仓与已结束记录。' : state.tab==='open' ? '参考浮动收益未扣费；策略净值包含已减仓盈亏，不包含余仓浮盈。' : '净收益已扣手续费；滑点情景仅供对照，不重复扣入策略净值。';
    renderSelectionDetail({data,items,track,selected,publicTouches:false,breadth,cloud,source});
  }
  // Owner 2026-11-06: the SPIKE menu's 1.618 entry always lands on the BTC 15m range wallpaper,
  // also when this page is showing the embedded signal layout or a pinned trade.
  document.addEventListener('click',event=>{if(!pageActive||!event.target.closest?.('a[data-terminal-route="reclaim"]'))return;setCloudLayout(false);pinned=null;chart?.resetFocus?.();});
  document.addEventListener('visibilitychange',()=>{backtest?.setActive(pageActive&&!document.hidden);if(document.hidden){clearTimeout(touchDetailTimer);touchDetailTimer=null;history.select(null);touchList?.set(null);}else if(pageActive){render(feed.getState());if(['week','month'].includes(state.source)&&state.event_id)requestTouchEvent(state.source,state.event_id,chosenTouchRow,true);}feed.setActive(pageActive && !document.hidden);chart?.setActive(pageActive && !cloudLayout && !document.hidden);watch?.setActive(pageActive && !document.hidden);analytics?.setActive(pageActive && !document.hidden);syncMobileCountdownTimer();});
  window.addEventListener('resize',()=>{if(pageActive&&mounted)syncMobileCountdownTimer();});
  window.SpikeReclaimPaper={
    setActive(value){
      pageActive=value;
      root.hidden=!value;
      if(value){
        mount();
        const alarmHost=el('alarm-settings');
        if(!alarmHost.querySelector('#spike-alarm-settings')){
          window.SpikeAlarm?.attachHost?.(alarmHost,{onState:syncAlarmBadge});
        }
        if(state.ledger&&!recordsOpen)setRecords(true,false,{persist:false});
        else setSidebarView(sidebarView);
      }else{
        clearTimeout(touchDetailTimer);touchDetailTimer=null;
        window.SpikeAlarm?.detachHost?.();
      }
      book?.setActive(value);backtest?.setActive(value);
      if(!value){
        touchList?.set(null);
        if(cloudLayout)window.SpikeCloudSignals?.closeEmbedded();
        closeAllMobileSheets();
        history.select(null);focus?.reset();setIndicators(false);sheet?.reset();closer?.hide();
      }
      syncBodyLedger();
      syncMobileCountdownTimer();
      const visible=value&&!document.hidden;
      chart?.setActive(visible&&!cloudLayout);
      if(value){
        render(feed.getState());
        if(visible&&['week','month'].includes(state.source)&&state.event_id)requestTouchEvent(state.source,state.event_id,chosenTouchRow,true);
      }
      feed.setActive(visible);watch?.setActive(visible);analytics?.setActive(visible);
    },
    refresh:()=>{if(recordsOpen)touchList?.refresh();watch?.refresh();analytics?.refresh();return feed.refresh();},route:()=>({...state}),
    restore(params={}){leaveBacktest(false);const previous=state,next=route(params);
      if(keepLedgerOpen&&!next.ledger&&params.ledger!=='0'){
        next.ledger='1';
        if(!params.tab)next.tab=state.tab;
        if(!params.source&&next.tab==='events'&&state.source)next.source=state.source;
      }
      const routeKey=value=>JSON.stringify([value.track,value.tab,value.source,value.event_id,value.cloud,value.trade,value.symbol,value.sort,value.scope,value.q,value.period,value.reclaim,value.trend_kind,value.history]);
      if(routeKey(next)!==routeKey(previous))shown=50;
      if(next.track!==previous.track||next.trade!==previous.trade||next.symbol!==previous.symbol)pinned=null;
      state=next;
      const nextView=sidebarViewForRoute(params,next);
      if(PUBLIC_SOURCES.includes(next.source)){signalSource=next.source;if(next.source!=='alarm')lastNonAlarmSignalSource=next.source;}
      if(nextView==='ledger'&&['events','open','closed'].includes(next.tab))ledgerTab=next.tab;
      if(nextView==='signals'||nextView==='ledger')primaryView=nextView;
      sidebarView=nextView;
      if(previous.source==='alarm'&&next.source!=='alarm')clearAlarmSelection();
      if(alarmSelected()){
        if(previous.alert_id!==next.alert_id||previous.source!==next.source)clearAlarmSelection();
        alarmMember=resolveAlarmMember();
      }
      chosenTouch=state.source==='cloud'?String(state.cloud||''):'';
      if(['week','month'].includes(state.source)&&state.event_id)requestTouchEvent(state.source,state.event_id,chosenTouchRow?.event_id===state.event_id?chosenTouchRow:null);
      else if((touchDetailKey||chosenTouchRow)&&!(state.source==='trendline'&&chosenTouchRow?.event_id===state.event_id&&chosenTouchRow?.symbol===state.symbol))clearTouchSelection(false);
      if(mounted&&recordsOpen!==!!state.ledger)setRecords(!!state.ledger,false,{persist:false});
      if(mounted&&pageActive)setSidebarView(sidebarView);else render(feed.getState());}
  };
})();
