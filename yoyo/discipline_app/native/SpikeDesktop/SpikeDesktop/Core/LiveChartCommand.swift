import Foundation

/// An immutable review is local UI state. Only the explicit confirmation
/// action converts it into a command for the selected exchange account.
struct LiveChartReview: Identifiable {
    let id = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
    let context: PaperChartSession.Context
    let rowID, revision: String
    let long: Bool
    let level: PaperLevel
    let oldPrice, price: Decimal
    let pendingEdit: PaperPendingEdit?
    let positionDrag: PaperChartDrag?

    var label: String {
        switch level {
        case .entry: return "LMT"
        case .stop: return "SL"
        case .target(let i): return "TP\(i + 1)"
        }
    }
}

struct LiveChartCommand {
    struct Body: Encodable {
        let requestId, accountId, symbol, revision, target, price: String
        let tierIndex: Int?
        let confirmedLive = true
    }

    let id: String
    let position: Bool
    let body: Body

    init(confirmed review: LiveChartReview) {
        let target: String
        let tier: Int?
        switch review.level {
        case .entry: (target, tier) = ("entry", nil)
        case .stop: (target, tier) = ("stop", nil)
        case .target(let i): (target, tier) = ("tier", i)
        }
        id = review.rowID
        position = review.positionDrag != nil
        body = Body(requestId: review.id, accountId: review.context.account.id, symbol: review.context.symbol,
                    revision: review.revision, target: target, price: review.price.description, tierIndex: tier)
    }
}
