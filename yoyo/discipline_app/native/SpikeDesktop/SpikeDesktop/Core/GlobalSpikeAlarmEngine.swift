import AppKit
import Foundation
import Observation
import UserNotifications

// MARK: - Global Market-Wide Spike Resonance Alarm Models (1:1 Contract with spike_alert.py & spike-alarm.js)

struct GlobalSpikeLiveTouch: Codable, Equatable, Identifiable {
    let symbol: String
    let level: Double
    let touchPrice: Double?
    let price: Double?
    let observedMs: Double?
    let candleMs: Double

    var id: String { "\(symbol)-\(Int64(candleMs))" }

    enum CodingKeys: String, CodingKey {
        case symbol, level, price
        case touchPrice = "touch_price"
        case observedMs = "observed_ms"
        case candleMs = "candle_ms"
    }
}

struct GlobalSpikeRefPrice: Codable, Equatable {
    let at: Double?
    let now: Double?
}

struct GlobalSpikePaperCount: Codable, Equatable, Identifiable {
    let track: String
    let opened: Int

    var id: String { track }
}

struct GlobalSpikeLiveBlock: Codable, Equatable {
    let windowEndMs: Double?
    let touches: [GlobalSpikeLiveTouch]?
    let reference: [String: GlobalSpikeRefPrice]?
    let paper: [GlobalSpikePaperCount]?

    enum CodingKeys: String, CodingKey {
        case touches, reference, paper
        case windowEndMs = "window_end_ms"
    }
}

struct GlobalSpikeAlert: Codable, Equatable, Identifiable {
    let id: Int
    let side: String // "lower" | "upper"
    let firstMs: Double
    let lastMs: Double
    let createdMs: Double
    let n: Int
    let triggerN: Int?
    let symbols: [String]
    let triggerSymbols: [String]?
    let ackMs: Double?
    let isTest: Bool
    let live: GlobalSpikeLiveBlock?

    var isLower: Bool { side == "lower" }
    var effectiveTriggerN: Int { triggerN ?? n }

    enum CodingKeys: String, CodingKey {
        case id, side, n, symbols, live
        case firstMs = "first_ms"
        case lastMs = "last_ms"
        case createdMs = "created_ms"
        case triggerN = "trigger_n"
        case triggerSymbols = "trigger_symbols"
        case ackMs = "ack_ms"
        case test
    }

    init(
        id: Int,
        side: String,
        firstMs: Double,
        lastMs: Double,
        createdMs: Double,
        n: Int,
        triggerN: Int? = nil,
        symbols: [String],
        triggerSymbols: [String]? = nil,
        ackMs: Double? = nil,
        isTest: Bool = false,
        live: GlobalSpikeLiveBlock? = nil
    ) {
        self.id = id
        self.side = side
        self.firstMs = firstMs
        self.lastMs = lastMs
        self.createdMs = createdMs
        self.n = n
        self.triggerN = triggerN
        self.symbols = symbols
        self.triggerSymbols = triggerSymbols
        self.ackMs = ackMs
        self.isTest = isTest
        self.live = live
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try c.decode(Int.self, forKey: .id)
        self.side = try c.decode(String.self, forKey: .side)
        self.firstMs = try c.decode(Double.self, forKey: .firstMs)
        self.lastMs = try c.decode(Double.self, forKey: .lastMs)
        self.createdMs = try c.decodeIfPresent(Double.self, forKey: .createdMs) ?? lastMs
        self.n = try c.decode(Int.self, forKey: .n)
        self.triggerN = try c.decodeIfPresent(Int.self, forKey: .triggerN)
        self.symbols = (try? c.decode([String].self, forKey: .symbols)) ?? []
        self.triggerSymbols = try? c.decodeIfPresent([String].self, forKey: .triggerSymbols)
        self.ackMs = try c.decodeIfPresent(Double.self, forKey: .ackMs)
        if let b = try? c.decode(Bool.self, forKey: .test) {
            self.isTest = b
        } else if let i = try? c.decode(Int.self, forKey: .test) {
            self.isTest = i != 0
        } else {
            self.isTest = false
        }
        self.live = try? c.decodeIfPresent(GlobalSpikeLiveBlock.self, forKey: .live)
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(id, forKey: .id)
        try c.encode(side, forKey: .side)
        try c.encode(firstMs, forKey: .firstMs)
        try c.encode(lastMs, forKey: .lastMs)
        try c.encode(createdMs, forKey: .createdMs)
        try c.encode(n, forKey: .n)
        try c.encodeIfPresent(triggerN, forKey: .triggerN)
        try c.encode(symbols, forKey: .symbols)
        try c.encodeIfPresent(triggerSymbols, forKey: .triggerSymbols)
        try c.encodeIfPresent(ackMs, forKey: .ackMs)
        try c.encode(isTest, forKey: .test)
        try c.encodeIfPresent(live, forKey: .live)
    }
}

