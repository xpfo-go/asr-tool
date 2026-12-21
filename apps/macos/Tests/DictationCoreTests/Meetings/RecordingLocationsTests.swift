import DictationCore
import XCTest

final class RecordingLocationsTests: XCTestCase {
    func testLocationExpiresWithLastMatchingDocument() {
        var locations = RecordingLocations()
        let url = URL(fileURLWithPath: "/recording.wav")
        locations.rememberVerified(url, for: "a")
        XCTAssertNil(locations["b"])
        locations.close("a", remaining: ["a", "b"])
        XCTAssertEqual(locations["a"], url)
        locations.close("a", remaining: ["b"])
        XCTAssertNil(locations["a"])
    }

    func testFailureDoesNotClearAnotherChoice() {
        var locations = RecordingLocations()
        let url = URL(fileURLWithPath: "/new.wav")
        locations.rememberVerified(url, for: "a")
        locations.invalidate(URL(fileURLWithPath: "/old.wav"), for: "a")
        XCTAssertEqual(locations["a"], url)
        locations.invalidate(url, for: "a")
        XCTAssertNil(locations["a"])
    }
}
