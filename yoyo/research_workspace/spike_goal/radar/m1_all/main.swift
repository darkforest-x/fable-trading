// Offline native V3 M1-family labels and macOS chart renderer.
import AppKit
import SwiftUI
@testable import SpikeChartArchive

private struct ExportError: Error, CustomStringConvertible {
    let description: String
    init(_ message: String) { description = message }
}

private enum Clock: String {
    case m15 = "15m"
    case h1 = "1h"

    var period: CandlePeriod { self == .m15 ? .m15 : .h1 }
    var seconds: Double { self == .m15 ? 900 : 3600 }
}

private struct Packet {
    let symbol: String
    let week: String
    let start: Double
    let end: Double
    let high: Double
    let low: Double
    let quarterBars: [Candle]
    let hourlyBars: [Candle]
    let fourHourBars: [Candle]
    let rows: [Any]
    let render: Bool

    init(_ object: [String: Any]) throws {
        guard let symbol = object["symbol"] as? String,
              let week = object["week"] as? String,
              let startValue = Self.number(object["start"]),
              let endValue = Self.number(object["end"]),
              let high = Self.number(object["high"]),
              let low = Self.number(object["low"]),
              let rawBars = object["bars"] as? [[Any]],
              let rows = object["rows"] as? [Any] else {
            throw ExportError("Malformed packet: expected symbol, week, start, end, high, low, bars, rows")
        }
        self.symbol = symbol
        self.week = week
        self.start = Self.epochSeconds(startValue)
        self.end = Self.epochSeconds(endValue)
        self.high = high
        self.low = low
        self.rows = rows
        self.render = (object["render"] as? Bool) ?? true
        self.quarterBars = try Self.candles(rawBars, name: "15m")
        self.hourlyBars = try Self.candles(object["hourly"] as? [[Any]] ?? [], name: "H1")
        self.fourHourBars = try Self.candles(object["fourHour"] as? [[Any]] ?? [], name: "4H")
        guard self.end > self.start, self.low > 0, self.high > self.low,
              self.quarterBars.count >= 96,
              self.quarterBars == self.quarterBars.sorted(by: { $0.time < $1.time }) else {
            throw ExportError("Invalid packet time range or candle ordering")
        }
    }

    private static func candles(_ rawBars: [[Any]], name: String) throws -> [Candle] {
        try rawBars.enumerated().map { index, row in
            guard row.count >= 5,
                  let rawTime = Self.number(row[0]),
                  let open = Self.number(row[1]),
                  let high = Self.number(row[2]),
                  let low = Self.number(row[3]),
                  let close = Self.number(row[4]) else {
                throw ExportError("Malformed \(name) bar at index \(index)")
            }
            let candle = Candle(time: Self.epochSeconds(rawTime), open: open, high: high, low: low, close: close)
            guard candle.isValid else { throw ExportError("Invalid \(name) bar at index \(index)") }
            return candle
        }
    }

    private static func number(_ value: Any?) -> Double? {
        if let number = value as? NSNumber { return number.doubleValue }
        if let string = value as? String { return Double(string) }
        return nil
    }

    private static func epochSeconds(_ value: Double) -> Double {
        value > 100_000_000_000 ? value / 1000 : value
    }
}

private func number(_ value: Any?, _ name: String) throws -> Double {
    if let number = value as? NSNumber, let parsed = Double(number.stringValue) { return parsed }
    if let string = value as? String, let parsed = Double(string) { return parsed }
    throw ExportError("Missing numeric \(name)")
}

private func string(_ value: Any?, _ name: String) throws -> String {
    guard let value = value as? String, !value.isEmpty else {
        throw ExportError("Missing string \(name)")
    }
    return value
}

private func timestampMs(_ seconds: Double?) -> Any {
    guard let seconds, seconds.isFinite else { return NSNull() }
    return seconds * 1000
}

private func finiteNumber(_ value: Double?) -> Any {
    guard let value, value.isFinite else { return NSNull() }
    return value
}

private func h1Bars(from quarterBars: [Candle]) throws -> [Candle] {
    let grouped = Dictionary(grouping: quarterBars) { floor($0.time / 3600) * 3600 }
    var result: [Candle] = []
    for hour in grouped.keys.sorted() {
        guard let group = grouped[hour]?.sorted(by: { $0.time < $1.time }), group.count == 4,
              group[0].time == hour,
              group[1].time == hour + 900,
              group[2].time == hour + 1800,
              group[3].time == hour + 2700 else { continue }
        let bar = Candle(time: hour, open: group[0].open,
                         high: group.map(\.high).max()!, low: group.map(\.low).min()!,
                         close: group[3].close)
        if bar.isValid { result.append(bar) }
    }
    guard result.count >= 12 else { throw ExportError("Insufficient complete synthesized H1 bars") }
    return result
}

