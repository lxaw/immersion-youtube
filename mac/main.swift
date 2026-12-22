import AppKit
import UniformTypeIdentifiers
import WebKit

private let port = 18767
private let origin = URL(string: "http://127.0.0.1:\(port)")!

private func isAppURL(_ url: URL?) -> Bool {
    url?.scheme == origin.scheme && url?.host == origin.host && url?.port == port
}

private func initialURL() -> URL {
    var parts = URLComponents(url: origin, resolvingAgainstBaseURL: false)!
    parts.path = "/"
    var items = [URLQueryItem(name: "desktop", value: "1")]
    let arguments = ProcessInfo.processInfo.arguments
    if let index = arguments.firstIndex(of: "--video"), index + 1 < arguments.count {
        let identifier = arguments[index + 1]
        if identifier.range(of: "^[A-Za-z0-9_-]{11}$", options: .regularExpression) != nil {
            items.append(URLQueryItem(name: "v", value: identifier))
        }
    }
    parts.queryItems = items
    return parts.url!
}

@MainActor
final class ImmersionApp: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    private var window: NSWindow!
    private var web: WKWebView!
    private let activity = NSProgressIndicator()
    private var backend: Process?
    private var startup: Task<Void, Never>?
    private var quitting = false
    private var errorSheet: NSAlert?
    private let sessionToken = UUID().uuidString
    private let handlers = ["saveFile", "chooseMedia"]

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.appearance = NSAppearance(named: .darkAqua)
        makeMenus()
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .default()
        config.mediaTypesRequiringUserActionForPlayback = []
        config.preferences.isElementFullscreenEnabled = true
        for name in handlers {
            config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: name)
        }
        config.userContentController.addUserScript(WKUserScript(source: """
            if (window === top && location.origin === '\(origin.absoluteString)') {
                Object.defineProperty(window, 'immersionSession', {value:'\(sessionToken)'});
            }
            """, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: config)
        web.underPageBackgroundColor = NSColor(white: 0.07, alpha: 1)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.autoresizingMask = [.width, .height]

        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1280, height: 800)
        let size = NSSize(width: min(1450, screen.width * 0.93), height: min(980, screen.height * 0.9))
        window = NSWindow(contentRect: NSRect(origin: .zero, size: size),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Immersion"
        window.backgroundColor = web.underPageBackgroundColor
        window.isReleasedWhenClosed = false
        window.contentMinSize = NSSize(width: 720, height: 490)
        window.center()
        window.setFrameAutosaveName("Immersion")
        window.contentView = web
        activity.style = .spinning
        activity.controlSize = .regular
        activity.translatesAutoresizingMaskIntoConstraints = false
        web.addSubview(activity)
        NSLayoutConstraint.activate([
            activity.centerXAnchor.constraint(equalTo: web.centerXAnchor),
            activity.centerYAnchor.constraint(equalTo: web.centerYAnchor)
        ])
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        startBackend()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        quitting = true
        for name in handlers {
            web.configuration.userContentController.removeScriptMessageHandler(forName: name, contentWorld: .page)
        }
        stopBackend()
    }

    private func stopBackend() {
        startup?.cancel()
        startup = nil
        guard let process = backend else { return }
        backend = nil
        process.terminationHandler = nil
        if process.isRunning { process.terminate() }
    }

    private func startBackend() {
        stopBackend()
        activity.isHidden = false
        activity.startAnimation(nil)
        let program = Bundle.main.resourceURL!.appendingPathComponent("backend/immersion-server")
        let process = Process()
        process.executableURL = program
        process.arguments = ["--port", String(port), "--parent", String(getpid())]
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        process.terminationHandler = { [weak self] exited in
            DispatchQueue.main.async {
                guard let self, self.backend === exited, !self.quitting else { return }
                self.failure("The local service stopped. Close other copies of Immersion and try again.")
            }
        }
        do {
            let support = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                     appropriateFor: nil, create: true)
                .appendingPathComponent("Immersion", isDirectory: true)
            try FileManager.default.createDirectory(at: support, withIntermediateDirectories: true)
            process.currentDirectoryURL = support
            var env = ProcessInfo.processInfo.environment
            env["PYTHONUNBUFFERED"] = "1"
            env["IMMERSION_DATA_DIR"] = support.path
            env["IMMERSION_SESSION"] = sessionToken
            process.environment = env
            backend = process
            try process.run()
        } catch {
            failure("Immersion could not start its local service. \(error.localizedDescription)")
            return
        }
        startup = Task { [weak self] in
            let config = URLSessionConfiguration.ephemeral
            config.timeoutIntervalForRequest = 2
            let session = URLSession(configuration: config)
            defer { session.invalidateAndCancel() }
            let deadline = Date().addingTimeInterval(65)
            let health = origin.appendingPathComponent("api/health")
            while Date() < deadline {
                guard !Task.isCancelled, process.isRunning else { return }
                if let (bytes, response) = try? await session.data(from: health),
                   (response as? HTTPURLResponse)?.statusCode == 200,
                   isAppURL(response.url),
                   let data = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any],
                   data["captionReader"] as? Bool == true,
                   data["pid"] as? Int == Int(process.processIdentifier) {
                    guard !Task.isCancelled, process.isRunning else { return }
                    self?.web.load(URLRequest(url: initialURL(), cachePolicy: .reloadIgnoringLocalCacheData))
                    return
                }
                try? await Task.sleep(nanoseconds: 180_000_000)
            }
            self?.failure("The local service did not start in time.")
        }
    }

    private func failure(_ message: String) {
        guard !quitting, errorSheet == nil else { return }
        stopBackend()
        activity.stopAnimation(nil)
        let alert = NSAlert()
        alert.messageText = "Unable to open Immersion"
        alert.informativeText = message
        alert.addButton(withTitle: "Try Again")
        alert.addButton(withTitle: "Quit")
        errorSheet = alert
        alert.beginSheetModal(for: window) { [weak self] response in
            self?.errorSheet = nil
            if response == .alertFirstButtonReturn { self?.startBackend() }
            else { NSApp.terminate(nil) }
        }
    }

    private func makeMenus() {
        let bar = NSMenu()
        func menu(_ name: String) -> NSMenu {
            let item = NSMenuItem()
            let sub = NSMenu(title: name)
            item.submenu = sub
            bar.addItem(item)
            return sub
        }
        func item(_ menu: NSMenu, _ title: String, _ action: Selector, _ key: String = "",
                  _ mask: NSEvent.ModifierFlags = .command, target: AnyObject? = nil) {
            let button = menu.addItem(withTitle: title, action: action, keyEquivalent: key)
            button.keyEquivalentModifierMask = mask
            button.target = target
        }
        let app = menu("Immersion")
        item(app, "About Immersion", #selector(NSApplication.orderFrontStandardAboutPanel(_:)))
        app.addItem(.separator())
        item(app, "Hide Immersion", #selector(NSApplication.hide(_:)), "h")
        item(app, "Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option])
        item(app, "Show All", #selector(NSApplication.unhideAllApplications(_:)))
        app.addItem(.separator())
        item(app, "Quit Immersion", #selector(NSApplication.terminate(_:)), "q")
        let file = menu("File")
        item(file, "Open YouTube Link…", #selector(focusURL), "o", target: self)
        item(file, "Import Subtitles…", #selector(importSubtitles), "o", [.command, .shift], target: self)
        file.addItem(.separator())
        item(file, "Close Window", #selector(NSWindow.performClose(_:)), "w")
        let edit = menu("Edit")
        item(edit, "Undo", Selector(("undo:")), "z")
        item(edit, "Redo", Selector(("redo:")), "z", [.command,.shift])
        edit.addItem(.separator())
        item(edit, "Cut", #selector(NSText.cut(_:)), "x")
        item(edit, "Copy", #selector(NSText.copy(_:)), "c")
        item(edit, "Paste", #selector(NSText.paste(_:)), "v")
        item(edit, "Select All", #selector(NSText.selectAll(_:)), "a")
        let view = menu("View")
        item(view, "Actual Size", #selector(resetZoom), "0", target:self)
        item(view, "Zoom In", #selector(zoomIn), "=", target:self)
        item(view, "Zoom Out", #selector(zoomOut), "-", target:self)
        view.addItem(.separator())
        item(view, "Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command,.control])
        let windows = menu("Window")
        item(windows, "Minimize", #selector(NSWindow.performMiniaturize(_:)), "m")
        item(windows, "Zoom", #selector(NSWindow.performZoom(_:)))
        NSApp.windowsMenu = windows
        let help = menu("Help")
        item(help, "Keyboard Shortcuts", #selector(shortcuts), "/", [.command,.shift], target: self)
        NSApp.mainMenu = bar
    }

    @objc private func focusURL() {
        window.makeFirstResponder(web)
        web.evaluateJavaScript("window.immersion.focusURL()")
    }
    @objc private func importSubtitles() { web.evaluateJavaScript("window.immersion.importSubtitles()") }
    @objc private func shortcuts() { web.evaluateJavaScript("document.getElementById('help-button')?.click()") }
    @objc private func resetZoom() { web.pageZoom = 1 }
    @objc private func zoomIn() { web.pageZoom = min(2, web.pageZoom + 0.1) }
    @objc private func zoomOut() { web.pageZoom = max(0.65, web.pageZoom - 0.1) }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        activity.stopAnimation(nil)
        activity.isHidden = true
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        if (error as NSError).code != NSURLErrorCancelled && !quitting {
            failure(error.localizedDescription)
        }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        if !quitting { webView.reload() }
    }

    // Keep the top-level window local. Embedded YouTube frames handle their
    // own navigation. External links opened by a click use the default browser.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if action.targetFrame?.isMainFrame == false || isAppURL(action.request.url) {
            decisionHandler(.allow)
        } else {
            decisionHandler(.cancel)
            if action.navigationType == .linkActivated, let url = action.request.url,
               ["https","http"].contains(url.scheme ?? "") {
                NSWorkspace.shared.open(url)
            }
        }
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard frame.isMainFrame, isAppURL(frame.request.url) else { completionHandler(nil); return }
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = false
        panel.canChooseFiles = true
        panel.beginSheetModal(for: window) { choice in
            completionHandler(choice == .OK ? panel.urls : nil)
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, isAppURL(message.frameInfo.request.url),
              isAppURL(web.url), let data = message.body as? [String: Any] else {
            replyHandler(nil, "Unavailable outside the app.")
            return
        }
        if message.name == "chooseMedia" {
            let panel = NSOpenPanel()
            panel.title = "Choose Video or Audio"
            panel.canChooseDirectories = false
            panel.canChooseFiles = true
            panel.allowsMultipleSelection = false
            let extensions = ["mkv","webm","avi","flv","mpg","mpeg","mov","ts","m2ts","m4v","mp4","m4a","wav","flac","opus","ogg","mp3"]
            panel.allowedContentTypes = [.movie, .video, .audio] + extensions.compactMap { UTType(filenameExtension: $0) }
            panel.beginSheetModal(for: window) { choice in
                if choice == .OK, let url = panel.url { replyHandler(url.path, nil) }
                else { replyHandler(NSNull(), nil) }
            }
            return
        }
        guard message.name == "saveFile",
              let name = data["name"] as? String, let text = data["text"] as? String,
              ["tsv", "srt", "vtt", "txt", "json", "csv"].contains((name as NSString).pathExtension.lowercased()) else {
            replyHandler(nil, "Invalid export request.")
            return
        }
        let panel = NSSavePanel()
        panel.nameFieldStringValue = (name as NSString).lastPathComponent
        panel.canCreateDirectories = true
        panel.isExtensionHidden = false
        panel.beginSheetModal(for: window) { choice in
            guard choice == .OK, let url = panel.url else { replyHandler(false, nil); return }
            do {
                try text.write(to: url, atomically: true, encoding: .utf8)
                replyHandler(true, nil)
            } catch { replyHandler(nil, error.localizedDescription) }
        }
    }
}

@main
struct Main {
    @MainActor static func main() {
        let app = NSApplication.shared
        let delegate = ImmersionApp()
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }
}
