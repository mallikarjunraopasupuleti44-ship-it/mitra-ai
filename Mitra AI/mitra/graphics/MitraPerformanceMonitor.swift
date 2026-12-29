import Darwin
import Foundation
import IOKit.ps
import Metal

@MainActor final class MitraPerformanceMonitor: ObservableObject {
    private(set) var fps: Double = 0
    private(set) var frameTimeMs: Double = 0
    private(set) var processCPUPercent: Double = 0
    private(set) var processMemoryMB: Double = 0
    private(set) var systemUsedGiB: Double = 0
    private(set) var systemTotalGiB: Double = Double(Hardware.ram)
    private(set) var batteryPercent: Int?
    private(set) var isCharging = true
    private(set) var powerSourceLabel = "AC Power"
    private(set) var isLowPowerMode = ProcessInfo.processInfo.isLowPowerModeEnabled
    private(set) var thermalState: ProcessInfo.ThermalState = ProcessInfo.processInfo.thermalState
    private(set) var gpuName: String = MTLCreateSystemDefaultDevice()?.name ?? "Software Fallback"
    private(set) var isMetalAvailable: Bool = MTLCreateSystemDefaultDevice() != nil
    private(set) var energyImpactLabel = "Low"
    @Published var isWindowVisible = true { didSet { if !isWindowVisible { fps = 0; gpuMs = 0; frameTimeMs = 0 } } }

    private(set) var gpuMs = 0.0
    private(set) var p95Ms = 0.0
    func received(_ reading: FrameMeasurements.Reading) {
        objectWillChange.send()
        fps = reading.fps
        frameTimeMs = reading.mean
        gpuMs = reading.gpu
        p95Ms = reading.p95
    }
    private var lastEnergy: UInt64?
    private(set) var energyWatts: Double?
    private var timer: Timer?
    private var frameCounter = 0
    private var lastFPSSampleTime = ProcessInfo.processInfo.systemUptime
    private var frameTimeAccumulator: Double = 0
    private var lastCPUTimeSeconds: Double = 0
    private var lastCPUWallTime = ProcessInfo.processInfo.systemUptime

