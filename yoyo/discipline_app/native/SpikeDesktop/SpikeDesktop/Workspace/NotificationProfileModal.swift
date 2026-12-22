import Foundation
import SwiftUI

/// Zero-friction personal profile & optional custom Bark / Telegram notification channels.
/// All custom channels default to OFF so the owner's existing local/server setup stays 100% untouched.
struct UserNotificationProfile: Codable, Equatable {
    var displayName: String = ""
    var customBarkEnabled: Bool = false
    var barkURL: String = ""
    var customTelegramEnabled: Bool = false
    var telegramBotToken: String = ""
    var telegramChatId: String = ""

    static let `default` = UserNotificationProfile()
    var lockedRoute: Bool?

    var hasSecrets: Bool {
        !barkURL.isEmpty || !telegramBotToken.isEmpty || !telegramChatId.isEmpty
    }

    var hasAnyCustomChannel: Bool {
        if let lockedRoute { return lockedRoute }
        return (customBarkEnabled && !barkURL.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty) ||
        (customTelegramEnabled && !telegramBotToken.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !telegramChatId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
    }
}

/// Optional custom user-created watchlist (persisted locally alongside built-in Watchlist & signals).
struct CustomWatchlist: Codable, Equatable, Identifiable {
    let id: String
    var name: String
    var symbols: [String]
    var starred: Bool = true
}

struct NotificationProfileModal: View {
    var store: WorkspaceStore
    let palette: TerminalPalette

    @State private var draft: UserNotificationProfile = .default
    @State private var testStatus: String?
    @State private var testing = false

    var body: some View {
        ZStack {
            Color.black.opacity(palette.darkChrome ? 0.36 : 0.16)
                .ignoresSafeArea()
                .onTapGesture { saveAndClose() }

            VStack(alignment: .leading, spacing: 14) {
                HStack {
                    HStack(spacing: 7) {
                        Image(systemName: "bell.badge")
                            .font(.system(size: 13, weight: .semibold))
                            .foregroundStyle(palette.warn)
                        Text("个人身份与自定义通知")
                            .font(.system(size: 14, weight: .semibold))
                            .foregroundStyle(palette.textPrimary)
                    }
                    Spacer()
                    Button { closeWithoutSave() } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundStyle(palette.textSecondary)
                            .frame(width: 24, height: 24)
                    }
                    .buttonStyle(.plain)
                }

                VStack(alignment: .leading, spacing: 5) {
                    Text("我的称呼（可选，用于标注通知前缀）")
                        .font(.system(size: 11, weight: .medium))
                        .foregroundStyle(palette.textSecondary)
                    TextField("默认（本机主账号）", text: $draft.displayName)
                        .textFieldStyle(.plain)
                        .font(.system(size: 12.5))
                        .foregroundStyle(palette.textPrimary)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 7)
                        .background(palette.rowHoverBg)
                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                }

                Rectangle().fill(palette.hairline).frame(height: 1)

                // Bark custom config
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("自定义 Bark 推送")
                            .font(.system(size: 12.5, weight: .semibold))
                            .foregroundStyle(palette.textPrimary)
                        Spacer()
                        Toggle("", isOn: $draft.customBarkEnabled)
                            .labelsHidden()
                            .toggleStyle(.switch)
                            .controlSize(.small)
                    }
                    if draft.customBarkEnabled {
                        SecureField("例如：https://api.day.app/你的Key/", text: $draft.barkURL)
                            .textFieldStyle(.plain)
                            .font(.system(size: 12, design: .monospaced))
                            .foregroundStyle(palette.textPrimary)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 7)
                            .background(palette.rowHoverBg)
                            .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
                            .clipShape(RoundedRectangle(cornerRadius: 6))
                    }
                }

                // Telegram custom config
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("自定义 Telegram 推送")
                            .font(.system(size: 12.5, weight: .semibold))
                            .foregroundStyle(palette.textPrimary)
                        Spacer()
                        Toggle("", isOn: $draft.customTelegramEnabled)
                            .labelsHidden()
                            .toggleStyle(.switch)
                            .controlSize(.small)
                    }
                    if draft.customTelegramEnabled {
                        SecureField("Bot Token（例如 123456:ABC-DEF...）", text: $draft.telegramBotToken)
                            .textFieldStyle(.plain)
                            .font(.system(size: 12, design: .monospaced))
                            .foregroundStyle(palette.textPrimary)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 7)
                            .background(palette.rowHoverBg)
                            .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
                            .clipShape(RoundedRectangle(cornerRadius: 6))

                        SecureField("Chat ID（例如 987654321）", text: $draft.telegramChatId)
                            .textFieldStyle(.plain)
                            .font(.system(size: 12, design: .monospaced))
                            .foregroundStyle(palette.textPrimary)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 7)
                            .background(palette.rowHoverBg)
                            .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
                            .clipShape(RoundedRectangle(cornerRadius: 6))
                    }
                }

                if let issue = store.notificationStorageWarning {
                    Text(issue).font(.caption).foregroundStyle(palette.warn)
                    Button("重新读取通知配置") {
                        let result = NotificationVault().load()
                        store.notificationProfile = result.profile
                        store.notificationStorageWarning = result.warning
                        draft = result.profile
                    }
                }
                if let testStatus {
                    Text(testStatus)
                        .font(.system(size: 11))
                        .foregroundStyle(testStatus.contains("成功") ? palette.bull : palette.warn)
                }

                HStack(spacing: 8) {
                    Button {
                        sendTest()
                    } label: {
                        HStack(spacing: 4) {
                            if testing { ProgressView().controlSize(.mini) }
                            Text("发送测试推送")
                                .font(.system(size: 11.5, weight: .medium))
                        }
                        .foregroundStyle(palette.textPrimary)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)
                        .background(palette.rowHoverBg)
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                    }
                    .buttonStyle(.plain)
                    .disabled(testing || !draft.hasAnyCustomChannel || draft.lockedRoute != nil)

                    Spacer()

                    Button("取消") { closeWithoutSave() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12))
                        .foregroundStyle(palette.textSecondary)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)

                    Button("保存") { saveAndClose() }
                        .disabled(draft.lockedRoute != nil)
                        .buttonStyle(.plain)
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(palette.solidActiveFg)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 6)
                        .background(palette.solidActiveBg)
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                }
            }
            .padding(18)
            .frame(width: 420)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: AppRadius.panel, isModal: true)
            .shadow(color: Color.black.opacity(palette.darkChrome ? 0.48 : 0.2), radius: 26, y: 12)
        }
        .onAppear {
            draft = store.notificationProfile
        }
        .onExitCommand { closeWithoutSave() }
    }

    private func sendTest() {
        testing = true
        testStatus = nil
        let snapshot = draft
        Task {
            let summary = await store.dispatchCustomNotification(
                profile: snapshot,
                title: "SPIKE 测试通知",
                body: "自定义通知通道连通正常 (\(PriceFormatter.shanghaiClockNow()))"
            )
            await MainActor.run {
                testing = false
                testStatus = summary
            }
        }
    }

    private func saveAndClose() {
        guard draft.lockedRoute == nil else { return }
        do {
            try NotificationVault().save(draft)
            store.notificationProfile = draft
            store.notificationStorageWarning = nil
            store.showNotificationSettings = false
        } catch {
            testStatus = "保存失败，请检查钥匙串权限。"
        }
    }

    private func closeWithoutSave() {
        store.showNotificationSettings = false
    }
}

