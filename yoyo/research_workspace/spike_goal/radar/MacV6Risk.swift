// V6.0 research sizing only. No broker or deployment hooks.
struct MacV6Risk: Decodable {
    let scale: Int
    let equity, reserved, nominal, price, stopDistance: Double
    let highWater: Double?
    let parity, opening: Bool?
    let openingEighths: Int?

    var budget: Double {
        guard (1...20).contains(scale), equity > 0, price > 0, stopDistance > 0,
              reserved >= 0, nominal >= 0,
              [equity, reserved, nominal, price, stopDistance].allSatisfy({ $0.isFinite })
        else { return 0 }
        if [parity == true, opening == true, openingEighths != nil, highWater != nil]
            .filter({ $0 }).count > 1 { return 0 }
        let eighths = openingEighths ?? (opening == true ? 4 : 8)
        guard (1...8).contains(eighths) else { return 0 }
        if let highWater, !highWater.isFinite || highWater < equity { return 0 }
        let sizing = highWater.map { max(0, 2 * equity - $0) } ?? equity
        let basis = sizing * Double(scale)
        let unit = parity == true ? 0.01 : min(0.01, 0.75 * stopDistance / price)
        let margin = max(0, 3 * basis - nominal) * stopDistance / price
        let room = max(0, 0.02 * basis - reserved)
        let request = min(unit * basis, margin, room)
        let amount = reserved <= 1e-9 ? request * (Double(eighths) / 8) : request
        return amount.isFinite && amount > 1e-9 ? amount : 0
    }
}
