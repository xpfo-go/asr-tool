import Foundation

// Use the executable location so an installed app launched from a source
// checkout never picks up its development settings.
enum AppStorage {
    static func developmentBuild(for executable: URL) -> URL? {
        var directory = executable.resolvingSymlinksInPath().deletingLastPathComponent()
        while directory.path != "/" {
            let parent = directory.deletingLastPathComponent()
            if directory.lastPathComponent == "build",
               FileManager.default.fileExists(atPath: parent.appendingPathComponent("tools/dev").path) {
                return directory
            }
            directory = parent
        }
        return nil
    }

    static func automaticExportDirectory(executable: URL, audio: URL) throws -> URL {
        guard let build = developmentBuild(for: executable) else { return audio.deletingLastPathComponent() }
        let folder = build.appendingPathComponent("user-data/transcripts")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        return folder
    }

    static let build = Bundle.main.executableURL.flatMap(developmentBuild)
    static let preferences: AppPreferences = {
        guard let build else { return UserDefaults.standard }
        let name = Bundle.main.bundleIdentifier ?? "ASRDictation"
        return DevelopmentPreferences(file: build.appendingPathComponent("user-data/settings/\(name).plist"))
    }()
}

protocol AppPreferences {
    func register(defaults: [String: Any])
    func object(forKey: String) -> Any?
    func set(_ value: Any?, forKey key: String)
    func string(forKey: String) -> String?
    func bool(forKey: String) -> Bool
}

extension UserDefaults: AppPreferences {}

final class DevelopmentPreferences: AppPreferences {
    private let file: URL
    private var values: [String: Any]
    private var fallback: [String: Any] = [:]

    init(file: URL) {
        self.file = file
        values = (try? Data(contentsOf: file)).flatMap {
            try? PropertyListSerialization.propertyList(from: $0, format: nil) as? [String: Any]
        } ?? [:]
    }

    func register(defaults: [String: Any]) { fallback.merge(defaults) { _, new in new } }
    func object(forKey key: String) -> Any? { values[key] ?? fallback[key] }
    func string(forKey key: String) -> String? { object(forKey: key) as? String }
    func bool(forKey key: String) -> Bool { object(forKey: key) as? Bool ?? false }

    func set(_ value: Any?, forKey key: String) {
        values[key] = value
        do {
            try FileManager.default.createDirectory(at: file.deletingLastPathComponent(),
                withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            let data = try PropertyListSerialization.data(fromPropertyList: values, format: .binary, options: 0)
            try data.write(to: file, options: .atomic)
        } catch {
            NSLog("Cannot save development preferences: %@", error.localizedDescription)
        }
    }
}
