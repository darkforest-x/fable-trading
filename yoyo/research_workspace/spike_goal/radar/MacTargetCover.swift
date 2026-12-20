import Foundation

// Offline admission at the quoted entry. No fill or funding information.
struct MacTargetCover: Decodable {
    let side: Int
    let price, stop, first, second, maker, taker, slip: String

    var keep: Bool {
        let p = [price, stop, first, second, maker, taker, slip].map {
            Decimal(string: $0, locale: Locale(identifier: "en_US_POSIX"))!
        }
        let market = p[5] + p[6]
        let limitSum = p[2] + p[3]
        let upside = Decimal(side) * (limitSum - 2 * p[0]) - limitSum * p[4] - 2 * p[0] * market
        let downside = Decimal(side) * (p[0] - p[1]) + (p[0] + p[1]) * market
        return upside >= 2 * downside
    }
}
