import AppKit
import Foundation

let task = Process()
let resources = Bundle.main.resourceURL!
task.executableURL = URL(fileURLWithPath: "/usr/bin/arch")
task.arguments = ["-arm64", "/usr/bin/python3", resources.appendingPathComponent("studio.py").path]
task.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser
var environment = ProcessInfo.processInfo.environment
environment["PYTHONDONTWRITEBYTECODE"] = "1"
task.environment = environment
task.standardInput = FileHandle.nullDevice
task.standardOutput = FileHandle.nullDevice
task.standardError = FileHandle.nullDevice
do { try task.run() } catch {
    let alert = NSAlert()
    alert.messageText = "无法启动录制台"
    alert.informativeText = error.localizedDescription
    alert.runModal()
}
