import Foundation

struct FileChange {
    let source: URL
    let target: URL

    func apply() throws -> FileChange {
        let fm = FileManager.default
        guard source.deletingLastPathComponent().resolvingSymlinksInPath().standardizedFileURL.path == source.deletingLastPathComponent().standardizedFileURL.path,
              target.deletingLastPathComponent().resolvingSymlinksInPath().standardizedFileURL.path == target.deletingLastPathComponent().standardizedFileURL.path,
              (try source.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey])).isRegularFile == true,
              !fm.fileExists(atPath: target.path) else {
            throw Problem("Unsafe path or name collision. Nothing overwritten.")
        }
        try fm.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        try fm.moveItem(at: source, to: target)
        guard fm.fileExists(atPath: target.path) && !fm.fileExists(atPath: source.path) else {
            throw Problem("Move could not be verified.")
        }
        return FileChange(source: target, target: source)
    }
}

enum Workspace {
    static let extensions: Set<String> = ["swift", "java", "py", "ts", "tsx", "js", "jsx", "css", "html", "md", "txt", "c", "cpp", "h", "json", "rs", "go"]

    static func files(_ root: URL) -> [URL] {
        guard let walker = FileManager.default.enumerator(
            at: root,
            includingPropertiesForKeys: [.isRegularFileKey, .isSymbolicLinkKey, .contentModificationDateKey],
            options: [.skipsHiddenFiles, .skipsPackageDescendants]
        ) else { return [] }
        var found = [(URL, Date)]()
        for case let file as URL in walker {
            if ["node_modules", "build", "target", "dist", "venv", "vendor", "__pycache__"].contains(file.lastPathComponent) {
                walker.skipDescendants()
                continue
            }
            guard extensions.contains(file.pathExtension.lowercased()),
                  !file.lastPathComponent.lowercased().matches("secret|credential|lock.json|password|token|keychain"),
                  let values = try? file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .contentModificationDateKey]),
                  values.isRegularFile == true, values.isSymbolicLink == false else { continue }
            found.append((file, values.contentModificationDate ?? .distantPast))
            if found.count == 1500 { break }
        }
        return found.sorted { $0.1 > $1.1 }.map { $0.0 }
    }

    static func read(_ file: URL, _ root: URL) throws -> String {
        let keys: Set<URLResourceKey> = [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey]
        let info = try file.resourceValues(forKeys: keys)
        guard file.resolvingSymlinksInPath().path.hasPrefix(root.resolvingSymlinksInPath().path + "/"),
              info.isRegularFile == true, info.isSymbolicLink == false, (info.fileSize ?? Int.max) < 256000,
              extensions.contains(file.pathExtension.lowercased()) else {
            throw Problem("Choose a small text file in the selected project.")
        }
        return try String(contentsOf: file, encoding: .utf8)
    }

    static func propose(_ folder: URL) throws -> [FileChange] {
        let groups = [
            "PDFs": ["pdf"],
            "Images": ["jpg", "jpeg", "png", "heic", "webp"],
            "Documents": ["txt", "docx", "pages", "md"],
            "Archives": ["zip", "tar", "gz"]
        ]
        let root = folder.resolvingSymlinksInPath()
        let items = try FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: [.isRegularFileKey], options: .skipsHiddenFiles)
        return try items.compactMap { url in
            guard let group = groups.first(where: { $0.value.contains(url.pathExtension.lowercased()) }),
                  try url.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true else { return nil }
            return FileChange(source: url, target: root.appendingPathComponent(group.key).appendingPathComponent(url.lastPathComponent))
        }
    }
}

struct Check {
    let executable: String
    let args: [String]
    let root: URL
    var label: String { ([executable] + args).joined(separator: " ") }

