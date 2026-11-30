import SwiftUI

/// Compact TradingView-style floating toolbar shown when a user drawing is selected.
struct DrawingFloatingToolbar: View {
    let drawing: ChartDrawingItem
    let palette: TerminalPalette
    var glassMode: GlassAppearanceMode = .liquid
    var onUpdate: (ChartDrawingItem) -> Void
    var onEditText: ((ChartDrawingItem) -> Void)? = nil
    var onOpenFibSettings: ((ChartDrawingItem) -> Void)? = nil
    var onDuplicate: (ChartDrawingItem) -> Void
    var onDelete: (String) -> Void

    private var activeHex: UInt32 {
        drawing.colorHex ?? 0x2962FF
    }

    private var activeWidth: Double {
        drawing.lineWidth ?? ChartDrawingItem.defaultLineWidth(for: drawing.type)
    }

    private func formatWidth(_ w: Double) -> String {
        if abs(w - w.rounded()) < 0.01 { return String(format: "%.0fpx", w) }
        if abs((w * 10).rounded() - w * 10) < 0.01 { return String(format: "%.1fpx", w) }
        return String(format: "%.2fpx", w)
    }

    private var activeStyle: DrawingLineStyle {
        drawing.lineStyle ?? .solid
    }

    var body: some View {
        HStack(spacing: 6) {
            Text(drawing.type.title)
                .font(.system(size: 10.5, weight: .semibold))
                .foregroundStyle(palette.textSecondary)
                .padding(.leading, 4)

            divider

            // Color dots
            HStack(spacing: 4) {
                ForEach(ChartDrawingItem.colorPresets, id: \.hex) { preset in
                    let isSelected = (activeHex == preset.hex)
                    Button {
                        var copy = drawing
                        copy.colorHex = preset.hex
                        onUpdate(copy)
                    } label: {
                        Circle()
                            .fill(Color(hex: preset.hex))
                            .frame(width: 13, height: 13)
                            .overlay(
                                Circle()
                                    .stroke(isSelected ? palette.textPrimary : Color.white.opacity(0.45), lineWidth: isSelected ? 2 : 1)
                                    .padding(-1.5)
                            )
                            .frame(width: 18, height: 18)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("颜色：\(preset.name)")
                }
            }

            if drawing.type == .text {
                divider

                Button {
                    onEditText?(drawing)
                } label: {
                    HStack(spacing: 3) {
                        Image(systemName: "pencil")
                            .font(.system(size: 10, weight: .semibold))
                        Text("编辑文字")
                            .font(.system(size: 10.5, weight: .medium))
                    }
                    .foregroundStyle(palette.textPrimary)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 3)
                    .background(palette.rowHoverBg)
                    .clipShape(RoundedRectangle(cornerRadius: 3))
                }
                .buttonStyle(.plain)
                .help("修改文字标注内容")
            } else {
                divider

                // Stroke width menu
                Menu {
                    ForEach(ChartDrawingItem.widthPresets, id: \.self) { w in
                        Button {
                            var copy = drawing
                            copy.lineWidth = w
                            onUpdate(copy)
                        } label: {
                            HStack {
                                Text(formatWidth(w))
                                if abs(activeWidth - w) < 0.02 { Image(systemName: "checkmark") }
                            }
                        }
                    }
                } label: {
                    Text(formatWidth(activeWidth))
                        .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                        .foregroundStyle(palette.textPrimary)
                        .padding(.horizontal, 5)
                        .padding(.vertical, 3)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 3))
                }
                .menuStyle(.borderlessButton)
                .help("调整线宽")

                // Line style menu
                Menu {
                    ForEach(DrawingLineStyle.allCases) { st in
                        Button {
                            var copy = drawing
                            copy.lineStyle = st
                            onUpdate(copy)
                        } label: {
                            HStack {
                                Text(st.label)
                                if activeStyle == st { Image(systemName: "checkmark") }
                            }
                        }
                    }
                } label: {
                    Text(activeStyle.label)
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundStyle(palette.textPrimary)
                        .padding(.horizontal, 5)
                        .padding(.vertical, 3)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 3))
                }
                .menuStyle(.borderlessButton)
                .help("切换实线 / 虚线 / 点线")

                // Fibonacci custom levels & style settings gear button
                if drawing.type == .fib {
                    Button {
                        onOpenFibSettings?(drawing)
                    } label: {
                        HStack(spacing: 3) {
                            Image(systemName: "gearshape")
                                .font(.system(size: 10.5, weight: .medium))
                            Text("点位设置")
                                .font(.system(size: 10.5, weight: .medium))
                        }
                        .foregroundStyle(palette.textPrimary)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 3)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 3))
                    }
                    .buttonStyle(.plain)
                    .help("自定义显示点位、颜色与延伸方向")
                }

                // Right extension toggle for trendlines
                if drawing.type == .trend {
                    let ext = drawing.extendRight == true
                    Button {
                        var copy = drawing
                        copy.extendRight = !ext
                        onUpdate(copy)
                    } label: {
                        HStack(spacing: 3) {
                            Image(systemName: "arrow.up.right")
                                .font(.system(size: 10, weight: .semibold))
                            Text("延长")
                                .font(.system(size: 10.5, weight: .medium))
                        }
                        .foregroundStyle(ext ? palette.controlActiveFg : palette.textSecondary)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 3)
                        .background(ext ? palette.controlActiveBg : palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 3))
                    }
                    .buttonStyle(.plain)
                    .help("向右无限延长趋势线")
                }
            }

            divider

            Button {
                onDuplicate(drawing)
            } label: {
                Image(systemName: "doc.on.doc")
                    .font(.system(size: 11))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 22, height: 22)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("克隆画线")

            Button {
                onDelete(drawing.id)
            } label: {
                Image(systemName: "trash")
                    .font(.system(size: 11))
                    .foregroundStyle(palette.bear)
                    .frame(width: 22, height: 22)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("删除选中画线 (Delete)")
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 5)
        .glassPanel(mode: glassMode, palette: palette, cornerRadius: 7, isModal: true)
        .shadow(color: Color.black.opacity(palette.darkChrome ? 0.32 : 0.12), radius: 8, y: 3)
    }

    private var divider: some View {
        Rectangle()
            .fill(palette.hairline)
            .frame(width: 1, height: 14)
    }
}