private func evaluationBars(_ packet: Packet, clock: Clock) throws -> [Candle] {
    if clock == .m15 { return packet.quarterBars }
    if !packet.hourlyBars.isEmpty { return packet.hourlyBars }
    return try h1Bars(from: packet.quarterBars)
}

private func nativeSnapshot(_ packet: Packet, clock: Clock, cutoff: Double) throws -> PlaybookModelV3Snapshot {
    let week = V19WeekRange(weekKey: packet.week, startTime: packet.start,
                            readyTime: packet.start + 86400, expiresTime: packet.end,
                            high: packet.high, low: packet.low)
    let evalBars = try evaluationBars(packet, clock: clock)
    let trendlineCutoff = clock == .h1 ? floor(cutoff / 3600) * 3600 : cutoff
    let chartHistory = evalBars.filter { $0.time + clock.seconds <= trendlineCutoff + 1 }
    let fourHourHistory = packet.fourHourBars.filter { $0.time + 14400 <= trendlineCutoff + 1 }
    let trendlines = SpikeCloudV19Engine.compute4HTrendlines(
        chartCandles: chartHistory, chartPeriod: clock.period,
        nativeH4Candles: fourHourHistory, cutoffTime: trendlineCutoff)
    return PlaybookModelV3Engine.compute(
        symbol: packet.symbol, chartPeriod: clock.period, evalCandles: evalBars,
        evalPeriod: clock.period, m15Candles: packet.quarterBars, weeks: [week],
        trendlines: trendlines, isLastEvalBarLive: false, cutoffTime: cutoff)
}

private func matchingAnnotation(
    _ snapshot: PlaybookModelV3Snapshot,
    model: String,
    originMs: Double,
    event: String,
    stage: String
) throws -> PlaybookV3Annotation {
    let found = snapshot.annotations.filter {
        $0.kind.rawValue == model && abs($0.originTime * 1000 - originMs) < 0.5
    }
    guard found.count == 1, let annotation = found.first else {
        throw ExportError("\(stage) native \(model) annotation count=\(found.count) for \(event)")
    }
    return annotation
}

private func nativePeak(
    _ annotation: PlaybookV3Annotation,
    bars: [Candle],
    rangeReady: Double,
    rangeExpires: Double
) throws -> (time: Double, price: Double, pct: Double) {
    guard let entryTime = annotation.entryTime, let entryPrice = annotation.entryPrice,
          entryPrice > 0 else { throw ExportError("Native annotation has no entry") }
    let r0 = PlaybookModelV3Engine.firstIndex(atOrAfter: rangeReady, in: bars)
    let r1 = bars.lastIndex(where: { $0.time < rangeExpires }) ?? -1
    guard r0 < bars.count, r1 >= r0 else { throw ExportError("Missing bars in NY Monday range") }

    // Match PlaybookModelV3Engine.resolveOutcome exactly, including its r0 fallback
    // when entryTime sorts after the last chart candle in a final partial H1 hour.
    let index = PlaybookModelV3Engine.firstIndex(atOrAfter: entryTime, in: bars)
    let startIndex = index < bars.count ? index : r0
    var bestIndex = min(r1, startIndex)
    var bestPrice = annotation.isLong ? bars[bestIndex].high : bars[bestIndex].low
    if startIndex < r1 {
        for i in (startIndex + 1)...r1 {
            let candidate = annotation.isLong ? bars[i].high : bars[i].low
            if (annotation.isLong && candidate > bestPrice) || (!annotation.isLong && candidate < bestPrice) {
                bestPrice = candidate
                bestIndex = i
            }
        }
    }
    let pct = annotation.isLong
        ? max(0, (bestPrice - entryPrice) / max(entryPrice, 1e-9) * 100)
        : max(0, (entryPrice - bestPrice) / max(entryPrice, 1e-9) * 100)
    guard bestPrice.isFinite, pct.isFinite else { throw ExportError("Non-finite native peak") }
    return (bars[bestIndex].time, bestPrice, pct)
}

