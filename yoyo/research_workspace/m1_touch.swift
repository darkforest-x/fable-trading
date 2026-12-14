// Linked into the desktop engine source by m1_touch.py to access its private
// wave tracker. Every candidate is rechecked on the original closed prefix.
extension PlaybookModelV3Engine {
    static func scanTouchWeeks(_ root: String) throws {
        let data = try Data(contentsOf: URL(fileURLWithPath: root + ".bin"))
        let requests = try JSONDecoder().decode([[Int]].self, from:
            Data(contentsOf: URL(fileURLWithPath: root + ".json")))
        let bars = data.withUnsafeBytes { raw -> [Candle] in
            let p = raw.bindMemory(to: Double.self)
            return stride(from: 0, to: p.count, by: 5).map { i in
                Candle(time:p[i], open:p[i+1], high:p[i+2], low:p[i+3], close:p[i+4])
            }
        }
        precondition(PlaybookV3Settings.default.retestWindowHours == 36 &&
                     PlaybookV3Settings.default.deepRetestRatio == 0.30)
        for r in requests {
            let a = r[0], begin = r[1], last = r[2], expiry = Double(r[3])
            let start = bars[begin].time
            var hours = [Candle]()
            for i in stride(from: a, to: last - 3, by: 4) {
                let q = bars[i..<(i+4)]
                hours.append(Candle(time:bars[i].time, open:bars[i].open,
                    high:q.map(\.high).max()!, low:q.map(\.low).min()!, close:bars[i+3].close))
            }
            let m = (begin-a)/4
            let mon = hours[m..<(m+24)]
            let wk = V19WeekRange(weekKey:String(Int(start)), startTime:start, readyTime:start+86400,
                expiresTime:expiry, high:mon.map(\.high).max()!, low:mon.map(\.low).min()!)
            let rg = PlaybookV3MotherRange(from:wk)
            guard rg.low > 0 && rg.span / rg.low >= 0.005 else { continue }
            let (sh,sl) = precomputeCausalSwings22(bars:hours, periodSeconds:3600)
            let state = runM1CausalTracker(range:rg, bars:hours, endIdx:hours.count-1,
                                          step:3600, isSH:sh, isSL:sl)
            let indices = Set((state.shortConfirmed + state.longConfirmed).compactMap(\.confirmedIdx))
            for i in indices.sorted() {
                guard let u = evaluateFreshMSBForecast1H(symbol:root, h1ClosedBars:Array(hours[...i]),
                    weeks:[wk]), u.kind == .m1c || u.kind == .m1d else { continue }
                precondition(u.confirmCloseSec == hours[i].time + 3600)
                let p = PlaybookV3PendingRetest(id:"test", symbol:root, weekKey:wk.weekKey,
                    kindRaw:u.kind.rawValue, isLong:u.isLong, confirmBarOpenSec:u.confirmBarOpenSec,
                    confirmCloseSec:u.confirmCloseSec, confirmClosePrice:u.confirmClosePrice,
                    sweepExtreme:u.sweepExtreme, stopPrice:u.stopPrice, monH:u.monH, monL:u.monL,
                    midPrice:u.midPrice, oppTarget:u.oppTarget, msbPrice:u.msbPrice,
                    deepRetestPrice:u.deepRetestPrice, retestExpiresSec:u.retestExpiresSec,
                    rangeExpiresSec:u.rangeExpiresSec, hasPreSweepFVG:u.hasPreSweepFVG,
                    has4HTrendlineConfluence:false, isTop20Major:u.isTop20Major,
                    factorTags:u.factorTags, sameWeekResonanceCount:0)
                let l = a+4*(i+1), h = min(last,l+4*36)
                let q = Array(bars[l..<h])
                let now = min(u.retestExpiresSec,bars[last-1].time+900)
                let result = evaluatePendingDeepRetest15m(pending:p, m15ClosedBars:q, nowSec:now)
                var trigger = 0.0, px = 0.0
                var status = "unconfirmed"
                switch result {
                case let .triggered(_,t,price,_):
                    let prefix = q.filter { $0.time+900 <= t }
                    precondition(evaluatePendingDeepRetest15m(pending:p, m15ClosedBars:prefix, nowSec:t) == result)
                    trigger = t
                    px = price
                    status = "confirmed"
                case .waiting: status = "missing_tail"
                case .invalidated: break
                }
                let bound = u.isLong ? u.monL : u.monH
                print(Int(start), u.kind.rawValue, Int(u.sweepTimeSec), Int(u.confirmCloseSec),
                      u.stopPrice, u.oppTarget, bound, Int(trigger), px, status, separator:",")
            }
        }
    }
}
try PlaybookModelV3Engine.scanTouchWeeks(CommandLine.arguments[1])
