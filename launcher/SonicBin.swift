// Sonic Bin: a menu-bar launcher for the live set (built by launcher/build.sh).
//
// Opening the app starts sonic-bin in the background (no Terminal window) and its habitat page opens.
// Closing the page leaves it playing. In the menu bar, four small bars move with the drone, pad,
// texture and accents (flat when paused, dimmed when stopped). The menu shows what is playing with
// + and − for each part, Save this four, Pause / Play and a volume slider, then Open page,
// Stop / Start, Show log and Quit (which also stops sonic-bin). Its output goes to logs/launcher.log.
//
// It talks to sonic-bin the way the habitat page does: the /stream of snapshots, POST /verdict for
// votes, POST / for commands (play_toggle, save, volume). Everything stays on this Mac (127.0.0.1).

import AppKit

let ROLES = ["drone", "pad", "texture", "accents"]
let ROLE_COLOURS: [String: NSColor] = [            // the habitat page's colours
    "drone": NSColor(red: 0.91, green: 0.77, blue: 0.62, alpha: 1),
    "pad": NSColor(red: 0.79, green: 0.72, blue: 0.90, alpha: 1),
    "texture": NSColor(red: 0.68, green: 0.81, blue: 0.72, alpha: 1),
    "accents": NSColor(red: 0.66, green: 0.78, blue: 0.90, alpha: 1),
]

// MARK: - what sonic-bin is doing, from its stream

struct Part { var id = ""; var state = ""; var silent: String? = nil }

struct LiveState {
    var connected = false
    var playing = false
    var volume = 1.0
    var meters: [String: Double] = [:]
    var parts: [String: Part] = [:]
    var world = "ambient"
    var chord = ""
}

/// Reads sonic-bin's /stream (server-sent events) and keeps the latest snapshot.
final class Live: NSObject, URLSessionDataDelegate {
    var base = "http://127.0.0.1:8765"
    var state = LiveState()
    var onChange: (() -> Void)?
    private var session: URLSession!
    private var task: URLSessionDataTask?
    private var buffer = Data()

    override init() {
        super.init()
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 30
        session = URLSession(configuration: cfg, delegate: self, delegateQueue: OperationQueue())
    }

    func connect() {
        guard task == nil, let url = URL(string: base + "/stream") else { return }
        buffer = Data()
        task = session.dataTask(with: url)
        task?.resume()
    }

    func disconnect() {
        task?.cancel()
        task = nil
        DispatchQueue.main.async { self.state.connected = false; self.onChange?() }
    }

    func urlSession(_ s: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        buffer.append(data)
        let sep = Data("\n\n".utf8)
        while let r = buffer.range(of: sep) {
            let chunk = buffer.subdata(in: buffer.startIndex..<r.lowerBound)
            buffer.removeSubrange(buffer.startIndex..<r.upperBound)
            handle(String(decoding: chunk, as: UTF8.self))
        }
    }

    func urlSession(_ s: URLSession, task t: URLSessionTask, didCompleteWithError error: Error?) {
        DispatchQueue.main.async {
            if t === self.task { self.task = nil }
            self.state.connected = false
            self.onChange?()
        }
    }

    private func handle(_ event: String) {
        var name = "", data = ""
        for line in event.split(separator: "\n") {
            if line.hasPrefix("event: ") { name = String(line.dropFirst(7)) }
            else if line.hasPrefix("data: ") { data += line.dropFirst(6) }
        }
        guard name == "snap", let d = try? JSONSerialization.jsonObject(with: Data(data.utf8)) as? [String: Any]
        else { return }
        var s = LiveState()
        s.connected = true
        s.playing = d["playing"] as? Bool ?? false
        s.volume = d["volume"] as? Double ?? 1
        s.meters = (d["meters"] as? [String: Any] ?? [:]).compactMapValues { ($0 as? NSNumber)?.doubleValue }
        if let v = d["nodes"] as? [String: Any] {
            s.world = v["style"] as? String ?? "ambient"
            if let c = v["chord"] { s.chord = Live.words(c) }
            for (role, any) in v["nodes"] as? [String: Any] ?? [:] {
                guard let n = any as? [String: Any] else { continue }
                s.parts[role] = Part(id: n["id"] as? String ?? "", state: n["state"] as? String ?? "",
                                     silent: n["silent"] as? String)
            }
        }
        DispatchQueue.main.async { self.state = s; self.onChange?() }
    }