@MainActor private func render(
    packet: Packet,
    clock: Clock,
    row: [String: Any],
    annotation: PlaybookV3Annotation,
    full: PlaybookModelV3Snapshot,
    targetTime: Double
) throws {
    guard let path = row["path"] as? String, !path.isEmpty else { return }
    guard path.hasPrefix("/") else { throw ExportError("Chart path must be absolute") }
    guard !FileManager.default.fileExists(atPath: path) else { return }

    let quarterBars = packet.quarterBars
    let chartBars = try evaluationBars(packet, clock: clock)
    let step = clock.seconds
    let last = chartBars.lastIndex(where: { $0.time <= targetTime + 22 * step })
    guard let last, let origin = chartBars.firstIndex(where: { $0.time == annotation.originTime }) else {
        throw ExportError("Missing native chart bounds for \(annotation.kind.rawValue)")
    }
    let monday = quarterBars.filter { $0.time >= packet.start && $0.time < packet.start + 86400 }
    guard monday.count == 96,
          let mondayHigh = monday.first(where: { $0.high == packet.high }),
          let mondayLow = monday.first(where: { $0.low == packet.low }) else {
        throw ExportError("Missing Monday 15m wick for \(packet.symbol) \(packet.week)")
    }
    let span = packet.high - packet.low
    let levels = MondayLevelsPayload(
        symbol: packet.symbol, timezone: "America/New_York", week: packet.week,
        startMs: packet.start * 1000, endMs: (packet.start + 86400) * 1000,
        expiresMs: packet.end * 1000, state: "ready", high: packet.high, low: packet.low,
        highMs: mondayHigh.time * 1000, lowMs: mondayLow.time * 1000,
        upper: packet.high + span * 0.618, lower: packet.low - span * 0.618,
        displayPrevious: false, currentWeek: packet.week)

    let targetBar = chartBars[last]
    let context = try nativeSnapshot(packet, clock: clock, cutoff: targetBar.time + step)
    let oppositeKinds: Set<PlaybookModelKind> = annotation.isLong ? [.m1b, .m1d] : [.m1a, .m1c]
    let watches = context.annotations.filter {
        oppositeKinds.contains($0.kind) && $0.stage == .watching &&
            $0.originTime == targetTime && $0.originPrice == annotation.targetPrice
    }
    let radar = PlaybookV3LiveRadar(
        rangeKey: packet.week, rangeScope: annotation.rangeScope, timeframeLabel: full.timeframeLabel,
        kind: annotation.kind, stage: annotation.stage, badgeText: annotation.kind.rawValue,
        headline: "", triggerDetail: "", riskTargetDetail: "", warningNote: nil,
        factorTags: annotation.factorTags, qualityScore: annotation.qualityScore,
        retestRemainingSec: nil, isLong: annotation.isLong)
    let snapshot = PlaybookModelV3Snapshot(
        fingerprint: full.fingerprint, rangeScope: full.rangeScope,
        timeframeLabel: full.timeframeLabel, annotations: [annotation] + watches, liveRadar: radar)

    _ = CoinIconProvider.shared.asset(for: packet.symbol)
    let controller = ChartCanvasController()
    ChartLayoutMetrics.rightAxisWidth = packet.low < 0.0001 ? 104 : 72
    let lead = min(126, max(64, Int((annotation.originTime - mondayLow.time) / step) + 10))
    let count = max(190, last - origin + lead)
    let visibleStart = clock == .h1
        ? max(0, (chartBars.firstIndex(where: { $0.time >= packet.start }) ?? 12) - 12)
        : 0
    let width = max(1355 - ChartLayoutMetrics.rightAxisWidth,
                    ceil(CGFloat(count) * 2.4 / 0.85))
    let size = CGSize(width: width + ChartLayoutMetrics.rightAxisWidth, height: 725)
    controller.spacing = width * 0.85 / CGFloat(count)
    controller.rightOffsetBars = width * 0.15 / controller.spacing
    controller.hasInitializedFit = true
    controller.viewportWidth = width

    var config = ChartOverlayConfig()
    config.removeLegendStudy(.structureRange)
    config.indicatorsExpanded = false
    config.playbookHudCollapsed = true
    config.showCloud = false
    config.showTrendline = false
    let chart = DesktopCandleCanvas(
        symbol: packet.symbol, period: clock.period, bars: Array(chartBars[visibleStart...last]), indicators: .empty,
        cloudV19: .empty, playbookSnapshot: snapshot, momentumV1: .empty,
        spikeBurstV1: .empty, spikeBurstV9: .empty, spikeBurstV131: .empty,
        fanshenV1: .empty, stochastic: .empty, indicatorSettings: .default,
        candleStyle: .default, defaultFibSettings: .default, glassMode: .solid,
        mondayLevels: levels, historicalMondays: [], monthRanges: [], mergedMonthRanges: [],
        structureRanges: [], structurePinned: false, onPinStructure: { _ in },
        activeTrendline: nil, trendlineStatus: nil, trendlineReason: nil,
        isTrendlineFocusMode: false, eventMarkers: [], paperTrades: [], priceAlerts: [],
        replayPayload: nil, drawings: [], activeTool: .select, magnetMode: .off,
        drawingsLocked: true, isLoadingMoreHistory: false, isBarReplayActive: true,
        isReplayPicking: false, isBarReplayLoading: false, replayCutoffTime: nil,
        symbolFlag: nil, isKeyboardCaptureSuspended: true, invertTrackpadHorizontal: false,
        config: .constant(config), controller: controller, palette: .dark,
        onCommitDrawing: { _ in }, onUpdateDrawing: { _, _ in }, onDuplicateDrawing: { _ in },
        onPersistDrawings: {}, onSelectDrawing: { _ in }, onDeleteDrawing: { _ in },
        onClearDrawings: {}, onRequestTextAnnotation: { _ in }, onEditTextDrawing: { _ in },
        onAddPriceAlert: { _ in }, onUpdatePriceAlert: { _, _ in }, onDeletePriceAlert: { _ in },
        onToggleFlag: {}, onSetFlag: { _ in }, onOpenIndicatorSettings: { _ in },
        onOpenFibSettings: { _ in }, onOpenChartSettings: {}, onQuickPeriodDigit: { _ in },
        onQuickScreenshot: {}, onShortcutTool: { _ in }, onEscapeTool: {}, onStepSymbol: { _ in },
        onQuickSymbolType: { _ in }, onLoadMoreHistory: {}, onReplayPeriodChange: { _ in },
        onExitReplay: {}, onStartStrategyAutoPlay: {}, onPickReplayCutIndex: { _ in },
        onBarReplayTogglePlay: {}, onBarReplayStepForward: {})
    let content = chart.frame(width: size.width, height: size.height)
        .environment(\.appDensity, .comfortable)
        .environment(\.displayScale, 2).environment(\.colorScheme, .dark)
        .environment(\.locale, Locale(identifier: "zh_CN"))
    let renderer = ImageRenderer(content: content)
    renderer.scale = 2
    renderer.isOpaque = true
    guard let image = renderer.cgImage,
          let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else {
        throw ExportError("Cannot rasterize \(path)")
    }
    try png.write(to: URL(fileURLWithPath: path), options: .atomic)
}

