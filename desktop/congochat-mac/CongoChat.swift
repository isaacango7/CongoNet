import AppKit
import WebKit

@main
enum CongoChatMacApp {
    static func main() {
        let application = NSApplication.shared
        let delegate = AppDelegate()
        application.delegate = delegate
        application.setActivationPolicy(.regular)
        application.run()
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var window: NSWindow?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let configuration = WKWebViewConfiguration()
        configuration.preferences.javaScriptCanOpenWindowsAutomatically = false
        let webView = WKWebView(frame: NSRect(x: 0, y: 0, width: 1180, height: 780), configuration: configuration)
        webView.allowsBackForwardNavigationGestures = true
        webView.navigationDelegate = self
        webView.uiDelegate = self

        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1180, height: 780),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "CongoChat"
        window.minSize = NSSize(width: 760, height: 560)
        window.center()
        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
        self.window = window

        let menu = NSMenu()
        let appMenuItem = NSMenuItem()
        menu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Quitter CongoChat", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appMenuItem.submenu = appMenu
        let editMenuItem = NSMenuItem()
        menu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "Édition")
        editMenu.addItem(withTitle: "Copier", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Coller", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Tout sélectionner", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu
        let viewMenuItem = NSMenuItem()
        menu.addItem(viewMenuItem)
        let viewMenu = NSMenu(title: "Affichage")
        viewMenu.addItem(withTitle: "Recharger CongoChat", action: #selector(reloadPage), keyEquivalent: "r")
        viewMenuItem.submenu = viewMenu
        NSApp.mainMenu = menu

        webView.load(URLRequest(url: URL(string: "https://congochat.wanet.com")!, cachePolicy: .reloadIgnoringLocalCacheData))
    }

    @objc private func reloadPage() {
        (window?.contentView as? WKWebView)?.reloadFromOrigin()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

extension AppDelegate: WKNavigationDelegate, WKUIDelegate {
    private var allowedHosts: Set<String> { ["congochat.wanet.com", "compte.wanet.com"] }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.cancel)
            return
        }
        if url.scheme == "blob", url.absoluteString.hasPrefix("blob:https://congochat.wanet.com/") {
            decisionHandler(.allow)
            return
        }
        guard
              url.scheme == "https",
              let host = url.host?.lowercased(), allowedHosts.contains(host) else {
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    @available(macOS 12.0, *)
    func webView(_ webView: WKWebView,
                 requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo,
                 type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(origin.host == "congochat.wanet.com" ? .grant : .deny)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        showNetworkError(in: webView)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        showNetworkError(in: webView)
    }

    private func showNetworkError(in webView: WKWebView) {
        let html = """
        <!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>CongoChat · Réseau CongoNet</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b141a;color:#e9edef;font:16px system-ui}main{max-width:560px;padding:40px;text-align:center}h1{font-size:32px}p{color:#aebac1;line-height:1.7}button{border:0;border-radius:999px;background:#00a884;color:white;padding:14px 22px;font:inherit;cursor:pointer}</style>
        <main><h1>CongoChat est disponible sur CongoNet</h1><p>Connectez ce Mac au réseau CongoNet, puis vérifiez que le DNS CongoNet et le certificat de son autorité sont configurés.</p><button onclick="location.reload()">Réessayer</button></main></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }
}
