import Foundation

protocol PaperChartServing {
    func paperSnapshot(symbol: String) async throws -> DesktopOrder.Snapshot
    func changePaperProtection(_ edit: PaperProtectionEdit) async throws
}

enum PaperLevel: Hashable {
    case entry, stop, target(Int)

    var title: String {
        switch self {
        case .entry: return "成本"
        case .stop: return "止损"
        case .target(let index): return "止盈 \(index + 1)"
        }
    }
}

struct PaperChartPosition: Equatable {
    let id, symbol, revision: String
    let long: Bool
    let entry, remaining, stop, tick, mark: Decimal
    let targets: [Decimal]
    let completed: Set<Int>
    let quotedAt: Double
    private let basis: ProtectionEstimate.Basis?
    private let original, entryFee: Decimal?

    init?(_ snapshot: DesktopOrder.Snapshot, symbol: String) {
        guard snapshot.accountId == DesktopOrder.Account.paper.id, snapshot.mode == "paper",
              let row = snapshot.positions.first(where: { $0.symbol == symbol }),
              let revision = row.protectionRevision, !revision.isEmpty,
              let prices = row.takeProfitPrices, let stages = row.stages,
              ["long", "short"].contains(row.side),
              let entry = DesktopOrder.number(row.entry), entry > 0,
              let quantity = DesktopOrder.number(row.remaining), quantity > 0,
              let stop = DesktopOrder.number(row.stop), stop > 0,
              let tick = DesktopOrder.number(snapshot.instruments[symbol]?.tick), tick > 0,
              let quote = snapshot.quotes[symbol], let mark = DesktopOrder.number(quote.last), mark > 0
        else { return nil }
        let targets = prices.compactMap { DesktopOrder.number($0) }
        guard targets.count == prices.count, targets.allSatisfy({ $0 > 0 }),
              stages.allSatisfy({ targets.indices.contains($0) }) else { return nil }
        id = row.id
        self.symbol = symbol
        self.revision = revision
        long = row.side == "long"
        self.entry = entry
        remaining = quantity
        self.stop = stop
        self.tick = tick
        self.mark = mark
        self.targets = targets
        completed = Set(stages)
        quotedAt = quote.time
        basis = ProtectionEstimate.Basis(row.policy, step: row.closeStep)
        original = DesktopOrder.number(row.quantity)
        entryFee = DesktopOrder.number(row.entryFee)
    }

    func estimate(moving level: PaperLevel? = nil, price: Decimal? = nil) -> ProtectionEstimate? {
        guard let basis, let original, let entryFee else { return nil }
        let prices = targets.indices.map { level == .target($0) ? price : targets[$0] }
        return ProtectionEstimate(basis: basis, long: long, entry: entry, entryFee: entryFee,
            original: original, remaining: remaining, stop: level == .stop ? price : stop,
            prices: prices, completed: completed)
    }

    var levels: [PaperLevel] {
        [.entry, .stop] + targets.indices.filter { !completed.contains($0) }.map(PaperLevel.target)
    }

    func price(_ level: PaperLevel) -> Decimal {
        switch level {
        case .entry: return entry
        case .stop: return stop
        case .target(let index): return targets[index]
        }
    }

    // Gross floating P&L is only for the open quantity. Fees and realised P&L
    // already belong to ledger cash and must not be counted a second time.
    func floatingPnL(at last: Decimal) -> Decimal {
        (long ? last - entry : entry - last) * remaining
    }

    func rounded(_ raw: Double) -> Decimal? {
        guard raw.isFinite, raw > 0 else { return nil }
        var units = Decimal(raw) / tick
        var rounded = Decimal()
        NSDecimalRound(&rounded, &units, 0, .plain)
        return rounded > 0 ? rounded * tick : nil
    }

    func reason(_ level: PaperLevel, price: Decimal) -> String? {
        guard price > 0, levels.contains(level), level != .entry else { return "保护价已失效" }
        if level == .stop {
            if long ? price < stop : price > stop { return "止损只能收紧" }
            if long ? price >= mark : price <= mark { return "止损不能越过最新价" }
        } else if case .target(let index) = level {
            if long ? price <= max(mark, entry) : price >= min(mark, entry) { return "止盈需在最新价和成本的盈利侧" }
            for i in targets.indices where i != index {
                let higher = long == (index > i)
                if higher ? price <= targets[i] : price >= targets[i] { return "止盈档位不能交叉或重合" }
            }
        }
        return nil
    }
}

struct PaperProtectionEdit {
    struct Body: Encodable {
        let requestId = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        let symbol, protectionRevision: String
        let stop: String?
        let takeProfits: [String?]?
        let confirmedLive = false
    }
    let positionID: String
    let price: Decimal
    let body: Body

    init?(position: PaperChartPosition, level: PaperLevel, price: Decimal) {
        guard position.reason(level, price: price) == nil, position.price(level) != price else { return nil }
        positionID = position.id
        self.price = price
        var targets: [String?]?
        if case let .target(index) = level {
            targets = position.targets.indices.map { $0 == index ? price.description : nil }
        }
        body = Body(symbol: position.symbol, protectionRevision: position.revision,
                    stop: level == .stop ? price.description : nil, takeProfits: targets)
    }
}
