import Foundation

/// Forward-compatible settings decoding.
///
/// Swift's synthesized `Decodable` throws when a newly added field is missing from an older
/// saved blob, which used to silently reset ALL indicator settings to defaults after every
/// build that added a parameter. This helper overlays the saved JSON onto the JSON of the
/// default value (saved leaves win, missing keys fall back to defaults) and decodes the merge.
/// If one top-level entry still fails (e.g. a renamed enum case), only that entry is reset.
enum SettingsPersistence {
    static func decodeMerged<T: Codable>(_ type: T.Type, from data: Data, defaultValue: T) -> T? {
        let decoder = JSONDecoder()
        if let direct = try? decoder.decode(T.self, from: data) {
            return direct
        }
        guard let savedObj = try? JSONSerialization.jsonObject(with: data),
              let defaultData = try? JSONEncoder().encode(defaultValue),
              let defaultObj = try? JSONSerialization.jsonObject(with: defaultData) else {
            return nil
        }
        guard let savedDict = savedObj as? [String: Any], let defaultDict = defaultObj as? [String: Any] else {
            return nil
        }
        let fullMerge = deepMerge(base: defaultDict, overlay: savedDict)
        if let v = decode(T.self, dict: fullMerge) { return v }

        // Incremental fallback: accept each saved top-level key only if the result still decodes.
        var accepted = defaultDict
        for key in savedDict.keys.sorted() {
            var trial = accepted
            if let base = accepted[key] as? [String: Any], let over = savedDict[key] as? [String: Any] {
                trial[key] = deepMerge(base: base, overlay: over)
            } else {
                trial[key] = savedDict[key]
            }
            if decode(T.self, dict: trial) != nil {
                accepted = trial
            }
        }
        return decode(T.self, dict: accepted)
    }

    static func load<T: Codable>(_ type: T.Type, key: String, defaultValue: T) -> T {
        guard let data = UserDefaults.standard.data(forKey: key) else { return defaultValue }
        return decodeMerged(T.self, from: data, defaultValue: defaultValue) ?? defaultValue
    }

    static func save<T: Encodable>(_ value: T, key: String) {
        if let data = try? JSONEncoder().encode(value) {
            UserDefaults.standard.set(data, forKey: key)
        }
    }

    static func deepMerge(base: [String: Any], overlay: [String: Any]) -> [String: Any] {
        var out = base
        for (k, v) in overlay {
            if let b = base[k] as? [String: Any], let o = v as? [String: Any] {
                out[k] = deepMerge(base: b, overlay: o)
            } else {
                out[k] = v
            }
        }
        return out
    }

    private static func decode<T: Decodable>(_ type: T.Type, dict: [String: Any]) -> T? {
        guard JSONSerialization.isValidJSONObject(dict),
              let data = try? JSONSerialization.data(withJSONObject: dict) else { return nil }
        return try? JSONDecoder().decode(T.self, from: data)
    }
}
