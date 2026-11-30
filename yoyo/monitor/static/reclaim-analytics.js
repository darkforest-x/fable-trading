/* Stitch f6ca485dbc9440bcabc2a9058a9d4768. Complete-ledger analytics are
 * fetched only while visible; cash tranches and final trade outcomes stay distinct. */
(() => {
  'use strict';
  const finite=v=>typeof v==='number'&&Number.isFinite(v);
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num=(v,d=2)=>finite(v)?v.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d}):'—';
  const signed=v=>finite(v)?(v>0?'+':'')+num(v):'—';
  const tone=v=>finite(v)&&v!==0?(v>0?'rp-positive':'rp-negative'):'';
  const rate=v=>finite(v)?num(v,1)+'%':'—';
  const reason=(v,track)=>({target:'到达目标',breakeven:track==='4060'?'利润锁止损':'保本止损',backstop:'兜底止损',reclaimed_inside_be:track==='4060'?'收回但未越过利润锁价':'收回但未越过保本价',failed_reclaim:'确认未收回',manual:'手动平仓',stop:'固定止损',ema_flip:'12H 云带反向',target_2r:'2R 止盈',time_6h:'到期平仓',time_6d:'6天到期平仓',sl:'触碰止损',h1_cloud:'1H 云带翻红平仓',tp_5r:'5R 限价止盈',time_240h:'240h 到期平仓',time_336h:'336h 到期平仓'}[v]||'其他退出');
  const time=v=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(v);
  function validate(d,track,days){
    if(d?.paper_only!==true||d.track!==({v3:'1060',v3add:'2060',spike:'3060',v3lock:'4060',allin3:'5060',v3add20:'6060','live-allin3':'7060','live-wick6x3':'8060','live-wick6x3mid':'8260','live-wick3x3':'9060','live-wick6x3hi':'8160','live-wick3x3far':'9160','live-breadth':'9260','live-tl4h-combo':'9360','live-tl4h-l3':'9460','live-tl4h-b3':'9560'}[track]||track)||d.days!==days||!finite(d.now_ms)||!d.summary||!d.coverage||!['curve','by_side','by_symbol','by_reason'].every(k=>Array.isArray(d[k]))||!d.curve.every(p=>finite(p.time_ms)&&finite(p.equity)))throw Error('统计返回格式不完整');
    return d;
  }
  const pf=s=>s.profit_factor_state==='no_losses'?'∞':num(s.profit_factor);
  function metricsHTML(s,track='60'){
    const cell=(label,value,hint,cls='')=>`<div class="rp-analysis-metric"><small>${label}</small><strong class="${cls}">${value}</strong><span>${hint}</span></div>`;
    return cell('已实现净盈亏',signed(s.realized_pnl),'USDT · 含分批减仓',tone(s.realized_pnl))+
      cell('参考浮动盈亏',signed(s.unrealized_pnl),s.missing_quotes?`${s.missing_quotes} 笔行情待更新`:'USDT · 当前余仓，未扣费',tone(s.unrealized_pnl))+
      cell('已结算手续费',num(s.settled_fees),'USDT · 按已平份额分摊')+
      cell('完全平仓',num(s.closed_count,0)+' 笔',`${s.wins} 胜 / ${s.losses} 负 / ${s.breakeven} 净零`)+
      cell('交易胜率',rate(s.win_rate),'按整笔最终盈亏')+
      cell('盈利因子',pf(s),s.profit_factor_state==='no_losses'?'已有盈利，尚无亏损':'整笔净盈利 ÷ 净亏损绝对值')+
      cell('最大已实现回撤',num(s.max_drawdown_pct)+'%',num(s.max_drawdown)+' USDT')+
      cell('当前名义敞口',num(s.open_notional),`${s.open_count} 笔余仓 · USDT`)+
      (['5060','7060'].includes(track)?cell('补充本金',num(s.refilled),'本期净入账 USDT · 不计入交易盈亏')+cell('补充次数',num(s.refill_count,0)+' 次','本期本金重启次数'):'');
  }
  function curveNote(d){
    const s=d.summary;
    const trades=!s.exit_count&&!s.refill_count?'所选时间内尚无平仓成交，资金曲线保持不变。':`已实现 ${signed(s.realized_pnl)} USDT · ${s.exit_count} 批平仓${d.curve_points>d.curve.length?' · 曲线按局部极值压缩，指标使用完整账本':''}`;
    return trades+(['5060','7060'].includes(d.track)?` 补充本金 ${num(s.refilled)} USDT（${num(s.refill_count,0)} 次），不计入交易盈亏；资金曲线包含补入资金。`:'');
  }
  function coverageNote(c){
    const issues=[c.invalid_events&&`${c.invalid_events} 条成交字段不全`,c.missing_trade_pnl&&`${c.missing_trade_pnl} 笔交易缺少盈亏`,c.missing_fees&&`${c.missing_fees} 批手续费缺失`,Math.abs(c.ledger_difference)>.005&&'账本与策略净值尚未对齐'].filter(Boolean);
    return issues.length?issues.join(' · ')+'；当前统计仅依据可核对记录。':'';
  }
  function breakdownHTML(d){
    const section=(name,headers,rows,empty)=>`<section class="rp-analysis-section"><h3>${name}</h3>${rows.length?`<table><thead><tr>${headers.map(v=>`<th>${v}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table>`:`<p class="rp-analysis-empty">${empty}</p>`}</section>`;
    const tradeRow=(name,r)=>`<tr><th scope="row">${name}</th><td>${r.closed_count} / ${rate(r.win_rate)}</td><td class="${tone(r.realized_pnl)}">${signed(r.realized_pnl)}</td></tr>`;
    const paired=d.paired_wick;
    let comparison='';
    if(paired){
      const rows=[['原版',paired.original],['浅穿中点',paired.midpoint]].map(([label,r])=>
        `<tr><th scope="row">${label}</th><td>${num(r.payoff)}</td><td>${r.wins} / ${r.losses}</td><td>${finite(r.mean_net_pct)?signed(r.mean_net_pct)+'%':'—'}</td></tr>`);
      comparison=section(`同信号前向对照 · ${paired.pairs} 对`,['策略','盈亏比','胜 / 负','每笔净收益'],rows,'')+
        `<p class="rp-analysis-note">其中 ${paired.changed_targets} 对止盈目标不同。两版须在同一信号开仓、均计入资金且自动结清，按较晚平仓时间归入所选时段。盈亏比按每笔净收益率的平均盈利幅度 ÷ 平均亏损幅度计算，缺盈利或亏损样本时显示 —。</p>`;
    }
    return comparison+section('多空表现',['方向','结清 / 胜率','已实现 USDT'],d.by_side.map(r=>tradeRow(r.side===1?'做多':'做空',r)),'暂无交易')+
      section('退出原因',['原因','成交批次','已实现 USDT'],d.by_reason.map(r=>`<tr><th scope="row">${reason(r.reason,d.track)}</th><td>${r.exit_count}</td><td class="${tone(r.realized_pnl)}">${signed(r.realized_pnl)}</td></tr>`),'所选时间内尚无平仓成交')+
      section('币种表现 · 按盈亏影响排序',['币种','结清 / 胜率','已实现 USDT'],d.by_symbol.map(r=>tradeRow(esc(r.symbol.replace('-USDT-SWAP','')),r)),'所选时间内尚无已实现盈亏');
  }
  function chartOptions(d,dark=false){const muted=dark?'#9aaabc':'#748493',line=dark?'#ffffff1a':'#cbd9e4',grid=dark?'#ffffff12':'#a1b5c322',accent=dark?'#5aa9ff':'#0071e3';return {animation:false,grid:{left:58,right:12,top:18,bottom:32},tooltip:{trigger:'axis',confine:true,backgroundColor:dark?'#1c222c':'#ffffff',borderColor:line,textStyle:{color:dark?'#e8edf4':'#182b39'},formatter:rows=>{const p=d.curve[rows[0]?.dataIndex];return p?`${time(p.time_ms)} 北京<br>已实现净值 ${num(p.equity)} USDT<br>区间净盈亏 ${signed(p.pnl)} USDT`:'';}},xAxis:{type:'time',axisLabel:{fontSize:10,color:muted,hideOverlap:true,formatter:v=>d.now_ms-d.start_ms<172800000?time(v).slice(6):time(v).slice(0,5)},axisLine:{lineStyle:{color:line}},axisTick:{show:false},splitLine:{show:false}},yAxis:{type:'value',scale:true,axisLabel:{fontSize:10,color:muted,formatter:v=>num(v)},splitNumber:3,splitLine:{lineStyle:{color:grid,type:'dashed'}}},series:[{type:'line',step:'end',showSymbol:false,data:d.curve.map(p=>[p.time_ms,p.equity]),lineStyle:{width:2,color:accent},itemStyle:{color:accent},areaStyle:{color:accent,opacity:.055}}]};}
  const api={validate,metricsHTML,breakdownHTML,chartOptions,curveNote,coverageNote,pf};
  if(typeof module!=='undefined'&&module.exports){module.exports=api;return;}
  function create({root,createFeed,onOpen,onTrack,host=null,onClose=null}){
    const embedded=!!host,trigger=root.querySelector('[data-rp-action="analytics"]'),panel=document.createElement('section');
    panel.id='rp-analysis-panel';panel.className='rp-analysis'+(embedded?' is-embedded':' rp-glass');panel.setAttribute('aria-label','模拟盘统计分析');
    const trackNames={'60':'60m','5':'5m','breadth-ema20':'全市场下轨反弹','live-cloud-v17':'云带 v1.7 · 12H 逆向'};
    panel.innerHTML=`<header class="rp-record-heading" data-yd-sheet-drag><div><strong data-analysis-title>统计分析</strong><small>仅计入资金的模拟交易</small></div><button data-analysis-action="close" aria-label="收起统计分析">×</button></header><div class="rp-analysis-filters"><label class="rp-track-picker"><span>策略</span><select data-analysis-track aria-label="统计策略">${['60','5','v3','v3add','spike','v3lock','allin3','v3add20','live-allin3','live-wick6x3','live-wick6x3mid','live-wick3x3','live-wick6x3hi','live-wick3x3far','live-breadth','live-tl4h-combo','live-tl4h-l3','live-tl4h-b3','breadth-ema20','live-cloud-v17'].map(t=>`<option value="${t}">${trackNames[t]||t}</option>`).join('')}</select></label><div class="rp-tabs" role="group" aria-label="统计时段">${[[7,'近 7 天'],[30,'近 30 天'],[0,'全部']].map(([n,l])=>`<button data-analysis-days="${n}" aria-pressed="false">${l}</button>`).join('')}</div></div><p class="rp-analysis-status" role="status"></p><div class="rp-analysis-body"><div class="rp-analysis-warning" role="alert" hidden></div><div class="rp-analysis-grid"></div><section class="rp-analysis-section"><h3>已实现资金曲线 <small>USDT</small></h3><div class="rp-equity-chart" role="img" aria-label="已实现资金曲线"></div><p class="rp-curve-note"></p></section><div class="rp-analysis-breakdowns"></div><p class="rp-analysis-note">盈亏与手续费按每次平仓的成交时间计入，包含部分平仓；胜率与盈利因子按整笔最终结清时间统计。资金曲线不含浮动盈亏。手续费包含已平份额对应的开仓费与平仓费，未平份额不计入已结算费用。影子记录和待成交加仓不参与统计。v3add 与 v3add20 各自的主单和已成交加仓分别计笔，分别归入对应策略。</p></div><footer class="rp-analysis-footer"><span>完整账本 · 北京时间</span><button data-analysis-action="refresh">刷新统计</button></footer>`;
    (host||root).append(panel);
    let track='60',days=0,active=false,open=false,feed=null,chart=null,chartLoading=false,chartError='',signature='',lastChartData=null;
    const requests=window.SpikeRuntime.createRequests(),el=s=>panel.querySelector(s);
    const sheet=embedded?{reset(){}}:window.SpikeYoloPreviewSheet.bind({panel,isOpen:()=>open,dismiss:()=>setOpen(false)});
    if(!embedded)window.SpikeYoloPreviewSheet.bindOutside({panel,triggers:[trigger].filter(Boolean),isOpen:()=>open,dismiss:restore=>setOpen(false,restore)});
    function stopChart(){chart?.dispose();chart=null;lastChartData=null;}
    function newFeed(){
      feed?.setActive(false);requests.cancel();signature='';stopChart();
      const currentTrack=track,currentDays=days;
      feed=createFeed({read:()=>requests.json(`/api/monday-reclaim-paper/analytics?track=${currentTrack}&days=${currentDays}`),validateData:d=>validate(d,currentTrack,currentDays),cancel:()=>requests.cancel(),change:render});
      feed.setActive(active&&open);render();
    }
    function setOpen(value,focus=true){
      sheet.reset();open=value;panel.classList.toggle('is-open',open);panel.inert=!open;panel.setAttribute('aria-hidden',String(!open));
      root.querySelectorAll('[data-rp-action="analytics"]').forEach(b=>b.setAttribute('aria-expanded',String(open)));
      if(value){onOpen?.();feed.setActive(active);render();if(embedded)requestAnimationFrame(()=>chart?.resize());else if(focus)el('[data-analysis-action="close"]').focus({preventScroll:true});}
      else{feed.setActive(false);stopChart();if(focus&&!embedded)trigger?.focus({preventScroll:true});}
    }
    async function paint(d){
      if(!active||!open)return;
      if(!window.echarts){if(chartLoading||chartError)return;chartLoading=true;try{await window.SpikeModules.ensure('signal-charts');chartError='';}catch{chartError='曲线暂未加载，点击刷新统计重试';}finally{chartLoading=false;}if(active&&open)render();return;}
      if(lastChartData===d&&chart)return;
      chart??=window.echarts.init(el('.rp-equity-chart'),null,{renderer:'canvas'});chart.setOption(chartOptions(d,document.documentElement.dataset.theme==='dark'),true);lastChartData=d;
    }
    function render(){
      if(!open)return;
      el('[data-analysis-title]').textContent='统计分析 · '+(trackNames[track]||track);
      const {data,error,busy}=feed?.getState()||{};
      el('[data-analysis-track]').value=track;
      panel.querySelectorAll('[data-analysis-days]').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.analysisDays)===days)));
      el('.rp-analysis-status').textContent=error?`${error}${data?' · 保留上次统计':''}`:data?`${time(data.start_ms)} 至 ${time(data.now_ms)} · ${busy?'同步中':'每 10 秒同步'}`:'正在读取完整账本…';
      el('[data-analysis-action="refresh"]').disabled=busy;
      el('.rp-analysis-body').hidden=!data;
      if(!data)return;
      const s=data.summary,c=data.coverage,key=JSON.stringify([s,c,data.by_side,data.by_symbol,data.by_reason,data.paired_wick]);
      if(signature!==key){el('.rp-analysis-grid').innerHTML=metricsHTML(s,data.track);el('.rp-analysis-breakdowns').innerHTML=breakdownHTML(data);signature=key;}
      const warning=coverageNote(c);
      el('.rp-analysis-warning').hidden=!warning;el('.rp-analysis-warning').textContent=warning;
      el('.rp-curve-note').textContent=chartError||curveNote(data);
      el('.rp-equity-chart').setAttribute('aria-label',`已实现资金曲线，从 ${num(s.period_start_equity)} 到 ${num(data.curve.at(-1)?.equity)} USDT`);
      paint(data);
    }
    panel.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.analysisDays!==undefined){const n=Number(b.dataset.analysisDays);if(n!==days){days=n;newFeed();}}if(b.dataset.analysisAction==='close'){if(embedded)onClose?.();else setOpen(false);}if(b.dataset.analysisAction==='refresh'){chartError='';feed.refresh();}});
    el('[data-analysis-track]').addEventListener('change',e=>onTrack(e.target.value));
    panel.addEventListener('keydown',e=>{if(!embedded&&e.key==='Escape'&&open&&!e.defaultPrevented&&!document.querySelector('dialog[open], [popover]:popover-open')){e.preventDefault();e.stopPropagation();setOpen(false);}});
    new ResizeObserver(()=>{if(open&&el('.rp-equity-chart')?.clientWidth>0)chart?.resize();}).observe(el('.rp-equity-chart'));
    new MutationObserver(()=>{lastChartData=null;if(active&&open)render();}).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
    newFeed();setOpen(false,false);
    return {setOpen,toggle:()=>setOpen(!open),setTrack(value){if(value!==track){track=value;newFeed();}},refresh:()=>feed.refresh(),setActive(value){active=value;if(!value){sheet.reset();stopChart();}feed.setActive(value&&open);if(value)render();}};
  }
  window.SpikeReclaimAnalytics={...api,create};
})();