    static func words(_ c: Any) -> String {
        if let s = c as? String { return s }
        if let a = c as? [Any], a.count >= 3 { return "\(a[1]) \(a[2])" }   // [step, numeral, mode] → "I ionian", as the page shows it
        if let d = c as? [String: Any], let n = d["name"] as? String { return n }
        return ""
    }

    // MARK: sending

    func post(_ path: String, _ body: [String: Any], done: ((Int, [String: Any]?) -> Void)? = nil) {
        guard let url = URL(string: base + path) else { return }
        var r = URLRequest(url: url)
        r.httpMethod = "POST"
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.setValue("1", forHTTPHeaderField: "X-Sonicbin")
        r.httpBody = try? JSONSerialization.data(withJSONObject: body)
        URLSession.shared.dataTask(with: r) { data, resp, _ in
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            DispatchQueue.main.async { done?(code, json) }
        }.resume()
    }

    func command(_ cmd: String, value: Double? = nil) {
        var b: [String: Any] = ["cmd": cmd]
        if let v = value { b["value"] = v }
        post("/", b)
    }
}

// MARK: - the menu-bar icon: four bars that move with the four parts

final class Bars {
    private var shown: [Double] = [0, 0, 0, 0]
    private var drawn: [Double] = [-1, -1, -1, -1]

    /// Eases each bar towards its part's level; returns an image only when it visibly changed.
    func step(_ live: LiveState, running: Bool, still: Bool) -> NSImage? {
        for (i, role) in ROLES.enumerated() {
            var target = 0.0
            if running && live.connected && live.playing {
                target = min(1, (live.meters[role] ?? 0).squareRoot() * 1.15)
            }
            if still { shown[i] = target; continue }
            let k = target > shown[i] ? 0.45 : 0.12           // quick to rise, slow to fall, like breath
            shown[i] += (target - shown[i]) * k
        }
        if zip(shown, drawn).allSatisfy({ abs($0 - $1) < 0.015 }) { return nil }
        drawn = shown
        return Bars.image(shown)
    }

    static func image(_ levels: [Double]) -> NSImage {
        let img = NSImage(size: NSSize(width: 18, height: 18), flipped: false) { rect in
            let w: CGFloat = 2.6, gap: CGFloat = 1.7
            let total = 4 * w + 3 * gap
            var x = (rect.width - total) / 2
            NSColor.black.setFill()
            for l in levels {
                let h = 2.6 + CGFloat(l) * 11.4                 // never under a dot, at most 14 pt
                let bar = NSRect(x: x, y: (rect.height - h) / 2, width: w, height: h)
                NSBezierPath(roundedRect: bar, xRadius: w / 2, yRadius: w / 2).fill()
                x += w + gap
            }
            return true
        }
        img.isTemplate = true
        img.accessibilityDescription = "sonic-bin"
        return img
    }
}

// MARK: - menu rows with controls (they don't close the menu)

final class PartRow: NSView {
    let role: String
    let name = NSTextField(labelWithString: "")
    let info = NSTextField(labelWithString: "")
    let minus = NSButton(title: "−", target: nil, action: nil)
    let plus = NSButton(title: "+", target: nil, action: nil)
    var onVote: ((String, Int) -> Void)?
    private var flashUntil = Date.distantPast

