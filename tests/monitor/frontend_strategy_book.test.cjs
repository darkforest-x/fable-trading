'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const ui=require('../../yoyo/monitor/static/reclaim-strategy-book.js');
const data=require('../../yoyo/monitor/static/strategy-booklet/research.json');
const paper=require('../../yoyo/monitor/static/monday-reclaim-paper.js');
function ruleSnapshot(){
 const d={model:{threshold:.22621664169752762},breakeven_offset_bp:17,tracks:{},v3:{min_score:.5},spike:{min_score:.5},v3lock:{breakeven_offset_bp:50},allin3:{min_score:.6},'live-allin3':{min_score:.6}};
 for(const t of paper.TRACKS){d.tracks[t]={confirm_minutes:t==='5'?5:60};if(t.startsWith('live-wick'))d[t]={min_score:.5};}
 d['live-wick6x3hi'].boost_from_score=.76;d['live-wick6x3hi'].boost=1.5;
 d['live-wick3x3far'].min_beyond_pct=1.5;
 d['live-breadth']={count_min:31,count_max:62,observe_minutes:30,hold_days:6};
 d['live-tl4h-combo']={risk_pct:1.5,slots:6,max_slot_notional_x:0.75,min_vol24h_usdt:5000000};
 d['live-tl4h-l3']={risk_pct:1.5,slots:6,max_slot_notional_x:0.75,min_vol24h_usdt:5000000};
 d['live-tl4h-b3']={risk_pct:1.2,slots:6,max_slot_notional_x:0.75,min_vol24h_usdt:5000000,alarm_window_h:72,burst_cap_24h:2};
 return d;
}
test('each booklet overview uses its strategy entry threshold and protection, not the shared signal gate',()=>{
 const d=ruleSnapshot();
 for(const t of paper.TRACKS.filter(t=>t!=='live-breadth'&&!paper.isTl4hTrack(t))){
  const wick=t.startsWith('live-wick'),threshold=['60','5'].includes(t)?'0.2262':['allin3','live-allin3'].includes(t)?'0.6':'0.5';
  const html=ui.overviewHTML(d,t);
  assert.ok(html.includes(`<small>入场分门槛</small><b>≥ ${threshold}</b>`),t);
  assert.ok(html.includes(`<small>${t==='v3lock'?'利润锁':'保护偏移'}</small><b>${wick?'0':t==='v3lock'?'+0.5':'+0.17'}%</b>`),t);
  if(wick)assert.doesNotMatch(html,/0\.2262|0\.17%|≥ 0\.76/);
 }
 d['live-wick6x3hi'].min_score=.55;
 assert.match(ui.overviewHTML(d,'live-wick6x3hi'),/≥ 0\.55/,'read the API value rather than hardcode 0.5');
 // live-breadth has no entry score or 1.618 protection: its facts are the coin band, observation and holding period.
 const breadth=ui.overviewHTML(d,'live-breadth');
 assert.match(breadth,/<small>信号<\/small><b>31–62 <small>个币 \/ 5分钟<\/small><\/b>/);
 assert.match(breadth,/<b>30 <small>分钟零新增<\/small><\/b>/);assert.match(breadth,/<b>6 <small>天<\/small><\/b>/);
 assert.doesNotMatch(breadth,/入场分门槛|保护偏移|0\.2262/);
 // live-tl4h-combo / live-tl4h-l3 have equal-risk sizing, slot cap and 24h liquidity gate instead of score gates.
 assert.match(ui.overviewHTML(d,'live-tl4h-b3'),/<small>单笔风险<\/small><b>1\.2% <small>等风险定仓<\/small><\/b>/);
 for(const t of ['live-tl4h-combo','live-tl4h-l3']){
  const html=ui.overviewHTML(d,t);
  assert.match(html,/<small>单笔风险<\/small><b>1\.5% <small>等风险定仓<\/small><\/b>/);
  assert.match(html,/<small>并发槽位<\/small><b>6 <small>槽 · 上限 0\.75x<\/small><\/b>/);
  assert.match(html,/<small>流动性门槛<\/small><b>≥ 500 <small>万U \/ 24h<\/small><\/b>/);
  assert.doesNotMatch(html,/入场分门槛|保护偏移|0\.2262/);
 }
});
test('missing live strategy configuration cannot fall back to an unrelated model gate',()=>{
 const d=ruleSnapshot();
 for(const t of paper.TRACKS.filter(t=>t.startsWith('live-')&&t!=='live-breadth'&&!paper.isTl4hTrack(t))){
  delete d[t];const html=ui.overviewHTML(d,t);
  assert.match(html,/<small>入场分门槛<\/small><b>≥ —<\/b>/);
  assert.doesNotMatch(html,/0\.2262/);
 }
 assert.match(ui.overviewHTML(null,'live-wick6x3hi'),/策略规则尚未读取/);
 delete d['live-breadth'];const breadth=ui.overviewHTML(d,'live-breadth');
 assert.match(breadth,/策略规则尚未读取/);assert.match(breadth,/<b>—–— <small>个币/);assert.doesNotMatch(breadth,/0\.2262/);
 for(const t of ['live-tl4h-combo','live-tl4h-l3','live-tl4h-b3']){
  delete d[t];const html=ui.overviewHTML(d,t);
  assert.match(html,/策略规则尚未读取/);assert.match(html,/<b>—% <small>等风险定仓/);assert.doesNotMatch(html,/0\.2262/);
 }
});
test('wick flow protects at 1.618 without an entry-price offset while pre-touch scoring stays distinct',()=>{
 for(const t of paper.TRACKS.filter(t=>t.startsWith('live-wick'))){
  const html=ui.flowHTML(t);assert.match(html,/触价5m收盘时评分/);
  assert.match(html,/以 1\.618 判断是否收回/);assert.match(html,/止损移到 1\.618，不加偏移/);
  assert.doesNotMatch(html,/越过保护价|多单加偏移|回记触价入场/);
 }
 assert.match(ui.flowHTML('live-allin3'),/仅使用触价前已收盘信息/);
 assert.match(ui.flowHTML('live-allin3'),/越过保护价/);
 assert.match(ui.flowHTML('spike'),/收盘后回记触价入场/);
});
test('calendar windows cross leap days and year boundaries without changing settlements',()=>{
 const point=(t,e=1000,dd=0,cash=1000)=>[Date.parse(t),e,e-1000,dd,cash];
 const h={points:[point('2023-12-15T12:00Z'),point('2024-02-29T08:00Z'),point('2024-03-15T16:00Z')]};
 const feb=ui.historyWindow(h,'month',Date.parse('2024-02-20'));
 assert.equal(feb.start,Date.parse('2024-02-01'));assert.equal(feb.end,Date.parse('2024-03-01')-1);
 const leap=ui.historyWindow(h,'day',Date.parse('2024-02-29T08:00Z'));
 assert.equal(ui.shiftHistoryWindow(h,leap,1).start,Date.parse('2024-03-01'));
 assert.equal(ui.shiftHistoryWindow(h,feb,-1).start,Date.parse('2024-01-01'));
 const first=ui.historyWindow(h,'month',h.points[0][0]),last=ui.historyWindow(h,'month');
 assert.equal(first.start,h.points[0][0]);assert.equal(last.end,h.points.at(-1)[0]);
 assert.deepEqual(ui.shiftHistoryWindow(h,first,-1),first);assert.deepEqual(ui.shiftHistoryWindow(h,last,1),last);
});
test('zoomed axes retain carried values and same-time loss before refill without rebasing drawdown',()=>{
 const t=Date.parse('2024-02-29'),h={refilled:true,points:[[t-86400000,1000,0,0,1000],[t+100,100,-900,-90,1000],[t+100,1000,-900,0,1900],[t+86400000,1100,-800,0,1900]]};
 const before=JSON.stringify(h),view=ui.historyWindow(h,'day',t),a=ui.historyAxes(h,'equity',view);
 assert.ok(a[0].min<100);assert.ok(a[0].max>1900);assert.ok(a[1].min<=-90);
 const empty={period:'custom',start:t+1000,end:t+2000},e=ui.historyAxes(h,'equity',empty);
 assert.ok(e[0].min<1000);assert.ok(e[0].max>1900);assert.equal(e[1].max,0);
 const option=ui.equityOptions(h,'returns',true,view);
 assert.equal(option.dataZoom[0].filterMode,'none');assert.equal(option.dataZoom[0].startValue,view.start);
 assert.deepEqual(option.series[1].data,h.points.map(p=>[p[0],p[3]]));assert.equal(JSON.stringify(h),before);
});
test('custom windows shift by their span and clamp at the saved history boundaries',()=>{
 const h={points:[[0,1,0,0,1],[1000,2,100,0,1]]},w={period:'custom',start:100,end:400};
 assert.deepEqual(ui.shiftHistoryWindow(h,w,-1),{period:'custom',start:0,end:300});
 assert.deepEqual(ui.shiftHistoryWindow(h,{...w,start:650,end:950},1),{period:'custom',start:700,end:1000});
});
test('all paper accounts have separate selection and accessible booklet buttons',()=>{
 const html=ui.pickerHTML(paper.TRACKS);
 for(const t of paper.TRACKS){assert.ok(html.includes(`data-strategy-select="${t}"`));assert.ok(html.includes(`data-strategy-book="${t}"`));assert.ok(html.includes(`data-strategy-backtest="${t}"`));assert.ok(data.accounts[t]);assert.doesNotThrow(()=>ui.researchHTML(data,t));}
 assert.ok(paper.TRACKS.includes('live-wick6x3mid'));
 assert.match(html,/class="rs-row-main"><b class="rs-row-title">live-breadth<\/b><span class="rs-row-sub"><em class="rs-account-tag">宽度·SOL<\/em>/);
 assert.match(html,/class="rs-row-main"><b class="rs-row-title">live-wick6x3mid<\/b><span class="rs-row-sub"><em class="rs-account-tag">浅穿中点<\/em>/);
 assert.equal((html.match(/<button /g)||[]).length,4*paper.TRACKS.length);
 for(const match of html.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g))assert.doesNotMatch(match[1],/<button/);
});
test('legacy flat ordering defaults to spike and preserves valid user order across new accounts',()=>{
 const defaults=ui.accountOrder(null,paper.TRACKS);assert.equal(defaults[0],'spike');assert.equal(defaults.length,paper.TRACKS.length);
 const saved=['v3add20','60','60','deleted'];const result=ui.accountOrder(saved,paper.TRACKS);
 assert.deepEqual(result.slice(0,3),['v3add20','60','spike']);assert.equal(new Set(result).size,paper.TRACKS.length);assert.deepEqual(saved,['v3add20','60','60','deleted']);
 assert.deepEqual(ui.accountOrder({bad:1},paper.TRACKS),defaults);
 const moved=ui.moveAccount(defaults,'v3add20',0);assert.equal(moved[0],'v3add20');assert.equal(defaults[0],'spike');
 assert.deepEqual(ui.moveAccount(defaults,'unknown',0),defaults);assert.equal(ui.moveAccount(defaults,'spike',99).at(-1),'spike');
});
test('grouped strategy defaults put live accounts outside and migrate old ordering within each group',()=>{
 const tracks=paper.TRACKS,live=tracks.filter(t=>t.startsWith('live-')),other=ui.accountOrder(null,tracks).filter(t=>!t.startsWith('live-'));
 assert.deepEqual(ui.accountLayout(null,tracks),{main:live,more:other});
 const old=['v3add20','live-wick6x3hi','spike','live-allin3','spike','removed'];
 const migrated=ui.accountLayout(null,tracks,old);
 assert.deepEqual(migrated.main.slice(0,2),['live-wick6x3hi','live-allin3']);
 assert.deepEqual(migrated.more.slice(0,2),['v3add20','spike']);
 assert.equal(new Set([...migrated.main,...migrated.more]).size,tracks.length);
 assert.deepEqual(old,['v3add20','live-wick6x3hi','spike','live-allin3','spike','removed']);
 assert.notEqual(ui.LAYOUT_KEY,ui.ORDER_KEY);
});
test('saved strategy groups preserve manual membership, empty groups and future live defaults',()=>{
 const tracks=['live-a','live-b','old','other'],saved={main:['old','old','removed'],more:['live-a','old','other']};
 assert.deepEqual(ui.accountLayout(saved,tracks),{main:['old','live-b'],more:['live-a','other']});
 assert.deepEqual(ui.accountLayout({main:[],more:tracks},tracks),{main:[],more:tracks});
 assert.deepEqual(ui.accountLayout({main:tracks,more:[]},tracks),{main:tracks,more:[]});
 assert.deepEqual(ui.accountLayout({main:'bad',more:[]},tracks),ui.accountLayout(null,tracks));
 assert.deepEqual(ui.accountLayout({main:[null,5,'old'],more:[]},tracks),{main:['old','live-a','live-b'],more:['other']});
 assert.deepEqual(saved,{main:['old','old','removed'],more:['live-a','old','other']});
});
test('cross-group strategy moves retain every account once and leave the cancel snapshot untouched',()=>{
 const initial={main:['live-a','live-b'],more:['old','other']},before=JSON.stringify(initial);
 const promoted=ui.moveAccountGroup(initial,'old','main',1);
 assert.deepEqual(promoted,{main:['live-a','old','live-b'],more:['other']});
 const demoted=ui.moveAccountGroup(promoted,'old','more',0);
 assert.deepEqual(demoted,initial);assert.equal(JSON.stringify(initial),before);
 assert.deepEqual(ui.moveAccountGroup(promoted,'old','main',99),{main:['live-a','live-b','old'],more:['other']});
 assert.deepEqual(ui.moveAccountGroup(initial,'missing','main',0),initial);
 assert.deepEqual(ui.moveAccountGroup(initial,'old','invalid',0),initial);
 const empty=ui.moveAccountGroup({main:[],more:['old']},'old','main',0);
 assert.deepEqual(empty,{main:['old'],more:[]});
});
test('picker reports complete realized P&L, preserves zero and missing states, and excludes refill cash',()=>{
 const data={equity:1150,start_equity:1000,closed:[{pnl:99999}],open:[{unrealized_bp:22222}]};
 assert.equal(ui.pnlView(paper.summary(data,'spike').pnl).text,'+150.00');
 assert.equal(ui.pnlView(paper.summary({...data,equity:980},'spike').pnl).text,'−20.00');
 assert.equal(ui.pnlView(paper.summary({...data,equity:1000},'spike').pnl).text,'0.00');
 const allin={...data,refills:[{equity_before:50,equity_after:1000}]};
 assert.equal(ui.pnlView(paper.summary(allin,'allin3').pnl).text,'−800.00');
 assert.equal(ui.pnlView(paper.summary(data,'allin3').pnl).text,'—');assert.equal(ui.pnlView(null).text,'—');
 assert.equal(ui.pnlView(-.001).text,'−<0.01');assert.match(ui.pnlView(1).title,/不含浮盈亏和补充本金/);
});
test('historical source projection preserves saved numbers and excludes broken slot sizing',()=>{
 const base=path.resolve(__dirname,'../..');
 for(const track of ['v3','v3lock']){
  const r=data.accounts[track],s=r.sources[0];assert.ok(s.selection.includes('|linear|L1'));assert.ok(!s.selection.includes('|slots|'));
  const original=JSON.parse(fs.readFileSync(path.join(base,s.path))),variant=track==='v3'?'v3_be17':'v3_be50';
  assert.equal(r.capital_rows[0][1],original.results.sizing[`${variant}|linear|L1`].y2020_2024.final_multiple);
  assert.equal(r.rows[0][3],original.results.per_trade[variant].y2020_2024.mean_bp);
 }
 assert.match(data.accounts['5'].note,/当前为盈利方向\+0.17%/);
 assert.match(data.accounts.v3add.note,/BE0/);assert.match(data.accounts.spike.note,/当前排列分用OKX/);
 assert.match(data.accounts.allin3.note,/不是未来达到目标的概率/);assert.match(data.integrity,/重复计算初始资金/);
});
test('research tables escape text and show missing values without fabricating zero',()=>{
 const html=ui.tableHTML(['<img>'],[['<script>',null,5]]);assert.match(html,/&lt;img&gt;/);assert.match(html,/&lt;script&gt;/);assert.match(html,/>—</);
 const options=ui.barOptions({labels:['A','B'],values:[null,1.5],unit:'倍'});assert.deepEqual(options.series[0].data,[null,1.5]);assert.equal(options.series[0].type,'bar');
});

