// Draws the Sonic Bin app icon into an .iconset folder (launcher/build.sh turns it into AppIcon.icns).
// Usage: swift launcher/icon.swift <out.iconset>
//
// A dark, warm square (the habitat page's near-black, lit from below like the rumble floor) holding four
// rounded bars in the page's colours for the drone, pad, texture and accents, the same bars that move
// in the menu bar.

import AppKit

let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "AppIcon.iconset"
try? FileManager.default.createDirectory(atPath: out, withIntermediateDirectories: true)

func rgb(_ r: Int, _ g: Int, _ b: Int, _ a: CGFloat = 1) -> NSColor {
    NSColor(srgbRed: CGFloat(r) / 255, green: CGFloat(g) / 255, blue: CGFloat(b) / 255, alpha: a)
}

func draw(_ px: Int) -> Data {
    let s = CGFloat(px) / 1024
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: px, pixelsHigh: px, bitsPerSample: 8,
                               samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                               colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    let ctx = NSGraphicsContext.current!.cgContext
    ctx.scaleBy(x: s, y: s)

    // the tile: Apple's grid, 824 pt inside 1024, corner ~185
    let tile = NSRect(x: 100, y: 100, width: 824, height: 824)
    let shape = NSBezierPath(roundedRect: tile, xRadius: 185, yRadius: 185)
    ctx.saveGState()
    let drop = NSShadow()
    drop.shadowColor = rgb(0, 0, 0, 0.45)
    drop.shadowOffset = NSSize(width: 0, height: -12)
    drop.shadowBlurRadius = 28
    drop.set()
    rgb(10, 10, 10).setFill()
    shape.fill()
    ctx.restoreGState()

    ctx.saveGState()
    shape.addClip()
    NSGradient(colors: [rgb(28, 23, 19), rgb(10, 10, 10), rgb(6, 6, 7)], atLocations: [0, 0.55, 1],
               colorSpace: .sRGB)!.draw(in: tile, angle: 90)
    // the warm floor: a low glow rising from the bottom edge
    NSGradient(colors: [rgb(232, 196, 159, 0.30), rgb(232, 196, 159, 0)])!
        .draw(fromCenter: NSPoint(x: 512, y: 60), radius: 0, toCenter: NSPoint(x: 512, y: 60), radius: 620,
              options: [])

    // the four bars, centred on one line like the menu-bar icon
    let colours = [rgb(232, 196, 159), rgb(201, 184, 230), rgb(174, 207, 184), rgb(169, 200, 230)]
    let heights: [CGFloat] = [300, 470, 360, 200]
    let w: CGFloat = 88, gap: CGFloat = 50
    var x = 512 - (4 * w + 3 * gap) / 2
    let mid: CGFloat = 512
    for (c, h) in zip(colours, heights) {
        let bar = NSRect(x: x, y: mid - h / 2, width: w, height: h)
        let path = NSBezierPath(roundedRect: bar, xRadius: w / 2, yRadius: w / 2)
        ctx.saveGState()
        let glow = NSShadow()
        glow.shadowColor = c.withAlphaComponent(0.55)
        glow.shadowBlurRadius = 60
        glow.shadowOffset = .zero
        glow.set()
        c.setFill()
        path.fill()
        ctx.restoreGState()
        ctx.saveGState()                                   // a soft sheen down each bar
        path.addClip()
        NSGradient(colors: [NSColor.white.withAlphaComponent(0.22), NSColor.white.withAlphaComponent(0)])!
            .draw(in: bar, angle: -90)
        ctx.restoreGState()
        x += w + gap
    }
    ctx.restoreGState()

    // a hairline edge so it holds on dark backgrounds
    rgb(255, 255, 255, 0.10).setStroke()
    let edge = NSBezierPath(roundedRect: tile.insetBy(dx: 1, dy: 1), xRadius: 184, yRadius: 184)
    edge.lineWidth = 2
    edge.stroke()

    NSGraphicsContext.restoreGraphicsState()
    return rep.representation(using: .png, properties: [:])!
}

for (name, px) in [("16x16", 16), ("16x16@2x", 32), ("32x32", 32), ("32x32@2x", 64), ("128x128", 128),
                   ("128x128@2x", 256), ("256x256", 256), ("256x256@2x", 512), ("512x512", 512),
                   ("512x512@2x", 1024)] {
    try! draw(px).write(to: URL(fileURLWithPath: "\(out)/icon_\(name).png"))
}
print("icon: \(out)")
