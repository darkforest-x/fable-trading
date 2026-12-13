import Foundation

/// Single settled 8H funding-rate entry for Bybit inverse perpetual `BTCUSD`.
struct BybitFundingRecord: Codable, Equatable, Hashable {
    /// Settlement timestamp in UTC epoch seconds (00:00 / 08:00 / 16:00 UTC).
    let time: Double
    /// Funding rate expressed in percentage points (`rawRate * 100`, e.g. `0.0100` means `0.0100%`).
    let ratePct: Double
}

/// Candle-aligned Bybit BTCUSD funding-rate series ready for sub-pane rendering.
struct BybitFundingSnapshot: Equatable {
    /// 1:1 aligned with chart `candles`; `.nan` where no funding settlement existed yet.
    let values: [Double]
    /// True when the rightmost bar uses Bybit's live predicted rate instead of a settled historical value.
    let lastIsPredicted: Bool
    /// Optional status note (e.g. geo-restriction hint when fetch is blocked and cache has no data).
    let statusMessage: String?
    let fingerprint: String

    static let empty = BybitFundingSnapshot(values: [], lastIsPredicted: false, statusMessage: nil, fingerprint: "")
}

enum BybitFundingAligner {
    /// Aligns settled Bybit BTCUSD funding rates onto any symbol's candles (strictly causal).
    ///
    /// - For every closed bar `i`, takes the latest settlement whose `time <= barClose + 1s`.
    /// - In live mode (`cutoffTime == nil`), if the rightmost bar is unconfirmed and `predictedRatePct` is available,
    ///   uses `predictedRatePct` for that forming bar.
    /// - In replay mode (`cutoffTime != nil`), ignores `predictedRatePct` and every record strictly after `cutoffTime`.
    nonisolated static func align(
        candles: [Candle],
        period: CandlePeriod,
        records: [BybitFundingRecord],
        predictedRatePct: Double?,
        cutoffTime: Double?,
        statusMessage: String? = nil
    ) -> BybitFundingSnapshot {
        guard !candles.isEmpty else {
            return BybitFundingSnapshot(values: [], lastIsPredicted: false, statusMessage: statusMessage, fingerprint: "empty|\(statusMessage ?? "")")
        }

        let sorted: [BybitFundingRecord]
        if let cutoff = cutoffTime {
            sorted = records.filter { $0.time <= cutoff + 1.0 }.sorted { $0.time < $1.time }
        } else {
            sorted = records.sorted { $0.time < $1.time }
        }

        let step = period.seconds
        var values = Array(repeating: Double.nan, count: candles.count)
        var lastIsPredicted = false
        var recIdx = 0

        for i in 0..<candles.count {
            let bar = candles[i]
            let isLiveFormingLast = (cutoffTime == nil && i == candles.count - 1 && !bar.confirmed)
            if isLiveFormingLast, let pred = predictedRatePct, pred.isFinite {
                values[i] = pred
                lastIsPredicted = true
                continue
            }

            let rawClose = bar.time + step
            let effectiveClose = cutoffTime.map { min(rawClose, $0) } ?? rawClose

            // Advance pointer while the next record is at or before `effectiveClose`.
            while recIdx + 1 < sorted.count && sorted[recIdx + 1].time <= effectiveClose + 1.0 {
                recIdx += 1
            }
            if recIdx < sorted.count && sorted[recIdx].time <= effectiveClose + 1.0 {
                values[i] = sorted[recIdx].ratePct
            }
        }

        let fp = "\(candles.count)|\(candles.first?.time ?? 0)|\(candles.last?.time ?? 0)|\(period.rawValue)|\(sorted.count)|\(sorted.last?.time ?? 0)|\(predictedRatePct ?? .nan)|\(cutoffTime ?? -1)|\(statusMessage ?? "")"
        return BybitFundingSnapshot(
            values: values,
            lastIsPredicted: lastIsPredicted,
            statusMessage: statusMessage,
            fingerprint: fp
        )
    }
}

/// Shared cache & fetcher for Bybit inverse `BTCUSD` funding rates across all chart tabs.
/// Persists historical settlements to disk so temporary geo/network hiccups still show cached history.
@MainActor @Observable
final class BybitFundingRateStore {
    static let shared = BybitFundingRateStore()

    private(set) var records: [BybitFundingRecord] = []
    private(set) var predictedRatePct: Double? = nil
    private(set) var nextFundingTimeSec: Double? = nil
    private(set) var lastStatusMessage: String? = nil
    private(set) var revision: Int = 0

