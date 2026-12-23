// Offline client for the real macOS chart. No WorkspaceStore or feed subscriptions.
import AppKit
import SwiftUI
@testable import SpikeChartArchive

private struct Packet: Decodable {
    let symbol, week: String
    let start, end, high, low: Double
    let bars: [[Double]]
    let images: [[String: String]]
}

private struct ExportError: Error, CustomStringConvertible {
    let description: String
    init(_ message: String) { description = message }
}

private typealias Row = [String: String]

private func verifiedAnnotation(_ row: Row, _ snapshot: PlaybookModelV3Snapshot) throws -> PlaybookV3Annotation {
    let event = row["event"] ?? "missing event"
    guard let ann = snapshot.annotations.first(where: {
        $0.kind == .m1a && $0.originTime * 1000 == Double(row["sweep_ms"] ?? "")
    }), let entry = ann.entryTime, let target = ann.targetTime, let peak = ann.targetPrice,
        let trigger = ann.entryPrice, let retest = ann.retestExtremeTime,
        let msbTime = ann.msbConfirmedTime, !ann.isProjectedTarget,
        let score = ann.qualityScore?.score else {
        throw ExportError("Missing native M1-A or historical target for \(event)")
    }
    let values: [String: Double] = [
        "signal_ms": (entry + 900) * 1000, "signal_price": trigger,
        "sweep_low": ann.originPrice, "confirm_ms": msbTime * 1000, "msb": ann.msbPrice ?? .nan,
        "zone_high": ann.zoneHigh ?? .nan, "retest_ms": retest * 1000,
        "retest_low": ann.retestExtremePrice ?? .nan, "peak_ms": target * 1000,
        "peak": peak, "score": Double(score), "tp_pct": (peak / trigger - 1) * 100
    ]
    for (key, value) in values {
        guard let raw = row[key], let expected = Double(raw), value.isFinite, value == expected else {
            throw ExportError("Archive mismatch \(event) \(key) \(value) vs \(row[key] ?? "-")")
        }
    }
    return ann
}

