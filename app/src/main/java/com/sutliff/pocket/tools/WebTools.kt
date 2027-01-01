package com.sutliff.pocket.tools

import android.content.Context
import android.text.Html
import android.util.Log
import com.sutliff.pocket.AgentApp
import com.sutliff.pocket.telemetry.Telemetry
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.Json
import okhttp3.FormBody
import okhttp3.OkHttpClient
import okhttp3.Request
import java.util.concurrent.TimeUnit

import android.app.Activity
import android.graphics.Outline
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.ViewOutlineProvider
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import java.util.concurrent.CountDownLatch

/**
 * Web search + fetch tools.
 *
 * web_search uses an OkHttp POST to DuckDuckGo's HTML endpoint
 * (https://html.duckduckgo.com/html/) instead of an ephemeral WebView.
 * The WebView approach never fired onPageFinished in this environment
 * (even attached to the Activity content view), causing a 30s hang.
 * The HTML endpoint returns server-rendered result links/snippets that are
 * parsed with regex — fast, deterministic, no rendering dependency.
 *
 * web_fetch similarly fetches the page with OkHttp and extracts readable text.
 */
class WebSearchTool : Tool {
    private val tag = "WebSearchTool"
    override val name = "web_search"
    override val description =
        "Search the web and return result titles, snippets, and URLs. " +
            "Use web_fetch to read a static result page, or web_render for JS-rendered pages."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("query") {
                put("type", "string")
                put("description", "Search query")
            }
            putJsonObject("max_results") {
                put("type", "integer")
                put("description", "Max results to return (default 8)")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("query")) }
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .callTimeout(BoundedProcessOutput.WEB_CALL_TIMEOUT_SECONDS, TimeUnit.SECONDS)
        .build()

    override fun execute(args: Map<String, String>): String {
        val query = args["query"] ?: return "Error: no query"
        val maxResults = (args["max_results"]?.toIntOrNull() ?: 8).coerceIn(1, 20)
        val app = AgentApp.instance ?: run {
            Log.e(tag, "execute failed: no app context")
            return "Error: no app context"
        }
        val startMs = System.currentTimeMillis()
        Log.d(tag, "start query_len=${query.length} max_results=$maxResults")
        Telemetry.log(app, "web_search_start", mapOf("query_length" to query.length.toString(), "max_results" to maxResults.toString()))

        return try {
            val body = FormBody.Builder().add("q", query).build()
            val request = Request.Builder()
                .url("https://html.duckduckgo.com/html/")
                .post(body)
                .header("User-Agent", "Mozilla/5.0 (Linux; Android 14; Pixel 6a) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
                .header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
                .header("Accept-Language", "en-US,en;q=0.9")
                .build()
            client.newCall(request).execute().use { response ->
                val durationMs = System.currentTimeMillis() - startMs
                if (!response.isSuccessful) {
                    val msg = "Error: search HTTP ${response.code} for: $query"
                    Log.e(tag, msg)
                    Telemetry.log(app, "web_search_error", mapOf("error" to "http_${response.code}", "duration_ms" to durationMs.toString()))
                    return msg
                }
                val bodyRead = response.body?.byteStream()?.use { BoundedProcessOutput.readBounded(it) }
                    ?: BoundedProcessOutput.BoundedRead("", false)
                val html = bodyRead.text
                Log.d(tag, "response code=${response.code} html_len=${html.length} truncated=${bodyRead.truncated} duration_ms=$durationMs")

                val titleRegex = Regex("""<a[^>]*class="result__a"[^>]*href="([^"]*)"[^>]*>(.*?)</a>""", RegexOption.DOT_MATCHES_ALL)
                val snippetRegex = Regex("""<a[^>]*class="result__snippet"[^>]*>(.*?)</a>""", RegexOption.DOT_MATCHES_ALL)

                val titles = titleRegex.findAll(html).toList()
                val snippets = snippetRegex.findAll(html).map { it.groupValues[1] }.toList()
                Log.d(tag, "parsed titles=${titles.size} snippets=${snippets.size}")

                val results = mutableListOf<String>()
                for (i in titles.indices) {
                    if (results.size >= maxResults) break
                    val rawUrl = titles[i].groupValues[1]
                    val url = unwrapDdgUrl(rawUrl)
                    val title = stripTags(titles[i].groupValues[2])
                    val snippet = if (i < snippets.size) stripTags(snippets[i]) else ""
                    if (title.isBlank() && url.isBlank()) continue
                    results.add("${results.size + 1}. $title\n   URL: $url\n   $snippet".trimEnd())
                }

                Log.d(tag, "done result_count=${results.size} duration_ms=$durationMs")
                Telemetry.log(app, "web_search_done", mapOf("tier" to "ddg", "result_count" to results.size.toString(), "duration_ms" to durationMs.toString(), "query_length" to query.length.toString()))
                if (results.isEmpty()) {
                    Telemetry.log(app, "web_search_error", mapOf("error" to "no_results", "duration_ms" to durationMs.toString()))
                    return "No results found for: $query"
                }
                ToolTextPolicy.cap("TIER:ddg\n" + results.joinToString("\n\n"))
            }
        } catch (e: Exception) {
            val durationMs = System.currentTimeMillis() - startMs
            Log.e(tag, "exception: ${e.message}", e)
            Telemetry.log(app, "web_search_error", mapOf("error" to (e.message ?: "unknown"), "duration_ms" to durationMs.toString()))
            "Error: ${e.message}"
        }
    }

    private fun unwrapDdgUrl(raw: String): String {
        return try {
            if (raw.contains("uddg=")) {
                val u = java.net.URI(raw)
                val q = u.query?.split("&")?.firstOrNull { it.startsWith("uddg=") }?.substringAfter("=")
                if (!q.isNullOrBlank()) java.net.URLDecoder.decode(q, "UTF-8") else raw
            } else {
                raw
            }
        } catch (e: Exception) {
            raw
        }
    }

    private fun stripTags(s: String): String =
        Html.fromHtml(s, Html.FROM_HTML_MODE_LEGACY).toString().replace(Regex("\\s+"), " ").trim()
}

