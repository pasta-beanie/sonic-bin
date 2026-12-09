// Sonic Bin: a menu-bar launcher for the live set (built by launcher/build.sh).
//
// Opening the app starts sonic-bin in the background (no Terminal window) and its habitat page opens.
// Closing the page leaves it playing. The waveform in the menu bar has Open page, Stop / Start,
// Show log and Quit (which also stops sonic-bin). Its output goes to logs/launcher.log.

import AppKit

final class Launcher: NSObject, NSApplicationDelegate {
    let repo: String = Bundle.main.object(forInfoDictionaryKey: "SonicBinRepo") as? String ?? ""
    var item: NSStatusItem!
    var process: Process?          // the sonic-bin this launcher started
    var outside: Int32 = 0         // the pid of one started elsewhere (Terminal or the .command), if any
    var pageURL = "http://127.0.0.1:8765/"
    var note = ""                  // a line for the menu when sonic-bin stopped on its own
    var stopping = false

    var logPath: String { repo + "/logs/launcher.log" }
    var running: Bool { (process?.isRunning ?? false) || outside != 0 }

    func applicationDidFinishLaunching(_ n: Notification) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        start()
        refresh()
    }

    // Opening the app again (Spotlight, Finder, Launchpad): start it if stopped, otherwise show the page.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if running { openPage() } else { start() }
        return false
    }

    func applicationWillTerminate(_ n: Notification) { stopSonicBin(wait: true) }

    // MARK: the menu

    func refresh() {
        let img = NSImage(systemSymbolName: "waveform", accessibilityDescription: "sonic-bin")
        img?.isTemplate = true
        item.button?.image = img
        item.button?.appearsDisabled = !running
        let m = NSMenu()
        let head = NSMenuItem(title: running ? "sonic-bin is playing" : (note.isEmpty ? "sonic-bin is stopped" : note),
                              action: nil, keyEquivalent: "")
        head.isEnabled = false
        m.addItem(head)
        m.addItem(.separator())
        add(m, "Open page", #selector(openPage), enabled: running)
        add(m, running ? "Stop sonic-bin" : "Start sonic-bin", running ? #selector(stop) : #selector(start))
        add(m, "Show log", #selector(showLog))
        m.addItem(.separator())
        add(m, "Quit", #selector(quit))
        item.menu = m
    }

    func add(_ m: NSMenu, _ title: String, _ sel: Selector, enabled: Bool = true) {
        let i = NSMenuItem(title: title, action: enabled ? sel : nil, keyEquivalent: "")
        i.target = self
        i.isEnabled = enabled
        m.addItem(i)
    }

    // MARK: actions

    @objc func start() {
        guard !running else { return }
        note = ""
        if let pid = runningElsewhere() {          // never two sets at once: use the one already playing
            outside = pid
            refresh()
            openPage()
            watchOutside()
            return
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: repo + "/.venv/bin/python")
        let extra = (ProcessInfo.processInfo.environment["SONICBIN_EXTRA"] ?? "").split(separator: " ").map(String.init)
        p.arguments = [repo + "/run.py", "nodes", "--keep-playing"] + extra     // SONICBIN_EXTRA: for testing (--device none)
        p.currentDirectoryURL = URL(fileURLWithPath: repo)
        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        p.environment = env
        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = pipe
        p.standardInput = FileHandle.nullDevice
        FileManager.default.createFile(atPath: logPath, contents: nil)   // a fresh log for each set
        let log = FileHandle(forWritingAtPath: logPath)
        pipe.fileHandleForReading.readabilityHandler = { [weak self] h in
            let data = h.availableData
            guard !data.isEmpty else { return }
            log?.write(data)
            if let s = String(data: data, encoding: .utf8),
               let r = s.range(of: "habitat: ") {
                let url = s[r.upperBound...].prefix { !$0.isWhitespace }
                DispatchQueue.main.async { self?.pageURL = String(url) }
            }
        }
        p.terminationHandler = { [weak self] proc in
            DispatchQueue.main.async {
                guard let self = self else { return }
                pipe.fileHandleForReading.readabilityHandler = nil
                try? log?.close()
                if !self.stopping && proc.terminationStatus != 0 {
                    self.note = "sonic-bin stopped (see the log)"
                }
                self.stopping = false
                self.process = nil
                self.refresh()
            }
        }
        do {
            try p.run()
            process = p
        } catch {
            note = "sonic-bin could not start (see the log)"
            log?.write("launcher: could not start: \(error)\n".data(using: .utf8)!)
        }
        refresh()
    }

    @objc func stop() {
        stopSonicBin(wait: false)
        refresh()
    }

    @objc func openPage() {
        if let u = URL(string: pageURL) { NSWorkspace.shared.open(u) }
    }

    @objc func showLog() {
        NSWorkspace.shared.open(URL(fileURLWithPath: logPath))
    }

    @objc func quit() { NSApp.terminate(nil) }

    // MARK: stopping

    // A polite stop (SIGTERM): sonic-bin fades out and closes as it does on Esc; forced after 8 s.
    func stopSonicBin(wait: Bool) {
        if let p = process, p.isRunning {
            stopping = true
            p.terminate()
            let pid = p.processIdentifier
            if wait {
                p.waitUntilExit()
            } else {
                DispatchQueue.global().asyncAfter(deadline: .now() + 8) {
                    if p.isRunning { kill(pid, SIGKILL) }
                }
            }
        }
        if outside != 0 {
            kill(outside, SIGTERM)
            outside = 0
        }
    }

    // A set started from Terminal or Sonic Bin.command: found by its command line.
    func runningElsewhere() -> Int32? {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/pgrep")
        p.arguments = ["-if", "^[^ ]*/python[0-9.]* [^ ]*run\\.py( |$)"]   // a Python running run.py, nothing else
        let out = Pipe()
        p.standardOutput = out
        try? p.run()
        p.waitUntilExit()
        let s = String(data: out.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        return s.split(separator: "\n").compactMap { Int32($0) }.first
    }

    func watchOutside() {
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self] in
            guard let self = self, self.outside != 0 else { return }
            if kill(self.outside, 0) != 0 { self.outside = 0; self.refresh() } else { self.watchOutside() }
        }
    }
}

let app = NSApplication.shared
let delegate = Launcher()
app.delegate = delegate
app.setActivationPolicy(.accessory)     // menu bar only: no Dock icon, no window
app.run()
