import AppKit
import DictationCore

/// Local comparison only. This window has no connection to input or correction.
@MainActor
final class DictationReviewWindow: NSWindowController {
    private let differences: [DictationDifference]
    private let filter = NSPopUpButton()
    private let factsTitle = "关键事实"
    private let scroll = NSTextView.scrollableTextView()

    init(_ differences: [DictationDifference]) {
        self.differences = differences
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 690, height: 510),
                              styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
        window.title = "核对最近听写"
        window.isRestorable = false
        window.minSize = NSSize(width: 500, height: 300)
        window.center()
        super.init(window: window)
        let content = window.contentView!
        let note = NSTextField(wrappingLabelWithString: "两种识别都可能有误，请核对原意。此处不会改动听写结果。")
        note.textColor = .secondaryLabelColor
        filter.addItem(withTitle: "全部（\(differences.count) 段）")
        if differences.contains(where: \.hasFactCue) {
            filter.addItem(withTitle: factsTitle)
            filter.lastItem?.toolTip = "数字、币种、日期或时长、否定表达"
        }
        filter.addItems(withTitles: Set(differences.flatMap(\.topics)).sorted())
        filter.setAccessibilityLabel("按分歧类型筛选")
        filter.target = self
        filter.action = #selector(refresh)
        let row = NSStackView(views: [filter, note])
        row.spacing = 16
        row.alignment = .centerY
        filter.setContentCompressionResistancePriority(.required, for: .horizontal)
        let text = scroll.documentView as! NSTextView
        text.isEditable = false
        text.isSelectable = true
        text.usesFindBar = true
        text.textContainerInset = NSSize(width: 18, height: 14)
        scroll.hasVerticalScroller = true
        for view in [row, scroll] {
            view.translatesAutoresizingMaskIntoConstraints = false
            content.addSubview(view)
        }
        NSLayoutConstraint.activate([
            row.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 18),
            row.topAnchor.constraint(equalTo: content.topAnchor, constant: 14),
            row.trailingAnchor.constraint(lessThanOrEqualTo: content.trailingAnchor, constant: -18),
            scroll.topAnchor.constraint(equalTo: row.bottomAnchor, constant: 14),
            scroll.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            scroll.bottomAnchor.constraint(equalTo: content.bottomAnchor)
        ])
        refresh()
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    @objc private func refresh() {
        let text = scroll.documentView as! NSTextView
        let contents = NSMutableAttributedString()
        func line(_ value: String, label: Bool = false) {
            let style = NSMutableParagraphStyle()
            style.lineSpacing = 4
            style.paragraphSpacing = label ? 6 : 12
            contents.append(NSAttributedString(string: value + "\n", attributes: [
                .font: NSFont.systemFont(ofSize: label ? 13 : 15, weight: label ? .semibold : .regular),
                .foregroundColor: label ? NSColor.secondaryLabelColor : NSColor.labelColor,
                .paragraphStyle: style
            ]))
        }
        let topic = filter.indexOfSelectedItem > 0 ? filter.titleOfSelectedItem : nil
        for item in differences {
            if let topic {
                let matches = topic == factsTitle ? item.hasFactCue : item.topics.contains(topic)
                if !matches { continue }
            }
            let time = item.start.map { String(format: "%02ld:%02ld", Int($0) / 60, Int($0) % 60) }
            let title = [time ?? "第 \(item.id) 段"] + item.topics
            line(title.joined(separator: "    ·    "), label: true)
            line(item.result.isEmpty ? "流式初稿为空，候选未写入正文。请核对原意。" : "听写结果　" + item.result)
            if item.streaming != item.result { line("流式初稿　" + item.streaming) }
            if item.review != item.result { line("复核候选　" + item.review) }
            line("", label: true)
        }
        text.textStorage?.setAttributedString(contents)
        text.scrollToBeginningOfDocument(nil)
    }
}