    init(role: String) {
        self.role = role
        super.init(frame: NSRect(x: 0, y: 0, width: 290, height: 26))
        let dot = NSView(frame: NSRect(x: 16, y: 9, width: 8, height: 8))
        dot.wantsLayer = true
        dot.layer?.cornerRadius = 4
        dot.layer?.backgroundColor = ROLE_COLOURS[role]?.cgColor
        addSubview(dot)
        name.frame = NSRect(x: 32, y: 4, width: 70, height: 18)
        name.stringValue = role
        name.font = .menuFont(ofSize: 0)
        addSubview(name)
        info.frame = NSRect(x: 100, y: 5, width: 120, height: 16)
        info.font = .monospacedDigitSystemFont(ofSize: 11, weight: .regular)
        info.textColor = .secondaryLabelColor
        info.lineBreakMode = .byTruncatingTail
        addSubview(info)
        for (b, x, v) in [(minus, 222, -1), (plus, 254, 1)] {
            b.frame = NSRect(x: CGFloat(x), y: 2, width: 28, height: 22)
            b.bezelStyle = .inline
            b.font = .systemFont(ofSize: 13, weight: .semibold)
            b.tag = v
            b.target = self
            b.action = #selector(vote(_:))
            b.setAccessibilityLabel(v > 0 ? "more like this \(role)" : "less like this \(role)")
            addSubview(b)
        }
    }
    required init?(coder: NSCoder) { fatalError() }

    @objc func vote(_ b: NSButton) { onVote?(role, b.tag) }

    func show(_ p: Part?, connected: Bool) {
        if Date() < flashUntil { return }
        let heard = connected && p != nil && p!.silent == nil && !(p!.id.isEmpty)
        info.stringValue = !connected ? "" : p == nil ? "–" : p!.silent != nil ? "not heard" :
            p!.state == "playing" ? p!.id : "\(p!.id) · \(p!.state)"
        minus.isEnabled = heard
        plus.isEnabled = heard
        name.textColor = heard ? .labelColor : .tertiaryLabelColor
    }

    func flash(_ s: String) {
        info.stringValue = s
        flashUntil = Date().addingTimeInterval(2.5)
    }
}

final class VolumeRow: NSView {
    let slider = NSSlider(value: 1, minValue: 0, maxValue: 1, target: nil, action: nil)
    var onChange: ((Double) -> Void)?
    private var lastSent = Date.distantPast

    init() {
        super.init(frame: NSRect(x: 0, y: 0, width: 290, height: 28))
        let low = NSImageView(frame: NSRect(x: 14, y: 6, width: 16, height: 16))
        low.image = NSImage(systemSymbolName: "speaker.fill", accessibilityDescription: nil)
        low.contentTintColor = .secondaryLabelColor
        addSubview(low)
        slider.frame = NSRect(x: 36, y: 4, width: 214, height: 20)
        slider.isContinuous = true
        slider.target = self
        slider.action = #selector(moved)
        slider.setAccessibilityLabel("volume")
        addSubview(slider)
        let high = NSImageView(frame: NSRect(x: 256, y: 6, width: 20, height: 16))
        high.image = NSImage(systemSymbolName: "speaker.wave.3.fill", accessibilityDescription: nil)
        high.contentTintColor = .secondaryLabelColor
        addSubview(high)
    }
    required init?(coder: NSCoder) { fatalError() }

    @objc func moved() {
        let end = NSApp.currentEvent?.type == .leftMouseUp
        if end || Date().timeIntervalSince(lastSent) > 0.05 {      // the bus ramps each change over 50 ms
            lastSent = Date()
            onChange?(slider.doubleValue)
        }
    }
}

// MARK: - the app

