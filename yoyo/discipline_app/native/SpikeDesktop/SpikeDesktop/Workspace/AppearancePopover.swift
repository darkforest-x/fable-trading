import SwiftUI

/// Visual macOS Appearance Popover aligned with Stitch screen `dbf6f5c077ec442da3466db94cfe2210`.
/// Unifies 6 eye-friendly theme cards, 5 primary accent swatches, 3-tier glass control, and Solid-Canvas Guard.
struct AppearancePopover: View {
    var store: WorkspaceStore
    let palette: TerminalPalette
    var onClose: () -> Void

    @Namespace private var glassNS

    private let themeColumns = [
        GridItem(.flexible(), spacing: 8),
        GridItem(.flexible(), spacing: 8),
        GridItem(.flexible(), spacing: 8),
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 13) {
            headerRow
            themeGridSection
            systemFollowRow
            Divider().overlay(palette.hairline)
            accentSection
            Divider().overlay(palette.hairline)
            glassSection
            footerRow
        }
        .padding(14)
        .frame(width: 316)
        .background(palette.chromeBg)
    }

    private var headerRow: some View {
        HStack(spacing: 6) {
            Image(systemName: "sparkles")
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(palette.accent)
            Text("视觉外观与主题")
                .font(AppFont.subhead(.semibold))
                .foregroundStyle(palette.textPrimary)
            Spacer()
            Button {
                onClose()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 10, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 22, height: 22)
                    .background(palette.subtleHoverBg)
                    .clipShape(Circle())
            }
            .buttonStyle(TactileButtonStyle())
        }
    }

    private var themeGridSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("外观主题")
                    .font(AppFont.caption(.semibold))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                Text("预设 \(ThemeMode.visualPresets.count) 款")
                    .font(AppFont.micro(.medium))
                    .foregroundStyle(palette.textMuted)
            }

            LazyVGrid(columns: themeColumns, spacing: 8) {
                ForEach(ThemeMode.visualPresets) { preset in
                    themePreviewCard(preset)
                }
            }
        }
    }

    private func themePreviewCard(_ preset: ThemeMode) -> some View {
        let isSelected = (store.themeMode == preset)
        return Button {
            withAnimation(AppMotion.snappy) {
                store.themeMode = preset
                if preset == .graphiteAmber && store.accentPreset == .tvBlue {
                    store.accentPreset = .amber
                } else if preset != .graphiteAmber && store.accentPreset == .amber {
                    store.accentPreset = .tvBlue
                }
            }
            let guardTag = (store.glassMode.isTranslucent && store.solidCanvasGuard) ? " · 壳透底稳" : ""
            store.showToast("已切换：\(preset.label)\(guardTag)")
        } label: {
            VStack(spacing: 5) {
                ZStack(alignment: .topTrailing) {
                    VStack(spacing: 0) {
                        // Mini chrome bar
                        HStack(spacing: 2.5) {
                            Circle().fill(Color(hex: 0xFF5F56)).frame(width: 3.5, height: 3.5)
                            Circle().fill(Color(hex: 0xFFBD2E)).frame(width: 3.5, height: 3.5)
                            Circle().fill(Color(hex: 0x27C93F)).frame(width: 3.5, height: 3.5)
                            Spacer()
                            if let dotHex = preset.previewAccentDotHex {
                                Circle().fill(Color(hex: dotHex)).frame(width: 4, height: 4)
                            }
                        }
                        .padding(.horizontal, 5)
                        .frame(height: 11)
                        .background(Color(hex: preset.previewChromeHex))

                        // Mini candlestick canvas preview
                        ZStack {
                            Color(hex: preset.previewCanvasHex)
                            HStack(alignment: .bottom, spacing: 4) {
                                if preset == .playbookOcean {
                                    miniCandle(height: 11, color: Color(hex: 0x2CA67A))
                                    miniCandle(height: 15, color: Color(hex: 0x3B5066))
                                    miniCandle(height: 17, color: Color(hex: 0x6F99B5))
                                    miniCandle(height: 13, color: Color(hex: 0x8AB3CD))
                                } else {
                                    miniCandle(height: 10, color: preset == .graphiteAmber ? Color(hex: 0xF59E0B) : Color(hex: 0x22AB94))
                                    miniCandle(height: 14, color: Color(hex: 0xF23645))
                                    miniCandle(height: 16, color: Color(hex: 0x22AB94))
                                    miniCandle(height: 12, color: preset == .graphiteAmber ? Color(hex: 0xFBBF24) : Color(hex: 0x22AB94))
                                }
                            }
                        }
                        .frame(height: 31)
                    }
                    .clipShape(RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                            .stroke(isSelected ? palette.accent : palette.hairline, lineWidth: isSelected ? 1.8 : 0.8)
                    )

                    if isSelected {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.system(size: 12, weight: .bold))
                            .foregroundStyle(palette.accent)
                            .background(Circle().fill(palette.chromeBg).padding(1.5))
                            .offset(x: 4, y: -4)
                    }
                }

                Text(preset.label)
                    .font(AppFont.micro(isSelected ? .semibold : .medium))
                    .foregroundStyle(isSelected ? palette.textPrimary : palette.textSecondary)
                    .lineLimit(1)
            }
            .padding(5)
            .background(isSelected ? palette.accentSoft.opacity(0.65) : palette.controlSurfaceBg.opacity(0.6))
            .overlay(
                RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous)
                    .stroke(isSelected ? palette.accent.opacity(0.6) : palette.hairline.opacity(0.65), lineWidth: 0.9)
            )
            .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))
            .contentShape(Rectangle())
        }
        .buttonStyle(TactileButtonStyle(pressedScale: 0.96))
    }

    private func miniCandle(height: CGFloat, color: Color) -> some View {
        VStack(spacing: 0) {
            Rectangle().fill(color.opacity(0.75)).frame(width: 1, height: 3)
            RoundedRectangle(cornerRadius: 0.8).fill(color).frame(width: 3.5, height: height)
            Rectangle().fill(color.opacity(0.75)).frame(width: 1, height: 2.5)
        }
    }

    private var systemFollowRow: some View {
        HStack {
            Text("跟随 macOS 系统深浅")
                .font(AppFont.caption(.medium))
                .foregroundStyle(palette.textSecondary)
            Spacer()
            Toggle("", isOn: Binding(
                get: { store.themeMode == .system },
                set: { on in
                    withAnimation(AppMotion.snappy) {
                        store.themeMode = on ? .system : .midnightSlate
                    }
                    store.showToast(on ? "外观已设为跟随系统" : "已切换：午夜海蓝")
                }
            ))
            .labelsHidden()
            .toggleStyle(.switch)
            .controlSize(.mini)
            .tint(palette.accent)
        }
    }

    private var accentSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("主强调色")
                    .font(AppFont.caption(.semibold))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                Text(store.accentPreset.hexLabel)
                    .font(AppFont.monoMicro(.medium))
                    .foregroundStyle(palette.accent)
            }

            HStack(spacing: 0) {
                ForEach(AccentPreset.allCases) { preset in
                    let isSel = (store.accentPreset == preset)
                    Button {
                        withAnimation(AppMotion.snappy) {
                            store.accentPreset = preset
                        }
                    } label: {
                        ZStack {
                            Circle()
                                .fill(Color(hex: preset.swatchHex))
                                .frame(width: 22, height: 22)
                            if isSel {
                                Circle()
                                    .stroke(palette.chromeBg, lineWidth: 2)
                                    .frame(width: 18, height: 18)
                                Circle()
                                    .stroke(Color(hex: preset.swatchHex), lineWidth: 1.8)
                                    .frame(width: 27, height: 27)
                            }
                        }
                        .frame(maxWidth: .infinity)
                        .frame(height: 30)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(TactileButtonStyle(pressedScale: 0.92))
                    .help(preset.label)
                }
            }
        }
    }

    private var glassSection: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack {
                Text("玻璃质感")
                    .font(AppFont.caption(.semibold))
                    .foregroundStyle(palette.textSecondary)
                Spacer()
                Text(store.glassMode.isTranslucent && store.solidCanvasGuard ? "壳透底稳" : store.glassMode.label)
                    .font(AppFont.micro(.medium))
                    .foregroundStyle(palette.accent)
            }

            // 3-segment sliding glass mode selector
            HStack(spacing: 3) {
                ForEach(GlassAppearanceMode.allCases) { mode in
                    let isSel = (store.glassMode == mode)
                    Button {
                        withAnimation(AppMotion.snappy) {
                            store.glassMode = mode
                        }
                        store.showToast("界面材质：\(mode.label)")
                    } label: {
                        Text(mode.label)
                            .font(AppFont.micro(isSel ? .semibold : .medium))
                            .foregroundStyle(isSel ? .white : palette.textSecondary)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 5.5)
                            .background {
                                if isSel {
                                    RoundedRectangle(cornerRadius: AppRadius.pill, style: .continuous)
                                        .fill(palette.accent)
                                        .matchedGeometryEffect(id: "glassModePill", in: glassNS)
                                }
                            }
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(3)
            .background(palette.controlTrackBg)
            .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))

            // Solid-Canvas Guard toggle card
            HStack(alignment: .center, spacing: 10) {
                VStack(alignment: .leading, spacing: 2.5) {
                    HStack(spacing: 5) {
                        Text("仅外框通透 · K线纯底")
                            .font(AppFont.caption(.semibold))
                            .foregroundStyle(store.glassMode.isTranslucent ? palette.textPrimary : palette.textMuted)
                        if store.glassMode.isTranslucent && store.solidCanvasGuard {
                            Text("开启")
                                .font(.system(size: 9.5, weight: .semibold))
                                .foregroundStyle(palette.statusSuccess)
                                .padding(.horizontal, 5)
                                .padding(.vertical, 1)
                                .background(palette.bullSoft)
                                .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
                        }
                    }
                    Text("保护 K 线与 1.618 细线锐利清晰，杜绝底层壁纸干扰")
                        .font(AppFont.micro(.regular))
                        .foregroundStyle(palette.textMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 4)
                Toggle("", isOn: Binding(
                    get: { store.solidCanvasGuard },
                    set: { next in
                        withAnimation(AppMotion.snappy) {
                            store.solidCanvasGuard = next
                        }
                        store.showToast(next ? "已开启：仅外框通透 · K线纯底" : "已切换：全窗口通透玻璃")
                    }
                ))
                .labelsHidden()
                .toggleStyle(.switch)
                .controlSize(.mini)
                .tint(palette.accent)
                .disabled(!store.glassMode.isTranslucent)
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 8)
            .background(palette.cardElevatedBg.opacity(store.glassMode.isTranslucent ? 0.9 : 0.45))
            .overlay(
                RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous)
                    .stroke(palette.hairline.opacity(0.8), lineWidth: 0.8)
            )
            .clipShape(RoundedRectangle(cornerRadius: AppRadius.card, style: .continuous))
            .opacity(store.glassMode.isTranslucent ? 1.0 : 0.6)
        }
    }

    private var footerRow: some View {
        HStack {
            Text("实时保存至本机")
                .font(AppFont.micro(.regular))
                .foregroundStyle(palette.textMuted)
            Spacer()
            Button {
                withAnimation(AppMotion.snappy) {
                    store.resetAppearanceToDefaults()
                }
            } label: {
                Text("恢复默认")
                    .font(AppFont.micro(.medium))
                    .foregroundStyle(palette.accent)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 3)
                    .contentShape(Rectangle())
            }
            .buttonStyle(TactileButtonStyle())
        }
    }
}