@MainActor private func processRow(_ packet: Packet, raw: Any) -> [String: Any] {
    let row = raw as? [String: Any] ?? [:]
    let event = (row["event"] as? String) ?? "missing event"
    let clockName = (row["clock"] as? String) ?? "missing clock"
    do {
        guard let clock = Clock(rawValue: try string(row["clock"], "clock")) else {
            throw ExportError("Unsupported clock \(clockName)")
        }
        let model = try string(row["model"], "model")
        guard ["M1-A", "M1-B", "M1-C", "M1-D"].contains(model) else {
            throw ExportError("Unsupported M1 model \(model)")
        }
        let originMs = try number(row["origin"], "origin")
        let observedAt = try number(row["t"], "t") / 1000
        let full = try nativeSnapshot(packet, clock: clock, cutoff: packet.end)
        let firstSnapshot = try nativeSnapshot(packet, clock: clock, cutoff: observedAt)
        let first = try matchingAnnotation(firstSnapshot, model: model, originMs: originMs,
                                           event: event, stage: "first-seen")
        let historical = try matchingAnnotation(full, model: model, originMs: originMs,
                                                event: event, stage: "historical")
        guard let firstEntryTime = first.entryTime, let firstEntryPrice = first.entryPrice,
              let historicalEntryTime = historical.entryTime, let historicalEntryPrice = historical.entryPrice,
              let firstScore = first.qualityScore?.score,
              let historicalScore = historical.qualityScore?.score else {
            throw ExportError("Missing native entry or score for \(event)")
        }
        let eventPlanTime = try number(row["plan_time"], "plan_time")
        let eventReference = try number(row["reference"], "reference")
        let eventMSB = try number(row["msb"], "msb")
        let eventScore = try number(row["score"], "score")
        let completeNativeContext = !packet.fourHourBars.isEmpty &&
            (clock == .m15 || !packet.hourlyBars.isEmpty)
        guard abs(firstEntryTime * 1000 - eventPlanTime) < 0.5,
              abs(firstEntryPrice - eventReference) < 1e-10,
              let firstConfirmTime = first.msbConfirmedTime,
              abs(firstConfirmTime * 1000 - eventMSB) < 0.5,
              !completeNativeContext || Double(firstScore) == eventScore else {
            throw ExportError("First-seen native mismatch for \(event): entry=\(firstEntryTime * 1000)/\(eventPlanTime), price=\(firstEntryPrice)/\(eventReference), msb=\((first.msbConfirmedTime ?? -1) * 1000)/\(eventMSB), score=\(firstScore)/\(eventScore)")
        }

        let evalBars = try evaluationBars(packet, clock: clock)
        let computedPeak = try nativePeak(historical, bars: evalBars,
                                          rangeReady: packet.start + 86400, rangeExpires: packet.end)
        let nativePeakTime = historical.targetTime ?? computedPeak.time
        let nativePeakPrice = historical.targetPrice ?? computedPeak.price
        let nativeTPPct = historical.isLong
            ? max(0, (nativePeakPrice - historicalEntryPrice) / max(historicalEntryPrice, 1e-9) * 100)
            : max(0, (historicalEntryPrice - nativePeakPrice) / max(historicalEntryPrice, 1e-9) * 100)
        let signalTime = historicalEntryTime + 900
        let nativePeakBeforeEntry = nativePeakTime < historicalEntryTime
        let peakTime = nativePeakBeforeEntry ? signalTime : nativePeakTime
        let peakPrice = nativePeakBeforeEntry ? historicalEntryPrice : nativePeakPrice
        let tpPct = nativePeakBeforeEntry ? 0 : nativeTPPct
        guard nativePeakPrice.isFinite, nativeTPPct.isFinite, peakPrice.isFinite, tpPct.isFinite else {
            throw ExportError("Non-finite native historical TP")
        }

        if !nativePeakBeforeEntry, packet.render && (row["render"] as? Bool ?? true), tpPct > 3,
           let path = row["path"] as? String, !path.isEmpty,
           !FileManager.default.fileExists(atPath: path) {
            try render(packet: packet, clock: clock, row: row, annotation: historical,
                       full: full, targetTime: peakTime)
        }
        let entryTime = historical.entryTime ?? historicalEntryTime
        return [
            "event": event,
            "clock": clock.rawValue,
            "score": historicalScore,
            "first_score": firstScore,
            "event_score": eventScore,
            "score_mismatch": Double(firstScore) != eventScore || Double(historicalScore) != eventScore,
            "sweep_ms": historical.originTime * 1000,
            "sweep_price": historical.originPrice,
            "msb": finiteNumber(historical.msbPrice),
            "confirm_ms": timestampMs(historical.msbConfirmedTime),
            "signal_ms": entryTime * 1000 + 900000,
            "signal_price": historicalEntryPrice,
            "retest_ms": timestampMs(historical.retestExtremeTime),
            "retest_price": finiteNumber(historical.retestExtremePrice),
            "zone_low": finiteNumber(historical.zoneLow),
            "zone_high": finiteNumber(historical.zoneHigh),
            "peak_ms": peakTime * 1000,
            "peak": peakPrice,
            "tp_pct": tpPct,
            "native_peak_ms": nativePeakTime * 1000,
            "native_peak": nativePeakPrice,
            "native_tp_pct": nativeTPPct,
            "native_peak_before_entry": nativePeakBeforeEntry,
            "entry_label": historical.entryLabel as Any? ?? NSNull(),
            "first_retest_ms": timestampMs(first.retestExtremeTime),
            "first_retest_price": finiteNumber(first.retestExtremePrice),
            "first_entry_label": first.entryLabel as Any? ?? NSNull(),
            "first_zone_low": finiteNumber(first.zoneLow),
            "first_zone_high": finiteNumber(first.zoneHigh),
            "native_peak_same_hour_before_entry": clock == .h1 && nativePeakTime < entryTime &&
                floor(nativePeakTime / 3600) == floor(entryTime / 3600),
            "render_skipped_reason": nativePeakBeforeEntry ? "native_peak_before_entry" : NSNull()
        ]
    } catch {
        return ["event": event, "clock": clockName, "error": String(describing: error)]
    }
}

@main struct M1FamilyExport {
    @MainActor static func main() {
        _ = NSApplication.shared
        NSApp.setActivationPolicy(.prohibited)
        while let line = readLine() {
            do {
                let data = Data(line.utf8)
                guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                    throw ExportError("Packet must be a JSON object")
                }
                let packet = try Packet(object)
                let result = packet.rows.map { processRow(packet, raw: $0) }
                let output = try JSONSerialization.data(withJSONObject: result, options: [.fragmentsAllowed])
                FileHandle.standardOutput.write(output + Data([10]))
            } catch {
                FileHandle.standardError.write(Data("fatal packet error: \(error)\n".utf8))
                exit(1)
            }
        }
    }
}
