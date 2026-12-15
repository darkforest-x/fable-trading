import Foundation

/// A versioned, scoped extract. Sources: docs/playbook/data.js (M1–M4),
/// docs/strategies/playbook-m1/README.md, docs/learnings/playbook-delayed-m1-reclaim.md
/// and docs/learnings/playbook-v3-annotation-time-and-entry-eligibility.md.
enum RadarDeepReview {
    static let model = "gpt-6.3-astra"
    static let effort = "ultra"
    static let revision = "2026-12-15"
    static let common = "只用当时已收盘的 K 线。标注锚点不等于首次可见或成交时间，2/2 摆点须等右侧两根收完。触区、结构突破、独立回踩、入场确认分开核对。缺证据就等待，不补单、不猜模型、不为凑单放宽条件。"

    struct Playbook {
        let context: String
        let checks: [String]
    }

    static func rules(for item: RadarObservation) -> Playbook {
        if item.overview {
            return Playbook(context: "单币结构观察。当前没有待复核的 V3 候选，不预设方向。逐周期说明趋势、阻力支撑与失效证据。已触发的历史结构不可当成当前机会。不自行补模型或给出交易指令。",
                checks: ["12H 与 4H 方向、趋势及冲突", "1H 关键边界和价格位置", "15m 是否有扫损、收回或破位", "是否缺少后续独立回踩与确认"])
        }
        switch item.kind {
        case .m1a, .m1b, .m1c, .m1d:
            let setup: String
            switch item.kind {
            case .m1a: setup = "多头中继，核对上升箱体下沿扫低。"
            case .m1b: setup = "空头中继，核对下跌休整、下沿留流动性后扫高。"
            case .m1c: setup = "底部反转，检查未触低点、下杀 FVG 和 1.618 的关系。"
            default: setup = "顶部反转。周一高点外多根 1H 收盘形成整理，再创新高但未到 1.618，单列观察，不计标准 M1-D。不能据此要求所有 M1-D 都到 1.618。"
            }
            return Playbook(context: setup + "先破起扫点时要继续等收回。收回当根不算后续回踩，放量站稳区间外需否决逆势假设。",
                checks: ["干净边界被实际扫破", "实体收回对应区间", "收盘破起扫前小极值 MSB", "扫损腿供需区后续独立回踩与拒绝"])
        case .m2a, .m2d:
            return Playbook(context: "第一脚破线只观察。核对回踩后的蓄势极值，不能把回踩低点的标注当突破。远线追高、长上影假突破砸回线内都要否决。M2-D 为陷阱。",
                checks: ["4H 主趋势线有多次有效触点", "实体破线后没有远离追价", "缩量回踩守线形成蓄势箱体", "放量收破回踩后的蓄势极值"])
        case .m3a, .m3b, .none:
            return Playbook(context: "云带接触只能作为观察。放量贯穿、末端加速或云带走平缠绕均否决。不要把颜色一致当发散，不把内部破位等同供需区回踩。",
                checks: ["4H 与 1H 同向发散且有推动浪", "第 1–2 次有序缩量回踩 1H 云带", "前高低颈线在云带内完成支阻互换", "回调后收破内部摆点并出现独立回踩"])
        case .m4a:
            return Playbook(context: "恐慌第一针不接。须同窗核对大盘两低与标的相对抗跌。单币图缺少基准，第二项标记待核实，不能从标签推断背离。",
                checks: ["急跌止跌后二探形成更高低点", "同窗大盘二探创低而标的抗跌", "实体收破反弹高点形成需求区", "后续独立回踩需求区"])
        case .m4b:
            return Playbook(context: "急跌后比较重回 1H 云带的先后。单币图不能证明全市场排名，第一项标记待核实。站回云带还需回踩和破前高。",
                checks: ["大盘和弱币仍在云下，标的率先修复", "放量破压并实体站上 1H 云带", "缩量回踩云带上沿不破形成需求区", "回踩后收破反弹前高 Micro-MSB"])
        }
    }

    enum State: String, Codable { case met, missing, unknown, veto }
    struct Finding: Codable, Equatable {
        let id: Int
        let state: State
        let fact: String
    }
    struct Answer: Codable, Equatable {
        let frames: [String]
        let checks: [Finding]
        let next: String

        func headline(for row: RadarObservation) -> String {
            if row.overview { return "结构观察 · 无待确认候选" }
            if row.evidence.manualOnly { return "区间外 · 单列观察" }
            if row.kind == .m2d || checks.contains(where: { $0.state == .veto }) { return "存在否决条件" }
            if row.cloudOnly { return "云带观察 · 无入场确认" }
            return row.stage == .msbConfirmed ? "结构已破 · 等待回踩" : "酝酿中 · 等待确认"
        }
    }