    init() {
        lastCPUTimeSeconds = Self.readProcessCPUTimeSeconds()
        sampleSystemMetrics()
        timer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.sampleSystemMetrics()
            }
        }
    }

    deinit {
        timer?.invalidate()
    }

    func recordFrame(durationSeconds: Double) {
        frameCounter += 1
        frameTimeAccumulator += durationSeconds * 1000.0
        let now = ProcessInfo.processInfo.systemUptime
        let elapsed = now - lastFPSSampleTime
        if elapsed >= 0.5 {
            fps = Double(frameCounter) / elapsed
            frameTimeMs = frameCounter > 0 ? (frameTimeAccumulator / Double(frameCounter)) : 0
            frameCounter = 0
            frameTimeAccumulator = 0
            lastFPSSampleTime = now
        }
    }

    func sampleSystemMetrics() {
        objectWillChange.send()
        processMemoryMB = Self.readProcessMemoryMB()
        let (usedGiB, totalGiB) = Self.readSystemMemoryGiB()
        systemUsedGiB = usedGiB
        systemTotalGiB = totalGiB

        let now = ProcessInfo.processInfo.systemUptime
        let cpuNow = Self.readProcessCPUTimeSeconds()
        let wallDelta = max(0.1, now - lastCPUWallTime)
        let cpuDelta = max(0, cpuNow - lastCPUTimeSeconds)
        processCPUPercent = min(100.0 * Double(ProcessInfo.processInfo.activeProcessorCount), (cpuDelta / wallDelta) * 100.0)
        lastCPUTimeSeconds = cpuNow
        lastCPUWallTime = now

        let battery = Self.readBattery()
        batteryPercent = battery.percent
        isCharging = battery.charging || battery.label.contains("AC")
        powerSourceLabel = battery.label

        isLowPowerMode = ProcessInfo.processInfo.isLowPowerModeEnabled
        thermalState = ProcessInfo.processInfo.thermalState

        var stats = rusage_info_v6()
        let result = withUnsafeMutablePointer(to: &stats) { ptr in
            ptr.withMemoryRebound(to: rusage_info_t?.self, capacity: 1) {
                proc_pid_rusage(getpid(), RUSAGE_INFO_V6, $0)
            }
        }
        if result == 0 && stats.ri_energy_nj > 0 {
            if let lastEnergy, stats.ri_energy_nj >= lastEnergy {
                energyWatts = Double(stats.ri_energy_nj - lastEnergy) / wallDelta / 1e9
            }
            lastEnergy = stats.ri_energy_nj
        }
        energyImpactLabel = energyWatts.map { String(format: "%.3f W", $0) } ?? "Unavailable"
    }

    var thermalLabel: String {
        switch thermalState {
        case .nominal: return "Nominal"
        case .fair: return "Fair"
        case .serious: return "Serious"
        case .critical: return "Critical"
        @unknown default: return "Unknown"
        }
    }

    private static func readProcessMemoryMB() -> Double {
        var info = mach_task_basic_info()
        var count = mach_msg_type_number_t(MemoryLayout<mach_task_basic_info>.size) / 4
        let kr = withUnsafeMutablePointer(to: &info) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                task_info(mach_task_self_, task_flavor_t(MACH_TASK_BASIC_INFO), $0, &count)
            }
        }
        return kr == KERN_SUCCESS ? Double(info.resident_size) / (1024.0 * 1024.0) : 0
    }

    private static func readProcessCPUTimeSeconds() -> Double {
        var threadInfo = task_thread_times_info()
        var count = mach_msg_type_number_t(MemoryLayout<task_thread_times_info>.size) / 4
        let kr = withUnsafeMutablePointer(to: &threadInfo) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                task_info(mach_task_self_, task_flavor_t(TASK_THREAD_TIMES_INFO), $0, &count)
            }
        }
        var total: Double = 0
        if kr == KERN_SUCCESS {
            total += Double(threadInfo.user_time.seconds) + Double(threadInfo.user_time.microseconds) / 1_000_000.0
            total += Double(threadInfo.system_time.seconds) + Double(threadInfo.system_time.microseconds) / 1_000_000.0
        }
        var usage = rusage()
        if getrusage(RUSAGE_SELF, &usage) == 0 {
            let rusageTime = Double(usage.ru_utime.tv_sec) + Double(usage.ru_utime.tv_usec) / 1_000_000.0
                + Double(usage.ru_stime.tv_sec) + Double(usage.ru_stime.tv_usec) / 1_000_000.0
            total = max(total, rusageTime)
        }
        return total
    }

    private static func readSystemMemoryGiB() -> (Double, Double) {
        let totalBytes = Double(ProcessInfo.processInfo.physicalMemory)
        let gib = Double(1 << 30)
        var vm = vm_statistics64()
        var count = mach_msg_type_number_t(MemoryLayout.size(ofValue: vm) / 4)
        let status = withUnsafeMutablePointer(to: &vm) { ptr in
            ptr.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                host_statistics64(mach_host_self(), HOST_VM_INFO64, $0, &count)
            }
        }
        guard status == KERN_SUCCESS else { return (0, totalBytes / gib) }
        let page = Double(vm_kernel_page_size)
        let activeAndWired = Double(vm.active_count + vm.wire_count + vm.compressor_page_count) * page
        return (activeAndWired / gib, totalBytes / gib)
    }

    private static func readBattery() -> (percent: Int?, charging: Bool, label: String) {
        guard let snapshot = IOPSCopyPowerSourcesInfo()?.takeRetainedValue(),
              let list = IOPSCopyPowerSourcesList(snapshot)?.takeRetainedValue() as? [CFTypeRef] else {
            return (nil, true, "AC Power")
        }
        for ps in list {
            if let desc = IOPSGetPowerSourceDescription(snapshot, ps)?.takeUnretainedValue() as? [String: Any],
               let cap = desc[kIOPSCurrentCapacityKey] as? Int,
               let maxCap = desc[kIOPSMaxCapacityKey] as? Int, maxCap > 0 {
                let pct = Int((Double(cap) / Double(maxCap)) * 100.0)
                let charging = (desc[kIOPSIsChargingKey] as? Bool) ?? false
                let source = (desc[kIOPSPowerSourceStateKey] as? String) ?? "Battery"
                let label = charging ? "\(pct)% · Charging" : (source == kIOPSACPowerValue ? "\(pct)% · AC" : "\(pct)% · Battery")
                return (pct, charging, label)
            }
        }
        return (nil, true, "AC Power")
    }
}
