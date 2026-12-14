import Foundation
typealias V3 = PlaybookModelV3Engine
struct Bars: Codable {
 var h,q,f:[Candle]
 var low,high,scale:Double
 var name:String
}
struct Tick: Codable {
 let book:[String:Bars]
 let start,cut:Double
 let week:String
}
struct Memory: Codable {
 var seen=Set<String>()
 var pending=[PlaybookV3PendingRetest]()
 var last=0.0
}
let path=URL(fileURLWithPath:"monitor-state.json")
var mem = FileManager.default.fileExists(atPath:path.path) ? try JSONDecoder().decode(Memory.self,from:Data(contentsOf:path)) : Memory()
var cache=[String:Bars]()
while let ln=readLine(){
 let msg=try JSONDecoder().decode(Tick.self,from:Data(ln.utf8))
 let cut=msg.cut, start=msg.start
 precondition(cut==mem.last+900 || (mem.last==0 && cut==start+86400+900))
 var events=[[String:Any]]()
 for (sym,v) in msg.book {
  precondition((v.q.last?.time ?? 0) + 900 == cut)
  precondition((v.h.last?.time ?? 0) + 3600 <= cut && (v.f.last?.time ?? 0) + 14400 <= cut)
  if cache[sym]==nil {cache[sym]=v}
  else { cache[sym]!.h+=v.h;cache[sym]!.f+=v.f;cache[sym]!.q+=v.q }
 }
 let btc=cache["BTC-USDT-SWAP"]!.h
 func emit(_ a:Bars,_ id:String,_ kind:String,_ stage:String,_ isLong:Bool,_ origin:Double,_ msb:Double,_ price:Double,_ stamp:Double,_ extreme:Double,_ remark:String){
  func scaled(_ x:Double)->Double { (x*a.scale*1000000).rounded()/1000000 }
  events.append(["x":a.name,"key":id,"type":stage,"model":kind,"dir":isLong ? "long":"short","origin":scaled(origin),"msb":scaled(msb),"ref":scaled(price),"bar":stamp>0 ? (stamp-start)/60 : -1,"ext":scaled(extreme),"note":remark])
 }
 var keep=[PlaybookV3PendingRetest]()
 for p in mem.pending {
  let a=cache[p.symbol]!
  let result=V3.evaluatePendingDeepRetest15m(pending:p,m15ClosedBars:a.q,nowSec:cut)
  switch result{
  case let .triggered(o,c,price,ext):
   precondition(c==cut)
   emit(a,p.id,p.kindRaw,"deep",p.isLong,p.sweepExtreme,p.msbPrice,price,o,ext,"15m")
   mem.seen.insert(p.id)
  case .waiting:keep.append(p)
  case let .invalidated(reason):
   emit(a,p.id,p.kindRaw,"cancel",p.isLong,p.sweepExtreme,p.msbPrice,0,0,0,reason)
  }
 }
 mem.pending=keep
 if Int(cut-start)%3600==0 {
  for sym in cache.keys.sorted() where sym != "BTC-USDT-SWAP" {
   let a=cache[sym]!
   let chart=a.h
   precondition(chart.last!.time+3600 == cut)
   let wk=V19WeekRange(weekKey:msg.week,startTime:start,readyTime:start+86400,expiresTime:start+604800,high:a.high,low:a.low)
   let lines=SpikeCloudV19Engine.compute4HTrendlines(chartCandles:chart,chartPeriod:.h1,nativeH4Candles:a.f,cutoffTime:cut)
   // Auxiliary watches use the same native 4H lines as the chart. No synthetic anchors.
   func anchors(_ line:V19TrendlineRec) -> [Double] {
    return [(line.aTime-start)/60, line.aPrice*a.scale, (line.bTime-start)/60, line.bPrice*a.scale]
   }
   if let last=a.f.last, last.time+14400==cut, a.f.count>=2 {
    for support in [true,false] {
     let valid=lines.filter { $0.isSupport==support && $0.bornTime<=last.time && $0.endTime>=last.time }
     guard let l=valid.last(where:{$0.isLive}) ?? valid.last else {continue}
     let side=support ? -1.0 : 1.0
     let prev=a.f[a.f.count-2]
     let level=l.price(at:cut)
     if (prev.close-l.price(at:last.time))*side<=0 && (last.close-level)*side>0 && level>0 {
      let kind=support ? "M2-C" : "M2-B"
      let uid=a.name+"-"+kind+"-4H-"+String(Int(cut-start)/60)
      emit(a,uid,kind,"lineBreak",!support,level,0,last.close,last.time,0,"4H hint")
      events[events.count-1]["line"]=anchors(l)
     }
    }
   }
   func uid(_ kind:String,_ t:Double)->String {a.name+"-"+kind+"-"+String(Int(t-start)/60)}
   if let u=V3.evaluateFreshMSBForecast1H(symbol:sym,h1ClosedBars:chart,weeks:[wk],trendlines:lines) {
    precondition(u.confirmCloseSec==cut)
    let key=uid(u.kind.rawValue,u.sweepTimeSec)
    let pending = PlaybookV3PendingRetest(id:key,symbol:sym,weekKey:wk.weekKey,kindRaw:u.kind.rawValue,isLong:u.isLong,confirmBarOpenSec:u.confirmBarOpenSec,confirmCloseSec:u.confirmCloseSec,confirmClosePrice:u.confirmClosePrice,sweepExtreme:u.sweepExtreme,stopPrice:u.stopPrice,monH:u.monH,monL:u.monL,midPrice:u.midPrice,oppTarget:u.oppTarget,msbPrice:u.msbPrice,deepRetestPrice:u.deepRetestPrice,retestExpiresSec:u.retestExpiresSec,rangeExpiresSec:u.rangeExpiresSec,hasPreSweepFVG:u.hasPreSweepFVG,has4HTrendlineConfluence:u.has4HTrendlineConfluence,isTop20Major:u.isTop20Major,factorTags:u.factorTags,sameWeekResonanceCount:1)
    mem.pending.append(pending)
    emit(a,key,u.kind.rawValue,"watch",u.isLong,u.sweepExtreme,u.msbPrice,u.deepRetestPrice,u.confirmBarOpenSec,0,"1H")
    events[events.count-1]["until"] = (u.retestExpiresSec-start)/60
   }
   let snap=V3.compute(symbol:sym,chartPeriod:.h1,evalCandles:chart,evalPeriod:.h1,m15Candles:a.q,weeks:[wk],trendlines:lines,btcH1Candles:btc,isLastEvalBarLive:false,cutoffTime:cut)
   for an in snap.annotations where an.stage == .active {
    let id=uid(an.kind.rawValue,an.originTime)
    if !mem.seen.insert(id).inserted {continue}
    let tag=an.entryTime == nil ? "context" : (an.isDeepRejectConfirmed ? "chartDeep" : "entry")
    emit(a,id,an.kind.rawValue,tag,an.isLong,an.originPrice,an.msbPrice ?? 0,an.entryPrice ?? 0,an.entryTime ?? 0,an.retestExtremePrice ?? 0,an.msbSource)
    let j = events.count - 1
    if an.kind == .m2a {
     let valid=lines.filter { !$0.isSupport && $0.bornTime<=cut && cut<=$0.endTime+max(86400,cut-wk.readyTime+86400) }
     if let l=valid.last(where:{$0.isLive}) ?? valid.last { events[j]["line"]=anchors(l) }
     if let l=lines.last(where:{$0.isSupport && $0.bornTime<=cut && $0.endTime>=an.originTime}) { events[j]["support"]=anchors(l) }
    }
    events[j]["smt"] = an.factorTags.contains("SMT")
    events[j]["confirmed"] = an.msbConfirmedTime.map { ($0-start)/60 } ?? -1
    events[j]["zone"] = [(an.zoneLow ?? 0) * a.scale, (an.zoneHigh ?? 0) * a.scale]
   }
  }
 }
 mem.last=cut
 try JSONEncoder().encode(mem).write(to:path,options:.atomic)
 let out=try JSONSerialization.data(withJSONObject:events,options:[.sortedKeys])
 print(String(decoding:out,as:UTF8.self));fflush(stdout)
}
