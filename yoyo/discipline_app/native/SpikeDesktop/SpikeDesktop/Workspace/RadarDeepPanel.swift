import SwiftUI

/// This clock only updates a label. It never starts work or mutates a result.
struct RadarSnapshotTime: View {
    let radar: MarketRadarSession
    let date: Date
    let palette: TerminalPalette

    var body: some View {
        TimelineView(.everyMinute) { clock in
            let old = floor(date.timeIntervalSince1970 / 900) != floor(clock.date.timeIntervalSince1970 / 900)
            HStack(spacing: 4) {
                Text(old ? "历史快照" : "快照")
                Text(date, format: .dateTime.month(.twoDigits).day(.twoDigits).hour().minute())
                    .monospacedDigit()
            }
            .foregroundStyle(old ? palette.warn : palette.textSecondary)
            .font(AppFont.caption()).lineLimit(1).minimumScaleFactor(0.85)
            .help("行情截至扫描时点。收线不清空列表，重新分析成功后才替换。")
        }
    }
}

// Stitch 8978791379095391159 / dc99d131a91b45f6bad2c4fd14cc7862
// PNG 7bbdb6d1fc5a49b08bbe039672af8260 · HTML c97443977b9a40e69d0ee5f789acd5d3.
struct RadarDeepPanel: View {
    let radar: MarketRadarSession
    let store: WorkspaceStore
    let palette: TerminalPalette
    let detail: MarketRadarSession.Detail
    @State private var enlarge = false
    @State private var anonymous = false
    @State private var showRules = false

