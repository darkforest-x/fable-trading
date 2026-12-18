// Only the native pending evaluators decide whether an hourly alert has triggered.
typealias V3 = PlaybookModelV3Engine
let msg = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
let ready = msg.start + 86400
var watches = [[String:Any]]()
var rows = [[String:Any]]()
var terminal = [[String:Any]]()
var breadth = [Bool:Set<String>]()
var decisions = 0

func finish(_ item: PlaybookV3PendingRetest, _ arm: String, _ t: Double, _ reason: String) {
    terminal.append(["watch":item.id, "arm":arm, "t":Int(t)*1000, "reason":reason])
}

func emit(_ item: PlaybookV3PendingRetest, _ arm: String, _ t: Double, _ price: Double,
          _ deep: Bool, _ origin: Double) {
    let sweep = item.factorTags.contains(item.isLong ? "-1.618" : "+1.618")
    let score = V3.computeQualityScore(
        isTop20:item.isTop20Major, hasPreSweepFVG:item.hasPreSweepFVG,
        has4HTrendline:item.has4HTrendlineConfluence, swept1618:sweep,
        isDeepReject:deep, isEdgeReject:!deep, retestDelaySec:t-item.confirmCloseSec,
        sameWeekResonance:item.sameWeekResonanceCount)
    precondition(t > item.confirmCloseSec && t <= item.retestExpiresSec && t <= msg.cut)
    rows.append(["watch":item.id, "arm":arm, "symbol":item.symbol, "event":arm+"/"+item.id,
                 "model":item.kindRaw, "origin":Int(origin)*1000, "msb":Int(item.confirmCloseSec)*1000,
                 "t":Int(t)*1000, "close":price, "reference":price, "score":score.score,
                 "plan_time":Int(t-(arm=="Zone5" ? 300 : 900))*1000, "side":item.isLong ? 1 : -1,
                 "swept":sweep, "deep":deep, "breadth":item.sameWeekResonanceCount,
                 "stop":item.stopPrice, "mid":item.midPrice, "target":item.oppTarget])
    finish(item,arm,t,"trigger")
}

func observe(_ p: PlaybookV3PendingRetest, _ a: Bars, _ origin: Double) {
    let start = p.confirmCloseSec
    let end = min(msg.cut,p.retestExpiresSec,p.rangeExpiresSec)
    zone: for t in stride(from:start+300, through:end, by:300.0) {
        let px = a.prices[Int((t-ready)/300)-1]
        switch V3.evaluatePendingZoneTouch(pending:p,currentPrice:px,nowSec:t) {
        case .waiting: continue
        case .invalidated(let why):
            finish(p,"Zone5",t,why)
            break zone
        case .touched(let price,let deep):
            emit(p,"Zone5",t,price,deep,origin)
            break zone
        }
    }
    quarter: for t in stride(from:start+900, through:end, by:900.0) {
        let q = closed(a.q,900,t)
        switch V3.evaluatePendingDeepRetest15m(pending:p,m15ClosedBars:q,nowSec:t) {
        case .waiting: continue
        case .invalidated(let why):
            finish(p,"Deep15",t,why)
            break quarter
        case .triggered(_,let c,let px,_):
            precondition(c==t && px==a.prices[Int((t-ready)/300)-1])
            emit(p,"Deep15",t,px,true,origin)
            break quarter
        }
    }
}

for t in stride(from:ready+3600, through:msg.cut, by:3600.0) {
    for sym in msg.symbols {
        let a = msg.book[sym]!
        let h = Array(closed(a.h,3600,t).suffix(220))
        let f = Array(closed(a.f,14400,t).suffix(220))
        precondition(h.count==220 && f.count==220)
        let w = V19WeekRange(weekKey:msg.week,startTime:msg.start,readyTime:ready,expiresTime:msg.expires,
                             high:a.high,low:a.low)
        let lines = SpikeCloudV19Engine.compute4HTrendlines(
            chartCandles:h,chartPeriod:.h1,nativeH4Candles:f,cutoffTime:t-3600)
        decisions += 1
        guard let u = V3.evaluateFreshMSBForecast1H(symbol:sym,h1ClosedBars:h,weeks:[w],trendlines:lines)
            else { continue }
        precondition(u.confirmCloseSec==t && u.sweepTimeSec<t && u.weekKey==msg.week)
        breadth[u.isLong,default:[]].insert(sym)
        let count = breadth[u.isLong]!.count
        let id = [sym,u.weekKey,u.kind.rawValue,String(Int(u.confirmBarOpenSec))].joined(separator:"/")
        let p = PlaybookV3PendingRetest(
            id:id, symbol:sym, weekKey:w.weekKey, kindRaw:u.kind.rawValue, isLong:u.isLong,
            confirmBarOpenSec:u.confirmBarOpenSec, confirmCloseSec:t, confirmClosePrice:u.confirmClosePrice,
            sweepExtreme:u.sweepExtreme, stopPrice:u.stopPrice, monH:u.monH, monL:u.monL, midPrice:u.midPrice,
            oppTarget:u.oppTarget, msbPrice:u.msbPrice, deepRetestPrice:u.deepRetestPrice,
            retestExpiresSec:u.retestExpiresSec, rangeExpiresSec:u.rangeExpiresSec,
            hasPreSweepFVG:u.hasPreSweepFVG, has4HTrendlineConfluence:u.has4HTrendlineConfluence,
            isTop20Major:u.isTop20Major, factorTags:u.factorTags, sameWeekResonanceCount:count)
        watches.append(["watch":id,"t":Int(t)*1000,"symbol":sym,"model":u.kind.rawValue,
                        "side":u.isLong ? 1 : -1,"breadth":count,"deadline":Int(p.retestExpiresSec)*1000,
                        "mid":p.midPrice,"target":p.oppTarget,"stop":p.stopPrice])
        observe(p,a,u.sweepTimeSec)
    }
}
let out: [String:Any] = ["rows":rows,"watches":watches,"terminal":terminal,"decisions":decisions]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:out))
