import Foundation
import SwiftUI

/// UI diagnostics only. Keep partial failures distinct from the poll scheduler's timestamps.
enum FeedProbe: String, CaseIterable {
    case screener = "剧本快照", week = "周一", cloud = "云带", trend = "趋势线"
    case spike = "全市场报警", prices = "价格提醒", rules = "策略提醒", history = "历史索引"
}

struct FeedHealth {
    struct Reading {
        var lastSuccess: Date?
        var failure: String?
    }

    private(set) var readings: [FeedProbe: Reading] = [:]

    mutating func record(_ probe: FeedProbe, error: Error?, at date: Date = Date()) {
        if let error {
            let message: String
            switch error {
            case let api as APIError: message = api.status > 0 ? "HTTP \(api.status)" : "无效响应"
            case is DecodingError: message = "数据格式异常"
            case let url as URLError: message = url.code == .timedOut ? "请求超时" : "连接失败 (\(url.errorCode))"
            default: message = "读取失败"
            }
            readings[probe, default: Reading()].failure = message
        } else {
            readings[probe] = Reading(lastSuccess: date)
        }
    }

    func summary(_ probes: [FeedProbe]) -> Reading {
        let dates = probes.compactMap { readings[$0]?.lastSuccess }
        let failures = probes.compactMap { probe in readings[probe]?.failure.map { "\(probe.rawValue) \($0)" } }
        return Reading(lastSuccess: dates.count == probes.count ? dates.min() : nil,
                       failure: failures.isEmpty ? nil : failures.joined(separator: " · "))
    }
}

extension WorkspaceStore {
    func observedFetch<T: Decodable & Sendable>(_ probe: FeedProbe, _ path: String,
                                     query: [URLQueryItem] = [], timeout: TimeInterval = 8) async -> T? {
        do {
            let response: T = try await MonitorAPI.shared.get(path, query: query, timeout: timeout)
            guard !Task.isCancelled else { return nil }
            feedHealth.record(probe, error: nil)
            return response
        } catch {
            if !Task.isCancelled { feedHealth.record(probe, error: error) }
            return nil
        }
    }
}

struct DataStatusButton: View {
    let store: WorkspaceStore
    let palette: TerminalPalette
    @State private var shown = false

    private var scans: FeedHealth.Reading { store.feedHealth.summary([.screener, .cloud, .trend, .week]) }
    private var alerts: FeedHealth.Reading {
        store.feedHealth.summary(store.usesLocalPriceAlerts ? [.spike] : [.spike, .prices, .rules])
    }
    private var history: FeedHealth.Reading? {
        store.connectionStatus.isLocal ? store.feedHealth.readings[.history] : nil
    }

    private var failed: Bool {
        if case .offline = store.connectionStatus { return true }
        return store.tickerFailure != nil || scans.failure != nil || alerts.failure != nil || history?.failure != nil
            || store.activeTab.repo.lastUpdateError != nil || store.notificationStorageWarning != nil
    }

    var body: some View {
        Button { shown.toggle() } label: {
            Label("数据状态", systemImage: failed ? "exclamationmark.triangle.fill" : "waveform.path.ecg")
                .font(.system(size: 11, weight: .medium)).foregroundStyle(failed ? palette.warn : palette.textSecondary)
                .fixedSize().contentShape(Rectangle())
        }
        .buttonStyle(.plain).help("查看各数据源最近成功时间和错误")
        .popover(isPresented: $shown, arrowEdge: .top) { content }
    }

    var content: some View {
        let tab = store.activeTab
        let replaying = tab.replayPayload != nil || tab.barReplayActive
        return VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("数据状态").font(.headline)
                Spacer()
                Text(store.connectionStatus.label).font(.caption).foregroundStyle(palette.textSecondary)
            }
            Divider()
            row("K 线", replaying ? "回放中" : (tab.repo.wsConnected ? "OKX 实时流" : "OKX 轮询"),
                replaying ? nil : tab.repo.lastSuccessfulUpdateAt, replaying ? tab.replayError : tab.repo.lastUpdateError)
            row("行情列表", store.tickerRoute, store.lastTickerFetchAt == .distantPast ? nil : store.lastTickerFetchAt, store.tickerFailure)
            row("策略扫描", "快照与事件", scans.lastSuccess, scans.failure)
            row("报警", store.usesLocalPriceAlerts ? "全市场 · 单币本机" : "服务端", alerts.lastSuccess, alerts.failure)
            if store.usesLocalPriceAlerts {
                row("本机价格采样", store.tickerRoute, store.lastLocalSampleAt, store.tickerFailure)
            }
            if store.connectionStatus.isLocal {
                let status = store.fullHistoryStatus(for: tab.symbol)
                let label = status?.isSyncing == true ? "同步中" : (status?.isReady == true ? "已离线" : "索引")
                row("历史数据", label, history?.lastSuccess, history?.failure)
            } else {
                HStack { Text("历史数据"); Spacer(); Text("仅本机服务可用").foregroundStyle(palette.textSecondary) }
            }
            if let issue = store.notificationStorageWarning {
                Text(issue).font(.caption).foregroundStyle(palette.warn)
            }
            Divider()
            Text("UTC+8 · 最近成功读取时间，组合项取最早一次。读取成功不代表策略已完成扫描或通知已送达。")
                .font(.caption).foregroundStyle(palette.textSecondary).fixedSize(horizontal: false, vertical: true)
        }.padding(15).frame(width: 354).foregroundStyle(palette.textPrimary)
    }

    private func row(_ title: String, _ detail: String, _ date: Date?, _ error: String?) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                Circle().fill(error != nil ? palette.warn : (date == nil ? palette.textMuted : palette.bull))
                    .frame(width: 6, height: 6)
                Text(title)
                Spacer(minLength: 4)
                Text(detail).foregroundStyle(palette.textSecondary)
                Text(date.map { String(PriceFormatter.shanghaiFull(epochSeconds: $0.timeIntervalSince1970).dropFirst(5)) } ?? "—")
                    .monospacedDigit()
            }.font(.system(size: 12, weight: .medium))
            if let error {
                Text(error).font(.caption).foregroundStyle(palette.warn).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