test('booklet supplements render as escaped collapsible tables after the controls',()=>{
 const r={status:'s',note:'n',headers:['h'],rows:[['a']],controls:{note:'c',headers:['h'],rows:[['b']]},
  sections:[{title:'<b>t</b>',note:'<i>x</i>',headers:['k'],rows:[['v']]}]};
 const html=ui.researchHTML({accounts:{x:r},period_note:''},'x');
 assert.match(html,/<summary>&lt;b&gt;t&lt;\/b&gt;<\/summary><p class="rs-muted">&lt;i&gt;x&lt;\/i&gt;<\/p>/);
 assert.ok(html.indexOf('同条件随机入场对照')<html.indexOf('&lt;b&gt;t'));
 for(const t of ['live-wick6x3','live-wick3x3','live-wick6x3hi','live-wick3x3far','live-allin3'])
  assert.match(ui.researchHTML(data,t),/倍投暂不采用|已研究，暂不采用/);
});

test('v3add20 uses the corrected dynamic-margin study and labels historical BE0',()=>{
 const r=data.accounts.v3add20,s=r.sources[0];assert.match(s.path,/return-opt-20261027-v2/);
 const original=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../..',s.path))).results.settings;
 assert.equal(r.rows[0][1],original['v3add|frac|N20|L3'].y2020_2024.final_multiple);
 assert.equal(r.rows.at(-1)[1],original['v3add|frac|N20|L3'].from_2020.final_multiple);
 assert.equal(r.capital_rows[1][1],original['v3add|slots|N20|L3'].from_2020.final_multiple);
 assert.match(r.note,/BE0/);assert.match(r.note,/当前保护价.*0.17%/);assert.match(ui.researchHTML(data,'v3add20'),/历史资金曲线暂时无法读取/);
 assert.equal(r.charts.length,3);assert.equal(r.images,undefined);
});