struct GlobalSpikeStreamPacket: Codable, Equatable {
    let version: Int
    let nowMs: Double
    let active: [GlobalSpikeAlert]

    enum CodingKeys: String, CodingKey {
        case version, active
        case nowMs = "now_ms"
    }
}

struct GlobalSpikeAckResponse: Codable, Equatable {
    let id: Int
    let ackMs: Double?

    enum CodingKeys: String, CodingKey {
        case id
        case ackMs = "ack_ms"
    }
}

// MARK: - Live Paper Strategy Open Alert (Multi-Track Resonance Aggregated into One Fullscreen Alarm)

struct LivePaperOpenTrackLeg: Equatable, Identifiable {
    let trackName: String
    let positionId: Int
    let entry: Double
    let target: Double?
    let stop: Double?
    let notional: Double?
    let stage: String?
    let pnl: Double?

    var id: String { "\(trackName)#\(positionId)" }

    var shortTrackName: String {
        trackName.replacingOccurrences(of: "live-", with: "")
    }
}

struct LivePaperOpenAlert: Equatable, Identifiable {
    let id: String
    let symbol: String
    let side: Int // +1 long, -1 short
    let entryPrice: Double
    let targetPrice: Double?
    let stopPrice: Double?
    let fillMs: Double
    let createdMs: Double
    let score: Double?
    var tracks: [LivePaperOpenTrackLeg]
    let isTest: Bool

    var isLong: Bool { side >= 0 }
    var shortSymbol: String { PriceFormatter.shortSymbol(symbol) }
    var trackCount: Int { tracks.count }

    var expectedTargetPct: Double? {
        guard let tp = targetPrice, entryPrice > 0 else { return nil }
        return (tp - entryPrice) * Double(side) / entryPrice * 100.0
    }
}

enum GlobalAlarmDisplaySelection: Equatable {
    case resonance(Int)
    case liveOpen(String)
}

struct GlobalSpikeTestResponse: Codable, Equatable {
    let id: Int
    let test: Bool
}

// MARK: - Derived Response-Desk Facts (1:1 parity with spike-alarm.js deskFacts)

struct GlobalSpikeCoinFlowRow: Equatable, Identifiable {
    let symbol: String
    let level: Double?
    let price: Double?
    let observedMs: Double
    let candleMs: Double
    /// Signed excursion depth outside 1.618 in percent (>0 means still outside rail, <0 means reclaimed inside).
    let depthPct: Double?
    let isOutside: Bool?
    let isLater: Bool

    var id: String { symbol }
}

struct GlobalSpikeDeskFacts: Equatable {
    let flow: [GlobalSpikeCoinFlowRow]
    let totalCount: Int
    let laterCount: Int
    let outsideCount: Int
    let medianDepthPct: Double?
    let btcMovePct: Double?
    let ethMovePct: Double?
    let btcNow: Double?
    let ethNow: Double?
    let paperOpenedTotal: Int
    let paperTracks: [GlobalSpikePaperCount]
    let windowEndMs: Double
    let windowTotalMs: Double

    static let activeExpiryMs: Double = 6.0 * 3600.0 * 1000.0

