import Foundation

extension ChartTabState {
    var canJumpToTime: Bool {
        !barReplayActive && !barReplayPicking && !barReplayLoading && !replayLoading && replayPayload == nil
    }

    /// Resolve before moving the viewport. A cancelled or missing date must leave the chart untouched.
    func jumpToTime(
        _ target: Double,
        fetch: (String, CandlePeriod, Double) async -> [Candle] = {
            await MonitorAPI.shared.chartHistory(symbol: $0, period: $1, around: $2)
        }
    ) async -> Bool {
        guard canJumpToTime, target > 0, target <= Date().timeIntervalSince1970, !Task.isCancelled else { return false }
        let pair = symbol, interval = period, token = controller.focusToken
        let window: ChartHistoryWindow?
        if repo.activeSymbol == pair, repo.activePeriod == interval,
           ChartHistoryWindow.containing(target, in: repo.candles, period: interval) != nil {
            window = nil
        } else if let current = controller.historyWindow,
                  ChartHistoryWindow.containing(target, in: current.bars, period: interval) != nil {
            window = current
        } else {
            let result = await fetch(pair, interval, target)
            guard !Task.isCancelled, symbol == pair, period == interval, canJumpToTime,
                  token == controller.focusToken else { return false }
            window = ChartHistoryWindow(bars: result)
        }
        let bars = window?.bars ?? repo.candles
        guard let bar = ChartHistoryWindow.containing(target, in: bars, period: interval) else { return false }
        controller.centerHistory(target: target, open: bar.time, window: window, bars: bars, period: interval)
        if isActive {
            ensureHistoricalMondaysCover(aroundSec: bar.time)
            ensureH4Covers(timeSeconds: bar.time)
        }
        return true
    }

    /// Page in either direction without filling the gap between a remote date and today.
    func extendHistoryWindowIfNeeded() {
        guard isActive, canJumpToTime, historyPageTask == nil, Date() >= historyRetryAfter,
              let window = controller.historyWindow,
              let first = window.bars.first, let last = window.bars.last else { return }
        let visible = controller.viewportWidth / controller.spacing
        let right = controller.rightOffsetBars
        let older = Double(window.bars.count - 1) + right - visible < 55
        guard older || right > -55 else { return }
        let pair = symbol, interval = period
        let target = older ? first.time - interval.seconds : last.time + interval.seconds
        guard target > 0, target + interval.seconds <= Date().timeIntervalSince1970 else { return }
        historyPageTask = Task { [weak self] in
            let page = await MonitorAPI.shared.chartHistory(symbol: pair, period: interval, around: target)
            guard let self, !Task.isCancelled else { return }
            self.historyPageTask = nil
            guard self.symbol == pair, self.period == interval, self.canJumpToTime,
                  self.controller.historyWindow?.id == window.id else { return }
            guard self.controller.extendHistory(page, older: older, period: interval) else {
                self.historyRetryAfter = Date().addingTimeInterval(4)
                return
            }
            self.ensureHistoricalMondaysCover(aroundSec: target)
            if older { self.ensureH4Covers(timeSeconds: target) }
        }
    }
}

extension ChartCanvasController {
    func extendHistory(_ page: [Candle], older: Bool, period: CandlePeriod) -> Bool {
        guard let bars = historyWindow?.bars, let first = bars.first, let last = bars.last else { return false }
        if older {
            let prefix = page.prefix { $0.time < first.time }
            guard prefix.last?.time == first.time - period.seconds else { return false }
            historyWindow = ChartHistoryWindow(bars: prefix + bars)
        } else {
            let suffix = page.drop { $0.time <= last.time }
            guard suffix.first?.time == last.time + period.seconds else { return false }
            historyWindow = ChartHistoryWindow(bars: bars + suffix)
            rightOffsetBars = (glide?.offset(at: Date()) ?? rightOffsetBars) - CGFloat(suffix.count)
            glide = nil
        }
        return true
    }
}

enum ChartDatePickerMode {
    case history, replay

    /// Round-trip the typed values so Foundation cannot normalize an invalid day or clock.
    static func parseHistoryDate(day: String, clock: String) -> Date? {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "Asia/Shanghai")
        formatter.dateFormat = "yyyy-MM-dd HH:mm"
        formatter.isLenient = false
        let value = day.trimmingCharacters(in: .whitespacesAndNewlines) + " " +
            clock.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let date = formatter.date(from: value), formatter.string(from: date) == value else { return nil }
        return date
    }
}
