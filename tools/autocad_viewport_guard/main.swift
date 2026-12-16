import Cocoa
import ApplicationServices

let agentLabel = "com.rigvon.autocad-viewport-guard"

func isAutoCADBundleID(_ bid: String?) -> Bool {
    guard let bid = bid else { return false }
    return bid.range(of: #"^com\.autodesk\.AutoCAD(?:20[0-9]{2})?$"#, options: .regularExpression) != nil
}

// MARK: - AXUIElement Helpers

func axCopyAttribute(_ el: AXUIElement, _ attr: String) -> AnyObject? {
    var value: CFTypeRef?
    let err = AXUIElementCopyAttributeValue(el, attr as CFString, &value)
    guard err == .success, let v = value else { return nil }
    return v
}

func axChildren(_ el: AXUIElement) -> [AXUIElement] {
    guard let arr = axCopyAttribute(el, kAXChildrenAttribute) as? [AXUIElement] else {
        return []
    }
    return arr
}

func axRole(_ el: AXUIElement) -> String {
    return (axCopyAttribute(el, kAXRoleAttribute) as? String) ?? ""
}

func axPoint(_ el: AXUIElement) -> CGPoint? {
    guard let val = axCopyAttribute(el, kAXPositionAttribute) else { return nil }
    var pt = CGPoint.zero
    if CFGetTypeID(val) == AXValueGetTypeID() {
        let axVal = val as! AXValue
        if AXValueGetValue(axVal, .cgPoint, &pt) {
            return pt
        }
    }
    return nil
}

func axSize(_ el: AXUIElement) -> CGSize? {
    guard let val = axCopyAttribute(el, kAXSizeAttribute) else { return nil }
    var sz = CGSize.zero
    if CFGetTypeID(val) == AXValueGetTypeID() {
        let axVal = val as! AXValue
        if AXValueGetValue(axVal, .cgSize, &sz) {
            return sz
        }
    }
    return nil
}

func firstChild(of el: AXUIElement, role: String) -> AXUIElement? {
    return axChildren(el).first { axRole($0) == role }
}

struct FixEvent {
    let verified: Bool
    let winWidth: Int
    let winHeight: Int
    let before: Int
    let after: Int
    let changed: Bool
}

// Preserve the last repair timestamp on ordinary timer ticks. An empty poll
// cannot clear a warning because no window was checked.
func backgroundFixTitle(_ events: [FixEvent], previous: String, now: String) -> String? {
    guard let first = events.first else { return nil }
    if events.contains(where: { !$0.verified }) {
        return "最近检查 \(now) 有窗口未能确认对齐"
    }
    if let fixed = events.last(where: { $0.changed }) {
        return "最近修复：\(now)（\(fixed.before) → \(fixed.after)）"
    }
    return previous.contains("未能确认对齐") ? "最近检查：\(now)（已对齐 \(first.after)px）" : nil
}

func findAutoCADApps() -> [NSRunningApplication] {
    return NSWorkspace.shared.runningApplications.filter { isAutoCADBundleID($0.bundleIdentifier) }
}

func fixAutoCADViewports() -> [FixEvent] {
    var events: [FixEvent] = []
    for app in findAutoCADApps() {
        let appEl = AXUIElementCreateApplication(app.processIdentifier)
        guard let wins = axCopyAttribute(appEl, kAXWindowsAttribute) as? [AXUIElement] else {
            continue
        }
        for w in wins {
            guard
                let sg0 = firstChild(of: w, role: "AXSplitGroup"),
                let sg1 = firstChild(of: sg0, role: "AXSplitGroup"),
                let sg2 = firstChild(of: sg1, role: "AXSplitGroup"),
                let sgPos = axPoint(sg2),
                let sgSize = axSize(sg2)
            else {
                continue
            }

            let kids = axChildren(sg2)
            let splitters = kids.filter { axRole($0) == "AXSplitter" }
            guard let sp = splitters.first else { continue }

            var target = round(sgSize.width)
            if let rightPane = kids.last, axRole(rightPane) == "AXView",
               let rpPos = axPoint(rightPane), let rpSize = axSize(rightPane) {
                if rpPos.x > sgPos.x + 200, rpSize.width > 0, rpSize.width < sgSize.width / 2 {
                    target = round(rpPos.x - sgPos.x)
                }
            }

            guard let curNum = axCopyAttribute(sp, kAXValueAttribute) as? NSNumber else { continue }
            let cur = curNum.doubleValue
            let wSz = axSize(w) ?? .zero
            guard let before = Int(exactly: cur.rounded()),
                  let width = Int(exactly: wSz.width.rounded()),
                  let height = Int(exactly: wSz.height.rounded()),
                  Int(exactly: target) != nil, target <= sgSize.width + 1 else { continue }
            let diff = abs(cur - target)
            var changed = false
            var verified = diff <= 2.0 && target > 200
            var after = cur

            if diff > 2.0, target > 200 {
                let err = AXUIElementSetAttributeValue(sp, kAXValueAttribute as CFString, NSNumber(value: target))
                if err == .success, let newNum = axCopyAttribute(sp, kAXValueAttribute) as? NSNumber,
                   Int(exactly: newNum.doubleValue.rounded()) != nil {
                    after = newNum.doubleValue
                    verified = abs(after - target) <= 2.0
                    changed = verified
                }
            }

            events.append(FixEvent(
                verified: verified,
                winWidth: width,
                winHeight: height,
                before: before,
                after: Int(exactly: after.rounded()) ?? before,
                changed: changed
            ))
        }
    }
    return events
}

// MARK: - LaunchAgent Helper

func launchAgentPlistURL() -> URL {
    FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/LaunchAgents/\(agentLabel).plist")
}

func isLaunchAgentEnabled() -> Bool {
    FileManager.default.fileExists(atPath: launchAgentPlistURL().path)
}

func setLaunchAgentEnabled(_ enabled: Bool) throws {
    let plistURL = launchAgentPlistURL()
    // Change login behavior without unloading the process handling this menu event.
    if enabled {
        let dir = plistURL.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let exePath = Bundle.main.executablePath ?? CommandLine.arguments[0]
        let logPath = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs/rigvon-autocad-viewport-guard.log").path
        let dict: [String: Any] = [
            "Label": agentLabel,
            "ProgramArguments": [exePath],
            "RunAtLoad": true,
            "KeepAlive": ["SuccessfulExit": false],
            "ProcessType": "Interactive",
            "StandardOutPath": logPath,
            "StandardErrorPath": logPath,
        ]
        let data = try PropertyListSerialization.data(fromPropertyList: dict, format: .xml, options: 0)
        try data.write(to: plistURL, options: .atomic)
    } else {
        try FileManager.default.removeItem(at: plistURL)
    }
}

// MARK: - Menu Bar Guard Delegate

class ViewportGuardDelegate: NSObject, NSApplicationDelegate {
    var statusItem: NSStatusItem!
    var statusMenuItem: NSMenuItem!
    var lastFixMenuItem: NSMenuItem!
    var permMenuItem: NSMenuItem!
    var autoStartMenuItem: NSMenuItem!

    var observer: AXObserver?
    var observedPID: pid_t = 0
    var nextRetry: TimeInterval = 0
    var notificationCount = 0
    var expectedNotifications = 0
    var fallbackTimer: Timer?
    var trustTimer: Timer?
    var pendingWorkItems: [DispatchWorkItem] = []

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMenuBar()
        setupWorkspaceObservers()

        let trusted = AXIsProcessTrusted()
        print("[startup] pid=\(getpid()) trusted=\(trusted) autocad_running=\(!findAutoCADApps().isEmpty)")
        fflush(stdout)

        if !trusted {
            promptAccessibilityOnce()
        }
        startTrustMonitor()
        attachIfReady()
    }

    func setupMenuBar() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let btn = statusItem.button {
            if let img = NSImage(systemSymbolName: "rectangle.split.2x1", accessibilityDescription: "AutoCAD 视口守护") {
                img.isTemplate = true
                btn.image = img
            } else {
                btn.title = "CAD"
            }
            btn.toolTip = "睿光 AutoCAD 视口守护（修复右侧黑/灰块）"
        }

        let menu = NSMenu()
        statusMenuItem = NSMenuItem(title: "状态：初始化中...", action: nil, keyEquivalent: "")
        statusMenuItem.isEnabled = false
        menu.addItem(statusMenuItem)

        lastFixMenuItem = NSMenuItem(title: "最近修复：尚未触发", action: nil, keyEquivalent: "")
        lastFixMenuItem.isEnabled = false
        menu.addItem(lastFixMenuItem)

        menu.addItem(.separator())

        let fixNowItem = NSMenuItem(title: "立即修复一次", action: #selector(onFixNow), keyEquivalent: "r")
        fixNowItem.target = self
        menu.addItem(fixNowItem)

        permMenuItem = NSMenuItem(title: "打开「辅助功能」权限设置...", action: #selector(onOpenAccessibilitySettings), keyEquivalent: "")
        permMenuItem.target = self
        menu.addItem(permMenuItem)

        menu.addItem(.separator())

        autoStartMenuItem = NSMenuItem(title: "开机自动启动", action: #selector(onToggleAutoStart), keyEquivalent: "")
        autoStartMenuItem.target = self
        autoStartMenuItem.state = isLaunchAgentEnabled() ? .on : .off
        menu.addItem(autoStartMenuItem)

        menu.addItem(.separator())

        let quitItem = NSMenuItem(title: "退出守护", action: #selector(onQuit), keyEquivalent: "q")
        quitItem.target = self
        menu.addItem(quitItem)

        statusItem.menu = menu
        refreshStatusUI()
    }

    func setupWorkspaceObservers() {
        let nc = NSWorkspace.shared.notificationCenter
        nc.addObserver(self, selector: #selector(onWorkspaceAppEvent(_:)), name: NSWorkspace.didLaunchApplicationNotification, object: nil)
        nc.addObserver(self, selector: #selector(onWorkspaceAppEvent(_:)), name: NSWorkspace.didTerminateApplicationNotification, object: nil)
        nc.addObserver(self, selector: #selector(onWorkspaceAppEvent(_:)), name: NSWorkspace.didActivateApplicationNotification, object: nil)
    }

    func promptAccessibilityOnce() {
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(opts)
    }

    func startTrustMonitor() {
        trustTimer?.invalidate()
        trustTimer = Timer.scheduledTimer(withTimeInterval: 1.5, repeats: true) { [weak self] _ in
            guard let self = self else { return }
            if AXIsProcessTrusted() {
                let pid = findAutoCADApps().first?.processIdentifier ?? 0
                if self.observedPID != pid || (pid != 0 && self.notificationCount == 0 &&
                        ProcessInfo.processInfo.systemUptime >= self.nextRetry) {
                    self.attachIfReady()
                } else if pid == 0 && !self.permMenuItem.isHidden {
                    self.refreshStatusUI()
                }
            } else {
                self.teardownObserver()
                self.refreshStatusUI()
            }
        }
    }

    func refreshStatusUI() {
        let trusted = AXIsProcessTrusted()
        if !trusted {
            statusMenuItem.title = "状态：等待「辅助功能」授权"
            permMenuItem.isHidden = false
        } else if let app = findAutoCADApps().first {
            let appLabel = app.localizedName ?? "AutoCAD"
            if observedPID == app.processIdentifier && observer != nil && notificationCount > 0 {
                statusMenuItem.title = "守护中（\(appLabel)，已注册 \(notificationCount)/\(expectedNotifications) 项通知）"
            } else {
                statusMenuItem.title = "通知未连接，使用定时检查"
            }
            permMenuItem.isHidden = true
        } else {
            statusMenuItem.title = "状态：待命中（AutoCAD 未运行，0 占用）"
            permMenuItem.isHidden = true
        }
        autoStartMenuItem.state = isLaunchAgentEnabled() ? .on : .off
    }

    @objc func onWorkspaceAppEvent(_ note: Notification) {
        if let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication,
           isAutoCADBundleID(app.bundleIdentifier) {
            attachIfReady()
            if observedPID != 0 { scheduleFixBurst() }
        }
    }

    func teardownObserver() {
        for item in pendingWorkItems { item.cancel() }
        pendingWorkItems.removeAll()
        if let obs = observer {
            CFRunLoopRemoveSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(obs), .defaultMode)
        }
        observer = nil
        notificationCount = 0
        observedPID = 0
        fallbackTimer?.invalidate()
        fallbackTimer = nil
    }

    func attachIfReady() {
        refreshStatusUI()
        guard AXIsProcessTrusted() else {
            teardownObserver()
            return
        }
        guard let app = findAutoCADApps().first else {
            teardownObserver()
            refreshStatusUI()
            return
        }
        let pid = app.processIdentifier
        if observedPID == pid, notificationCount > 0 || ProcessInfo.processInfo.systemUptime < nextRetry {
            return
        }

        teardownObserver()
        observedPID = pid
        nextRetry = ProcessInfo.processInfo.systemUptime + 10.0
        var obs: AXObserver?
        let cb: AXObserverCallback = { _, _, _, refcon in
            guard let refcon = refcon else { return }
            let me = Unmanaged<ViewportGuardDelegate>.fromOpaque(refcon).takeUnretainedValue()
            me.scheduleFixBurst()
        }

        if AXObserverCreate(pid, cb, &obs) == .success, let obs = obs {
            let appEl = AXUIElementCreateApplication(pid)
            let refcon = Unmanaged.passUnretained(self).toOpaque()
            let notifs = [
                kAXWindowResizedNotification,
                kAXResizedNotification,
                kAXWindowCreatedNotification,
                kAXMainWindowChangedNotification,
                kAXFocusedWindowChangedNotification,
            ]
            let unique = Set(notifs)
            expectedNotifications = unique.count
            for n in unique {
                let result = AXObserverAddNotification(obs, appEl, n as CFString, refcon)
                if result == .success || result == .notificationAlreadyRegistered {
                    notificationCount += 1
                }
            }
            CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(obs), .defaultMode)
            self.observer = obs
        }

        refreshStatusUI()
        // Gentle 1.0s fallback while AutoCAD is running (catches right-pane collapse/expand & fullscreen end)
        fallbackTimer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            guard let self = self else { return }
            if findAutoCADApps().isEmpty {
                self.teardownObserver()
                self.refreshStatusUI()
                return
            }
            self.runFix()
        }

        refreshStatusUI()
        scheduleFixBurst()
    }

    func scheduleFixBurst() {
        for item in pendingWorkItems { item.cancel() }
        pendingWorkItems.removeAll()
        for delaySec in [0.08, 0.35, 0.85] {
            let item = DispatchWorkItem { [weak self] in
                self?.runFix()
            }
            pendingWorkItems.append(item)
            DispatchQueue.main.asyncAfter(deadline: .now() + delaySec, execute: item)
        }
    }

    func runFix() {
        guard AXIsProcessTrusted() else { return }
        let events = fixAutoCADViewports()
        let formatter = DateFormatter()
        formatter.dateFormat = "HH:mm:ss"
        let now = formatter.string(from: Date())
        if let title = backgroundFixTitle(events, previous: lastFixMenuItem.title, now: now) {
            lastFixMenuItem.title = title
        }
        guard events.allSatisfy({ $0.verified }) else { return }
        for ev in events where ev.changed {
            print("[\(now)] Fixed (\(ev.winWidth)x\(ev.winHeight)): splitter \(ev.before) -> \(ev.after)")
            fflush(stdout)
        }
    }

    @objc func onFixNow() {
        if !AXIsProcessTrusted() {
            promptAccessibilityOnce()
            return
        }
        let events = fixAutoCADViewports()
        let formatter = DateFormatter()
        formatter.dateFormat = "HH:mm:ss"
        let now = formatter.string(from: Date())
        if events.contains(where: { !$0.verified }) {
            lastFixMenuItem.title = "最近检查 \(now) 有窗口未能确认对齐"
        } else if let fixed = events.first(where: { $0.changed }) {
            lastFixMenuItem.title = "最近修复：\(now)（\(fixed.before) → \(fixed.after)）"
        } else if let ok = events.first {
            lastFixMenuItem.title = "最近检查：\(now)（已对齐 \(ok.after)px）"
        } else {
            lastFixMenuItem.title = "最近检查：\(now)（未检测到 AutoCAD 图纸窗口）"
        }
    }

    @objc func onOpenAccessibilitySettings() {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility") {
            NSWorkspace.shared.open(url)
        }
    }

    @objc func onToggleAutoStart() {
        let next = !isLaunchAgentEnabled()
        do {
            try setLaunchAgentEnabled(next)
        } catch {
            let alert = NSAlert(error: error)
            alert.messageText = "无法改变下次登录启动设置"
            alert.runModal()
        }
        refreshStatusUI()
    }

    @objc func onQuit() {
        NSApplication.shared.terminate(nil)
    }
}

// MARK: - Entry Point

if CommandLine.arguments.contains("--self-test") {
    // Installation can verify a staged executable without creating NSApplication or inspecting windows.
    let failed = FixEvent(verified: false, winWidth: 800, winHeight: 600, before: 500, after: 500, changed: false)
    let aligned = FixEvent(verified: true, winWidth: 800, winHeight: 600, before: 800, after: 800, changed: false)
    let fixed = FixEvent(verified: true, winWidth: 800, winHeight: 600, before: 500, after: 800, changed: true)
    guard let warning = backgroundFixTitle([aligned, failed], previous: "", now: "1"),
          warning.contains("未能确认对齐"),
          backgroundFixTitle([], previous: warning, now: "2") == nil,
          backgroundFixTitle([aligned], previous: warning, now: "2") == "最近检查：2（已对齐 800px）",
          backgroundFixTitle([fixed], previous: warning, now: "2") == "最近修复：2（500 → 800）",
          backgroundFixTitle([aligned], previous: "最近修复", now: "3") == nil else { exit(2) }
    guard isAutoCADBundleID("com.autodesk.AutoCAD2026"),
          !isAutoCADBundleID("com.autodesk.AutoCAD2026.helper"),
          Int(exactly: Double.nan) == nil, Int(exactly: Double.infinity) == nil else { exit(2) }
    print("viewport-guard-ok")
    exit(0)
}

if CommandLine.arguments.contains("--once") {
    let trusted = AXIsProcessTrusted()
    let events = trusted ? fixAutoCADViewports() : []
    print("trusted=\(trusted) count=\(events.count)")
    for ev in events {
        print("verified=\(ev.verified) size=\(ev.winWidth)x\(ev.winHeight) before=\(ev.before) after=\(ev.after) changed=\(ev.changed)")
    }
    exit(trusted && !events.isEmpty && events.allSatisfy { $0.verified } ? 0 : 2)
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = ViewportGuardDelegate()
app.delegate = delegate
app.run()
