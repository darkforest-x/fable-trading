import Foundation

/// Native chart only. Use the very same confirmed boxes as the lines, including a single pinned box.
/// A broken range stays expired. Only its initial lower extension sweep can seed a separate M1-C.
enum PlaybookModelV4Engine {
    /// Keep raw candidates and stale confirmations from the other mode out of the radar.
    private static func isConfirmed(_ box: StructureRange, mode: StructureConfirmationMode, step: Double) -> Bool {
        guard box.highTime != box.lowTime else { return false }
        let first, last: Double
        switch (mode, box.highRetestTime, box.lowRetestTime) {
        case let (.singleSide, time?, nil), let (.singleSide, nil, time?):
            first = time
            last = time
        case let (.bothSides, high?, low?):
            guard high != low, (high < low) == (box.highTime < box.lowTime) else { return false }
            first = min(high, low)
            last = max(high, low)
        default:
            return false
        }
        return first > max(box.highTime, box.lowTime) &&
            last + Double(StructureRangeEngine.flank + 1) * step <= box.readyTime
    }

    /// Follow the original excursion only. Require both closed mother bars at the break,
    /// even when the chart uses faster candles. Gaps and replacement boxes are hard stops.
    private static func recovery(
        _ original: PlaybookV3MotherRange, before next: Double, bars: [Candle],
        step: Double, motherStep: Double
    ) -> PlaybookV3MotherRange? {
        let broken = original.expiresTime
        guard let tail = bars.last, broken < tail.time + step, broken < next,
              original.lower1618 > 0, motherStep >= step else { return nil }
        let start = broken - 2 * motherStep
        let first = PlaybookModelV3Engine.firstIndex(atOrAfter: start, in: bars)
        let count = Int(motherStep / step)
        let last = first + 2 * count - 1
        guard last < bars.count, bars[first].time == start, bars[last].time + step == broken,
              bars[last - count].close < original.low, bars[last].close < original.low,
              (first...last).allSatisfy({ bars[$0].time == start + Double($0 - first) * step })
        else { return nil }

        var result = original
        result.expiresTime = next
        var outside = false
        for i in last..<bars.count {
            let bar = bars[i], close = bar.time + step
            if bar.time >= next { break }
            if bar.time != broken + Double(i - last - 1) * step {
                result.expiresTime = bars[i - 1].time + step
                break
            }
            if result.recoverySweepTime == nil {
                if bar.low < original.lower1618 {
                    result.recoverySweepTime = bar.time
                } else if bar.close >= original.low {
                    return nil
                }
            }
            let motherClose = (close - broken).truncatingRemainder(dividingBy: motherStep) == 0
            if bar.close >= original.mid || (motherClose && outside && bar.close < original.lower1618) {
                result.expiresTime = close
                break
            }
            if motherClose { outside = bar.close < original.lower1618 }
        }
        guard let sweep = result.recoverySweepTime, sweep < result.expiresTime else { return nil }
        return result
    }

    static func compute(
        symbol: String, period: CandlePeriod, candles: [Candle], ranges: [StructureRange],
        m15Candles: [Candle] = [], trendlines: [V19TrendlineRec] = [], btcH1Candles: [Candle] = [],
        settings: PlaybookV3Settings = .default, cutoffTime: Double,
        confirmationMode: StructureConfirmationMode = .bothSides,
        rangePeriod: CandlePeriod? = nil
    ) -> PlaybookModelV3Snapshot {
        let closed = candles.filter { $0.isValid && $0.confirmed && $0.time + period.seconds <= cutoffTime }
            .sorted { $0.time < $1.time }
        let end = (closed.last?.time ?? -period.seconds) + period.seconds
        var windows: [PlaybookV3MotherRange] = []
        for box in ranges where box.readyTime <= end && box.high > box.low && box.low > 0 {
            guard isConfirmed(box, mode: confirmationMode, step: (rangePeriod ?? period).seconds) else { continue }
            if let last = windows.indices.last {
                // Ranges are emitted in confirmation order. At a tie the chart uses the last one.
                guard windows[last].readyTime <= box.readyTime else { continue }
                if windows[last].readyTime == box.readyTime {
                    windows.removeLast()
                } else {
                    windows[last].expiresTime = min(windows[last].expiresTime, box.readyTime)
                }
            }
            var window = PlaybookV3MotherRange(structure: box)
            if let expiry = box.invalidatedAt, expiry <= end {
                window.expiresTime = expiry
            }
            windows.append(window)
        }

        if settings.showM1C {
            var expanded: [PlaybookV3MotherRange] = []
            for (i, window) in windows.enumerated() {
                expanded.append(window)
                let next = i + 1 < windows.count ? windows[i + 1].readyTime : Double.infinity
                if let leg = recovery(window, before: next, bars: closed, step: period.seconds,
                                      motherStep: (rangePeriod ?? period).seconds) {
                    expanded.append(leg)
                }
            }
            windows = expanded
        }

        let snapshot = PlaybookModelV3Engine.evaluate(
            symbol: symbol, chartPeriod: period, sorted: closed, evalPeriod: period,
            m15Candles: m15Candles.filter { $0.confirmed && $0.time + 900 <= end },
            scope: .structure, ranges: windows, trendlines: trendlines.filter { $0.bornTime <= end },
            btcH1Candles: btcH1Candles.filter { $0.confirmed && $0.time + 3600 <= end },
            settings: settings, isLastEvalBarLive: false, cutoffTime: end
        )
        guard snapshot.liveRadar == nil, let current = windows.last, current.readyTime == end, current.expiresTime > end else {
            return snapshot
        }
        // The confirming bar established the range. Only the next bar may sweep or break it.
        let radar = PlaybookV3LiveRadar(
            rangeKey: current.key, rangeScope: .structure, timeframeLabel: period.label,
            kind: .none, stage: .flat, badgeText: "区间已确认",
            headline: "\(confirmationMode.label)已确认 · 等待下一根收盘",
            triggerDetail: "上沿 \(PriceFormatter.format(current.high)) · 下沿 \(PriceFormatter.format(current.low))",
            riskTargetDetail: "监控模型 \(settings.enabledModelSummary)", warningNote: nil,
            factorTags: [], retestRemainingSec: nil, isLong: nil
        )
        return PlaybookModelV3Snapshot(
            fingerprint: snapshot.fingerprint, rangeScope: .structure, timeframeLabel: period.label,
            annotations: snapshot.annotations, liveRadar: radar, historyStats: snapshot.historyStats
        )
    }
}
