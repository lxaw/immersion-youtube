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
    c.setShadow(offset: CGSize(width: 0, height: -13 * ratio), blur: 26 * ratio, color: color(0, 28, 17, 0.28))
    c.addPath(base)
    c.setFillColor(color(19, 69, 55))
    c.fillPath()
    c.restoreGState()
    c.addPath(base)
    c.clip()
    let fill = CGGradient(colorsSpace: rgb, colors: [color(65, 132, 101), color(17, 67, 61)] as CFArray, locations: [0,1])!
    c.drawLinearGradient(fill, start: CGPoint(x: 240,y: 920), end: CGPoint(x: 760,y: 90), options: [.drawsBeforeStartLocation,.drawsAfterEndLocation])

    let bubble = CGMutablePath()
    bubble.addRoundedRect(in: CGRect(x: 202, y: 292, width: 620, height: 480), cornerWidth: 96, cornerHeight: 96)
    bubble.move(to: CGPoint(x: 320,y: 300))
    bubble.addLine(to: CGPoint(x: 320,y: 214))
    bubble.addQuadCurve(to: CGPoint(x: 338,y: 206), control: CGPoint(x: 320,y: 190))
    bubble.addLine(to: CGPoint(x: 469,y: 300))
    bubble.closeSubpath()
    c.addPath(bubble)
    c.setFillColor(color(248, 249, 235))
    c.fillPath()
    c.setFillColor(color(37, 95, 77))
    c.move(to: CGPoint(x: 457,y: 678))
    c.addQuadCurve(to: CGPoint(x: 434,y: 666), control: CGPoint(x: 434,y: 691))
    c.addLine(to: CGPoint(x: 434,y: 485))
    c.addQuadCurve(to: CGPoint(x: 458,y: 471), control: CGPoint(x: 434,y: 458))
    c.addLine(to: CGPoint(x: 622,y: 559))
    c.addQuadCurve(to: CGPoint(x: 622,y: 590), control: CGPoint(x: 648,y: 575))
    c.closePath()
    c.fillPath()
    c.setLineCap(.round)
    c.setLineWidth(41)
    c.setStrokeColor(color(37, 95, 77))
    c.strokeLineSegments(between: [CGPoint(x: 328,y: 395), CGPoint(x: 528,y: 395)])
    c.setStrokeColor(color(208, 119, 74))
    c.strokeLineSegments(between: [CGPoint(x: 606,y: 395), CGPoint(x: 696,y: 395)])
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
