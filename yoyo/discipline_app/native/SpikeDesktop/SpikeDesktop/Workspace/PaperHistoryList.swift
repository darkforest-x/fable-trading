import SwiftUI

/// Stitch da72e899b5814d389fb068c6c74be97a. Refresh on fills, not quote ticks.
struct PaperHistoryList: View {
    let session: DesktopOrderSession
    let store: WorkspaceStore
    let palette: TerminalPalette
    @State private var page: DesktopOrder.PaperHistoryPage?
    @State private var errorText: String?
    @State private var offset = 0
    @State private var reload = UUID()
    private let limit = 30

    var body: some View {
        VStack(spacing: 10) {
            if let page {
                HStack(spacing: 12) {
                    Text("共 \(page.total) 笔").foregroundStyle(palette.textSecondary)
                    Spacer()
                    if page.total > limit {
                        Button("上一页") { changePage(offset - limit) }.disabled(offset == 0)
                        Text("\(offset / limit + 1) / \((page.total + limit - 1) / limit)")
                        Button("下一页") { changePage(offset + limit) }.disabled(offset + limit >= page.total)
                    }
                    Button { changePage(0) } label: { Image(systemName: "arrow.clockwise") }
                        .help("刷新历史开仓")
                }.buttonStyle(.plain).font(.callout)
                if page.items.isEmpty {
                    Label("暂无模拟开仓记录", systemImage: "clock.arrow.circlepath")
                        .foregroundStyle(palette.textSecondary).padding(.top, 54)
                } else {
                    ScrollView {
                        LazyVStack(spacing: 12) {
                            ForEach(page.items) { row in
                                PaperHistoryCard(row: row, session: session, store: store, palette: palette)
                            }
                        }
                    }.id(offset)
                }
            } else if let errorText {
                Text(errorText).foregroundStyle(palette.warn).padding(.top, 36)
                Button("重新加载") { changePage(0) }
            } else {
                ProgressView().controlSize(.small).padding(.top, 48)
            }
            Spacer(minLength: 0)
        }
        .onChange(of: session.market?.snapshot.positions) { _, _ in changePage(0) }
        .task(id: reload) {
            guard session.account?.isPaper == true, store.orderSession === session else { return }
            do {
                let result = try await DesktopOrderService().paperHistory(offset: offset, limit: limit)
                guard !Task.isCancelled, session.account?.isPaper == true, store.orderSession === session else { return }
                page = result
            } catch {
                if !Task.isCancelled { errorText = "读取模拟开仓记录失败，\(error.localizedDescription)" }
            }
        }
    }

    private func changePage(_ next: Int) {
        offset = max(0, next)
        page = nil
        errorText = nil
        reload = UUID()
    }
}

private struct PaperHistoryCard: View {
    let row: DesktopOrder.PaperOpening
    let session: DesktopOrderSession
    let store: WorkspaceStore
    let palette: TerminalPalette

    private var status: String {
        switch row.status {
        case .open: return "持仓中"
        case .partial: return "部分平仓"
        case .closed: return "已平仓"
        }
    }

    var body: some View {
        VStack(spacing: 11) {
            HStack(spacing: 6) {
                PaperContractLink(symbol: row.symbol, side: row.side, session: session, store: store, palette: palette)
                Spacer(minLength: 0)
                Text(status).font(.system(size: 11, weight: .medium))
                    .foregroundStyle(row.status == .closed ? palette.textSecondary : palette.accent)
                    .padding(.horizontal, 7).padding(.vertical, 3)
                    .background(palette.controlTrackBg, in: RoundedRectangle(cornerRadius: 4))
            }
            HStack(alignment: .firstTextBaseline) {
                Text("已实现盈亏 (USDT)").foregroundStyle(palette.textSecondary)
                Spacer()
                let net = row.net
                Text(net?.formatted(.number.precision(.fractionLength(2)).sign(strategy: .always())) ?? "—")
                    .font(.system(size: 19, weight: .semibold))
                    .foregroundStyle((net ?? 0) > 0 ? palette.bull : (net ?? 0) < 0 ? palette.bear : palette.textPrimary)
            }
            .help("已平部分扣除开平仓手续费后的盈亏，未平仓部分不计入")
            Rectangle().fill(palette.hairline).frame(height: 1)
            HStack(spacing: 14) {
                metric("开仓金额 (U)", DesktopOrder.number(row.notional)?.formatted(.number.precision(.fractionLength(2))))
                    .help("同一仓位全部开仓与加仓成交金额之和")
                metric("开仓费用 (U)", DesktopOrder.number(row.entryFee)?.formatted(.number.precision(.fractionLength(2...6))))
            }
            HStack(spacing: 14) {
                metric("开仓均价", price(row.entry))
                metric("平仓均价", price(row.exit))
            }
            HStack(spacing: 14) {
                metric("开仓时间", time(row.opened))
                metric("平仓时间", row.closed.map(time))
            }
        }
        .modifier(PaperCardSurface(palette: palette))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("paper.history.\(row.id)")
    }

    private func metric(_ name: String, _ value: String?) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(name).font(.system(size: 11.5)).foregroundStyle(palette.textSecondary)
            Text(value ?? "—").fontWeight(.medium).lineLimit(1).minimumScaleFactor(0.72)
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    private func price(_ raw: String?) -> String? {
        DesktopOrder.number(raw)?.formatted(.number.precision(.significantDigits(1...10)).grouping(.never))
    }

    private static let timestamp: DateFormatter = {
        let date = DateFormatter()
        date.locale = Locale(identifier: "en_US_POSIX")
        date.timeZone = TimeZone(identifier: "Asia/Shanghai")
        date.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return date
    }()

    private func time(_ epoch: Double) -> String {
        Self.timestamp.string(from: Date(timeIntervalSince1970: epoch))
    }
}