    static func compute(for alert: GlobalSpikeAlert) -> GlobalSpikeDeskFacts {
        let dir: Double = alert.isLower ? 1.0 : -1.0
        let live = alert.live
        let windowEnd = live?.windowEndMs ?? (alert.lastMs + 30.0 * 60_000.0)
        let windowTotal = max(1.0, windowEnd - alert.lastMs)
        let firedSet: Set<String>? = alert.triggerSymbols.map(Set.init)

        var bySym: [String: GlobalSpikeCoinFlowRow] = [:]
        if let touches = live?.touches, !touches.isEmpty {
            for t in touches {
                let obs = t.observedMs ?? t.candleMs
                let curP = t.price ?? t.touchPrice
                let depth: Double? = (curP != nil && t.level > 0)
                    ? dir * (t.level - curP!) / t.level * 100.0
                    : nil
                let isLater: Bool = {
                    if let firedSet {
                        return !firedSet.contains(t.symbol) && t.candleMs >= alert.firstMs
                    }
                    return t.candleMs > alert.lastMs
                }()
                let row = GlobalSpikeCoinFlowRow(
                    symbol: t.symbol,
                    level: t.level > 0 ? t.level : nil,
                    price: curP,
                    observedMs: obs,
                    candleMs: t.candleMs,
                    depthPct: depth,
                    isOutside: depth.map { $0 > 0 },
                    isLater: isLater
                )
                if let prev = bySym[t.symbol] {
                    if row.observedMs > prev.observedMs { bySym[t.symbol] = row }
                } else {
                    bySym[t.symbol] = row
                }
            }
        }
        // Ensure every symbol in alert.symbols is represented (including test alerts with empty live.touches)
        for sym in alert.symbols where bySym[sym] == nil {
            let isLater = firedSet.map { !$0.contains(sym) } ?? false
            bySym[sym] = GlobalSpikeCoinFlowRow(
                symbol: sym,
                level: nil,
                price: nil,
                observedMs: alert.lastMs,
                candleMs: alert.lastMs,
                depthPct: nil,
                isOutside: nil,
                isLater: isLater
            )
        }

        let flow = bySym.values.sorted {
            if $0.observedMs != $1.observedMs { return $0.observedMs > $1.observedMs }
            return $0.symbol < $1.symbol
        }

        let added: Int = {
            if let tn = alert.triggerN { return max(0, alert.n - tn) }
            return flow.filter(\.isLater).count
        }()
        let outsideRows = flow.filter { $0.isOutside == true }
        let outDepths = outsideRows.compactMap(\.depthPct).sorted()
        let medianDepth: Double? = {
            guard !outDepths.isEmpty else { return nil }
            let mid = outDepths.count / 2
            return outDepths.count % 2 == 1 ? outDepths[mid] : (outDepths[mid - 1] + outDepths[mid]) * 0.5
        }()

        func movePct(_ sym: String) -> (Double?, Double?) {
            guard let ref = live?.reference?[sym] else { return (nil, nil) }
            let pct: Double? = {
                guard let a = ref.at, let b = ref.now, a > 0, b > 0 else { return nil }
                return (b / a - 1.0) * 100.0
            }()
            return (pct, ref.now)
        }
        let btc = movePct("BTC-USDT-SWAP")
        let eth = movePct("ETH-USDT-SWAP")
        let paperTracks = live?.paper ?? []
        let paperTotal = paperTracks.reduce(0) { $0 + max(0, $1.opened) }

        return GlobalSpikeDeskFacts(
            flow: flow,
            totalCount: max(alert.n, flow.count),
            laterCount: added,
            outsideCount: outsideRows.count,
            medianDepthPct: medianDepth,
            btcMovePct: btc.0,
            ethMovePct: eth.0,
            btcNow: btc.1,
            ethNow: eth.1,
            paperOpenedTotal: paperTotal,
            paperTracks: paperTracks,
            windowEndMs: windowEnd,
            windowTotalMs: windowTotal
        )
    }

    static func pruneActive(_ alerts: [GlobalSpikeAlert], ackedIds: Set<Int>, nowMs: Double) -> [GlobalSpikeAlert] {
        alerts
            .filter { a in
                a.ackMs == nil
                    && !ackedIds.contains(a.id)
                    && (nowMs - a.createdMs) <= activeExpiryMs
            }
            .sorted {
                if $0.createdMs != $1.createdMs { return $0.createdMs < $1.createdMs }
                return $0.id < $1.id
            }
    }
}

enum GlobalSpikeCoinFilter: String, CaseIterable, Identifiable {
    case all = "全部"
    case newOnly = "仅新增"
    case outsideOnly = "在轨外"
    var id: String { rawValue }
}

enum GlobalSpikeCoinSort: String, CaseIterable, Identifiable {
    case latest = "最新触及"
    case depth = "偏离深度"
    case name = "合约名称"
    var id: String { rawValue }

    var next: GlobalSpikeCoinSort {
        switch self {
        case .latest: return .depth
        case .depth: return .name
        case .name: return .latest
        }
    }
}

enum GlobalSpikeStreamState: Equatable {
    case connecting
    case live
    case reconnecting
    case offline

    var label: String {
        switch self {
        case .connecting: return "推送连接中…"
        case .live: return "推送已连接"
        case .reconnecting: return "推送重连中…"
        case .offline: return "推送已断开"
        }
    }
}

// MARK: - Native In-Memory Gentle Dual-Tone Siren (660Hz -> 880Hz every 2.4s, parity with web AudioContext)

@MainActor
final class GlobalSpikeAlarmSiren {
    private static let wavData: Data = buildDualToneLoopWAV()
    private var sound: NSSound?
    private(set) var isPlaying: Bool = false

