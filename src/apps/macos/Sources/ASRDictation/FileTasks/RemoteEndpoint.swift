import AppKit

struct RemoteEndpoint {
    let address: String
    private let token: String

    init?(address: String, token: String) {
        guard let url = URLComponents(string: address), let host = url.host, !host.isEmpty,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              !address.contains("\\"), !address.contains(" "),
              url.scheme == "https" ||
                (url.scheme == "http" && ["127.0.0.1", "localhost", "[::1]"].contains(host)),
              token.utf8.count >= 32, token.utf8.allSatisfy({ (33...126).contains($0) }) else { return nil }
        self.address = address
        self.token = token
    }

    static func environment(_ base: [String: String], for selected: Self?) -> [String: String] {
        var values = base
        values["ASR_SERVER"] = selected?.address
        values["ASR_TOKEN"] = selected?.token
        values["ASR_HTTP_TOKEN"] = nil
        values["ASR_EXTRA_TOKENS"] = nil
        return values
    }

    @MainActor
    static func confirm(file: URL) -> Self? {
        let alert = NSAlert()
        alert.messageText = "将 \(file.lastPathComponent) 上传到哪台服务器？"
        alert.informativeText = "服务器会收到完整文件，保留时间由管理员设置。转写后，稿件仍保存在本机。"
        let address = NSTextField(string: ProcessInfo.processInfo.environment["ASR_SERVER"] ?? "")
        address.placeholderString = "https://asr.example.com"
        address.setAccessibilityLabel("服务器地址")
        let token = NSSecureTextField()
        token.placeholderString = "访问令牌（仅本次任务和重试使用）"
        token.setAccessibilityLabel("访问令牌")
        let fields = NSStackView(views: [address, token])
        fields.orientation = .vertical
        fields.alignment = .width
        fields.setFrameSize(NSSize(width: 380, height: 60))
        alert.accessoryView = fields
        alert.window.initialFirstResponder = address
        alert.addButton(withTitle: "确认上传")
        alert.addButton(withTitle: "取消")
        while alert.runModal() == .alertFirstButtonReturn {
            if let endpoint = Self(address: address.stringValue, token: token.stringValue) { return endpoint }
            alert.informativeText = "请填写 HTTPS 地址和至少 32 位的访问令牌。本机地址可用 HTTP。"
        }
        return nil
    }
}
