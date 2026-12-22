import SwiftUI

struct TPOIndicatorSection: View {
    let palette: TerminalPalette
    @Binding var heatmap: Bool
    @Binding var singlePrints: Bool
    @Binding var migration: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            Text("TPO 市场轮廓 · 纽约日")
                .font(.system(size: 11.5, weight: .semibold))
                .foregroundStyle(palette.textSecondary)
            layer("TPO 热力图", color: 0x00B8C8, id: "heatmap", state: $heatmap)
            layer("单印区", color: 0xF59E0B, id: "singleprints", state: $singlePrints)
            layer("价值区迁移", color: 0xA78BFA, id: "value-migration", state: $migration)
            Text("每 30 分钟计一次 · 80 个价格格 · 70% 价值区")
                .font(.system(size: 10.5))
                .foregroundStyle(palette.textSecondary)
            Text("跳过数据不全的纽约日。高周期按视窗读取同源 30m 数据，最多约一年。无覆盖时请切至 30m 或以下。")
                .font(.system(size: 10))
                .foregroundStyle(palette.textMuted)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func layer(_ title: String, color: UInt32, id: String, state: Binding<Bool>) -> some View {
        HStack(spacing: 8) {
            RoundedRectangle(cornerRadius: 2, style: .continuous)
                .fill(Color(hex: color, opacity: 0.9))
                .frame(width: 8, height: 8)
            Text(title)
            Spacer()
            Toggle(title, isOn: state)
                .labelsHidden()
                .toggleStyle(.switch)
                .controlSize(.small)
                .accessibilityIdentifier("indicator.tpo." + id)
        }
        .contentShape(Rectangle())
        .accessibilityElement(children: .contain)
    }
}