    private var accent: Color { palette.darkChrome ? .cyan : palette.accent }
    private var item: RadarObservation { detail.item }
    private var book: RadarDeepReview.Playbook { RadarDeepReview.rules(for: item) }
    private var line: some View { Rectangle().fill(palette.hairline).frame(height: 1) }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 7) {
                Button { radar.dismissDetail() } label: {
                    Label("单币深度分析", systemImage: "chevron.left").font(AppFont.subhead())
                        .frame(height: 34).contentShape(Rectangle())
                }.buttonStyle(.plain).help(detail.running ? "停止复核并返回" : "返回分析列表")
                Spacer(minLength: 0)
                Text("\(PriceFormatter.shortSymbol(item.symbol)) · \(item.overview ? "结构观察" : (item.cloudOnly ? "云带" : item.kind.rawValue) + " · " + item.period.label)")
                    .font(AppFont.monoCaption()).lineLimit(1).minimumScaleFactor(0.8)
                    .padding(.horizontal, 6).padding(.vertical, 4)
                    .background(palette.textMuted.opacity(0.11), in: RoundedRectangle(cornerRadius: 4))
            }.padding(.horizontal, 12).frame(height: 44)
            line
            ScrollView {
                VStack(alignment: .leading, spacing: 11) {
                    if let data = detail.localImage, let image = NSImage(data: data) {
                        Button { enlarge = true } label: {
                            Image(nsImage: image).resizable().scaledToFit()
                                .clipShape(RoundedRectangle(cornerRadius: 7))
                        }
                        .buttonStyle(.plain).help("放大查看行情与 AI 匿名图")
                        .popover(isPresented: $enlarge, arrowEdge: .leading) {
                            VStack(spacing: 6) {
                                HStack {
                                    Text(anonymous ? "AI 收到的图 · 相对 15m 收盘" : "\(PriceFormatter.shortSymbol(item.symbol)) · 右上收盘时间 · 横轴开盘时间 · UTC+8")
                                    Spacer()
                                    Picker("预览", selection: $anonymous) {
                                        Text("本地图").tag(false)
                                        Text("匿名图").tag(true)
                                    }.labelsHidden().pickerStyle(.segmented).frame(width: 154)
                                }.padding(.horizontal, 9)
                                if let bytes = anonymous ? detail.image : detail.localImage, let sheet = NSImage(data: bytes) {
                                    Image(nsImage: sheet).resizable().scaledToFit()
                                }
                            }.padding(8)
                            .frame(width: min(1080, (NSScreen.main?.visibleFrame.width ?? 1024) * 0.66,
                                              (NSScreen.main?.visibleFrame.height ?? 800) * 1.24))
                        }
                    } else if detail.error == nil {
                        ProgressView("正在生成快照图").frame(maxWidth: .infinity).frame(height: 160)
                    }
                    HStack {
                        RadarSnapshotTime(radar: radar, date: detail.cut, palette: palette)
                        Spacer()
                        Text("12H · 4H · 1H · 15m").font(AppFont.monoMicro()).foregroundStyle(palette.textSecondary)
                    }
                    line
                    if let answer = detail.answer {
                        verdict(answer)
                    } else {
                        action
                    }
                    line
                    DisclosureGroup("复核依据 · \(RadarDeepReview.revision)", isExpanded: $showRules) {
                        VStack(alignment: .leading, spacing: 7) {
                            Text(RadarDeepReview.common)
                            Text(book.context)
                        }.font(AppFont.caption()).foregroundStyle(palette.textSecondary)
                            .fixedSize(horizontal: false, vertical: true).padding(.top, 6)
                    }.font(AppFont.body(.medium))
                }.padding(13)
            }
            line
            HStack {
                Label("匿名读图 · 仅供观察", systemImage: "lock.shield")
                Spacer()
                Text("Astra 6.3 · Ultra").font(AppFont.monoCaption())
            }.font(AppFont.caption()).foregroundStyle(palette.textSecondary).padding(12)
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var action: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("按快照逐项核对").font(AppFont.subhead())
            ForEach(book.checks, id: \.self) { check in
                Label(check, systemImage: "circle").font(AppFont.body()).foregroundStyle(palette.textSecondary)
            }
            if let error = detail.error {
                Text(error).font(AppFont.caption()).foregroundStyle(palette.warn)
            }
            Button {
                if detail.running { radar.stopDetail() }
                else { radar.reviewDetail(store: store) }
            } label: {
                HStack {
                    if detail.running { ProgressView().controlSize(.small) }
                    else { Image(systemName: "sparkles") }
                    Text(detail.running ? "正在读图 · 停止复核" : "Astra 6.3 Ultra · 开始复核")
                }
                .font(AppFont.body(.medium)).foregroundStyle(accent)
                .frame(maxWidth: .infinity).frame(height: 35)
                .background(accent.opacity(0.11), in: RoundedRectangle(cornerRadius: 6))
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(accent.opacity(0.35)))
                .contentShape(Rectangle())
            }.buttonStyle(.plain).disabled(detail.image == nil)
            Text("仅发送匿名图、结构特征和规则摘要，本地价格与日期不发送。开始复核会消耗 Codex 额度，不读取聊天记录。")
                .font(AppFont.caption()).foregroundStyle(palette.textSecondary).lineSpacing(3)
        }
    }

    private func verdict(_ answer: RadarDeepReview.Answer) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(answer.headline(for: item)).font(AppFont.subhead()).foregroundStyle(palette.warn)
            ForEach(Array(zip(MarketRadar.periods, answer.frames)), id: \.0) { period, text in
                HStack(alignment: .top) {
                    Text(period.label).font(AppFont.monoCaption(.medium)).frame(width: 31, alignment: .leading)
                    Text(text).font(AppFont.caption()).foregroundStyle(palette.textSecondary)
                }
            }
            ForEach(answer.checks, id: \.id) { finding in
                let label = book.checks[finding.id - 1]
                switch finding.state {
                case .met: note("已满足", label, finding.fact, "checkmark.circle", palette.bull)
                case .missing: note("未满足", label, finding.fact, "clock", palette.warn)
                case .unknown: note("待核实", label, finding.fact, "questionmark.circle", palette.textSecondary)
                case .veto: note("否决", label, finding.fact, "xmark.circle", palette.bear)
                }
            }
            note("下一步看什么", "", answer.next, "arrow.right.circle", accent)
        }.textSelection(.enabled)
    }

    private func note(_ state: String, _ title: String, _ body: String, _ icon: String, _ tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Label(state, systemImage: icon).font(AppFont.body(.medium)).foregroundStyle(tint)
            if !title.isEmpty { Text(title).font(AppFont.caption(.semibold)) }
            Text(body).font(AppFont.body()).foregroundStyle(palette.textSecondary).lineSpacing(2)
        }.frame(maxWidth: .infinity, alignment: .leading).padding(10)
            .background(palette.textMuted.opacity(0.07), in: RoundedRectangle(cornerRadius: 7))
    }
}