test('every booklet has an account-matched continuous history with a real drawdown path',()=>{
 for(const t of paper.TRACKS){
  const h=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../yoyo/monitor/static/strategy-booklet',t+'-history.json')));
  assert.equal(ui.validateHistory(h,t),h);assert.throws(()=>ui.validateHistory(h,'wrong'));
  const html=ui.researchHTML(data,t,h);assert.match(html,/历史资金与回撤曲线/);assert.match(html,/月度/);assert.doesNotMatch(html,/历史资金曲线暂时无法读取/);
  const chart=ui.equityOptions(h,'equity');assert.equal(chart.series[0].step,'end');assert.equal(chart.series[0].smooth,false);assert.equal(chart.series[0].data.length,h.points.length);
  assert.equal(chart.series[1].data.length,h.points.length);assert.deepEqual(chart.dataZoom[0].xAxisIndex,[0,1]);
  assert.equal(chart.series[0].data.at(-1)[1],h.summary.end);
  const ret=ui.equityOptions(h,'returns');assert.equal(ret.series[0].data.at(-1)[1],h.refilled?h.summary.pnl:h.summary.return_pct);
 }
});
test('historical refills are distinct from returns and keep pre-refill lows',()=>{
 const h=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../yoyo/monitor/static/strategy-booklet/allin3-history.json')));
 assert.equal(h.refilled,true);assert.equal(h.summary.return_pct,null);assert.ok(h.summary.cash_added>0);
 assert.match(ui.historyHTML(h),/补充本金不计入交易收益/);assert.match(ui.heatmapHTML(h),/月度交易净盈亏/);
 assert.equal(ui.equityOptions(h).series[2].name,'累计净投入');assert.equal(ui.equityOptions(h,'returns').series.length,2);
 assert.ok(h.points.some((p,i)=>i&&p[0]===h.points[i-1][0]&&p[1]>h.points[i-1][1]));
});