@MainActor private func render(_ packet: Packet) throws {
    let bars = packet.bars.map { Candle(time: $0[0], open: $0[1], high: $0[2], low: $0[3], close: $0[4]) }
    let week = V19WeekRange(weekKey: packet.week, startTime: packet.start,
                            readyTime: packet.start + 86400, expiresTime: packet.end,
                            high: packet.high, low: packet.low)
    let monday = bars.filter { $0.time >= packet.start && $0.time < packet.start + 86400 }
    guard monday.count == 96, let high = monday.first(where: { $0.high == packet.high }),
          let low = monday.first(where: { $0.low == packet.low }) else {
        throw ExportError("Missing Monday wick for \(packet.symbol) \(packet.week)")
    }
    let span = packet.high - packet.low
    let levels = MondayLevelsPayload(
        symbol: packet.symbol, timezone: "America/New_York", week: packet.week,
        startMs: packet.start * 1000, endMs: (packet.start + 86400) * 1000,
        expiresMs: packet.end * 1000, state: "ready", high: packet.high, low: packet.low,
        highMs: high.time * 1000, lowMs: low.time * 1000, upper: packet.high + span * 0.618,
        lower: packet.low - span * 0.618, displayPrevious: false, currentWeek: packet.week)
    let full = PlaybookModelV3Engine.compute(
        symbol: packet.symbol, chartPeriod: .m15, evalCandles: bars, evalPeriod: .m15,
        m15Candles: bars, weeks: [week], isLastEvalBarLive: false, cutoffTime: packet.end)
    _ = CoinIconProvider.shared.asset(for: packet.symbol)
    for row in packet.images {
        let a = try verifiedAnnotation(row, full)
        guard let file = row["path"], let target = a.targetTime,
              let last = bars.lastIndex(where: { $0.time <= target + 22 * 900 }),
              let origin = bars.firstIndex(where: { $0.time == a.originTime }) else {
            throw ExportError("Missing chart bounds")
        }
        // Keep this wave and only a native opposite watch sitting on its
        // exact peak. Resolve the watch at the last visible candle close.
        let context = PlaybookModelV3Engine.compute(
            symbol: packet.symbol, chartPeriod: .m15, evalCandles: bars, evalPeriod: .m15,
            m15Candles: bars, weeks: [week], isLastEvalBarLive: false,
            cutoffTime: bars[last].time + 900)
        let watches = context.annotations.filter {
            ($0.kind == .m1d || $0.kind == .m1b) && $0.stage == .watching &&
                $0.originTime == target && $0.originPrice == a.targetPrice
        }
        let radar = PlaybookV3LiveRadar(
            rangeKey: packet.week, rangeScope: a.rangeScope, timeframeLabel: full.timeframeLabel,
            kind: a.kind, stage: a.stage, badgeText: a.kind.rawValue, headline: "",
            triggerDetail: "", riskTargetDetail: "", warningNote: nil, factorTags: a.factorTags,
            qualityScore: a.qualityScore, retestRemainingSec: nil, isLong: a.isLong)
        let snapshot = PlaybookModelV3Snapshot(
            fingerprint: full.fingerprint, rangeScope: full.rangeScope,
            timeframeLabel: full.timeframeLabel, annotations: [a] + watches, liveRadar: radar)
        let ctrl = ChartCanvasController()
        ChartLayoutMetrics.rightAxisWidth = packet.low < 0.0001 ? 104 : 72
        // Preserve readable candles on long moves. The native overlay hides
        // labels below 2.2 points per bar. Grow the plot before reaching it.
        let lead = min(126, max(64, Int((a.originTime - low.time) / 900) + 10))
        let count = max(190, last - origin + lead)
        let width = max(1355 - ChartLayoutMetrics.rightAxisWidth, ceil(CGFloat(count) * 2.4 / 0.85))
        let size = CGSize(width: width + ChartLayoutMetrics.rightAxisWidth, height: 725)
        ctrl.spacing = width * 0.85 / CGFloat(count)
        ctrl.rightOffsetBars = width * 0.15 / ctrl.spacing
        ctrl.hasInitializedFit = true
        ctrl.viewportWidth = width
        var config = ChartOverlayConfig()
        config.removeLegendStudy(.structureRange)
        config.indicatorsExpanded = false
        config.playbookHudCollapsed = true
        config.showCloud = false
        config.showTrendline = false
        let chart = DesktopCandleCanvas(
            symbol: packet.symbol, period: .m15, bars: Array(bars[...last]), indicators: .empty,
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
            config: .constant(config), controller: ctrl, palette: .dark,
            onCommitDrawing: { _ in }, onUpdateDrawing: { _,_ in }, onDuplicateDrawing: { _ in },
            onPersistDrawings: {}, onSelectDrawing: { _ in }, onDeleteDrawing: { _ in },
            onClearDrawings: {}, onRequestTextAnnotation: { _ in }, onEditTextDrawing: { _ in },
            onAddPriceAlert: { _ in }, onUpdatePriceAlert: { _,_ in }, onDeletePriceAlert: { _ in },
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
            throw ExportError("Cannot rasterize \(file)")
        }
        try png.write(to: URL(fileURLWithPath: file), options: .atomic)
    }
}

@main struct SpikeExport {
    @MainActor static func main() {
        _ = NSApplication.shared
        NSApp.setActivationPolicy(.prohibited)
        do {
            while let line = readLine() {
                try autoreleasepool {
                    try render(JSONDecoder().decode(Packet.self, from: Data(line.utf8)))
                }
                FileHandle.standardOutput.write(Data("OK\n".utf8))
            }
        } catch {
            FileHandle.standardError.write(Data("\(error)\n".utf8))
            exit(1)
        }
    }
}