    func setPlaying(_ active: Bool) {
        if active {
            guard !isPlaying else { return }
            if sound == nil {
                sound = NSSound(data: Self.wavData)
                sound?.loops = true
                sound?.volume = 0.72
            }
            sound?.stop()
            isPlaying = sound?.play() ?? false
        } else {
            guard isPlaying || sound != nil else { return }
            sound?.stop()
            isPlaying = false
        }
    }

    /// Pure in-memory 44.1kHz 16-bit mono PCM WAV buffer: two gentle 0.35s sine pulses (660Hz + 880Hz) per 2.4s loop.
    static func buildDualToneLoopWAV() -> Data {
        let sampleRate = 44_100
        let duration = 2.4
        let frameCount = Int(Double(sampleRate) * duration)
        let dataBytes = frameCount * 2

        var data = Data(capacity: 44 + dataBytes)
        func appendASCII(_ s: String) { data.append(contentsOf: s.utf8) }
        func appendU32(_ v: UInt32) {
            var le = v.littleEndian
            data.append(Data(bytes: &le, count: 4))
        }
        func appendU16(_ v: UInt16) {
            var le = v.littleEndian
            data.append(Data(bytes: &le, count: 2))
        }

        appendASCII("RIFF")
        appendU32(UInt32(36 + dataBytes))
        appendASCII("WAVE")
        appendASCII("fmt ")
        appendU32(16)
        appendU16(1) // PCM
        appendU16(1) // Mono
        appendU32(UInt32(sampleRate))
        appendU32(UInt32(sampleRate * 2))
        appendU16(2)
        appendU16(16)
        appendASCII("data")
        appendU32(UInt32(dataBytes))

        let twoPi = 2.0 * Double.pi
        for i in 0..<frameCount {
            let t = Double(i) / Double(sampleRate)
            let phase: Double
            let freq: Double
            if t < 0.35 {
                phase = t
                freq = 660.0
            } else if t >= 0.55 && t < 0.90 {
                phase = t - 0.55
                freq = 880.0
            } else {
                phase = -1.0
                freq = 0.0
            }
            var sample: Int16 = 0
            if phase >= 0 {
                let env = min(1.0, min(phase / 0.025, (0.35 - phase) / 0.06))
                let val = 0.24 * env * sin(twoPi * freq * phase)
                sample = Int16(max(-32767.0, min(32767.0, val * 32767.0)))
            }
            var le = sample.littleEndian
            data.append(Data(bytes: &le, count: 2))
        }
        return data
    }
}

// MARK: - Live Global Spike Alarm Controller (SSE Stream + Bidirectional Cross-Device Ack)

@MainActor
@Observable
final class GlobalSpikeAlarmController {
    private static let soundPrefKey = "spike.desktop.globalAlarmSoundEnabled.v1"

    var streamState: GlobalSpikeStreamState = .offline
    var activeAlerts: [GlobalSpikeAlert] = []
    var selectedAlertId: Int? = nil
    var liveOpenAlerts: [LivePaperOpenAlert] = []
    var selectedLiveOpenId: String? = nil
    var activeSelection: GlobalAlarmDisplaySelection? = nil
    var fxSurgeNonce: Int = 0
    var isMinimized: Bool = false
    var soundEnabled: Bool {
        didSet {
            UserDefaults.standard.set(soundEnabled, forKey: Self.soundPrefKey)
            syncSiren()
        }
    }
    var ackPendingIds: Set<Int> = []
    var testPending: Bool = false
    var lastError: String? = nil
    var lastServerNowMs: Double = Date().timeIntervalSince1970 * 1000.0
    var lastReceivedUptime: TimeInterval = ProcessInfo.processInfo.systemUptime

    @ObservationIgnored private var streamTask: Task<Void, Never>?
    @ObservationIgnored private var expiryTask: Task<Void, Never>?
    @ObservationIgnored private var acknowledgedIds: Set<Int> = []
    @ObservationIgnored private var seenAlertIds: Set<Int> = []
    @ObservationIgnored private var hasSeededLivePositions: Bool = false
    @ObservationIgnored private var seenLivePositionKeys: Set<String> = []
    @ObservationIgnored private var dismissedLiveAlertIds: Set<String> = []
    @ObservationIgnored private let siren = GlobalSpikeAlarmSiren()
    @ObservationIgnored private let decoder = JSONDecoder()

    var selectedAlert: GlobalSpikeAlert? {
        if let sid = selectedAlertId, let hit = activeAlerts.first(where: { $0.id == sid }) {
            return hit
        }
        return activeAlerts.first
    }