/// Compact modal for creating or renaming a user-defined watchlist.
struct CustomListNameModal: View {
    var store: WorkspaceStore
    let renamingListId: String?
    let palette: TerminalPalette

    @State private var name: String = ""
    @FocusState private var focused: Bool

    var body: some View {
        ZStack {
            Color.black.opacity(palette.darkChrome ? 0.36 : 0.16)
                .ignoresSafeArea()
                .onTapGesture { dismiss() }

            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text(renamingListId == nil ? "创建新列表" : "重命名列表")
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundStyle(palette.textPrimary)
                    Spacer()
                    Button { dismiss() } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundStyle(palette.textSecondary)
                    }
                    .buttonStyle(.plain)
                }

                TextField("输入列表名称，例如：核心观察 / 美股 / todo", text: $name)
                    .textFieldStyle(.plain)
                    .font(.system(size: 13))
                    .foregroundStyle(palette.textPrimary)
                    .focused($focused)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 8)
                    .background(palette.rowHoverBg)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(palette.hairline, lineWidth: 1))
                    .clipShape(RoundedRectangle(cornerRadius: 6))
                    .onSubmit { commit() }

                HStack {
                    Spacer()
                    Button("取消") { dismiss() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12))
                        .foregroundStyle(palette.textSecondary)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                    Button(renamingListId == nil ? "创建" : "保存") { commit() }
                        .buttonStyle(.plain)
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(palette.solidActiveFg)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 5)
                        .background(palette.solidActiveBg)
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                }
            }
            .padding(16)
            .frame(width: 320)
            .glassPanel(mode: store.glassMode, palette: palette, cornerRadius: 10, isModal: true)
            .shadow(color: Color.black.opacity(0.42), radius: 22, y: 10)
        }
        .onAppear {
            if let id = renamingListId,
               let existing = store.customWatchlists.first(where: { $0.id == id }) {
                name = existing.name
            }
            focused = true
        }
        .onExitCommand { dismiss() }
    }

    private func commit() {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { dismiss(); return }
        if let id = renamingListId {
            store.renameCustomWatchlist(id: id, name: trimmed)
        } else {
            store.createCustomWatchlist(name: trimmed)
        }
        dismiss()
    }

    private func dismiss() {
        store.showCreateListModal = false
        store.renamingCustomListId = nil
    }
}
