import AppKit
import DictationCore

/// A display-only layout. Citations continue to address the original paragraphs.
@MainActor
struct MeetingReading {
    let contents: NSAttributedString
    private(set) var ranges: [NSRange] = []
    private(set) var intervals: [URL: Range<Double>] = [:]

    init(_ paragraphs: [MeetingParagraph]) {
        let contents = NSMutableAttributedString()
        let style = NSMutableParagraphStyle()
        style.lineSpacing = 5
        let body: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 15), .foregroundColor: NSColor.labelColor, .paragraphStyle: style
        ]
        var start = 0
        while start < paragraphs.count {
            let first = paragraphs[start]
            var end = start + 1
            var count = first.text.count
            while end < paragraphs.count && count < 110 {
                let previous = paragraphs[end - 1], next = paragraphs[end]
                // Never flatten intersecting timelines or make an untimed item playable.
                // Compare in the document's millisecond precision at exact thresholds.
                guard previous.start < previous.end, next.start < next.end,
                      next.start >= previous.end,
                      ((next.start - previous.end) * 1_000).rounded() < 2_000,
                      ((next.end - first.start) * 1_000).rounded() <= 30_000 else { break }
                count += next.text.count
                end += 1
            }

            let time = Int(first.start.rounded(.down))
            let stamp = String(format: "%02d:%02d:%02d", time / 3600, time / 60 % 60, time % 60)
            var label: [NSAttributedString.Key: Any] = [
                .font: NSFont.monospacedDigitSystemFont(ofSize: 13, weight: .medium)
            ]
            if first.end > first.start, let url = URL(string: "asr-reading:\(start)") {
                intervals[url] = first.start..<paragraphs[end - 1].end
                label[.link] = url
                label[.toolTip] = "回听这一组原段落，可能包含多位说话人"
            }
            contents.append(NSAttributedString(string: stamp, attributes: label))
            for index in start..<end {
                // A space keeps adjacent amounts and English words distinct.
                contents.append(NSAttributedString(string: index == start ? "  " : " ", attributes: body))
                let text = paragraphs[index].text
                ranges.append(NSRange(location: contents.length, length: text.utf16.count))
                contents.append(NSAttributedString(string: text, attributes: body))
            }
            contents.append(NSAttributedString(string: "\n\n", attributes: body))
            start = end
        }
        self.contents = contents
    }
}