    var selectedLiveOpenAlert: LivePaperOpenAlert? {
        if let sid = selectedLiveOpenId, let hit = liveOpenAlerts.first(where: { $0.id == sid }) {
            return hit
        }
        return liveOpenAlerts.first
    }

    var effectiveSelection: GlobalAlarmDisplaySelection? {
        if let sel = activeSelection {
            switch sel {
            case .resonance(let id):
                if activeAlerts.contains(where: { $0.id == id }) { return sel }
            case .liveOpen(let id):
                if liveOpenAlerts.contains(where: { $0.id == id }) { return sel }
            }
        }
        if let live = selectedLiveOpenAlert { return .liveOpen(live.id) }
        if let res = selectedAlert { return .resonance(res.id) }
        return nil
    }

    var totalActiveCount: Int {
        activeAlerts.count + liveOpenAlerts.count
    }

    var hasAnyActiveAlert: Bool {
        !activeAlerts.isEmpty || !liveOpenAlerts.isEmpty
    }

    var shouldPresentOverlay: Bool {
        hasAnyActiveAlert && !isMinimized
    }

    var shouldShowMinimizedPill: Bool {
        hasAnyActiveAlert && isMinimized
    }

    var isSirenPlaying: Bool {
        siren.isPlaying
    }

    var estimatedServerNowMs: Double {
        let elapsedMs = max(0, (ProcessInfo.processInfo.systemUptime - lastReceivedUptime) * 1000.0)
        return lastServerNowMs + elapsedMs
    }

    init() {
        if let saved = UserDefaults.standard.object(forKey: Self.soundPrefKey) as? Bool {
            self.soundEnabled = saved
        } else {
            self.soundEnabled = true
        }
    }

    func start() {
        guard streamTask == nil else { return }
        streamState = .connecting
        streamTask = Task { [weak self] in
            await self?.runStreamLoop()
        }
    }

    func stop() {
        streamTask?.cancel()
        streamTask = nil
        expiryTask?.cancel()
        expiryTask = nil
        streamState = .offline
        siren.setPlaying(false)
    }

    func reconnect() {
        stop()
        start()
    }

    func toggleSound() {
        soundEnabled.toggle()
    }

    func minimize() {
        isMinimized = true
    }

    func restore() {
        guard hasAnyActiveAlert else { return }
        isMinimized = false
    }

    func selectAlert(id: Int) {
        guard activeAlerts.contains(where: { $0.id == id }) else { return }
        selectedAlertId = id
        activeSelection = .resonance(id)
    }

    func selectLiveOpen(id: String) {
        guard liveOpenAlerts.contains(where: { $0.id == id }) else { return }
        selectedLiveOpenId = id
        activeSelection = .liveOpen(id)
    }

    func acknowledgeLiveOpen(id: String? = nil) {
        guard let targetId = id ?? selectedLiveOpenAlert?.id else { return }
        dismissedLiveAlertIds.insert(targetId)
        liveOpenAlerts.removeAll { $0.id == targetId }
        if selectedLiveOpenId == targetId {
            selectedLiveOpenId = liveOpenAlerts.first?.id
        }
        if case .liveOpen(let selId) = activeSelection, selId == targetId {
            activeSelection = liveOpenAlerts.first.map { .liveOpen($0.id) }
                ?? activeAlerts.first.map { .resonance($0.id) }
        }
        if !hasAnyActiveAlert {
            isMinimized = false
        }
        syncSiren()
    }