    @ObservationIgnored private var reachedGenesis = false
    @ObservationIgnored private var lastTickerFetchAt: Date = .distantPast
    @ObservationIgnored private var lastTailFetchAt: Date = .distantPast
    @ObservationIgnored private var activeFetchTask: Task<Void, Never>?
    @ObservationIgnored private var onUpdateHandlers: [UUID: @MainActor () -> Void] = [:]

    private let hosts = ["https://api.bybit.com", "https://api.bytick.com"]
    private let session: URLSession = {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 8
        cfg.timeoutIntervalForResource = 15
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: cfg)
    }()

    private var cacheURL: URL {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("com.spike.desktop/bybit_btcusd_funding.json")
    }

    init() {
        loadDiskCache()
    }

    func registerObserver(id: UUID, handler: @escaping @MainActor () -> Void) {
        onUpdateHandlers[id] = handler
    }

    func unregisterObserver(id: UUID) {
        onUpdateHandlers.removeValue(forKey: id)
    }

    private func notifyObservers() {
        revision += 1
        for handler in onUpdateHandlers.values {
            handler()
        }
    }

    /// Ensures cached history covers `earliestNeededSec` and refreshes live predicted rate (~60s TTL).
    func ensureCoverage(earliestNeededSec: Double, forceLiveRefresh: Bool = false) {
        let now = Date()
        let needTail = records.isEmpty
            || now.timeIntervalSince(lastTailFetchAt) >= 300
            || (now.timeIntervalSince1970 - (records.last?.time ?? 0) >= 8 * 3600 + 120)
        let needOlder = !reachedGenesis && (records.first.map { $0.time > earliestNeededSec + 8 * 3600 } ?? true)
        let needTicker = forceLiveRefresh || predictedRatePct == nil || now.timeIntervalSince(lastTickerFetchAt) >= 60

        guard needTail || needOlder || needTicker else { return }
        if activeFetchTask != nil { return }

        activeFetchTask = Task { @MainActor [weak self] in
            guard let self else { return }
            defer { self.activeFetchTask = nil }

            var changed = false
            var geoBlocked = false
            var anyError: String? = nil

            if needTail {
                switch await self.fetchHistoryPage(endTimeMs: nil, limit: 200) {
                case .success(let page):
                    self.lastTailFetchAt = Date()
                    if self.mergeRecords(page) { changed = true }
                case .geoBlocked:
                    geoBlocked = true
                case .failed(let msg):
                    anyError = msg
                }
            }

            if !geoBlocked && !self.reachedGenesis {
                var pagesFetched = 0
                while pagesFetched < 8 {
                    guard let oldest = self.records.first?.time else { break }
                    if oldest <= earliestNeededSec + 8 * 3600 { break }
                    let endMs = Int64(oldest * 1000.0) - 1
                    switch await self.fetchHistoryPage(endTimeMs: endMs, limit: 200) {
                    case .success(let page):
                        pagesFetched += 1
                        if page.isEmpty {
                            self.reachedGenesis = true
                            break
                        }
                        let prevCount = self.records.count
                        let added = self.mergeRecords(page)
                        if added { changed = true }
                        if self.records.count == prevCount || page.count < 10 {
                            self.reachedGenesis = true
                            break
                        }
                    case .geoBlocked:
                        geoBlocked = true
                        pagesFetched = 8
                    case .failed(let msg):
                        anyError = msg
                        pagesFetched = 8
                    }
                }
            }

            if !geoBlocked && needTicker {
                switch await self.fetchLivePredictedRate() {
                case .success(let (ratePct, nextSec)):
                    self.lastTickerFetchAt = Date()
                    if self.predictedRatePct != ratePct || self.nextFundingTimeSec != nextSec {
                        self.predictedRatePct = ratePct
                        self.nextFundingTimeSec = nextSec
                        changed = true
                    }
                case .geoBlocked:
                    geoBlocked = true
                case .failed(let msg):
                    if anyError == nil { anyError = msg }
                }
            }

            let nextStatus: String?
            if geoBlocked {
                nextStatus = "Bybit 地区受限 · 请切换非受限代理节点"
            } else if let anyError, self.records.isEmpty {
                nextStatus = anyError
            } else {
                nextStatus = nil
            }
            if nextStatus != self.lastStatusMessage {
                self.lastStatusMessage = nextStatus
                changed = true
            }
            if changed {
                self.saveDiskCache()
                self.notifyObservers()
            }
        }
    }

    // MARK: - Network

    private enum FetchOutcome<T> {
        case success(T)
        case geoBlocked
        case failed(String)
    }

    private func fetchHistoryPage(endTimeMs: Int64?, limit: Int) async -> FetchOutcome<[BybitFundingRecord]> {
        var lastOutcome: FetchOutcome<[BybitFundingRecord]> = .failed("无法连接 Bybit")
        for host in hosts {
            var comps = URLComponents(string: "\(host)/v5/market/funding/history")
            var items = [
                URLQueryItem(name: "category", value: "inverse"),
                URLQueryItem(name: "symbol", value: "BTCUSD"),
                URLQueryItem(name: "limit", value: String(min(200, max(1, limit)))),
            ]
            if let endTimeMs {
                items.append(URLQueryItem(name: "endTime", value: String(endTimeMs)))
            }
            comps?.queryItems = items
            guard let url = comps?.url else { continue }

            do {
                let (data, resp) = try await session.data(from: url)
                let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
                if status == 403 {
                    lastOutcome = .geoBlocked
                    continue
                }
                if let text = String(data: data, encoding: .utf8),
                   text.contains("block access from your country") || text.contains("Forbidden for your country") {
                    lastOutcome = .geoBlocked
                    continue
                }
                guard status == 200,
                      let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                      let retCode = root["retCode"] as? Int, retCode == 0,
                      let result = root["result"] as? [String: Any],
                      let list = result["list"] as? [[String: Any]] else {
                    lastOutcome = .failed("Bybit 返回异常 (HTTP \(status))")
                    continue
                }
                var parsed: [BybitFundingRecord] = []
                parsed.reserveCapacity(list.count)
                for row in list {
                    guard let tsStr = row["fundingRateTimestamp"] as? String,
                          let rateStr = row["fundingRate"] as? String,
                          let tsMs = Double(tsStr),
                          let rawRate = Double(rateStr),
                          tsMs.isFinite, rawRate.isFinite else { continue }
                    parsed.append(BybitFundingRecord(time: tsMs / 1000.0, ratePct: rawRate * 100.0))
                }
                return .success(parsed)
            } catch {
                lastOutcome = .failed("Bybit 网络错误")
            }
        }
        return lastOutcome
    }

    private func fetchLivePredictedRate() async -> FetchOutcome<(Double, Double?)> {
        var lastOutcome: FetchOutcome<(Double, Double?)> = .failed("无法连接 Bybit")
        for host in hosts {
            var comps = URLComponents(string: "\(host)/v5/market/tickers")
            comps?.queryItems = [
                URLQueryItem(name: "category", value: "inverse"),
                URLQueryItem(name: "symbol", value: "BTCUSD"),
            ]
            guard let url = comps?.url else { continue }
            do {
                let (data, resp) = try await session.data(from: url)
                let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
                if status == 403 {
                    lastOutcome = .geoBlocked
                    continue
                }
                if let text = String(data: data, encoding: .utf8),
                   text.contains("block access from your country") || text.contains("Forbidden for your country") {
                    lastOutcome = .geoBlocked
                    continue
                }
                guard status == 200,
                      let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                      let retCode = root["retCode"] as? Int, retCode == 0,
                      let result = root["result"] as? [String: Any],
                      let list = result["list"] as? [[String: Any]],
                      let first = list.first,
                      let rateStr = first["fundingRate"] as? String,
                      let rawRate = Double(rateStr), rawRate.isFinite else {
                    lastOutcome = .failed("Bybit Ticker 返回异常")
                    continue
                }
                let nextSec = (first["nextFundingTime"] as? String).flatMap(Double.init).map { $0 / 1000.0 }
                return .success((rawRate * 100.0, nextSec))
            } catch {
                lastOutcome = .failed("Bybit 网络错误")
            }
        }
        return lastOutcome
    }

    // MARK: - Cache

    @discardableResult
    private func mergeRecords(_ incoming: [BybitFundingRecord]) -> Bool {
        guard !incoming.isEmpty else { return false }
        var byTime: [Double: BybitFundingRecord] = [:]
        for r in records { byTime[r.time] = r }
        var changed = false
        for r in incoming {
            if byTime[r.time] != r {
                byTime[r.time] = r
                changed = true
            }
        }
        if changed {
            records = byTime.values.sorted { $0.time < $1.time }
        }
        return changed
    }

    private func loadDiskCache() {
        guard let data = try? Data(contentsOf: cacheURL),
              let decoded = try? JSONDecoder().decode([BybitFundingRecord].self, from: data) else { return }
        records = decoded.sorted { $0.time < $1.time }
    }

    private func saveDiskCache() {
        guard !records.isEmpty else { return }
        try? FileManager.default.createDirectory(at: cacheURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        if let data = try? JSONEncoder().encode(records) {
            try? data.write(to: cacheURL, options: .atomic)
        }
    }
}
