import SwiftUI

/// A scored row carries the actual first-touch minute, including for past weeks of the same contract.
struct ScoredTouchChart: View {
    let touch: ScoredTouch
    let active: Bool
    let onBack: () -> Void
    let onLive: () -> Void

    @Environment(SessionStore.self) private var session
    @Environment(AccountStore.self) private var account
    @Environment(FibStore.self) private var fib
    @Environment(ChartStyle.self) private var style
    @State private var window: ScoredTouchWindow?
    @State private var range: FibRange?
    @State private var error: String?
    @State private var retry = 0

    private struct Request: Equatable {
        let period: CandlePeriod
        let connection: Connection?
        let active: Bool
        let retry: Int
    }

    var body: some View {
        @Bindable var fib = fib
        let request = Request(period: fib.period, connection: session.connection, active: active, retry: retry)
        VStack(spacing: 0) {
            header
            Divider()
            if let window, window.period == request.period {
                let tick = account.display?.instruments[touch.symbol]?.tick
                let decimals = tick.map { Fmt.decimals(tick: $0) } ?? StrategyFmt.decimals(window.bars.last?.close)
                CandleChart(bars: window.bars, generation: touch.id, period: window.period, decimals: decimals,
                            range: range, innerLines: fib.showInternal, averages: fib.showAverages,
                            cloud: fib.showCloud, markers: markers, focusRange: window.focusRange,
                            timestampFocus: true, focusBarTime: window.focusBarTime, showFocusGuide: true,
                            fitReferenceLevels: false,
                            colors: style.colors, watermark: Fmt.coin(touch.symbol) + "USDT")
                    .id(window.period)
                    .accessibilityValue("触价 K 线 " + Fmt.clock(window.focusBarTime * 1000))
            } else {
                VStack(spacing: 12) {
                    if let error {
                        Text(error).font(.subheadline).foregroundStyle(Color.muted).multilineTextAlignment(.center)
                        Button("重新加载") { retry += 1 }
                    } else {
                        ProgressView("正在定位触价 K 线")
                    }
                }
                .padding().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            Divider()
            PeriodChips(selection: $fib.period)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 12).padding(.vertical, 8)
        }
        .background(Color(uiColor: .systemBackground))
        .task(id: request) {
            guard request.active else { return }
            error = nil
            do {
                let result = try await ScoredTouchWindow.load(touch: touch, period: request.period,
                                                              connection: request.connection)
                try Task.checkCancellation()
                window = result
            } catch {
                guard !Task.isCancelled else { return }
                window = nil
                self.error = error.localizedDescription
            }
        }
        .task(id: active && session.connection != nil) {
            guard active else { return }
            let value = await referenceRange()
            if !Task.isCancelled { range = value }
        }
    }

    private var header: some View {
        HStack(spacing: 8) {
            Button(action: onBack) {
                Image(systemName: "chevron.left").font(.headline).frame(width: 34, height: 44)
            }
            .accessibilityLabel("返回触价列表")
            CoinLogo(coin: Fmt.coin(touch.symbol), size: 30)
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(Fmt.coin(touch.symbol)).font(.headline).lineLimit(1)
                    SidePill(side: touch.direction)
                    ScoreBadge(score: touch.score)
                }
                Text("触价 " + Fmt.clock(touch.candleMs) + " · 北京时间")
                    .font(.caption.monospacedDigit()).foregroundStyle(Color.muted)
            }
            Spacer(minLength: 2)
            Button(action: onLive) {
                Label("实时", systemImage: "forward.end.fill")
                    .font(.subheadline.weight(.semibold)).padding(.horizontal, 10).padding(.vertical, 7)
                    .background(Color.accentColor.opacity(0.1), in: Capsule())
            }
            .foregroundStyle(Color.accentColor)
            .accessibilityLabel("返回实时图表")
        }
        .buttonStyle(.plain).foregroundStyle(Color.ink)
        .padding(.leading, 4).padding(.trailing, 12).padding(.vertical, 5)
    }

    private var markers: [ChartMarker] {
        guard let range else { return [] }
        return [ChartMarker(time: touch.candleMs / 1000, price: touch.side == .upper ? range.upper : range.lower,
                            edge: touch.side, score: touch.score)]
    }

    /// Use the stored event's NY Monday. Early Monday touches can still belong to the preceding range.
    private func referenceRange() async -> FibRange? {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "America/New_York")
        formatter.dateFormat = "yyyy-MM-dd"
        guard let monday = formatter.date(from: touch.week) else { return nil }
        var ny = Calendar(identifier: .gregorian)
        ny.timeZone = formatter.timeZone
        guard let tuesday = ny.date(byAdding: .day, value: 1, to: monday),
              let nextMonday = ny.date(byAdding: .day, value: 7, to: monday),
              let hours = try? await CandleStore.page(symbol: touch.symbol, period: .h1,
                                                      before: Int(tuesday.timeIntervalSince1970), connection: session.connection)
        else { return nil }
        return MondayHistory.completedMondayRange(hours, week: DateInterval(start: monday, end: nextMonday))
    }
}