    /// Watches live paper tracks (`live-*`) for newly opened funded positions and merges multi-track entries
    /// on the same `(symbol, minute)` into a single fullscreen LIVE resonance alarm.
    /// First call seeds existing historical positions so startup NEVER spams old trades.
    func ingestPaperTracks(_ tracks: [String: PaperTrackSnapshot], nowMs: Double = Date().timeIntervalSince1970 * 1000.0) {
        let liveTrackEntries = tracks.filter { $0.key.hasPrefix("live-") }
        var allLiveItems: [(track: String, pos: PaperPositionItem, key: String)] = []
        for (trackName, snap) in liveTrackEntries {
            let rows = (snap.open ?? []) + (snap.closed ?? [])
            for pos in rows where pos.isFunded && (pos.entry ?? 0) > 0 && (pos.fillMs ?? 0) > 0 {
                allLiveItems.append((trackName, pos, "\(trackName)#\(pos.id)"))
            }
        }

        if !hasSeededLivePositions {
            hasSeededLivePositions = true
            seenLivePositionKeys.formUnion(allLiveItems.map(\.key))
            return
        }

        let freshnessMs: Double = 20 * 60 * 1000.0
        var newlyArrived: [(track: String, pos: PaperPositionItem)] = []
        for item in allLiveItems {
            if seenLivePositionKeys.insert(item.key).inserted {
                let fillMs = item.pos.fillMs ?? 0
                if nowMs - fillMs <= freshnessMs && fillMs <= nowMs + 120_000.0 {
                    newlyArrived.append((item.track, item.pos))
                }
            }
        }
        guard !newlyArrived.isEmpty else { return }

        var triggeredNewOrUpdated = false
        var latestAlert: LivePaperOpenAlert? = nil

        for (trackName, pos) in newlyArrived {
            let fillMs = pos.fillMs ?? nowMs
            let minuteBucket = Int64(floor(fillMs / 60_000.0))
            let alertId = "live-\(pos.symbol.uppercased())-\(pos.side)-\(minuteBucket)"
            guard !dismissedLiveAlertIds.contains(alertId) else { continue }

            let leg = LivePaperOpenTrackLeg(
                trackName: trackName,
                positionId: pos.id,
                entry: pos.entry ?? 0,
                target: pos.target,
                stop: pos.bePrice ?? pos.backstop,
                notional: pos.notional,
                stage: pos.stage,
                pnl: pos.pnl
            )

            if let idx = liveOpenAlerts.firstIndex(where: { $0.id == alertId }) {
                if !liveOpenAlerts[idx].tracks.contains(where: { $0.id == leg.id }) {
                    liveOpenAlerts[idx].tracks.append(leg)
                    liveOpenAlerts[idx].tracks.sort { $0.trackName < $1.trackName }
                    latestAlert = liveOpenAlerts[idx]
                    triggeredNewOrUpdated = true
                }
            } else {
                let created = LivePaperOpenAlert(
                    id: alertId,
                    symbol: pos.symbol.uppercased(),
                    side: pos.side,
                    entryPrice: pos.entry ?? 0,
                    targetPrice: pos.target,
                    stopPrice: pos.bePrice ?? pos.backstop,
                    fillMs: fillMs,
                    createdMs: nowMs,
                    score: pos.score,
                    tracks: [leg],
                    isTest: false
                )
                liveOpenAlerts.insert(created, at: 0)
                latestAlert = created
                triggeredNewOrUpdated = true
            }
        }

        if triggeredNewOrUpdated, let latest = latestAlert {
            selectedLiveOpenId = latest.id
            activeSelection = .liveOpen(latest.id)
            isMinimized = false
            fxSurgeNonce += 1
            notifySystemForLiveOpen(latest)
            syncSiren()
        }
    }

    /// Local-only preview of the fullscreen LIVE open alarm (NEVER pushes TG/Bark).
    /// Prefers the most recent real `live-*` trade from loaded tracks so the user sees authentic chart & track geometry.
    func triggerTestLiveOpenAlert(from tracks: [String: PaperTrackSnapshot]) {
        let nowMs = Date().timeIntervalSince1970 * 1000.0
        var grouped: [String: (symbol: String, side: Int, fillMs: Double, score: Double?, legs: [LivePaperOpenTrackLeg])] = [:]
        for (name, snap) in tracks where name.hasPrefix("live-") {
            let rows = (snap.open ?? []) + (snap.closed ?? [])
            for pos in rows where pos.isFunded && (pos.entry ?? 0) > 0 && (pos.fillMs ?? 0) > 0 {
                let fillMs = pos.fillMs ?? 0
                let bucket = Int64(floor(fillMs / 60_000.0))
                let key = "\(pos.symbol.uppercased())|\(pos.side)|\(bucket)"
                let leg = LivePaperOpenTrackLeg(
                    trackName: name,
                    positionId: pos.id,
                    entry: pos.entry ?? 0,
                    target: pos.target,
                    stop: pos.bePrice ?? pos.backstop,
                    notional: pos.notional,
                    stage: pos.stage,
                    pnl: pos.pnl
                )
                if var cur = grouped[key] {
                    cur.legs.append(leg)
                    if cur.score == nil { cur.score = pos.score }
                    grouped[key] = cur
                } else {
                    grouped[key] = (pos.symbol.uppercased(), pos.side, fillMs, pos.score, [leg])
                }
            }
        }

        let best = grouped.values.sorted {
            if $0.fillMs != $1.fillMs { return $0.fillMs > $1.fillMs }
            return $0.legs.count > $1.legs.count
        }.first

        let testId = "test-live-\(Int64(nowMs))"
        let alert: LivePaperOpenAlert
        if let b = best {
            let sortedLegs = b.legs.sorted { $0.trackName < $1.trackName }
            let primary = sortedLegs.first!
            alert = LivePaperOpenAlert(
                id: testId,
                symbol: b.symbol,
                side: b.side,
                entryPrice: primary.entry,
                targetPrice: sortedLegs.compactMap(\.target).first,
                stopPrice: primary.stop,
                fillMs: b.fillMs,
                createdMs: nowMs,
                score: b.score,
                tracks: sortedLegs,
                isTest: true
            )
        } else {
            alert = LivePaperOpenAlert(
                id: testId,
                symbol: "ETH-USDT-SWAP",
                side: -1,
                entryPrice: 2345.0,
                targetPrice: 2210.0,
                stopPrice: 2814.0,
                fillMs: nowMs - 180_000,
                createdMs: nowMs,
                score: 0.705,
                tracks: [
                    LivePaperOpenTrackLeg(trackName: "live-allin3", positionId: 1, entry: 2345.0, target: 2210.0, stop: 2814.0, notional: 3000, stage: "open", pnl: nil),
                    LivePaperOpenTrackLeg(trackName: "live-wick6x3", positionId: 2, entry: 2345.0, target: 2240.0, stop: 2814.0, notional: 500, stage: "open", pnl: nil),
                    LivePaperOpenTrackLeg(trackName: "live-wick6x3mid", positionId: 3, entry: 2345.0, target: 2210.0, stop: 2814.0, notional: 500, stage: "open", pnl: nil),
                ],
                isTest: true
            )
        }

        liveOpenAlerts.removeAll { $0.isTest }
        liveOpenAlerts.insert(alert, at: 0)
        selectedLiveOpenId = alert.id
        activeSelection = .liveOpen(alert.id)
        isMinimized = false
        fxSurgeNonce += 1
        syncSiren()
    }

