import SwiftUI

struct ImmersiveCockpitView: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    @ObservedObject var ctx: ContextEngine
    @ObservedObject var settings: MitraGraphicsSettings
    let monitor: MitraPerformanceMonitor
    let onOpenSettings: () -> Void
    let onExit: () -> Void
    var body: some View {
        VStack(spacing:0) {
            HStack(spacing:16) {
                CutMark()
                Text("MITRA").font(.system(size:18,weight:.semibold)).tracking(4)
                
                Spacer()
                if v.background || v.live || v.permission == .authorized { WakeSwitch(v:v) }
                InstrumentButton(symbol:"gearshape",label:"Settings",action:onOpenSettings)
                Button(action:onExit) { Label("Exit",systemImage:"arrow.down.right.and.arrow.up.left") }
                    .buttonStyle(.bordered).keyboardShortcut(.cancelAction)
            }.padding(.horizontal,38).frame(height:72)
            CommandCenterView(a:a,v:v,settings:settings,monitor:monitor,immersive:true)
        }.background(MitraColors.background).foregroundStyle(MitraColors.whiteText)
    }
}
