import AppKit
import CoreGraphics
import SwiftUI

extension Notification.Name {
    static let coinIconDidDecode = Notification.Name("spike.desktop.coinIconDidDecode")
}

final class CoinIconAsset: NSObject {
    let image: NSImage
    /// Pre-rendered 40x40px (2x Retina) circular bitmap with dark-glyph light backdrop baked in.
    /// Ready for zero-allocation, zero-clipShape blitting in 120Hz NSTableView & SwiftUI rows.
    let rounded40: NSImage
    /// True when a transparent PNG/WebP icon has a very dark glyph (e.g. NEAR, APT) that disappears on dark chrome.
    let needsLightBackdrop: Bool

    init(image: NSImage, rounded40: NSImage, needsLightBackdrop: Bool) {
        self.image = image
        self.rounded40 = rounded40
        self.needsLightBackdrop = needsLightBackdrop
    }
}

final class CoinIconProvider {
    static let shared = CoinIconProvider()

    private let cache = NSCache<NSString, CoinIconAsset>()
    private let missing = NSCache<NSString, NSNumber>()
    private let fallbackCache = NSCache<NSString, NSImage>()
    private let fileIndex: [String: URL]
    private let decodeQueue = DispatchQueue(label: "com.spike.desktop.coinIconDecode", qos: .utility)
    private let lock = NSLock()
    private var inFlight = Set<String>()
    private var preheatAllStarted = false