    func applyPacket(_ packet: GlobalSpikeStreamPacket) {
        lastServerNowMs = packet.nowMs
        lastReceivedUptime = ProcessInfo.processInfo.systemUptime
        streamState = .live
        lastError = nil

        let next = GlobalSpikeDeskFacts.pruneActive(packet.active, ackedIds: acknowledgedIds, nowMs: packet.nowMs)
        let incomingIds = Set(next.map(\.id))
        let brandNew = next.filter { !seenAlertIds.contains($0.id) }
        seenAlertIds.formUnion(incomingIds)

        activeAlerts = next
        if let sid = selectedAlertId, !incomingIds.contains(sid) {
            selectedAlertId = next.first?.id
        } else if selectedAlertId == nil {
            selectedAlertId = next.first?.id
        }

        if !brandNew.isEmpty {
            if let newest = brandNew.last {
                selectedAlertId = newest.id
                activeSelection = .resonance(newest.id)
            }
            isMinimized = false
            fxSurgeNonce += 1
            notifySystemIfBackground(alerts: brandNew)
        }
        if !hasAnyActiveAlert {
            isMinimized = false
        }
        syncSiren()
        scheduleExpiryPruning()
    }

    func acknowledge(id: Int? = nil) async {
        guard let targetId = id ?? selectedAlert?.id else { return }
        guard !ackPendingIds.contains(targetId) else { return }
        ackPendingIds.insert(targetId)
        lastError = nil
        defer { ackPendingIds.remove(targetId) }

        do {
            let res: GlobalSpikeAckResponse = try await MonitorAPI.shared.postSpikeAction(
                "/api/spike-alerts/\(targetId)/ack",
                action: "ack-spike-alert"
            )
            guard res.id == targetId else {
                lastError = "确认响应异常，请重试"
                return
            }
            acknowledgedIds.insert(targetId)
            pruneExpiredLocal()
        } catch {
            lastError = "确认未成功，请检查连接后重试"
        }
    }

    func triggerTestAlert() async {
        guard !testPending else { return }
        testPending = true
        lastError = nil
        defer { testPending = false }
        do {
            let _: GlobalSpikeTestResponse = try await MonitorAPI.shared.postSpikeAction(
                "/api/spike-alerts/test",
                action: "test-spike-alert"
            )
        } catch {
            lastError = "测试报警请求失败：\(error.localizedDescription)"
        }
    }

    // MARK: - Private SSE Loop, Expiry & Audio Sync

