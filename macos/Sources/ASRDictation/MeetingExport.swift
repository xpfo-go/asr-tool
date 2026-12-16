import Darwin
import Foundation

enum MeetingExport {
    static func save(_ text: String, beside audio: URL) throws -> URL {
        try save(Data(text.utf8), fileExtension: "txt", beside: audio)
    }

    static func saveArchive(_ data: Data, beside audio: URL) throws -> URL {
        try save(data, fileExtension: "json", beside: audio)
    }

    private static func save(_ data: Data, fileExtension: String, beside audio: URL) throws -> URL {
        let folder = audio.deletingLastPathComponent()
        let base = audio.deletingPathExtension().lastPathComponent + ".asr"
        let staging = folder.appendingPathComponent(".asr-export-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: staging, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: staging) }
        let staged = staging.appendingPathComponent("transcript")
        try data.write(to: staged)

        var number = 1
        while true {
            let suffix = number == 1 ? "" : "-\(number)"
            let output = folder.appendingPathComponent(base + suffix + "." + fileExtension)
            // Publish the complete file only if the name is still free.
            if renamex_np(staged.path, output.path, UInt32(RENAME_EXCL)) == 0 { return output }
            let failure = errno
            guard failure == EEXIST else {
                throw NSError(domain: NSPOSIXErrorDomain, code: Int(failure),
                              userInfo: [NSFilePathErrorKey: output.path])
            }
            number += 1
        }
    }
}
