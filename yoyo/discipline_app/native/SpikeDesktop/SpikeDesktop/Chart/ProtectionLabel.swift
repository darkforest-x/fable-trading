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

/// Keep the sum on the entry line, away from the SL loss and individual exits.
struct ProtectionLabel: View {
    let amount: Decimal
    let ratio: Decimal?
    let palette: TerminalPalette
    var aggregate = false

    var body: some View {
        Text((aggregate ? "Σ " : "") + ProtectionEstimate.amountText(amount))
            .foregroundStyle(amount > 0 ? palette.bull : amount < 0 ? palette.bear : palette.canvasTextSecondary)
            .accessibilityLabel((aggregate ? "止盈合计 " : "预计净盈亏 ") + ProtectionEstimate.amountText(amount))
        if let ratio {
            Text(ProtectionEstimate.ratioText(ratio))
                .foregroundStyle(palette.canvasTextPrimary)
                .accessibilityLabel((aggregate ? "综合盈亏比 " : "盈亏比 ") + ProtectionEstimate.ratioText(ratio))
        }
    }
}
