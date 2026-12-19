// Keep a view for each querying family. Never filter by signal direction first.
struct MacCrossFamily {
    struct Message: Decodable {
        let model: String
        let row: MacSameCoin.Update
    }

    private var views = ["M1": MacSameCoin(), "M2": MacSameCoin(), "M4": MacSameCoin()]

    mutating func observe(_ message: Message) -> [String]? {
        let family = String(message.model.prefix(2))
        precondition(views[family] != nil)
        if message.row.kind == 1 {
            return views[family]!.observe(message.row)
        }
        for id in ["M1", "M2", "M4"] where id != family {
            let response = views[id]!.observe(message.row)
            precondition(response == nil)
        }
        return nil
    }
}
