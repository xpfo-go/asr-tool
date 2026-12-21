// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "ASRDictation",
    platforms: [.macOS(.v13)],
    products: [.executable(name: "ASRDictation", targets: ["ASRDictation"])],
    dependencies: [.package(url: "https://github.com/dduan/TOMLDecoder.git", exact: "0.4.5")],
    targets: [
        .target(name: "DictationCore"),
        .target(name: "CorrectionAdapters", dependencies: ["DictationCore", "TOMLDecoder"]),
        .executableTarget(name: "ASRDictation", dependencies: ["DictationCore", "CorrectionAdapters"]),
        .testTarget(name: "DictationCoreTests", dependencies: ["DictationCore"]),
        .testTarget(name: "CorrectionAdaptersTests", dependencies: ["CorrectionAdapters", "DictationCore"]),
        .testTarget(name: "ASRDictationTests", dependencies: ["ASRDictation"])
    ]
)
