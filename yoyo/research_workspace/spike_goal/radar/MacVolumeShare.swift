// Closed candles only. Equal shares preserve the existing chart universe order.
struct MacVolumeShare: Decodable {
    let hour, day: [Double]
    let index, seats: Int

    var eligible: Bool {
        guard seats > 0, hour.count == day.count, hour.indices.contains(index) else { return false }
        var better = 0
        for j in hour.indices {
            guard hour[j] >= 0, day[j] > 0, hour[j] <= day[j] else { return false }
            let lhs = hour[j] / day[j], rhs = hour[index] / day[index]
            if lhs > rhs || (lhs == rhs && j < index) { better += 1 }
        }
        return better < seats
    }
}
