package io.github.holodeckoverflow.curator

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Message
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AppCompatActivity
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

/** The player: the same page as the desktop app, shown full screen, talking to the curator in the app. */
class MainActivity : AppCompatActivity() {
    private lateinit var web: WebView
    private val home = "http://127.0.0.1:8778/"
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    // "Import a profile file…" and "Change album art": the page asks for a file, the phone's picker answers
    private val pickFile = registerForActivityResult(androidx.activity.result.contract.ActivityResultContracts.GetContent()) { uri ->
        fileCallback?.onReceiveValue(if (uri != null) arrayOf(uri) else null)
        fileCallback = null
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        val svc = Intent(this, CuratorService::class.java)
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(svc) else startService(svc)

        web = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#0B0B0C"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.setSupportMultipleWindows(true)
            settings.userAgentString = settings.userAgentString + " CuratorAndroid"
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
                    val u = req.url
                    if (u.host == "127.0.0.1" || u.host == "localhost") return false
                    openOutside(u)                    // links, and new app versions, open in the phone's browser
                    return true
                }
                // the loading screen must never be a page Back can return to (it showed as a blank screen)
                override fun doUpdateVisitedHistory(view: WebView, url: String?, isReload: Boolean) {
                    super.doUpdateVisitedHistory(view, url, isReload)
                    if (url != null && url.startsWith(home) && view.copyBackForwardList().currentIndex > 0 &&
                        view.copyBackForwardList().getItemAtIndex(0).url?.startsWith(home) != true) view.clearHistory()
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>,
                                               params: FileChooserParams): Boolean {
                    fileCallback?.onReceiveValue(null)
                    fileCallback = callback
                    val accept = params.acceptTypes.firstOrNull { it.startsWith("image/") }
                    return try { pickFile.launch(accept ?: "*/*"); true } catch (_: Exception) { fileCallback = null; false }
                }
                override fun onCreateWindow(view: WebView, dialog: Boolean, gesture: Boolean, msg: Message): Boolean {
                    val probe = WebView(this@MainActivity)
                    probe.webViewClient = object : WebViewClient() {
                        override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                            openOutside(r.url); return true
                        }
                    }
                    (msg.obj as WebView.WebViewTransport).webView = probe
                    msg.sendToTarget()
                    return true
                }
            }
        }
        web.addJavascriptInterface(Media.Bridge(applicationContext), "CuratorNative")
        Media.send = { a, ms -> runOnUiThread { web.evaluateJavascript("window.mediaAction && mediaAction('$a', ${ms ?: "null"})", null) } }
        Media.session(applicationContext)
        // Android 15 draws apps edge to edge: keep the page clear of the status bar, the gesture bar,
        // camera cut-outs and the keyboard, so nothing is cut off at the top or bottom.
        val root = android.widget.FrameLayout(this).apply { setBackgroundColor(Color.parseColor("#0B0B0C")) }
        root.addView(web, android.widget.FrameLayout.LayoutParams(
            android.view.ViewGroup.LayoutParams.MATCH_PARENT, android.view.ViewGroup.LayoutParams.MATCH_PARENT))
        androidx.core.view.ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val t = androidx.core.view.WindowInsetsCompat.Type.systemBars() or
                androidx.core.view.WindowInsetsCompat.Type.displayCutout() or androidx.core.view.WindowInsetsCompat.Type.ime()
            val b = insets.getInsets(t)
            v.setPadding(b.left, b.top, b.right, b.bottom)
            androidx.core.view.WindowInsetsCompat.CONSUMED
        }
        setContentView(root)
        androidx.core.view.WindowCompat.getInsetsController(window, root).apply {
            isAppearanceLightStatusBars = false
            isAppearanceLightNavigationBars = false
        }
        web.loadData(LOADING, "text/html", "utf-8")
        waitForCurator()

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                // the page closes its own panels and goes back a screen first; only when it's on the home screen
                // with nothing open does Back leave the app (it keeps playing)
                web.evaluateJavascript("window.curatorBack ? String(window.curatorBack()) : 'none'") { r ->
                    val handled = r?.trim('"') == "true"
                    if (!handled) {
                        val list = web.copyBackForwardList()
                        val prev = if (list.currentIndex > 0) list.getItemAtIndex(list.currentIndex - 1).url else null
                        if (r?.trim('"') == "none" && prev != null && prev.startsWith(home)) web.goBack()
                        else moveTaskToBack(true)
                    }
                }
            }
        })
    }

    private fun waitForCurator() {
        val main = Handler(Looper.getMainLooper())
        thread(name = "wait-for-curator") {
            for (i in 0 until 240) {                     // up to two minutes on a first run
                try {
                    val c = URL(home + "api/version").openConnection() as HttpURLConnection
                    c.connectTimeout = 500; c.readTimeout = 1000
                    if (c.responseCode == 200) { main.post { web.loadUrl(home) }; return@thread }
                } catch (_: Exception) {
                }
                Thread.sleep(500)
            }
            main.post { web.loadData(FAILED, "text/html", "utf-8") }
        }
    }

    private fun openOutside(u: Uri) {
        try { startActivity(Intent(Intent.ACTION_VIEW, u)) } catch (_: Exception) {}
    }

    // Deliberately no web.onPause() here: the page keeps playing in the background.

    companion object {
        private const val STYLE = "<meta name=viewport content='width=device-width'><body style='margin:0;height:100vh;" +
            "display:grid;place-items:center;background:#0B0B0C;color:#bbb;font:15px system-ui'>"
        const val LOADING = "$STYLE<p>The Curator is waking up…</p>"
        const val FAILED = "$STYLE<p>The Curator didn't start. Close it and open it again.</p>"
    }
}
