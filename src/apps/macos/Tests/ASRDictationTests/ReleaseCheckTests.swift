import XCTest
@testable import ASRDictation

final class ReleaseCheckTests: XCTestCase {
    func testOnlyNewerStableVersionsAreOffered() {
        func offered(_ tag: String, draft: Bool = false, preview: Bool = false) -> Bool {
            ReleaseCheck.newer(.init(tag_name: tag, draft: draft, prerelease: preview), than: "3.9.1")
        }
        XCTAssertTrue(offered("v3.10.0"))
        XCTAssertTrue(offered("v3.9.2"))
        XCTAssertFalse(offered("v3.9.1"))
        XCTAssertFalse(offered("v3.8.9"))
        XCTAssertFalse(offered("v4.0.0", draft: true))
        XCTAssertFalse(offered("v4.0.0", preview: true))
        XCTAssertFalse(offered("v4.0.0-rc.1"))
        XCTAssertFalse(offered("v4.0.0/extra"))
    }
}
