import Foundation

/// A local mark-to-trigger estimate, never an order size or a submit payload.
/// The stop covers the open size. Each target closes its allocated lot only.
struct ProtectionEstimate {
    typealias Order = DesktopOrder

    struct Leg: Equatable {
        let price: Decimal
        let quantity: Decimal
        let amount: Decimal
        // Reward at this price versus risk on the same quantity.
        let ratio: Decimal?
    }

    let stop: Leg?
    let targets: [Int: Leg]
    let total: Decimal?
    var ratio: Decimal? {
        guard let loss = stop?.amount, loss < 0, let total, total > 0 else { return nil }
        return total / -loss
    }

    struct Basis: Equatable {
        let fee, slip, step: Decimal
        let multiples, fractions: [Decimal]

        init?(_ policy: Order.Policy?, step rawStep: String?) {
            guard let step = Order.number(rawStep), step > 0,
                  let fee = Order.number(policy?.feeRate), let slip = Order.number(policy?.slippageRate),
                  fee + slip < 1, let tiers = policy?.takeProfits, !tiers.isEmpty,
                  tiers.allSatisfy({ $0.count == 2 }) else { return nil }
            let multiples = tiers.compactMap { Order.input($0[0]) }
            let fractions = tiers.compactMap { Order.input($0[1]) }
            guard multiples.count == tiers.count, fractions.count == tiers.count,
                  fractions.reduce(0, +) == 1 else { return nil }
            self.step = step
            self.fee = fee
            self.slip = slip
            self.multiples = multiples
            self.fractions = fractions
        }

        func lots(_ value: Decimal) -> Decimal {
            var units = value / step
            var rounded = Decimal()
            NSDecimalRound(&rounded, &units, 0, .down)
            return rounded * step
        }

        // Same trigger as policy.take_profit_targets. Exit slippage is applied
        // to projected fills only, not to the trigger submitted for review.
        func automatic(_ index: Int, entry: Decimal, risk: Decimal, long: Bool, tick: Decimal) -> Decimal? {
            let gain = entry * fee + risk * multiples[index]
            let price = long ? (entry + gain) / (1 - fee) : (entry - gain) / (1 + fee)
            guard price > 0 else { return nil }
            var units = price / tick
            var rounded = Decimal()
            NSDecimalRound(&rounded, &units, 0, long ? .up : .down)
            return rounded * tick
        }
    }

    init?(basis: Basis, long: Bool, entry: Decimal, entryFee: Decimal, original: Decimal, remaining: Decimal,
          stop stopPrice: Decimal?, prices: [Decimal?], completed: Set<Int> = []) {
        guard entry > 0, original >= remaining, remaining > 0, entryFee >= 0,
              prices.count == basis.fractions.count else { return nil }
        let direction: Decimal = long ? 1 : -1
        let feePerUnit = entryFee / original
        func net(_ price: Decimal) -> Decimal {
            let fill = price * (1 - direction * basis.slip)
            return (fill - entry) * direction - feePerUnit - fill * basis.fee
        }
        let stopUnit = stopPrice.map(net)
        stop = stopPrice.map { Leg(price: $0, quantity: remaining, amount: net($0) * remaining, ratio: nil) }
        var open = remaining
        var legs: [Int: Leg] = [:]
        var complete = true
        var previous = entry
        for i in prices.indices where !completed.contains(i) && open > 0 {
            let size = i == prices.count - 1 ? open : min(open, basis.lots(original * basis.fractions[i]))
            guard size > 0 else { continue }
            open -= size
            guard let price = prices[i], price > 0, (price - entry) * direction > 0 else {
                complete = false
                continue
            }
            if (price - previous) * direction <= 0 { complete = false }
            previous = price
            let reward = net(price)
            let relative = stopUnit.flatMap { $0 < 0 && reward > 0 ? reward / -$0 : nil }
            legs[i] = Leg(price: price, quantity: size, amount: reward * size, ratio: relative)
        }
        targets = legs
        total = complete && open == 0 ? legs.values.reduce(Decimal.zero) { $0 + $1.amount } : nil
    }

