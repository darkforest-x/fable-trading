/* Read-only wallpaper chart. Keeps bounded live snapshots and demand-only history.
 * Monday anchors come from the monitor; candles must match its symbol, NY week,
 * and closed-bar boundary. A separate display-only feed supplies the live tip.
 * No trading, alert writes, or synthetic candles.
 */
(() => {
  'use strict';
  const finite=Number.isFinite,PERIODS={'1m':60000,'2m':120000,'3m':180000,'5m':300000,'15m':900000,'30m':1800000,'1H':3600000,'4H':14400000,'12H':43200000,'1D':86400000};
  const MONTH_COLORS={upper:'#b86542',lower:'#367e88'};
  const weekOf=ms=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(ms));
  function levels(row,anchors){
    const h=row.high,l=row.low,r=h-l;
    if(!finite(h)||!finite(l)||r<=0)return [];
    return [
      {label:'上 1.618',price:row.upper,kind:'fib',color:'#c93248',lineWidth:2,lineStyle:0},
      {label:'周一高',price:h,kind:'range',color:'#528cc1',lineStyle:0},
      {label:'上 0.705',price:l+.705*r,kind:'fib',color:'#408ddd',axisLabelVisible:false},
      {label:'上 0.618',price:l+.618*r,kind:'fib',color:'#408ddd',axisLabelVisible:false},
      {label:'中点 0.5',price:l+.5*r,kind:'range',color:'#718096',lineStyle:2},
      {label:'下 0.618',price:h-.618*r,kind:'fib',color:'#8a6cbd',axisLabelVisible:false},
      {label:'下 0.705',price:h-.705*r,kind:'fib',color:'#8a6cbd',axisLabelVisible:false},
      {label:'周一低',price:l,kind:'range',color:'#528cc1',lineStyle:0},
      {label:'下 1.618',price:row.lower,kind:'fib',color:'#087f69',lineWidth:2,lineStyle:0},
    ].filter(x=>finite(x.price)).map(level=>({...level,
      // Inline names and prices stay on the ray; the axis keeps room for OHLC.
      inlinePriceVisible:true,inlineNameVisible:true,axisLabelVisible:false,
      ...(anchors?{start_ms:['上 1.618','周一高'].includes(level.label)?anchors.high_ms:['周一低','下 1.618'].includes(level.label)?anchors.low_ms:Math.max(anchors.high_ms,anchors.low_ms)}:{}),
    }));
  }
  function prepare(context,row,week,period='15m',anchors){
    if(!PERIODS[period]||context.bar!==period||(['12H','1D'].includes(period)&&context.native_bar!==period+'utc'))throw Error('K 线周期不匹配');
    if(context.symbol!==row.symbol||context.timezone!=='America/New_York')throw Error('图表币种或时区不匹配');
    if(!context.candles?.length)return {...context,levels:levels(row)};
    const start=context.monday?.start_ms;
    if(!finite(start)||weekOf(start)!==week)throw Error('周一区间正在切换，请稍后重试');
    const boundary=context.last_close_ms;
    if(!finite(boundary))throw Error('K 线收盘边界缺失');
    let previous=-Infinity;
    const candles=context.candles;
    for(const b of candles){
      if(![b.time,b.open,b.high,b.low,b.close].every(finite)||b.time<=previous||b.time+PERIODS[period]>boundary||b.time%PERIODS[period]!==0||b.high<Math.max(b.open,b.close,b.low)||b.low>Math.min(b.open,b.close))throw Error('K 线数据不完整，请稍后重试');
      previous=b.time;
    }
    const prior=anchors?.display_previous===true;
    if(anchors&&(anchors.symbol!==row.symbol||anchors.state!=='ready'||(prior
      ? anchors.current_week!==week||anchors.expires_ms!==start||anchors.end_ms>start
      : anchors.week!==week)||![anchors.high_ms,anchors.low_ms].every(t=>finite(t)&&t>=anchors.start_ms&&t<anchors.end_ms)))throw Error('周一区间锚点不匹配');
    const range=anchors||row;
    return {...context,candles,levels:levels(range,anchors),level_window:{start_ms:anchors?.start_ms??start,end_ms:anchors?.expires_ms??context.monday.expires_ms},monday:{...context.monday,high:range.high,low:range.low,complete:!prior&&range.state!=='developing'}};
  }
  function withWeeks(value,anchors,week){
    const ranges=new Map((value.weekly_ranges||[]).filter(w=>w.symbol===value.symbol&&w.state==='ready').map(w=>[w.week,w]));
    if(anchors)ranges.set(anchors.week,anchors);
    if(!ranges.size)return {...value,levels:[]};
    // Stitch edc75895cf3640c090680fdeb1e1fd18: old weeks keep their lines only.
    // Label the API-selected display range, including Monday's prior-week fallback.
    const values=[...ranges.values()],labelWeek=anchors?.week||week;
    return {...value,levels:values.flatMap(w=>levels(w,w).map(l=>({...l,start_ms:finite(l.start_ms)?l.start_ms:w.end_ms,end_ms:w.expires_ms,historical:w.week!==week,week:w.week,
      inlinePriceVisible:w.week===labelWeek,inlineNameVisible:w.week===labelWeek}))),
      level_window:{start_ms:Math.min(...values.map(w=>w.start_ms)),end_ms:Math.max(...values.map(w=>w.expires_ms))}};
  }
  function validateMonthlyRanges(data,symbol){
    if(!data||data.symbol!==symbol||!Array.isArray(data.ranges))throw Error('月首周锚点与所选合约不匹配');
    let previous=-Infinity;
    for(const range of data.ranges){
      if(!range||typeof range.month!=='string'||!/^\d{4}-(0[1-9]|1[0-2])$/.test(range.month)||
          ![range.start_ms,range.ready_ms,range.expires_ms,range.high,range.low,range.upper,range.lower].every(finite)||
          !(range.start_ms<range.ready_ms&&range.ready_ms<range.expires_ms)||range.start_ms<previous||
          range.high<=range.low||range.upper<=range.high||range.lower>=range.low||range.lower<=0||range.upper<=0)
        throw Error('月首周锚点数据不完整或顺序错误');
      previous=range.start_ms;
    }
    return data.ranges;
  }
  function monthlyLines(ranges,fromMs=-Infinity,toMs=Infinity){
    const visible=(Array.isArray(ranges)?ranges:[]).filter(r=>finite(r?.ready_ms)&&finite(r?.expires_ms)&&r.ready_ms<toMs&&r.expires_ms>fromMs);
    const focus=visible.at(-1);
    return visible.flatMap(range=>[
      {label:'月首周高',price:range.high,kind:'range',color:'#738294',lineWidth:1,lineStyle:0,start_ms:range.ready_ms,end_ms:range.expires_ms,inlinePriceVisible:range===focus,inlineNameVisible:range===focus,axisLabelVisible:false,startMarkerVisible:false,monthly:true,historical:range!==focus,month:range.month},
      {label:'月首周上 1.618',price:range.upper,kind:'fib',color:MONTH_COLORS.upper,lineWidth:1,lineStyle:0,start_ms:range.ready_ms,end_ms:range.expires_ms,inlinePriceVisible:range===focus,inlineNameVisible:range===focus,axisLabelVisible:false,startMarkerVisible:false,monthly:true,historical:range!==focus,month:range.month},
      {label:'月首周下 1.618',price:range.lower,kind:'fib',color:MONTH_COLORS.lower,lineWidth:1,lineStyle:0,start_ms:range.ready_ms,end_ms:range.expires_ms,inlinePriceVisible:range===focus,inlineNameVisible:range===focus,axisLabelVisible:false,startMarkerVisible:false,monthly:true,historical:range!==focus,month:range.month},
      {label:'月首周低',price:range.low,kind:'range',color:'#738294',lineWidth:1,lineStyle:0,start_ms:range.ready_ms,end_ms:range.expires_ms,inlinePriceVisible:range===focus,inlineNameVisible:range===focus,axisLabelVisible:false,startMarkerVisible:false,monthly:true,historical:range!==focus,month:range.month},
    ].filter(level=>finite(level.price)&&level.price>0));
  }
  function withMonthlyLevels(value,ranges){
    const step=PERIODS[value.bar]||PERIODS['15m'],first=value.candles?.[0]?.time,last=value.candles?.at(-1)?.time;
    const fromMs=finite(first)?first:-Infinity,toMs=finite(last)?last+step:Infinity;
    const monthly=monthlyLines(ranges,fromMs,toMs),levels=[...(value.levels||[]),...monthly];
    const windows=levels.filter(l=>finite(l.start_ms)&&finite(l.end_ms));
    return {...value,levels,...(windows.length?{level_window:{start_ms:Math.min(...windows.map(l=>l.start_ms)),end_ms:Math.max(...windows.map(l=>l.end_ms))}}:{})};
  }
  function validateMonthlyEvent(data,{symbol,eventId,period}){
    const step=PERIODS[period];
    if(!data||data.event_id!==eventId||data.symbol!==symbol||data.bar!==period||!step||!/^\d{4}-(0[1-9]|1[0-2])$/.test(data.month||'')||
        !['upper','lower'].includes(data.side)||!finite(data.level)||!finite(data.observation_start_ms)||!data.anchor||!Array.isArray(data.candles))
      throw Error('历史触价 K 线与所选事件不匹配');
    const a=data.anchor;
    if(![a.start_ms,a.ready_ms,a.expires_ms,a.high,a.low,a.upper,a.lower].every(finite)||!(a.start_ms<a.ready_ms&&a.ready_ms<a.expires_ms)||a.high<=a.low||a.upper<=a.high||a.lower>=a.low||a.lower<=0||a.upper<=0)
      throw Error('月首周锚点数据不完整');
    let previous=-Infinity;
    for(const candle of data.candles){
      if(!candle||![candle.time,candle.open,candle.high,candle.low,candle.close].every(finite)||!Number.isInteger(candle.time)||
          candle.time<=previous||candle.time%step!==0||candle.high<Math.max(candle.open,candle.close,candle.low)||candle.low>Math.min(candle.open,candle.close))
        throw Error('历史 K 线数据不完整或顺序错误');
      previous=candle.time;
    }
    if(data.marker_ms!=null&&(!finite(data.marker_ms)||!data.candles.some(candle=>candle.time===data.marker_ms)))throw Error('触价标记与原始 K 线不匹配');
    if(data.observation_start_ms!=null&&!finite(data.observation_start_ms))throw Error('触价观测时间无效');
    if(data.forming_time_ms!=null&&!finite(data.forming_time_ms))throw Error('当前 K 线边界无效');
    if(!Array.isArray(data.weekly_ranges))throw Error('缺少触价对应的周一锚点');
    return data;
  }
  function monthlyEventFrame(data,{symbol,eventId,period,includeMonthly=true}){
    validateMonthlyEvent(data,{symbol,eventId,period});
    const markerMs=data.marker_ms??data.observation_start_ms;
    const eventWeek=data.weekly_ranges.filter(w=>w?.symbol===symbol&&w.state==='ready'&&finite(w.start_ms)&&finite(w.expires_ms)&&
      [w.high,w.low,w.upper,w.lower,w.high_ms,w.low_ms].every(finite)&&w.start_ms<=markerMs&&markerMs<w.expires_ms);
    const weekly=eventWeek.length?eventWeek.at(-1):null;
    const bars=data.candles,first=bars[0]?.time,last=bars.at(-1)?.time;
    const fromMs=finite(first)?first:-Infinity,toMs=finite(last)?last+PERIODS[period]:Infinity;
    const monthly=monthlyLines([{month:data.month,...data.anchor}],fromMs,toMs);
    const weeklyLines=weekly?levels(weekly,weekly).map(level=>({...level,start_ms:finite(level.start_ms)?level.start_ms:weekly.end_ms,end_ms:weekly.expires_ms,week:weekly.week,historical:false})):[];
    const allLevels=[...weeklyLines,...(includeMonthly?monthly:[])];
    const windows=allLevels.filter(l=>finite(l.start_ms)&&finite(l.end_ms));
    return {...data,source:'OKX',timezone:'America/New_York',levels:allLevels,
      ...(windows.length?{level_window:{start_ms:Math.min(...windows.map(l=>l.start_ms)),end_ms:Math.max(...windows.map(l=>l.end_ms))}}:{}),
      ...(weekly?{monday:{start_ms:weekly.start_ms,end_ms:weekly.end_ms,complete:true}}:{}),
      monthlyEvent:{event_id:eventId,marker_ms:data.marker_ms,weekly_anchor:weekly||null}};
  }
  function validateWeeklyTouchEvent(data,{symbol,eventId,period,candleMs}){
    const step=PERIODS[period],parts=String(eventId||'').split('|'),week=parts[0],side=parts[2];
    if(!step||parts.length!==3||!/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(week)||parts[1]!==symbol||!['upper','lower'].includes(side)||
        !finite(candleMs)||!data||data.schema!==1||data.symbol!==symbol||data.source!=='OKX'||data.bar!==period||data.entry_ms!==candleMs||
        data.exit_ms!==candleMs||data.paperHistory!==true||!Array.isArray(data.candles)||!data.candles.length||!Array.isArray(data.weekly_ranges))
      throw Error('周触价历史 K 线与所选事件不匹配');
    const markerMs=Math.floor(candleMs/step)*step,anchor=data.weekly_ranges.find(row=>row?.week===week&&row?.symbol===symbol&&row.state==='ready');
    if(!anchor||![anchor.start_ms,anchor.end_ms,anchor.expires_ms,anchor.high_ms,anchor.low_ms,anchor.high,anchor.low,anchor.upper,anchor.lower].every(finite)||
        !(anchor.start_ms<anchor.end_ms&&anchor.end_ms<=anchor.expires_ms)||anchor.high<=anchor.low||anchor.upper<=anchor.high||anchor.lower>=anchor.low||
        anchor.lower<=0||anchor.upper<=0||markerMs<anchor.start_ms||markerMs>=anchor.expires_ms)
      throw Error('周触价对应的历史周一锚点暂不可用');
    let previous=-Infinity;
    for(const candle of data.candles){
      if(!candle||![candle.time,candle.open,candle.high,candle.low,candle.close].every(finite)||!Number.isInteger(candle.time)||
          candle.time<=previous||candle.time%step!==0||candle.high<Math.max(candle.open,candle.close,candle.low)||candle.low>Math.min(candle.open,candle.close))
        throw Error('周触价历史 K 线数据不完整或顺序错误');
      previous=candle.time;
    }
    if(!data.candles.some(candle=>candle.time===markerMs))throw Error('周触价所在 K 线暂不可用');
    return {...data,marker_ms:markerMs,side,week,weekly_ranges:[anchor]};
  }
  function weeklyTouchEventFrame(data,{symbol,eventId,period,candleMs}){
    const normalized=validateWeeklyTouchEvent(data,{symbol,eventId,period,candleMs});
    const anchor=normalized.weekly_ranges[0],lines=levels(anchor,anchor).map(level=>({...level,
      start_ms:finite(level.start_ms)?level.start_ms:anchor.end_ms,end_ms:anchor.expires_ms,
      week:anchor.week,historical:false,inlinePriceVisible:true,inlineNameVisible:true}));
    const windows=lines.filter(level=>finite(level.start_ms)&&finite(level.end_ms));
    return {...normalized,timezone:'America/New_York',levels:lines,
      ...(windows.length?{level_window:{start_ms:Math.min(...windows.map(level=>level.start_ms)),end_ms:Math.max(...windows.map(level=>level.end_ms))}}:{}),
      monday:{start_ms:anchor.start_ms,end_ms:anchor.end_ms,complete:true},
      touchEvent:{event_id:eventId,marker_ms:normalized.marker_ms,week:anchor.week,anchor}};
  }
  function validateAlarmEvent(event,{symbol,eventId,period},signature){
    const validId=value=>typeof value==='string'&&value.length>0&&value.length<=128||Number.isSafeInteger(value)&&value>0;
    const optionalTime=value=>value==null||Number.isSafeInteger(value)&&value>0&&value<=8640000000000000;
    const optionalPrice=value=>value==null||finite(value)&&value>0;
    const state=event?.touch_detail_state||'ready',shell=['loading','missing','error'].includes(state);
    const alertRows=[];
    if(event?.alerts!=null){
      if(!Array.isArray(event.alerts)||event.alerts.length>1000)throw Error('报警事件与所选合约不匹配');
      for(const alert of event.alerts){
        if(!alert||!validId(alert.id)||!['upper','lower'].includes(alert.side)||!optionalTime(alert.last_ms)||alert.last_ms==null)
          throw Error('报警事件与所选合约不匹配');
        alertRows.push([alert.id,alert.side,alert.last_ms]);
      }
    }
    if(!PERIODS[period]||!validId(eventId)||!event||String(event.event_id)!==String(eventId)||event.symbol!==symbol||
       !['ready','loading','missing','error'].includes(state)||!optionalTime(event.candle_ms)||!optionalTime(event.alert_ms)||!optionalTime(event.first_ms)||
       !optionalPrice(event.level)||event.alert_id!=null&&!validId(event.alert_id)||event.comparison!=null&&typeof event.comparison!=='boolean'||
       !shell&&!['upper','lower'].includes(event.side))
      throw Error('报警事件与所选合约不匹配');
    if(signature)Object.assign(signature,{event_id:eventId,symbol:event.symbol,side:event.side,level:event.level,alert_id:event.alert_id,
      candle_ms:event.candle_ms,alert_ms:event.alert_ms,first_ms:event.first_ms,comparison:event.comparison,touch_detail_state:state,alerts:alertRows});
    return {...event,event_id:eventId,touch_detail_state:state,alerts:Array.isArray(event.alerts)?event.alerts:[]};
  }
  function sameAlarmSignature(a,b){
    if(!a||!b||['event_id','symbol','side','level','alert_id','candle_ms','alert_ms','first_ms','comparison','touch_detail_state'].some(key=>a[key]!==b[key])||
       a.alerts.length!==b.alerts.length)return false;
    for(let i=0;i<a.alerts.length;i++)for(let j=0;j<3;j++)if(a.alerts[i][j]!==b.alerts[i][j])return false;
    return true;
  }
  function alarmEventFrame(data,{symbol,event,period}){
    const step=PERIODS[period],normalized=validateAlarmEvent(event,{symbol,eventId:event?.event_id,period});
    if(!data||data.symbol!==symbol||data.bar!==period||!step||data.source!=='OKX'||data.timezone!=='America/New_York'||
       !Array.isArray(data.candles)||data.weekly_ranges!=null&&!Array.isArray(data.weekly_ranges))throw Error('报警时段历史 K 线与所选事件不匹配');
    let previous=-Infinity;
    for(const candle of data.candles){
      if(!candle||![candle.time,candle.open,candle.high,candle.low,candle.close].every(finite)||!Number.isInteger(candle.time)||
         candle.time<=previous||candle.time%step||candle.high<Math.max(candle.open,candle.close,candle.low)||
         candle.low>Math.min(candle.open,candle.close))throw Error('报警时段历史 K 线不完整或顺序错误');
      previous=candle.time;
    }
    const stamp=normalized.candle_ms??normalized.alert_ms??normalized.first_ms;
    const eventWeek=finite(stamp)?weekOf(stamp):null;
    const ranges=(data.weekly_ranges||[]).filter(w=>w?.symbol===symbol&&w.state==='ready'&&finite(w.start_ms)&&finite(w.end_ms)&&
      finite(w.expires_ms)&&finite(w.high)&&finite(w.low)&&finite(w.upper)&&finite(w.lower)&&w.high>w.low&&w.start_ms<w.end_ms&&w.end_ms<w.expires_ms);
    const anchor=eventWeek?ranges.find(w=>w.week===eventWeek&&w.start_ms<=stamp&&stamp<w.expires_ms):null;
    const base={...data,source:'OKX',timezone:'America/New_York',...(anchor?{week:anchor.week,monday:{start_ms:anchor.start_ms,end_ms:anchor.end_ms,expires_ms:anchor.expires_ms}}:{})};
    const weekly=withWeeks(base,anchor?[anchor]:[],anchor?.week||eventWeek||'');
    return {...weekly,alarmEvent:normalized,levels:weekly.levels||[]};
  }
  function candleIndex(rows,stamp,step){
    if(!finite(stamp)||!finite(step)||step<=0)return -1;
    const open=Math.floor(stamp/step)*step;
    return rows.findIndex(candle=>candle.time===open/1000&&stamp>=open&&stamp<open+step);
  }
  function alarmWindow(data,{symbol,period,entryMs,exitMs}){
    const step=PERIODS[period],native=({'2m':'1m','12H':'12Hutc','1D':'1Dutc'}[period]||period);
    if(!step||!data||data.schema!==1||data.symbol!==symbol||data.source!=='OKX'||data.bar!==period||data.native_bar!==native||
       data.timezone!=='America/New_York'||data.entry_ms!==entryMs||data.exit_ms!==exitMs||data.paperHistory!==true||
       !Array.isArray(data.candles)||!data.candles.length||!Array.isArray(data.weekly_ranges))throw Error('报警时段 K 线与所选币种或周期不匹配');
    let previous=-Infinity;
    for(const candle of data.candles){
      if(!candle||![candle.time,candle.open,candle.high,candle.low,candle.close].every(finite)||!Number.isInteger(candle.time)||
         candle.time<=previous||candle.time%step||candle.high<Math.max(candle.open,candle.close,candle.low)||
         candle.low>Math.min(candle.open,candle.close))throw Error('报警时段 K 线不完整或顺序错误');
      previous=candle.time;
    }
    const entryOpen=Math.floor(entryMs/step)*step,exitOpen=Math.floor(exitMs/step)*step;
    if(!data.candles.some(candle=>candle.time===entryOpen)||!data.candles.some(candle=>candle.time===exitOpen))throw Error('报警所在 K 线暂不可用');
    return data;
  }
  function alarmWindowTimes(event){
    const values=(event?.comparison?[event.alert_ms,event.candle_ms]:[event?.first_ms,event?.candle_ms,event?.alert_ms]).filter(finite);
    return values.length?{entryMs:Math.min(...values),exitMs:Math.max(...values)}:{entryMs:null,exitMs:null};
  }
  function cloudReplayFrame(value){
    const step=PERIODS['12H'],w=value.window,byTime=new Map(value.candles.map(b=>[b.time,b]));
    if(value.bar!=='12H'||!w||!finite(w.startMs)||!finite(w.endMs)||
        w.endMs<w.startMs||(w.endMs-w.startMs)/step+1!==w.expectedBars||
        w.expectedBars>5000||byTime.size!==w.availableBars||value.candles.length!==w.availableBars)
      throw Error('云带 12H 窗口与原始行情不符');
    const candles=[];
    for(let t=w.startMs;t<=w.endMs;t+=step) candles.push(byTime.get(t)||{time:t,gap:true});
    if(candles.filter(b=>!b.gap).length!==w.availableBars)throw Error('云带 K 线超出冻结窗口');
    return {...value,candles,backtestSource:'live-cloud-v17'};
  }
  // The display contains closed candles. Refresh at their next close, using
  // server time so a user's clock cannot postpone updates. Lagging tails retry.
  function refreshDelay(context,period){
    if(context.loading)return 1500;
    if(context.error||!context.candles?.length)return 10000;
    const step=PERIODS[period],now=context.now_ms;
    if(!finite(now))return 15000;
    const boundary=Math.floor(now/step)*step;
    if(context.last_close_ms<boundary)return 3000;
    return Math.max(1000,boundary+step-now+1500);
  }
  const PAPER_TRADE_FIELDS=['id','symbol','side','fill_ms','entry','target','taken','notional','stage','exit_ms','exit_price','pnl','net_bp',
    'be_from_ms','asof_ms','be_price','backstop','track','decision_ms'];
  function paperTradeSignature(trade){
    if(trade==null)return null;
    if(typeof trade!=='object')return [trade];
    return [...PAPER_TRADE_FIELDS.map(key=>trade[key]),Array.isArray(trade.exits)?trade.exits.map(exit=>[exit?.reason,exit?.exit_ms,exit?.price]):null];
  }
  function samePaperTradeSignature(a,b){
    if(a===b)return true;
    if(!a||!b||a.length!==b.length)return false;
    for(let i=0;i<a.length-1;i++)if(a[i]!==b[i])return false;
    const left=a.at(-1),right=b.at(-1);
    if(left===right)return true;
    if(!left||!right||left.length!==right.length)return false;
    for(let i=0;i<left.length;i++)for(let j=0;j<3;j++)if(left[i][j]!==right[i][j])return false;
    return true;
  }
  function paperTradesSignature(trades){return Array.isArray(trades)?trades.map(paperTradeSignature):[];}
  function samePaperTradesSignature(a,b){
    return a.length===b.length&&a.every((trade,index)=>samePaperTradeSignature(trade,b[index]));
  }
  function mondayRangeSignature(row,anchors){
    return [row?.high,row?.low,row?.upper,row?.lower,anchors?.high,anchors?.low,anchors?.upper,anchors?.lower,
      anchors?.symbol,anchors?.state,anchors?.week,anchors?.current_week,
      anchors?.start_ms,anchors?.end_ms,anchors?.expires_ms,anchors?.high_ms,anchors?.low_ms,anchors?.display_previous];
  }
  function sameScalarSignature(a,b){return a.length===b.length&&a.every((value,index)=>value===b[index]);}
  function trendEventPeriod(event){
    if(event?.kind==='touch'&&(event?.timeframe==='5m'||(finite(event?.confirmed_ms)&&finite(event?.candle_ms)&&event.confirmed_ms-event.candle_ms===PERIODS['5m'])))return '5m';
    return '1H';
  }
  function trendFrame(page,event,period){
    const step=PERIODS[period],stamp=event.confirmed_ms-1,marker=Math.floor(stamp/step)*step;
    const isTouch=event?.kind==='touch',eventPeriod=trendEventPeriod(event),refPrice=isTouch&&finite(event?.high)?event.high:event?.close;
    if(page.state!=='ready'||page.symbol!==event.symbol||page.bar!==period||page.source!=='OKX'||!step||
      !Array.isArray(page.candles)||![event.level,event.a_price,event.b_price,event.a_ms,event.b_ms,event.close,refPrice].every(finite)||
      (event.timeframe!=null&&event.timeframe!=='1H'&&!(isTouch&&event.timeframe==='5m'))||
      !(event.a_ms<event.b_ms&&event.b_ms<event.candle_ms&&event.a_price>event.b_price&&(isTouch?refPrice>=event.level:event.close>event.level))||
      event.confirmed_ms!==event.candle_ms+PERIODS[eventPeriod])
      throw Error(page.error||'突破记录与历史行情不匹配');
    const hit=page.candles.find(c=>c.time===marker);
    if(!hit)throw Error('此周期没有已收盘的突破时段 K 线，请切换 '+eventPeriod+' 或稍后重试。');
    if(period===eventPeriod&&Math.abs(hit.close-event.close)>1e-9*Math.max(event.close,1e-12))
      throw Error('历史收盘价与突破记录不一致');
    return {...page,levels:[],timezone:'America/New_York',trendEvent:event,marker_ms:marker};
  }
  function trendPoints(rows,event){
    // Anchor times and the projected level use chart candle OPEN time.
    const times=rows.map(row=>row.time).filter(t=>event.a_ms<=t*1000&&t*1000<=event.candle_ms);
    const slope=(event.b_price-event.a_price)/(event.b_ms-event.a_ms);
    return times.length?[...new Set([times[0],times.at(-1)])].map(time=>({time,value:event.b_price+slope*(time*1000-event.b_ms)})):[];
  }
  if(typeof module!=='undefined')module.exports={trendFrame,trendPoints,levels,prepare,withWeeks,validateMonthlyRanges,monthlyLines,withMonthlyLevels,validateMonthlyEvent,monthlyEventFrame,validateWeeklyTouchEvent,weeklyTouchEventFrame,validateAlarmEvent,alarmEventFrame,alarmWindow,alarmWindowTimes,candleIndex,PERIODS,refreshDelay};
  if(typeof document==='undefined')return;
  const shared=window.SpikePublicChartCache,cache=shared?.candles||new Map(),levelCache=shared?.levels||new Map(),monthLevelCache=new Map();
  const eventChartCache=new Map();
  function requestMonthlyRanges(symbol,signal){
    const cached=monthLevelCache.get(symbol);
    if(cached&&cached.due>Date.now())return Promise.resolve(cached.ranges);
    const url='/api/month-first-week-1618/levels?symbol='+encodeURIComponent(symbol);
    return fetch(url,{signal,cache:'no-store',credentials:'same-origin'}).then(async response=>{
      if(!response.ok)throw Error('月首周锚点暂不可用');
      const ranges=validateMonthlyRanges(await response.json(),symbol);
      monthLevelCache.set(symbol,{ranges,due:Date.now()+(ranges.length?300000:30000)});
      return ranges;
    }).catch(()=>cached?.ranges||[]);
  }
  function create({decorate,monthly=false,monthlyEnabled=false,inlineLevelLabels=true}={}){
  const view={decorate,bars:720,initialBars:80,range:true,fib:true,fitAll:false,showLevels:false,mondayBand:true,wallpaper:true,inlineLevelLabels};
  const monthlyEventsEnabled=!!monthly;
  let monthlyActive=!!monthlyEnabled;
  let target=null,controller=null,timer=null,version=0,paused=false,appearance=null;
  const replayCache=new Map();
  function pause(){paused=true;version++;clearTimeout(timer);controller?.abort();controller=null;target?.feed?.stop();target?.history?.pause();if(target)target.feed=null;}
  function stop(){pause();if(target){window.SpikeRangeChart?.unmount(target.mount);target.host.replaceChildren?.();}target=null;}
  function clearMonthlyEventMarkers(host){
    if(target?.host!==host||!target.monthEvent)return false;
    target.instance?.series?.setMarkers?.([]);
    target.eventPositioned=false;
    return true;
  }
  function clearAlarmRay(instance){
    if(!instance?.alarmEventRays)return;
    instance.alarmEventRays.items=[];instance.alarmEventRays.requestUpdate?.();
    instance.series?.detachPrimitive?.(instance.alarmEventRays);instance.alarmEventRays=null;
  }
  function clearTrendLine(instance){
    if(!instance?.trendLine)return;
    try{instance.trendLine.setData([]);}catch{}
  }
  function draw(context,error=''){
    if(!target)return;
    try{
      let value=target.trendEvent?trendFrame(context,target.trendEvent,target.period):target.alarmEvent?alarmEventFrame(context,{symbol:target.row.symbol,event:target.alarmEvent,period:target.period})
        :target.monthEvent?monthlyEventFrame(context,{symbol:target.row.symbol,eventId:target.monthEvent,period:target.period,includeMonthly:monthlyActive})
        :target.touchEvent?weeklyTouchEventFrame(context,{symbol:target.row.symbol,eventId:target.touchEvent.event_id,period:target.period,candleMs:target.touchEvent.candle_ms})
        :target.replay?context:prepare(context,target.row,target.week,target.period,target.levels);
      if(!target.trendEvent&&!target.alarmEvent&&!target.monthEvent&&!target.touchEvent)value=withWeeks(value,target.levels,target.week);
      if(monthlyActive&&!target.trendEvent&&!target.monthEvent&&!target.touchEvent&&!target.replay)value=withMonthlyLevels(value,target.monthRanges);
      if(!target.trendEvent&&!target.alarmEvent&&!target.monthEvent&&!target.touchEvent&&!target.replay)value=window.SpikeMondayCandleFeed?.mergeDisplay(value,target.live,target.period)||value;
      target.context=context;
      value.paperTrade=target.trade;value.paperTrades=target.trades;
      if(target.alarmEvent)value.alarmEvent=target.alarmEvent;
      if(context.display_cached)value.stale=true;
      if(!target.internal)value.levels=value.levels.filter(l=>l.monthly===true||['上 1.618','周一高','周一低','下 1.618'].includes(l.label));
      const appearanceModel=window.SpikeMondayChartAppearance,theme=document.documentElement?.dataset?.theme==='dark'?'dark':'light';
      if(appearance&&appearanceModel?.applyLevels){
        value={...value,levels:appearanceModel.applyLevels(value.levels,appearance,theme)};
      }
      const compactReplay=!!value.backtestTrade||!!(value.paperHistory&&target.trade),step=PERIODS[target.period];
      const displayWindow=value.paperHistory&&target.trade?{from:Math.floor(target.trade.fill_ms/step)*step-12*step,to:Math.floor(target.trade.exit_ms/step)*step+13*step}:null;
      if(compactReplay)value.levels=value.levels.map(l=>({...l,lineWidth:1,color:l.kind==='fib'?'#8196ac70':'#8196ac55',inlinePriceVisible:false}));
      const candleColor=appearance&&appearanceModel?.candleColorizer?appearanceModel.candleColorizer(appearance,window.SpikeCloudCandleColors):null;
      const trendTouch=target.trendEvent?.kind==='touch',trendTf=trendTouch?trendEventPeriod(target.trendEvent):'1H';
      const eventData=target.monthEvent||target.touchEvent||target.trendEvent?value:null,marker=eventData?.marker_ms!=null?[{time:eventData.marker_ms/1000,
        position:(eventData.side==='upper'||trendTouch)?'aboveBar':'belowBar',shape:(eventData.side==='upper'||trendTouch)?'arrowDown':'arrowUp',
        color:trendTouch?'#F59E0B':eventData.side==='upper'?MONTH_COLORS.upper:MONTH_COLORS.lower,text:inlineLevelLabels?(target.trendEvent?(trendTouch?trendTf+' 触达':'1H 上破'):target.monthEvent?'首周触价':'周触价'):''}]:[];
      const eventCandleColor=target.monthEvent?candle=>candle.first_week===true?'#30D158':'#8B9099':null;
      let positioned=!!target.eventPositioned;
      const alarmDecorate=target.alarmEvent?(instance,data)=>{
        decorate?.(instance,data);
        const event=target.alarmEvent,step=PERIODS[target.period],api=window.SpikeAlarm;
        let rows=[];
        if(!event.comparison&&Array.isArray(event.alerts))rows=event.alerts.map(a=>({...a,live:true}));
        const selectedSource=event.alert_id??event.event_id;
        let selected=rows.find(a=>String(a.id)===String(selectedSource))?.id;
        if(!event.comparison&&selected==null&&finite(event.alert_ms)){
          selected=event.alert_id??event.event_id;
          rows.push({id:selected,side:event.side,last_ms:event.alert_ms,live:true});
        }
        const items=!event.comparison&&api?.rayItems?api.rayItems(instance.rows,rows,step,selected):[];
        if(!instance.alarmEventRays&&items.length&&api?.AlertRays&&instance.series?.attachPrimitive){
          instance.alarmEventRays=new api.AlertRays(instance);instance.series.attachPrimitive(instance.alarmEventRays);
        }
        if(instance.alarmEventRays){instance.alarmEventRays.items=items;instance.alarmEventRays.requestUpdate?.();
          if(!items.length){instance.series?.detachPrimitive?.(instance.alarmEventRays);instance.alarmEventRays=null;}}
        const markers=[],alertIndex=candleIndex(instance.rows,event.alert_ms,step),touchIndex=event.comparison?-1:candleIndex(instance.rows,event.candle_ms,step);
        const sameBar=alertIndex>=0&&touchIndex===alertIndex;
        if(event.comparison){
          if(alertIndex>=0){const candle=instance.rows[alertIndex];markers.push({time:candle.time,position:event.side==='upper'?'aboveBar':'belowBar',
            shape:event.side==='upper'?'arrowDown':'arrowUp',color:event.side==='upper'?MONTH_COLORS.upper:MONTH_COLORS.lower,text:inlineLevelLabels?'报警对照':''});}
        }else{
          if(touchIndex>=0&&!sameBar){const candle=instance.rows[touchIndex];markers.push({time:candle.time,position:event.side==='upper'?'aboveBar':'belowBar',
            shape:event.side==='upper'?'arrowDown':'arrowUp',color:event.side==='upper'?MONTH_COLORS.upper:MONTH_COLORS.lower,
            text:inlineLevelLabels?(event.level==null?'触价':'1.618 触价'):''});}
          for(const item of items){
            const candle=instance.rows.find(r=>r.time===item.time);if(!candle)continue;
            markers.push({time:item.time,position:item.side==='upper'?'aboveBar':'belowBar',shape:item.side==='upper'?'arrowDown':'arrowUp',
              color:item.color||(item.side==='lower'?'#e11d48':'#e11d48'),text:inlineLevelLabels&&item.selected?(sameBar?'报警 / 触价':'报警'):''});
          }
          if(sameBar&&!items.some(item=>item.selected&&item.time===instance.rows[alertIndex]?.time)){
            const candle=instance.rows[touchIndex];markers.push({time:candle.time,position:event.side==='upper'?'aboveBar':'belowBar',
              shape:event.side==='upper'?'arrowDown':'arrowUp',color:event.side==='upper'?MONTH_COLORS.upper:MONTH_COLORS.lower,
              text:inlineLevelLabels?(event.level==null?'报警 / 触价':'1.618 报警 / 触价'):''});
          }
        }
        instance.series?.setMarkers?.(markers);
        const status=instance.panel?.querySelector('.cv-range-status');
        if(status){status.textContent=event.comparison?'已定位整体报警时点（报警对照）；此币不是触价成员。':
          markers.length?'已标记成员触价与可核实的报警收盘价。':'报警或触价时点暂不在已加载 K 线内。';
          status.classList.toggle('is-warning',!markers.length);}
        if(target.eventPositioned||!instance.chart||!instance.rows.length)return;
        const focus=[];
        for(const stamp of [event.candle_ms,event.alert_ms,event.first_ms]){
          const index=candleIndex(instance.rows,stamp,step);if(index>=0)focus.push(index);
        }
        if(!focus.length){
          const stamp=event.candle_ms??event.alert_ms??event.first_ms;
          if(finite(stamp)&&instance.rows[0]?.time*1000>Math.floor(stamp/step)*step){
            const scale=instance.chart.timeScale();scale.setVisibleLogicalRange({from:-2,to:Math.min(instance.rows.length,140)});
          }
          return;
        }
        const lastIdx=instance.rows.length-1,minFocus=Math.min(...focus),maxFocus=Math.max(...focus);
        const from=Math.max(0,minFocus-18),to=lastIdx-minFocus<=240?lastIdx:Math.min(lastIdx,maxFocus+36);
        instance.chart.priceScale('right').applyOptions({autoScale:true});instance.chart.timeScale().setVisibleLogicalRange({from,to});
        target.eventPositioned=true;
      }:null;
      const eventDecorate=eventData?(instance,data)=>{
        decorate?.(instance,data);
        clearAlarmRay(instance);
        if(!target.trendEvent)clearTrendLine(instance);
        if(instance.series?.setMarkers)instance.series.setMarkers(marker);
        if(target.trendEvent&&instance.chart){
          const ink=document.documentElement?.dataset?.theme==='dark'?'#92DCE5':'#2B2F36';
          instance.trendLine ||= instance.chart.addLineSeries({color:ink,lineWidth:2,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false,autoscaleInfoProvider:()=>null});
          instance.trendLine.applyOptions({color:ink});
          instance.trendLine.setData(trendPoints(instance.rows,target.trendEvent));
        }
        const status=instance.panel?.querySelector('.cv-range-status');
        if(status){const text=target.trendEvent?(target.trendEvent.kind==='touch'?`4H 下降压力线 · 箭头标记 ${trendTf} 触达压力线`:'4H 下降压力线 · 箭头标记 1H 收盘上破'):eventData.forming_time_ms!=null?`本根 ${target.period} K 线尚未收盘。`:marker.length?target.monthEvent?'已标记可核实的月首周触价 K 线。':'已标记所选周触价所在 K 线。':'触价 K 线暂不可核实，未添加标记。';status.textContent=text;status.classList.toggle('is-warning',!marker.length||eventData.forming_time_ms!=null);}
        if(positioned||!instance.chart||!instance.rows.length)return;
        const markerTime=(eventData.marker_ms??eventData.observation_start_ms)/1000;
        let index=instance.rows.findIndex(candle=>candle.time===markerTime);
        if(index<0)index=instance.rows.reduce((best,candle,i)=>Math.abs(candle.time-markerTime)<Math.abs(instance.rows[best]?.time-markerTime)?i:best,0);
        const lastIdx=instance.rows.length-1,span=Math.min(90,Math.max(36,instance.rows.length));
        const from=lastIdx-index<=180?Math.max(0,Math.min(index-24,lastIdx-60)):Math.max(0,index-span/2);
        const to=lastIdx-index<=180?lastIdx:Math.min(lastIdx,index+span/2);
        instance.chart.timeScale().setVisibleLogicalRange({from,to});
        target.eventPositioned=true;positioned=true;
      }:null;
      if(!target.alarmEvent)clearAlarmRay(target.instance);
      if(!target.trendEvent)clearTrendLine(target.instance);
      target.instance=window.SpikeRangeChart.mount(target.mount,value,{...view,...(eventCandleColor?{candleColor:eventCandleColor}:candleColor?{candleColor}:{}),compactReplay,displayWindow,scaleReferenceLevels:false,bars:target.monthEvent||target.touchEvent||target.alarmEvent||target.replay||window.SpikeChartHistory?.full(target.row.symbol)?Infinity:720,ma:target.ma,mondayBand:target.period!=='1D',...((target.monthEvent||target.touchEvent||target.trendEvent)?{decorate:eventDecorate,onVisibleRange:undefined}:target.alarmEvent?{decorate:alarmDecorate,onVisibleRange:instance=>target?.history?.observe(instance)}:{onVisibleRange:instance=>target?.history?.observe(instance)})},error);
      const status=error||target.levelError||(context.error?'K 线更新失败：'+context.error:context.loading?'正在同步此合约 K 线…':!value.candles?.length?'暂无此周期 K 线，请稍后重试':target.monthEvent&&value.monthlyEvent&&!value.monthlyEvent.weekly_anchor?'对应周一锚点暂不可用':target.live?.error||'');
      message(status,{busy:!error&&!target.levelError&&!context.error&&!!context.loading});
    }catch(e){message(e.message);window.SpikeRangeChart.unmount(target.mount);}
  }
  function message(value,{busy=false}={}){
    if(!target)return;target.state.textContent=value;target.caption.hidden=!value;
    target.caption.setAttribute?.('aria-busy',String(!!busy));
    const retry=target.host.querySelector('[data-mf-chart-retry]');if(retry)retry.hidden=!!busy;
  }
  function startFeed(){
    if(!target||target.trendEvent||target.replay||target.monthEvent||target.touchEvent||target.alarmEvent||target.feed||document.hidden||paused||!window.SpikeMondayCandleFeed)return;
    const current=target;current.live=null;
    current.feed=window.SpikeMondayCandleFeed.create({symbol:current.row.symbol,period:current.period,
      onChange:value=>{if(target!==current||paused)return;current.live=value;if(current.context)draw(current.context);},
      onReconnect:()=>{if(target===current&&!paused)refresh();}});
    // A cached high-timeframe snapshot can be hours old. Never reset the live
    // clock to that historical receipt; fresh REST responses synchronize it.
    current.feed.start();
  }
  async function refresh(){
    if(target?.trendEvent)return refreshTrendEvent();
    if(target?.replay)return refreshReplay();
    if(target?.monthEvent)return refreshMonthlyEvent();
    if(target?.touchEvent)return refreshTouchEvent();
    if(target?.alarmEvent)return refreshAlarmEvent();
    if(!target||controller||document.hidden)return;
    clearTimeout(timer);const current=target,token=version,c=new AbortController();controller=c;
    const timeout=setTimeout(()=>c.abort(),15000);let delay=15000;
    if(!current.context?.candles?.length&&!current.context?.error)message('正在加载区间 K 线…',{busy:true});
    const anchorRequest=current.levels&&!current.levels.display_previous?null:fetch('/api/monday-fib/levels?symbol='+encodeURIComponent(current.row.symbol),{signal:c.signal,cache:'no-store'}).then(async r=>{
      if(!r.ok)throw Error('周一锚点读取失败');const a=await r.json();
      if(a.symbol!==current.row.symbol||(a.current_week||a.week)!==current.week)throw Error('周一锚点待同步');
      if(a.state==='developing')return a;
      if(a.state!=='ready'||![a.high_ms,a.low_ms].every(t=>finite(t)&&t>=a.start_ms&&t<a.end_ms)||!['high','low','upper','lower'].every(k=>finite(a[k])))throw Error('周一锚点待同步');
      return a;
    }).catch(()=>null);
    const monthRequest=monthlyActive?requestMonthlyRanges(current.row.symbol,c.signal):Promise.resolve(null);
    try{
      const warming=window.SpikeStartup?.take(current.row.symbol+'|'+current.period,c.signal),warm=warming?await warming:null;
      let value=warm?.value;
      if(!warm){const r=await fetch('/api/monday-fib/candles?symbol='+encodeURIComponent(current.row.symbol)+'&period='+encodeURIComponent(current.period)+'&wait_ms=8000',{cache:'no-store',credentials:'same-origin',signal:c.signal});value=await r.json();if(!r.ok)throw Error(typeof value.detail==='string'?value.detail:'图表读取失败');}
      if(token!==version||target!==current)return;
      prepare(value,current.row,current.week,current.period,current.levels);
      current.feed?.setClock(value.now_ms+(warm?Date.now()-warm.receivedAt:0));
      delay=Math.max(0,refreshDelay(value,current.period)-(warm?Date.now()-warm.receivedAt:0));
      if(current.levels?.display_previous)delay=Math.min(delay,60000);
      if(!value.candles?.length&&current.context?.candles?.length)value={...current.context,display_cached:true,loading:false,error:value.error||null};
      value=current.history?.merge(value)||value;
      cache.delete(current.key);cache.set(current.key,{value,due:Date.now()+delay});while(cache.size>12)cache.delete(cache.keys().next().value);
      if(!value.display_cached)shared?.saveCandles({...value,candles:value.candles.slice(-720)});
      draw(value);
      const [anchors,monthlyRanges]=await Promise.all([anchorRequest,monthRequest]);
      if(token!==version||target!==current)return;
      let changed=false;
      if(monthlyActive){
        if(monthlyRanges!==null){
          const prevLen=Array.isArray(current.monthRanges)?current.monthRanges.length:0;
          if(monthlyRanges.length||prevLen){current.monthRanges=monthlyRanges;changed=true;}
        }
        else loadMonthly(current); // The user switched sources while the weekly candles were loading.
      }
      if(anchorRequest){
        current.levels=anchors?.state==='ready'?anchors:current.levels;current.levelError=anchors?'':'周一锚点暂不可用，稍后重试';
        if(anchors?.state==='ready'){shared?.saveLevels(anchors);levelCache.set(current.row.symbol+'|'+current.week,anchors);while(levelCache.size>32)levelCache.delete(levelCache.keys().next().value);}else delay=10000;
        changed=true;
      }
      if(changed){
        value=current.history?.merge(value)||value;
        cache.set(current.key,{value,due:Date.now()+delay});
        draw(value);
      }
    }catch(e){if(token===version&&target===current){message((e.name==='AbortError'?'图表读取超时':e.message)+' · 可重新加载');delay=10000;}}
    finally{clearTimeout(timeout);if(controller===c)controller=null;if(token===version&&target===current&&!document.hidden)timer=setTimeout(refresh,delay);}
  }
  async function refreshMonthlyEvent(){
    if(!target?.monthEvent||controller||document.hidden||paused)return;
    const current=target,token=version,c=new AbortController();controller=c;
    const timeout=setTimeout(()=>c.abort(),30000),query=new URLSearchParams({event_id:current.monthEvent,period:current.period});
    message('正在读取月首周触价时段 K 线…',{busy:true});
    try{
      const response=await fetch('/api/month-first-week-1618/chart?'+query,{signal:c.signal,cache:'no-store',credentials:'same-origin'});
      const data=await response.json();
      if(!response.ok)throw Error(data.detail||'历史触价 K 线暂不可用');
      validateMonthlyEvent(data,{symbol:current.row.symbol,eventId:current.monthEvent,period:current.period});
      if(token!==version||target!==current||c.signal.aborted)return;
      const frame=monthlyEventFrame(data,{symbol:current.row.symbol,eventId:current.monthEvent,period:current.period});
      current.levelError=frame.monthlyEvent.weekly_anchor?'':'对应周一锚点暂不可用';
      current.onData?.(data);
      if(data.marker_ms!=null&&data.forming_time_ms==null&&frame.monthlyEvent.weekly_anchor){eventChartCache.set(current.key,data);while(eventChartCache.size>24)eventChartCache.delete(eventChartCache.keys().next().value);}
      draw(data);
    }catch(error){if(token===version&&target===current&&!c.signal.aborted)message((error?.name==='AbortError'?'历史 K 线读取超时':error?.message||'历史 K 线暂不可用')+' · 可重新加载');}
    finally{clearTimeout(timeout);if(controller===c)controller=null;}
  }
  async function refreshTouchEvent(){
    if(!target?.touchEvent||target.touchEvent.touch_detail_state&&target.touchEvent.touch_detail_state!=='ready'||controller||document.hidden||paused)return;
    const current=target,token=version,c=new AbortController(),event=current.touchEvent,cacheKey=current.touchCacheKey;
    controller=c;current.eventChartState='loading';
    const timeout=setTimeout(()=>c.abort(),30000);
    const query=new URLSearchParams({symbol:current.row.symbol,period:current.period,entry_ms:String(event.candle_ms),exit_ms:String(event.candle_ms)});
    message('正在读取周触价时段 K 线…',{busy:true});
    try{
      const response=await fetch('/api/monday-fib/trade-candles?'+query,{signal:c.signal,cache:'no-store',credentials:'same-origin'});
      const data=await response.json();if(!response.ok)throw Error(data.detail||'周触价历史 K 线暂不可用');
      validateWeeklyTouchEvent(data,{symbol:current.row.symbol,eventId:event.event_id,period:current.period,candleMs:event.candle_ms});
      if(token!==version||target!==current||c.signal.aborted)return;
      const frame=weeklyTouchEventFrame(data,{symbol:current.row.symbol,eventId:event.event_id,period:current.period,candleMs:event.candle_ms});
      current.levelError='';current.eventChartState='ready';eventChartCache.set(cacheKey,data);while(eventChartCache.size>24)eventChartCache.delete(eventChartCache.keys().next().value);
      draw(frame);
    }catch(error){if(token===version&&target===current){current.eventChartState='error';message((error?.name==='AbortError'||c.signal.aborted?'历史 K 线读取超时':error?.message||'周触价历史 K 线暂不可用')+' · 可重新加载');}}
    finally{clearTimeout(timeout);if(controller===c)controller=null;}
  }
  async function refreshAlarmEvent(){
    if(!target?.alarmEvent||target.alarmEvent.touch_detail_state!=='ready'||controller||document.hidden||paused)return;
    const current=target,token=version,event=current.alarmEvent,c=new AbortController();controller=c;
    current.eventChartState='loading';
    const {entryMs,exitMs}=alarmWindowTimes(event);
    const timeout=setTimeout(()=>c.abort(),30000);
    try{
      let value;
      if(entryMs!=null){
        const cacheKey=current.key+'|'+entryMs+'|'+exitMs,cached=eventChartCache.get(cacheKey);
        if(cached){
          value=cached;
          try{alarmWindow(value,{symbol:current.row.symbol,period:current.period,entryMs,exitMs});}
          catch{eventChartCache.delete(cacheKey);value=null;}
        }
        if(!value){
          const query=new URLSearchParams({symbol:current.row.symbol,period:current.period,entry_ms:String(entryMs),exit_ms:String(exitMs)});
          message('正在读取报警时段附近的 OKX K 线…',{busy:true});
          const response=await fetch('/api/monday-fib/trade-candles?'+query,{signal:c.signal,cache:'no-store',credentials:'same-origin'});
          value=await response.json();if(!response.ok)throw Error(value.detail||'报警时段历史 K 线暂不可用');
          alarmWindow(value,{symbol:current.row.symbol,period:current.period,entryMs,exitMs});
          if(token===version&&target===current&&!c.signal.aborted){
            eventChartCache.set(cacheKey,value);while(eventChartCache.size>24)eventChartCache.delete(eventChartCache.keys().next().value);
          }
        }
        if(token!==version||target!==current||c.signal.aborted)return;
        const anchor=value.weekly_ranges.find(w=>w?.symbol===current.row.symbol&&w.state==='ready')||null;
        const normalized={...value,week:anchor?.week,monday:anchor?{start_ms:anchor.start_ms,end_ms:anchor.end_ms,expires_ms:anchor.expires_ms}:undefined,
          history_has_more:true,history_end_reason:null};
        current.eventChartState='ready';current.eventPositioned=false;
        draw(current.history?.merge(normalized)||normalized);
      }else{
        message('正在加载此合约的已收盘 K 线…',{busy:true});
        const response=await fetch('/api/monday-fib/candles?symbol='+encodeURIComponent(current.row.symbol)+'&period='+encodeURIComponent(current.period)+'&wait_ms=8000',
          {signal:c.signal,cache:'no-store',credentials:'same-origin'});
        value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:'图表读取失败');
        if(value.symbol!==current.row.symbol||value.bar!==current.period||value.source!=='OKX'||value.timezone!=='America/New_York'||!Array.isArray(value.candles))
          throw Error('报警图表 K 线与所选币种或周期不匹配');
        if(token!==version||target!==current||c.signal.aborted)return;
        current.eventChartState='ready';draw(current.history?.merge({...value,weekly_ranges:[]})||{...value,weekly_ranges:[]});
      }
    }catch(error){if(token===version&&target===current){current.eventChartState='error';message((error?.name==='AbortError'||c.signal.aborted?'报警时段 K 线读取超时':error?.message||'报警时段历史 K 线暂不可用')+' · 可重新加载');}}
    finally{clearTimeout(timeout);if(controller===c)controller=null;}
  }
  async function refreshReplay(){
    if(!target?.replay||controller||paused)return;
    const current=target,token=version,c=new AbortController();controller=c;
    const timeout=setTimeout(()=>c.abort(),30000);message('正在读取原始回测 K 线…',{busy:true});
    const paper=current.paper,trade=current.replay,isPaperBacktest=!paper&&trade?.origin==='paper',breadth=current.replaySource==='breadth-ema20',cloud=!paper&&!isPaperBacktest&&current.track==='live-cloud-v17',tl4h=!paper&&!isPaperBacktest&&['live-tl4h-combo','live-tl4h-l3','live-tl4h-b3'].includes(current.track);
    const eventId=current.replayOptions?.event_id||trade.event_id;
    const reqPeriod=tl4h&&!['1H','4H','12H','1D'].includes(current.period)?'1H':current.period;
    const url=breadth?'/api/breadth-replay/candles?'+new URLSearchParams({event_id:eventId,symbol:trade.symbol,period:current.period})
      :paper?'/api/monday-fib/trade-candles?'+new URLSearchParams({symbol:trade.symbol,entry_ms:trade.fill_ms,exit_ms:trade.exit_ms,period:current.period})
      :'/api/strategy-backtest/candles?'+new URLSearchParams({track:current.track,trade:trade.id,period:reqPeriod});
    if(paper||isPaperBacktest)message('正在读取前向模拟开仓 K 线…',{busy:true});
    else if(breadth)message('正在读取全市场下轨原始 Binance K 线…',{busy:true});
    try{
      if(breadth&&(!eventId||typeof eventId!=='string'||typeof trade.symbol!=='string'||!trade.symbol))throw Error('回放事件或成分币标识缺失');
      const r=await fetch(url,{signal:c.signal,cache:'no-store'});
      let value=await r.json();
      if(!r.ok)throw Error(value.detail||'回测 K 线读取失败');
      if(token!==version||target!==current)return;
      const expectedSource=(isPaperBacktest||value.origin==='paper'||cloud||tl4h)?'OKX':'Binance';
      if(value.schema!==1||value.symbol!==current.row.symbol||value.bar!==reqPeriod||!value.candles?.length||(breadth
        ?value.source!=='Binance'||value.event_id!==eventId||value.entry_ms!==trade.entry_ms||value.exit_ms!==trade.exit_ms
        :paper?value.source!=='OKX'||value.entry_ms!==trade.fill_ms||value.exit_ms!==trade.exit_ms||value.paperHistory!==true
        :value.track!==current.track||value.trade_id!==trade.id||value.source!==expectedSource))throw Error('历史 K 线与所选交易不匹配');
      let last=0;for(const b of value.candles){const volumeOK=breadth||cloud||tl4h?b.volume===null||finite(b.volume):finite(b.volume);
        if(![b.time,b.open,b.high,b.low,b.close].every(finite)||!volumeOK||b.time<=last||b.time%PERIODS[reqPeriod]
          ||b.high<Math.max(b.open,b.close,b.low)||b.low>Math.min(b.open,b.close))throw Error('回测 K 线数据不完整');last=b.time;}
      if(cloud){
        if(value.backtestTrade?.id!==trade.id||value.backtestTrade?.entry_ms!==trade.entry_ms||
           value.backtestTrade?.exit_ms!==trade.exit_ms)throw Error('云带成交记录不匹配');
        value=cloudReplayFrame(value);
        current.week=value.weekly_ranges?.[0]?.week;
      }else if(tl4h){
        value={...value,backtestSource:'live-tl4h'};
      }else if(breadth){
        if(!finite(value.now_ms)||!finite(value.last_close_ms))throw Error('历史 K 线收盘边界缺失');
        value={...value,track:current.track,backtestSource:'breadth-ema20',
          backtestScope:current.replayOptions?.scope||trade.scope||'',backtestEventId:eventId,backtestTrade:trade};
      }
      replayCache.set(current.key,value);while(replayCache.size>12)replayCache.delete(replayCache.keys().next().value);draw(value);
    }catch(e){if(token===version&&target===current)message((e.name==='AbortError'?'回测 K 线读取超时':e.message)+' · 可重新加载');}
    finally{clearTimeout(timeout);if(controller===c)controller=null;}
  }
  function showReplay(host,track,trade,{period='15m',ma=false,internal=false,refocus=false,paper=false,replayOptions={}}={}){
    clearMonthlyEventMarkers(host);
    const options=replayOptions&&typeof replayOptions==='object'?replayOptions:{};
    const breadth=!paper&&(options.replay_source==='breadth-ema20'||options.source==='breadth-ema20'),eventId=options.event_id||trade.event_id;
    const scope=options.scope||trade.scope||'';
    const key=breadth?`breadth|${scope}|${eventId}|${trade.symbol}|${period}`
      :(paper?'paper-history|':'backtest|')+track+'|'+trade.id+'|'+period+(paper?'|'+trade.symbol+'|'+trade.fill_ms+'|'+trade.exit_ms:'');
    if(target?.key===key&&target.host===host){
      const changed=refocus||target.ma!==ma||target.internal!==internal||target.replay!==trade||JSON.stringify(target.replayOptions)!==JSON.stringify(options);
      target.ma=ma;target.internal=internal;target.replay=trade;target.replayOptions=options;
      if(changed&&target.context)draw(target.context);if(paused){paused=false;if(!target.context)refreshReplay();}return;
    }
    const reuse=target?.host===host;pause();if(!reuse)stop();else{clearAlarmRay(target.instance);clearTrendLine(target.instance);target.instance?.series?.setMarkers?.([]);}paused=false;
    if(!reuse)host.innerHTML='<div class="mf-chart-caption"><p role="status">正在读取原始回测 K 线…</p><button type="button" data-mf-chart-retry>重新加载</button></div><div class="mf-chart-mount"></div>';
    target={host,key,track,replay:trade,paper,replaySource:breadth?'breadth-ema20':'',replayOptions:options,trade:paper?trade:null,row:{symbol:trade.symbol},period,ma,internal,week:paper?trade.week:trade.event?.split(':')[1],state:host.querySelector('[role=status]'),caption:host.querySelector('.mf-chart-caption'),mount:host.querySelector('.mf-chart-mount')};
    if(!reuse)host.querySelector('[data-mf-chart-retry]').addEventListener('click',()=>{target?.history?.retry();refresh();});
    const cached=replayCache.get(key);if(cached)draw(cached);else{target.instance=window.SpikeRangeChart.mount(target.mount,{symbol:trade.symbol,source:paper?'OKX':'Binance',bar:period,candles:[],levels:[]},view);refreshReplay();}
  }
  function showMonthlyEvent(host,symbol,eventId,{period='15m',internal=false,ma=false,refocus=false,onData=null}={}){
    if(!monthlyEventsEnabled||!host||!PERIODS[period]||typeof symbol!=='string'||! /^[A-Z0-9]{1,30}-USDT-SWAP$/.test(symbol)||
       typeof eventId!=='string'||!eventId||eventId.length>96)return;
    const key=`month-event|${eventId}|${symbol}|${period}`;
    if(target?.host===host&&target.key===key){
      const changed=target.internal!==internal||target.ma!==ma;target.internal=internal;target.ma=ma;
      target.onData=typeof onData==='function'?onData:target.onData;
      if(refocus)target.eventPositioned=false;
      if(changed&&target.context)draw(target.context);
      if(target.context?.event_id===eventId)target.onData?.(target.context);
      if(paused){paused=false;if(target.context)draw(target.context);else refreshMonthlyEvent();}
      return;
    }
    pause();
    if(target){window.SpikeRangeChart?.unmount(target.mount);target.host.replaceChildren?.();}
    target=null;paused=false;
    host.innerHTML='<div class="mf-chart-caption"><p role="status">正在读取月首周触价时段 K 线…</p><button type="button" data-mf-chart-retry>重新加载</button></div><div class="mf-chart-mount"></div>';
    target={host,key,row:{symbol},period,internal,ma:!!ma,monthEvent:eventId,eventPositioned:false,onData,
      state:host.querySelector('[role=status]'),caption:host.querySelector('.mf-chart-caption'),mount:host.querySelector('.mf-chart-mount')};
    host.querySelector('[data-mf-chart-retry]').addEventListener('click',()=>refresh());
    const cached=eventChartCache.get(key);
    if(cached){draw(cached);target.onData?.(cached);}
    else{target.instance=window.SpikeRangeChart.mount(target.mount,{symbol,source:'OKX',timezone:'America/New_York',bar:period,candles:[],levels:[]},view);refreshMonthlyEvent();}
  }
  function touchEventCacheKey(key,candleMs){return key+'|candle='+(finite(candleMs)?String(candleMs):'pending');}
  function restoreTouchEventCache(current){
    const cached=eventChartCache.get(current.touchCacheKey);
    if(!cached)return false;
    try{
      const frame=weeklyTouchEventFrame(cached,{symbol:current.row.symbol,eventId:current.touchEvent.event_id,period:current.period,candleMs:current.touchEvent.candle_ms});
      current.eventChartState='ready';draw(frame);return true;
    }catch{eventChartCache.delete(current.touchCacheKey);return false;}
  }
  function trendCacheKey(key,event){
    return `${key}|${event?.confirmed_ms??''}|${event?.close??''}|${event?.high??''}|${event?.level??''}`;
  }
  async function refreshTrendEvent(silent=false){
    const current=target,event=current?.trendEvent;
    if(!event||event.loading||event.missing||controller||document.hidden||paused)return;
    const token=version,request=controller=new AbortController(),timeout=setTimeout(()=>request.abort(),20000);
    if(!silent)message('正在读取突破时段 K 线…',{busy:true});
    try{
      const step=PERIODS[current.period],at=Math.floor((event.confirmed_ms-1)/step)*step;
      const beforeMs=Date.now()-at<=260*step?Date.now()+step:at+step*25;
      const q=new URLSearchParams({symbol:event.symbol,period:current.period,before_ms:beforeMs});
      const historyPromise=fetch('/api/monday-fib/history?'+q,{signal:request.signal,credentials:'same-origin',cache:'no-store'});
      const tipPromise=fetch('/api/monday-fib/live-candles?symbol='+encodeURIComponent(event.symbol)+'&period='+encodeURIComponent(current.period),{signal:request.signal,credentials:'same-origin',cache:'no-store'}).catch(()=>null);
      const livePromise=fetch('/api/monday-fib/candles?symbol='+encodeURIComponent(event.symbol)+'&period='+encodeURIComponent(current.period)+'&wait_ms=4000',{signal:request.signal,credentials:'same-origin',cache:'no-store'}).catch(()=>null);
      const [response,tipRes]=await Promise.all([historyPromise,tipPromise]);
      if(!response.ok)throw Error('历史行情读取失败');
      const page=await response.json();
      const byTime=new Map(Array.isArray(page?.candles)?page.candles.map(c=>[c.time,c]):[]);
      if(tipRes?.ok){
        try{
          const tipData=await tipRes.json();
          if(tipData?.symbol===event.symbol&&tipData?.bar===current.period){
            for(const c of tipData.closed_candles||[])if(finite(c?.time))byTime.set(c.time,c);
            if(tipData.forming_candle&&finite(tipData.forming_candle.time))byTime.set(tipData.forming_candle.time,tipData.forming_candle);
          }
        }catch{}
      }
      const cacheKey=trendCacheKey(current.key,event);
      let firstRendered=false;
      if(byTime.size){
        const merged=[...byTime.values()].sort((a,b)=>a.time-b.time);
        if(merged.some(c=>c.time===at)){
          const fastPage={...page,candles:merged,state:'ready'};
          if(token!==version||target!==current)return;
          try{
            trendFrame(fastPage,event,current.period);
            eventChartCache.set(cacheKey,{page:fastPage,savedAt:Date.now()});
            while(eventChartCache.size>24)eventChartCache.delete(eventChartCache.keys().next().value);
            draw(fastPage);
            firstRendered=true;
          }catch{}
        }
      }
      const liveRes=await livePromise;
      if(token!==version||target!==current)return;
      let liveAdded=false;
      if(liveRes?.ok){
        try{
          const liveData=await liveRes.json();
          if(liveData?.symbol===event.symbol&&liveData?.bar===current.period&&Array.isArray(liveData.candles)){
            for(const c of liveData.candles)if(finite(c?.time)){byTime.set(c.time,c);liveAdded=true;}
          }
        }catch{}
      }
      if(!firstRendered||liveAdded){
        const merged=[...byTime.values()].sort((a,b)=>a.time-b.time);
        const finalPage=merged.some(c=>c.time===at)?{...page,candles:merged,state:'ready'}:page;
        if(token!==version||target!==current)return;
        trendFrame(finalPage,event,current.period);
        eventChartCache.set(cacheKey,{page:finalPage,savedAt:Date.now()});
        while(eventChartCache.size>24)eventChartCache.delete(eventChartCache.keys().next().value);
        draw(finalPage);
      }
    }catch(err){if(token===version&&target===current&&!silent)message(request.signal.aborted?'读取突破时段超时，可重新加载':err.message);}
    finally{clearTimeout(timeout);if(controller===request)controller=null;}
  }
  function showTrendEvent(host,event,{period='1H',ma=false}={}){
    if(!host||!event?.event_id||!PERIODS[period])return;
    clearMonthlyEventMarkers(host);
    const key='trendline|'+event.event_id+'|'+period,state=event.loading?'loading':event.missing?'missing':'ready';
    if(target?.host===host&&target?.key===key&&target.trendState===state){
      const repaint=paused||target.ma!==ma;paused=false;target.ma=ma;
      target.trendEvent=event;
      if(repaint){if(target.context)draw(target.context);else if(state==='ready')refreshTrendEvent();}
      return;
    }
    const reuse=target?.host===host?target:null;
    if(reuse){pause();clearAlarmRay(reuse.instance);clearTrendLine(reuse.instance);reuse.instance?.series?.setMarkers?.([]);}else stop();
    paused=false;
    if(!reuse){
      host.innerHTML='<div class="mf-chart-caption"><p role="status"></p><button type="button" data-mf-chart-retry>重新加载</button></div><div class="mf-chart-mount"></div>';
      host.querySelector('[data-mf-chart-retry]').addEventListener('click',()=>{target?.history?.retry();refresh();});
    }
    target={host,key,trendEvent:event,trendState:state,row:{symbol:event.symbol},period,ma,eventPositioned:false,
      instance:reuse?.instance||null,
      state:host.querySelector('[role=status]'),caption:host.querySelector('.mf-chart-caption'),mount:host.querySelector('.mf-chart-mount')};
    if(state==='ready'){
      const cacheKey=trendCacheKey(key,event),cached=eventChartCache.get(cacheKey);
      if(cached?.page){
        try{
          trendFrame(cached.page,event,period);
          draw(cached.page);
          if(Date.now()-(cached.savedAt||0)>20000)refreshTrendEvent(true);
          return;
        }catch{eventChartCache.delete(cacheKey);}
      }
      if(reuse)target.instance=window.SpikeRangeChart.mount(target.mount,{symbol:event.symbol,source:'OKX',bar:period,candles:[],levels:[]},view);
      refreshTrendEvent();
    }else{
      if(reuse)target.instance=window.SpikeRangeChart.mount(target.mount,{symbol:event.symbol,source:'OKX',bar:period,candles:[],levels:[]},view);
      message(event.loading?'正在读取突破记录…':'当前回看范围内没有这条突破记录',{busy:event.loading});
      const retryBtn=host.querySelector('[data-mf-chart-retry]');if(retryBtn)retryBtn.hidden=true;
    }
  }
  function showTouchEvent(host,symbol,event,{period='15m',internal=false,ma=false,refocus=false}={}){
    const parts=String(event?.event_id||'').split('|'),state=event?.touch_detail_state||'ready';
    if(!host||!PERIODS[period]||typeof symbol!=='string'||! /^[A-Z0-9]{1,30}-USDT-SWAP$/.test(symbol)||
       !event||!['week','live','history'].includes(event.touch_source||event.source)||event.symbol&&event.symbol!==symbol||parts.length!==3||parts[1]!==symbol||!['upper','lower'].includes(parts[2])||
       state==='ready'&&(!finite(event.observed_ms)||!finite(event.candle_ms)))return;
    const key=`week-event|${event.event_id}|${symbol}|${period}`;
    const cacheKey=touchEventCacheKey(key,event.candle_ms);
    if(target?.host===host&&target.key===key){
      const previousState=target.touchDetailState,readyAgain=state==='ready'&&previousState!=='ready';
      const changed=target.internal!==internal||target.ma!==ma;target.internal=internal;target.ma=ma;
      const candleChanged=target.touchCandleMs!==event.candle_ms;
      target.touchEvent=event;
      target.touchCandleMs=event.candle_ms;
      target.touchCacheKey=cacheKey;
      target.touchDetailState=state;
      if(readyAgain)target.eventChartState='idle';
      if(refocus)target.eventPositioned=false;
      if(state!=='ready'){
        if(previousState==='ready'){controller?.abort();controller=null;}
        target.eventChartState=state;
        message(state==='loading'?'正在读取所选周触价记录…':state==='missing'?'这条周触价记录已不可用。':'周触价记录读取失败，可从详情重试。',{busy:state==='loading'});
        return;
      }
      if(state==='ready'&&(candleChanged||readyAgain)){
        target.eventPositioned=false;target.eventChartState='idle';
        controller?.abort();controller=null;paused=false;
        if(!restoreTouchEventCache(target))refreshTouchEvent();return;
      }
      if(state==='ready'&&!target.context&&target.eventChartState==='idle')refreshTouchEvent();
      else if(changed&&target.context)draw(target.context);
      if(paused){paused=false;if(state==='ready'&&target.context)draw(target.context);else if(state==='ready'&&target.eventChartState==='idle')refreshTouchEvent();}
      if(target.context&&target.eventChartState==='ready')message('');
      return;
    }
    pause();if(target){window.SpikeRangeChart?.unmount(target.mount);target.host.replaceChildren?.();}
    target=null;paused=false;
    host.innerHTML='<div class="mf-chart-caption"><p role="status">正在读取周触价时段 K 线…</p><button type="button" data-mf-chart-retry>重新加载</button></div><div class="mf-chart-mount"></div>';
    target={host,key,row:{symbol},period,internal,ma:!!ma,touchEvent:event,touchCandleMs:event.candle_ms,touchCacheKey:cacheKey,touchDetailState:state,eventChartState:state==='ready'?'idle':'waiting',eventPositioned:false,
      state:host.querySelector('[role=status]'),caption:host.querySelector('.mf-chart-caption'),mount:host.querySelector('.mf-chart-mount')};
    host.querySelector('[data-mf-chart-retry]').addEventListener('click',()=>refresh());
    if(state!=='ready'){
      target.instance=window.SpikeRangeChart.mount(target.mount,{symbol,source:'OKX',timezone:'America/New_York',bar:period,candles:[],levels:[]},view);
      message(state==='loading'?'正在读取所选周触价记录…':state==='missing'?'这条周触价记录已不可用。':'周触价记录读取失败，可从详情重试。',{busy:state==='loading'});
      return;
    }
    if(!restoreTouchEventCache(target)){
      target.instance=window.SpikeRangeChart.mount(target.mount,{symbol,source:'OKX',timezone:'America/New_York',bar:period,candles:[],levels:[]},view);
      refreshTouchEvent();
    }
  }
  function showAlarmEvent(host,symbol,event,{period='15m',internal=false,ma=false}={}){
    const signature={},normalized=validateAlarmEvent(event,{symbol,eventId:event?.event_id,period},signature);
    const key=`alarm-event|${String(normalized.event_id)}|${symbol}|${period}`;
    const ready=value=>value.touch_detail_state==='ready';
    const detailMessage=value=>value.touch_detail_state==='loading'?'正在读取报警成员触价信息…':
      value.touch_detail_state==='missing'?'这条报警成员触价记录已不可用。':value.touch_detail_state==='error'?'报警成员触价读取失败；可点击重试。':'';
    const attachHistory=current=>current.history ||= window.SpikeChartHistory?.create({symbol,period,
      changed:value=>{if(target!==current||paused)return;draw(value);}});
    if(target?.host===host&&target.key===key){
      const previousEvent=target.alarmEvent,previousState=previousEvent.touch_detail_state,
        previousWindow=alarmWindowTimes(previousEvent),nextWindow=alarmWindowTimes(normalized),windowChanged=previousWindow.entryMs!==nextWindow.entryMs||previousWindow.exitMs!==nextWindow.exitMs;
      const changed=target.internal!==internal||target.ma!==ma||!sameAlarmSignature(target.alarmEventSignature,signature);
      target.internal=internal;target.ma=ma;target.alarmEvent=normalized;
      target.alarmEventSignature=signature;
      if(!ready(normalized)){
        if(previousState==='ready'){controller?.abort();controller=null;}
        target.eventChartState=normalized.touch_detail_state;message(detailMessage(normalized),{busy:normalized.touch_detail_state==='loading'});return;
      }
      attachHistory(target);
      if(windowChanged){
        target.eventPositioned=false;target.eventChartState='idle';
        if(paused){paused=false;target.history?.resume();}
        controller?.abort();controller=null;refreshAlarmEvent();return;
      }
      if(paused){paused=false;target.history?.resume();if(target.context)draw(target.context);else refreshAlarmEvent();}
      else if(previousState!=='ready'||!target.context&&target.eventChartState==='idle'){
        target.eventPositioned=false;target.eventChartState='idle';refreshAlarmEvent();
      }else if(changed&&target.context)draw(target.context);
      return;
    }
    pause();if(target){window.SpikeRangeChart?.unmount(target.mount);target.host.replaceChildren?.();}
    target=null;paused=false;
    host.innerHTML='<div class="mf-chart-caption"><p role="status">正在读取报警时段附近的 K 线…</p><button type="button" data-mf-chart-retry>重新加载</button></div><div class="mf-chart-mount"></div>';
    const stamp=normalized.candle_ms??normalized.alert_ms??normalized.first_ms;
    target={host,key,row:{symbol},period,internal,ma:!!ma,week:finite(stamp)?weekOf(stamp):weekOf(Date.now()),levels:[],alarmEvent:normalized,alarmEventSignature:signature,
      eventChartState:ready(normalized)?'idle':normalized.touch_detail_state,eventPositioned:false,state:host.querySelector('[role=status]'),caption:host.querySelector('.mf-chart-caption'),mount:host.querySelector('.mf-chart-mount')};
    const current=target;
    host.querySelector('[data-mf-chart-retry]').addEventListener('click',()=>{
      const selected=target?.alarmEvent;if(!selected)return;
      if(selected.touch_detail_state==='error'){
        if(typeof selected.retryDetail==='function'){
          target.alarmEvent={...selected,touch_detail_state:'loading'};target.eventChartState='loading';message(detailMessage(target.alarmEvent),{busy:true});
          selected.retryDetail();
        }else message('报警成员触价读取失败；请从报警详情重试。');
        return;
      }
      if(selected.touch_detail_state==='missing'){message(detailMessage(selected));return;}
      if(selected.touch_detail_state==='loading')return;
      refresh();
    });
    if(!ready(normalized)){
      current.instance=window.SpikeRangeChart.mount(current.mount,{symbol,source:'OKX',timezone:'America/New_York',bar:period,candles:[],levels:[]},view);
      message(detailMessage(normalized),{busy:normalized.touch_detail_state==='loading'});return;
    }
    attachHistory(current);
    current.instance=window.SpikeRangeChart.mount(current.mount,{symbol,source:'OKX',timezone:'America/New_York',bar:period,candles:[],levels:[]},view);
    refreshAlarmEvent();
  }
  function show(host,row,week,{internal=false,ma=false,period='15m',trade=null,trades=[],anchors=null}={}){
    clearMonthlyEventMarkers(host);
    if(!PERIODS[period])period='15m';
    const key=row.symbol+'|'+week+'|'+period;
    const tradeSignature=paperTradeSignature(trade),tradesSignature=paperTradesSignature(trades);
    const rangeSignature=mondayRangeSignature(row,anchors);
    if(anchors?.symbol===row.symbol&&(anchors.current_week||anchors.week)===week&&anchors.state==='ready'){levelCache.set(row.symbol+'|'+week,anchors);shared?.saveLevels(anchors);}
    if(target?.host===host&&target.key===key){
      const changed=target.internal!==internal||target.ma!==ma||!samePaperTradeSignature(target.tradeSignature,tradeSignature)||
        !samePaperTradesSignature(target.tradesSignature,tradesSignature)||!sameScalarSignature(target.rangeSignature,rangeSignature);
      target.row=row;target.levels=levelCache.get(row.symbol+'|'+week)||target.levels;target.trade=trade;target.trades=trades;
      target.tradeSignature=tradeSignature;target.tradesSignature=tradesSignature;target.rangeSignature=rangeSignature;target.internal=internal;target.ma=ma;
      if(changed&&target.context)draw(target.context);if(paused){paused=false;target.history?.resume();startFeed();loadMonthly(target);const previous=cache.get(key);if(previous&&previous.due>Date.now())timer=setTimeout(refresh,previous.due-Date.now());else refresh();}return;
    }
    const reuse=target?.host===host?target:null;
    if(reuse){version++;clearTimeout(timer);controller?.abort();controller=null;target.feed?.stop();target.history?.pause();clearAlarmRay(reuse.instance);clearTrendLine(reuse.instance);reuse.instance?.series?.setMarkers?.([]);}else stop();
    if(!host)return;paused=false;
    if(!reuse)host.innerHTML='<div class="mf-chart-caption"><p role="status">正在加载区间 K 线…</p><button type="button" data-mf-chart-retry>重新加载</button></div><div class="mf-chart-mount"></div>';
    target={host,row,week,key,internal,ma,period,trade,trades,tradeSignature,tradesSignature,rangeSignature,levels:levelCache.get(row.symbol+'|'+week),monthRanges:monthLevelCache.get(row.symbol)?.ranges??null,state:host.querySelector('[role=status]'),caption:host.querySelector('.mf-chart-caption'),mount:host.querySelector('.mf-chart-mount')};
    if(!reuse)host.querySelector('[data-mf-chart-retry]').addEventListener('click',()=>{target?.history?.retry();refresh();});
    const owner=target;
    target.history=window.SpikeChartHistory?.create({symbol:row.symbol,period,
      changed:value=>{if(target!==owner||paused)return;const old=cache.get(key);cache.set(key,{value,due:old?.due||0});draw(value);}});
    const previous=cache.get(key);
    if(previous){const value=target.history?.merge(previous.value)||previous.value;draw(previous.due>Date.now()?value:{...value,display_cached:true});}
    else if(reuse){
      // Clear the previous identity synchronously while keeping its canvas and
      // per-symbol viewport cache. Never label the old candles as a new symbol.
      target.instance=window.SpikeRangeChart.mount(target.mount,{symbol:row.symbol,bar:period,candles:[],levels:[]},view);
      message('正在加载区间 K 线…',{busy:true});
    }
    const current=target;
    if(!current.levels)shared?.restoreLevels?.(row.symbol+'|'+week).then(anchors=>{
      if(anchors&&target===current&&!paused&&!current.levels&&anchors.symbol===row.symbol&&anchors.week===week&&['high','low','upper','lower'].every(k=>finite(anchors[k])&&Math.abs(anchors[k]-row[k])<=Math.max(1e-12,Math.abs(anchors[k])*1e-8))){
        current.levels=anchors;levelCache.set(row.symbol+'|'+week,anchors);while(levelCache.size>32)levelCache.delete(levelCache.keys().next().value);if(current.context)draw(current.context);
      }
    });
    if(!previous)shared?.restoreCandles(key).then(value=>{
      if(value&&target===current&&!paused&&!current.context?.candles?.length){try{prepare(value,row,week,period,current.levels);draw(current.history?.merge({...value,display_cached:true})||{...value,display_cached:true})}catch{/* Invalid local history cannot paint. */}}
    });
    startFeed();
    if(target.levels&&previous&&Date.now()<previous.due&&!previous.value.loading&&!previous.value.error)timer=setTimeout(refresh,previous.due-Date.now());else refresh();
  }
  function setInternal(value){if(!target)return;target.internal=value;if(target.context)draw(target.context);}
  function setMa(value){if(!target)return;target.ma=!!value;if(target.context)draw(target.context);}
  function fit(){const chart=target?.instance?.chart;if(chart){chart.priceScale('right').applyOptions({autoScale:true});chart.timeScale().fitContent();}}
  function latest(){
    const instance=target?.instance,chart=instance?.chart,n=instance?.rows?.length;if(!chart||!n)return;
    const scale=chart.timeScale(),range=scale.getVisibleLogicalRange(),span=range?range.to-range.from:view.initialBars,to=n-1+10;
    chart.priceScale('right').applyOptions({autoScale:true});scale.setVisibleLogicalRange({from:to-span,to});
  }
  function zoom(factor){
    const scale=target?.instance?.chart?.timeScale(),range=scale?.getVisibleLogicalRange();if(!range||!finite(factor)||factor<=0)return;
    const span=Math.max(8,Math.min((target.instance?.rows?.length||view.bars)+20,(range.to-range.from)*factor));scale.setVisibleLogicalRange({from:range.to-span,to:range.to});
  }
  function setAppearance(value){
    appearance=window.SpikeMondayChartAppearance?.normalize?window.SpikeMondayChartAppearance.normalize(value):value;
    if(target?.context)draw(target.context);
  }
  function loadMonthly(current=target){
    if(!monthlyActive||!current||current.trendEvent||current.monthEvent||current.replay||!current.context||Array.isArray(current.monthRanges)||paused||document.hidden)return Promise.resolve();
    if(current.monthLoad)return current.monthLoad;
    const token=version;
    const pending=requestMonthlyRanges(current.row.symbol).then(ranges=>{
      if(target!==current||token!==version||!monthlyActive||!current.context)return;
      current.monthRanges=monthLevelCache.get(current.row.symbol)?.ranges??(ranges.length?ranges:null);
      draw(current.context);
    }).finally(()=>{if(current.monthLoad===pending)current.monthLoad=null;});
    current.monthLoad=pending;return pending;
  }
  function setMonthly(value){
    monthlyActive=!!value;
    const current=target;
    if(!current||current.replay||!current.context)return Promise.resolve();
    if(current.monthEvent){draw(current.context);return Promise.resolve();}
    if(!monthlyActive){draw(current.context);return Promise.resolve();}
    if(Array.isArray(current.monthRanges)){draw(current.context);return Promise.resolve();}
    return loadMonthly(current);
  }
  return {show,showReplay,showTrendEvent,showMonthlyEvent,showTouchEvent,showAlarmEvent,retry:refresh,hide:stop,pause,setInternal,setMa,setAppearance,setMonthly,fit,latest,zoom};
  }
  window.SpikeMondayFibChart=Object.assign(create({monthly:true,monthlyEnabled:true}),{create});
})();