final class Launcher: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let repo: String = Bundle.main.object(forInfoDictionaryKey: "SonicBinRepo") as? String ?? ""
    var item: NSStatusItem!
    var process: Process?          // the sonic-bin this launcher started
    var outside: Int32 = 0         // the pid of one started elsewhere (Terminal or the .command), if any
    var pageURL = "http://127.0.0.1:8765/"
    var note = ""                  // a line for the menu when sonic-bin stopped on its own
    var stopping = false
    let live = Live()
    let bars = Bars()
    var rows: [String: PartRow] = [:]
    let volume = VolumeRow()
    var head: NSMenuItem?
    var playItem: NSMenuItem?
    var menuOpen = false
    var sigterm: DispatchSourceSignal?

    var logPath: String { repo + "/logs/launcher.log" }
    var running: Bool { (process?.isRunning ?? false) || outside != 0 }
    var still: Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }

    func applicationDidFinishLaunching(_ n: Notification) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        item.button?.image = Bars.image([0, 0, 0, 0])
        let m = NSMenu()
        m.delegate = self
        item.menu = m
        for r in ROLES {
            let row = PartRow(role: r)
            row.onVote = { [weak self] role, v in self?.vote(role, v) }
            rows[r] = row
        }
        volume.onChange = { [weak self] v in self?.live.command("volume", value: v) }
        live.onChange = { [weak self] in self?.liveChanged() }
        let t = Timer(timeInterval: 1.0 / 15, repeats: true) { [weak self] _ in self?.tick() }
        RunLoop.main.add(t, forMode: .common)                  // keeps moving while the menu is open
        signal(SIGTERM, SIG_IGN)                               // a quit from outside (kill, logout) stops sonic-bin too
        let term = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        term.setEventHandler { NSApp.terminate(nil) }
        term.resume()
        sigterm = term
        let k = Timer(timeInterval: 2, repeats: true) { [weak self] _ in self?.keepConnected() }
        RunLoop.main.add(k, forMode: .common)
        start()
        if let path = ProcessInfo.processInfo.environment["SONICBIN_SNAPSHOT"] {      // tests: draw the menu's rows
            DispatchQueue.main.asyncAfter(deadline: .now() + 8) { self.snapshot(to: path) }
        }
    }

    /// Draws the live rows (the four parts and the volume) and the icon into a PNG, without opening the menu.
    func snapshot(to path: String) {
        updateMenu()
        let w: CGFloat = 290, views: [NSView] = ROLES.compactMap { rows[$0] } + [volume]
        let h = views.reduce(CGFloat(30)) { $0 + $1.frame.height }
        let box = NSView(frame: NSRect(x: 0, y: 0, width: w, height: h))
        box.appearance = NSAppearance(named: .darkAqua)
        box.wantsLayer = true
        box.layer?.backgroundColor = NSColor(white: 0.16, alpha: 1).cgColor
        var y = h - 30
        let icon = NSImageView(frame: NSRect(x: 12, y: y + 6, width: 18, height: 18))
        icon.image = item.button?.image
        icon.contentTintColor = .white
        box.addSubview(icon)
        let title = NSTextField(labelWithString: head?.title ?? live.state.chord)
        title.frame = NSRect(x: 36, y: y + 6, width: w - 40, height: 18)
        box.addSubview(title)
        for v in views {
            y -= v.frame.height
            v.frame.origin = NSPoint(x: 0, y: y)
            box.addSubview(v)
        }
        box.layoutSubtreeIfNeeded()
        if let rep = box.bitmapImageRepForCachingDisplay(in: box.bounds) {
            box.cacheDisplay(in: box.bounds, to: rep)
            try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
        }
    }

    // Opening the app again (Spotlight, Finder, Launchpad): start it if stopped, otherwise show the page.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if running { openPage() } else { start() }
        return false
    }

    func applicationWillTerminate(_ n: Notification) { stopSonicBin(wait: true) }

    // MARK: live

    func keepConnected() {
        if running { live.connect() } else if live.state.connected { live.disconnect() }
    }

    func tick() {
        if let img = bars.step(live.state, running: running, still: still) { item.button?.image = img }
        item.button?.appearsDisabled = !running
    }

    func liveChanged() {
        if menuOpen { updateMenu() }
    }

    func vote(_ role: String, _ v: Int) {
        guard let p = live.state.parts[role], !p.id.isEmpty else { return }
        rows[role]?.flash("sending…")
        live.post("/verdict", ["role": role, "world": live.state.world, "id": p.id, "vote": v]) { [weak self] code, json in
            let id = json?["id"] as? String ?? p.id
            if code == 200 {
                self?.rows[role]?.flash("\(v > 0 ? "+1" : "−1") \(id)")
            } else {
                self?.rows[role]?.flash(code == 0 ? "not answering" : "not kept")
            }
        }
    }

    // MARK: the menu

    func menuWillOpen(_ m: NSMenu) {
        menuOpen = true
        build(m)
    }

    func menuDidClose(_ m: NSMenu) { menuOpen = false }

    func build(_ m: NSMenu) {
        m.removeAllItems()
        let h = NSMenuItem(title: "", action: nil, keyEquivalent: "")
        h.isEnabled = false
        head = h
        m.addItem(h)
        if running {
            m.addItem(.separator())
            for r in ROLES {
                let i = NSMenuItem()
                i.view = rows[r]
                m.addItem(i)
            }
            add(m, "Save this four", #selector(save))
            m.addItem(.separator())
            playItem = add(m, "Pause", #selector(playToggle))
            let v = NSMenuItem()
            v.view = volume
            m.addItem(v)
        }
        m.addItem(.separator())
        add(m, "Open page", #selector(openPage), enabled: running)
        add(m, running ? "Stop sonic-bin" : "Start sonic-bin", running ? #selector(stop) : #selector(start))
        add(m, "Show log", #selector(showLog))
        m.addItem(.separator())
        add(m, "Quit", #selector(quit))
        updateMenu()
    }

    func updateMenu() {
        let s = live.state
        var line: String
        if !running { line = note.isEmpty ? "sonic-bin is stopped" : note }
        else if !s.connected { line = "sonic-bin is starting…" }
        else { line = "sonic-bin is \(s.playing ? "playing" : "paused")" + (s.chord.isEmpty ? "" : " · \(s.chord)") }
        if head == nil { head = NSMenuItem(title: "", action: nil, keyEquivalent: "") }
        head?.title = line
        for r in ROLES { rows[r]?.show(s.parts[r], connected: s.connected) }
        playItem?.title = s.playing ? "Pause" : "Play"
        playItem?.isEnabled = s.connected
        volume.slider.isEnabled = s.connected
        if s.connected && NSApp.currentEvent?.type != .leftMouseDragged { volume.slider.doubleValue = s.volume }
    }

    @discardableResult
    func add(_ m: NSMenu, _ title: String, _ sel: Selector, enabled: Bool = true) -> NSMenuItem {
        let i = NSMenuItem(title: title, action: enabled ? sel : nil, keyEquivalent: "")
        i.target = self
        i.isEnabled = enabled
        m.addItem(i)
        return i
    }

    // MARK: actions

    @objc func playToggle() { live.command("play_toggle") }
    @objc func save() { live.command("save") }

    @objc func start() {
        guard !running else { return }
        note = ""
        if let pid = runningElsewhere() {          // never two sets at once: use the one already playing
            outside = pid
            live.connect()
            openPage()
            watchOutside()
            return
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: repo + "/.venv/bin/python")
        let extra = (ProcessInfo.processInfo.environment["SONICBIN_EXTRA"] ?? "").split(separator: " ").map(String.init)
        p.arguments = [repo + "/run.py", "nodes", "--keep-playing"] + extra     // SONICBIN_EXTRA: for testing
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
            if let s = String(data: data, encoding: .utf8), let r = s.range(of: "habitat: ") {
                let url = String(s[r.upperBound...].prefix { !$0.isWhitespace })
                DispatchQueue.main.async {
                    self?.pageURL = url
                    self?.live.base = url.hasSuffix("/") ? String(url.dropLast()) : url
                    self?.live.connect()
                }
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
                self.live.disconnect()
            }
        }
        do {
            try p.run()
            process = p
        } catch {
            note = "sonic-bin could not start (see the log)"
            log?.write("launcher: could not start: \(error)\n".data(using: .utf8)!)
        }
    }

    @objc func stop() { stopSonicBin(wait: false) }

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
        live.disconnect()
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
            if kill(self.outside, 0) != 0 { self.outside = 0; self.live.disconnect() } else { self.watchOutside() }
        }
    }
}

let app = NSApplication.shared
let delegate = Launcher()
app.delegate = delegate
app.setActivationPolicy(.accessory)     // menu bar only: no Dock icon, no window
app.run()
