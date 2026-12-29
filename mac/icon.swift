import Foundation
import CoreGraphics
import ImageIO

// Generate every icon size from the same paths at build time.
let directory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let rgb = CGColorSpaceCreateDeviceRGB()
func color(_ red: CGFloat, _ green: CGFloat, _ blue: CGFloat, _ alpha: CGFloat = 1) -> CGColor {
    CGColor(colorSpace: rgb, components: [red/255, green/255, blue/255, alpha])!
}

func draw(side: Int, scale: Int) {
    let pixels = side * scale
    let c = CGContext(data: nil, width: pixels, height: pixels, bitsPerComponent: 8,
                      bytesPerRow: pixels * 4, space: rgb, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let ratio = CGFloat(pixels) / 1024
    c.scaleBy(x: ratio, y: ratio)
    let base = CGPath(roundedRect: CGRect(x: 98, y: 98, width: 828, height: 828),
                      cornerWidth: 186, cornerHeight: 186, transform: nil)
    c.saveGState()
    c.setShadow(offset: CGSize(width: 0, height: -13 * ratio), blur: 26 * ratio, color: color(0, 0, 0, 0.35))
    c.addPath(base)
    c.setFillColor(color(10, 10, 10))
    c.fillPath()
    c.restoreGState()
    c.addPath(base)
    c.clip()
    let fill = CGGradient(colorsSpace: rgb, colors: [color(48, 48, 48), color(8, 8, 8)] as CFArray, locations: [0,1])!
    c.drawLinearGradient(fill, start: CGPoint(x: 512,y: 926), end: CGPoint(x: 512,y: 98), options: [])

    // Pixel art on a square grid. G is green, W is light gray.
    let art = ["...GG.......",
               "...GGGG.....",
               "...GGGGGG...",
               "...GGGGGGGG.",
               "...GGGGGGGG.",
               "...GGGGGG...",
               "...GGGG.....",
               "...GG.......",
               "............",
               "GGGGGGGGGGGG",
               "............",
               "GGGGGGG.WWWW"]
    let cell: CGFloat = 46
    let left = (1024 - cell * 12) / 2, top = (1024 + cell * 12) / 2
    c.setShouldAntialias(false)
    for (row, line) in art.enumerated() {
        for (column, mark) in line.enumerated() where mark != "." {
            c.setFillColor(mark == "G" ? color(118, 185, 0) : color(230, 230, 230))
            c.fill(CGRect(x: left + CGFloat(column) * cell, y: top - CGFloat(row + 1) * cell, width: cell, height: cell))
        }
    }
    c.setShouldAntialias(true)
    let suffix = scale == 2 ? "@2x" : ""
    let destination = directory.appendingPathComponent("icon_\(side)x\(side)\(suffix).png")
    let output = CGImageDestinationCreateWithURL(destination as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(output, c.makeImage()!, nil)
    precondition(CGImageDestinationFinalize(output))
}

for size in [16, 32, 128, 256, 512] {
    draw(side: size, scale: 1)
    draw(side: size, scale: 2)
}
