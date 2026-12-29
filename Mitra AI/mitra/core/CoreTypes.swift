import Foundation
import Metal
import Darwin

struct Problem: LocalizedError {
    let message: String
    init(_ text: String) { message = text }
    var errorDescription: String? { message }
}

extension String {
    var clean: String { trimmingCharacters(in: .whitespacesAndNewlines) }
    var words: String {
        lowercased().components(separatedBy: .punctuationCharacters.union(.whitespacesAndNewlines))
            .filter { !$0.isEmpty }.joined(separator: " ")
    }
    func matches(_ pattern: String) -> Bool { range(of: pattern, options: .regularExpression) != nil }
}

enum Hardware {
    static let gib: UInt64 = 1 << 30
    static let ram = ProcessInfo.processInfo.physicalMemory / gib
    static var available: UInt64 {
        var vm = vm_statistics64()
        var count = mach_msg_type_number_t(MemoryLayout.size(ofValue: vm) / 4)
        let status = withUnsafeMutablePointer(to: &vm) { ptr in
            ptr.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                host_statistics64(mach_host_self(), HOST_VM_INFO64, $0, &count)
            }
        }
        guard status == KERN_SUCCESS else { return 0 }
        return UInt64(vm.free_count + vm.inactive_count + vm.speculative_count) * UInt64(vm_kernel_page_size)
    }
    static var report: String {
        #if arch(arm64)
        let arch = "Apple Silicon"
        #else
        let arch = "Intel"
        #endif
        let metal = MTLCreateSystemDefaultDevice()?.name ?? "No Metal device"
        let disk = (try? FileManager.default.attributesOfFileSystem(forPath: NSHomeDirectory())[.systemFreeSize] as? NSNumber)?.uint64Value ?? 0
        return "\(ProcessInfo.processInfo.operatingSystemVersionString) • \(arch) • \(metal)\n\(ram) GiB RAM • \(String(format: "%.1f", Double(available) / Double(gib))) GiB free + reclaimable estimate • \(disk / gib) GiB disk free"
    }
}

enum SpeechAssets {
    static var folder: URL {
        if let resource = Bundle.main.resourceURL?.appendingPathComponent("models"),
           FileManager.default.fileExists(atPath: resource.path) {
            return resource
        }
        return URL(fileURLWithPath: FileManager.default.currentDirectoryPath).appendingPathComponent("models")
    }

    static func modelPath(_ filename: String) -> URL {
        folder.appendingPathComponent(filename)
    }
}

enum PipelineStage: String, CaseIterable {
    case voiceInput = "Voice Input"
    case wakeDetection = "Wake Detection"
    case speechRecognition = "Speech Recognition"
    case textNormalization = "Text Normalization"
    case intentClassification = "Intent Classification"
    case contextResolution = "Context Resolution"
    case taskPlanning = "Task Planning"
    case securityVerification = "Security Verification"
    case nativeExecution = "Native Execution"
    case resultVerification = "Result Verification"
    case voiceResponse = "Voice Response"
}
