// One process per app. Each request is a big-endian JPEG byte count and the
// JPEG payload. Each reply is a single JSON line. No frames are saved to disk.
import Foundation
import CoreGraphics
import ImageIO
import Vision

private enum FrameError: Error { case invalidImage, preparationFailed }

// Read the dimensions before decoding and limit work even for malformed input.
private func prepare(_ jpeg: Data) throws -> CGImage {
    guard let source = CGImageSourceCreateWithData(jpeg as CFData, nil),
          CGImageSourceGetType(source) as String? == "public.jpeg",
          let props = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any],
          let width = props[kCGImagePropertyPixelWidth as String] as? Int,
          let height = props[kCGImagePropertyPixelHeight as String] as? Int,
          (32...4096).contains(width), (12...1200).contains(height),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil)
    else { throw FrameError.invalidImage }

    // Video text can be less than 20 pixels tall. Enlarge small crops before
    // recognition, keeping the original aspect ratio and a little more contrast.
    let scale = max(1, min(2, 1920 / CGFloat(width)))
    let w = Int(CGFloat(width) * scale), h = Int(CGFloat(height) * scale)
    guard let context = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                                  bytesPerRow: w, space: CGColorSpaceCreateDeviceGray(),
                                  bitmapInfo: CGImageAlphaInfo.none.rawValue),
          let data = context.data
    else { throw FrameError.preparationFailed }
    context.interpolationQuality = .high
    context.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
    let pixels = data.assumingMemoryBound(to: UInt8.self)
    for index in 0..<(w * h) { pixels[index] = contrast[Int(pixels[index])] }
    guard let rendered = context.makeImage() else { throw FrameError.preparationFailed }
    return rendered
}

private let contrast = (0..<256).map { UInt8(clamping: ($0 - 16) * 255 / 223) }
private let controls: Set<String> = [
    "更多视频", "更多影片", "下一部", "下一個", "自动播放", "自動播放",
    "全屏", "全螢幕", "设置", "設定", "播放", "暂停", "暫停", "静音", "靜音",
    "订阅", "訂閱", "稍后观看", "稍後觀看", "分享", "字幕", "跳过广告", "略過廣告"
]

private struct Fragment {
    let box: CGRect
    let text: String
    let confidence: Float
}

private func caption(_ observations: [VNRecognizedTextObservation]) -> String {
    let fragments = observations.compactMap { observation -> Fragment? in
        let box = observation.boundingBox
        guard box.height >= 0.06, box.height <= 0.62, box.midY > 0.04,
              let best = observation.topCandidates(1).first, best.confidence >= 0.25
        else { return nil }
        let text = best.string.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !controls.contains(text) else { return nil }
        return Fragment(box: box, text: text, confidence: best.confidence)
    }.sorted { $0.box.midY > $1.box.midY }

    // Vision sometimes splits a sentence at a pause or an English name.
    // Group words on the same baseline before scoring how centered a line is.
    var rows: [[Fragment]] = []
    for item in fragments {
        if let anchor = rows.last?.first,
           abs(item.box.midY - anchor.box.midY) < min(item.box.height, anchor.box.height) * 0.55 {
            rows[rows.count - 1].append(item)
        } else {
            rows.append([item])
        }
    }
    var candidates: [(score: CGFloat, text: String)] = []
    for row in rows {
        let ordered = row.sorted { $0.box.minX < $1.box.minX }
        var groups: [[Fragment]] = []
        for item in ordered {
            if let previous = groups.last?.last, item.box.minX - previous.box.maxX < 0.055 {
                groups[groups.count - 1].append(item)
            } else {
                groups.append([item])
            }
        }
        for group in groups {
            let rect = group.reduce(CGRect.null) { $0.union($1.box) }
            let distance = abs(rect.midX - 0.5)
            guard distance < 0.18 else { continue }
            let line = group.map { $0.text }.joined()
            let han = line.unicodeScalars.filter {
                (0x3400...0x9fff).contains($0.value) || (0x20000...0x323af).contains($0.value)
            }.count
            guard han > 0, han >= 2 || (distance < 0.06 && group[0].confidence > 0.6) else { continue }
            let score = min(rect.height, 0.3) + min(rect.width, 0.5) * 0.35 - distance
            candidates.append((score, line))
        }
    }
    guard let best = candidates.map({ $0.score }).max(), best > 0.05 else { return "" }
    return candidates.filter { $0.score >= best * 0.54 }.prefix(2).map { $0.text }.joined(separator: " ")
}

private let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["zh-Hant", "zh-Hans", "en-US"]
request.usesLanguageCorrection = true
request.minimumTextHeight = 0.055

private let input = FileHandle.standardInput
private let output = FileHandle.standardOutput
while true {
    let size = input.readData(ofLength: 4)
    guard size.count == 4 else { break }
    let count = size.reduce(0) { ($0 << 8) | Int($1) }
    guard count > 0, count <= 2_000_000 else { break }
    let bytes = input.readData(ofLength: count)
    guard bytes.count == count else { break }
    let reply: [String: String] = autoreleasepool {
        do {
            let frame = try prepare(bytes)
            try VNImageRequestHandler(cgImage: frame, options: [:]).perform([request])
            return ["text": caption(request.results ?? [])]
        } catch FrameError.invalidImage {
            return ["invalid": "Please send a JPEG crop of the subtitle area."]
        } catch {
            return ["error": "Apple Vision could not read this frame. " + error.localizedDescription]
        }
    }
    var response = try JSONSerialization.data(withJSONObject: reply)
    response.append(10)
    output.write(response)
}
