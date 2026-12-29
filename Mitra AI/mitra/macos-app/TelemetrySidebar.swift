import SwiftUI

struct TelemetrySidebar: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    @ObservedObject var ctx: ContextEngine
    @ObservedObject var settings: MitraGraphicsSettings
    @ObservedObject var monitor: MitraPerformanceMonitor

    var body: some View {
        ScrollView(.vertical,showsIndicators:false) {
            VStack(alignment:.leading,spacing:16) {
                Text("INSTRUMENTS").eyebrow()
                HStack(alignment:.firstTextBaseline) {
                    Text(monitor.fps > 0 ? String(format:"%.1f",monitor.fps) : "—")
                        .font(.system(size:32,weight:.medium,design:.rounded)).monospacedDigit()
                    Text("FPS").font(.caption).foregroundStyle(MitraColors.secondaryText)
                    Spacer()
                    Text(monitor.gpuName).font(.system(size:13,weight:.medium))
                }
                metric("GPU time",monitor.gpuMs > 0 ? String(format:"%.2f ms",monitor.gpuMs) : "—")
                metric("Frame p95",monitor.p95Ms > 0 ? String(format:"%.1f ms",monitor.p95Ms) : "—")
                Divider()
                scale("MITRA CPU",String(format:"%.0f%%",monitor.processCPUPercent),monitor.processCPUPercent / 100)
                    .help("100% equals one CPU core")
                scale("System memory",String(format:"%.1f GB",monitor.systemUsedGiB),monitor.systemUsedGiB / max(1,monitor.systemTotalGiB))
                if let battery = monitor.batteryPercent { scale("Battery","\(battery)%",Double(battery)/100) }
                Divider()
                metric("Current app",ctx.frontmostExternalApp ?? "MITRA")
                metric("Workflow",a.running ? a.activePlan?.steps.dropFirst(a.activeStepIndex).first?.title ?? "Processing" : "Idle")
                DisclosureGroup("More details") {
                    metric("Power",monitor.energyImpactLabel)
                    metric("Thermals",monitor.thermalLabel)
                    metric("App RAM",String(format:"%.0f MB",monitor.processMemoryMB))
                    metric("Project",a.root?.lastPathComponent ?? "None")
                }
            }.padding(19)
        }.frame(maxHeight:472).opticPane().foregroundStyle(MitraColors.whiteText)
    }

    private func metric(_ key:String, _ value:String) -> some View {
        HStack {
            Text(key).foregroundStyle(MitraColors.secondaryText)
            Spacer(minLength:6)
            Text(value).fontWeight(.medium).multilineTextAlignment(.trailing).lineLimit(2)
        }.font(.system(size:13)).monospacedDigit()
    }
    private func scale(_ title:String,_ value:String,_ fraction:Double) -> some View {
        VStack(spacing:8) {
            metric(title,value)
            HStack(alignment:.bottom,spacing:2) {
                ForEach(0..<40,id:\.self) { i in
                    Capsule().fill(Double(i) < 40 * fraction ? MitraColors.primaryCyan : .white.opacity(0.16))
                        .frame(height:i%5 == 0 ? 12 : 7)
                }
            }.accessibilityHidden(true)
        }
    }
}
