// Sonic Bin: a menu-bar launcher for the live set (built by launcher/build.sh).
//
// Opening the app starts sonic-bin in the background (no Terminal window) and its habitat page opens.
// Closing the page leaves it playing. In the menu bar, four small bars move with the drone, pad,
// texture and accents (flat when paused, dimmed when stopped). The menu shows what is playing with
// + and − for each part, Save this four, Pause / Play and a volume slider, then Open page,
// Stop / Start, Show log and Quit (which also stops sonic-bin). Its output goes to logs/launcher.log.
//
// sonic-bin's page server is the one source of truth: a set is running when one answers on its
// ports with a snapshot, whoever started it (this app, Terminal or Sonic Bin.command), and Stop is
// the page's own "quit" command, so there is never a second set and every stop fades out like Esc.
// It talks to sonic-bin the way the habitat page does: GET /stream for snapshots, POST /verdict for
// votes, POST /cmd for commands. Everything stays on this Mac (127.0.0.1).

import AppKit

let ROLES = ["drone", "pad", "texture", "accents"]
let ROLE_COLOURS: [String: NSColor] = [            // the habitat page's colours (web/ambient.html HUE)
    "drone": NSColor(red: 0.91, green: 0.77, blue: 0.62, alpha: 1),
    "pad": NSColor(red: 0.79, green: 0.72, blue: 0.90, alpha: 1),
    "texture": NSColor(red: 0.68, green: 0.81, blue: 0.72, alpha: 1),
    "accents": NSColor(red: 0.66, green: 0.78, blue: 0.90, alpha: 1),
]

// MARK: - what sonic-bin is doing

struct Part { var id = ""; var state = ""; var silent: String? = nil }

/// One snapshot from the /stream.
struct LiveState {
    var playing = false
    var volume = 1.0
    var meters: [String: Double] = [:]
    var parts: [String: Part] = [:]
    var world = "ambient"
    var chord = ""
}

/// Where the set is, as the app sees it. Everything in the menu and the icon reads from this.
enum Phase {
    case stopped(note: String)     // note: why it stopped on its own, if it did
    case starting                  // looking for the page server (a set just started, or the stream dropped)
    case live(LiveState)
    case stopping

    var snapshot: LiveState? { if case .live(let s) = self { return s } else { return nil } }
    var isStopped: Bool { if case .stopped = self { return true } else { return false } }
    var isActive: Bool { if case .starting = self { return true } else { return snapshot != nil } }
}

/// sonic-bin's page server: finds it, reads its /stream (server-sent events), sends commands.
/// Its callbacks arrive on the main thread.
final class Live: NSObject, URLSessionDataDelegate {
    static let ports = 8765...8774          // the page's port and the nine it may move to (web/bridge.py)
    private(set) var base = ""              // e.g. http://127.0.0.1:8765
    var onSnap: ((LiveState) -> Void)?
    var onEnd: (() -> Void)?                // the stream ended by itself (not by disconnect())
    private var session: URLSession!
    private var task: URLSessionDataTask?
    private var buffer = Data()

    override init() {
        super.init()
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 30  // the server sends a keep-alive every 10 s
        session = URLSession(configuration: cfg, delegate: self, delegateQueue: .main)
    }

    var pageURL: URL? { URL(string: base + "/") }

    /// The first port where a sonic-bin set answers with a snapshot, or nil.
    static func find() async -> String? {
        for port in ports {
            let base = "http://127.0.0.1:\(port)"
            if await answers(base) { return base }
        }
        return nil
    }

    private static func answers(_ base: String) async -> Bool {
        var r = URLRequest(url: URL(string: base + "/stream")!)
        r.timeoutInterval = 1
        do {
            let (bytes, resp) = try await URLSession.shared.bytes(for: r)
            guard (resp as? HTTPURLResponse)?.statusCode == 200 else { return false }
            for try await line in bytes.lines { return line == "event: snap" }   // a live set says this first
        } catch {}
        return false
    }