    static func validate(_ data: Data, for row: RadarObservation) throws -> Answer {
        let count = rules(for: row).checks.count
        guard row.reviewable || row.overview, let answer = try? JSONDecoder().decode(Answer.self, from: data),
              answer.frames.count == MarketRadar.periods.count, answer.checks.count == count,
              answer.checks.map(\.id).sorted() == Array(1...count) else { throw RadarReview.Failure.invalid }
        let notes = answer.frames + answer.checks.map(\.fact) + [answer.next]
        guard notes.allSatisfy({ !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && $0.count <= 160 })
        else { throw RadarReview.Failure.invalid }
        var checks = answer.checks.sorted { $0.id < $1.id }
        // A single-asset chart cannot establish a cross-market comparison.
        if row.kind == .m4a || row.kind == .m4b {
            let index = row.kind == .m4a ? 1 : 0
            checks[index] = Finding(id: index + 1, state: .unknown, fact: "单币快照缺少同期对照，需另核大盘与相对强弱。")
        }
        return Answer(frames: answer.frames, checks: checks, next: answer.next)
    }

    static func prompt(for row: RadarObservation) -> String {
        let book = rules(for: row)
        let e = row.evidence
        func value(_ x: Int?) -> String { x.map(String.init) ?? "?" }
        func basis(_ x: Double?) -> String {
            guard let x, x > 0, row.lastClose > 0 else { return "?" }
            return value(Int(exactly: ((x / row.lastClose - 1) * 10000).rounded()))
        }
        let direction = row.isLong ? "多" : "空"
        let label = row.cloudOnly ? "仅云带观察，无 V3 模型" : row.kind.rawValue
        let scope = row.cloudOnly ? "1H 云带" : row.period == .h12 ? "12H 月首周，纽约周一尚未定型" : "1H 纽约周一区间"
        let stage = row.stage == .msbConfirmed ? "结构突破后待回踩" : "酝酿中，无入场确认"
        let checklist = book.checks.enumerated().map { "\($0.offset + 1) \($0.element)" }.joined(separator: "\n")
        let clouds = row.clouds.map { $0 == 1 ? "↑" : $0 == -1 ? "↓" : "?" }.joined()
        var extra = ""
        if let r = row.range {
            extra += "区间高低相对 15m 收盘 bp 为 \(basis(r.high)) / \(basis(r.low))。"
        }
        if let a = row.annotation {
            extra += "结构锚点 \(basis(a.originPrice)) bp。"
            if a.fvgLow != nil, a.fvgHigh != nil {
                extra += "FVG 从 \(basis(a.fvgLow)) 到 \(basis(a.fvgHigh)) bp。"
            }
        }
        if e.manualOnly { extra += "连续 \(e.outsideRun) 根 1H 收在周一高点外，强制单列观察。" }
        if row.cloudOnly || row.kind == .m3a || row.kind == .m3b {
            extra += "本地回踩次数 \(value(e.contacts))，回踩量/突破量 \(value(e.returnVolumePct))%，颈线互换标记 \(e.flip)，后续 15m 内部破位标记 \(e.microBreak)。"
        }
        return """
        单币结构复核，\(revision)。只用附图和下列事实，不调用工具。中文短句，不出交易指令、价格、仓位、胜率。看不到图必须返回证据不足。
        \(common)
        \(book.context)
        \(row.overview ? "无待复核 V3 候选，双向检查。" : "候选 \(label) 观察\(direction)，\(scope)，\(stage)。\(extra)")
        图从左至右、从上到下依次 12H/4H/1H/15m，青涨红跌，EMA20/50 云带和成交量。价格用相对 15m 收盘百分比，横轴相对 K 序号，MoH/MoL 为月首周边界，MonH/MonL 为周一边界，橙色圈是结构锚点，橙色虚线 MSB 不代表突破。各窗独立缩放，右端均为扫描时各自最近收盘。云向 \(clouds)，收盘变动 bp \(row.movesBP)。
        相对最新 15m 收盘的偏移 bp，MSB \(basis(row.level))，观察区 \(basis(row.zoneLow)) 到 \(basis(row.zoneHigh))。区间位置 \(value(e.rangePosition))（0 低、1000 高）。扫前 FVG 标记 \(row.hasGap)，4H 趋势线共振标记 \(row.hasTrendline)。? 表示未知。标记不能替代确认。没有基准图，不推断 SMT。
        \(checklist)
        frames 严格按图序给 4 条可见结构，各 30 字内。checks 每项按编号仅一次，met 已满足，missing 条件未到，unknown 证据不足，veto 触犯否决。fact 指明周期及可见依据或缺口，45 字内。next 只写下一步等待什么或为何放弃，60 字内。不能将候选升级为已触发。
        """
    }

    static let schema = """
    {"type":"object","additionalProperties":false,"required":["frames","checks","next"],"properties":{
    "frames":{"type":"array","items":{"type":"string"}},
    "checks":{"type":"array","items":{"type":"object","additionalProperties":false,"required":["id","state","fact"],
    "properties":{"id":{"type":"integer"},"state":{"type":"string","enum":["met","missing","unknown","veto"]},"fact":{"type":"string"}}}},
    "next":{"type":"string"}}}
    """

    static func review(_ item: RadarObservation, png: Data) async throws -> Answer {
        guard item.reviewable || item.overview, !png.isEmpty else { throw RadarReview.Failure.invalid }
        let reply = try await RadarReview.run(input: prompt(for: item), schema: schema, model: model, effort: effort, png: png)
        return try validate(reply, for: item)
    }
}
