import AppKit

// AppKit vector artwork for every standard macOS icon density.
for size in [16,32,128,256,512] {
    for scale in [1,2] {
        let px = size*scale
        let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:px,pixelsHigh:px,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:bitmap)
        let context = NSGraphicsContext.current!.cgContext
        context.scaleBy(x:CGFloat(px)/100,y:CGFloat(px)/100)
        let base = NSBezierPath(roundedRect:NSRect(x:8,y:8,width:84,height:84),xRadius:19,yRadius:19)
        let navy = NSColor(red:0.012,green:0.038,blue:0.095,alpha:1)
        let cobalt = NSColor(red:0.028,green:0.22,blue:0.43,alpha:1)
        NSGradient(colors:[cobalt,navy])!.draw(in:base,relativeCenterPosition:.zero)
        let steel = NSColor(red:0.39,green:0.51,blue:0.68,alpha:1)
        func facet(_ points: [(CGFloat,CGFloat)], _ a: NSColor, _ b: NSColor) {
            let path = NSBezierPath()
            for (i,pt) in points.enumerated() {
                let p = NSPoint(x:pt.0,y:pt.1)
                if i == 0 { path.move(to:p) } else { path.line(to:p) }
            }
            path.close()
            NSGradient(colors:[a,b])!.draw(in:path,angle:74)
        }
        facet([(20,30),(29,73),(36,56),(30,30)],steel,.white)
        facet([(80,30),(71,73),(64,56),(70,30)],steel,.white)
        facet([(29,73),(50,47),(71,73),(50,26)],.white,steel)
        facet([(29,73),(50,47),(50,26)],steel,.white)
        NSGraphicsContext.restoreGraphicsState()
        let suffix = scale == 2 ? "@2x":""
        try bitmap.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:"build/Mitra.iconset/icon_\(size)x\(size)\(suffix).png"))
    }
}