test('month calendar reconciles every saved account/month without treating refills as profit',()=>{
 for(const track of paper.TRACKS){
  const h=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../yoyo/monitor/static/strategy-booklet',track+'-history.json')));
  let pnl=0;
  for(const [key,value] of h.monthly){
   const m=ui.monthCalendar(h,key);assert.ok(m);pnl+=m.pnl;
   assert.equal(m.returnPct,h.refilled?null:value);
   const calculated=h.refilled?m.pnl:(m.days.filter(d=>d.covered).reduce((v,d)=>v*(1+d.returnPct/100),1)-1)*100;
   assert.ok(Math.abs(calculated-value)<1e-6,`${track}/${key}: ${calculated} != ${value}`);
  }
  assert.ok(Math.abs(pnl-h.summary.pnl)<1e-6,track);
  assert.equal(ui.monthCalendar(h,'9999-12'),null);
  const markup=ui.heatmapHTML(h);
  assert.equal((markup.match(/data-history-month=/g)||[]).length,h.monthly.length);
 }
});

test('calendar uses UTC settlement dates, leap days, carried equity and explicit coverage',()=>{
 const t=s=>Date.parse(s),h={refilled:false,monthly:[['2024-02',10],['2024-03',0]],points:[
  [t('2024-02-10T10:00Z'),1000,0,0,1000],
  [t('2024-02-28T23:59Z'),1100,10,0,1000],
  [t('2024-02-29T00:00Z'),990,-1,-10,1000],
  [t('2024-02-29T00:00Z'),1100,10,0,1000],
  [t('2024-03-02T03:00Z'),1100,10,0,1000]]};
 const feb=ui.monthCalendar(h,'2024-02');assert.equal(feb.days.length,29);assert.equal(feb.offset,3);
 assert.equal(feb.previous,null);assert.equal(feb.next,'2024-03');assert.equal(feb.days[8].covered,false);
 assert.equal(feb.days[9].covered,true);assert.equal(feb.days[9].changed,false);
 assert.equal(feb.days[27].pnl,100);assert.ok(Math.abs(feb.days[27].returnPct-10)<1e-10);
 assert.equal(feb.days[28].pnl,0);assert.equal(feb.days[28].changed,true);assert.equal(feb.days[28].returnPct,0);
 const march=ui.monthCalendar(h,'2024-03');assert.equal(march.days[1].covered,true);assert.equal(march.days[2].covered,false);assert.equal(march.days[2].pnl,null);assert.equal(march.next,null);
 assert.match(ui.calendarHTML(march),/未覆盖/);assert.equal(ui.monthCalendar(h,'2024-13'),null);
});

