import AppKit

enum ReleaseCheck {
    struct Release: Decodable {
        let tag_name: String
        let draft: Bool
        let prerelease: Bool
    }

    static func newer(_ release: Release, than current: String) -> Bool {
        guard !release.draft, !release.prerelease, release.tag_name.hasPrefix("v") else { return false }
        let candidate = String(release.tag_name.dropFirst())
        let version = #"^[0-9]+\.[0-9]+\.[0-9]+$"#
        guard [candidate, current].allSatisfy({ $0.range(of: version, options: .regularExpression) != nil })
        else { return false }
        return current.compare(candidate, options: .numeric) == .orderedAscending
    }

    @MainActor private static var checking = false

    @MainActor static func check() {
        guard !checking, let current = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        else { return }
        checking = true
        Task {
            defer { checking = false }
            let alert = NSAlert()
            var download: URL?
            do {
                let url = URL(string: "https://api.github.com/repos/xpfo-go/asr-tool/releases/latest")!
                let (data, response) = try await URLSession.shared.data(for: URLRequest(url: url, timeoutInterval: 15))
                guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
                let release = try JSONDecoder().decode(Release.self, from: data)
                if newer(release, than: current) {
                    alert.messageText = "发现新版本 " + release.tag_name
                    alert.informativeText = "当前版本 " + current + "。下载后退出应用，打开磁盘映像并替换旧版。"
                    alert.addButton(withTitle: "打开下载页")
                    alert.addButton(withTitle: "稍后")
                    download = URL(string: "https://github.com/xpfo-go/asr-tool/releases/tag/" + release.tag_name)
                } else {
                    alert.messageText = "当前版本 " + current + "，没有更新的正式版"
                }
            } catch {
                alert.messageText = "暂时无法检查更新"
                alert.informativeText = error.localizedDescription
            }
            NSApp.activate(ignoringOtherApps: true)
            if alert.runModal() == .alertFirstButtonReturn, let download {
                NSWorkspace.shared.open(download)
            }
        }
    }
}
