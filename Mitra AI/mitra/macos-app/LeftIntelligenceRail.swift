import SwiftUI

struct LeftIntelligenceRail: View {
    @ObservedObject var a: Assistant
    @ObservedObject var v: Voice
    @ObservedObject var ctx: ContextEngine
    @ObservedObject var settings: MitraGraphicsSettings

    var body: some View {
        ScrollView(.vertical,showsIndicators:false) {
            VStack(alignment:.leading,spacing:18) {
                Label("On this Mac",systemImage:"lock.shield.fill").font(.headline)
                DisclosureGroup("System readiness") {
                    VStack(alignment:.leading,spacing:6) {
                        Text("MITRA Core  ·  Local")
                        Text("Microphone  ·  " + (v.live ? "Active" : v.permissionLabel))
                        Text("Voice  ·  " + (v.spoken ? "Enabled" : "Muted"))
                        Text(a.language)
                    }.frame(maxWidth:.infinity,alignment:.leading).font(.system(size:13)).foregroundStyle(MitraColors.secondaryText).padding(.top,6)
                }
                Divider()
                Text(a.running ? "IN PROGRESS" : "LATEST REQUEST").eyebrow()
                Text(a.activeMissionQuery.isEmpty ? "No active request" : a.activeMissionQuery)
                    .font(.system(size:16,weight:.medium)).lineLimit(3)
                if a.running, let plan = a.activePlan {
                    ProgressView(value:Double(a.progressFraction)).tint(MitraColors.primaryCyan)
                    ForEach(Array(plan.steps.enumerated()),id:\.offset) { index, step in
                        let complete = index < Int((a.progressFraction*Float(plan.steps.count)).rounded())
                        Label(step.title,systemImage:complete ? "checkmark.circle.fill" : index == a.activeStepIndex ? "circle.inset.filled" : "circle")
                            .font(.system(size:13,weight:.medium)).foregroundStyle(complete ? MitraColors.verifiedGreen : MitraColors.whiteText)
                    }
                    if let stage = a.currentStage { Text(stage.rawValue).foregroundStyle(MitraColors.secondaryText) }
                } else if a.outcomeTime != nil {
                    let error = a.lastRunFailed
                    Label(error ? "Action stopped" : "Completed",systemImage:error ? "exclamationmark.triangle" : "checkmark.circle.fill")
                        .foregroundStyle(error ? MitraColors.amberWarning : MitraColors.verifiedGreen)
                    Text(error ? v.automationError : a.lastVerifiedEvent).lineLimit(4).font(.system(size:14))
                }
                Divider()
                Text("RECENT ACTIVITY").eyebrow()
                if ctx.recentContext.isEmpty { Text("No recent actions").foregroundStyle(MitraColors.secondaryText) }
                ForEach(ctx.recentContext.prefix(4)) { item in
                    HStack {
                        Image(systemName:item.status == "error" ? "exclamationmark.circle" : "checkmark.circle")
                            .foregroundStyle(item.status == "error" ? MitraColors.amberWarning : MitraColors.verifiedGreen)
                        Text(item.status == "error" ? "Action stopped" : item.intent == "openApp" ? item.target : "Task completed").lineLimit(1)
                        Spacer()
                        if let when = ISO8601DateFormatter().date(from:item.createdAt) {
                            Text(when,style:.time).font(.caption).foregroundStyle(MitraColors.secondaryText)
                        }
                    }
                }
                Button("View activity") { a.page = .automation }.buttonStyle(.link)
            }.frame(maxWidth:.infinity,alignment:.leading).padding(19)
        }.frame(maxHeight:440).opticPane().foregroundStyle(MitraColors.whiteText)
    }
}