test('same-time loss and refill remain a loss; pure cash additions never become daily profit',()=>{
 const start=Date.UTC(2024,1,1),h={refilled:true,monthly:[['2024-02',-900]],points:[
  [start,1000,0,0,1000],[start+86400000,100,-900,-90,1000],
  [start+86400000,1000,-900,0,1900],[start+172800000,1200,-900,0,2100]]};
 const m=ui.monthCalendar(h,'2024-02');assert.equal(m.pnl,-900);assert.equal(m.days[1].pnl,-900);
 assert.equal(m.days[2].pnl,0);assert.equal(m.days[2].changed,false);assert.equal(m.days[1].returnPct,null);
 const html=ui.calendarHTML(m);assert.match(html,/补充本金不计收益/);assert.doesNotMatch(html,/月收益率/);
 assert.match(html,/−900\.00/);assert.match(html,/2024-02-02 · −900\.00 USDT/);
});

const backtest=require('../../yoyo/monitor/static/strategy-backtest.js');
const flush=()=>new Promise(r=>setImmediate(r));
const dayRow=(id,pnl=1)=>({id,symbol:'AAAUSDT',side:1,entry_ms:Date.parse('2024-02-28T23:50:00Z'),exit_ms:Date.parse('2024-02-29T00:10:00Z'),pnl,return_pct:pnl});
const dayPage=(q,rows,total=rows.length,pnl=rows.reduce((v,r)=>v+r.pnl,0))=>({schema:1,...q,timezone:'UTC',source:'Binance',rows,total,pnl,has_more:q.offset+rows.length<total});
test('daily pages validate exact strategy/date, UTC boundaries and calendar amounts',()=>{
 const q={track:'spike',date:'2024-02-29',expectedPnl:1},p=dayPage({...q,offset:0},[dayRow(1)]);
 assert.equal(ui.validateDayPage(p,q,0,backtest.valid),p);
 for(const update of [{track:'60'},{date:'2024-02-28'},{timezone:'Asia/Shanghai'},{pnl:2},{rows:[dayRow(1),dayRow(1)],total:2},{rows:[{...dayRow(1),exit_ms:Date.parse('2024-03-01T00:00:00Z')}]},{rows:[],total:1,has_more:true}])assert.throws(()=>ui.validateDayPage({...p,...update},q,0,backtest.valid));
 const html=ui.dayTradeHTML({...dayRow(351),entry_rules:{score:.659222}});
 assert.match(html,/data-day-trade="351"/);assert.match(html,/2024-02-28 23:50/);assert.match(html,/2024-02-29 00:10/);assert.match(html,/0.6592/);assert.match(html,/历史K线/);
 assert.match(ui.dayTradesHTML({date:q.date,expectedPnl:0,data:{total:0},rows:[],busy:false,error:''}),/当天无结算交易/);
 assert.match(ui.dayTradesHTML({date:q.date,expectedPnl:0,data:null,rows:[],busy:false,error:'offline'}),/重试读取/);
});
test('late day reads cannot overwrite a different date or reopen a dismissed calendar',async()=>{
 const requests=[];const m=ui.createDayModel({validRow:backtest.valid,read:q=>new Promise(resolve=>requests.push({q,resolve}))});
 m.select('spike','2024-02-29',1);await flush();m.select('60','2024-03-01',0);await flush();
 requests[0].resolve(dayPage(requests[0].q,[dayRow(1)]));await flush();assert.equal(m.getState().data,null);
 requests[1].resolve(dayPage(requests[1].q,[]));await flush();assert.equal(m.getState().date,'2024-03-01');assert.equal(m.getState().data.total,0);
 m.select('spike','2024-02-29',1);await flush();m.pause();requests[2].resolve(dayPage(requests[2].q,[dayRow(1)]));await flush();assert.equal(m.getState().data,null);
});
test('day pagination retains rows on failure, retries the same offset and reconciles full total',async()=>{
 const req=[];const m=ui.createDayModel({validRow:backtest.valid,read:q=>new Promise((resolve,reject)=>req.push({q,resolve,reject}))});
 m.select('spike','2024-02-29',1);await flush();req[0].resolve(dayPage(req[0].q,[dayRow(1,2)],2,1));await flush();
 m.load();await flush();assert.equal(req[1].q.offset,1);req[1].reject(Error('offline'));await flush();assert.equal(m.getState().rows.length,1);
 m.load();await flush();assert.equal(req[2].q.offset,1);req[2].resolve(dayPage(req[2].q,[dayRow(2,-1)],2,1));await flush();assert.equal(m.getState().rows.length,2);assert.equal(m.getState().error,'');
 m.select('spike','2024-02-29',1);await flush();req[3].resolve(dayPage(req[3].q,[dayRow(1,2)],1,1));await flush();assert.match(m.getState().error,/合计不一致/);assert.equal(m.getState().rows.length,0);
});

