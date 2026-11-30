import SwiftUI

/// Web-parity right-aligned editorial reading drawer (Tear Sheet) for Strategy Booklets.
/// Mirrors `reclaim-strategy-book.css` typography, 6-column KPI ribbon, interactive equity curve,
/// visual annual return bar chart, clean financial tables, and two-column rule notes.
struct StrategyBookletSheet: View {
    var store: WorkspaceStore
    let palette: TerminalPalette
    @Binding var isPresented: Bool

    @State private var hoverIndex: Int?
    @State private var logEquity: Bool = false

    private var track: String { store.selectedPaperTrack }
    private var history: BookletHistoryPayload? { store.bookletHistory[track] }
    private var research: ResearchAccountBooklet? { store.researchBooklet?.accounts[track] }

    var body: some View {
        GeometryReader { geo in
            ZStack(alignment: .trailing) {
                Color.black.opacity(palette.darkChrome ? 0.52 : 0.24)
                    .ignoresSafeArea()
                    .onTapGesture { dismiss() }

                let drawerW = min(max(720, geo.size.width * 0.74), 1080)
                VStack(spacing: 0) {
                    header
                    trackTabRibbon
                    Rectangle().fill(palette.hairline).frame(height: 1)

                    ScrollView {
                        VStack(alignment: .leading, spacing: 24) {
                            if let summary = history?.summary {
                                kpiRibbon(summary)
                            }

                            if let pts = history?.points, pts.count > 1 {
                                equityFigure(points: pts)
                            } else if store.backtestLoading {
                                HStack(spacing: 8) {
                                    ProgressView().controlSize(.small)
                                    Text("正在读取策略小册与净值历史…")
                                        .font(.system(size: 12))
                                        .foregroundStyle(palette.textSecondary)
                                }
                                .frame(maxWidth: .infinity, minHeight: 180)
                            }

                            if let yearly = history?.yearly, !yearly.isEmpty {
                                annualReturnBarChart(yearly)
                            }

                            if let res = research {
                                researchSection(res)
                            }

                            notesTwoColumn
                        }
                        .padding(.horizontal, 26)
                        .padding(.vertical, 22)
                    }
                }
                .frame(width: drawerW, height: geo.size.height)
                .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: 0, isModal: true)
                .overlay(alignment: .leading) {
                    Rectangle().fill(palette.hairline).frame(width: 1)
                }
                .shadow(color: Color.black.opacity(palette.darkChrome ? 0.55 : 0.18), radius: 28, x: -8)
            }
        }
        .task(id: track) {
            await store.loadBookletAndBacktest(track: track)
        }
        .onExitCommand { dismiss() }
    }

    private func dismiss() {
        withAnimation(.easeOut(duration: 0.16)) {
            isPresented = false
        }
    }

    // MARK: - Editorial Header

    private var header: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 10) {
                    Text(track)
                        .font(.system(size: 20, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                    if let status = research?.status {
                        Text(status)
                            .font(.system(size: 11, weight: .medium))
                            .foregroundStyle(palette.textSecondary)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(palette.controlActiveBg)
                            .clipShape(Capsule())
                    }
                }
                if let info = store.availableStrategyTracks.first(where: { $0.key == track }) {
                    Text("\(info.group)账户 · \(info.label)")
                        .font(.system(size: 11.5))
                        .foregroundStyle(palette.textMuted)
                }
            }

            Spacer()

            Button {
                store.activeDockTab = .booklet
                store.rightSidebarVisible = true
                dismiss()
            } label: {
                HStack(spacing: 5) {
                    Image(systemName: "play.rectangle")
                        .font(.system(size: 11.5))
                    Text("历史开仓回放")
                        .font(.system(size: 12, weight: .semibold))
                }
                .foregroundStyle(palette.solidActiveFg)
                .padding(.horizontal, 12)
                .padding(.vertical, 6)
                .background(palette.solidActiveBg)
                .clipShape(RoundedRectangle(cornerRadius: 6))
            }
            .buttonStyle(.plain)

            Button {
                dismiss()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(palette.textSecondary)
                    .frame(width: 28, height: 28)
                    .background(palette.rowHoverBg)
                    .clipShape(Circle())
            }
            .buttonStyle(.plain)
            .help("关闭策略小册 (Esc)")
        }
        .padding(.horizontal, 26)
        .padding(.top, 16)
        .padding(.bottom, 10)
    }

    private var trackTabRibbon: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 4) {
                ForEach(store.availableStrategyTracks) { info in
                    let selected = (info.key == track)
                    Button {
                        hoverIndex = nil
                        Task { await store.loadBookletAndBacktest(track: info.key) }
                    } label: {
                        Text(info.key)
                            .font(.system(size: 11.5, weight: selected ? .semibold : .regular))
                            .monospacedDigit()
                            .foregroundStyle(selected ? palette.textPrimary : palette.textSecondary)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(selected ? palette.controlActiveBg : Color.clear)
                            .clipShape(RoundedRectangle(cornerRadius: 6))
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 22)
            .padding(.bottom, 10)
        }
    }

    // MARK: - 6-Column Financial KPI Ribbon

    private func kpiRibbon(_ s: BookletSummary) -> some View {
        let cards: [(String, String, Color)] = [
            ("起始资金", s.start.map { String(format: "%.0fU", $0) } ?? "—", palette.textPrimary),
            ("期末净值", s.end.map { formatUsdt($0) } ?? "—", (s.pnl ?? 0) >= 0 ? palette.bull : palette.bear),
            ("最大回撤", s.maxDrawdownPct.map { String(format: "-%.2f%%", abs($0)) } ?? "—", palette.bear),
            ("胜率", s.winPct.map { String(format: "%.1f%%", $0) } ?? "—", palette.textPrimary),
            ("盈亏比 (PF)", s.profitFactor.map { String(format: "%.2f", $0) } ?? "—", palette.textPrimary),
            ("成交笔数", s.trades.map { "\(Int($0))" } ?? "—", palette.textPrimary),
        ]

        return HStack(spacing: 0) {
            ForEach(Array(cards.enumerated()), id: \.offset) { idx, c in
                VStack(alignment: .leading, spacing: 4) {
                    Text(c.0)
                        .font(.system(size: 11))
                        .foregroundStyle(palette.textMuted)
                    Text(c.1)
                        .font(.system(size: 20, weight: .semibold))
                        .monospacedDigit()
                        .foregroundStyle(c.2)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.trailing, idx < cards.count - 1 ? 12 : 0)
            }
        }
        .padding(.bottom, 16)
        .overlay(alignment: .bottom) {
            Rectangle().fill(palette.hairline).frame(height: 1)
        }
    }

    // MARK: - Interactive High-Res Equity Curve Figure

    private func equityFigure(points: [BookletEquityPoint]) -> some View {
        let activePt = hoverIndex.flatMap { ($0 >= 0 && $0 < points.count) ? points[$0] : nil } ?? points.last
        let startEq = max(1, points.first?.equity ?? 1000)
        let isPositive = (points.last?.equity ?? startEq) >= startEq
        let lineCol = isPositive ? palette.bull : palette.bear

        return VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Text("历史资金曲线")
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundStyle(palette.textPrimary)

                if let pt = activePt {
                    HStack(spacing: 10) {
                        Text(PriceFormatter.shanghaiShort(ms: pt.timeMs))
                            .foregroundStyle(palette.textMuted)
                        Text(formatUsdt(pt.equity))
                            .fontWeight(.semibold)
                            .foregroundStyle(palette.textPrimary)
                        Text(String(format: "收益 %+.1f%%", pt.returnPct))
                            .foregroundStyle(pt.returnPct >= 0 ? palette.bull : palette.bear)
                        Text(String(format: "回撤 -%.2f%%", abs(pt.drawdownPct)))
                            .foregroundStyle(palette.bear.opacity(0.9))
                    }
                    .font(.system(size: 11.5))
                    .monospacedDigit()
                }

                Spacer()

                HStack(spacing: 2) {
                    scaleChip(label: "线性", active: !logEquity) { logEquity = false }
                    scaleChip(label: "对数", active: logEquity) { logEquity = true }
                }
                .padding(2)
                .background(palette.sidebarBg)
                .clipShape(RoundedRectangle(cornerRadius: 5))
            }

            GeometryReader { geo in
                let leftPad: CGFloat = 60
                let topPad: CGFloat = 12
                let botPad: CGFloat = 22
                let plotW = max(60, geo.size.width - leftPad - 10)
                let plotH = max(60, geo.size.height - topPad - botPad)

                Canvas { ctx, size in
                    let rawVals = points.map { max(1e-3, $0.equity) }
                    let mapped: [Double] = logEquity ? rawVals.map { log($0) } : rawVals
                    let minV = mapped.min() ?? 0
                    let maxV = mapped.max() ?? 1
                    let span = max(1e-6, maxV - minV)

                    func xPos(_ i: Int) -> CGFloat {
                        leftPad + CGFloat(i) / CGFloat(max(1, points.count - 1)) * plotW
                    }
                    func yPos(_ val: Double) -> CGFloat {
                        let m = logEquity ? log(max(1e-3, val)) : val
                        let norm = (m - minV) / span
                        return topPad + plotH * (1 - CGFloat(norm))
                    }

                    // Horizontal reference grid + crisp Y labels
                    for step in 0...4 {
                        let frac = Double(step) / 4.0
                        let mVal = minV + span * frac
                        let realVal = logEquity ? exp(mVal) : mVal
                        let y = floor(topPad + plotH * CGFloat(1 - frac)) + 0.5
                        var g = Path()
                        g.move(to: CGPoint(x: leftPad, y: y))
                        g.addLine(to: CGPoint(x: leftPad + plotW, y: y))
                        ctx.stroke(g, with: .color(palette.hairline.opacity(0.65)), lineWidth: 1)
                        ctx.draw(
                            Text(formatUsdt(realVal))
                                .font(.system(size: 10))
                                .monospacedDigit()
                                .foregroundStyle(palette.textMuted),
                            at: CGPoint(x: leftPad - 8, y: y),
                            anchor: .trailing
                        )
                    }

                    // X axis date anchors (start, 1/3, 2/3, end)
                    for k in 0...3 {
                        let idx = Int(round(Double(k) / 3.0 * Double(points.count - 1)))
                        let x = xPos(idx)
                        ctx.draw(
                            Text(formatYearMonth(ms: points[idx].timeMs))
                                .font(.system(size: 10))
                                .monospacedDigit()
                                .foregroundStyle(palette.textMuted),
                            at: CGPoint(x: x, y: topPad + plotH + 12)
                        )
                    }

                    // Baseline at starting capital
                    let baseY = floor(yPos(startEq)) + 0.5
                    if baseY >= topPad && baseY <= topPad + plotH {
                        var base = Path()
                        base.move(to: CGPoint(x: leftPad, y: baseY))
                        base.addLine(to: CGPoint(x: leftPad + plotW, y: baseY))
                        ctx.stroke(base, with: .color(palette.textMuted.opacity(0.45)), style: StrokeStyle(lineWidth: 1, dash: [4, 4]))
                    }

                    // Area fill + crisp curve
                    var line = Path()
                    var area = Path()
                    for i in points.indices {
                        let p = CGPoint(x: xPos(i), y: yPos(points[i].equity))
                        if i == 0 {
                            line.move(to: p)
                            area.move(to: CGPoint(x: p.x, y: topPad + plotH))
                            area.addLine(to: p)
                        } else {
                            line.addLine(to: p)
                            area.addLine(to: p)
                        }
                    }
                    area.addLine(to: CGPoint(x: xPos(points.count - 1), y: topPad + plotH))
                    area.closeSubpath()

                    ctx.fill(
                        area,
                        with: .linearGradient(
                            Gradient(colors: [lineCol.opacity(0.22), lineCol.opacity(0.01)]),
                            startPoint: CGPoint(x: 0, y: topPad),
                            endPoint: CGPoint(x: 0, y: topPad + plotH)
                        )
                    )
                    ctx.stroke(line, with: .color(lineCol), style: StrokeStyle(lineWidth: 2.0, lineCap: .round, lineJoin: .round))

                    // Interactive hover guide
                    if let hiIdx = hoverIndex, hiIdx >= 0, hiIdx < points.count {
                        let px = xPos(hiIdx)
                        let py = yPos(points[hiIdx].equity)
                        var guide = Path()
                        guide.move(to: CGPoint(x: px, y: topPad))
                        guide.addLine(to: CGPoint(x: px, y: topPad + plotH))
                        ctx.stroke(guide, with: .color(palette.textSecondary.opacity(0.55)), style: StrokeStyle(lineWidth: 1, dash: [3, 3]))
                        ctx.fill(Path(ellipseIn: CGRect(x: px - 4.5, y: py - 4.5, width: 9, height: 9)), with: .color(lineCol))
                        ctx.stroke(Path(ellipseIn: CGRect(x: px - 4.5, y: py - 4.5, width: 9, height: 9)), with: .color(palette.chromeBg), lineWidth: 2)
                    }
                }
                .contentShape(Rectangle())
                .onContinuousHover { phase in
                    switch phase {
                    case .active(let loc):
                        let ratio = min(max(0, (loc.x - leftPad) / max(1, plotW)), 1)
                        hoverIndex = Int(round(ratio * CGFloat(points.count - 1)))
                    case .ended:
                        hoverIndex = nil
                    }
                }
            }
            .frame(height: 240)
        }
        .padding(16)
        .background(palette.sidebarBg)
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(palette.hairline, lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    private func scaleChip(label: String, active: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(label)
                .font(.system(size: 10.5, weight: active ? .semibold : .regular))
                .foregroundStyle(active ? palette.textPrimary : palette.textMuted)
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(active ? palette.controlActiveBg : Color.clear)
                .clipShape(RoundedRectangle(cornerRadius: 4))
        }
        .buttonStyle(.plain)
    }

    // MARK: - Annual Return Visual Bar Chart

    private func annualReturnBarChart(_ rows: [BookletYearReturn]) -> some View {
        let maxAbs = max(10.0, rows.map { abs($0.returnPct) }.max() ?? 100.0)
        let hasNeg = rows.contains { $0.returnPct < 0 }

        return VStack(alignment: .leading, spacing: 12) {
            Text("分年度收益")
                .font(.system(size: 15, weight: .semibold))
                .foregroundStyle(palette.textPrimary)

            HStack(alignment: .bottom, spacing: 12) {
                ForEach(rows) { item in
                    let isPos = item.returnPct >= 0
                    let barCol = isPos ? palette.bull : palette.bear
                    let frac = min(1.0, abs(item.returnPct) / maxAbs)
                    let maxBarH: CGFloat = hasNeg ? 78 : 108
                    let h = max(6, CGFloat(frac) * maxBarH)

                    VStack(spacing: 5) {
                        if isPos {
                            Spacer(minLength: 0)
                            Text(String(format: "%+.1f%%", item.returnPct))
                                .font(.system(size: 11, weight: .semibold))
                                .monospacedDigit()
                                .foregroundStyle(barCol)
                            RoundedRectangle(cornerRadius: 4, style: .continuous)
                                .fill(barCol.opacity(0.82))
                                .frame(height: h)
                            if hasNeg {
                                Rectangle().fill(palette.hairline).frame(height: 1)
                                Color.clear.frame(height: 36)
                            }
                        } else {
                            Spacer(minLength: 0)
                            Rectangle().fill(palette.hairline).frame(height: 1)
                            RoundedRectangle(cornerRadius: 4, style: .continuous)
                                .fill(barCol.opacity(0.82))
                                .frame(height: min(32, max(6, h * 0.55)))
                            Text(String(format: "%+.1f%%", item.returnPct))
                                .font(.system(size: 11, weight: .semibold))
                                .monospacedDigit()
                                .foregroundStyle(barCol)
                        }

                        Text(item.year)
                            .font(.system(size: 11, weight: .medium))
                            .monospacedDigit()
                            .foregroundStyle(palette.textMuted)
                            .padding(.top, 2)
                    }
                    .frame(maxWidth: .infinity)
                }
            }
            .frame(height: 160)
            .padding(.horizontal, 14)
            .padding(.vertical, 12)
            .background(palette.sidebarBg)
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(palette.hairline, lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 10))
        }
    }

    // MARK: - Editorial Financial Tables

    private func researchSection(_ res: ResearchAccountBooklet) -> some View {
        VStack(alignment: .leading, spacing: 20) {
            if let headers = res.headers, let rows = res.rows, !rows.isEmpty {
                editorialTable(title: "各区间研究统计", headers: headers, rows: rows)
            }
            if let cHeaders = res.capitalHeaders, let cRows = res.capitalRows, !cRows.isEmpty {
                editorialTable(title: "资金账户区间表现", headers: cHeaders, rows: cRows)
            }
        }
    }

    private func editorialTable(title: String, headers: [String], rows: [[JSONCellValue]]) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title)
                .font(.system(size: 15, weight: .semibold))
                .foregroundStyle(palette.textPrimary)

            VStack(spacing: 0) {
                HStack(spacing: 8) {
                    ForEach(headers.indices, id: \.self) { i in
                        Text(headers[i])
                            .font(.system(size: 11, weight: .medium))
                            .foregroundStyle(palette.textMuted)
                            .frame(maxWidth: .infinity, alignment: i == 0 ? .leading : .trailing)
                    }
                }
                .padding(.vertical, 8)
                .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline).frame(height: 1) }

                ForEach(rows.indices, id: \.self) { rIdx in
                    let row = rows[rIdx]
                    HStack(spacing: 8) {
                        ForEach(row.indices, id: \.self) { cIdx in
                            Text(row[cIdx].displayText)
                                .font(.system(size: 12, weight: cIdx == 0 ? .medium : .regular))
                                .monospacedDigit()
                                .foregroundStyle(palette.textPrimary)
                                .frame(maxWidth: .infinity, alignment: cIdx == 0 ? .leading : .trailing)
                        }
                    }
                    .padding(.vertical, 9)
                    .background(rIdx % 2 == 1 ? palette.rowHoverBg.opacity(0.45) : Color.clear)
                    .overlay(alignment: .bottom) { Rectangle().fill(palette.hairline.opacity(0.55)).frame(height: 1) }
                }
            }
        }
    }

    // MARK: - Two-Column Rule & Methodology Notes

    private var notesTwoColumn: some View {
        let ruleNote = history?.metaNote ?? research?.note
        let method = store.researchBooklet?.methodology

        return HStack(alignment: .top, spacing: 14) {
            if let ruleNote, !ruleNote.isEmpty {
                editorialNoteCard(title: "规则与口径说明", text: ruleNote)
            }
            if let method, !method.isEmpty {
                editorialNoteCard(title: "回测成本与口径", text: method)
            }
        }
    }

    private func editorialNoteCard(title: String, text: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title)
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundStyle(palette.textPrimary)
            Text(text)
                .font(.system(size: 11.5))
                .foregroundStyle(palette.textSecondary)
                .lineSpacing(4)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
        .background(palette.sidebarBg)
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(palette.hairline, lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    private func formatUsdt(_ value: Double) -> String {
        if abs(value) >= 10_000 { return String(format: "%.1f万U", value / 10_000) }
        return String(format: "%.1fU", value)
    }

    private func formatYearMonth(ms: Double) -> String {
        let df = DateFormatter()
        df.dateFormat = "yyyy/MM"
        df.timeZone = TimeZone(identifier: "Asia/Shanghai")
        return df.string(from: Date(timeIntervalSince1970: ms / 1000.0))
    }
}
