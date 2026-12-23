import Foundation

/// Size the close against the remaining base units of one immutable position
/// revision. Percentage buttons may round down. A typed quantity is exact.
struct PaperCloseSize: Identifiable, Equatable {
    let row: DesktopOrder.Position
    let revision: String
    let remaining, step, minimum: Decimal

    var id: String { row.id }
    var coin: String { PriceFormatter.shortSymbol(row.symbol) }

    init?(_ row: DesktopOrder.Position) {
        guard let revision = row.protectionRevision, !revision.isEmpty,
              let remaining = DesktopOrder.number(row.remaining), remaining > 0,
              let step = DesktopOrder.number(row.closeStep), step > 0,
              let minimum = DesktopOrder.number(row.closeMinimum), minimum > 0 else { return nil }
        self.row = row
        self.revision = revision
        self.remaining = remaining
        self.step = step
        self.minimum = minimum
    }

    func preset(_ percent: Int) -> Decimal {
        if percent == 100 { return remaining }
        guard (1..<100).contains(percent) else { return 0 }
        var units = remaining * Decimal(percent) / (100 * step)
        var rounded = Decimal()
        NSDecimalRound(&rounded, &units, 0, .down)
        return rounded * step
    }

    func issue(_ quantity: Decimal?) -> String? {
        guard let quantity, quantity > 0 else { return "请输入大于 0 的平仓数量" }
        if quantity > remaining { return "最多可平 \(remaining) \(coin)" }
        if quantity == remaining { return nil }
        if quantity < minimum { return "最小平仓量为 \(minimum) \(coin)" }
        let units = quantity / step
        guard DesktopOrder.number(DesktopOrder.format(units, digits: 0)) == units else {
            return "平仓数量需为 \(step) \(coin) 的整数倍"
        }
        let residue = (remaining - quantity) / step
        guard DesktopOrder.number(DesktopOrder.format(residue, digits: 0)) == residue else {
            return "剩余仓位不符合合约步长，请选择 100%"
        }
        if remaining - quantity < minimum { return "剩余仓位不足 \(minimum) \(coin)，请减少数量或选 100%" }
        return nil
    }
}

struct PaperClose: Equatable {
    struct Body: Encodable, Equatable {
        let requestId = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        let symbol, protectionRevision, quantity: String
        let confirmedLive = false
    }

    let size: PaperCloseSize
    let quantity: Decimal
    let body: Body
    var remaining: Decimal { size.remaining - quantity }

    init?(_ size: PaperCloseSize, quantity: Decimal) {
        guard size.issue(quantity) == nil else { return nil }
        self.size = size
        self.quantity = quantity
        body = Body(symbol: size.row.symbol, protectionRevision: size.revision, quantity: quantity.description)
    }

    func matches(_ result: DesktopOrder.Receipt) -> Bool {
        result.mode == "paper" && result.id == size.id &&
        result.status == (remaining == 0 ? "closed" : "reduced") &&
        DesktopOrder.number(result.quantity) == quantity &&
        DesktopOrder.number(result.remaining) == remaining
    }
}
