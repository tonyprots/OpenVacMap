// Run swift native/icon.swift from the project directory.
// Draw in sRGB with the origin at the lower left.
import AppKit
import CoreGraphics

let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
let icons = root.appendingPathComponent("drafts/icon.iconset")
let file = root.appendingPathComponent("native/AppIcon.icns")
let space = CGColorSpace(name: CGColorSpace.sRGB)!
typealias Path = CGPath
typealias Point = CGPoint

func rgb(_ n: Int, _ alpha: CGFloat = 1) -> CGColor {
    let c = [16, 8, 0].map { CGFloat(n >> $0 & 255) / 255 }
    return CGColor(colorSpace: space, components: c + [alpha])!
}

func bitmap(_ width: Int) -> CGContext {
    let ctx = CGContext(data: nil, width: width, height: width, bitsPerComponent: 8,
                        bytesPerRow: 4 * width, space: space,
                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.interpolationQuality = .high
    ctx.setShouldAntialias(true)
    return ctx
}

func circle(_ x: CGFloat, _ y: CGFloat, _ radius: CGFloat) -> Path {
    Path(ellipseIn: CGRect(x: x-radius, y: y-radius, width: 2*radius, height: 2*radius), transform: nil)
}

func pill(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat) -> Path {
    let r = min(w, h) / 2
    return Path(roundedRect: CGRect(x: x-w/2, y: y-h/2, width: w, height: h),
                cornerWidth: r, cornerHeight: r, transform: nil)
}

// Two curves per corner smooth the transition from the straight edge to the arc.
func tile() -> Path {
    let p = CGMutablePath()
    p.move(to: .init(x: 512, y: 100))
    for i in 0..<4 {
        let t = CGAffineTransform(translationX: 512, y: 512).rotated(by: .pi / 2 * CGFloat(i))
        func at(_ u: CGFloat, _ v: CGFloat) -> Point { Point(x: u, y: v).applying(t) }
        p.addLine(to: at(150, -412))
        p.addCurve(to: at(361, -361), control1: at(274, -412), control2: at(322, -400))
        p.addCurve(to: at(412, -150), control1: at(400, -322), control2: at(412, -274))
        p.addLine(to: at(412, 0))
    }
    p.closeSubpath()
    return p
}

func artwork(_ size: Int) -> CGImage {
    // Omit fine seams and enlarge optical details at small sizes.
    let small = size <= 64
    let c = bitmap(max(512, size * 2))
    let scale = CGFloat(c.width) / 1024
    c.scaleBy(x: scale, y: scale)

    func fill(_ p: Path, _ color: CGColor) {
        c.addPath(p)
        c.setFillColor(color)
        c.fillPath()
    }
    func line(_ p: Path, _ color: CGColor, _ width: CGFloat) {
        c.addPath(p)
        c.setStrokeColor(color)
        c.setLineWidth(width)
        c.strokePath()
    }
    func shadow(_ p: Path, _ depth: CGFloat, _ blur: CGFloat, _ color: CGColor) {
        c.saveGState()
        c.setShadow(offset: .init(width: 0, height: -depth * scale), blur: blur * scale, color: color)
        fill(p, color)
        c.restoreGState()
    }
    func wash(_ p: Path, _ inks: [Int], _ start: Point? = nil, _ end: Point? = nil) {
        let box = p.boundingBoxOfPath
        let gradient = CGGradient(colorsSpace: space, colors: inks.map { rgb($0) } as CFArray, locations: nil)!
        c.saveGState()
        c.addPath(p)
        c.clip()
        c.drawLinearGradient(gradient, start: start ?? .init(x: box.midX, y: box.maxY),
                             end: end ?? .init(x: box.midX, y: box.minY),
                             options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        c.restoreGState()
    }

    let base = tile()
    shadow(base, 14, 25, rgb(0x00193f, 0.48))
    wash(base, [0x589eff, 0x1559c8, 0x07399c], .init(x: 340, y: 930), .init(x: 660, y: 100))
    c.saveGState()
    c.addPath(base)
    c.clip()
    line(base, rgb(0xffffff, 0.20), 6)
    c.restoreGState()

    // Lower rim and narrow shadow between the bumper and the top cover.
    let foot = circle(512, 491, 327)
    shadow(foot, 25, 30, rgb(0x00133e, 0.88))
    shadow(foot, 8, 10, rgb(0x001642, 0.92))
    wash(foot, [0x75859f, 0xe9eff5, 0xb7c9dd, 0x7487a4])
    wash(circle(512, 502, 331), [0xd9e1eb, 0x7286a5, 0x435775])
    wash(circle(512, 515, 333), [0xffffff, 0xe4eaf3, 0xbac7d9])
    let lid = circle(512, 524, 326)
    wash(lid, [0xfffffa, 0xf9f8f3, 0xe5e8ed], .init(x: 365, y: 814), .init(x: 646, y: 220))
    if !small {
        line(lid, rgb(0xffffff, 0.85), 3)
        let bumper = CGMutablePath()
        bumper.addArc(center: .init(x: 512, y: 524), radius: 306, startAngle: 0.045,
                      endAngle: .pi - 0.045, clockwise: false)
        line(bumper, rgb(0xa6b1c2, 0.66), 3)
        line(pill(512, 533, 646, 1), rgb(0xffffff), 5)
        fill(pill(512, 537, 648, 4), rgb(0x9caabd))
        wash(pill(512, 270, 120, 14), [0x8e9db1, 0xc3cdd8, 0xffffff])
    }

    // Three buttons on the front of the housing.
    let y: CGFloat = 766
    if size > 32 {
        wash(pill(512, y, 158, 44), [0xc5cdda, 0xffffff])
        wash(pill(512, y, 152, 37), [0xffffff, 0xe8ecf1])
        for x: CGFloat in [463, 561] {
            fill(circle(x, y, 7), rgb(0x687a91))
        }
        fill(pill(512, y, 28, 12), rgb(0x1971ec))
    }

    // LiDAR with a dark optical gap and a light blue bevel.
    let hub: CGFloat = small ? 113 : 107
    func ring(_ y: CGFloat, _ r: CGFloat) -> Path { circle(512, y, r) }
    let socket = ring(580, hub + 19)
    shadow(socket, 14, 22, rgb(0x173250, 0.84))
    wash(socket, [0xe8edf4, 0xffffff, 0xb4bfcd])
    wash(ring(584, hub + 10), [0x344c6b, 0x071832, 0x183a62])
    wash(ring(603, hub + 4), [0xe3f5ff, 0x5ca7ff, 0x09429e])
    let cap = ring(612, hub)
    wash(cap, [0x84d0ff, 0x2685ff, 0x1259ce, 0x103da1],
         .init(x: 477, y: 715), .init(x: 559, y: 506))
    if !small {
        line(cap, rgb(0xeffbff, 0.7), 3)
        line(ring(612, hub - 14), rgb(0x003983, 0.29), 2)
        line(ring(613, hub - 16), rgb(0xcef5ff, 0.52), 2)
    }
    let target = bitmap(size)
    target.draw(c.makeImage()!, in: .init(x: 0, y: 0, width: size, height: size))
    return target.makeImage()!
}

try FileManager.default.createDirectory(at: icons, withIntermediateDirectories: true)
for points in [16, 32, 128, 256, 512] {
    for factor in [1, 2] {
        let suffix = factor == 1 ? "" : "@2x"
        let url = icons.appendingPathComponent("icon_\(points)x\(points)\(suffix).png")
        let bitmap = NSBitmapImageRep(cgImage: artwork(points * factor))
        bitmap.size = NSSize(width: points, height: points)
        try bitmap.representation(using: .png, properties: [:])!.write(to: url)
    }
}
let tool = Process()
tool.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
tool.arguments = ["-c", "icns", "-o", file.path, icons.path]
try tool.run()
tool.waitUntilExit()
guard tool.terminationStatus == 0 else { exit(tool.terminationStatus) }