test('cloud monthly NAV includes the hour ending at midnight and keeps intrahour drawdown', () => {
  const track = 'live-cloud-v17';
  const h = ui.validateHistory(require('../../yoyo/monitor/static/strategy-booklet/live-cloud-v17-history.json'), track);
  const october = ui.monthCalendar(h, '2024-10');
  const closeAt = time => h.points.findLast(p => p[0] <= time)[1];
  const start = closeAt(Date.UTC(2024, 9, 1));
  const end = closeAt(Date.UTC(2024, 10, 1));
  assert.ok(Math.abs(october.pnl - (end - start)) < 0.00001);
  assert.ok(Math.abs(october.returnPct - (end / start - 1) * 100) < 0.00001);
  assert.equal(october.days[3].endNav, closeAt(Date.UTC(2024, 9, 5)));
  assert.ok(Math.abs(h.summary.max_drawdown_pct + Math.min(...h.points.map(p=>p[3]))) < 0.000001);
  assert.equal(ui.equityOptions(h).series[0].name, '盯市净值');
  assert.doesNotMatch(ui.calendarHTML(october), /已实现盈亏|不含浮盈亏/);
});

test('cloud settlement list reconciles its closed trades separately from that day’s marked NAV',async()=>{
 const m=ui.createDayModel({validRow:backtest.valid,read:q=>({...dayPage(q,[dayRow(1,-9)],1,-9),source:'OKX'})});
 await m.select('live-cloud-v17','2024-02-29',42);
 const s=m.getState();assert.equal(s.error,'');assert.equal(s.data.pnl,-9);
 const detail=ui.dayTradesHTML({...s,endNav:1042});assert.match(detail,/净值变动/);assert.match(detail,/\+42.00/);
 assert.match(detail,/−9.00/);assert.match(detail,/data-day-trade="1"/);
});