    func connect(to base: String) {
        disconnect()
        self.base = base
        buffer = Data()
        task = session.dataTask(with: URL(string: base + "/stream")!)
        task?.resume()
    }

    func disconnect() {
        let t = task
        task = nil                          // so its end isn't reported
        t?.cancel()
    }

    func urlSession(_ s: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard dataTask === task else { return }
        buffer.append(data)
        let sep = Data("\n\n".utf8)
        while let r = buffer.range(of: sep) {
            let chunk = buffer.subdata(in: buffer.startIndex..<r.lowerBound)
            buffer.removeSubrange(buffer.startIndex..<r.upperBound)
            if let snap = Live.snapshot(String(decoding: chunk, as: UTF8.self)) { onSnap?(snap) }
        }
    }

    func urlSession(_ s: URLSession, task t: URLSessionTask, didCompleteWithError error: Error?) {
        guard t === task else { return }
        task = nil
        onEnd?()
    }

    /// One server-sent event, if it is a snapshot.
    static func snapshot(_ event: String) -> LiveState? {
        var name = "", data = ""
        for line in event.split(separator: "\n") {
            if line.hasPrefix("event: ") { name = String(line.dropFirst(7)) }
            else if line.hasPrefix("data: ") { data += line.dropFirst(6) }
        }
        guard name == "snap", let d = try? JSONSerialization.jsonObject(with: Data(data.utf8)) as? [String: Any]
        else { return nil }
        var s = LiveState()
        s.playing = d["playing"] as? Bool ?? false
        s.volume = d["volume"] as? Double ?? 1
        s.meters = (d["meters"] as? [String: Any] ?? [:]).compactMapValues { ($0 as? NSNumber)?.doubleValue }
        if let v = d["nodes"] as? [String: Any] {
            s.world = v["style"] as? String ?? "ambient"
            if let c = v["chord"] { s.chord = words(c) }
            for (role, any) in v["nodes"] as? [String: Any] ?? [:] {
                guard let n = any as? [String: Any] else { continue }
                s.parts[role] = Part(id: n["id"] as? String ?? "", state: n["state"] as? String ?? "",
                                     silent: n["silent"] as? String)
            }
        }
        return s
    }

    static func words(_ c: Any) -> String {
        if let s = c as? String { return s }
        if let a = c as? [Any], a.count >= 3 { return "\(a[1]) \(a[2])" }   // [step, numeral, mode] → "I ionian", as the page shows it
        if let d = c as? [String: Any], let n = d["name"] as? String { return n }
        return ""
    }

    // MARK: sending

    private func request(_ path: String, _ body: [String: Any], timeout: TimeInterval = 5) -> URLRequest {
        var r = URLRequest(url: URL(string: base + path)!)
        r.httpMethod = "POST"
        r.timeoutInterval = timeout
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.setValue("1", forHTTPHeaderField: "X-Sonicbin")
        r.httpBody = try? JSONSerialization.data(withJSONObject: body)
        return r
    }

    /// Sends; `done` gets the status (0: no answer) and the JSON answer, on the main thread.
    func post(_ path: String, _ body: [String: Any], done: ((Int, [String: Any]?) -> Void)? = nil) {
        guard !base.isEmpty else { done?(0, nil); return }
        URLSession.shared.dataTask(with: request(path, body)) { data, resp, _ in
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            DispatchQueue.main.async { done?(code, json) }
        }.resume()
    }

    func command(_ cmd: String, value: Double? = nil, done: ((Bool) -> Void)? = nil) {
        var b: [String: Any] = ["cmd": cmd]
        if let v = value { b["value"] = v }
        post("/cmd", b) { code, _ in done?(code == 204) }
    }

    /// For the app's last moments: sends a command and waits (at most `timeout`) for the answer.
    func commandNow(_ cmd: String, timeout: TimeInterval = 2) -> Bool {
        guard !base.isEmpty else { return false }
        let sent = DispatchSemaphore(value: 0)
        var ok = false
        URLSession.shared.dataTask(with: request("/cmd", ["cmd": cmd], timeout: timeout)) { _, resp, _ in
            ok = (resp as? HTTPURLResponse)?.statusCode == 204
            sent.signal()
        }.resume()
        _ = sent.wait(timeout: .now() + timeout)
        return ok
    }
}

