import SwiftUI

/// 1:1 TradingView bottom-center floating Bar Replay controller bar.
struct BarReplayControlBar: View {
    var tab: ChartTabState
    var store: WorkspaceStore
    let palette: TerminalPalette

    private let speeds: [Double] = [0.5, 1, 2, 3, 5, 10]

    private var currentReplayBarTime: Double? {
        tab.visibleCandles.last?.time
    }

    private var progressText: String {
        let total = tab.sourceCandles.count
        if total == 0 {
            if let cursor = tab.barReplayCursorTime {
                return "\(PriceFormatter.shanghaiShort(epochSeconds: cursor)) · 无数据"
            }
            return ""
        }
        let cur = tab.barReplayPicking ? total : min(total, tab.barReplayIndex + 1)
        if let t = currentReplayBarTime {
            return "\(PriceFormatter.shanghaiShort(epochSeconds: t)) · \(cur)/\(total)"
        }
        return "\(cur)/\(total)"
    }

    var body: some View {
        HStack(spacing: 6) {
            // Left: TradingView "选择 K 线 ⌃" start-point menu
            Menu {
                if tab.replayPayload != nil {
                    Button {
                        tab.startStrategyTradeAutoPlay(pineScripts: store.pineScripts)
                    } label: {
                        Label("从开仓前自动播放", systemImage: "play.circle")
                    }
                    Divider()
                }
                Button {
                    tab.beginBarReplayPick(pineScripts: store.pineScripts)
                } label: {
                    Label("选择 K 线 (图表点选)", systemImage: "scissors")
                }
                Button {
                    withAnimation(.spring(response: 0.2, dampingFraction: 0.9)) {
                        store.showReplayDatePicker = true
                    }
                } label: {
                    Label("日期…", systemImage: "calendar")
                }
                Button {
                    tab.pickEarliestReplayBar(pineScripts: store.pineScripts)
                } label: {
                    Label("最早可用日期", systemImage: "flag")
                }
                Button {
                    tab.pickRandomReplayBar(pineScripts: store.pineScripts)
                } label: {
                    Label("随机 K 线", systemImage: "die.face.5")
                }
            } label: {
                HStack(spacing: 5) {
                    Image(systemName: "scissors")
                        .font(.system(size: 11, weight: .medium))
                    Text(tab.barReplayPicking ? "点击 K 线裁剪…" : "选择 K 线")
                        .font(.system(size: 11.5, weight: .medium))
                    Image(systemName: "chevron.up")
                        .font(.system(size: 8.5, weight: .semibold))
                        .foregroundStyle(tab.barReplayPicking ? palette.solidActiveFg.opacity(0.8) : palette.textSecondary)
                }
                .foregroundStyle(tab.barReplayPicking ? palette.solidActiveFg : palette.textPrimary)
                .padding(.horizontal, 9)
                .frame(height: 28)
                .background(tab.barReplayPicking ? palette.solidActiveBg : palette.controlActiveBg)
                .clipShape(RoundedRectangle(cornerRadius: 5))
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()

            barDivider

            // Play / Pause
            Button {
                tab.toggleBarReplayPlay(pineScripts: store.pineScripts)
            } label: {
                Image(systemName: tab.barReplayPlaying ? "pause.fill" : "play.fill")
                    .font(.system(size: 11.5))
                    .foregroundStyle(palette.textPrimary)
                    .frame(width: 28, height: 28)
                    .background(tab.barReplayPlaying ? palette.controlActiveBg : Color.clear)
                    .clipShape(RoundedRectangle(cornerRadius: 5))
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(tab.barReplayLoading || tab.barReplayNoDataMessage != nil)
            .fastTooltip(tab.barReplayPlaying ? "暂停 (Space)" : "播放 (Space)", edge: .top, darkChrome: palette.darkChrome)

            // Step Forward 1 bar
            Button {
                tab.stepBarReplay(by: 1, pineScripts: store.pineScripts)
            } label: {
                Image(systemName: "forward.frame.fill")
                    .font(.system(size: 11.5))
                    .foregroundStyle(palette.textPrimary)
                    .frame(width: 28, height: 28)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(tab.barReplayPicking || tab.barReplayLoading || tab.barReplayNoDataMessage != nil)
            .fastTooltip("步进 1 根 K 线 (⇧→)", edge: .top, darkChrome: palette.darkChrome)

            // Speed menu (0.5x ~ 10x)
            Menu {
                ForEach(speeds, id: \.self) { sp in
                    Button {
                        tab.barReplaySpeed = sp
                    } label: {
                        HStack {
                            Text(speedLabel(sp))
                            if tab.barReplaySpeed == sp { Image(systemName: "checkmark") }
                        }
                    }
                }
            } label: {
                Text(speedLabel(tab.barReplaySpeed))
                    .font(.system(size: 11.5, weight: .semibold))
                    .monospacedDigit()
                    .foregroundStyle(palette.textPrimary)
                    .padding(.horizontal, 7)
                    .frame(height: 28)
                    .background(palette.rowHoverBg)
                    .clipShape(RoundedRectangle(cornerRadius: 5))
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()
            .fastTooltip("回放速度", edge: .top, darkChrome: palette.darkChrome)

            if tab.barReplayLoading {
                ProgressView()
                    .controlSize(.mini)
                    .padding(.horizontal, 4)
            } else {
                Text(tab.effectivePeriod.label)
                    .font(.system(size: 11, weight: .medium))
                    .monospacedDigit()
                    .foregroundStyle(palette.textSecondary)
                    .padding(.horizontal, 4)

                if !progressText.isEmpty {
                    Text(progressText)
                        .font(.system(size: 10.5))
                        .monospacedDigit()
                        .foregroundStyle(palette.textMuted)
                        .padding(.trailing, 2)
                }
            }

            if tab.replayPayload == nil {
                fullHistoryCapsule
            }

            barDivider

            // Jump to real-time / full range
            Button {
                tab.jumpBarReplayToEnd(pineScripts: store.pineScripts)
            } label: {
                Image(systemName: "forward.end.fill")
                    .font(.system(size: 11))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 26, height: 28)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .fastTooltip("跳到实时末尾", edge: .top, darkChrome: palette.darkChrome)

            // Close replay
            Button {
                if tab.replayPayload != nil {
                    tab.exitReplay()
                    tab.recomputePineScripts(store.pineScripts)
                } else {
                    tab.exitBarReplay(pineScripts: store.pineScripts)
                }
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 26, height: 28)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .fastTooltip("退出回放", edge: .top, darkChrome: palette.darkChrome)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 5)
        .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel, isModal: true)
        .shadow(color: Color.black.opacity(0.32), radius: 14, y: 5)
    }

    private var barDivider: some View {
        Rectangle()
            .fill(palette.hairline)
            .frame(width: 1, height: 16)
            .padding(.horizontal, 2)
    }

    private static let earliestDayFmt: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = TimeZone(identifier: "Asia/Shanghai") ?? .current
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    /// Compact offline full-history status / download pill (Stitch `db0e2e03197f48f8a195f99dfeeaecf8`).
    @ViewBuilder
    private var fullHistoryCapsule: some View {
        let st = store.fullHistoryStatus(for: tab.symbol)
        if let st, st.isReady {
            let earliest = (st.earliestMs ?? tab.currentEarliestAvailableMs).map {
                Self.earliestDayFmt.string(from: Date(timeIntervalSince1970: $0 / 1000.0))
            }
            capsuleLabel(icon: "checkmark.circle", text: "全历史", tint: Color(hex: 0x10B981))
                .fastTooltip(earliest.map { "本地全历史已就绪 · 最早 \($0)" } ?? "本地全历史已就绪", edge: .top, darkChrome: palette.darkChrome)
        } else if let st, st.isSyncing {
            capsuleLabel(icon: "arrow.triangle.2.circlepath", text: "\(Int(st.progressPct.rounded()))%", tint: Color(hex: 0xF59E0B))
                .fastTooltip("正在后台离线同步全历史 K 线", edge: .top, darkChrome: palette.darkChrome)
        } else {
            Button {
                Task { await store.requestOfflineFullHistory(symbol: tab.symbol) }
            } label: {
                capsuleLabel(icon: "arrow.down.circle", text: "离线", tint: palette.textSecondary)
            }
            .buttonStyle(.plain)
            .fastTooltip("点击离线下载该合约全历史 K 线", edge: .top, darkChrome: palette.darkChrome)
        }
    }

    private func capsuleLabel(icon: String, text: String, tint: Color) -> some View {
        HStack(spacing: 3) {
            Image(systemName: icon)
                .font(.system(size: 10, weight: .semibold))
            Text(text)
                .font(.system(size: 10.5, weight: .medium))
                .monospacedDigit()
                .lineLimit(1)
        }
        .foregroundStyle(tint)
        .padding(.horizontal, 7)
        .frame(height: 22)
        .background(tint.opacity(0.12))
        .overlay(RoundedRectangle(cornerRadius: 5).stroke(tint.opacity(0.35), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 5))
        .fixedSize()
        .contentShape(Rectangle())
    }

    private func speedLabel(_ sp: Double) -> String {
        sp < 1 ? String(format: "%.1fx", sp) : "\(Int(sp))x"
    }
}
