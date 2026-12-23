import SwiftUI

/// Stitch 91ef9c7d4bc946798837367c680599bb, shared by resting orders and positions.
struct LiveChartPrompt: View {
    let store: WorkspaceStore
    let chart: PaperChartSession
    let palette: TerminalPalette

    private var environment: String {
        #if DEBUG
        if ProcessInfo.processInfo.environment["SPIKE_ORDER_FIXTURE"] == "1" { return "测试" }
        #endif
        return "实盘"
    }

    private func available(_ review: LiveChartReview) -> Bool {
        store.showTradeLevels && !store.hasModalOverlayOpen && store.paperChartContext == review.context &&
            chart.liveReview?.id == review.id && !chart.sendingLive && store.orderSession?.busy != true &&
            store.orderSession?.review == nil && store.orderSession?.intent == nil
    }

    private func confirm(_ review: LiveChartReview) {
        if let event = NSApp.currentEvent, event.type == .leftMouseUp, event.clickCount > 1 { return }
        Task { @MainActor in
            guard available(review) else { return }
            if let result = await chart.confirmLive(review.id, in: review.context),
               store.paperChartContext == review.context {
                store.showToast(result)
                await store.orderSession?.refresh()
            }
        }
    }

    var body: some View {
        Group {
            if let review = chart.liveReview {
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 12) { details(review); actions(review) }
                    VStack(alignment: .trailing, spacing: 8) { details(review); actions(review) }
                }
            } else if chart.sendingLive {
                HStack { ProgressView().controlSize(.small); Text("正在核对实盘修改") }
            }
        }
        .font(.system(size: 12, weight: .medium)).buttonStyle(.plain)
        .foregroundStyle(palette.textPrimary)
        .padding(9).background(palette.cardElevatedBg, in: RoundedRectangle(cornerRadius: 10))
        .shadow(color: Color.black.opacity(0.15), radius: 6)
    }

    private func details(_ review: LiveChartReview) -> some View {
        let symbol = PriceFormatter.shortSymbol(review.context.symbol)
        let kind = review.positionDrag == nil ? "挂单" : "持仓"
        let side = review.long ? "多" : "空"
        return VStack(alignment: .leading, spacing: 3) {
            Text("\(environment) · \(review.context.account.name) · \(symbol) \(side) · \(kind)")
                .foregroundStyle(palette.warn)
            Text("\(review.label)   \(review.oldPrice.description) → \(review.price.description)")
                .monospacedDigit().fontWeight(.semibold)
        }
    }

    private func actions(_ review: LiveChartReview) -> some View {
        HStack(spacing: 14) {
            Button("取消") { if chart.liveReview?.id == review.id { chart.cancelDrag() } }
                .foregroundStyle(palette.textSecondary)
            Button { confirm(review) } label: {
                Text("确认\(environment)修改").fontWeight(.semibold).foregroundStyle(palette.accent)
                    .padding(.horizontal, 11).frame(height: 29).background(palette.accentSoft, in: Capsule())
            }
            .disabled(!available(review))
        }
    }
}
