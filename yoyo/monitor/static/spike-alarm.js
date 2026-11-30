/* Global notify-only alarm. Contract: spike_alert.py; Stitch b8f0df9af24b482c874dc308a5bd50dd.
 * One EventSource per document; no request polling. Audio requires a user gesture.
 * MDN: Server-sent_events/Using_server-sent_events, HTMLDialogElement/showModal,
 * Web_Audio_API/Best_practices. Six-hour expiry uses server time + monotonic elapsed time.
 * History (owner 2026-11-05 "连历史消息都没有"): GET /api/spike-alerts (last 50 rows, already served) is read
 * only when the settings panel opens and again when the stream version changes while it is open; never polled.
 * A ledger deep link may add `?alert_id=ID`; `selected` is kept separate from the recent-history count.
 * Owner 2026-11-09 ("底线是25个，但是显示的应该是完整的，有多少显示多少"): `n`/`symbols` are the complete alert (trigger
 * coins plus same-side touches until the cooldown ends); `trigger_n`/`trigger_symbols` are the firing moment. Older
 * servers send neither, so both stay optional and default to the complete values.
 */
(() => {
  'use strict';
  const ACTIVE_MS=6*60*60*1000;
  const timestamp=v=>Number.isSafeInteger(v)&&v>0&&v<=8640000000000000;
  const SYMBOL=/^[A-Z0-9]{1,32}-USDT-SWAP$/;
  // Firing-moment fields: absent (older server) or a subset of the complete alert.
  const triggerOk=a=>(a.trigger_n==null||Number.isSafeInteger(a.trigger_n)&&a.trigger_n>=1&&a.trigger_n<=a.n)&&
    (a.trigger_symbols==null||Array.isArray(a.trigger_symbols)&&a.trigger_symbols.length<=a.n&&a.trigger_symbols.every(s=>typeof s==='string'&&SYMBOL.test(s)));
  const triggerN=a=>Number.isSafeInteger(a?.trigger_n)?a.trigger_n:a?.n;
  function packet(value){
    if(!value||!timestamp(value.now_ms)||!Number.isInteger(value.version)||!Array.isArray(value.active)||value.active.length>50)throw Error('invalid_alert_packet');
    const ids=new Set();
    for(const a of value.active){
      if(!a||!Number.isSafeInteger(a.id)||a.id<=0||ids.has(a.id)||!['lower','upper'].includes(a.side)||!Number.isSafeInteger(a.n)||a.n<1||
        ![a.first_ms,a.last_ms,a.created_ms].every(timestamp)||a.first_ms>a.last_ms||a.ack_ms!=null||![0,1,false,true].includes(a.test)||
        !Array.isArray(a.symbols)||a.symbols.length!==a.n||a.n>1000||!a.symbols.every(s=>typeof s==='string'&&SYMBOL.test(s))||!triggerOk(a))throw Error('invalid_alert_row');
      ids.add(a.id);
    }
    return value;
  }
  const DELIVERY=new Set(['pending','no_channel','sent','failed','unknown','test']);
  function detailMap(raw,allowed){
    if(!raw||typeof raw!=='object'||Array.isArray(raw))return {};
    const out={};
    for(const [sym,item] of Object.entries(raw)){
      if(!SYMBOL.test(sym)||!allowed.has(sym)||!item||typeof item!=='object'||Array.isArray(item))continue;
      const level=typeof item.level==='number'&&Number.isFinite(item.level)&&item.level>0?item.level:null;
      const price=typeof item.price==='number'&&Number.isFinite(item.price)&&item.price>0?item.price:null;
      const observed_ms=timestamp(item.observed_ms)?item.observed_ms:null;
      const candle_ms=timestamp(item.candle_ms)?item.candle_ms:null;
      const score=typeof item.score==='number'&&Number.isFinite(item.score)?item.score:null;
      const score_basis=typeof item.score_basis==='string'&&['touch_close','pre_touch'].includes(item.score_basis)?item.score_basis:null;
      if(level!==null||price!==null||observed_ms!==null||candle_ms!==null||score!==null){
        const entry={level,price,observed_ms,candle_ms};
        if(score!==null){entry.score=score;if(score_basis)entry.score_basis=score_basis;}
        out[sym]=entry;
      }
    }
    return out;
  }
  function normalizeHistoryAlert(a){
    if(!a||!Number.isSafeInteger(a.id)||a.id<=0||!['lower','upper'].includes(a.side)||!Number.isSafeInteger(a.n)||a.n<1||
      ![a.first_ms,a.last_ms,a.created_ms].every(timestamp)||!(a.ack_ms==null||timestamp(a.ack_ms))||![0,1,false,true].includes(a.test)||
      !Array.isArray(a.symbols)||a.symbols.length>1000||!a.symbols.every(s=>typeof s==='string'&&SYMBOL.test(s))||!triggerOk(a))throw Error('invalid_history_row');
    const trigger_symbols=Array.isArray(a.trigger_symbols)?a.trigger_symbols.slice():null;
    return {id:a.id,side:a.side,n:a.n,symbols:a.symbols.slice(),trigger_n:triggerN(a),trigger_symbols,
      member_details:detailMap(a.member_details,new Set(a.symbols)),complete:a.complete!==false,
      follow_end_ms:timestamp(a.follow_end_ms)?a.follow_end_ms:null,
      first_ms:a.first_ms,last_ms:a.last_ms,created_ms:a.created_ms,ack_ms:a.ack_ms??null,
      test:Boolean(a.test),active:a.active===true,telegram:DELIVERY.has(a.telegram)?a.telegram:'unknown',bark:DELIVERY.has(a.bark)?a.bark:'unknown'};
  }
  function historyPacket(value){
    const int=v=>Number.isSafeInteger(v)&&v>=0;
    if(!value||!timestamp(value.now_ms)||!int(value.threshold)||!int(value.window_minutes)||!int(value.cooldown_minutes)||
      !value.channels||typeof value.channels!=='object'||!Array.isArray(value.alerts)||value.alerts.length>200)throw Error('invalid_history');
    const ids=new Set(),alerts=[];
    for(const a of value.alerts){
      const row=normalizeHistoryAlert(a);if(ids.has(row.id))throw Error('invalid_history_row');
      ids.add(row.id);alerts.push(row);
    }
    alerts.sort((a,b)=>b.created_ms-a.created_ms||b.id-a.id);
    const selected=value.selected==null?null:normalizeHistoryAlert(value.selected);
    return {now_ms:value.now_ms,threshold:value.threshold,window_minutes:value.window_minutes,cooldown_minutes:value.cooldown_minutes,
      channels:{telegram:value.channels.telegram===true,bark:value.channels.bark===true},workerAlive:value.worker_alive===true,notifyOnly:value.notify_only!==false,alerts,selected};
  }
  function historyLoader({request=(url,opts)=>fetch(url,opts),later=setTimeout,cancel=clearTimeout,change=()=>{}}={}){
    let data=null,loading=false,error='',selectedError='',current=null,token=0;
    const state=()=>({data,loading,error,selectedError});
    async function load(id=null){
      let selectedId=null;
      if(id!=null){
        selectedId=typeof id==='number'?id:(typeof id==='string'&&/^\d+$/.test(id)?Number(id):NaN);
        if(!Number.isSafeInteger(selectedId)||selectedId<=0){error='';selectedError='报警编号无效。';loading=false;change(state());return false;}
      }
      current?.abort();const c=new AbortController(),mine=++token;current=c;loading=true;error='';selectedError='';change(state());
      const timeout=later(()=>c.abort(),12000);
      try{
        const url=selectedId==null?'/api/spike-alerts':'/api/spike-alerts?alert_id='+encodeURIComponent(selectedId);
        const r=await request(url,{credentials:'same-origin',cache:'no-store',signal:c.signal});
        if(!r.ok)throw Error('request_failed');const v=historyPacket(await r.json());
        if(mine!==token)return false;data=v;
        selectedError=selectedId!=null&&(!v.selected||v.selected.id!==selectedId||v.selected.test)?'找不到这条真实报警记录。':'';
        return !selectedError;
      }catch(_){if(mine===token){error='历史记录读取失败，请重试。';selectedError='';}return false;}
      finally{cancel(timeout);if(mine===token){loading=false;current=null;change(state());}}
    }
    function abort(){token++;current?.abort();current=null;if(loading){loading=false;change(state());}}
    return {state,load,abort};
  }
  // Alert replay reuses /api/monday-fib/trade-candles (OKX closed bars, alert-week Monday range).
  // The chart shows 12 bars before the first touch and up to REPLAY_AFTER+13 bars after the last one.
  const REPLAY_PERIODS={'5m':300000,'15m':900000,'1H':3600000,'4H':14400000},DESK_PERIODS={'1m':60000,'5m':300000,'15m':900000,'1H':3600000},REPLAY_AFTER=96;
  function replayWindow(alert,period,nowMs){
    const step=REPLAY_PERIODS[period];
    if(!step||!alert||![alert.first_ms,alert.last_ms,nowMs].every(timestamp)||alert.first_ms>alert.last_ms)return null;
    const closed=Math.floor(nowMs/step)*step-step,ready=Math.floor(alert.last_ms/step)*step<=closed;
    return {fill_ms:alert.first_ms,exit_ms:ready?Math.max(alert.last_ms,Math.min(alert.last_ms+REPLAY_AFTER*step,closed)):alert.last_ms,ready};
  }
  function replayCoins(alert){
    if(!alert||alert.test)return [];
    const coins=alert.symbols.filter(s=>/^[A-Z0-9]{1,32}-USDT-SWAP$/.test(s));
    return [...CONTROLS.filter(s=>!coins.includes(s)),...coins];
  }
  // Owner 2026-11-05: every alarm ray is RAY_BARS candles long on every period (counted in bars, not time),
  // measured from the owner's 5m example. Majors get a scrollable year with all alarms marked.
  const RAY_BARS=72,MAJORS=new Set(['BTC-USDT-SWAP','ETH-USDT-SWAP','SOL-USDT-SWAP','XRP-USDT-SWAP','DOGE-USDT-SWAP','BNB-USDT-SWAP']),CONTROLS=['BTC-USDT-SWAP','ETH-USDT-SWAP'];
  function alertTimeline(live,replayed){
    const real=(live||[]).filter(a=>!a.test).map(a=>({...a,live:true}));
    const start=real.length?Math.min(...real.map(a=>a.first_ms)):Infinity;
    const old=(replayed||[]).filter(r=>timestamp(r.ms)&&['lower','upper'].includes(r.side)&&r.ms<start)
      .map(r=>({id:'r'+r.ms,side:r.side,n:25,first_ms:r.ms,last_ms:r.ms,symbols:[],test:false,live:false}));
    return [...old,...real].sort((a,b)=>a.last_ms-b.last_ms);
  }
  function rayItems(rows,alerts,step,selected){
    if(!rows?.length||!step)return [];
    const index=new Map(rows.map((r,i)=>[r.time,i])),out=[];
    for(const a of alerts){
      const i=index.get(Math.floor(a.last_ms/step)*step/1000);if(i==null)continue;
      out.push({id:a.id,ms:a.last_ms,side:a.side,live:a.live!==false,selected:a.id===selected,time:rows[i].time,price:rows[i].close,from:i,to:Math.min(i+RAY_BARS,rows.length-1)});
    }
    return out.sort((a,b)=>a.time-b.time);
  }
  class AlertRays {
    constructor(owner){this.owner=owner;this.items=[];this.view={zOrder:()=>'top',renderer:()=>({draw:target=>this.paint(target)})};}
    attached({requestUpdate}){this.requestUpdate=requestUpdate;}detached(){this.requestUpdate=null;}
    paneViews(){return [this.view];}updateAllViews(){}
    paint(target){
      const o=this.owner,scale=o.chart?.timeScale();if(!scale||!this.items.length)return;
      target.useMediaCoordinateSpace(({context:ctx,mediaSize:m})=>{
        ctx.save();ctx.beginPath();ctx.rect(0,0,m.width,m.height);ctx.clip();
        for(const it of this.items){
          const y=o.series.priceToCoordinate(it.price),a=scale.logicalToCoordinate(it.from),b=scale.logicalToCoordinate(it.to);
          if(y==null||a==null||b==null||b<0||a>m.width)continue;
          ctx.strokeStyle=it.color||(it.live?'#e11d48':'#c2677c');ctx.globalAlpha=it.selected?.95:it.live?.7:.7;ctx.lineWidth=it.selected?2.2:1.4;ctx.setLineDash(it.live?[]:[5,4]);
          ctx.beginPath();ctx.moveTo(a,y);ctx.lineTo(b,y);ctx.stroke();
        }
        ctx.restore();
      });
    }
  }
  function alertStatus(a){return a.ack_ms!=null?'acked':a.active?'pending':'expired';}
  function create({source=url=>new EventSource(url),request=(url,opts)=>fetch(url,opts),clock=()=>performance.now(),later=setTimeout,cancel=clearTimeout,change=()=>{}}={}){
    let stream=null,running=false,connection='connecting',alerts=[],selected=null,serverNow=0,received=0,expiry=null,generation=0,testPending=false,testError='',snapshots=0;
    const acknowledged=new Set(),pending=new Map(),errors=new Map();
    const now=()=>serverNow+Math.max(0,clock()-received);
    const state=()=>({running,connection,alerts:[...alerts],selected,ackPending:pending.has(selected),ackError:errors.get(selected)||'',testPending,testError,snapshots});
    const emit=()=>change(state());
    function prune(){
      cancel(expiry);expiry=null;
      alerts=alerts.filter(a=>!acknowledged.has(a.id)&&now()-a.created_ms<=ACTIVE_MS);
      if(!alerts.some(a=>a.id===selected))selected=alerts[0]?.id??null;
      if(running&&alerts.length)expiry=later(()=>{prune();emit();},Math.max(1,Math.min(...alerts.map(a=>a.created_ms+ACTIVE_MS-now()+1))));
    }
    function start(){
      if(running)return;running=true;connection='connecting';prune();emit();
      try{
        const current=source('/api/spike-alerts/stream');stream=current;
        current.addEventListener('alerts',event=>{
          if(stream!==current)return;
          try{
            const v=packet(JSON.parse(event.data));serverNow=v.now_ms;received=clock();snapshots++;
            // A server restart resets version; every connection carries a full authoritative snapshot.
            alerts=v.active.slice().sort((a,b)=>a.created_ms-b.created_ms||a.id-b.id);connection='live';testError='';prune();emit();
          }catch(_){connection='invalid';emit();}
        });
        current.onerror=()=>{if(stream===current){connection=current.readyState===2?'offline':'reconnecting';emit();}};
      }catch(_){connection='unsupported';emit();}
    }
    function stop(){
      running=false;generation++;stream?.close();stream=null;cancel(expiry);expiry=null;
      for(const c of pending.values())c.abort();pending.clear();testPending=false;connection='offline';emit();
    }
    async function post(url,action,controller){
      const timeout=later(()=>controller.abort(),12000);
      try{const r=await request(url,{method:'POST',headers:{'x-spike-action':action},credentials:'same-origin',cache:'no-store',signal:controller.signal});if(!r.ok)throw Error('request_failed');return await r.json();}
      finally{cancel(timeout);}
    }
    async function acknowledge(id=selected){
      if(!alerts.some(a=>a.id===id)||pending.has(id))return false;
      const c=new AbortController(),token=generation;pending.set(id,c);errors.delete(id);emit();
      try{
        const v=await post('/api/spike-alerts/'+id+'/ack','ack-spike-alert',c);
        if(token!==generation)return false;
        if(v.id!==id||!Number.isFinite(v.ack_ms))throw Error('invalid_ack');
        acknowledged.add(id);prune();return true;
      }catch(_){if(token===generation)errors.set(id,'确认未成功，请重试。');return false;}
      finally{if(token===generation){pending.delete(id);emit();}}
    }
    async function test(){
      if(testPending||connection!=='live')return false;
      const c=new AbortController(),token=generation;testPending=true;testError='';pending.set('test',c);emit();
      try{
        const v=await post('/api/spike-alerts/test','test-spike-alert',c);
        if(!Number.isSafeInteger(v.id)||v.test!==true)throw Error('invalid_test');
        return token===generation;
      }catch(_){if(token===generation)testError='测试请求未完成，请检查连接后重试。';return false;}
      finally{if(token===generation){testPending=false;pending.delete('test');emit();}}
    }
    return {start,stop,state,acknowledge,test,now,refreshTime(){prune();emit();},select(id){if(alerts.some(a=>a.id===id)){selected=id;emit();}},reconnect(){stop();start();}};
  }
  function sound({AudioContext=globalThis.AudioContext||globalThis.webkitAudioContext,change=()=>{}}={}){
    let context=null,node=null,wanted=false,active=false,enabling=false,revision=0;
    const state=()=>!AudioContext?'unsupported':enabling?'enabling':!wanted?'off':context?.state==='running'?'on':'blocked';
    function stop(){if(node){node.stop();node.disconnect();node=null;}}
    function sync(){
      if(!active||state()!=='on')stop();
      else if(!node){
        // Two gentle tones every 2.4s, scheduled by the audio engine (no timer loop).
        const buffer=context.createBuffer(1,Math.ceil(context.sampleRate*2.4),context.sampleRate),data=buffer.getChannelData(0);
        for(let i=0;i<data.length;i++){
          const t=i/context.sampleRate,phase=t<.35?t:t>=.55&&t<.9?t-.55:-1;
          if(phase>=0){const envelope=Math.min(1,phase/.025,(.35-phase)/.06);data[i]=.12*envelope*Math.sin(2*Math.PI*(t<.35?660:880)*phase);}
        }
        node=context.createBufferSource();node.buffer=buffer;node.loop=true;node.connect(context.destination);node.start();
      }
      change(state());
    }
    async function enable(){
      if(!AudioContext||enabling)return false;
      const token=++revision;wanted=true;enabling=true;change(state());
      try{
        if(!context||context.state==='closed'){context=new AudioContext();context.onstatechange=()=>{if(!enabling)sync();};}
        await context.resume();
        if(token!==revision)return false;
        enabling=false;sync();return state()==='on';
      }catch(_){if(token===revision){enabling=false;sync();}return false;}
    }
    return {state,enable,setActive(value){active=Boolean(value);sync();},mute(){revision++;wanted=false;enabling=false;stop();context?.suspend().catch(()=>{});change(state());},stop};
  }
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const parts=(ms,opts)=>Object.fromEntries(new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',hour12:false,...opts}).formatToParts(ms).map(p=>[p.type,p.value]));
  const short=ms=>{const p=parts(ms,{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});return `${p.month}-${p.day} ${p.hour}:${p.minute}`;};
  const hms=ms=>{const p=parts(ms,{hour:'2-digit',minute:'2-digit',second:'2-digit'});return `${p.hour}:${p.minute}:${p.second}`;};
  const hm=ms=>hms(ms).slice(0,5);
  const ago=(ms,now)=>{const m=Math.max(0,Math.round((now-ms)/60000));return m<1?'刚刚':m<60?m+' 分钟前':m<1440?Math.floor(m/60)+' 小时前':Math.floor(m/1440)+' 天前';};
  const baseSymbol=s=>String(s).replace(/-(USDT|USDC)-SWAP$/,'').replace(/-USDT$/,'');
  const coin=s=>esc(baseSymbol(s));
  const at=ms=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(ms);
  // Motion 14.6.0, MIT, https://motion.dev/docs/animate. Alarm response desk (Stitch 5b0423b0 / 1e45b37d):
  // only compositor transforms/opacity animate; text never pulses. Loops: a breathing edge glow, light streaks
  // that flow with the move (down for 急跌, up for 急涨) and ripples behind the direction badge. Entry: a burst
  // from the edge and staggered panels. Everything stops on hide, acknowledgement and reduced motion.
  function sirenMotion({root,animate,reduced,hidden=()=>false}){
    let loops=[],transitions=[],loopSide='';
    const clear=list=>{for(const control of list)control?.cancel?.();};
    const enabled=()=>typeof animate==='function'&&!reduced.matches&&!hidden();
    const one=(selector,frames,options)=>{const node=root.querySelector(selector);return node?animate(node,frames,options):null;};
    function stop(){clear(loops);clear(transitions);loops=[];transitions=[];loopSide='';}
    function sync(open){
      if(!open||!enabled()){stop();return;}
      const side=root.dataset?.side||'lower';
      if(loops.length&&loopSide===side)return;
      clear(loops);loops=[];loopSide=side;
      const down=side==='lower',breathe={duration:1.8,repeat:Infinity,ease:'easeInOut'};
      loops.push(one('.sa-edge',{opacity:[.35,1,.35]},breathe));
      loops.push(one('.sa-vignette',{opacity:[.75,1,.75]},{...breathe,duration:3.2}));
      loops.push(one('.sa-scan',{opacity:[0,.9,0],transform:down?['translateY(-20vh)','translateY(50vh)','translateY(120vh)']:['translateY(120vh)','translateY(50vh)','translateY(-20vh)']},{duration:3.6,repeat:Infinity,ease:'easeInOut',repeatDelay:.8}));
      for(const [i,ring] of [...root.querySelectorAll('.sa-ripple')].entries())
        loops.push(animate(ring,{opacity:[.9,0],transform:['scale(.6)','scale(2.6)']},{duration:1.8,repeat:Infinity,delay:i*.6,ease:'easeOut'}));
      loops=loops.filter(Boolean);
    }
    function transition(kind){
      clear(transitions);transitions=[];if(!enabled())return;
      if(kind==='leave')transitions.push(animate(root,{opacity:[1,0],transform:['scale(1)','scale(.985)']},{duration:.26,ease:'easeIn'}));
      else if(kind==='enter'){
        transitions.push(animate(root,{opacity:[0,1]},{duration:.16,ease:'easeOut'}));
        transitions.push(one('.sa-burst',{opacity:[1,0],transform:['scale(.15)','scale(2.6)']},{duration:1,ease:[.16,1,.3,1]}));
        transitions.push(one('.sa-wall',{opacity:[0,1]},{duration:.28,ease:'easeOut'}));
        transitions.push(one('.sa-edge',{opacity:[1,.5]},{duration:1.2,ease:'easeOut'}));
        for(const [i,panel] of [...root.querySelectorAll('.sa-rise')].entries())
          transitions.push(animate(panel,{opacity:[0,1],transform:['translateY(26px) scale(.98)','translateY(0) scale(1)']},{duration:.55,delay:.12+i*.07,ease:[.16,1,.3,1]}));
      }else for(const panel of root.querySelectorAll('.sa-rise'))transitions.push(animate(panel,{opacity:[.5,1],transform:['translateY(8px)','translateY(0)']},{duration:.28,ease:'easeOut'}));
      transitions=transitions.filter(Boolean);
    }
    return {sync,stop,enter:()=>transition('enter'),change:()=>transition('change'),leave:()=>transition('leave')};
  }
  // Full-screen particle field for the alarm wallpaper: short glowing streaks that drift with the move
  // (down for 急跌, up for 急涨). One canvas, one requestAnimationFrame loop, stopped whenever the alarm is
  // hidden, acknowledged or reduced motion is on; surge() briefly speeds it up when a new touch arrives.
  function particleField({canvas,raf=globalThis.requestAnimationFrame,caf=globalThis.cancelAnimationFrame,random=Math.random,ratio=()=>globalThis.devicePixelRatio||1}){
    let frame=null,parts=[],dir=1,color='#34d399',boost=0,last=0,w=0,h=0;
    const ctx=canvas?.getContext?.('2d');
    function size(){const r=Math.min(2,ratio());w=canvas.clientWidth||innerWidth;h=canvas.clientHeight||innerHeight;canvas.width=Math.round(w*r);canvas.height=Math.round(h*r);ctx?.setTransform(r,0,0,r,0,0);}
    function spawn(anywhere){const len=10+random()*46;return {x:random()*w,y:anywhere?random()*h:(dir>0?-len:h+len),len,speed:40+random()*150,alpha:.15+random()*.6,width:random()<.18?2:1};}
    function step(t){
      frame=raf(step);if(!ctx)return;const dt=Math.min(.05,(t-(last||t))/1000);last=t;boost=Math.max(0,boost-dt*1.4);
      ctx.clearRect(0,0,w,h);ctx.globalCompositeOperation='lighter';ctx.strokeStyle=color;ctx.lineCap='round';
      for(const p of parts){
        p.y+=dir*p.speed*(1+boost*2.5)*dt;
        if(dir>0?p.y-p.len>h:p.y+p.len<0)Object.assign(p,spawn(false));
        ctx.globalAlpha=p.alpha*(.7+boost*.6);ctx.lineWidth=p.width;ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(p.x,p.y-dir*p.len*(1+boost));ctx.stroke();
      }
      ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over';
    }
    return {
      start({side='lower',tone}={}){
        if(!ctx||!raf)return false;dir=side==='lower'?1:-1;color=tone||color;
        if(frame===null){size();parts=Array.from({length:Math.round(Math.min(220,w*h/7000))},()=>spawn(true));last=0;frame=raf(step);}
        return true;
      },
      stop(){if(frame!==null)caf?.(frame);frame=null;ctx?.clearRect(0,0,w,h);},
      surge(){boost=1;},resize(){if(frame!==null)size();},
      get running(){return frame!==null;},get count(){return parts.length;}
    };
  }
  // Display facts for one active alert, from the stream's `live` block (spike_alert.py _live). Untrusted until here.
  function liveFacts(alert){
    const v=alert?.live,fin=x=>Number.isFinite(x)&&x>0,out={touches:[],reference:{},paper:[],window_end_ms:(alert?.last_ms||0)+30*60000};
    if(v&&typeof v==='object'){
      if(timestamp(v.window_end_ms))out.window_end_ms=v.window_end_ms;
      for(const t of Array.isArray(v.touches)?v.touches.slice(0,300):[])
        if(typeof t?.symbol==='string'&&/^[A-Z0-9]{1,32}-USDT-SWAP$/.test(t.symbol)&&fin(t.level)&&timestamp(t.candle_ms))
          out.touches.push({symbol:t.symbol,level:t.level,candle_ms:t.candle_ms,observed_ms:timestamp(t.observed_ms)?t.observed_ms:t.candle_ms,price:fin(t.price)?t.price:null});
      for(const p of Array.isArray(v.paper)?v.paper.slice(0,10):[])
        if(typeof p?.track==='string'&&/^live-[a-z0-9]{1,24}$/.test(p.track)&&Number.isInteger(p.opened)&&p.opened>=0)out.paper.push({track:p.track,opened:p.opened});
    }
    for(const s of CONTROLS){const r=v?.reference?.[s];out.reference[s]={at:fin(r?.at)?r.at:null,now:fin(r?.now)?r.now:null};}
    return out;
  }
  function deskFacts(alert,nowMs){
    const live=liveFacts(alert),d=alert.side==='lower'?1:-1,start=timestamp(alert.created_ms)?alert.created_ms:alert.last_ms;
    // 新增 = coins outside the firing set, including a late touch in the firing candle (11-09 05:55 lost one there).
    const fired=Array.isArray(alert.trigger_symbols)?new Set(alert.trigger_symbols):null;
    const isLater=t=>fired?!fired.has(t.symbol)&&t.candle_ms>=alert.first_ms:t.candle_ms>alert.last_ms;
    const flow=live.touches.map(t=>{const depth=t.price==null?null:d*(t.level-t.price)/t.level*100;return {...t,depth,outside:depth==null?null:depth>0,later:isLater(t)};})
      .sort((a,b)=>b.observed_ms-a.observed_ms||a.symbol.localeCompare(b.symbol));
    const later=flow.filter(t=>t.later),move=s=>{const r=live.reference[s];return r.at&&r.now?(r.now/r.at-1)*100:null;};
    const first=[...live.touches].sort((a,b)=>a.candle_ms-b.candle_ms||a.observed_ms-b.observed_ms)[0]?.symbol||null;
    const added=fired&&Number.isSafeInteger(alert.trigger_n)?Math.max(0,alert.n-alert.trigger_n):later.length;
    const outsideCount=flow.filter(t=>t.outside===true).length;
    const outDepths=flow.filter(t=>t.outside===true&&Number.isFinite(t.depth)).map(t=>t.depth).sort((a,b)=>a-b);
    const medianDepth=outDepths.length?(outDepths.length%2?outDepths[(outDepths.length-1)>>1]:(outDepths[outDepths.length/2-1]+outDepths[outDepths.length/2])/2):null;
    const paperOpened=live.paper.reduce((sum,p)=>sum+(Number.isInteger(p.opened)?p.opened:0),0);
    return {flow,later:added,latest:later.slice(0,3).map(t=>t.symbol),btc:move('BTC-USDT-SWAP'),eth:move('ETH-USDT-SWAP'),
      btcNow:live.reference['BTC-USDT-SWAP'].now,ethNow:live.reference['ETH-USDT-SWAP'].now,
      elapsed:Math.max(0,nowMs-start),remaining:Math.max(0,live.window_end_ms-nowMs),windowMs:Math.max(1,live.window_end_ms-alert.last_ms),
      paper:live.paper,paperOpened,outsideCount,medianDepth,first};
  }
  function filterAndSortCoins(flow,{filter='all',sort='latest'}={}){
    let list=Array.isArray(flow)?flow.slice():[];
    if(filter==='new')list=list.filter(t=>t.later);
    else if(filter==='out')list=list.filter(t=>t.outside===true);
    if(sort==='depth')list.sort((a,b)=>{
      const da=Number.isFinite(a.depth)?a.depth:-Infinity,db=Number.isFinite(b.depth)?b.depth:-Infinity;
      return db-da||b.observed_ms-a.observed_ms||a.symbol.localeCompare(b.symbol);
    });
    else if(sort==='name')list.sort((a,b)=>a.symbol.localeCompare(b.symbol));
    else list.sort((a,b)=>b.observed_ms-a.observed_ms||a.symbol.localeCompare(b.symbol));
    return list;
  }
  const priceFmtCache=new Map([1,2,3,4,6].map(d=>[d,new Intl.NumberFormat('en-US',{maximumFractionDigits:d,minimumFractionDigits:d<=2?d:0})]));
  function fmtPrice(v){
    if(!Number.isFinite(v)||v<=0)return '—';
    if(v>=1000)return priceFmtCache.get(1).format(v);
    if(v>=10)return priceFmtCache.get(2).format(v);
    if(v>=1)return priceFmtCache.get(3).format(v);
    if(v>=0.01)return priceFmtCache.get(4).format(v);
    return Number(v.toPrecision(4)).toString();
  }
  function relSec(ms,now){
    if(!timestamp(ms)||!Number.isFinite(now))return '';
    const s=Math.max(0,Math.floor((now-ms)/1000));
    if(s<5)return '刚刚';
    if(s<60)return s+'秒前';
    if(s<3600)return Math.floor(s/60)+'分前';
    return Math.floor(s/3600)+'小时前';
  }
  function nyMondayWeek(ms){
    const d=new Date(Number.isFinite(ms)?ms:Date.now());
    const p=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit',weekday:'short'}).formatToParts(d).map(x=>[x.type,x.value]));
    const offset={Mon:0,Tue:1,Wed:2,Thu:3,Fri:4,Sat:5,Sun:6}[p.weekday]??0;
    const utc=Date.UTC(Number(p.year),Number(p.month)-1,Number(p.day)-offset);
    return new Date(utc).toISOString().slice(0,10);
  }
  const bell='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M9 21h6"/></svg>';
  const chartIcon='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 3v18h18M7 14l4-4 3 3 6-6"/></svg>';
  const linkIcon='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M7 17 17 7M9 7h8v8"/></svg>';
  const speaker='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="m11 5-6 4H2v6h3l6 4zM15 8a6 6 0 0 1 0 8M18 5a10 10 0 0 1 0 14"/></svg>';
  const resetIcon='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6"/></svg>';
  const chevronUpIcon='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="m6 15 6-6 6 6"/></svg>';
  const chevronDownIcon='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>';
  function alarmLedgerURL(alert,symbol,mobile=false){
    const q=new URLSearchParams({pane:'reclaim',source:'alarm',tab:'events',ledger:'1'});
    if(alert&&!alert.test&&Number.isSafeInteger(alert.id)&&alert.id>0){
      q.set('alert_id',String(alert.id));
      if(SYMBOL.test(symbol)&&(alert.symbols.includes(symbol)||CONTROLS.includes(symbol))){
        q.set('alarm_symbol',symbol);q.set('period','5m');if(mobile)q.set('ledger','0');
      }
    }
    return '#signals?'+q;
  }
  function install(env){
    const doc=env.document;if(doc.getElementById('spike-alarm-dock'))return env.SpikeAlarm;
    const dock=doc.createElement('div');dock.id='spike-alarm-dock';dock.dataset.globalAlert='';
    dock.innerHTML=`<button type="button" class="sa-trigger" aria-label="全市场报警记录">${bell}<i class="sa-badge" aria-hidden="true"></i></button>
<section id="spike-alarm-settings" class="sa-settings" aria-labelledby="spike-alarm-settings-title" hidden>
<header class="sa-settings-head"><span class="sa-settings-icon" aria-hidden="true">${bell}</span><h2 id="spike-alarm-settings-title">报警与通知设置</h2><div class="sa-status" role="status"><i class="sa-dot" aria-hidden="true"></i><span data-sa="connection"></span><span class="sa-health" data-sa="health" hidden></span><i class="sa-spin" aria-hidden="true"></i></div></header>
<button type="button" class="sa-reconnect" data-sa-action="reconnect" hidden>重新连接</button>
<div class="sa-tabs" role="group" aria-label="报警设置分类"><button type="button" data-sa-tab="overview" aria-pressed="true">报警设置</button><button type="button" data-sa-tab="notifications" aria-pressed="false">通知渠道</button></div>
<a class="sa-book-link" data-breadth-book href="/?book=breadth-ema20#signals?pane=reclaim">全市场下轨反弹 · 策略小册 ↗</a>
<div class="sa-body">
<div class="sa-pane" data-sa-pane="overview">
<div class="sa-list"><div class="sa-row"><div class="sa-row-text"><span class="sa-row-title" id="spike-alarm-sound-title">报警声音</span><span class="sa-row-note" data-sa="sound-note"></span></div><button type="button" class="sa-switch" role="switch" aria-checked="false" aria-labelledby="spike-alarm-sound-title" data-sa-action="sound"><span></span></button></div><div class="sa-row"><div class="sa-row-text"><span class="sa-row-title" id="spike-alarm-test-title">测试报警</span><span class="sa-row-note" data-sa="test-note"></span></div><button type="button" class="sa-pill" aria-describedby="spike-alarm-test-title" data-sa-action="test">测试</button></div></div>
<p class="sa-settings-error" data-sa="test-error" role="status"></p>
<p class="sa-rule" data-sa="rules" hidden></p>
<p class="sa-last" data-sa="last"></p>
</div>
<div class="sa-pane" data-sa-pane="notifications" hidden><p class="sa-month-rule"><strong>月首周 1H 收回</strong>首次触及 1.618 的那根 1H 收盘回到轨内时提醒。</p><div class="sa-list">${['telegram','bark'].map(channel=>`<div class="sa-row"><span class="sa-row-title">${channel==='telegram'?'Telegram':'Bark'}</span><button type="button" class="sa-switch" role="switch" disabled aria-checked="false" aria-label="月首周 1H 收回 ${channel==='telegram'?'Telegram':'Bark'} 通知" data-month-channel="${channel}"><span></span></button></div>`).join('')}</div><p data-month-feedback role="status"></p><a class="sa-month-ledger" href="#signals?pane=reclaim&amp;tab=events&amp;source=cloud&amp;ledger=1">12H 云带仅记录 · 查看触价 ↗</a></div>
</div>
</section>`;
    const dialog=doc.createElement('dialog');dialog.id='spike-alarm-dialog';dialog.dataset.globalAlert='';dialog.setAttribute('aria-labelledby','spike-alarm-title');dialog.setAttribute('aria-describedby','spike-alarm-summary');
    dialog.innerHTML=`<canvas class="sa-particles" aria-hidden="true"></canvas><div class="sa-fx" aria-hidden="true"><div class="sa-tint"></div><div class="sa-scan"></div><div class="sa-vignette"></div><div class="sa-edge"></div><div class="sa-wave"></div><div class="sa-burst"></div></div>
<article class="sa-hud">
<div class="sa-top sa-rise">
  <div class="sa-top-row">
    <header class="sa-head">
      <span class="sa-dir-badge" aria-hidden="true"><i class="sa-ripple"></i><i class="sa-ripple"></i><b></b></span>
      <div class="sa-head-copy">
        <div class="sa-title-line"><h2 id="spike-alarm-title"></h2><span class="sa-live-dot" aria-hidden="true"></span><span class="sa-test" hidden>测试</span></div>
        <p class="sa-time-line"><span class="sa-time"></span><span class="sa-window-state" data-sa="window-state">30m 观察</span></p>
      </div>
    </header>
    <div class="sa-clock" role="timer" aria-label="回测窗口剩余时间">
      <svg viewBox="0 0 36 36" aria-hidden="true"><circle cx="18" cy="18" r="15.5"/><circle class="sa-window-arc" cx="18" cy="18" r="15.5" pathLength="100"/></svg>
      <div class="sa-clock-text"><b class="sa-remaining">30:00</b><small class="sa-window-total">30m 窗口</small></div>
    </div>
  </div>
  <nav class="sa-queue" aria-label="待确认报警"></nav>
  <section class="sa-stats" id="spike-alarm-summary" aria-label="报警关键指标">
    <div class="sa-metric"><span class="sa-metric-label">总触及</span><b class="sa-metric-val"><span data-kpi="within">0</span><small>币</small></b></div>
    <div class="sa-metric" data-kpi-box="later"><span class="sa-metric-label">新增</span><b class="sa-metric-val sa-accent-val" data-kpi="later">+0</b></div>
    <div class="sa-metric"><span class="sa-metric-label">BTC</span><b class="sa-metric-val" data-kpi="btc">—</b></div>
    <div class="sa-metric"><span class="sa-metric-label">ETH</span><b class="sa-metric-val" data-kpi="eth">—</b></div>
    <div class="sa-metric" data-kpi-box="paper"><span class="sa-metric-label">模拟盘</span><b class="sa-metric-val sa-paper-pill" data-kpi="paper">0 单</b></div>
  </section>
</div>
<div class="sa-main">
  <section class="sa-stage sa-rise" aria-label="交互式 K 线图">
    <div class="sa-chart-head">
      <div class="sa-chart-symbol">
        <strong data-sa="chart-coin">BTC</strong>
        <span class="sa-chart-price" data-sa="chart-price">—</span>
        <span class="sa-chart-badge" data-sa="chart-badge" hidden></span>
      </div>
      <div class="sa-chart-controls">
        <div class="sa-periods" role="group" aria-label="K 线周期">
          <button type="button" data-sa-period="1m" aria-pressed="false">1m</button>
          <button type="button" data-sa-period="5m" aria-pressed="true">5m</button>
          <button type="button" data-sa-period="15m" aria-pressed="false">15m</button>
          <button type="button" data-sa-period="1H" aria-pressed="false">1H</button>
        </div>
        <button type="button" class="sa-reset-btn" data-sa-chart-reset aria-label="复位 K 线视角" title="复位视角">${resetIcon}</button>
      </div>
    </div>
    <div class="sa-wall">
      <div class="sa-chart"></div>
      <div class="sa-chart-overlay" data-sa="chart-overlay" hidden>
        <span class="sa-chart-spinner" aria-hidden="true"></span>
        <p data-sa="chart-overlay-text">正在加载 K 线…</p>
        <button type="button" class="sa-chart-retry" data-sa-chart-retry hidden>重新加载</button>
      </div>
      <div class="sa-touch-hint" data-sa="touch-hint" aria-hidden="true">拖动 · 双指缩放</div>
    </div>
  </section>
  <section class="sa-coins-dock sa-rise" aria-label="快捷切换触及币种">
    <div class="sa-coins-head">
      <div class="sa-coins-meta">
        <strong class="sa-coins-title">触及币种</strong>
        <span class="sa-count-pill" data-sa="coins-total">0</span>
        <span class="sa-out-meta" data-sa="coins-outside" hidden></span>
      </div>
      <button type="button" class="sa-drawer-toggle" data-sa-drawer="open" aria-expanded="false"><span>展开全部</span>${chevronUpIcon}</button>
    </div>
    <div class="sa-chart-tabs" role="group" aria-label="切换图表币种"></div>
  </section>
  <div class="sa-sheet-backdrop" data-sa-drawer="close" aria-hidden="true"></div>
  <aside class="sa-coins-sheet" aria-label="全部触及币种列表">
    <div class="sa-sheet-handle" data-sa-drawer="close" aria-hidden="true"><i></i></div>
    <div class="sa-sheet-head">
      <div class="sa-coins-meta">
        <strong class="sa-coins-title">全部触及币种</strong>
        <span class="sa-count-pill" data-sa="sheet-total">0</span>
        <span class="sa-sheet-sub" data-sa="sheet-sub"></span>
      </div>
      <button type="button" class="sa-drawer-close" data-sa-drawer="close" aria-label="收起币种列表"><span>收起</span>${chevronDownIcon}</button>
    </div>
    <div class="sa-sheet-tools">
      <div class="sa-filter-group" role="group" aria-label="筛选触及币种">
        <button type="button" data-sa-filter="all" aria-pressed="true">全部 <em data-sa-fc="all">0</em></button>
        <button type="button" data-sa-filter="new" aria-pressed="false">仅新增 <em data-sa-fc="new">0</em></button>
        <button type="button" data-sa-filter="out" aria-pressed="false">在轨外 <em data-sa-fc="out">0</em></button>
      </div>
      <button type="button" class="sa-sort-btn" data-sa-sort-cycle aria-label="切换币种排序"><span class="sa-sort-arrows" aria-hidden="true">⇅</span><span data-sa="sort-label">最新触及</span></button>
    </div>
    <div class="sa-bench-bar">
      <div class="sa-bench-picks">
        <span class="sa-bench-label">对照</span>
        <button type="button" class="sa-bench-chip" data-desk-symbol="BTC-USDT-SWAP" aria-pressed="true">BTC <em data-sa="bench-btc">—</em></button>
        <button type="button" class="sa-bench-chip" data-desk-symbol="ETH-USDT-SWAP" aria-pressed="false">ETH <em data-sa="bench-eth">—</em></button>
      </div>
      <span class="sa-median-depth" data-sa="median-depth"></span>
    </div>
    <div class="sa-sheet-cols" aria-hidden="true"><span>合约 / 触及时间</span><span>现价 / 1.618轨</span><span>偏离状态</span></div>
    <div class="sa-sheet-list" data-sa="sheet-list" role="list"></div>
  </aside>
</div>
<div class="sa-foot sa-rise">
  <p class="sa-status"><span class="sa-connection" role="status"></span><span class="sa-error" role="status"></span><span class="sa-audio" data-sa="sound-state"></span></p>
  <footer class="sa-bar"><button type="button" class="sa-sound" data-sa-action="sound" aria-label="启用报警声音">${speaker}</button><button type="button" class="sa-ack">知道了</button><a class="sa-open-page" href="#signals?pane=reclaim" aria-label="打开 1.618 页面（同时确认）" title="1.618 页面">${linkIcon}</a></footer>
</div>
</article>`;
    doc.body.append(dock,dialog);
    const $=selector=>dialog.querySelector(selector),panel=dock.querySelector('.sa-settings'),trigger=dock.querySelector('.sa-trigger');
    const reduced=env.matchMedia('(prefers-reduced-motion: reduce)');let state,shown=null,closing=null,focusBefore=null,queueKey='',audioState='off',embeddedState=null;
    const isEmbedded=()=>panel.classList.contains('is-embedded');
    const notifyHost=()=>{embeddedState?.({connection:state?.connection||'connecting',tone:panel.dataset.tone||'wait',audio:audioState,activeCount:state?.alerts?.length||0,ids:state?.alerts?.filter(a=>!a.test).map(a=>a.id).join(',')});};
    const makeMotion=()=>sirenMotion({root:dialog,animate:env.Motion?.animate,reduced,hidden:()=>doc.hidden});
    let motion=makeMotion(),motionLoad=null;
    function loadAlarmMotion(){
      if(env.Motion?.animate||motionLoad||!env.SpikeModules||!dialog.open||closing||doc.hidden||reduced.matches)return;
      motionLoad=env.SpikeModules.ensure('alarm-motion').then(()=>{
        motion=makeMotion();
        // The dialog is already visible. Start its loops without replaying a
        // delayed fade from zero opacity over controls the user can already use.
        motion.sync(dialog.open&&!closing&&state.running);
      }).catch(()=>{/* The visible alarm and its actions are independent of decorative motion. */})
        .finally(()=>{motionLoad=null;});
    }
    const audio=sound({AudioContext:env.AudioContext||env.webkitAudioContext,change:value=>{audioState=value;syncSound();}});
    const labels={on:'声音已启用',off:'声音未启用',blocked:'声音被暂停，请点击启用',unsupported:'浏览器不支持声音',enabling:'正在启用声音…'};
    const soundNotes={off:'需在本页点击一次才能发声',blocked:'浏览器暂停了声音，请再点一次',unsupported:'此浏览器不支持声音',enabling:'正在启用…'};
    const statusText={live:'推送已连接',connecting:'正在连接…',reconnecting:'正在重连…',offline:'推送已断开',invalid:'推送数据异常',unsupported:'浏览器无法接收推送'};
    function syncSound(){
      const connected=state?.connection==='live',status=connected?(audioState==='on'?'声音开':'静音'):state?.connection==='connecting'?'连接中':'重连中';
      dock.dataset.connection=state?.connection||'connecting';dock.dataset.sound=audioState;
      panel.dataset.connection=dock.dataset.connection;panel.dataset.sound=audioState;
      trigger.title='报警 · '+status;trigger.setAttribute('aria-label','全市场报警记录 · '+status);
      $('[data-sa=sound-state]').textContent=labels[audioState]+(audioState==='on'&&state?.alerts.length?' · 循环提示中':'');
      const on=audioState==='on',label=on?'静音':'启用报警声音',busy=['unsupported','enabling'].includes(audioState),toggle=panel.querySelector('.sa-switch'),speakerButton=$('.sa-sound');
      toggle.setAttribute('aria-checked',String(on));toggle.disabled=busy;
      panel.querySelector('[data-sa=sound-note]').textContent=on||audioState==='off'?'':soundNotes[audioState];
      speakerButton.title=label;speakerButton.setAttribute('aria-label',label);speakerButton.setAttribute('aria-pressed',String(on));speakerButton.disabled=busy;
      notifyHost();
    }
    const monthApi='/api/month-first-week-1618', monthStatus=panel.querySelector('[data-month-feedback]');
    let savingMonth=false,readingMonth=0;
    const monthSwitches=()=>Array.from(panel.querySelectorAll('[data-month-channel]'));
    function setChannel(button,status){
      button.disabled=!status||(!status.enabled&&!status.configured);
      button.setAttribute('aria-checked',String(!!status?.enabled));
      button.title=status&&!status.configured?'渠道未配置':'';
    }
    async function loadChannels(feedback=''){
      if(savingMonth)return;
      const seq=++readingMonth;
      monthStatus.textContent='正在读取…';
      monthSwitches().forEach(b=>b.disabled=true);
      try{
        const response=await env.fetch(monthApi+'/channels',{cache:'no-store',credentials:'same-origin'});
        if(!response.ok)throw Error();
        const channels=await response.json();
        if(seq!==readingMonth)return;
        monthSwitches().forEach(b=>setChannel(b,channels[b.dataset.monthChannel]));
        monthStatus.textContent=feedback||(Object.values(channels).some(v=>!v.configured)?'未配置的渠道无法开启。':'');
      }catch{if(seq===readingMonth)monthStatus.textContent='无法读取渠道，重新打开通知可重试。';}
    }
    panel.addEventListener('click',async event=>{
      if(event.target.closest('.sa-month-ledger')){if(!isEmbedded())settings(false);return;}
      const button=event.target.closest('[data-month-channel]');
      if(!button||savingMonth||button.disabled)return;
      const channel=button.dataset.monthChannel,enabled=button.getAttribute('aria-checked')!=='true';
      let feedback='已保存';
      savingMonth=true;++readingMonth;monthSwitches().forEach(b=>b.disabled=true);monthStatus.textContent='正在保存…';
      try{
        const r=await env.fetch(monthApi+'/'+channel,{method:'PUT',credentials:'same-origin',
          headers:{'Content-Type':'application/json','X-Spike-Action':'update-month-first-week-1618-'+channel},body:JSON.stringify({enabled})});
        if(!r.ok)throw Error();
        setChannel(button,await r.json());
      }catch{feedback='保存失败，请重试。';}
      finally{savingMonth=false;if(!panel.hidden&&tab==='notifications')loadChannels(feedback);}
    });
    let tab='overview',historySeen=null,chartReady=null;
    const historyStore=historyLoader({request:(url,opts)=>env.fetch(url,opts),later:env.setTimeout.bind(env),cancel:env.clearTimeout.bind(env),change:renderSettings});
    function refreshHistory(){
      historySeen=state?.alerts.map(a=>a.id).join(',');
      return historyStore.load();
    }
    function setTab(next){
      tab=next==='notifications'?'notifications':'overview';
      for(const b of panel.querySelectorAll('[data-sa-tab]'))b.setAttribute('aria-pressed',String(b.dataset.saTab===tab));
      for(const pane of panel.querySelectorAll('[data-sa-pane]'))pane.hidden=pane.dataset.saPane!==tab;
    }
    function openPanel(open=true,activeTab=null){
      const wasOpen=!panel.hidden,previous=tab;
      if(activeTab)setTab(activeTab);
      panel.hidden=!open;
      if(open&&(!wasOpen||previous!==tab)){if(tab==='notifications')loadChannels();else refreshHistory();}
    }
    function settings(open){if(!isEmbedded())openPanel(open);}
    function renderSettings(){
      const {data:d,error}=historyStore.state(),real=d?.alerts.find(a=>!a.test),q=k=>panel.querySelector(`[data-sa=${k}]`);
      const health=q('health');health.hidden=!d;
      if(d)health.innerHTML=`${d.workerAlive?'':'<span class="sa-ch-bad">检测未运行</span> · '}TG ${d.channels.telegram?'✓':'—'} · Bark ${d.channels.bark?'✓':'—'}`;
      const rules=q('rules');rules.hidden=!d;
      if(d)rules.textContent=`${d.window_minutes} 分钟 ≥${d.threshold} 币 · 冷却 ${d.cooldown_minutes} 分钟${d.notifyOnly?' · 只通知':''}`;
      q('last').textContent=error|| (real?`上次报警 ${short(real.last_ms)} · ${ago(real.last_ms,d.now_ms)}`:d?'还没有真实报警记录':'');
    }
    function loadAsset(name,global){
      if(global&&env[global])return Promise.resolve();
      const css=name.endsWith('.css'),existing=doc.querySelector?.(css?`link[href^="/static/${name}"]`:`script[src^="/static/${name}"]`);
      if(css&&existing)return Promise.resolve();
      return new Promise((resolve,reject)=>{
        let done=false,poll=null;
        const finish=(ok,err)=>{
          if(done)return;done=true;
          env.clearTimeout(timer);if(poll!=null)env.clearInterval(poll);
          ok?resolve():reject(err||Error('图表组件加载失败'));
        };
        const timer=env.setTimeout(()=>finish(false,Error('图表组件加载超时')),20000);
        if(global&&existing&&typeof env.setInterval==='function'){
          poll=env.setInterval(()=>{if(env[global])finish(true);},120);
        }
        const el=existing||doc.createElement(css?'link':'script');
        el.addEventListener('load',()=>{finish(!global||!!env[global],Error('图表组件加载失败'));},{once:true});
        el.addEventListener('error',()=>finish(false,Error('图表组件加载失败')),{once:true});
        if(!existing){
          const url=env.SpikeModules?.url?env.SpikeModules.url(name):'/static/'+name;
          if(css){el.rel='stylesheet';el.href=url;}else{el.src=url;el.async=false;}
          doc.head?.append(el);
        }
      });
    }
    function ensureChart(){
      return chartReady||=(async()=>{
        if(!env.SpikeChartTools)throw Error('图表组件不可用，请刷新页面');
        loadAsset('range-chart.css').catch(()=>{/* optional stylesheet */});
        for(const [name,global] of [['public-chart-cache.js','SpikePublicChartCache'],['chart-history.js','SpikeChartHistory'],['range-chart.js','SpikeRangeChart'],['monday-fib-chart.js','SpikeMondayFibChart']])await loadAsset(name,global);
        loadAsset('monday-candle-feed.js','SpikeMondayCandleFeed').catch(()=>{/* live tip optional */});
      })().catch(error=>{chartReady=null;throw error;});
    }
    let display=null;
    async function loadDisplay(force=false){
      if(!force&&display&&env.Date.now()-display.at<60000)return display.value;
      const ac=typeof env.AbortController==='function'?new env.AbortController():null;
      const timer=ac?env.setTimeout(()=>ac.abort(),6000):null;
      try{
        const r=await env.fetch('/api/monday-fib/display',{cache:'no-store',credentials:'same-origin',...(ac?{signal:ac.signal}:{})});
        if(!r.ok)throw Error('1.618 区间读取失败');
        display={at:env.Date.now(),value:await r.json()};return display.value;
      }finally{if(timer!=null)env.clearTimeout(timer);}
    }
    function finishClose(){closing=null;if(state.alerts.length)return;stopDesk();motion.stop();dialog.classList.remove('sa-leaving');dialog.close();shown=null;if(focusBefore?.isConnected&&focusBefore.getClientRects?.().length&&!focusBefore.closest?.('[inert]'))focusBefore.focus({preventScroll:true});else trigger.focus({preventScroll:true});}
    // ---- Alarm response desk (Stitch 8be9f596613b41fdb6b03d5d6beb4ec8 & 84de1b83089047cbb927ad5c8e5ac3d1) ----
    let deskChart=null,deskInstance=null,deskAlert=null,deskSymbol='',deskPeriod='5m',deskTimer=null,deskTabs='',deskSheetKey='',deskShown=null,lastLater=0,lastWithin=0;
    let deskChartLoaded=false,deskChartLoading=false,deskChartPending=false,chartReqSeq=0,chartWatchTimer=null,drawerOpen=false,coinFilter='all',coinSort='latest';
    const seenFlow=new Set(),liveChartPrice=new Map(),SORT_CYCLE=['latest','depth','name'],SORT_LABELS={latest:'最新触及',depth:'深度最深',name:'名称 A-Z'};
    const pct=v=>{if(v==null)return '—';const n=Math.abs(v)<.005?0:v;return (n>0?'+':'')+n.toFixed(2)+'%';},clockText=ms=>{const t=Math.floor(ms/1000);return String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0');};
    const isNarrow=()=>!!env.matchMedia?.('(max-width:768px)').matches;
    function setChartOverlay(mode='',text=''){
      const box=$('[data-sa=chart-overlay]');if(!box)return;
      env.clearTimeout(chartWatchTimer);chartWatchTimer=null;
      if(!mode){box.hidden=true;delete box.dataset.mode;return;}
      box.hidden=false;box.dataset.mode=mode;
      const label=$('[data-sa=chart-overlay-text]'),retry=$('[data-sa-chart-retry]'),spin=$('.sa-chart-spinner');
      if(label)label.textContent=text||(mode==='loading'?`正在加载 ${coin(deskSymbol)} ${deskPeriod} K 线…`:'K 线暂不可用，请点击重试');
      if(retry)retry.hidden=mode==='loading';
      if(spin)spin.hidden=mode==='error';
      if(mode==='loading'){
        chartWatchTimer=env.setTimeout(()=>{
          if(!deskChartLoaded&&dialog.open&&!box.hidden){
            if(label)label.textContent=`${coin(deskSymbol)} ${deskPeriod} 行情同步较慢，可点此重试`;
            if(retry)retry.hidden=false;
          }
        },8000);
      }
    }
    function setDrawer(open){
      drawerOpen=!!open;
      dialog.classList.toggle('is-drawer-open',drawerOpen);
      const toggle=$('[data-sa-drawer=open]');if(toggle)toggle.setAttribute('aria-expanded',String(drawerOpen));
    }
    function syncPeriodButtons(){
      for(const b of dialog.querySelectorAll('[data-sa-period]'))b.setAttribute('aria-pressed',String(b.dataset.saPeriod===deskPeriod));
    }
    function syncFilterSortUI(){
      for(const b of dialog.querySelectorAll('[data-sa-filter]'))b.setAttribute('aria-pressed',String(b.dataset.saFilter===coinFilter));
      const sl=$('[data-sa=sort-label]');if(sl)sl.textContent=SORT_LABELS[coinSort]||SORT_LABELS.latest;
    }
    function countUp(node,to,prefix=''){
      if(!node)return;
      if(reduced.matches||!env.requestAnimationFrame){node.textContent=prefix+to;return;}
      const from=Number(node.dataset.value||0),t0=env.performance.now();node.dataset.value=String(to);
      const step=t=>{const k=Math.min(1,(t-t0)/700),v=Math.round(from+(to-from)*(1-Math.pow(1-k,3)));node.textContent=prefix+v;if(k<1)env.requestAnimationFrame(step);};
      env.requestAnimationFrame(step);
    }
    function syncChartHeader(){
      if(!deskAlert)return;
      const f=deskFacts(deskAlert,controller.now()),t=f.flow.find(x=>x.symbol===deskSymbol);
      const displayRow=display?.value?.items?.find?.(x=>x.symbol===deskSymbol);
      const liveP=t?.price??(deskSymbol==='BTC-USDT-SWAP'?f.btcNow:deskSymbol==='ETH-USDT-SWAP'?f.ethNow:null)??displayRow?.price??liveChartPrice.get(deskSymbol)??null;
      const coinEl=$('[data-sa=chart-coin]'),priceEl=$('[data-sa=chart-price]'),badgeEl=$('[data-sa=chart-badge]');
      if(coinEl)coinEl.textContent=baseSymbol(deskSymbol||'BTC-USDT-SWAP');
      if(priceEl)priceEl.textContent=fmtPrice(liveP);
      if(badgeEl){
        if(t&&Number.isFinite(t.depth)){
          badgeEl.hidden=false;
          badgeEl.dataset.state=t.outside?'out':'in';
          badgeEl.textContent=(t.outside?'轨外 ':'已收回 ')+Math.abs(t.depth).toFixed(2)+'%';
        }else if(CONTROLS.includes(deskSymbol)){
          const mv=deskSymbol==='BTC-USDT-SWAP'?f.btc:f.eth;
          badgeEl.hidden=false;
          badgeEl.dataset.state='bench';
          badgeEl.textContent=mv==null?'大盘对照':'大盘 '+pct(mv);
        }else if(t){
          badgeEl.hidden=false;
          badgeEl.dataset.state='in';
          badgeEl.textContent=t.later?'新增触及':'已触及';
        }else{
          badgeEl.hidden=true;
        }
      }
    }
    function deskOverlay(instance,data){
      deskInstance=instance;
      const a=deskAlert,step=DESK_PERIODS[data?.bar]||REPLAY_PERIODS[data?.bar];
      if(data?.symbol&&instance?.rows?.length){
        const tail=instance.rows.at(-1)?.close;
        if(Number.isFinite(tail)&&tail>0){liveChartPrice.set(data.symbol,tail);if(data.symbol===deskSymbol)syncChartHeader();}
      }
      if(data?.symbol===deskSymbol&&data?.bar===deskPeriod&&data?.candles?.length){
        deskChartLoaded=true;deskChartLoading=false;setChartOverlay('');wallState('');
      }
      if(!a||!step||!instance.series||!instance.rows?.length)return;
      if(!instance.saCandleScale){
        instance.saCandleScale=true;
        try{
          instance.series.applyOptions({autoscaleInfoProvider:original=>original()});
          instance.chart.priceScale('right').applyOptions({scaleMargins:{top:.12,bottom:.14}});
        }catch{/* keep shared scale */}
      }
      const down=a.side==='lower',color=down?'#10b981':'#f43f5e',items=rayItems(instance.rows,[{...a,live:true}],step,a.id).map(it=>({...it,color}));
      try{instance.series.setMarkers(items.map(it=>({time:it.time,position:down?'belowBar':'aboveBar',color,shape:down?'arrowUp':'arrowDown',text:'报警 '+hm(a.last_ms)})));}catch{/* optional */}
      if(!instance.saRays&&instance.series.attachPrimitive){instance.saRays=new AlertRays(instance);instance.series.attachPrimitive(instance.saRays);}
      if(instance.saRays){instance.saRays.items=items;instance.saRays.requestUpdate?.();}
      const fit=a.id+'|'+data.symbol+'|'+data.bar;
      if(instance.saDeskFit!==fit&&items.length){
        instance.saDeskFit=fit;
        const from=Math.max(-2,items[0].from-50),pad=isNarrow()?5:10;
        try{instance.chart.timeScale().setVisibleLogicalRange({from,to:instance.rows.length+pad});}catch{/* keep default */}
      }
    }
    let wallTimer=null;
    function wallState(value){const wall=$('.sa-wall');if(!wall)return;env.clearTimeout(wallTimer);if(value){wall.dataset.state=value;wallTimer=env.setTimeout(()=>{delete wall.dataset.state;},8000);}else delete wall.dataset.state;}
    async function showDeskChart({force=false}={}){
      const a=deskAlert,alertId=a?.id,symbol=deskSymbol,period=deskPeriod,host=$('.sa-chart');
      if(!a||!symbol||!host)return;
      if(!dialog.open||doc.hidden){
        deskChartPending=true;deskChartLoading=false;
        setChartOverlay('loading','页面恢复后自动加载 K 线…');
        return;
      }
      const seq=++chartReqSeq;
      // Compare by alert.id rather than object identity: rapid SSE ticks replace deskAlert with a fresh object of the same id.
      const stale=()=>seq!==chartReqSeq||deskAlert?.id!==alertId||deskSymbol!==symbol||deskPeriod!==period;
      deskChartPending=false;deskChartLoading=true;deskChartLoaded=false;
      if(!host.querySelector?.('canvas'))wallState('loading');
      setChartOverlay('loading',`正在加载 ${baseSymbol(symbol)} ${period} K 线…`);
      try{await ensureChart();}catch(err){
        if(seq===chartReqSeq){deskChartLoading=false;wallState('');setChartOverlay('error',err?.message||'图表组件加载失败，请点击重试');}
        return;
      }
      if(stale()){if(seq===chartReqSeq)deskChartLoading=false;return;}
      const hadDisplay=!!display;
      let d=null;
      try{d=await loadDisplay(force);}catch{/* Fallback below keeps candles alive even if display snapshot fails */}
      if(stale()){if(seq===chartReqSeq)deskChartLoading=false;return;}
      if(d&&!hadDisplay){deskTabs='';deskSheetKey='';if(deskAlert)renderDesk(deskAlert,false);}
      else if(d)syncChartHeader();
      const found=d?.items?.find?.(x=>x.symbol===symbol);
      const row=found||{symbol};
      const week=d?.week||nyMondayWeek(controller.now()||env.Date.now());
      if(typeof env.requestAnimationFrame==='function'&&(!host.clientWidth||!host.clientHeight)){
        await new Promise(resolve=>env.requestAnimationFrame(resolve));
        if(stale()){if(seq===chartReqSeq)deskChartLoading=false;return;}
      }
      if(!deskChart){host.replaceChildren();deskChart=env.SpikeMondayFibChart.create({decorate:deskOverlay});}
      try{
        deskChart.show(host,row,week,{period,ma:false,internal:false});
        deskChart.setMa(false);
        if(force)deskChart.retry?.();
      }catch(err){
        if(seq===chartReqSeq){deskChartLoading=false;wallState('');setChartOverlay('error',err?.message||'图表渲染失败，请点击重试');}
      }
    }
    function ensureDeskChartVisible(force=false){
      if(!dialog.open||!deskAlert||doc.hidden)return;
      if(deskChartLoading&&!force)return;
      const host=$('.sa-chart');
      if(!deskChart||!deskChartLoaded||deskChartPending||!host?.querySelector?.('canvas'))showDeskChart({force});
      else deskChart.retry?.();
    }
    function resetDeskChartView(){
      if(deskInstance)deskInstance.saDeskFit='';
      if(!deskChart)return showDeskChart({force:true});
      try{deskChart.latest?.();}catch{/* ignore */}
      if(deskInstance?.rows?.length&&deskAlert){
        const step=DESK_PERIODS[deskPeriod]||REPLAY_PERIODS[deskPeriod];
        const items=rayItems(deskInstance.rows,[{...deskAlert,live:true}],step,deskAlert.id);
        if(items.length){
          const from=Math.max(-2,items[0].from-50),pad=isNarrow()?5:10;
          try{deskInstance.chart.priceScale('right').applyOptions({autoScale:true});deskInstance.chart.timeScale().setVisibleLogicalRange({from,to:deskInstance.rows.length+pad});deskInstance.saDeskFit=deskAlert.id+'|'+deskSymbol+'|'+deskPeriod;}catch{/* ignore */}
        }
      }
    }
    function deskTick(){
      if(!deskAlert||!dialog.open)return;
      const f=deskFacts(deskAlert,controller.now());
      const mins=Math.round(f.windowMs/60000);
      const wt=$('.sa-window-total');if(wt)wt.textContent=f.remaining?`${mins}m 窗口`:'窗口已满';
      const rem=$('.sa-remaining');if(rem)rem.textContent=f.remaining?clockText(f.remaining):'00:00';
      const arc=$('.sa-window-arc');if(arc)arc.style.strokeDashoffset=String(100*(1-f.remaining/f.windowMs));
      const ws=$('[data-sa=window-state]');
      if(ws)ws.textContent=f.remaining?(f.later>0?`观察中 · +${f.later} 新增`:'30m 静默观察'):'30m 观察已结束';
      dialog.classList.toggle('sa-window-closed',!f.remaining);
    }
    let particles=null,wallObserver=null;
    function fieldSync(){
      particles||=particleField({canvas:$('.sa-particles'),raf:env.requestAnimationFrame?.bind(env),caf:env.cancelAnimationFrame?.bind(env)});
      if(dialog.open&&deskAlert&&!reduced.matches&&!doc.hidden)particles.start({side:deskAlert.side,tone:deskAlert.side==='lower'?'#34d399':'#fb7185'});else particles.stop();
    }
    function startDeskTimer(){env.clearInterval(deskTimer);deskTimer=env.setInterval(()=>{if(!doc.hidden)deskTick();},1000);deskTick();fieldSync();}
    function stopDesk(){
      env.clearInterval(deskTimer);deskTimer=null;
      env.clearTimeout(chartWatchTimer);chartWatchTimer=null;
      deskChart?.hide();deskInstance=null;particles?.stop();wallState('');setChartOverlay('');setDrawer(false);
      deskAlert=null;deskShown=null;deskTabs='';deskSheetKey='';deskChartLoaded=false;deskChartLoading=false;deskChartPending=false;
      seenFlow.clear();liveChartPrice.clear();
    }
    function surge(){
      particles?.surge();if(reduced.matches||typeof env.Motion?.animate!=='function')return;
      env.Motion.animate($('.sa-wave'),{opacity:[.85,0],transform:['scale(.2)','scale(2.4)']},{duration:1.1,ease:[.16,1,.3,1]});
      const box=$('[data-kpi-box=later]');if(box){box.classList.remove('is-bump');void box.offsetWidth;box.classList.add('is-bump');}
    }
    function renderDesk(alert,changed){
      const down=alert.side==='lower',nowMs=controller.now(),f=deskFacts(alert,nowMs);deskAlert=alert;
      if(changed){
        deskPeriod='5m';coinFilter='all';coinSort='latest';setDrawer(false);syncPeriodButtons();syncFilterSortUI();
        const hint=$('[data-sa=touch-hint]');if(hint)hint.hidden=false;
        $('.sa-test').hidden=!alert.test;$('.sa-dir-badge b').textContent=down?'↓':'↑';
        $('#spike-alarm-title').textContent=down?'急跌 · 做多':'急涨 · 做空';$('.sa-time').textContent=hms(alert.last_ms);
        countUp($('[data-kpi=within]'),alert.n);lastWithin=alert.n;seenFlow.clear();lastLater=f.later;
        const laterEl=$('[data-kpi=later]');if(laterEl){laterEl.textContent='+'+f.later;laterEl.dataset.value=String(f.later);}
      }else{
        // Owner 2026-11-09: the big number is the complete count and keeps growing with the alert.
        if(alert.n!==lastWithin){countUp($('[data-kpi=within]'),alert.n);lastWithin=alert.n;}
        if(f.later!==lastLater){countUp($('[data-kpi=later]'),f.later,'+');if(f.later>lastLater)surge();lastLater=f.later;}
      }
      const setMove=(sel,val)=>{const el=$(sel);if(!el)return;el.textContent=pct(val);el.dataset.tone=val==null||Math.abs(val)<.005?'':((down?1:-1)*val>0?'with':'against');};
      setMove('[data-kpi=btc]',f.btc);setMove('[data-kpi=eth]',f.eth);
      setMove('[data-sa=bench-btc]',f.btc);setMove('[data-sa=bench-eth]',f.eth);
      const paperEl=$('[data-kpi=paper]');
      if(paperEl){
        paperEl.textContent=f.paperOpened>0?`${f.paperOpened} 单`:'0 单';
        paperEl.dataset.active=f.paperOpened>0?'1':'0';
        const detail=f.paper.filter(p=>p.opened>0).map(p=>`${p.track}: ${p.opened}`).join(' · ');
        paperEl.title=detail||'当前模拟账户暂无开仓';
      }
      // Build full coin universe: prefer live.touches; fallback to alert.symbols if non-test alert has no touch details yet.
      const baseFlow=f.flow.length?f.flow:(alert.test?[]:alert.symbols.map(s=>({symbol:s,level:null,candle_ms:alert.last_ms,observed_ms:alert.last_ms,price:null,depth:null,outside:null,later:false})));
      const fresh=deskShown===alert.id,touched=new Map();
      for(const t of baseFlow)if(!touched.has(t.symbol))touched.set(t.symbol,t);
      const tabs=[...new Set(['BTC-USDT-SWAP','ETH-USDT-SWAP',...(alert.test?[]:[...touched.keys()])])];
      if(changed||!tabs.includes(deskSymbol))deskSymbol=tabs[0];
      const totalCount=alert.test?0:touched.size;
      const newCount=baseFlow.filter(t=>t.later).length;
      const outCount=baseFlow.filter(t=>t.outside===true).length;
      const ct=$('[data-sa=coins-total]'),st=$('[data-sa=sheet-total]'),co=$('[data-sa=coins-outside]'),ss=$('[data-sa=sheet-sub]');
      if(ct)ct.textContent=String(alert.test?alert.n:totalCount);
      if(st)st.textContent=String(alert.test?alert.n:totalCount);
      if(co){co.hidden=outCount===0;co.textContent=`${outCount} 仍在轨外`;}
      if(ss)ss.textContent=alert.test?'测试模式 · 大盘对照':(down?'触及下 1.618':'触及上 1.618');
      const setFc=(k,v)=>{const el=$(`[data-sa-fc=${k}]`);if(el)el.textContent=String(v);};
      setFc('all',totalCount);setFc('new',newCount);setFc('out',outCount);
      const med=$('[data-sa=median-depth]');
      if(med)med.textContent=f.medianDepth!=null?`轨外中位 ${f.medianDepth.toFixed(2)}%`:'';
      for(const bc of dialog.querySelectorAll('.sa-bench-chip'))bc.setAttribute('aria-pressed',String(bc.dataset.deskSymbol===deskSymbol));
      // Large mobile coin cards strip (Stitch 8be9f596613b41fdb6b03d5d6beb4ec8)
      const dispMap=new Map((display?.value?.items||[]).map(x=>[x.symbol,x]));
      const cardHtml=s=>{
        const t=touched.get(s),key=t?s+'|'+t.candle_ms:'',isNew=fresh&&t&&!seenFlow.has(key);if(t)seenFlow.add(key);
        const isBench=CONTROLS.includes(s);
        const liveP=t?.price??(s==='BTC-USDT-SWAP'?f.btcNow:s==='ETH-USDT-SWAP'?f.ethNow:null)??dispMap.get(s)?.price??liveChartPrice.get(s)??null;
        const benchMove=s==='BTC-USDT-SWAP'?f.btc:s==='ETH-USDT-SWAP'?f.eth:null;
        const benchTone=benchMove==null||Math.abs(benchMove)<.005?'':((down?1:-1)*benchMove>0?'with':'against');
        const badge=t?.later?'<em class="sa-tag-new">新增</em>':(isBench&&benchMove!=null?`<em class="sa-tag-pct"${benchTone?` data-tone="${benchTone}"`:''}>${pct(benchMove)}</em>`:(t?'<em class="sa-tag-init">首发</em>':'<em class="sa-tag-init">对照</em>'));
        const sub=t&&Number.isFinite(t.depth)?`<span class="sa-card-sub"><i class="sa-dot-sm"></i>${t.outside?'轨外':'收回'} ${Math.abs(t.depth).toFixed(2)}%</span>`:(isBench?'<span class="sa-card-sub">大盘基准</span>':'<span class="sa-card-sub">已触及 1.618</span>');
        return `<button type="button" class="sa-coin-card${isNew?' is-new':''}" data-desk-symbol="${esc(s)}" aria-pressed="${s===deskSymbol}" data-state="${t?(t.outside==null?'':t.outside?'out':'in'):'bench'}"><span class="sa-card-top"><b>${coin(s)}</b>${badge}</span><span class="sa-card-price">${fmtPrice(liveP)}</span>${sub}</button>`;
      };
      const tabKey=tabs.map(s=>{const t=touched.get(s);return s+':'+(t?.depth?.toFixed(2)??'')+':'+(t?.price??'')+':'+(t?.later?1:0);}).join(',')+'|'+deskSymbol+'|'+(f.btc?.toFixed(2)??'')+'|'+(f.eth?.toFixed(2)??'');
      deskShown=alert.id;
      if(tabKey!==deskTabs){
        deskTabs=tabKey;
        const row=$('.sa-chart-tabs'),left=row?.scrollLeft||0,focus=doc.activeElement?.dataset?.deskSymbol;
        if(row){row.innerHTML=tabs.map(cardHtml).join('');row.scrollLeft=left;if(focus)row.querySelector(`[data-desk-symbol="${focus}"]`)?.focus({preventScroll:true});}
      }
      // Full filterable/sortable coin list (mobile expanded sheet + desktop right panel, Stitch 84de1b83089047cbb927ad5c8e5ac3d1)
      const listRows=alert.test?[]:filterAndSortCoins(baseFlow,{filter:coinFilter,sort:coinSort});
      const sheetKey=listRows.map(t=>`${t.symbol}:${t.depth?.toFixed(2)??''}:${t.price??''}:${t.later?1:0}`).join(',')+`|${deskSymbol}|${coinFilter}|${coinSort}|${alert.test?1:0}|${Math.floor(nowMs/15000)}`;
      if(sheetKey!==deskSheetKey){
        deskSheetKey=sheetKey;
        const sheetEl=$('[data-sa=sheet-list]');
        if(sheetEl){
          if(alert.test){
            sheetEl.innerHTML='<p class="sa-sheet-empty">测试报警仅展示大盘对照（点击上方 BTC / ETH 切换 K 线），不写入真实触及清单。</p>';
          }else if(!listRows.length){
            sheetEl.innerHTML='<p class="sa-sheet-empty">当前筛选条件下暂无币种，可切换「全部」查看。</p>';
          }else{
            const topScroll=sheetEl.scrollTop||0;
            sheetEl.innerHTML=listRows.map(t=>{
              const active=t.symbol===deskSymbol,liveP=t.price??dispMap.get(t.symbol)?.price??liveChartPrice.get(t.symbol)??null;
              const phase=t.later?'<em class="sa-tag-new">新增</em>':'<em class="sa-tag-init">首发</em>';
              const timeStr=hms(t.observed_ms)+(relSec(t.observed_ms,nowMs)?' · '+relSec(t.observed_ms,nowMs):'');
              const stateText=Number.isFinite(t.depth)?`${t.outside?'轨外':'已收回'} ${Math.abs(t.depth).toFixed(2)}%`:'已触及';
              const stAttr=t.outside==null?'':(t.outside?'out':'in');
              return `<button type="button" role="listitem" class="sa-sheet-row" data-desk-symbol="${esc(t.symbol)}" aria-pressed="${active}" data-state="${stAttr}"><span class="sa-row-col-sym"><span class="sa-row-name"><b>${coin(t.symbol)}</b>${phase}</span><small>${esc(timeStr)}</small></span><span class="sa-row-col-px"><b>${fmtPrice(liveP)}</b><small>${t.level!=null?'轨 '+fmtPrice(t.level):'—'}</small></span><span class="sa-row-col-st"><span class="sa-state-pill" data-state="${stAttr}"><i></i>${esc(stateText)}</span></span></button>`;
            }).join('')+`<p class="sa-sheet-foot">已显示 ${listRows.length} / ${totalCount} 个触及标的 · 仅作只读行情监测</p>`;
            sheetEl.scrollTop=topScroll;
          }
        }
      }
      syncChartHeader();
      const page=$('.sa-open-page');
      if(page){page.href=alarmLink(alert,deskSymbol);page.setAttribute('aria-label',`打开 ${coin(deskSymbol)} 的 1.618 页面（同时确认）`);page.hidden=alert.test;}
      if(changed){showDeskChart();fieldSync();}
      else if(dialog.open&&!doc.hidden&&!deskChartLoaded&&!deskChartLoading){showDeskChart();}
      deskTick();
    }
    function render(next){
      state=next;syncSound();
      if(!panel.hidden&&tab!=='notifications'&&historySeen!==next.alerts.map(a=>a.id).join(','))refreshHistory();
      const connection=next.connection==='live'?'报警推送已连接':next.connection==='connecting'?'正在连接报警推送…':next.connection==='unsupported'?'此浏览器无法接收报警，请使用新版浏览器。':next.connection==='invalid'?'报警数据异常，正在等待有效推送。':next.connection==='offline'?'报警推送已断开，请重新连接。':'报警推送已断开，正在重连…';
      const tone=next.connection==='live'?'ok':['connecting','reconnecting'].includes(next.connection)?'wait':'bad';
      const strip=panel.querySelector('.sa-status');dock.dataset.tone=tone;panel.dataset.tone=tone;
      strip.querySelector('[data-sa=connection]').textContent=statusText[next.connection]||statusText.reconnecting;strip.title=connection;$('.sa-connection').textContent=next.connection==='live'?'':connection;
      panel.querySelector('[data-sa-action=reconnect]').hidden=!['offline','unsupported','invalid'].includes(next.connection);
      const testButton=panel.querySelector('[data-sa-action=test]');testButton.disabled=next.testPending||next.connection!=='live';testButton.textContent=next.testPending?'测试中…':'测试';panel.querySelector('[data-sa=test-note]').textContent=next.connection==='live'?'':'连接后可测试';panel.querySelector('[data-sa=test-error]').textContent=next.testError;
      notifyHost();
      audio.setActive(next.running&&next.alerts.length>0&&!['connecting','unsupported'].includes(next.connection));
      const alert=next.alerts.find(a=>a.id===next.selected);
      if(!alert){if(dialog.open&&!closing){dialog.classList.add('sa-leaving');motion.leave();closing=env.setTimeout(finishClose,reduced.matches?0:240);}return;}
      if(closing){env.clearTimeout(closing);closing=null;dialog.classList.remove('sa-leaving');motion.enter();}
      if(!isEmbedded())settings(false);
      const changed=shown!==alert.id;shown=alert.id;dialog.dataset.alertId=String(alert.id);dialog.dataset.side=alert.side;
      const nextQueue=next.alerts.map(a=>a.id).join(',')+'|'+alert.id;
      if(queueKey!==nextQueue){queueKey=nextQueue;$('.sa-queue').innerHTML=next.alerts.length>1?next.alerts.map(a=>`<button type="button" data-alert-id="${a.id}" aria-pressed="${a.id===alert.id}">${esc(at(a.last_ms))} · ${a.side==='lower'?'急跌':'急涨'}${a.test?' · 测试':''}</button>`).join(''):'';}
      $('.sa-error').textContent=next.ackError;$('.sa-ack').disabled=next.ackPending;$('.sa-ack').textContent=next.ackPending?'确认中…':next.ackError?'重试确认':`知道了${alert.n?`（${alert.n} 币）`:''}`;
      const opening=!dialog.open;
      if(opening){
        env.SpikeWorkspaceDisplay?.setMobileNavigation(false,false);
        focusBefore=doc.activeElement;dialog.inert=false;dialog.showModal();
        $('.sa-ack').focus({preventScroll:true});motion.enter();loadAlarmMotion();startDeskTimer();
      }
      // Always render & mount the chart AFTER dialog.showModal() so the canvas gets real layout dimensions.
      renderDesk(alert,changed||opening);
      if(changed&&!opening)motion.change();
      motion.sync(next.running);
    }
    const controller=create({source:url=>new env.EventSource(url),request:(url,opts)=>env.fetch(url,opts),clock:()=>env.performance.now(),later:env.setTimeout.bind(env),cancel:env.clearTimeout.bind(env),change:render});
    const alarmLink=(a,symbol)=>alarmLedgerURL(a,symbol,env.matchMedia('(max-width:700px)').matches);
    trigger.addEventListener('click',()=>{env.location.hash=alarmLedgerURL();});
    for(const host of [panel,dialog])host.addEventListener('click',e=>{
      const action=e.target.closest('[data-sa-action]')?.dataset.saAction;
      if(action==='sound'){if(audioState==='on')audio.mute();else audio.enable();}
      if(action==='test')controller.test();if(action==='reconnect')controller.reconnect();
      const id=e.target.closest('[data-alert-id]')?.dataset.alertId;if(id)controller.select(Number(id));
      const tabButton=e.target.closest('[data-sa-tab]');if(tabButton)openPanel(true,tabButton.dataset.saTab);
    });
    $('.sa-ack').addEventListener('click',()=>controller.acknowledge());
    dialog.addEventListener('click',e=>{
      const drawerAct=e.target.closest('[data-sa-drawer]')?.dataset.saDrawer;
      if(drawerAct==='open'){setDrawer(true);return;}
      if(drawerAct==='close'){setDrawer(false);return;}
      const periodBtn=e.target.closest('[data-sa-period]');
      if(periodBtn&&DESK_PERIODS[periodBtn.dataset.saPeriod]&&periodBtn.dataset.saPeriod!==deskPeriod){
        deskPeriod=periodBtn.dataset.saPeriod;syncPeriodButtons();
        if(deskAlert)showDeskChart();
        return;
      }
      if(e.target.closest('[data-sa-chart-reset]')){resetDeskChartView();return;}
      if(e.target.closest('[data-sa-chart-retry]')){showDeskChart({force:true});return;}
      const filterBtn=e.target.closest('[data-sa-filter]');
      if(filterBtn&&['all','new','out'].includes(filterBtn.dataset.saFilter)&&filterBtn.dataset.saFilter!==coinFilter){
        coinFilter=filterBtn.dataset.saFilter;deskSheetKey='';syncFilterSortUI();
        if(deskAlert)renderDesk(deskAlert,false);
        return;
      }
      if(e.target.closest('[data-sa-sort-cycle]')){
        coinSort=SORT_CYCLE[(SORT_CYCLE.indexOf(coinSort)+1)%SORT_CYCLE.length];deskSheetKey='';syncFilterSortUI();
        if(deskAlert)renderDesk(deskAlert,false);
        return;
      }
      const tab=e.target.closest('[data-desk-symbol]');
      if(tab){
        const nextSym=tab.dataset.deskSymbol,inSheet=!!tab.closest('.sa-coins-sheet');
        if(inSheet&&drawerOpen)setDrawer(false);
        if(nextSym&&nextSym!==deskSymbol){
          deskSymbol=nextSym;deskTabs='';deskSheetKey='';
          if(deskAlert){renderDesk(deskAlert,false);showDeskChart();}
        }else if(inSheet&&!deskChartLoaded){showDeskChart();}
      }
    });
    const wallNode=$('.sa-wall');
    if(wallNode){
      const hideHint=()=>{const h=$('[data-sa=touch-hint]');if(h&&!h.hidden)h.hidden=true;};
      wallNode.addEventListener('pointerdown',hideHint,{passive:true});
      wallNode.addEventListener('touchstart',hideHint,{passive:true});
      if(typeof env.ResizeObserver==='function'){
        wallObserver=new env.ResizeObserver(()=>{
          if(dialog.open&&deskAlert&&!doc.hidden&&!deskChartLoaded&&!deskChartLoading&&wallNode.clientWidth>0&&wallNode.clientHeight>0){
            showDeskChart();
          }
        });
        wallObserver.observe(wallNode);
      }
    }
    // Swipe down on drawer handle/header to dismiss on touch screens.
    const sheetHead=$('.sa-sheet-head'),sheetHandle=$('.sa-sheet-handle');
    let sheetTouchY=null;
    for(const el of [sheetHandle,sheetHead]){
      el?.addEventListener('touchstart',e=>{sheetTouchY=e.touches?.[0]?.clientY??null;},{passive:true});
      el?.addEventListener('touchend',e=>{
        const y=e.changedTouches?.[0]?.clientY;
        if(sheetTouchY!=null&&y!=null&&y-sheetTouchY>42)setDrawer(false);
        sheetTouchY=null;
      },{passive:true});
    }
    $('.sa-open-page').addEventListener('click',async event=>{
      event.preventDefault();const a=deskAlert,symbol=deskSymbol;if(!a||a.test)return;
      if(await controller.acknowledge(a.id))env.location.hash=alarmLink(a,symbol);
    });
    dialog.addEventListener('cancel',e=>{e.preventDefault();if(drawerOpen)setDrawer(false);});
    doc.addEventListener('click',e=>{
      if(e.target.closest('[data-sa-open-month]')){
        env.location.hash='#signals?pane=reclaim&source=alarm&tab=events&ledger=1&alarm_tab=notifications';
      }else if(!isEmbedded()&&!dock.contains(e.target)&&!panel.contains(e.target))settings(false);
    });
    doc.addEventListener('keydown',e=>{if(!isEmbedded()&&e.key==='Escape'&&!dialog.open&&!panel.hidden){settings(false);trigger.focus();}});
    const hide=()=>{controller.stop();audio.stop();motion.stop();historyStore.abort();stopDesk();};env.addEventListener('pagehide',hide);env.addEventListener('pageshow',()=>{controller.start();ensureDeskChartVisible(true);});
    // The shared chart skips its fetch while the page is hidden and does not retry by itself. Alarms often fire in
    // a background tab or lock-screen wakeup, so mount or refresh the chart cleanly as soon as the page is visible.
    doc.addEventListener('visibilitychange',()=>{if(!doc.hidden){controller.refreshTime();loadAlarmMotion();ensureDeskChartVisible();}motion.sync(dialog.open&&state.running);fieldSync();});
    reduced.addEventListener('change',()=>{loadAlarmMotion();motion.sync(dialog.open&&state.running);fieldSync();});
    env.addEventListener('resize',()=>particles?.resize());
    function attachHost(container,{onState=null,activeTab=null,open=false}={}){
      if(!container)return;
      embeddedState=onState;
      panel.classList.add('is-embedded');
      container.append(panel);
      openPanel(open,activeTab);
      notifyHost();
    }
    function detachHost(){
      embeddedState=null;
      panel.classList.remove('is-embedded');
      panel.hidden=true;
      dock.append(panel);
    }
    controller.start();return {state:controller.state,attachHost,detachHost,openPanel,historyPacket,rayItems,AlertRays,RAY_BARS};
  }
  if(typeof module!=='undefined')module.exports={create,sound,packet,historyPacket,historyLoader,liveFacts,deskFacts,filterAndSortCoins,fmtPrice,nyMondayWeek,particleField,replayWindow,replayCoins,alertStatus,alertTimeline,rayItems,AlertRays,alarmLedgerURL,RAY_BARS,MAJORS,REPLAY_PERIODS,DESK_PERIODS,ACTIVE_MS,sirenMotion};
  if(typeof document!=='undefined')window.SpikeAlarm=install(window);
})();
