import Foundation
import Security

protocol NotificationSecretStore {
    func read() throws -> Data
    func write(_ data: Data) throws
    func remove() throws
}

struct NotificationKeychain: NotificationSecretStore {
    private var key: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: (Bundle.main.bundleIdentifier ?? "com.spike.desktop") + ".notifications",
         kSecAttrAccount as String: "personal-v1"]
    }

    private func checked(_ code: OSStatus) throws {
        guard code == errSecSuccess else { throw NSError(domain: NSOSStatusErrorDomain, code: Int(code)) }
    }

    func read() throws -> Data {
        var query = key
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var item: CFTypeRef?
        try checked(SecItemCopyMatching(query as CFDictionary, &item))
        guard let data = item as? Data else { throw CocoaError(.fileReadCorruptFile) }
        return data
    }

    func write(_ data: Data) throws {
        let attributes = [kSecValueData as String: data]
        let result = SecItemUpdate(key as CFDictionary, attributes as CFDictionary)
        if result == errSecItemNotFound {
            var item = key
            item[kSecValueData as String] = data
            item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
            try checked(SecItemAdd(item as CFDictionary, nil))
        } else {
            try checked(result)
        }
    }

    func remove() throws {
        let result = SecItemDelete(key as CFDictionary)
        if result != errSecItemNotFound { try checked(result) }
    }
}

struct NotificationVault {
    static let key = "spike.desktop.userNotifyProfile.v1"
    var defaults: UserDefaults = .standard
    var secrets: any NotificationSecretStore = NotificationKeychain()

    struct Loaded {
        var profile: UserNotificationProfile
        var warning: String?
    }

    private struct Reference: Codable {
        let keychainVersion: Int
        let localRoute: Bool
    }

    /// Older profiles can predate one of the two channels. Fill missing fields only.
    /// Unknown keys or invalid field types must not trigger a destructive migration.
    private func legacyProfile(_ data: Data) -> UserNotificationProfile? {
        guard let old = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let template = try? JSONEncoder().encode(UserNotificationProfile.default),
              var fields = try? JSONSerialization.jsonObject(with: template) as? [String: Any],
              !old.isEmpty, old.keys.allSatisfy({ fields[$0] != nil }) else { return nil }
        fields.merge(old) { _, saved in saved }
        guard let merged = try? JSONSerialization.data(withJSONObject: fields) else { return nil }
        return try? JSONDecoder().decode(UserNotificationProfile.self, from: merged)
    }

    func load() -> Loaded {
        guard let data = defaults.data(forKey: Self.key) else { return Loaded(profile: .default) }
        if let ref = try? JSONDecoder().decode(Reference.self, from: data) {
            do {
                guard ref.keychainVersion == 1 else { throw CocoaError(.fileReadUnknown) }
                return Loaded(profile: try JSONDecoder().decode(UserNotificationProfile.self, from: secrets.read()))
            } catch {
                // Never silently switch from the user's private alerts to server alerts.
                return Loaded(profile: UserNotificationProfile(lockedRoute: ref.localRoute),
                              warning: "无法读取通知钥匙串，已保留原配置。请解锁后重试。")
            }
        }
        guard let old = legacyProfile(data) else {
            return Loaded(profile: UserNotificationProfile(lockedRoute: true), warning: "旧通知配置无法解析，已保留原始记录。")
        }
        if old.hasSecrets {
            do { try save(old) }
            catch { return Loaded(profile: old, warning: "通知凭据迁移失败，旧配置仍有效。请解锁钥匙串后重试。") }
        }
        return Loaded(profile: old)
    }

    func save(_ profile: UserNotificationProfile) throws {
        guard profile.lockedRoute == nil else { throw CocoaError(.fileReadNoPermission) }
        let encoded = try JSONEncoder().encode(profile)
        if profile.hasSecrets {
            let ref = Reference(keychainVersion: 1, localRoute: profile.hasAnyCustomChannel)
            let metadata = try JSONEncoder().encode(ref)
            try secrets.write(encoded)
            guard try secrets.read() == encoded else { throw CocoaError(.fileWriteUnknown) }
            defaults.set(metadata, forKey: Self.key)
        } else {
            if let data = defaults.data(forKey: Self.key),
               (try? JSONDecoder().decode(Reference.self, from: data)) != nil {
                try secrets.remove()
            }
            defaults.set(encoded, forKey: Self.key)
        }
    }
}