    init(root: URL, file: URL?, commandHint: String? = nil) throws {
        self.root = root
        if commandHint == "git status" {
            executable = "/usr/bin/git"
            args = ["status", "--short"]
            return
        }
        if let file, file.pathExtension == "py" {
            _ = try Workspace.read(file, root)
            executable = "/Library/Developer/CommandLineTools/usr/bin/python3"
            args = ["-I", "-S", "-B", "-c", "import ast,sys; ast.parse(open(sys.argv[1]).read())", file.path]
        } else if let file, file.pathExtension == "swift" {
            _ = try Workspace.read(file, root)
            executable = "/Library/Developer/CommandLineTools/usr/bin/swift-frontend"
            args = ["-parse", file.path]
        } else if let file, file.pathExtension == "js" {
            _ = try Workspace.read(file, root)
            executable = try Self.which("node")
            args = ["--check", file.path]
        } else if FileManager.default.fileExists(atPath: root.appendingPathComponent("package.json").path) {
            let manifest = try Workspace.read(root.appendingPathComponent("package.json"), root)
            guard let json = try JSONSerialization.jsonObject(with: Data(manifest.utf8)) as? [String: Any],
                  let scripts = json["scripts"] as? [String: String], scripts["test"] != nil else {
                throw Problem("No npm test script. Select a Python, Swift or JavaScript file to check syntax.")
            }
            executable = try Self.which("npm")
            args = ["--offline", "--ignore-scripts", "test"]
        } else {
            throw Problem("Choose a .py, .js or .swift file for syntax checking, or a project with npm test.")
        }
    }

    private static func which(_ name: String) throws -> String {
        for path in ["/opt/homebrew/bin/", "/usr/local/bin/"] where FileManager.default.isExecutableFile(atPath: path + name) {
            return path + name
        }
        throw Problem("\(name) not found.")
    }

    func run() async throws -> String {
        let process = Process()
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString).resolvingSymlinksInPath()
        try FileManager.default.createDirectory(at: temp, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: temp) }
        let profile = """
        (version 1)
        (deny default)
        (import "system.sb")
        (allow process-exec process-fork sysctl-read file-read-metadata)
        (allow file-read* (subpath "/usr") (subpath "/bin") (subpath "/sbin") (subpath "/System") (subpath "/Library/Developer") (subpath "/opt/homebrew") (subpath "/private/etc") (subpath "/dev") (subpath (param "PROJECT")))
        (allow file-read* file-write* (subpath (param "SCRATCH")) (literal "/dev/null"))
        (deny network*)
        """
        process.currentDirectoryURL = root
        process.executableURL = URL(fileURLWithPath: "/usr/bin/sandbox-exec")
        process.arguments = ["-D", "PROJECT=" + root.resolvingSymlinksInPath().path, "-D", "SCRATCH=" + temp.path, "-p", profile, executable] + args
        process.environment = ["HOME": temp.path, "TMPDIR": temp.path, "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin", "CI": "true"]
        process.standardInput = FileHandle.nullDevice
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        let log = OutputBuffer()
        pipe.fileHandleForReading.readabilityHandler = { handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil }
            else { log.append(data) }
        }
        try process.run()
        let start = Date()
        var stopped = false
        while process.isRunning {
            if Task.isCancelled || Date().timeIntervalSince(start) > 45 {
                stopped = true
                let pid = process.processIdentifier
                if getpgid(pid) == pid { kill(-pid, SIGKILL) } else { process.terminate() }
                break
            }
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        try? await Task.sleep(nanoseconds: 80_000_000)
        pipe.fileHandleForReading.readabilityHandler = nil
        if stopped { throw Problem("Check cancelled or timed out.") }
        let result = "Exit \(process.terminationStatus) • \(label)\n" + log.text
        guard process.terminationStatus == 0 else { throw Problem(result) }
        return result
    }
}

private final class OutputBuffer: @unchecked Sendable {
    private let lock = NSLock()
    private var data = Data()
    func append(_ part: Data) { lock.withLock { data.append(part.prefix(8192 - data.count)) } }
    var text: String { lock.withLock { String(decoding: data, as: UTF8.self) } }
}
