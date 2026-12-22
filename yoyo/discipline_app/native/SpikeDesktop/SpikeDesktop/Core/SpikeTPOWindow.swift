import Foundation

/// A request covers whole NY sessions around the viewport, clipped at the last knowable 30m close.
/// The lower bound is an open time and the upper bound is exclusive.
struct SpikeTPOWindow: Equatable {
    let range: Range<Double>
    let clipped: Bool
    static let block = SpikeTPOProfileEngine.sourcePeriodSeconds

    static func make(start: Double, end: Double, cutoff: Double) -> Self? {
        guard start.isFinite, end.isFinite, cutoff.isFinite, start > 0, end > start else { return nil }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: SpikeTPOProfileEngine.newYorkTimeZoneID)!
        let first = calendar.startOfDay(for: Date(timeIntervalSince1970: start))
        guard let prior = calendar.date(byAdding: .day, value: -1, to: first),
              let final = calendar.dateInterval(of: .day, for: Date(timeIntervalSince1970: end - 0.01))
        else { return nil }
        let right = min(final.end.timeIntervalSince1970, floor(cutoff / block) * block)
        guard right > start else { return nil }
        // Keep even a years-wide view within the existing 64-page historical read.
        let oldest = calendar.startOfDay(for: Date(timeIntervalSince1970: right - 365 * 86_400))
        let left = max(oldest, prior).timeIntervalSince1970
        return Self(range: left..<right, clipped: oldest > prior)
    }

    func admitted(_ candles: [Candle]) -> [Candle] {
        candles.filter {
            $0.isValid && $0.confirmed && range.contains($0.time)
                && $0.time + Self.block <= range.upperBound
                && $0.time.truncatingRemainder(dividingBy: Self.block) == 0
        }
    }

    /// The cached input is sorted and unique. A gap never passes as a complete fetch.
    func missingRange(in candles: [Candle]) -> Range<Double>? {
        let local = admitted(candles)
        guard let first = local.first, let last = local.last else { return range }
        if first.time == range.lowerBound && last.time + Self.block == range.upperBound
            && local.count == Int((range.upperBound - range.lowerBound) / Self.block) { return nil }
        let contiguous = last.time - first.time == Double(local.count - 1) * Self.block
        if contiguous && first.time == range.lowerBound { return (last.time + Self.block)..<range.upperBound }
        if contiguous && last.time + Self.block == range.upperBound { return range.lowerBound..<first.time }
        return range
    }
}
