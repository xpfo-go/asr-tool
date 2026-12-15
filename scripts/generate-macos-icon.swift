import AppKit

guard CommandLine.arguments.count == 2 else {
    fatalError("Usage: generate-macos-icon.swift OUTPUT.iconset")
}
let directory = URL(fileURLWithPath: CommandLine.arguments[1])
try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
let symbol = NSImage(systemSymbolName: "waveform", accessibilityDescription: nil)!
    .withSymbolConfiguration(.init(pointSize: 500, weight: .medium))!
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = size * scale
        let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        let context = NSGraphicsContext(bitmapImageRep: bitmap)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = context
        context.cgContext.scaleBy(x: CGFloat(pixels) / 1024, y: CGFloat(pixels) / 1024)
        NSColor(srgbRed: 0.03, green: 0.70, blue: 0.34, alpha: 1).setFill()
        NSBezierPath(roundedRect: NSRect(x: 72, y: 72, width: 880, height: 880), xRadius: 196, yRadius: 196).fill()
        let mark = NSRect(x: 246, y: 286, width: 532, height: 452)
        context.cgContext.beginTransparencyLayer(auxiliaryInfo: nil)
        symbol.draw(in: mark, from: .zero, operation: .sourceOver, fraction: 1)
        NSColor.white.setFill()
        mark.fill(using: .sourceIn)
        context.cgContext.endTransparencyLayer()
        NSGraphicsContext.restoreGraphicsState()
        let name = "icon_\(size)x\(size)" + (scale == 2 ? "@2x" : "") + ".png"
        try bitmap.representation(using: .png, properties: [:])!.write(to: directory.appendingPathComponent(name))
    }
}