    private init() {
        cache.countLimit = 600
        fallbackCache.countLimit = 600
        var idx: [String: URL] = [:]
        if let dir = Bundle.main.url(forResource: "coins", withExtension: nil),
           let urls = try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil, options: [.skipsHiddenFiles]) {
            // Prefer png > webp > jpg if multiple exist
            let priority: [String: Int] = ["png": 0, "webp": 1, "jpg": 2, "jpeg": 3]
            let sorted = urls.sorted {
                (priority[$0.pathExtension.lowercased()] ?? 9) < (priority[$1.pathExtension.lowercased()] ?? 9)
            }
            for u in sorted {
                let stem = u.deletingPathExtension().lastPathComponent.lowercased()
                if idx[stem] == nil {
                    idx[stem] = u
                }
            }
        }
        self.fileIndex = idx
    }

    var bundledIconCount: Int { fileIndex.count }

    /// Synchronous lookup (kept for backward compatibility & non-scrolling detail views).
    func asset(for symbol: String) -> CoinIconAsset? {
        let base = PriceFormatter.shortSymbol(symbol).lowercased()
        guard !base.isEmpty else { return nil }
        let key = base as NSString
        if let cached = cache.object(forKey: key) { return cached }
        if missing.object(forKey: key) != nil { return nil }
        guard let url = fileIndex[base] else {
            missing.setObject(1, forKey: key)
            return nil
        }
        if let built = Self.decodeAndBuildAsset(url: url) {
            cache.setObject(built, forKey: key)
            return built
        }
        missing.setObject(1, forKey: key)
        return nil
    }

    /// Strict non-blocking lookup for 120Hz scrolling lists: NEVER performs disk I/O or pixel decoding on the main thread.
    /// Returns the pre-rendered 40x40px circular icon if already warm in memory, otherwise schedules async decoding
    /// and immediately returns a cached circular letter badge.
    func cachedRoundedIcon(for symbol: String) -> NSImage {
        let base = PriceFormatter.shortSymbol(symbol).lowercased()
        guard !base.isEmpty else { return fallbackBadgeImage(for: symbol) }
        let key = base as NSString
        if let cached = cache.object(forKey: key) {
            return cached.rounded40
        }
        if missing.object(forKey: key) == nil, let url = fileIndex[base] {
            scheduleAsyncDecode(base: base, url: url)
        } else {
            missing.setObject(1, forKey: key)
        }
        return fallbackBadgeImage(for: symbol)
    }

    /// Non-blocking cache probe returning nil until the bundled icon has finished off-thread decoding.
    func cachedAssetIfReady(for symbol: String) -> CoinIconAsset? {
        let base = PriceFormatter.shortSymbol(symbol).lowercased()
        guard !base.isEmpty else { return nil }
        let key = base as NSString
        if let cached = cache.object(forKey: key) { return cached }
        if missing.object(forKey: key) == nil, let url = fileIndex[base] {
            scheduleAsyncDecode(base: base, url: url)
        }
        return nil
    }

    private func scheduleAsyncDecode(base: String, url: URL) {
        lock.lock()
        let inserted = inFlight.insert(base).inserted
        lock.unlock()
        guard inserted else { return }

        decodeQueue.async { [weak self] in
            guard let self else { return }
            let key = base as NSString
            let built = Self.decodeAndBuildAsset(url: url)
            if let built {
                self.cache.setObject(built, forKey: key)
            } else {
                self.missing.setObject(1, forKey: key)
            }
            self.lock.lock()
            self.inFlight.remove(base)
            self.lock.unlock()
            if built != nil {
                DispatchQueue.main.async {
                    NotificationCenter.default.post(name: .coinIconDidDecode, object: base)
                }
            }
        }
    }

    /// Background-decodes prioritized watchlist symbols first, then warms ALL remaining bundled icons
    /// into compact 40x40px circular bitmaps (~2.7 MB total for 433 icons) so scrolling never stalls on disk I/O.
    func preheat(symbols: [String]) {
        var orderedBases: [String] = []
        var seen = Set<String>()
        for sym in symbols {
            let base = PriceFormatter.shortSymbol(sym).lowercased()
            if !base.isEmpty, fileIndex[base] != nil, seen.insert(base).inserted {
                orderedBases.append(base)
            }
        }
        lock.lock()
        let shouldIncludeRest = !preheatAllStarted
        preheatAllStarted = true
        lock.unlock()

        if shouldIncludeRest {
            for base in fileIndex.keys where seen.insert(base).inserted {
                orderedBases.append(base)
            }
        }
        guard !orderedBases.isEmpty else { return }

        decodeQueue.async { [weak self] in
            guard let self else { return }
            var newlyDecoded: [String] = []
            for base in orderedBases {
                let key = base as NSString
                if self.cache.object(forKey: key) != nil || self.missing.object(forKey: key) != nil { continue }
                guard let url = self.fileIndex[base] else {
                    self.missing.setObject(1, forKey: key)
                    continue
                }
                if let built = Self.decodeAndBuildAsset(url: url) {
                    self.cache.setObject(built, forKey: key)
                    newlyDecoded.append(base)
                    // Batch UI refresh notifications every 24 icons to avoid flooding main thread during startup warm-up.
                    if newlyDecoded.count >= 24 {
                        newlyDecoded.removeAll(keepingCapacity: true)
                        DispatchQueue.main.async {
                            NotificationCenter.default.post(name: .coinIconDidDecode, object: nil)
                        }
                    }
                } else {
                    self.missing.setObject(1, forKey: key)
                }
            }
            if !newlyDecoded.isEmpty {
                DispatchQueue.main.async {
                    NotificationCenter.default.post(name: .coinIconDidDecode, object: nil)
                }
            }
        }
    }

    func image(for symbol: String) -> NSImage? {
        asset(for: symbol)?.image
    }

    /// Cached 40x40px circular letter badge for symbols without bundled icons (or while async decoding).
    func fallbackBadgeImage(for symbol: String) -> NSImage {
        let base = PriceFormatter.shortSymbol(symbol).uppercased()
        let label = base.isEmpty ? "?" : String(base.prefix(2))
        let key = label as NSString
        if let cached = fallbackCache.object(forKey: key) {
            return cached
        }
        let palette: [UInt32] = [0x2962FF, 0x0D9488, 0xD97706, 0x7C3AED, 0xDB2777, 0x0284C7]
        let hash = base.unicodeScalars.reduce(0) { ($0 * 31 + Int($1.value)) & 0x7FFF_FFFF }
        let hex = palette[hash % palette.count]
        let tint = NSColor(
            srgbRed: CGFloat((hex >> 16) & 0xFF) / 255.0,
            green: CGFloat((hex >> 8) & 0xFF) / 255.0,
            blue: CGFloat(hex & 0xFF) / 255.0,
            alpha: 1.0
        )

        let ptSize: CGFloat = 20
        let img = NSImage(size: NSSize(width: ptSize, height: ptSize))
        img.lockFocus()
        if let ctx = NSGraphicsContext.current?.cgContext {
            ctx.setAllowsAntialiasing(true)
            ctx.setShouldAntialias(true)
            let rect = CGRect(x: 0, y: 0, width: ptSize, height: ptSize)
            ctx.setFillColor(tint.withAlphaComponent(0.22).cgColor)
            ctx.fillEllipse(in: rect)

            let attrs: [NSAttributedString.Key: Any] = [
                .font: NSFont.systemFont(ofSize: 8.8, weight: .bold),
                .foregroundColor: tint,
            ]
            let str = NSAttributedString(string: label, attributes: attrs)
            let sz = str.size()
            str.draw(at: NSPoint(x: (ptSize - sz.width) * 0.5, y: (ptSize - sz.height) * 0.5))
        }
        img.unlockFocus()
        fallbackCache.setObject(img, forKey: key)
        return img
    }

    private static func decodeAndBuildAsset(url: URL) -> CoinIconAsset? {
        guard let img = NSImage(contentsOf: url) else { return nil }
        let needsLight = detectDarkTransparentGlyph(img)
        let rounded = renderCircularBitmap(img, needsLightBackdrop: needsLight, pixelDim: 40) ?? img
        return CoinIconAsset(image: img, rounded40: rounded, needsLightBackdrop: needsLight)
    }

    /// Pre-renders a crisp 40x40px circular bitmap (20pt @ 2x) off-thread so scrolling rows never resize 300x300 PNGs or clip on GPU.
    private static func renderCircularBitmap(_ image: NSImage, needsLightBackdrop: Bool, pixelDim: Int) -> NSImage? {
        var proposed = CGRect(x: 0, y: 0, width: pixelDim, height: pixelDim)
        guard let cg = image.cgImage(forProposedRect: &proposed, context: nil, hints: nil) else { return nil }
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(
            data: nil,
            width: pixelDim,
            height: pixelDim,
            bitsPerComponent: 8,
            bytesPerRow: pixelDim * 4,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else { return nil }

        let bounds = CGRect(x: 0, y: 0, width: pixelDim, height: pixelDim)
        ctx.interpolationQuality = .high
        ctx.setAllowsAntialiasing(true)
        ctx.setShouldAntialias(true)

        ctx.addEllipse(in: bounds)
        ctx.clip()

        if needsLightBackdrop {
            ctx.setFillColor(red: 243.0 / 255.0, green: 244.0 / 255.0, blue: 246.0 / 255.0, alpha: 1.0)
            ctx.fill(bounds)
            let pad = max(3.0, CGFloat(pixelDim) * 0.12)
            let inner = bounds.insetBy(dx: pad, dy: pad)
            let iw = CGFloat(cg.width), ih = CGFloat(cg.height)
            if iw > 0 && ih > 0 {
                let scale = min(inner.width / iw, inner.height / ih)
                let dw = iw * scale, dh = ih * scale
                let drawRect = CGRect(x: inner.midX - dw * 0.5, y: inner.midY - dh * 0.5, width: dw, height: dh)
                ctx.draw(cg, in: drawRect)
            } else {
                ctx.draw(cg, in: inner)
            }
        } else {
            let iw = CGFloat(cg.width), ih = CGFloat(cg.height)
            if iw > 0 && ih > 0 {
                let scale = max(bounds.width / iw, bounds.height / ih)
                let dw = iw * scale, dh = ih * scale
                let drawRect = CGRect(x: bounds.midX - dw * 0.5, y: bounds.midY - dh * 0.5, width: dw, height: dh)
                ctx.draw(cg, in: drawRect)
            } else {
                ctx.draw(cg, in: bounds)
            }
        }

        guard let outCG = ctx.makeImage() else { return nil }
        return NSImage(cgImage: outCG, size: NSSize(width: CGFloat(pixelDim) / 2.0, height: CGFloat(pixelDim) / 2.0))
    }

    /// Samples a tiny 16x16 RGBA render to detect transparent icons with very dark foreground strokes (such as NEAR).
    private static func detectDarkTransparentGlyph(_ image: NSImage) -> Bool {
        var rect = CGRect(x: 0, y: 0, width: 16, height: 16)
        guard let cg = image.cgImage(forProposedRect: &rect, context: nil, hints: nil) else {
            return false
        }
        let dim = 16
        var pixels = [UInt8](repeating: 0, count: dim * dim * 4)
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(
            data: &pixels,
            width: dim,
            height: dim,
            bitsPerComponent: 8,
            bytesPerRow: dim * 4,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else {
            return false
        }
        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: dim, height: dim))

        var transparentCount = 0
        var opaqueCount = 0
        var lumaSum: Double = 0
        for i in stride(from: 0, to: pixels.count, by: 4) {
            let a = Double(pixels[i + 3]) / 255.0
            if a < 0.15 {
                transparentCount += 1
            } else {
                let r = min(1.0, Double(pixels[i]) / 255.0 / a)
                let g = min(1.0, Double(pixels[i + 1]) / 255.0 / a)
                let b = min(1.0, Double(pixels[i + 2]) / 255.0 / a)
                lumaSum += 0.2126 * r + 0.7152 * g + 0.0722 * b
                opaqueCount += 1
            }
        }
        guard opaqueCount > 0 else { return false }
        let avgLuma = lumaSum / Double(opaqueCount)
        let transparentRatio = Double(transparentCount) / Double(dim * dim)
        return (transparentRatio > 0.08 && avgLuma < 0.34) || avgLuma < 0.14
    }
}

struct CoinAvatarView: View {
    let symbol: String
    var size: CGFloat = 18

    var body: some View {
        let icon = CoinIconProvider.shared.cachedRoundedIcon(for: symbol)
        Image(nsImage: icon)
            .resizable()
            .interpolation(.high)
            .frame(width: size, height: size)
    }
}
