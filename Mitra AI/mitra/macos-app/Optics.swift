import SwiftUI

struct CutMark: View {
    var body: some View {
        Canvas { context, size in
            let w = size.width, h = size.height
            func cut(_ vertices: [(CGFloat,CGFloat)], _ top: Color, _ bottom: Color) {
                var shape = Path()
                shape.addLines(vertices.map { CGPoint(x:$0.0*w, y:$0.1*h) })
                shape.closeSubpath()
                context.fill(shape, with:.linearGradient(Gradient(colors:[top,bottom]), startPoint:.zero, endPoint:CGPoint(x:w*0.35,y:h)))
            }
            let silver = Color.white, cyan = Color(red:0.39,green:0.51,blue:0.68)
            cut([(0,0.83),(0.14,0.13),(0.26,0.41),(0.15,0.84)],silver,cyan)
            cut([(1,0.83),(0.86,0.13),(0.74,0.41),(0.85,0.84)],silver,cyan)
            cut([(0.14,0.13),(0.5,0.56),(0.86,0.13),(0.5,0.91)],Color(red:0.48,green:0.56,blue:0.68),silver)
            cut([(0.14,0.13),(0.5,0.56),(0.5,0.91)],silver,cyan)
        }.frame(width:35,height:35)
    }
}

struct OpticPane: ViewModifier {
    var radius: CGFloat
    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: radius,style:.continuous)
        content.background(
            shape.fill(LinearGradient(colors: [MitraColors.tertiarySurface.opacity(0.87),MitraColors.secondarySurface.opacity(0.81),MitraColors.secondarySurface.opacity(0.70)],startPoint:.topLeading,endPoint:.bottomTrailing))
                .background(.ultraThinMaterial,in:shape))
        .overlay(shape.strokeBorder(LinearGradient(colors: [.white.opacity(0.24),.white.opacity(0.05),.white.opacity(0.14)],startPoint:.topLeading,endPoint:.bottomTrailing),lineWidth:0.85))
        .shadow(color:.black.opacity(0.24),radius:16,y:7)
    }
}

extension View {
    func opticPane(_ radius: CGFloat = 20) -> some View { modifier(OpticPane(radius:radius)) }
    func eyebrow() -> some View {
        font(.system(size:11.5,weight:.semibold)).tracking(1.6).foregroundStyle(MitraColors.secondaryText)
    }
}

struct InstrumentButton: View {
    var symbol: String
    var label: String
    var selected = false
    var size: CGFloat = 36
    var action: () -> Void
    @LocalState private var over = false
    var body: some View {
        Button(action:action) {
            Image(systemName:symbol).font(.system(size:size*0.45,weight:.medium))
                .frame(width:size,height:size)
                .foregroundStyle(selected ? MitraColors.primaryCyan : over ? .white : MitraColors.softIce.opacity(0.82))
                .background(selected ? MitraColors.primaryCyan.opacity(0.12) : .white.opacity(over ? 0.08 : 0),in:RoundedRectangle(cornerRadius:size*0.31))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain).onHover { over = $0 }
        .help(label).accessibilityLabel(label)
    }
}

struct PrecisionField: View {
    var highContrast: Bool
    var centerY: CGFloat?
    var radius: CGFloat?
    var body: some View {
        Canvas { ctx, size in
            let r = radius ?? min(size.width,size.height) * 0.445
            let c = CGPoint(x:size.width/2,y:centerY ?? size.height/2)
            guard r > 10 else { return }
            let backdrop = Path(CGRect(origin:.zero,size:size))
            ctx.fill(backdrop,with:.radialGradient(Gradient(colors:[
                Color(red:0.014,green:0.22,blue:0.43), Color(red:0.021,green:0.12,blue:0.25),
                Color(red:0.021,green:0.067,blue:0.15), MitraColors.background]),center:c,startRadius:0,endRadius:r*2.09))
            ctx.translateBy(x:c.x,y:c.y)
            let ink = MitraColors.primaryCyan
            for i in 1...430 {
                let angle = CGFloat(i)*2.39996
                let d = r*(0.76+CGFloat(i%47)/31)
                let x = cos(angle)*d*1.23, y = sin(angle)*d*0.73
                let size: CGFloat = i%13 == 0 ? 1.7 : 0.94
                ctx.fill(Path(ellipseIn:CGRect(x:x,y:y,width:size,height:size)),with:.color(ink.opacity((highContrast ? 0.46 : 0.29)*Double(i%11)/11)))
            }
            ctx.scaleBy(x:1,y:0.049)
            ctx.fill(Path(ellipseIn:CGRect(x:-r*2,y:-r*2,width:r*4,height:r*4)),
                     with:.radialGradient(Gradient(colors:[ink.opacity(0.22),ink.opacity(0.06),.clear]),center:.zero,startRadius:0,endRadius:r*1.92))
        }.allowsHitTesting(false).accessibilityHidden(true)
    }
}

struct WakeSwitch: View {
    @ObservedObject var v: Voice
    var compact = false
    var body: some View {
        Button {
            if v.background || v.live { v.mute() } else { v.enable() }
        } label: {
            HStack(spacing:8) {
                Image(systemName:v.live ? "mic.fill" : "mic.slash")
                if !compact { Text(v.live && v.phase != .wake ? "Microphone on" : v.background ? v.wakeLabel : "Microphone off") }
            }.font(.system(size:13,weight:.medium)).lineLimit(1)
                .padding(.horizontal,14).frame(height:34)
                .background(MitraColors.primaryCyan.opacity(v.live ? 0.14 : 0.07),in:Capsule())
                .overlay(Capsule().stroke(MitraColors.primaryCyan.opacity(0.28),lineWidth:0.85))
                .foregroundStyle(MitraColors.primaryCyan)
        }.buttonStyle(.plain).help(v.background || v.live ? "Mute microphone and turn off background wake" : "Enable background wake listening")
            .accessibilityLabel(v.background || v.live ? "Mute microphone" : "Enable Wake")
    }
}
