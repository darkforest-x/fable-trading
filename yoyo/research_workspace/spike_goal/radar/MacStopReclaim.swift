// One instance per published V4.2 quote. Feed closed five-minute bars
// strictly after publication. The caller identifies the current parent.
struct MacStopReclaim {
    private let side: Double
    private let stop: Double
    private var last: Int
    private var breached = false

    init(quote: Int, side: Int, stop: Double) {
        precondition(abs(side) == 1 && stop > 0 && stop.isFinite)
        self.side = Double(side)
        self.stop = stop
        self.last = quote
    }

    mutating func observe(time: Int, close: Double) -> Bool {
        precondition(time == last + 300_000 && close.isFinite && close > 0)
        last = time
        let signed = side * (close - stop)
        let reclaimed = breached && signed > 0
        if signed < 0 { breached = true }
        return reclaimed
    }
}
