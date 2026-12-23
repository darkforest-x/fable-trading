import Foundation

/// An account snapshot lists every position, but each quote belongs to just
/// one requested market. Never value another contract or a later position
/// revision with the selected chart's price.
struct PaperPositionValues {
    let last, notional, pnl: Decimal
    let exposure, balanceReturn: Decimal?

    init?(row: DesktopOrder.Position, position: PaperChartPosition, cash: Decimal, latest: Decimal?) {
        guard row.id == position.id, row.symbol == position.symbol, row.protectionRevision == position.revision,
              row.side == (position.long ? "long" : "short"),
              DesktopOrder.number(row.remaining) == position.remaining,
              DesktopOrder.number(row.entry) == position.entry else { return nil }
        last = latest ?? position.mark
        guard last > 0 else { return nil }
        notional = position.remaining * last
        pnl = position.floatingPnL(at: last)
        exposure = cash > 0 ? notional / cash : nil
        balanceReturn = cash > 0 ? pnl * 100 / cash : nil
    }
}

extension DesktopOrder.Position {
    var openTargets: [(index: Int, price: String)] {
        let completed = Set(stages ?? [])
        return (takeProfitPrices ?? []).enumerated().compactMap { index, price in
            guard !completed.contains(index), let price else { return nil }
            return (index, price)
        }
    }
}

extension PaperChartPosition {
    func inputIssue(_ level: PaperLevel, text: String) -> String? {
        guard let price = DesktopOrder.input(text) else { return "请输入有效的\(level.title)价格" }
        let units = price / tick
        guard DesktopOrder.number(DesktopOrder.format(units, digits: 0)) == units else {
            return "价格最小单位为 \(tick)"
        }
        return reason(level, price: price)
    }
}