    /// The confirmed preview is authoritative, including risk/collateral cuts
    /// and any existing position rebased by a same-side scale-in.
    static func reviewed(_ plan: Order.Plan, market: Order.Market, long: Bool) -> Self? {
        guard let basis = Basis(market.snapshot.policy, step: market.snapshot.instruments[market.symbol]?.step),
              let added = Order.number(plan.quantity), added > 0,
              let entry = Order.number(plan.entry), entry > 0,
              let stop = Order.number(plan.stop), stop > 0, let prices = plan.takeProfitPrices else { return nil }
        var size = added
        var notional = entry * added
        var fees = notional * basis.fee
        if let id = plan.addTo {
            guard let parent = plan.parentSnapshot, parent.id == id, parent.symbol == market.symbol,
                  parent.side == (long ? "long" : "short"),
                  let original = Order.number(parent.quantity), let left = Order.number(parent.remaining),
                  original >= left, left > 0, let cost = Order.number(parent.entry),
                  let paid = Order.number(parent.entryFee) else { return nil }
            size += left
            notional += cost * left
            fees += paid * left / original
        }
        return Self(basis: basis, long: long, entry: notional / size, entryFee: fees, original: size,
                    remaining: size, stop: stop, prices: prices.map { Order.number($0) })
    }

    /// Continuous chart feedback uses a snapshot only. Server-only exchange
    /// tiers and collateral checks can still change the authoritative preview.
    static func draft(_ draft: Order.Draft, market: Order.Market, automatic: Order.Plan?) -> Self? {
        let state = market.snapshot
        let instrument = state.instruments[market.symbol]
        guard market.fresh, market.position == nil, let basis = Basis(state.policy, step: instrument?.step),
              let multiple = Order.input(draft.multiple), market.budget.issue(multiple) == nil,
              let mark = Order.number(market.quote.last), let minimum = Order.number(instrument?.minimum),
              let equity = Order.number(state.equity), equity > 0,
              let fraction = Order.number(state.policy?.riskFraction), fraction > 0, fraction <= 1,
              draft.targets.count == basis.fractions.count else { return nil }
        let long = draft.side == "long"
        let direction: Decimal = long ? 1 : -1
        let entry: Decimal
        if let autoEntry = Order.number(automatic?.entry) {
            entry = autoEntry
        } else if draft.kind == "limit" {
            guard let limit = Order.input(draft.price) else { return nil }
            entry = limit
        } else {
            guard let best = Order.number(long ? market.quote.ask : market.quote.bid) else { return nil }
            entry = best * (1 + direction * basis.slip)
        }
        guard entry > 0 else { return nil }
        let stop = Order.input(draft.stop)
        let risk = stop.flatMap { price -> Decimal? in
            let distance = (entry - price) * direction
            return distance > 0 ? distance + entry * (2 * basis.fee + basis.slip) : nil
        }
        guard draft.stop.isEmpty || risk != nil else { return nil }
        let budget = market.budget
        let reserved = Order.number(state.entryLimits?.feeAdjustedRoom) ?? min(
            (budget.cash * budget.symbolCap - budget.symbolUsed) / (1 + budget.symbolCap * basis.fee),
            (budget.cash * budget.totalCap - budget.totalUsed) / (1 + budget.totalCap * basis.fee))
        var size = min(multiple * budget.cash, reserved) / max(entry, mark)
        if let ceiling = Order.number(state.entryLimits?.collateralNotional) { size = min(size, ceiling / entry) }
        if let risk { size = min(size, equity * fraction / risk) }
        let quantity = Order.number(automatic?.quantity) ?? basis.lots(size)
        guard quantity >= minimum, quantity > 0 else { return nil }
        let prices = draft.targets.indices.map { i -> Decimal? in
            if !draft.targets[i].isEmpty { return Order.input(draft.targets[i]) }
            if let exact = automatic?.takeProfitPrices, exact.indices.contains(i) { return Order.number(exact[i]) }
            guard let risk else { return nil }
            return basis.automatic(i, entry: entry, risk: risk, long: long, tick: market.tick)
        }
        return Self(basis: basis, long: long, entry: entry, entryFee: entry * quantity * basis.fee,
                    original: quantity, remaining: quantity, stop: stop, prices: prices)
    }
}
