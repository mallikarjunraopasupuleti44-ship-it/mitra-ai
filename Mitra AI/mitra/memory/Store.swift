import Foundation
import SQLite3

struct Note: Identifiable, Equatable {
    let id: Int64
    let text: String
}

struct SavedProject: Identifiable, Equatable {
    let id: Int64
    let alias: String
    let path: String
    let updatedAt: String
}

struct CommandAlias: Identifiable, Equatable {
    let id: Int64
    let phrase: String
    let command: String
    let language: String
}

struct TaskContextEntry: Identifiable, Equatable {
    let id: Int64
    let intent: String
    let target: String
    let status: String
    let detail: String
    let createdAt: String
}

struct LearningProgress: Equatable {
    let topic: String
    let stepIndex: Int
    let completed: Bool
    let updatedAt: String
}

final class Store {
    private var db: OpaquePointer?
    static var directory: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Mitra")
    }

    init(_ dir: URL = Store.directory) throws {
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let path = dir.appendingPathComponent("local.sqlite").path
        guard sqlite3_open(path, &db) == SQLITE_OK else { throw Problem("Cannot open local database.") }
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: path)
        try execute("PRAGMA secure_delete=ON")
        try execute("CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, text TEXT NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS actions(id INTEGER PRIMARY KEY, text TEXT NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, alias TEXT NOT NULL UNIQUE, path TEXT NOT NULL, updated_at TEXT NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS aliases(id INTEGER PRIMARY KEY, phrase TEXT NOT NULL UNIQUE, command TEXT NOT NULL, language TEXT NOT NULL, updated_at TEXT NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS task_context(id INTEGER PRIMARY KEY, intent TEXT NOT NULL, target TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS learning_progress(topic TEXT PRIMARY KEY, step_index INTEGER NOT NULL, completed INTEGER NOT NULL, updated_at TEXT NOT NULL)")
    }

    deinit { sqlite3_close(db) }

    private func execute(_ sql: String, _ args: [String] = []) throws {
        _ = try query(sql, args)
    }

    private func query(_ sql: String, _ args: [String] = []) throws -> [[String]] {
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK else {
            throw Problem("Local storage unavailable.")
        }
        defer { sqlite3_finalize(stmt) }
        for (i, arg) in args.enumerated() {
            sqlite3_bind_text(stmt, Int32(i + 1), arg, -1, unsafeBitCast(-1, to: sqlite3_destructor_type.self))
        }
        var rows = [[String]]()
        let colCount = Int(sqlite3_column_count(stmt))
        while true {
            let code = sqlite3_step(stmt)
            if code == SQLITE_DONE { return rows }
            guard code == SQLITE_ROW else { throw Problem("Could not complete local storage operation.") }
            var row = [String]()
            for c in 0..<colCount {
                if sqlite3_column_type(stmt, Int32(c)) == SQLITE_NULL {
                    row.append("")
                } else {
                    row.append(String(cString: sqlite3_column_text(stmt, Int32(c))))
                }
            }
            rows.append(row)
        }
    }

    static func allowed(_ text: String) -> Bool {
        let trimmed = text.clean
        return !trimmed.isEmpty && trimmed.count <= 500 && !trimmed.contains("\0") &&
        !trimmed.matches("(?i)password|passphrase|passwd|secret|credential|token|api[ _-]?key|private key|bearer |\\bpin\\b|\\botp\\b|sk-|ghp_|[A-Za-z0-9_+=-]{32,}|\\d{9,}")
    }

    static func allowedPath(_ path: String) -> Bool {
        let trimmed = path.clean
        return !trimmed.isEmpty && trimmed.count <= 500 && !trimmed.contains("\0") &&
        !trimmed.matches("(?i)password|passphrase|passwd|secret|credential|token|api[ _-]?key|private key|sk-|ghp_|\\.pem$|\\.p12$|\\.key$|\\.env$")
    }

    // MARK: - Notes & Audit
    func save(_ text: String, id: Int64? = nil) throws {
        guard Self.allowed(text) else {
            throw Problem("Use a short preference or goal. Credentials and long identifiers are blocked.")
        }
        if let id {
            try execute("UPDATE notes SET text=? WHERE id=?", [text.clean, String(id)])
        } else {
            try execute("INSERT INTO notes(text) VALUES(?)", [text.clean])
        }
    }

    func forget(_ id: Int64) throws {
        try execute("DELETE FROM notes WHERE id=?", [String(id)])
    }

    func notes() throws -> [Note] {
        try query("SELECT id, text FROM notes ORDER BY id DESC").compactMap { row in
            guard row.count >= 2, let id = Int64(row[0]) else { return nil }
            return Note(id: id, text: row[1])
        }
    }

    func audit(_ event: String) throws {
        try execute("INSERT INTO actions(text) VALUES(?)", [Date().formatted() + "  " + event])
    }

    func history() throws -> [Note] {
        try query("SELECT id, text FROM actions ORDER BY id DESC LIMIT 100").compactMap { row in
            guard row.count >= 2, let id = Int64(row[0]) else { return nil }
            return Note(id: id, text: row[1])
        }
    }

    func clearAudit() throws {
        try execute("DELETE FROM actions")
    }

    // MARK: - Projects
    static func resolveSafeDirectory(_ rawPath: String) -> URL? {
        var expanded = rawPath.clean
        if expanded.hasPrefix("~/") {
            expanded = NSHomeDirectory() + "/" + expanded.dropFirst(2)
        } else if !expanded.hasPrefix("/") {
            expanded = NSHomeDirectory() + "/" + expanded
        }
        let url = URL(fileURLWithPath: expanded, isDirectory: true).resolvingSymlinksInPath()
        let home = URL(fileURLWithPath: NSHomeDirectory(), isDirectory: true).resolvingSymlinksInPath().path
        guard url.path == home || url.path.hasPrefix(home + "/") else { return nil }
        var isDir: ObjCBool = false
        guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir), isDir.boolValue else {
            return nil
        }
        return url
    }

    func saveProject(alias: String, path: String) throws {
        let cleanAlias = alias.words
        guard !cleanAlias.isEmpty, Self.allowed(cleanAlias), Self.allowedPath(path) else {
            throw Problem("Invalid project alias or path.")
        }
        let resolved = URL(fileURLWithPath: path, isDirectory: true).resolvingSymlinksInPath().path
        let now = ISO8601DateFormatter().string(from: Date())
        try execute(
            "INSERT INTO projects(alias, path, updated_at) VALUES(?, ?, ?) ON CONFLICT(alias) DO UPDATE SET path=excluded.path, updated_at=excluded.updated_at",
            [cleanAlias, resolved, now]
        )
    }

    func project(alias: String) throws -> SavedProject? {
        let key = alias.words
        let rows = try query("SELECT id, alias, path, updated_at FROM projects WHERE alias=? LIMIT 1", [key])
        guard let row = rows.first, row.count >= 4, let id = Int64(row[0]) else { return nil }
        return SavedProject(id: id, alias: row[1], path: row[2], updatedAt: row[3])
    }

    func projects() throws -> [SavedProject] {
        try query("SELECT id, alias, path, updated_at FROM projects ORDER BY updated_at DESC").compactMap { row in
            guard row.count >= 4, let id = Int64(row[0]) else { return nil }
            return SavedProject(id: id, alias: row[1], path: row[2], updatedAt: row[3])
        }
    }

    func deleteProject(_ id: Int64) throws {
        try execute("DELETE FROM projects WHERE id=?", [String(id)])
    }

    // MARK: - Custom Command Aliases
    func saveAlias(phrase: String, command: String, language: String = "mixed") throws {
        let cleanPhrase = phrase.words
        let cleanCmd = command.clean
        guard !cleanPhrase.isEmpty, Self.allowed(cleanPhrase), Self.allowed(cleanCmd) else {
            throw Problem("Use a safe, non-sensitive command shortcut.")
        }
        let now = ISO8601DateFormatter().string(from: Date())
        try execute(
            "INSERT INTO aliases(phrase, command, language, updated_at) VALUES(?, ?, ?, ?) ON CONFLICT(phrase) DO UPDATE SET command=excluded.command, language=excluded.language, updated_at=excluded.updated_at",
            [cleanPhrase, cleanCmd, language, now]
        )
    }

    func aliases() throws -> [CommandAlias] {
        try query("SELECT id, phrase, command, language FROM aliases ORDER BY id DESC").compactMap { row in
            guard row.count >= 4, let id = Int64(row[0]) else { return nil }
            return CommandAlias(id: id, phrase: row[1], command: row[2], language: row[3])
        }
    }

    func resolveAlias(_ normalizedInput: String) throws -> CommandAlias? {
        let all = try aliases()
        return all.first { $0.phrase == normalizedInput.words }
    }

    func deleteAlias(_ id: Int64) throws {
        try execute("DELETE FROM aliases WHERE id=?", [String(id)])
    }

    // MARK: - Preferences
    func setPreference(key: String, value: String) throws {
        let valueOK = key == "active_project" ? Self.allowedPath(value) : (value.isEmpty || Self.allowed(value))
        guard Self.allowed(key), valueOK else {
            throw Problem("Preference contains blocked content.")
        }
        let now = ISO8601DateFormatter().string(from: Date())
        try execute(
            "INSERT INTO preferences(key, value, updated_at) VALUES(?, ?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            [key, value, now]
        )
    }

    func preference(key: String) throws -> String? {
        try query("SELECT value FROM preferences WHERE key=? LIMIT 1", [key]).first?.first
    }

    func allPreferences() throws -> [String: String] {
        var result = [String: String]()
        for row in try query("SELECT key, value FROM preferences") where row.count >= 2 {
            result[row[0]] = row[1]
        }
        return result
    }

    // MARK: - Persistent Task Context
    func recordTaskContext(intent: String, target: String, status: String, detail: String) throws {
        guard Self.allowed(intent), Self.allowed(detail.isEmpty ? "ok" : detail) else { return }
        let now = ISO8601DateFormatter().string(from: Date())
        try execute(
            "INSERT INTO task_context(intent, target, status, detail, created_at) VALUES(?, ?, ?, ?, ?)",
            [intent, target, status, String(detail.prefix(400)), now]
        )
        try execute("DELETE FROM task_context WHERE id NOT IN (SELECT id FROM task_context ORDER BY id DESC LIMIT 40)")
    }

    func recentTaskContext(limit: Int = 10) throws -> [TaskContextEntry] {
        try query("SELECT id, intent, target, status, detail, created_at FROM task_context ORDER BY id DESC LIMIT ?", [String(limit)]).compactMap { row in
            guard row.count >= 6, let id = Int64(row[0]) else { return nil }
            return TaskContextEntry(id: id, intent: row[1], target: row[2], status: row[3], detail: row[4], createdAt: row[5])
        }
    }

    func clearTaskContext() throws {
        try execute("DELETE FROM task_context")
    }

    // MARK: - Learning Progress
    func saveLearningProgress(topic: String, stepIndex: Int, completed: Bool) throws {
        let key = topic.words
        guard !key.isEmpty, Self.allowed(key) else { return }
        let now = ISO8601DateFormatter().string(from: Date())
        try execute(
            "INSERT INTO learning_progress(topic, step_index, completed, updated_at) VALUES(?, ?, ?, ?) ON CONFLICT(topic) DO UPDATE SET step_index=excluded.step_index, completed=excluded.completed, updated_at=excluded.updated_at",
            [key, String(stepIndex), completed ? "1" : "0", now]
        )
    }

    func learningProgress() throws -> [LearningProgress] {
        try query("SELECT topic, step_index, completed, updated_at FROM learning_progress ORDER BY updated_at DESC").compactMap { row in
            guard row.count >= 4, let step = Int(row[1]) else { return nil }
            return LearningProgress(topic: row[0], stepIndex: step, completed: row[2] == "1", updatedAt: row[3])
        }
    }

    func resetLearningProgress(topic: String) throws {
        try execute("DELETE FROM learning_progress WHERE topic=?", [topic.words])
    }

    // MARK: - Export
    func exportSnapshotJSON() throws -> Data {
        let payload: [String: Any] = [
            "notes": try notes().map(\.text),
            "projects": try projects().map { ["alias": $0.alias, "path": $0.path] },
            "aliases": try aliases().map { ["phrase": $0.phrase, "command": $0.command, "language": $0.language] },
            "preferences": try allPreferences(),
            "learningProgress": try learningProgress().map { ["topic": $0.topic, "step": $0.stepIndex, "completed": $0.completed] }
        ]
        return try JSONSerialization.data(withJSONObject: payload, options: [.prettyPrinted, .sortedKeys])
    }
}
