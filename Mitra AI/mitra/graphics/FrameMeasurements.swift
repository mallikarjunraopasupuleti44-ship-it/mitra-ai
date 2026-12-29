import Foundation
import Metal
import QuartzCore

// Rendering, GPU completion and display run on different clocks/queues.
// Only presented drawables contribute to cadence. No waits on the render path.
final class FrameMeasurements: @unchecked Sendable {
    struct Reading: Sendable {
        let fps, mean, p95, gpu, cpu: Double
        let frames, late: Int
    }
    private let queue = DispatchQueue(label: "local.mitra.frame-time", qos: .utility)
    private var intervals = [Double]()
    private var gpu = [Double]()
    private var cpu = [Double]()
    private var activity = (input:0,output:0)
    private var previous = 0.0
    private let trace = CommandLine.arguments.contains("--frame-trace")
    private let path = Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent("frames.csv")
    func measure(_ buffer: MTLCommandBuffer, _ drawable: CAMetalDrawable, start: Double,
                 mode: String, target: Int, monitor: MitraPerformanceMonitor?, input: Bool, output: Bool) {
        let duration = (ProcessInfo.processInfo.systemUptime - start) * 1000
        buffer.addCompletedHandler { [weak self] command in
            let elapsed = (command.gpuEndTime - command.gpuStartTime) * 1000
            guard elapsed > 0, let self else { return }
            queue.async {
                if self.gpu.count > 240 { self.gpu.removeAll(keepingCapacity: true) }
                self.gpu.append(elapsed)
            }
        }
        drawable.addPresentedHandler { [weak self, weak monitor] shown in
            let timestamp = shown.presentedTime
            guard let self, timestamp > 0 else { return }
            queue.async { [weak monitor] in
                let dt = timestamp - self.previous
                if dt <= 0 { return }
                self.previous = timestamp
                if dt > 1 {
                    self.activity = (0,0)
                    self.intervals.removeAll()
                    self.cpu.removeAll()
                    self.gpu.removeAll()
                    return
                }
                if input { self.activity.input += 1 }
                if output { self.activity.output += 1 }
                self.intervals.append(dt * 1000)
                self.cpu.append(duration)
                let span = self.intervals.reduce(0, +)
                guard span >= 990 else { return }
                let counts = self.activity
                self.activity = (0,0)
                let n = self.intervals.count
                let reading = Reading(fps: Double(n) * 1000 / span, mean: span / Double(n),
                    p95: self.intervals.sorted()[min(n-1, Int(Double(n)*0.95))],
                    gpu: self.gpu.reduce(0,+) / Double(max(1,self.gpu.count)),
                    cpu: self.cpu.reduce(0,+) / Double(n), frames: n,
                    late: self.intervals.filter { $0 > 1500 / Double(target) }.count)
                self.intervals.removeAll(keepingCapacity: true)
                self.gpu.removeAll(keepingCapacity: true)
                self.cpu.removeAll(keepingCapacity: true)
                Task { @MainActor [weak monitor] in
                    guard let monitor else { return }
                    monitor.received(reading)
                    if self.trace {
                        let row = String(format: "%.3f,%@,%d,%d,%.2f,%.3f,%.3f,%d,%.3f,%.3f,%.1f,%.1f,%@,%.4f,%d,%d\n",
                            timestamp, mode, target, n, reading.fps, reading.mean, reading.p95, reading.late,
                            reading.gpu, reading.cpu, monitor.processCPUPercent, monitor.processMemoryMB, monitor.thermalLabel, monitor.energyWatts ?? -1, counts.input, counts.output)
                        self.queue.async { self.append(row) }
                    }
                }
            }
        }
    }

    private func append(_ row: String) {
        if !FileManager.default.fileExists(atPath: path.path) {
            try? "time,state,target,frames,fps,mean_ms,p95_ms,late,gpu_ms,encode_ms,cpu_pct,rss_mb,thermal,process_watts,input_frames,output_frames\n".write(to: path, atomically: true, encoding: .utf8)
        }
        guard let file = try? FileHandle(forWritingTo: path) else { return }
        defer { try? file.close() }
        _ = try? file.seekToEnd()
        try? file.write(contentsOf: Data(row.utf8))
    }
}
