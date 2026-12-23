import SwiftUI

extension ProtectionEstimate {
    static func amountText(_ amount: Decimal) -> String {
        let digits = amount != 0 && abs(amount) < 0.01 ? 4 : 2
        let value = amount.formatted(.number.precision(.fractionLength(digits)).sign(strategy: .always()))
        return "\(value) U"
    }

    static func ratioText(_ ratio: Decimal?) -> String {
        guard let ratio else { return "—" }
        return ratio.formatted(.number.precision(.fractionLength(2))) + ":1"
    }
}

/// Same inline readout for a draft, the frozen review and open paper positions.
struct ProtectionLabel: View {
    let leg: ProtectionEstimate.Leg?
    let ratio: Decimal?
    let aggregate: Bool
    let palette: TerminalPalette
    var total: Decimal?

    var body: some View {
        if let leg {
            Text("≈" + ProtectionEstimate.amountText(leg.amount))
                .foregroundStyle(leg.amount > 0 ? palette.bull : leg.amount < 0 ? palette.bear : palette.canvasTextSecondary)
            if let total {
                Text("止盈 " + ProtectionEstimate.amountText(total))
                    .foregroundStyle(total > 0 ? palette.bull : total < 0 ? palette.bear : palette.canvasTextSecondary)
                    .accessibilityLabel("止盈合计 " + ProtectionEstimate.amountText(total))
            }
            if let ratio {
                Text((aggregate && total == nil ? "综合 " : "") + ProtectionEstimate.ratioText(ratio))
                    .foregroundStyle(palette.canvasTextPrimary)
                    .accessibilityLabel((aggregate ? "综合盈亏比 " : "盈亏比 ") + ProtectionEstimate.ratioText(ratio))
            }
        }
    }
}
