import SwiftUI

/// Shared calendar for navigating the chart and selecting a Bar Replay cut.
/// Features Monday-first custom calendar grid, YYYY-MM-DD + HH:MM inputs, quick clock picker,
/// "选择第一个可用日期" shortcut, and crisp monochrome theme adaptation (zero popover overflow).
struct ReplayDatePickerModal: View {
    var tab: ChartTabState
    var store: WorkspaceStore
    let palette: TerminalPalette
    let mode: ChartDatePickerMode

    @State private var jumpTask: Task<Void, Never>?
    @State private var jumpError: String?

    @State private var displayedMonth: Date = Date()
    @State private var selectedDay: Date = Date()
    @State private var dateText: String = ""
    @State private var timeText: String = "00:00"
    @State private var hoveredDayKey: String?

    private static let shanghaiTZ = TimeZone(identifier: "Asia/Shanghai") ?? .current

    private static var shanghaiCal: Calendar {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = shanghaiTZ
        cal.firstWeekday = 2 // Monday first (1:1 TradingView Chinese calendar)
        return cal
    }

    private static let dateFmt: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = shanghaiTZ
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    private static let timeFmt: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = shanghaiTZ
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "HH:mm"
        return f
    }()

    private static let monthTitleFmt: DateFormatter = {
        let f = DateFormatter()
        f.timeZone = shanghaiTZ
        f.locale = Locale(identifier: "zh_CN")
        f.dateFormat = "M月 yyyy"
        return f
    }()

    private let weekdayHeaders = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    private let quickTimes = ["00:00", "04:00", "08:00", "12:00", "16:00", "20:00"]

    private var surfaceBg: Color {
        palette.darkChrome ? Color(hex: 0x2A2B30) : Color(hex: 0xFFFFFF)
    }

    private var calendarWellBg: Color {
        palette.darkChrome ? Color(hex: 0x1E1F24) : Color(hex: 0xF5F7FA)
    }

    private var inputBorder: Color {
        palette.darkChrome ? Color.white.opacity(0.22) : Color(hex: 0xD1D5DB)
    }

    private var subtleButtonBg: Color {
        palette.darkChrome ? Color(hex: 0x3A3B42) : Color(hex: 0xEEF1F6)
    }

    var body: some View {
        ZStack {
            Color.black.opacity(palette.darkChrome ? 0.56 : 0.28)
                .ignoresSafeArea()
                .onTapGesture { dismiss() }

            VStack(alignment: .leading, spacing: 14) {
                // Header: "选择日期" + close X
                HStack {
                    Text(mode == .history ? "跳转到时间" : "选择日期")
                        .font(.system(size: 15.5, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                    Spacer()
                    Button {
                        dismiss()
                    } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 12.5, weight: .medium))
                            .foregroundStyle(palette.textSecondary)
                            .frame(width: 26, height: 26)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }

                if mode == .history {
                    HStack {
                        Text("日期与时间")
                        Spacer()
                        Text("UTC+8").monospacedDigit()
                    }
                    .font(AppFont.caption(.regular))
                    .foregroundStyle(palette.textSecondary)
                }

                // Dual input row: YYYY-MM-DD + HH:MM
                HStack(spacing: 8) {
                    HStack(spacing: 6) {
                        TextField("YYYY-MM-DD", text: $dateText)
                            .textFieldStyle(.plain)
                            .font(.system(size: 12.5, weight: .regular))
                            .monospacedDigit()
                            .foregroundStyle(palette.textPrimary)
                            .accessibilityIdentifier("chart.date")
                            .onSubmit {
                                if mode == .history { confirmSelection() } else { applyTypedDate() }
                            }
                        Image(systemName: "calendar")
                            .font(.system(size: 12))
                            .foregroundStyle(palette.textSecondary)
                    }
                    .padding(.horizontal, 10)
                    .frame(height: 32)
                    .background(calendarWellBg)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(inputBorder, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 6))

                    HStack(spacing: 5) {
                        TextField("HH:MM", text: $timeText)
                            .textFieldStyle(.plain)
                            .font(.system(size: 12.5, weight: .regular))
                            .monospacedDigit()
                            .foregroundStyle(palette.textPrimary)
                            .frame(width: 44)
                            .accessibilityIdentifier("chart.time")
                            .onSubmit { confirmSelection() }
                        Menu {
                            ForEach(quickTimes, id: \.self) { t in
                                Button(t) { timeText = t }
                            }
                        } label: {
                            Image(systemName: "clock")
                                .font(.system(size: 12))
                                .foregroundStyle(palette.textSecondary)
                                .frame(width: 18, height: 18)
                                .contentShape(Rectangle())
                        }
                        .menuStyle(.borderlessButton)
                        .menuIndicator(.hidden)
                        .fixedSize()
                    }
                    .padding(.horizontal, 9)
                    .frame(height: 32)
                    .background(calendarWellBg)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(inputBorder, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 6))
                }
                .disabled(jumpTask != nil)

                // Custom 1:1 TradingView Calendar Well
                VStack(spacing: 10) {
                    // Month navigation
                    HStack {
                        Button { shiftMonth(-1) } label: {
                            Image(systemName: "chevron.left")
                                .font(.system(size: 11.5, weight: .semibold))
                                .foregroundStyle(canRetreatMonth ? palette.textSecondary : palette.textMuted.opacity(0.35))
                                .frame(width: 26, height: 24)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .disabled(!canRetreatMonth)

                        Spacer()
                        Text(Self.monthTitleFmt.string(from: displayedMonth))
                            .font(.system(size: 13, weight: .medium))
                            .foregroundStyle(palette.textPrimary)
                        Spacer()

                        Button { shiftMonth(1) } label: {
                            Image(systemName: "chevron.right")
                                .font(.system(size: 11.5, weight: .semibold))
                                .foregroundStyle(canAdvanceMonth ? palette.textSecondary : palette.textMuted.opacity(0.35))
                                .frame(width: 26, height: 24)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .disabled(!canAdvanceMonth)
                    }
                    .padding(.horizontal, 4)

                    // Weekday headers (Monday -> Sunday)
                    LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 2), count: 7), spacing: 4) {
                        ForEach(weekdayHeaders, id: \.self) { wd in
                            Text(wd)
                                .font(.system(size: 10.5, weight: .regular))
                                .foregroundStyle(palette.textMuted)
                                .frame(height: 20)
                        }
                    }

                    // Day cells
                    let cells = monthDayCells()
                    LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 2), count: 7), spacing: 4) {
                        ForEach(cells) { cell in
                            if let day = cell.date {
                                let isSel = isSameDay(day, selectedDay)
                                let disabled = isFutureDay(day) || isBeforeEarliestDay(day)
                                let isHover = (hoveredDayKey == cell.id && !disabled)
                                Button {
                                    guard !disabled else { return }
                                    selectedDay = day
                                    dateText = Self.dateFmt.string(from: day)
                                } label: {
                                    Text("\(cell.dayNumber)")
                                        .font(.system(size: 12.5, weight: isSel ? .semibold : .regular))
                                        .monospacedDigit()
                                        .foregroundStyle(
                                            isSel ? palette.solidActiveFg :
                                                (disabled ? palette.textMuted.opacity(0.38) : palette.textPrimary)
                                        )
                                        .frame(width: 30, height: 28)
                                        .background(
                                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                                .fill(isSel ? palette.solidActiveBg : (isHover ? palette.controlActiveBg : Color.clear))
                                        )
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .disabled(disabled)
                                .onHover { inside in
                                    hoveredDayKey = inside ? cell.id : (hoveredDayKey == cell.id ? nil : hoveredDayKey)
                                }
                            } else {
                                Color.clear.frame(height: 28)
                            }
                        }
                    }
                }
                .padding(12)
                .background(calendarWellBg)
                .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                .disabled(jumpTask != nil)

                if mode == .history {
                    if let jumpError {
                        Text(jumpError)
                            .font(AppFont.caption(.medium))
                            .foregroundStyle(palette.warn)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                } else {
                    // Quick action: "跳转至最早可用历史" + exact earliest genesis date (Stitch spec)
                    Button {
                        tab.pickEarliestReplayBar()
                        dismiss()
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: "clock.arrow.circlepath")
                                .font(.system(size: 11.5, weight: .medium))
                                .foregroundStyle(palette.textSecondary)
                            Text("跳转至最早可用历史")
                                .font(.system(size: 12, weight: .medium))
                                .foregroundStyle(palette.textPrimary)
                            Spacer()
                            Text(earliestAvailableDate.map { Self.dateFmt.string(from: $0) } ?? "探测中…")
                                .font(.system(size: 11.5, weight: .semibold, design: .monospaced))
                                .foregroundStyle(earliestAvailableDate != nil ? Color(hex: 0x10B981) : palette.textMuted)
                        }
                        .padding(.horizontal, 12)
                        .frame(maxWidth: .infinity, minHeight: 32, maxHeight: 32)
                        .background(subtleButtonBg)
                        .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }

                // Footer action buttons: 取消 + 选择
                HStack(spacing: 8) {
                    Spacer()
                    Button {
                        dismiss()
                    } label: {
                        Text("取消")
                            .font(.system(size: 12.5, weight: .medium))
                            .foregroundStyle(palette.textPrimary)
                            .padding(.horizontal, 16)
                            .frame(height: 32)
                            .overlay(
                                RoundedRectangle(cornerRadius: 6, style: .continuous)
                                    .stroke(inputBorder, lineWidth: 1)
                            )
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    Button {
                        confirmSelection()
                    } label: {
                        Text(mode == .replay ? "选择" : (jumpTask == nil ? "跳转" : "加载中…"))
                            .font(.system(size: 12.5, weight: .semibold))
                            .foregroundStyle(palette.solidActiveFg)
                            .padding(.horizontal, 18)
                            .frame(height: 32)
                            .background(palette.solidActiveBg)
                            .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .disabled(jumpTask != nil)
                    .accessibilityIdentifier("chart.date.confirm")
                }
            }
            .padding(18)
            .frame(width: 304)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel, isModal: true)
            .shadow(color: Color.black.opacity(palette.darkChrome ? 0.55 : 0.20), radius: 28, y: 12)
        }
        .onAppear {
            if mode == .replay { tab.prefetchEarliestAvailableDate() }
            let initDate: Date
            if mode == .history, let t = tab.controller.historyTime ?? tab.controller.periodCenterTime {
                initDate = Date(timeIntervalSince1970: t)
            } else if let t = tab.visibleCandles.last?.time {
                initDate = Date(timeIntervalSince1970: t)
            } else {
                initDate = Date()
            }
            selectedDay = initDate
            displayedMonth = startOfMonth(initDate)
            dateText = Self.dateFmt.string(from: initDate)
            timeText = Self.timeFmt.string(from: initDate)
        }
        .onChange(of: dateText) { _, _ in
            jumpError = nil
            if mode == .history, dateText.count == 10 { applyTypedDate() }
        }
        .onChange(of: timeText) { _, _ in jumpError = nil }
        .onChange(of: tab.symbol) { _, _ in dismiss() }
        .onChange(of: tab.effectivePeriod) { _, _ in dismiss() }
        .onDisappear { jumpTask?.cancel() }
        .onExitCommand { dismiss() }
    }

    // MARK: - Calendar Helpers

    private struct DayCell: Identifiable {
        let id: String
        let date: Date?
        let dayNumber: Int
    }

    private var earliestAvailableDate: Date? {
        // A partial cache boundary does not establish the listing date.
        guard mode == .replay else { return nil }
        guard let ms = tab.currentEarliestAvailableMs ?? store.fullHistoryStatus(for: tab.symbol)?.earliestMs,
              ms > 0 else { return nil }
        return Date(timeIntervalSince1970: ms / 1000.0)
    }

    private func startOfMonth(_ d: Date) -> Date {
        let cal = Self.shanghaiCal
        let comps = cal.dateComponents([.year, .month], from: d)
        return cal.date(from: comps) ?? d
    }

    private var canAdvanceMonth: Bool {
        let curMonth = startOfMonth(Date())
        return startOfMonth(displayedMonth) < curMonth
    }

    private var canRetreatMonth: Bool {
        guard let earliest = earliestAvailableDate else { return true }
        return startOfMonth(displayedMonth) > startOfMonth(earliest)
    }

    private func shiftMonth(_ delta: Int) {
        let cal = Self.shanghaiCal
        if let next = cal.date(byAdding: .month, value: delta, to: displayedMonth) {
            displayedMonth = startOfMonth(next)
        }
    }

    private func isSameDay(_ a: Date, _ b: Date) -> Bool {
        Self.shanghaiCal.isDate(a, inSameDayAs: b)
    }

    private func isFutureDay(_ d: Date) -> Bool {
        let cal = Self.shanghaiCal
        let endOfToday = cal.startOfDay(for: Date()).addingTimeInterval(86_399)
        return d > endOfToday
    }

    private func isBeforeEarliestDay(_ d: Date) -> Bool {
        guard let earliest = earliestAvailableDate else { return false }
        let start = Self.shanghaiCal.startOfDay(for: earliest)
        return d < start
    }

    private func monthDayCells() -> [DayCell] {
        let cal = Self.shanghaiCal
        let first = startOfMonth(displayedMonth)
        guard let range = cal.range(of: .day, in: .month, for: first) else { return [] }
        // Weekday: Sunday = 1, Monday = 2 ... Saturday = 7 -> Monday-based offset 0...6
        let rawWeekday = cal.component(.weekday, from: first)
        let leadingBlanks = (rawWeekday + 5) % 7
        var out: [DayCell] = []
        for i in 0..<leadingBlanks {
            out.append(DayCell(id: "blank-\(i)", date: nil, dayNumber: 0))
        }
        for day in range {
            if let dt = cal.date(byAdding: .day, value: day - 1, to: first) {
                out.append(DayCell(id: Self.dateFmt.string(from: dt), date: dt, dayNumber: day))
            }
        }
        return out
    }

    private func applyTypedDate() {
        let trimmed = dateText.trimmingCharacters(in: .whitespacesAndNewlines)
        if let parsed = Self.dateFmt.date(from: trimmed), !isFutureDay(parsed) {
            selectedDay = parsed
            displayedMonth = startOfMonth(parsed)
        }
    }

    private func confirmSelection() {
        if mode == .history {
            guard jumpTask == nil else { return }
            guard let date = ChartDatePickerMode.parseHistoryDate(day: dateText, clock: timeText) else {
                jumpError = "请输入有效日期和时间，格式为 YYYY-MM-DD HH:mm"
                return
            }
            guard date <= Date() else {
                jumpError = "请选择当前时间或更早的时间"
                return
            }
            jumpError = nil
            jumpTask = Task { @MainActor in
                let moved = await tab.jumpToTime(date.timeIntervalSince1970)
                guard !Task.isCancelled, store.activeTab.id == tab.id, store.chartDatePicker == .history else { return }
                jumpTask = nil
                if moved {
                    dismiss()
                } else {
                    jumpError = "未取到该时刻的 K 线，请检查日期或稍后重试"
                }
            }
            return
        }
        applyTypedDate()
        let cal = Self.shanghaiCal
        var comps = cal.dateComponents([.year, .month, .day], from: selectedDay)
        let parts = timeText.trimmingCharacters(in: .whitespacesAndNewlines).split(separator: ":")
        let hh = parts.count >= 1 ? (Int(parts[0]) ?? 0) : 0
        let mm = parts.count >= 2 ? (Int(parts[1]) ?? 0) : 0
        comps.hour = min(23, max(0, hh))
        comps.minute = min(59, max(0, mm))
        comps.second = 0
        let targetDate = cal.date(from: comps) ?? selectedDay
        tab.pickReplayDate(targetDate)
        dismiss()
    }

    private func dismiss() {
        jumpTask?.cancel()
        jumpTask = nil
        withAnimation(.easeOut(duration: 0.14)) {
            store.chartDatePicker = nil
        }
    }
}