test('live-tl4h-combo and live-tl4h-l3 booklets, paper rows and backtest helpers reconcile cleanly',()=>{
 for(const t of ['live-tl4h-combo','live-tl4h-l3']){
  const h=ui.validateHistory(require(`../../yoyo/monitor/static/strategy-booklet/${t}-history.json`),t);
  assert.ok(h.summary.trades>=400);
  assert.equal(h.summary.start,1000);
  assert.match(ui.flowHTML(t),/4H 主下降压力线/);
  assert.match(ui.researchHTML(data,t,h),/同条件随机入场对照/);
 }
 const sig={id:93600001,symbol:'SOL-USDT-SWAP',side:1,tag:'L3',candle_ms:1730000000000,entry:150,stop:145,stop_pct:3.33,vol24h_usdt:82000000,btc_bull:true,own_bull:true,status:'qualified',reason:null,taken:1,tl4h:true};
 const pos={id:93600002,track:9360,tl4h:true,symbol:'ETH-USDT-SWAP',side:-1,tag:'S1',entry:3200,backstop:3360,stop_pct:5.0,target:2400,fill_ms:1730000000000,decision_ms:1731209600000,stage:'holding',taken:1,notional:600,margin_usdt:200,mark:3100,unrealized_bp:312.5,unrealized_pnl:18.75};
 const sigRow=paper.rowHTML(sig,{track:'live-tl4h-combo',tab:'events',symbol:'',period:'1H'},1730003600000);
 assert.match(sigRow,/L3 · 做多/);assert.match(sigRow,/已达标/);assert.doesNotMatch(sigRow,/排列 —/);
 const sigDetail=paper.detailHTML(sig,{track:'live-tl4h-combo',tab:'events',period:'1H'},1730003600000);
 assert.match(sigDetail,/8,200 万 USDT/);assert.match(sigDetail,/绿云多头/);
 const posRow=paper.rowHTML(pos,{track:'live-tl4h-combo',tab:'open',trade:'',period:'4H'},1730003600000);
 assert.match(posRow,/S1 · 做空/);assert.match(posRow,/\+3\.13%/);
 const posDetail=paper.detailHTML(pos,{track:'live-tl4h-combo',tab:'open',period:'4H'},1730003600000);
 assert.match(posDetail,/5R 限价止盈/);assert.match(posDetail,/2,400/);assert.doesNotMatch(posDetail,/1\.618 入场价/);
 const btRow={id:12,symbol:'SOLUSDT',side:-1,tag:'S1',entry_ms:1730000000000,exit_ms:1730100000000,pnl:120,return_pct:15.2,entry_rules:{status:'saved',kind:'tl4h_s1',tag:'S1',stop_pct:4.2,net_r:4.88,exit_label:'5R止盈'},fills:{entry_price:160,exit_price:126.4,stop_price:166.72,target_price:126.4,entry_start_ms:1730000000000,entry_end_ms:1730000000000,exit_start_ms:1730096400000,exit_end_ms:1730100000000}};
 assert.equal(backtest.periodFor(btRow,'15m'),'4H');
 assert.equal(backtest.periodFor(btRow,'1H'),'1H');
 assert.match(backtest.summaryHTML(btRow),/OKX/);assert.match(backtest.summaryHTML(btRow),/5R目标/);
 assert.match(backtest.rulesHTML(btRow),/S1 做空 · 4H收回/);
 const tlDayQuery={track:'live-tl4h-combo',date:'2024-02-29',expectedPnl:120};
 const tlDayRow={...dayRow(12,120),side:-1,entry_rules:{kind:'tl4h_s1'}};
 const tlDayRes={...dayPage({...tlDayQuery,offset:0},[tlDayRow],1,120),source:'OKX'};
 assert.equal(ui.validateDayPage(tlDayRes,tlDayQuery,0,backtest.valid),tlDayRes);
 assert.match(ui.dayTradeHTML(tlDayRow),/S1 4H收回/);

 // Verify live-tl4h-b3 booklet, status badges, rulesHTML and dayPage reconciliation
 const hb3=ui.validateHistory(require('../../yoyo/monitor/static/strategy-booklet/live-tl4h-b3-history.json'),'live-tl4h-b3');
 assert.equal(hb3.summary.trades,209);
 assert.equal(hb3.summary.start,1000);
 assert.match(ui.flowHTML('live-tl4h-b3'),/72 小时/);
 assert.match(ui.researchHTML(data,'live-tl4h-b3',hb3),/三重基准对照/);
 const b3SigNoAlarm={id:95600001,symbol:'AAPL-USDT-SWAP',side:1,tag:'B3',candle_ms:1730000000000,entry:200,stop:180,stop_pct:10.0,vol24h_usdt:60000000,btc_bull:true,own_bull:false,status:'no_recent_alarm',reason:'no_recent_alarm',taken:0,tl4h:true};
 assert.match(paper.rowHTML(b3SigNoAlarm,{track:'live-tl4h-b3',tab:'events',symbol:'',period:'1H'},1730003600000),/72h内无急跌报警/);
 const btB3={id:7,symbol:'SOLUSDT',side:1,tag:'B3',entry_ms:1730000000000,exit_ms:1730100000000,pnl:45,return_pct:6.2,entry_rules:{status:'saved',kind:'tl4h_b3',tag:'B3',stop_pct:4.8,net_r:1.85,exit_label:'1H云带翻红平仓'},fills:{entry_price:160,exit_price:174,stop_price:152.32,target_price:null,entry_start_ms:1729996400000,entry_end_ms:1730000000000,exit_start_ms:1730100000000,exit_end_ms:1730100000000}};
 assert.match(backtest.rulesHTML(btB3),/B3 三步共振 · 1H突破/);
 const b3DayQuery={track:'live-tl4h-b3',date:'2024-02-29',expectedPnl:45};
 const b3DayRow={...dayRow(7,45),side:1,entry_rules:{kind:'tl4h_b3'}};
 const b3DayRes={...dayPage({...b3DayQuery,offset:0},[b3DayRow],1,45),source:'OKX'};
 assert.equal(ui.validateDayPage(b3DayRes,b3DayQuery,0,backtest.valid),b3DayRes);
 assert.match(ui.dayTradeHTML(b3DayRow),/B3 三步共振/);
});