/**
 * Page fetcher: fetches a URL with OkHttp and returns readable text.
 */
class WebFetchTool : Tool {
    private val tag = "WebFetchTool"
    override val name = "web_fetch"
    override val description =
        "Fetch a static web page and return its readable text content (no JavaScript). " +
            "Use after web_search to read a specific result. For JavaScript-rendered/SPA pages use web_render instead."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("url") {
                put("type", "string")
                put("description", "URL to fetch")
            }
            putJsonObject("max_chars") {
                put("type", "integer")
                put("description", "Max characters to return (default 4000)")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("url")) }
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .callTimeout(BoundedProcessOutput.WEB_CALL_TIMEOUT_SECONDS, TimeUnit.SECONDS)
        .build()

    override fun execute(args: Map<String, String>): String {
        val url = args["url"] ?: return "Error: no url"
        val maxChars = (args["max_chars"]?.toIntOrNull() ?: 4000).coerceIn(500, 20000)
        val app = AgentApp.instance ?: run {
            Log.e(tag, "execute failed: no app context")
            return "Error: no app context"
        }
        val startMs = System.currentTimeMillis()
        Log.d(tag, "start url=$url max_chars=$maxChars")
        Telemetry.log(app, "web_fetch_start", mapOf("url_length" to url.length.toString(), "max_chars" to maxChars.toString()))

        return try {
            val request = Request.Builder()
                .url(url)
                .get()
                .header("User-Agent", "Mozilla/5.0 (Linux; Android 14; Pixel 6a) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
                .header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
                .header("Accept-Language", "en-US,en;q=0.9")
                .build()
            client.newCall(request).execute().use { response ->
                val durationMs = System.currentTimeMillis() - startMs
                if (!response.isSuccessful) {
                    val msg = "Error: fetch HTTP ${response.code} for: $url"
                    Log.e(tag, msg)
                    Telemetry.log(app, "web_fetch_error", mapOf("error" to "http_${response.code}", "duration_ms" to durationMs.toString()))
                    return msg
                }
                val bodyRead = response.body?.byteStream()?.use { BoundedProcessOutput.readBounded(it) }
                    ?: BoundedProcessOutput.BoundedRead("", false)
                val html = bodyRead.text
                Log.d(tag, "response code=${response.code} html_len=${html.length} truncated=${bodyRead.truncated} duration_ms=$durationMs")
                val cleanedHtml = html
                    .replace(Regex("<script[^>]*>.*?</script>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE)), "")
                    .replace(Regex("<style[^>]*>.*?</style>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE)), "")
                val text = Html.fromHtml(cleanedHtml, Html.FROM_HTML_MODE_LEGACY).toString()
                    .replace(Regex("\\s+"), " ").trim()
                Log.d(tag, "done cleaned_len=${text.length} duration_ms=$durationMs")
                Telemetry.log(app, "web_fetch_done", mapOf("result_length" to text.length.toString(), "duration_ms" to durationMs.toString()))
                if (text.isBlank()) "No content extracted from: $url" else ToolTextPolicy.cap(text, maxChars)
            }
        } catch (e: Exception) {
            val durationMs = System.currentTimeMillis() - startMs
            Log.e(tag, "exception: ${e.message}", e)
            Telemetry.log(app, "web_fetch_error", mapOf("error" to (e.message ?: "unknown"), "duration_ms" to durationMs.toString()))
            "Error: ${e.message}"
        }
    }
}


// ─── WebView renderer (JS-capable) + granular extraction ─────────────────────

object WebRenderManager {
    // Cap for live WebView extraction, aligned with the HTTP body cap in
    // BoundedProcessOutput (512,000). The JS below stops collecting lines
    // past it and slices its return value; Kotlin re-caps the decoded
    // string before the outline/find/section modes process it, so a huge
    // rendered page cannot OOM the agent. (The WebView bridge has already
    // materialised the returned string by then, which is why the in-page
    // slice is the primary bound and the Kotlin cap is defense in depth.)
    const val MAX_EXTRACTED_CHARS: Int = 512_000

    // JS runs INSIDE the rendered page and returns clean markdown (not raw HTML).
    // Doing the DOM walk in-page avoids shipping ~700KB of markup (scripts,
    // JSON-LD, ad blobs) across the evaluateJavascript bridge, and sidesteps the
    // \u003c escaping bug that made Html.fromHtml a no-op on escaped markup.
    // Strips nav/header/footer/aside/script/style/noise, promotes h1-h6 to
    // markdown headings, keeps links/p/lists/br structure, de-dupes blank lines.
    private val EXTRACT_JS = """
        (function () {
          try {
            var doc = document;
            var LIMIT = ${MAX_EXTRACTED_CHARS};
            var NOISE = 'script,style,noscript,svg,canvas,template,iframe,nav,header,footer,aside,form,button,select,textarea,.ads,.advertisement,.advert,.sidebar,.menu,.nav,.footer,.header,.cookie-banner,[role="navigation"],[role="banner"],[role="complementary"],[aria-hidden="true"]';
            // Prefer the main content root when present.
            var root = doc.querySelector('article, main, #mw-content-text, .mw-parser-output, #content, [role="main"]') || doc.body || doc.documentElement;
            var clone = root.cloneNode(true);
            // Remove noise from the clone (never mutate the live page).
            var rm = clone.querySelectorAll(NOISE);
            for (var i = 0; i < rm.length; i++) { if (rm[i].parentNode) rm[i].parentNode.removeChild(rm[i]); }

            function inlineText(el) {
              // Walk text nodes, expanding <a> to "text (href)" and <br> to newline.
              var out = '';
              function walk(n) {
                if (n.nodeType === 3) { out += n.nodeValue; return; }
                if (n.nodeType !== 1) return;
                var tag = n.tagName.toLowerCase();
                if (tag === 'br') { out += '\n'; return; }
                if (tag === 'a') {
                  var href = n.getAttribute('href') || '';
                  var label = (n.textContent || '').replace(/\s+/g, ' ').trim();
                  if (label) out += label + (href && href.charAt(0) !== '#' ? ' (' + href + ')' : '');
                  return;
                }
                var kids = n.childNodes;
                for (var j = 0; j < kids.length; j++) walk(kids[j]);
              }
              var c = el.childNodes;
              for (var k = 0; k < c.length; k++) walk(c[k]);
              return out.length > LIMIT ? out.slice(0, LIMIT) : out;
            }

            var lines = [];
            var usedChars = 0;
            var wasTruncated = false;
            function addLine(s) {
              if (wasTruncated) return;
              if (usedChars + s.length > LIMIT) { wasTruncated = true; return; }
              lines.push(s);
              usedChars += s.length + 1;
            }
            function push(s) { s = (s || '').replace(/\s+/g, ' ').trim(); if (s) addLine(s); }

            (function walk(el) {
              if (!el || !el.childNodes) return;
              if (wasTruncated) return;
              var kids = el.childNodes;
              for (var i = 0; i < kids.length; i++) {
                if (wasTruncated) return;
                var n = kids[i];
                if (n.nodeType !== 1) continue;
                var tag = n.tagName.toLowerCase();
                var m = /^h([1-6])$/.exec(tag);
                if (m) {
                  addLine('');
                  push('#'.repeat(parseInt(m[1], 10)) + ' ' + inlineText(n));
                  addLine('');
                } else if (tag === 'p' || tag === 'blockquote') {
                  push(inlineText(n));
                  addLine('');
                } else if (tag === 'li') {
                  push('- ' + inlineText(n));
                } else if (tag === 'pre' || tag === 'code') {
                  // Indent code so lines like "# comment" aren't parsed as
                  // markdown headings by the Kotlin outline/find layer.
                  var codeText = (n.textContent || '').trim();
                  codeText.split('\n').forEach(function (cl) { addLine('    ' + cl); });
                } else if (tag === 'tr') {
                  var cells = n.querySelectorAll('th,td');
                  var vals = [];
                  for (var c = 0; c < cells.length; c++) vals.push((cells[c].textContent || '').replace(/\s+/g, ' ').trim());
                  if (vals.length) addLine(vals.join(' | '));
                } else if (tag === 'table') {
                  addLine('');
                  walk(n);
                  addLine('');
                } else {
                  walk(n);
                }
              }
            })(clone);

            // Collapse 3+ blank lines to one blank line, trim edges.
            var text = lines.join('\n').replace(/\n{3,}/g, '\n\n').trim();
            if (wasTruncated || text.length > LIMIT) {
              return text.slice(0, LIMIT) + '\n...[output truncated]';
            }
            return text;
          } catch (e) {
            return '';
          }
        })()
    """.trimIndent()

    private val json = Json { ignoreUnknownKeys = true }

    // evaluateJavascript returns a JSON string literal: decode with a real
    // JSON parser so \u003c / \n / \" are all handled correctly.
    private fun decodeJsString(s: String?): String {
        if (s.isNullOrBlank()) return ""
        return try { json.decodeFromString<String>(s) } catch (e: Exception) { s }
    }

    // Handle for the one live web_render PiP. Process-wide singleton: a new
    // render dismisses the previous PiP so they never stack up.
    private class PipView(
        val container: FrameLayout,
        val webView: WebView,
        val overlay: View,
        val exitButton: TextView,
        val closeButton: TextView,
        var expanded: Boolean = false,
        var pendingExtract: Runnable? = null
    )

    @Volatile
    private var activePip: PipView? = null

    private fun pipButton(activity: Activity, label: String): TextView =
        TextView(activity).apply {
            text = label
            textSize = 14f
            setTextColor(0xFFFFFFFF.toInt())
            gravity = Gravity.CENTER
            val bg = GradientDrawable()
            bg.setColor(0xCC000000.toInt())
            bg.cornerRadius = dp(activity, 8).toFloat()
            background = bg
            val p = dp(activity, 6)
            setPadding(p, p / 2, p, p / 2)
            isClickable = true
            elevation = 4f
        }

    private fun smallPipParams(activity: Activity): FrameLayout.LayoutParams =
        FrameLayout.LayoutParams(dp(activity, 260), dp(activity, 180)).apply {
            gravity = Gravity.TOP or Gravity.END
            topMargin = dp(activity, 72)
            rightMargin = dp(activity, 12)
        }

    private fun statusBarHeight(activity: Activity): Int {
        val id = activity.resources.getIdentifier("status_bar_height", "dimen", "android")
        return if (id > 0) activity.resources.getDimensionPixelSize(id) else dp(activity, 24)
    }

    private fun fullPipParams(activity: Activity): FrameLayout.LayoutParams =
        FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.MATCH_PARENT
        ).apply {
            gravity = Gravity.FILL
            // Keep the fullscreen PiP below the system status bar so the
            // top-right ✕ Exit button is actually visible and tappable.
            topMargin = statusBarHeight(activity)
        }

    // Must be called on the UI thread.
    private fun dismissPipOnUi() {
        val pip = activePip ?: return
        pip.pendingExtract?.let { pip.webView.removeCallbacks(it) }
        pip.pendingExtract = null
        pip.container.parent?.let { (it as? ViewGroup)?.removeView(pip.container) }
        try { pip.webView.destroy() } catch (e: Exception) { Log.w("WebRenderManager", "destroy threw", e) }
        activePip = null
        Log.d("WebRenderManager", "pip_dismissed")
    }

    private fun expandPipOnUi() {
        val pip = activePip ?: return
        if (pip.expanded) return
        val activity = pip.container.context as? Activity ?: return
        pip.expanded = true
        pip.container.layoutParams = fullPipParams(activity)
        pip.container.bringToFront()
        pip.overlay.visibility = View.GONE
        pip.closeButton.visibility = View.GONE
        pip.exitButton.visibility = View.VISIBLE
        Log.d("WebRenderManager", "pip_expanded")
    }

    private fun collapsePipOnUi(activity: Activity) {
        val pip = activePip ?: return
        if (!pip.expanded) return
        pip.expanded = false
        pip.container.layoutParams = smallPipParams(activity)
        pip.exitButton.visibility = View.GONE
        pip.closeButton.visibility = View.VISIBLE
        pip.overlay.visibility = View.VISIBLE
        Log.d("WebRenderManager", "pip_collapsed")
    }

    // Fresh WebView per render (stale JS-context state broke repeat renders).
    // The PiP itself is now PERSISTENT: it stays on screen after extraction so
    // the user can tap to expand it fullscreen, and dismiss it with the ✕.
    fun render(activity: Activity, url: String, timeoutMs: Long): String {
        val latch = CountDownLatch(1)
        Log.d("WebRenderManager", "start url=$url timeoutMs=$timeoutMs")
        var html: String? = null
        var error: String? = null

        activity.runOnUiThread {
            try {
                // Replace any previous PiP before adding a new one.
                dismissPipOnUi()

                val wv = WebView(activity)
                wv.settings.javaScriptEnabled = true
                wv.settings.domStorageEnabled = true
                wv.settings.loadWithOverviewMode = true
                wv.settings.useWideViewPort = true
                wv.settings.textZoom = 80
                wv.setInitialScale(80)
                wv.settings.userAgentString =
                    "Mozilla/5.0 (Linux; Android 14; Pixel 6a) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
                val client = object : WebViewClient() {
                    override fun onPageFinished(view: WebView?, finishedUrl: String?) {
                        Log.d("WebRenderManager", "onPageFinished url=$finishedUrl")
                        val pip = activePip
                        val extractRunnable = Runnable {
                            val current = activePip
                            if (current == null || current !== pip) {
                                // stale: pip dismissed/replaced before the delayed extract fired
                                latch.countDown()
                                return@Runnable
                            }
                            current.pendingExtract = null
                            try {
                                view?.evaluateJavascript(
                                    EXTRACT_JS
                                ) { value ->
                                    if (activePip !== current) {
                                        latch.countDown()
                                        return@evaluateJavascript
                                    }
                                    Log.d("WebRenderManager", "evaluateJs callback value_len=${value?.length ?: 0}")
                                    val (capped, truncated) = BoundedProcessOutput.cap(decodeJsString(value), MAX_EXTRACTED_CHARS)
                                    if (truncated) Log.d("WebRenderManager", "extracted text truncated at $MAX_EXTRACTED_CHARS chars")
                                    html = capped
                                    latch.countDown()
                                }
                            } catch (e: Exception) {
                                Log.e("WebRenderManager", "evaluateJavascript threw", e)
                                if (error == null) error = e.message
                                latch.countDown()
                            }
                        }
                        if (pip != null) {
                            pip.pendingExtract?.let { view?.removeCallbacks(it) }
                            pip.pendingExtract = extractRunnable
                        }
                        view?.postDelayed(extractRunnable, 1500)
                    }

                    // Main-frame errors only: this overload also fires for subresources
                    // (ads, trackers), which must not mark a rendered page as failed.
                    override fun onReceivedError(
                        view: WebView?,
                        request: WebResourceRequest?,
                        webError: WebResourceError?
                    ) {
                        if (request?.isForMainFrame != true) return
                        if (error == null) error = "WebView error ${webError?.errorCode}: ${webError?.description}"
                    }
                }
                wv.webViewClient = client
                wv.webChromeClient = WebChromeClient()

                val container = FrameLayout(activity)
                container.tag = "webrender_pip"
                val radius = dp(activity, 16).toFloat()
                container.outlineProvider = object : ViewOutlineProvider() {
                    override fun getOutline(view: View, outline: Outline) {
                        outline.setRoundRect(0, 0, view.width, view.height, radius)
                    }
                }
                container.clipToOutline = true
                val bg = GradientDrawable()
                bg.setColor(0xDD222222.toInt())
                bg.cornerRadius = radius
                container.background = bg
                container.elevation = 16f

                // WebView first (bottom), then a tap-catching overlay, then buttons on top.
                container.addView(wv, FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT
                ))
                val overlay = View(activity).apply {
                    setBackgroundResource(android.R.color.transparent)
                    setOnClickListener { expandPipOnUi() }
                }
                container.addView(overlay, FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT
                ))

                val closeButton = pipButton(activity, "✕").apply {
                    visibility = View.VISIBLE
                    setOnClickListener { dismissPipOnUi() }
                }
                container.addView(closeButton, FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { gravity = Gravity.TOP or Gravity.END; topMargin = dp(activity, 4); rightMargin = dp(activity, 4) })

                val exitButton = pipButton(activity, "✕ Exit").apply {
                    visibility = View.GONE
                    setOnClickListener { collapsePipOnUi(activity) }
                }
                container.addView(exitButton, FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { gravity = Gravity.TOP or Gravity.END; topMargin = dp(activity, 12); rightMargin = dp(activity, 12) })

                container.isClickable = true
                container.setOnClickListener { expandPipOnUi() }

                val root = activity.window.decorView as? ViewGroup
                root?.addView(container, smallPipParams(activity))
                activePip = PipView(container, wv, overlay, exitButton, closeButton)
                Log.d("WebRenderManager", "pip_added rounded=true zoom=80")
                wv.loadUrl(url)
            } catch (e: Exception) {
                error = e.message
                latch.countDown()
            }
        }

        val ok = latch.await(timeoutMs, TimeUnit.MILLISECONDS)
        if (!ok && error == null) error = "Timed out waiting for page render (${timeoutMs}ms)"
        // On failure (main-frame load error, extraction exception, or timeout) dismiss the PiP so
        // it doesn't linger over the UI showing an error page; on success it intentionally stays.
        // Wait for the UI-thread dismiss so the stale postDelayed extract runnable is actually
        // removed before we return (task 133) — a plain async post races the pending callback.
        if (error != null) {
            val dismissed = CountDownLatch(1)
            activity.runOnUiThread {
                try {
                    dismissPipOnUi()
                } finally {
                    dismissed.countDown()
                }
            }
            dismissed.await(2, TimeUnit.SECONDS)
        }
        Log.d("WebRenderManager", "await ok=$ok error=$error html_len=${html?.length ?: 0}")
        // PiP intentionally left visible on success — the WebView stays alive with the page loaded.

        Log.d("WebRenderManager", "done html_len=${html?.length ?: 0} error=$error")
        // Error wins over extracted text: `error` is only set for real failures
        // (main-frame onReceivedError, extraction exception, timeout) and is
        // already treated as fatal above (PiP dismissed). But the WebView still
        // fires onPageFinished for its internal error page, so on a main-frame
        // failure EXTRACT_JS returns that error page's text -- returning html
        // first would mask the failure and bypass the "Error:" check in
        // WebRenderTool.execute.
        return when {
            !error.isNullOrBlank() -> "Error: $error"
            !html.isNullOrBlank() -> html ?: ""
            else -> ""
        }
    }

    private fun unquoteJs(s: String?): String {
        if (s.isNullOrBlank() || s == "null") return ""
        var v = s.trim()
        if (v.startsWith("\"") && v.endsWith("\"") && v.length >= 2) {
            v = v.substring(1, v.length - 1)
        }
        return v
            .replace("\\\\", "\\")
            .replace("\\\"", "\"")
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace("\\r", "\r")
    }

    private fun dp(activity: Activity, v: Int): Int =
        (v * activity.resources.displayMetrics.density).toInt()
}

class WebRenderTool : Tool {
    private val tag = "WebRenderTool"
    override val name = "web_render"
    override val description =
        "Render a web page in a real WebView (executes JavaScript; works for SPAs and JS-rendered " +
            "pages) and return readable text. PREFER this over web_fetch/web_search when the page is " +
            "JavaScript-rendered, an SPA, or empty without JS. Modes: full (default), outline " +
            "(headings/TOC), section (one heading), find (search text). Shows a rounded picture-in-picture " +
            "preview (PIP) top-right, zoomed out. Tap the PIP to expand it fullscreen; use the ✕ Exit " +
            "button at the top to collapse, or the ✕ on the PIP to dismiss it."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("url") { put("type", "string"); put("description", "URL to render") }
            putJsonObject("mode") {
                put("type", "string")
                put("description", "full | outline | section | find (default full)")
            }
            putJsonObject("query") { put("type", "string"); put("description", "For find mode: text to search") }
            putJsonObject("section") { put("type", "string"); put("description", "For section mode: heading text") }
            putJsonObject("max_chars") { put("type", "integer"); put("description", "Max chars (default 4000)") }
            putJsonObject("timeout_ms") { put("type", "integer"); put("description", "Render timeout ms (default 12000)") }
            putJsonObject("max_matches") { put("type", "integer"); put("description", "For find mode (default 8)") }
            putJsonObject("context_chars") { put("type", "integer"); put("description", "For find mode (default 240)") }
        }
        putJsonArray("required") { add(JsonPrimitive("url")) }
    }

    private val client = okhttp3.OkHttpClient.Builder()
        .connectTimeout(10, java.util.concurrent.TimeUnit.SECONDS)
        .readTimeout(20, java.util.concurrent.TimeUnit.SECONDS)
        .callTimeout(BoundedProcessOutput.WEB_CALL_TIMEOUT_SECONDS, TimeUnit.SECONDS)
        .build()

    private fun stripTags(s: String): String =
        android.text.Html.fromHtml(s, android.text.Html.FROM_HTML_MODE_LEGACY).toString()

    private val webRenderTruncatedMarker = "\n[... web_render truncated at max_chars ...]"

    // Compiled once here and reused by headingsOf (every line) and the find
    // loop (every match); previously these Regex objects were rebuilt per line
    // of the page and per find match.
    private val headingLineRegex = Regex("^(#{1,6})\\s+(.+)$")
    private val anchorNonAlphanumericRegex = Regex("[^a-z0-9]+")
    private val whitespaceRunRegex = Regex("\\s+")

    private fun cleanHtml(html: String): String =
        html
            .replace(Regex("<script[^>]*>.*?</script>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE)), "")
            .replace(Regex("<style[^>]*>.*?</style>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE)), "")
            .replace(Regex("<noscript[^>]*>.*?</noscript>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE)), "")

    private fun htmlToText(html: String): String {
        val cleaned = cleanHtml(html)
        // Promote headings to markdown so structure survives Html.fromHtml
        val promoted = Regex("<h([1-6])[^>]*>(.*?)</h\\1>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))
            .replace(cleaned) { m ->
                "\n" + "#".repeat(m.groupValues[1].toInt()) + " " + stripTags(m.groupValues[2]).trim() + "\n"
            }
        val raw = android.text.Html.fromHtml(promoted, android.text.Html.FROM_HTML_MODE_LEGACY).toString()
        val lines = raw.split('\n').map { it.replace(whitespaceRunRegex, " ").trim() }
        return lines.joinToString("\n").replace(Regex("\n{3,}"), "\n\n").trim()
    }

    private data class Heading(val level: Int, val text: String, val line: Int, val anchor: String)

    private fun headingsOf(text: String): List<Heading> {
        val out = mutableListOf<Heading>()
        text.lines().forEachIndexed { idx, line ->
            val m = headingLineRegex.matchEntire(line.trim())
            if (m != null) {
                val lvl = m.groupValues[1].length
                val t = m.groupValues[2].trim()
                val anchor = t.lowercase().replace(anchorNonAlphanumericRegex, "-").trim('-')
                out.add(Heading(lvl, t, idx + 1, anchor))
            }
        }
        return out
    }

    override fun execute(args: Map<String, String>): String {
        val url = args["url"] ?: return "Error: no url"
        val mode = (args["mode"] ?: "full").lowercase()
        val maxChars = (args["max_chars"]?.toIntOrNull() ?: 4000).coerceIn(500, 50000)
        val timeoutMs = (args["timeout_ms"]?.toIntOrNull() ?: 12000).coerceIn(3000, 60000)
        val query = args["query"] ?: ""
        val section = args["section"] ?: ""
        val maxMatches = (args["max_matches"]?.toIntOrNull() ?: 8).coerceIn(1, 50)
        val contextChars = (args["context_chars"]?.toIntOrNull() ?: 240).coerceIn(40, 4000)

        Log.d(tag, "start url=$url mode=$mode max_chars=$maxChars timeout_ms=$timeoutMs")
        val app = com.sutliff.pocket.AgentApp.instance
        val activity = com.sutliff.pocket.AgentApp.foregroundActivity?.get()

        // WebView path returns CLEAN MARKDOWN directly (DOM-extracted in JS).
        // Static fallback returns raw HTML and must be converted via htmlToText.
        val renderedText: String
        val fromWebView = activity != null
        if (activity != null) {
            renderedText = WebRenderManager.render(activity, url, timeoutMs.toLong())
        } else {
            Log.d(tag, "no foreground activity; falling back to static fetch")
            // Fallback: static fetch (no JS)
            val rawHtml = try {
                val req = okhttp3.Request.Builder().url(url).get()
                    .header("User-Agent", "Mozilla/5.0 (Linux; Android 14; Pixel 6a) AppleWebKit/537.36")
                    .build()
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) return "Error: HTTP ${resp.code} for $url"
                    val bodyRead = resp.body?.byteStream()?.use { BoundedProcessOutput.readBounded(it) }
                        ?: BoundedProcessOutput.BoundedRead("", false)
                    bodyRead.text
                }
            } catch (e: Exception) {
                return "Error: ${e.message}"
            }
            renderedText = rawHtml
        }
        Log.d(tag, "rendered len=${renderedText.length} (webview=$fromWebView)")
        if (renderedText.isBlank() || renderedText.startsWith("Error:")) {
            return renderedText.ifBlank { "No content rendered from: $url" }
        }

        // Only strip HTML if we came from the static path; the WebView JS already
        // produced clean markdown, so re-processing it would corrupt the output.
        val text = if (fromWebView) renderedText else htmlToText(renderedText)
        Log.d(tag, "done mode=$mode result_len=${text.length}")
        if (text.isBlank()) return "No readable text extracted from: $url"

        return when (mode) {
            "outline" -> {
                val hs = headingsOf(text)
                val outline = if (hs.isEmpty()) "No headings found in: $url" else buildString {
                    appendLine("# Outline: $url")
                    appendLine("Headings: ${hs.size}")
                    appendLine()
                    hs.forEach { h ->
                        appendLine("${"  ".repeat((h.level - 1).coerceAtLeast(0))}- [H${h.level}] ${h.text} (line ${h.line}, #${h.anchor})")
                    }
                }
                ToolTextPolicy.cap(outline, maxChars)
            }
            "find" -> {
                if (query.isBlank()) return "Error: find mode requires 'query'"
                val matches = mutableListOf<String>()
                var count = 0
                var truncated = false
                val re = Regex(Regex.escape(query), RegexOption.IGNORE_CASE)
                // Hoisted out of the match loop (computed once for the whole page):
                // the heading list and the start offset of every line. Matches come
                // from findAll in ascending order, so a single pointer walks
                // lineStarts monotonically instead of counting newlines in a fresh
                // substring copy for every match. Semantics are unchanged: lineNo
                // is still (newlines before the match) + 1, and nearest is still
                // the last heading on or before that line.
                val hs = headingsOf(text)
                val lineStarts = mutableListOf(0)
                for (i in text.indices) {
                    if (text[i] == '\n') lineStarts.add(i + 1)
                }
                var lineIdx = 0
                re.findAll(text).forEach { m ->
                    if (count >= maxMatches) { truncated = true; return@forEach }
                    count++
                    while (lineIdx + 1 < lineStarts.size && lineStarts[lineIdx + 1] <= m.range.first) lineIdx++
                    val lineNo = lineIdx + 1
                    val start = (m.range.first - contextChars).coerceAtLeast(0)
                    val end = (m.range.last + 1 + contextChars).coerceAtMost(text.length)
                    val snippet = text.substring(start, end).replace(whitespaceRunRegex, " ").trim()
                    val prefix = if (start > 0) "…" else ""
                    val suffix = if (end < text.length) "…" else ""
                    // nearest preceding heading (from the hoisted list)
                    val nearest = hs.lastOrNull { it.line <= lineNo }
                    val sec = if (nearest != null) " | section: ${nearest.text} (#${nearest.anchor})" else ""
                    matches.add("## Match $count — line $lineNo$sec\n$prefix$snippet$suffix")
                }
                val findOut = buildString {
                    appendLine("# Find: \"$query\"")
                    appendLine("URL: $url")
                    appendLine("Matches: ${matches.size}" + if (truncated) " (more available)" else "")
                    appendLine()
                    if (matches.isEmpty()) appendLine("No matches found.")
                    else matches.forEach { appendLine(it); appendLine() }
                }
                ToolTextPolicy.cap(findOut, maxChars)
            }
            "section" -> {
                val q = (if (section.isNotBlank()) section else query).trim()
                if (q.isBlank()) return "Error: section mode requires 'section'"
                val hs = headingsOf(text)
                val idx = hs.indexOfFirst { h ->
                    h.text.equals(q, ignoreCase = true) || h.anchor.equals(q.lowercase().replace(Regex("[^a-z0-9]+"), "-"), ignoreCase = true) ||
                        h.text.contains(q, ignoreCase = true)
                }
                if (idx < 0) {
                    return buildString {
                        appendLine("Section not found: \"$q\"")
                        appendLine("Available: ${hs.take(25).joinToString(", ") { it.text }}")
                    }
                }
                val h = hs[idx]
                // slice text lines from heading line to next heading of <= level
                val lines = text.lines()
                val startIdx = (h.line - 1).coerceIn(0, lines.size)
                val endIdx = hs.drop(idx + 1).firstOrNull { it.level <= h.level }?.line?.minus(1)?.coerceAtLeast(startIdx)
                    ?: lines.size
                val body = lines.subList(startIdx, endIdx.coerceAtMost(lines.size)).joinToString("\n").trim()
                val trimmed = if (body.length > maxChars) body.take(maxChars) + webRenderTruncatedMarker else body
                buildString {
                    appendLine("# Section: ${h.text}")
                    appendLine("URL: $url  |  Anchor: #${h.anchor}  |  Level: H${h.level}")
                    appendLine()
                    appendLine(trimmed)
                }
            }
            else -> {
                if (text.length <= maxChars) text else text.take(maxChars) + "\n\n[... truncated at $maxChars of ${text.length} chars ...]"
            }
        }
    }
}
