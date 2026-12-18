      // The forming break must never decide which line existed before it.
      if let last = a.f.last, last.time + 14400 == cut, a.f.count >= 2 {
        let previous = a.f[a.f.count - 2]
        precondition(previous.time + 14400 == last.time)
        let hours = Array(a.h.dropLast(4))
        precondition(hours.last!.time + 3600 == last.time)
        let prior = SpikeCloudV19Engine.compute4HTrendlines(
          chartCandles: hours, chartPeriod: .h1,
          nativeH4Candles: Array(a.f.dropLast()), cutoffTime: last.time)
        for support in [true, false] {
          guard let l = prior.last(where: { $0.isSupport == support && $0.isLive }) else { continue }
          precondition(l.bornTime + 14400 <= last.time && l.bTime <= l.bornTime)
          let sign = support ? -1.0 : 1.0
          let level = l.price(at: cut)
          if (previous.close - l.price(at: last.time)) * sign <= 0 &&
             (last.close - level) * sign > 0 && level > 0 {
            let kind = support ? "M2-C" : "M2-B"
            let key = a.name + "-" + kind + "-4H-" + String(Int(cut - start) / 60)
            emit(a, key, kind, "lineBreak", !support, level, 0, last.close, last.time, 0, "4H hint")
            let j = events.count - 1
            events[j]["line"] = [(l.aTime - start)/60, l.aPrice, (l.bTime - start)/60, l.bPrice]
            events[j]["born"] = l.bornTime
            events[j]["displayEnd"] = l.endTime
            events[j]["prevClose"] = previous.close
            events[j]["prevLevel"] = l.price(at: last.time)
          }
        }
      }