    private func runStreamLoop() async {
        var backoffSec: Double = 1.5
        while !Task.isCancelled {
            do {
                let (bytes, response) = try await MonitorAPI.shared.openSpikeAlertStream()
                if let http = response as? HTTPURLResponse, http.statusCode != 200 {
                    throw APIError(status: http.statusCode, message: "SSE HTTP \(http.statusCode)")
                }
                backoffSec = 1.5
                var currentEvent = ""
                var dataLines: [String] = []

                for try await rawLine in bytes.lines {
                    if Task.isCancelled { break }
                    let line = rawLine.trimmingCharacters(in: .newlines)
                    if line.isEmpty {
                        if !dataLines.isEmpty {
                            let payload = dataLines.joined(separator: "\n")
                            handleSSEEvent(name: currentEvent, data: payload)
                            dataLines.removeAll(keepingCapacity: true)
                        }
                        currentEvent = ""
                        continue
                    }
                    if line.hasPrefix(":") { continue }
                    if line.hasPrefix("event:") {
                        currentEvent = line.dropFirst(6).trimmingCharacters(in: .whitespaces)
                    } else if line.hasPrefix("data:") {
                        let d = line.dropFirst(5).trimmingCharacters(in: .whitespaces)
                        dataLines.append(d)
                    }
                }
                if !dataLines.isEmpty {
                    handleSSEEvent(name: currentEvent, data: dataLines.joined(separator: "\n"))
                }
            } catch is CancellationError {
                break
            } catch {
                // Fall through to reconnect backoff
            }

            guard !Task.isCancelled else { break }
            streamState = .reconnecting
            try? await Task.sleep(for: .milliseconds(Int(backoffSec * 1000)))
            backoffSec = min(12.0, backoffSec * 1.8)
        }
    }

    private func handleSSEEvent(name: String, data: String) {
        guard name.isEmpty || name == "alerts" else { return }
        guard let raw = data.data(using: .utf8),
              let packet = try? decoder.decode(GlobalSpikeStreamPacket.self, from: raw) else { return }
        applyPacket(packet)
    }

    private func pruneExpiredLocal() {
        let nowMs = estimatedServerNowMs
        activeAlerts = GlobalSpikeDeskFacts.pruneActive(activeAlerts, ackedIds: acknowledgedIds, nowMs: nowMs)
        if let sid = selectedAlertId, !activeAlerts.contains(where: { $0.id == sid }) {
            selectedAlertId = activeAlerts.first?.id
        }
        if !hasAnyActiveAlert {
            isMinimized = false
        }
        syncSiren()
        scheduleExpiryPruning()
    }

    private func scheduleExpiryPruning() {
        expiryTask?.cancel()
        expiryTask = nil
        guard !activeAlerts.isEmpty else { return }
        let nowMs = estimatedServerNowMs
        let minRemainingMs = activeAlerts
            .map { ($0.createdMs + GlobalSpikeDeskFacts.activeExpiryMs) - nowMs }
            .min() ?? 60_000.0
        let waitMs = max(500.0, minRemainingMs + 250.0)
        expiryTask = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(Int64(waitMs)))
            guard !Task.isCancelled else { return }
            self?.pruneExpiredLocal()
        }
    }

    private func syncSiren() {
        let shouldRing = soundEnabled && hasAnyActiveAlert
        siren.setPlaying(shouldRing)
    }

    private func notifySystemForLiveOpen(_ alert: LivePaperOpenAlert) {
        if !NSApp.isActive {
            NSApp.requestUserAttention(.criticalRequest)
            let content = UNMutableNotificationContent()
            let dirTxt = alert.isLong ? "做多" : "做空"
            content.title = "🚨 LIVE 开仓 · \(alert.shortSymbol) \(dirTxt)（\(alert.trackCount) 轨共振）"
            content.body = "参考价 \(PriceFormatter.format(alert.entryPrice)) · 点击立即全屏查看 5m 图"
            content.sound = .default
            let req = UNNotificationRequest(identifier: "spike-\(alert.id)", content: content, trigger: nil)
            UNUserNotificationCenter.current().add(req)
        }
    }

    private func notifySystemIfBackground(alerts: [GlobalSpikeAlert]) {
        guard let latest = alerts.last else { return }
        if !NSApp.isActive {
            NSApp.requestUserAttention(.criticalRequest)
            let content = UNMutableNotificationContent()
            let dirTxt = latest.isLower ? "下轨 1.618 急跌共振" : "上轨 1.618 急涨共振"
            content.title = latest.isTest ? "🧪 [测试] 全市场\(dirTxt)" : "🚨 全市场\(dirTxt) (\(latest.n) 币)"
            content.body = "点击回到 SPIKE 全局报警响应台查看详情并确认"
            content.sound = .default
            let req = UNNotificationRequest(identifier: "spike-global-\(latest.id)", content: content, trigger: nil)
            UNUserNotificationCenter.current().add(req)
        }
    }
}