// MARK: - the menu-bar icon: four bars that move with the four parts

final class Bars {
    private var shown: [Double] = [0, 0, 0, 0]
    private var drawn: [Double] = [-1, -1, -1, -1]

    /// Eases each bar towards its part's level (empty meters: flat); returns an image only when it visibly changed.
    func step(_ meters: [String: Double], still: Bool) -> NSImage? {
        for (i, role) in ROLES.enumerated() {
            let target = min(1, (meters[role] ?? 0).squareRoot() * 1.15)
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

    /// The part as the latest snapshot has it (nil snapshot: no set to show).
    func show(_ snap: LiveState?) {
        if Date() < flashUntil { return }
        let text: String, heard: Bool
        switch (snap, snap?.parts[role]) {
        case (nil, _):
            (text, heard) = ("", false)
        case (_, nil):
            (text, heard) = ("–", false)
        case (_, let p?) where p.silent != nil:
            (text, heard) = ("not heard", false)
        case (_, let p?):
            (text, heard) = (p.state == "playing" ? p.id : "\(p.id) · \(p.state)", !p.id.isEmpty)
        }
        info.stringValue = text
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

    func show(_ snap: LiveState?) {
        slider.isEnabled = snap != nil
        if let s = snap, NSApp.currentEvent?.type != .leftMouseDragged { slider.doubleValue = s.volume }
    }
}

// MARK: - the set this app started (its process and its log)

/// A sonic-bin set started by this app: `run.py nodes --keep-playing`, its output in the log.
final class OwnSet {
    let process = Process()
    var onExit: ((Int32) -> Void)?           // its exit status, on the main thread

    init(repo: String, log logPath: String) {
        let extra = (ProcessInfo.processInfo.environment["SONICBIN_EXTRA"] ?? "").split(separator: " ").map(String.init)
        process.executableURL = URL(fileURLWithPath: repo + "/.venv/bin/python")
        process.arguments = [repo + "/run.py", "nodes", "--keep-playing"] + extra     // SONICBIN_EXTRA: for testing
        process.currentDirectoryURL = URL(fileURLWithPath: repo)
        process.environment = ProcessInfo.processInfo.environment.merging(["PYTHONUNBUFFERED": "1"]) { $1 }
        process.standardInput = FileHandle.nullDevice
        FileManager.default.createFile(atPath: logPath, contents: nil)   // a fresh log for each set
        let log = FileHandle(forWritingAtPath: logPath)
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { h in log?.write(h.availableData) }
        process.terminationHandler = { [weak self] p in
            DispatchQueue.main.async {
                pipe.fileHandleForReading.readabilityHandler = nil
                try? log?.close()
                self?.onExit?(p.terminationStatus)
            }
        }
        do { try process.run() } catch {
            log?.write(Data("launcher: could not start: \(error)\n".utf8))
        }
    }

    var isRunning: Bool { process.isRunning }

    /// The polite stop (SIGTERM: a fade, then a tidy close, as on Esc), forced after `grace` seconds.
    func stop(grace: TimeInterval = 8) {
        guard process.isRunning else { return }
        process.terminate()
        killAfter(grace)
    }

    func killAfter(_ grace: TimeInterval) {
        let p = process
        DispatchQueue.global().asyncAfter(deadline: .now() + grace) {
            if p.isRunning { kill(p.processIdentifier, SIGKILL) }
        }
    }

    /// Waits (at most `grace`) for it to end, then forces it.
    func waitOrKill(_ grace: TimeInterval = 8) {
        let end = Date().addingTimeInterval(grace)
        while process.isRunning && Date() < end { usleep(50_000) }
        if process.isRunning { kill(process.processIdentifier, SIGKILL) }
    }
}

// MARK: - the app

final class Launcher: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let repo: String = Bundle.main.object(forInfoDictionaryKey: "SonicBinRepo") as? String ?? ""
    var logPath: String { repo + "/logs/launcher.log" }
    let showsPage = !(ProcessInfo.processInfo.environment["SONICBIN_EXTRA"] ?? "").contains("--no-browser")   // quiet tests

    var phase: Phase = .stopped(note: "") { didSet { phaseChanged(from: oldValue) } }
    var own: OwnSet?               // the set this app started, if it did

    let live = Live()
    let bars = Bars()
    var item: NSStatusItem!
    var sigterm: DispatchSourceSignal?

    // the menu's lasting items, made once; build() puts them in place
    let head = NSMenuItem(title: "", action: nil, keyEquivalent: "")
    var rows: [String: PartRow] = [:]
    let volume = VolumeRow()
    var playItem: NSMenuItem!
    var menuOpen = false

    var still: Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }

    func applicationDidFinishLaunching(_ n: Notification) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        item.button?.image = Bars.image([0, 0, 0, 0])
        item.button?.appearsDisabled = true
        let m = NSMenu()
        m.delegate = self
        item.menu = m
        head.isEnabled = false
        for r in ROLES {
            let row = PartRow(role: r)
            row.onVote = { [weak self] role, v in self?.vote(role, v) }
            rows[r] = row
        }
        playItem = NSMenuItem(title: "Pause", action: #selector(playToggle), keyEquivalent: "")
        playItem.target = self
        volume.onChange = { [weak self] v in self?.live.command("volume", value: v) }
        live.onSnap = { [weak self] s in self?.snapped(s) }
        live.onEnd = { [weak self] in self?.streamEnded() }
        let t = Timer(timeInterval: 1.0 / 15, repeats: true) { [weak self] _ in self?.tick() }
        RunLoop.main.add(t, forMode: .common)                  // keeps moving while the menu is open
        signal(SIGTERM, SIG_IGN)                               // a quit from outside (kill, logout) stops sonic-bin too
        let term = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        term.setEventHandler { NSApp.terminate(nil) }
        term.resume()
        sigterm = term
        start()
        if let path = ProcessInfo.processInfo.environment["SONICBIN_SNAPSHOT"] {      // tests: draw the menu's rows
            DispatchQueue.main.asyncAfter(deadline: .now() + 8) { self.snapshot(to: path) }
        }
    }

    // Opening the app again (Spotlight, Finder, Launchpad): start it if stopped, otherwise show the page.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if phase.isStopped { start() } else { openPage() }
        return false
    }

