import AVFoundation
import UIKit
import WebKit

/// The player: the same page as the desktop app, shown full screen, talking to the curator inside the app.
final class PlayerController: UIViewController, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    private let home = URL(string: "http://127.0.0.1:8778/")!
    private let ink = UIColor(red: 5 / 255, green: 4 / 255, blue: 4 / 255, alpha: 1)      // the page's own black
    private var web: WKWebView!
    private var loaded = false

    // What the page may ask of the app. Lock screen and headphone buttons need nothing here: the page tells iOS
    // what's playing itself (navigator.mediaSession).
    private let bridge = """
    window.CuratorNative = { platform: 'ios', nowPlaying() {}, position() {}, shell() { return 2; },
      shareFile(path) { window.webkit.messageHandlers.curator.postMessage({ share: String(path) }); } };
    """

    override var preferredStatusBarStyle: UIStatusBarStyle { .lightContent }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = ink
        let c = WKWebViewConfiguration()
        c.allowsInlineMediaPlayback = true
        c.mediaTypesRequiringUserActionForPlayback = []          // the next song starts by itself
        c.allowsPictureInPictureMediaPlayback = false
        c.applicationNameForUserAgent = "CuratorIOS"
        c.userContentController.addUserScript(WKUserScript(source: bridge, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        c.userContentController.add(self, name: "curator")
        web = WKWebView(frame: .zero, configuration: c)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.isOpaque = false
        web.backgroundColor = ink
        web.scrollView.backgroundColor = ink
        web.scrollView.bounces = false                            // the page scrolls its own parts
        web.scrollView.contentInsetAdjustmentBehavior = .never
        web.allowsLinkPreview = false
        web.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(web)
        // clear of the status bar, notch, home bar and keyboard, so nothing is cut off
        let safe = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            web.topAnchor.constraint(equalTo: safe.topAnchor),
            web.leadingAnchor.constraint(equalTo: safe.leadingAnchor),
            web.trailingAnchor.constraint(equalTo: safe.trailingAnchor),
            web.bottomAnchor.constraint(equalTo: view.keyboardLayoutGuide.topAnchor),
        ])
        web.loadHTMLString(Self.note("The Curator is waking up…"), baseURL: nil)
        open(attempt: 0)
    }

    /// Wait for the curator to answer (a first start takes a while), then show it.
    private func open(attempt: Int) {
        ping { [weak self] ok in
            guard let self else { return }
            if ok {
                self.loaded = true
                self.web.load(URLRequest(url: self.home))
            } else if attempt < 240 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.open(attempt: attempt + 1) }
            } else {
                self.web.loadHTMLString(Self.note("The Curator didn’t start. Close it and open it again."), baseURL: nil)
            }
        }
    }

    private func ping(_ done: @escaping (Bool) -> Void) {
        let r = URLRequest(url: home.appendingPathComponent("api/version"), cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 3)
        URLSession.shared.dataTask(with: r) { _, resp, _ in
            let ok = (resp as? HTTPURLResponse)?.statusCode == 200
            DispatchQueue.main.async { done(ok) }
        }.resume()
    }

    /// Back in front of you: the curator may have been put to sleep with its connections closed.
    func cameBack() {
        guard loaded else { return }
        ping { [weak self] ok in
            if !ok { CuratorWake() }
            DispatchQueue.main.asyncAfter(deadline: .now() + (ok ? 0 : 1)) {
                self?.web.evaluateJavaScript("window.curatorAwake ? curatorAwake() : null")
            }
        }
    }

    // links, and new versions of the app, open in Safari
    func webView(_ v: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = action.request.url, let host = u.host, host != "127.0.0.1", ["http", "https"].contains(u.scheme ?? "") else {
            return decisionHandler(.allow)
        }
        if action.targetFrame?.isMainFrame ?? true { UIApplication.shared.open(u); return decisionHandler(.cancel) }
        decisionHandler(.allow)
    }

    func webView(_ v: WKWebView, createWebViewWith c: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = action.request.url, ["http", "https"].contains(u.scheme ?? "") { UIApplication.shared.open(u) }
        return nil
    }

    // iOS sometimes closes a page to save memory: bring it back
    func webViewWebContentProcessDidTerminate(_ v: WKWebView) { loaded = false; open(attempt: 0) }

    func userContentController(_ u: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let d = m.body as? [String: Any], let path = d["share"] as? String else { return }
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].standardizedFileURL.path
        let file = URL(fileURLWithPath: path).standardizedFileURL
        guard file.path.hasPrefix(docs + "/"), FileManager.default.fileExists(atPath: file.path) else { return }
        let sheet = UIActivityViewController(activityItems: [file], applicationActivities: nil)
        sheet.popoverPresentationController?.sourceView = view               // an iPad shows it as a bubble
        sheet.popoverPresentationController?.sourceRect = CGRect(x: view.bounds.midX, y: view.bounds.maxY - 80, width: 1, height: 1)
        present(sheet, animated: true)
    }

    private static func note(_ text: String) -> String {
        "<meta name=viewport content='width=device-width'><body style='margin:0;height:100vh;display:grid;place-items:center;"
            + "background:#050404;color:#bbb;font:15px system-ui'><p>\(text)</p>"
    }
}
