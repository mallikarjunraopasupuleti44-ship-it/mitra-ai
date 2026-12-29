import Foundation

/// A proposed edit can only target an explicitly selected, unchanged project file.
struct Revision {
    let root:URL
    let file:URL
    let before:String
    let after:String
    var summary:String {
        let original = before.split(separator:"\n",omittingEmptySubsequences:false)
        let revised = after.split(separator:"\n",omittingEmptySubsequences:false)
        let delta = revised.difference(from:original)
        return delta.map { change in
            switch change {
            case .remove(let line,let text,_):return "− \(line+1)  \(text)"
            case .insert(let line,let text,_):return "+ \(line+1)  \(text)"
            }
        }.joined(separator:"\n")
    }
    func apply() throws -> Revision {
        guard !before.isEmpty,!after.clean.isEmpty,after != before,after.count <= 8000,!after.contains("\0"),
              try Workspace.read(file,root) == before else {
            throw Problem("No change made. The file changed, or the proposed edit is invalid.")
        }
        let attr = try FileManager.default.attributesOfItem(atPath:file.path)
        guard (attr[.referenceCount] as? NSNumber)?.intValue == 1,
              let mode = (attr[.posixPermissions] as? NSNumber)?.intValue,mode & 0o111 == 0 else {
            throw Problem("Executable and hard-linked files cannot be edited.")
        }
        try Data(after.utf8).write(to:file,options:.atomic)
        try FileManager.default.setAttributes([.posixPermissions:mode],ofItemAtPath:file.path)
        guard try Workspace.read(file,root) == after else {throw Problem("Could not verify saved contents. Inspect the file.")}
        return Revision(root:root,file:file,before:after,after:before)
    }
    static func proposal(_ raw:String) throws -> String {
        let parts = raw.components(separatedBy:"```")
        guard parts.count == 3,let split = parts[1].firstIndex(of:"\n") else {throw Problem("No complete code block was generated. The file was left unchanged.")}
        return String(parts[1][parts[1].index(after:split)...])
    }
}