    func applicationWillTerminate(_ n: Notification) {
        guard phase.isActive || own != nil else { return }
        let asked = live.commandNow("quit")
        live.disconnect()
        if let o = own {
            if !asked { o.process.terminate() }
            o.waitOrKill()
        }
    }

    // MARK: finding the set and following it

    /// Looks for a set on the page's ports; with none there, starts one (if `startOne`: it opens its
    /// own page) or tries again while ours is still coming up; otherwise it has stopped.
    func look(startOne: Bool = false) {
        Task { @MainActor [weak self] in
            let base = await Live.find()
            guard let self = self, case .starting = self.phase else { return }    // stopped meanwhile
            if let base = base {
                self.live.connect(to: base)
                if startOne && self.showsPage { self.openPage() }     // Start found one already playing: show it
                return
            }
            if startOne {
                self.startOwn()
            }
            if self.own?.isRunning == true {
                DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.look() }
            } else if !startOne {
                self.phase = .stopped(note: "")
            }
        }
    }

    func startOwn() {
        let o = OwnSet(repo: repo, log: logPath)
        o.onExit = { [weak self, weak o] status in
            guard let self = self, self.own === o else { return }
            self.own = nil
            if case .stopping = self.phase { self.phase = .stopped(note: ""); return }
            if self.phase.isStopped { return }
            self.live.disconnect()
            self.phase = .stopped(note: status == 0 ? "" : "sonic-bin stopped (see the log)")
        }
        if o.isRunning { own = o } else { phase = .stopped(note: "sonic-bin could not start (see the log)") }
    }

    func snapped(_ s: LiveState) {
        switch phase {
        case .starting, .live: phase = .live(s)
        default: break
        }
    }

    // The stream ended: the set quit, or a hiccup. Look again (a set that is gone ends as stopped).
    func streamEnded() {
        guard phase.isActive else { return }
        phase = .starting
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.look() }
    }

    func phaseChanged(from old: Phase) {
        item.button?.appearsDisabled = phase.isStopped
        guard menuOpen, let m = item.menu else { return }
        if (phase.snapshot == nil) != (old.snapshot == nil) || phase.isStopped != old.isStopped {
            build(m)                       // a different set of items
        } else {
            updateMenu()
        }
    }

    func tick() {
        let meters = phase.snapshot.flatMap { $0.playing ? $0.meters : nil } ?? [:]     // flat when paused
        if let img = bars.step(meters, still: still) { item.button?.image = img }
    }

    func vote(_ role: String, _ v: Int) {
        guard let s = phase.snapshot, let p = s.parts[role], !p.id.isEmpty else { return }
        rows[role]?.flash("sending…")
        live.post("/verdict", ["role": role, "world": s.world, "id": p.id, "vote": v]) { [weak self] code, json in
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
        m.addItem(head)
        if phase.snapshot != nil {
            m.addItem(.separator())
            for r in ROLES {
                let i = NSMenuItem()
                i.view = rows[r]
                m.addItem(i)
            }
            add(m, "Save this four", #selector(save))
            m.addItem(.separator())
            m.addItem(playItem)
            let v = NSMenuItem()
            v.view = volume
            m.addItem(v)
        }
        m.addItem(.separator())
        add(m, "Open page", #selector(openPage), enabled: phase.snapshot != nil)
        if phase.isStopped { add(m, "Start sonic-bin", #selector(start)) }
        else { add(m, "Stop sonic-bin", #selector(stop), enabled: phase.isActive) }
        add(m, "Show log", #selector(showLog))
        m.addItem(.separator())
        add(m, "Quit", #selector(quit))
        updateMenu()
    }

    func updateMenu() {
        switch phase {
        case .stopped(let note): head.title = note.isEmpty ? "sonic-bin is stopped" : note
        case .starting: head.title = "sonic-bin is starting…"
        case .stopping: head.title = "sonic-bin is stopping…"
        case .live(let s): head.title = "sonic-bin is \(s.playing ? "playing" : "paused")" + (s.chord.isEmpty ? "" : " · \(s.chord)")
        }
        let s = phase.snapshot
        for r in ROLES { rows[r]?.show(s) }
        playItem.title = s?.playing == true ? "Pause" : "Play"
        volume.show(s)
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
        guard phase.isStopped else { return }
        phase = .starting
        look(startOne: true)
    }

    // Stop is the page's own "quit": the set fades out and closes as on Esc, whoever started it.
    @objc func stop() {
        guard phase.isActive else { return }
        phase = .stopping
        let o = own
        live.command("quit") { [weak self] asked in
            if let o = o {                                    // ours: its exit ends the stopping
                if asked { o.killAfter(8) } else { o.stop() }
            } else if case .stopping = self?.phase {          // someone else's: it has been asked
                self?.phase = .stopped(note: "")
            }
        }
        live.disconnect()
    }

    @objc func openPage() {
        if let u = live.pageURL, !live.base.isEmpty { NSWorkspace.shared.open(u) }
    }

    @objc func showLog() {
        NSWorkspace.shared.open(URL(fileURLWithPath: logPath))
    }

    @objc func quit() { NSApp.terminate(nil) }
}

// MARK: - for tests

extension Launcher {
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
        let title = NSTextField(labelWithString: head.title)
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
}

let app = NSApplication.shared
let delegate = Launcher()
app.delegate = delegate
app.setActivationPolicy(.accessory)     // menu bar only: no Dock icon, no window
app.run()
