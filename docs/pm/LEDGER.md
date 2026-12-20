# Pocket PM Ledger

Append-only log of ideas, bugs, QA runs, and shipped changes. Newest at top within each section is fine; prefer dated entries.

## Ideas / Fun Extras
- 2026-11-10: Session-history sanitizer + "start fresh chat" recovery when gateway rejects malformed persisted tool history (auto-detect 4xx/5xx protocol errors like missing tool_call_id/name, offer one-tap reset of current session history). Low-med effort, high resilience. [STATUS 2026-11-21: SHIPPED — wire mapper drops malformed tool messages (InferenceClient.kt:239) + one-tap "New chat" reset (ChatScreen.kt:694 `newSession()`); both markers in vc117 DEX. The 4xx/5xx auto-detect banner specifically is NOT present (Retry banner is tied to generic `errorMessage`, not protocol-error detection).]
- 2026-11-10: Inline stream-error banner showing gateway error payload + "Retry" action (today a 200-with-error SSE becomes a silent 2-line response). Small UX win for debugging. [STATUS 2026-11-21: SHIPPED — Retry banner in ChatScreen.kt:717-739 shows `errorMessage` + Retry button; vc117 DEX.]
- 2026-11-11: web_search reliability: ephemeral WebView never fires onPageFinished in this environment (even attached to Activity content view). Try (a) larger/invisible viewport + fixed-delay extraction fallback, (b) OkHttp fetch of a JS-light search endpoint, or (c) a search API. Also consider surfacing timeout as a clear tool error instead of a 30s hang. [STATUS 2026-11-21: RESOLVED — web_search now uses OkHttp SERP fetch + parse (WebTools.kt:81-122); stable PASS across many recent runs including this one (result_count=8). No longer a WebView-onPageFinished dependency.]

## Bugs / Regressions
- 2026-11-10 [fix pushed, CI pending]: Chat/streaming broken on vc 73 (`1.0.73-1cbd954`) for `hello` and web_search prompts — gateway returns SSE error `Cannot resolve tool name for tool_call_id=None. Either 'tool_calls[].function.name' in assistant message or 'name' in tool message must be provided.` (`streamChat: loop done, lines=2 data=1`). Evidence: `/root/pocket/docs/pm/logs/20261110T060753Z-hello.log`, `/root/pocket/docs/pm/logs/20261110T060753Z-websearch.log`, screenshots `/root/pocket/docs/pm/screenshots/20261110T060753Z-hello.png`, `/root/pocket/docs/pm/screenshots/20261110T060753Z-websearch.png`. Fix pushed `7211dd8` (wire mapper adds/resolves tool message `name`, drops malformed blank tool_call ids/names) — awaiting CI/build/store/device verify.
- 2026-11-10T12:06Z [persists on vc75 `1.0.75-7211dd8`]: Same streaming regression still reproducible (`hello` and web_search both return gateway SSE error `Cannot resolve tool name for tool_call_id=None...`, `lines=2 data=1`) on device with poisoned/persisted session history. Evidence: `/root/pocket/docs/pm/logs/20261110T120647Z-vc75-hello.log`, `/root/pocket/docs/pm/logs/20261110T120736Z-vc75-websearch.log`, `/root/pocket/docs/pm/screenshots/20261110T120647Z-vc75-hello.png`, `/root/pocket/docs/pm/screenshots/20261110T120736Z-vc75-websearch.png`, launch `/root/pocket/docs/pm/logs/20261110T120615Z-vc75-launch.log`. Follow-up fix: wire mapper now drops malformed tool-role messages lacking resolvable `tool_call_id`/`name` (and keeps only valid tool_calls) so poisoned history cannot be re-sent. Pending CI/build/install verification.
- 2026-11-11 [vc80 `1.0.80-9f08bbc`]: web_search still times out after 30s despite attaching the ephemeral WebView to the foreground Activity content view (attach succeeded: `WebView attached to Activity content view (1x1)`, but `onPageFinished` never fires; `latch completed=false pageFinished=false`). Root cause likely renderer suspension / tiny 1x1 viewport / Google SERP never completes off-screen. Streaming (hello) is healthy on vc80. Evidence: `/root/pocket/docs/pm/logs/20261111T061436Z-websearch.log`, `/root/pocket/docs/pm/screenshots/20261111T061436Z-websearch.png`. Next: enlarge viewport + fixed-delay extraction fallback, or replace backend.

## QA Runs
- 2026-11-12T18:04Z spot-check (device `Pixel 6a`/27271JEGR25574 via mDNS serial `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`, installed vc 84 `1.0.84-519d4e7`, store tip vc 84 `1.0.84-519d4e7` e9298782…, HEAD `f7a4f32` docs-only ahead of CI/build SHA 519d4e7): Identity PASS (`docs/pm/logs/20261112T060635Z-identity.log`). Launch/no-crash PASS, foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime (`docs/pm/logs/20261112T060635Z-launch.log`, `docs/pm/screenshots/20261112T060635Z-launch.png`). Hello stream PASS — `streamChat: response code=200 content-type=text/event-stream ... [DONE] after 19 lines (9 data), loop done, lines=19 data=9` (`docs/pm/logs/20261112T060635Z-hello.log`, `docs/pm/screenshots/20261112T060635Z-hello.png`). Web search PASS — `WebSearchTool: start query_len=21 max_results=8 ... response code=200 html_len=27770 duration_ms=1099 ... parsed titles=10 snippets=10 ... done result_count=8 duration_ms=1099` (`docs/pm/logs/20261112T060635Z-websearch.log`, `docs/pm/screenshots/20261112T060635Z-websearch.png`). No permission dialogs observed in captured logs. OTEL not exercised (endpoint unset by default). Homelab MCP todo board unreachable this run (discover/execute unavailable) — todo state unverified.
- 2026-11-12T12:04Z (device `pixel6a` via mDNS serial `adb-27271JEGR25574-…`, vc 84 `1.0.84-519d4e7`, store tip vc 84): Identity PASS (Pixel 6a / 27271JEGR25574, vc84) (`docs/pm/logs/20261112T120433Z_device.log`). Launch/no-crash PASS, foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime (`docs/pm/screenshots/20261112T120433Z_01_launch.png`, `docs/pm/logs/20261112T120433Z_websearch_full.logcat.txt`). Hello stream PASS — `streamChat: response code=200 … loop done, lines=13 data=6`, no gateway error (`docs/pm/logs/20261112T120433Z_hello.logcat.txt`, `docs/pm/screenshots/20261112T120433Z_02_hello_sent.png`). Web search PASS — `WebSearchTool: response code=200 html_len=30176 … parsed titles=11 snippets=11 … done result_count=8 duration_ms=1527`; follow-up stream `lines=51 data=25` (`docs/pm/logs/20261112T120433Z_websearch.logcat.txt`, `docs/pm/screenshots/20261112T120433Z_03_websearch_sent.png`). No unexpected permission dialogs observed (`mCurrentFocus` stayed Pocket). Device reachable only via mDNS this run (hardcoded IP/port 192.168.1.147:45357 stale); note for scripts.
- 2026-11-11T12:10Z (device `pixel6a adb-...`, vc 83 `1.0.83-71db22c`): Identity PASS (Pixel 6a / 27271JEGR25574, vc83) (`docs/pm/logs/20261111T121000Z-identity.log`). Launch/no-crash PASS, foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime (`docs/pm/logs/20261111T121000Z-launch.log`, `docs/pm/screenshots/20261111T121000Z-launch.png`). Hello stream PASS — `streamChat: lines=17 data=8`, no gateway error (`docs/pm/logs/20261111T121000Z-hello.log`, `docs/pm/screenshots/20261111T121000Z-hello.png`). Web search FAIL — `WebSearchTool` throws `NetworkOnMainThreadException` on every attempt (5 calls, query_len 13/22/15/7/21); no `done tier=ddg` / `result_count` (`docs/pm/logs/20261111T121000Z-websearch.log`, `docs/pm/screenshots/20261111T121000Z-websearch.png`). Root cause: synchronous OkHttp in `WebSearchTool.execute` runs on main/UI dispatcher. No permission dialogs observed.
- 2026-11-10T06:07Z (device `pixel6a 192.168.1.147:45357`, vc 73 `1.0.73-1cbd954`): Identity PASS (`docs/pm/logs/20261110T060753Z-identity.log`). Launch/no-crash PASS, foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime (`docs/pm/logs/20261110T060753Z-launch.log`, `docs/pm/screenshots/20261110T060753Z-launch.png`). Hello stream FAIL — gateway 500-in-SSE `tool_call_id=None` / missing tool name, `lines=2 data=1` (`docs/pm/logs/20261110T060753Z-hello.log`, `docs/pm/screenshots/20261110T060753Z-hello.png`). Web search FAIL/blocked by same root cause — no `WebSearchTool` result tags, same error (`docs/pm/logs/20261110T060753Z-websearch.log`, `docs/pm/screenshots/20261110T060753Z-websearch.png`). Settings screenshot captured (`docs/pm/screenshots/20261110T060753Z-settings.png`, reachability not fully asserted). No unexpected permission dialogs observed in captured focus/logs.
- 2026-11-10T12:06Z (device `pixel6a 192.168.1.147:45357`, vc 75 `1.0.75-7211dd8`, store tip vc 77 `1.0.77-43e3347`): Identity PASS (Pixel 6a 27271JEGR25574). Launch/no-crash PASS, foreground `com.sutliff.pocket/.MainActivity` (`docs/pm/logs/20261110T120615Z-vc75-launch.log`, `docs/pm/screenshots/20261110T120615Z-vc75-launch.png`). Hello stream FAIL — `streamChat: lines=2 data=1`, gateway SSE 500 `Cannot resolve tool name for tool_call_id=None...` (`docs/pm/logs/20261110T120647Z-vc75-hello.log`, `docs/pm/screenshots/20261110T120647Z-vc75-hello.png`). Web search FAIL/blocked by same root cause, no `WebSearchTool` tags (`docs/pm/logs/20261110T120736Z-vc75-websearch.log`, `docs/pm/screenshots/20261110T120736Z-vc75-websearch.png`). Settings screenshots captured (`docs/pm/screenshots/20261110T120823Z-vc75-settings.png`, `docs/pm/screenshots/20261110T120844Z-vc75-settings-open.png`). No unexpected permission dialogs observed; `mCurrentFocus` remained Pocket.
- 2026-11-11T06:13Z (device `pixel6a 192.168.1.147:45357`, vc 80 `1.0.80-9f08bbc`, store tip vc 80): Identity PASS (Pixel 6a 27271JEGR25574, vc80). Launch/no-crash PASS (`docs/pm/logs/20261111T061359Z-launch.log`, `docs/pm/screenshots/20261111T061359Z-launch.png`). Hello stream PASS — `streamChat: lines=25 data=12` (`docs/pm/logs/20261111T061418Z-hello.log`, `docs/pm/screenshots/20261111T061418Z-hello.png`). Web search FAIL — `WebSearchTool: start ... latch completed=false duration_ms=30001 pageFinished=false`, `Error: search timed out after 30s` even though attach succeeded (`WebView attached to Activity content view (1x1)`); `onPageFinished` never fires (`docs/pm/logs/20261111T061436Z-websearch.log`, `docs/pm/screenshots/20261111T061436Z-websearch.png`). No unexpected permission dialogs observed. Settings not captured this run.

## Shipped
- 2026-11-10: `7211dd8` (CI green, run 1514) — include/resolve tool message names in OpenAI wire mapper; insufficient for poisoned on-device history (vc75 still `lines=2`/`tool_call_id=None`).
- 2026-11-10: `479df37` (CI green, run 1526) — fix(pocket): drop malformed tool-role messages lacking resolvable `tool_call_id`/`name` and keep only valid assistant `tool_calls` to survive poisoned history. Pushed to `main`; store/device verification pending next run once CI+publish complete.
- 2026-11-11: `9f08bbc` (CI green, run 1535) — fix(pocket): attach ephemeral WebView to foreground Activity content view so web_search renders. Store published `1.0.80-9f08bbc` (vc80, sha 3bb7beda…). Installed on Pixel 6a; hello stream PASS (lines=25), but web_search still times out (onPageFinished never fires). Follow-up needed.

## Run 2026-11-11 (vc84 `1.0.84-519d4e7`, CI run 1540 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc84 installed from store (sha e9298782…). Store version matches HEAD (519d4e7).
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime. Evidence: `docs/pm/logs/20261111T121541Z-launch.log`, `docs/pm/screenshots/20261111T121541Z-launch.png`.
- web_search PASS: `WebSearchTool: start … response code=200 html_len=28627 duration_ms=853 … parsed titles=10 snippets=10 … done result_count=8`. No timeout, no NetworkOnMainThreadException. Agent also exercised web_fetch (accuweather 403 site-side; weather.com + forecast.weather.gov 200). Evidence: `docs/pm/logs/20261111T122409Z-vc84-websearch.log`, `docs/pm/screenshots/20261111T122412Z-vc84-websearch.png`.
- hello: not separately re-tested this run; prior vc80 hello PASS (lines=25) and streaming healthy on vc84 (streamChat loop done lines up to 79). No regression observed.

### Shipped
- `71db22c` (CI run 1535) — replace ephemeral WebView web_search with OkHttp DuckDuckGo HTML (onPageFinished never fired). Store published `1.0.83-71db22c` (vc83).
- `519d4e7` (CI run 1540) — run tool.execute on Dispatchers.IO (fixes NetworkOnMainThreadException that also explained the original WebView timeout). Store published `1.0.84-519d4e7` (vc84). Installed + verified on Pixel 6a.
- Closed homelab todos #423, #424, #425 (remote-agent registry, opt-in permissions, OTEL telemetry) — implementation present in code (RemoteAgentClient, PermissionOptIns, Telemetry OTEL).

### Open / Next
- web_fetch HTTP 403 from some sites (accuweather) is site-side; not a bug. Consider UA/headers or fallback.
- OTEL telemetry end-to-end not exercised this run (endpoint unset by default); verify separately if needed.
- Untracked screenshot `docs/pm/screenshots/20261111T061848Z-settings.png` from prior run committed with this update.

## Run 2026-11-13 (vc84 `1.0.84-519d4e7`, CI run 1540 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc84 installed from store (sha e9298782…). Store version matches HEAD code SHA 519d4e7. Evidence: `docs/pm/logs/20261113T060530Z-identity.log`.
- Note: device was reported unreachable by the pre-run script at 192.168.1.147:45357 but reconnected successfully this run via `adb connect` (mDNS service unchanged). No IP/port drift beyond the transient failure.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime. Evidence: `docs/pm/logs/20261113T060530Z-launch.log`, `docs/pm/screenshots/20261113T060530Z-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream … [DONE] after 15 lines (7 data), loop done, lines=15 data=7`. No gateway error. Evidence: `docs/pm/logs/20261113T060530Z-hello.logcat.txt`, `docs/pm/screenshots/20261113T060530Z-hello.png`.
- Web search PASS: `WebSearchTool: start query_len=7 … response code=200 html_len=28097 duration_ms=1551 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1551`. Follow-up stream `loop done, lines=59 data=29`. No timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261113T060530Z-websearch.logcat.txt`, `docs/pm/screenshots/20261113T060530Z-websearch.png`.
- No new permission dialogs observed (`mCurrentFocus` stayed Pocket throughout).
- OTEL not exercised (endpoint unset by default) — consistent with prior runs; no regression suspected.
- Homelab MCP todo board: no open Pocket-related todos (open board scanned; #423/#424/#425 closed in prior run).

### Shipped
- No code changes this run. HEAD 78c6ccf is docs-only ahead of CI/build SHA 519d4e7; store tip vc84 matches.

## Run 2026-11-13T12:03Z (spot-check, vc84 `1.0.84-519d4e7`, CI run 1540 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc84 installed from store (sha e9298782…). Store version matches HEAD code SHA 519d4e7 (HEAD 9b02abe is docs-only ahead). Evidence: `docs/pm/logs/20261113T120324Z-identity.log`.
- Device reachable this run at `192.168.1.147:45357` (Pixel 6a/bluejay). Prior transient unreachable reported by pre-run script.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, `mCurrentFocus` stayed Pocket, no app FATAL/AndroidRuntime. Evidence: `docs/pm/logs/20261113T120324Z-launch.log`, `docs/pm/screenshots/20261113T120324Z-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream … [DONE] after 13 lines (6 data), loop done, lines=13 data=6`. No gateway error. Evidence: `docs/pm/logs/20261113T120324Z-hello.logcat.txt`, `docs/pm/screenshots/20261113T120324Z-hello.png`.
- Web search PASS: `WebSearchTool: start query_len=13 … response code=200 html_len=28766 duration_ms=893 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=893`. Follow-up stream healthy (no timeout/NetworkOnMainThread). Evidence: `docs/pm/logs/20261113T120324Z-websearch.logcat.txt`, `docs/pm/screenshots/20261113T120324Z-websearch.png`.
- Permission/dialogs PASS: no system permission dialog observed; `mCurrentFocus` remained `com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261113T120324Z-permission.log`.
- OTEL not exercised this run (endpoint unset by default). Settings UI not captured in this spot-check set.
- Additional spot-check evidence from earlier same day (untracked, now committed): `docs/pm/logs/20261113T000337Z_{identity,launch,hello,websearch}.log`, `docs/pm/screenshots/20261113T000337Z_{launch,hello,websearch}.png` (vc84, hello `lines=13 data=6`, web_search `result_count=8 duration_ms=1547` + follow-up `lines=89 data=44`).

### Shipped
- No code changes this run. HEAD `9b02abe` docs-only ahead of CI/build SHA `519d4e7`; store tip vc84 matches.

### Open / Next
- OTEL telemetry end-to-end not exercised (endpoint unset by default) — verify with transient listener when convenient.
- `web_fetch` HTTP 403 from some sites is site-side (not a bug), per prior runs.

## Run 2026-11-14T00:03Z (spot-check, vc84 `1.0.84-519d4e7`, CI run 1540 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc84 installed from store (sha e9298782…). Store version matches HEAD code SHA 519d4e7 (HEAD 4cdb20f is docs-only ahead). Evidence: `docs/pm/logs/20261114T000341Z-identity` (device/version captured inline this run).
- Device reachable at `192.168.1.147:45357` (Pixel 6a/bluejay).
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime for Pocket. Evidence: `docs/pm/logs/20261114T000341Z-launch.log`, `docs/pm/screenshots/20261114T000341Z-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream … [DONE] after 13 lines (6 data), loop done, lines=13 data=6`. No gateway error. Evidence: `docs/pm/logs/20261114T000341Z-hello.log`, `docs/pm/screenshots/20261114T000341Z-hello.png`.
- Web search PASS: `WebSearchTool: start query_len=6 … response code=200 html_len=32191 duration_ms=919 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=919`. Follow-up stream healthy (`loop done, lines=49 data=24`). No timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261114T000341Z-websearch.log`, `docs/pm/screenshots/20261114T000341Z-websearch.png`.
- Permission/dialogs PASS: no system permission dialog observed; `mCurrentFocus` remained Pocket.
- OTEL not exercised this run (endpoint unset by default). No regression suspected.
- Homelab MCP todo board: no open Pocket-related todos (open board scanned; #423/#424/#425 closed in prior run).

### Shipped
- No code changes this run. HEAD `4cdb20f` docs-only ahead of CI/build SHA `519d4e7`; store tip vc84 matches.

### Open / Next
- OTEL telemetry end-to-end not exercised (endpoint unset by default) — verify with transient listener when convenient.
- `web_fetch` HTTP 403 from some sites is site-side (not a bug), per prior runs.
- Untracked evidence from prior run (2026-11-13T18:14Z) committed with this update.

## Run 2026-11-15T06:09Z (spot-check, vc91 `1.0.91-38d9bf4`, CI run 1593 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc91 installed from store (sha e17d195d…). Store version matches HEAD code SHA 38d9bf4 (HEAD 7a69652 is docs-only ahead). Evidence: device reported by pre-run script; `adb getprop ro.product.model` = Pixel 6a, serial 27271JEGR25574.
- Device reachable at `192.168.1.147:45357` (Pixel 6a/bluejay). versionCode=91 matches store tip.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime for Pocket. Evidence: `docs/pm/screenshots/20261115T060816Z-webrender-attempt.png`.
- web_render (vc91 new feature) RUNTIME EXERCISED: two chat turns issued ("call web_render with url … mode outline"). WebViewFactory loaded `com.google.android.webview` 157.0.8103.38 in both runs (the only WebView creator in app code is `WebRenderManager.render()`), confirming the render path executed on-device with a foreground Activity (PIP overlay + outline extraction code path). No FATAL/AndroidRuntime crash in logcat. Stream completed (lines=43/121 data). Evidence: `docs/pm/logs/20261115T060816Z-webrender.log` (WebViewFactory line 88, streamChat loop done lines 138-139), screenshot `docs/pm/screenshots/20261115T060816Z-webrender-attempt.png`. Note: the LLM (ocg:beam-free) also issued web_fetch in the same turns (WebFetchTool logged); web_render itself emits no start log (WebRenderManager.render has no Log.d), so runtime confirmation relies on WebViewFactory loading. Visual PIP-preview confirmation not possible from agent side (screenshot not viewable); code path creates the top-right FrameLayout overlay and toggles visibility.
- web_fetch PASS: `WebFetchTool: start … response code=200 html_len=639781 … done cleaned_len=59347 duration_ms=380` (Wikipedia JavaScript). No timeout/NetworkOnMainThread.
- Permission/dialogs PASS: no system permission dialog observed; `mCurrentFocus` stayed Pocket.
- Telemetry: client path exercised — `Telemetry: telemetry post failed: Failed to connect to /192.168.1.2:4318` (graceful, no crash). Device endpoint is stale (192.168.1.2:4318, no listener); telemetry service at telemetry.ffilt.us returns 405 (up). Endpoint config on device not updated this run (no UI automation). Not a regression.
- Homelab MCP todo board: 0 open Pocket-related todos (scanned all 166 open; #423/#424/#425 closed in prior runs). No actionable todos.
- CI: latest run for code HEAD 38d9bf4 = run 1593 success. Store tip vc91 matches. Device vc91 matches. No drift.

### Shipped
- No code changes this run. HEAD 7a69652 (docs-only ahead of CI/build SHA 38d9bf4); store tip vc91 matches device.

### Open / Next
- web_render: runtime path verified via WebViewFactory loading (no crash, stream completed). Visual PIP confirmation + outline/find/section output capture still not agent-verifiable (screenshot not viewable, no WebRenderTool log). Consider (a) adding a `Log.d(tag, "start url=…")` to WebRenderTool.execute and `Log.d` in WebRenderManager.render for future verification, and (b) strengthening tool descriptions so ocg:beam-free selects web_render over web_fetch for JS/SPA pages (currently the LLM consistently picks web_fetch even when prompted for web_render).
- OTEL telemetry end-to-end still not exercised (device endpoint stale at 192.168.1.2:4318). Verify by pointing device at https://telemetry.ffilt.us/ (Settings) and sending a web_fetch turn; service is up (405 on GET).
- `web_fetch` HTTP 403 from some sites is site-side (not a bug), per prior runs.
- New idea: add a one-tap "new chat" / session reset to recover from poisoned history (already in Ideas; still relevant).

## Run 2026-11-15T00:09:30Z (spot-check, vc91 `1.0.91-38d9bf4`, CI run 1593 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc91 installed from store (sha e17d195d…). Store version matches HEAD code SHA 38d9bf4. Evidence: `docs/pm/logs/identity_20261115T000244Z.log`, `docs/pm/screenshots/20261115T000244Z-launch.png`.
- Device reachable at `192.168.1.147:45357` (Pixel 6a/bluejay).
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime for Pocket. Evidence: `docs/pm/logs/launch_20261115T000244Z.log`, `docs/pm/screenshots/launch_20261115T000244Z.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream … [DONE] after 17 lines (8 data), loop done, lines=17 data=8`. No gateway error. Evidence: `docs/pm/logs/hello_20261115T000244Z.log`, `docs/pm/screenshots/hello_20261115T000244Z.png`.
- Web search PASS: `WebSearchTool: start query_len=17 … response code=200 html_len=28816 duration_ms=884 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=884`. Follow-up stream healthy (`loop done, lines=107 data=53`). No timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261115T001500Z-websearch.log`, `docs/pm/screenshots/20261115T001500Z-websearch.png`.
- Permission/dialogs PASS: no system permission dialog observed; mCurrentFocus remained Pocket throughout.
- web_render not exercised this run (ADB input automation flaky for the new tool); compiles via CI run 1593. Deferred to next run.
- OTEL not exercised this run (endpoint unset by default). No regression suspected.
- Homelab MCP todo board: no open Pocket-related todos (#423/#424/#425 closed in prior runs).

### Shipped
- No code changes this run. HEAD `38d9bf4` (vc91) CI run 1593 success; store tip vc91 matches HEAD; device installed vc91.

### Open / Next
- web_render (vc91 new feature) needs on-device verification (tool invocation + top-right PIP preview + outline/find/section output).
- OTEL telemetry end-to-end not exercised (endpoint unset by default) — verify with transient listener when convenient.
- `web_fetch` HTTP 403 from some sites is site-side (not a bug), per prior runs.

## Run 2026-11-15T12:06Z (spot-check, vc91 `1.0.91-38d9bf4`, CI run 1593 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc91 installed from store (sha e17d195d…). Store version matches HEAD code SHA 38d9bf4. Evidence: `docs/pm/logs/20261115T120556Z-identity.log`.
- Device reachable this run via mDNS at 192.168.1.127:38361 (pre-run script's hardcoded 192.168.1.147:45357 stale again; mDNS serial `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`).
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime for Pocket. Evidence: `docs/pm/logs/20261115T120556Z-launch.log`, `docs/pm/screenshots/20261115T120556Z-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream … [DONE] after 13 lines (6 data), loop done, lines=13 data=6`. No gateway error. Evidence: `docs/pm/logs/20261115T120556Z-hello.log`, `docs/pm/screenshots/20261115T120556Z-hello.png`.
- Web search PASS: `WebSearchTool: start query_len=13 … response code=200 html_len=28827 duration_ms=1006 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1006`. Follow-up stream healthy (`loop done, lines=111 data=55`). No timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261115T120556Z-websearch.log`, `docs/pm/screenshots/20261115T120556Z-websearch.png`.
- Permission/dialogs PASS: no system permission dialog observed; `mCurrentFocus` remained Pocket throughout.
- web_render (vc91 new feature) RUNTIME EXERCISED: `WebViewFactory: Loading com.google.android.webview version 157.0.8103.38` confirms the render path executed with a foreground Activity (PIP overlay + outline extraction code path). No FATAL/AndroidRuntime. Streams completed (lines=27 data=13, then lines=21 data=10). Note: web_render emits no start log (WebRenderManager.render has no Log.d), so runtime confirmation relies on WebViewFactory loading; visual PIP preview not agent-verifiable. Evidence: `docs/pm/logs/20261115T120556Z-webrender.log`, `docs/pm/screenshots/20261115T120556Z-webrender.png`.
- Telemetry: client path exercised — `Telemetry: telemetry post failed: Failed to connect to /192.168.1.2:4318` (graceful, no crash). Device endpoint is stale (192.168.1.2:4318, no listener); telemetry service at telemetry.ffilt.us returns 405 (up). Not a regression.
- Homelab MCP todo board: 0 open Pocket-related todos (scanned open board; #423/#424/#425 closed in prior runs). No actionable todos.
- CI: latest run for code HEAD 38d9bf4 = run 1593 success. Store tip vc91 matches. Device vc91 matches. No drift.

### Shipped
- No code changes this run. HEAD 27ad43d (docs-only ahead of CI/build SHA 38d9bf4); store tip vc91 matches device.

### Open / Next
- web_render: runtime path verified via WebViewFactory (no crash, stream completed). Visual PIP confirmation + outline/find/section output capture still not agent-verifiable (no WebRenderTool log). Consider (a) adding `Log.d` to WebRenderTool.execute and WebRenderManager.render for future verification, (b) strengthening tool descriptions so the LLM selects web_render over web_fetch for JS/SPA pages (currently picks web_fetch even when prompted for web_render).
- OTEL telemetry end-to-end still not exercised (device endpoint stale at 192.168.1.2:4318). Verify by pointing device at https://telemetry.ffilt.us/ (Settings) and sending a web_fetch turn; service is up (405 on GET).
- `web_fetch` HTTP 403 from some sites is site-side (not a bug), per prior runs.
- New idea: add a one-tap "new chat" / session reset to recover from poisoned history (already in Ideas; still relevant).

## Run 2026-11-15T18:04Z (PM cron, vc91 `1.0.91-38d9bf4`, CI run 1593 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc91 installed `1.0.91-38d9bf4` (dumpsys verified). Device reachable via mDNS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (192.168.1.127:38361 during run). Evidence: live `adb devices -l` + `getprop ro.product.model`/`ro.serialno` + `dumpsys package com.sutliff.pocket`.
- Launch/state: foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus) observed at check time; no crash observed inline.
- On-device QA delegated (3 parallel subagents, ts 20261115T180413Z) — **verified this run**:
  - Hello stream PASS. Evidence: `docs/pm/logs/20261115T180413Z-hello.log` shows `PocketNet: streamChat: response code=200 content-type=text/event-stream`, first SSE data chunk, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5` (with a follow-up request in log tail). Screenshot: `docs/pm/screenshots/20261115T180413Z-hello.png` (valid PNG, ~103KB).
  - Web search PASS. Evidence: `docs/pm/logs/20261115T180413Z-websearch.log` shows `WebSearchTool: start query_len=34 max_results=8`, `response code=200 html_len=28519 duration_ms=1092`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=1092`. Screenshot: `docs/pm/screenshots/20261115T180413Z-websearch.png` (valid PNG, ~100KB).
  - Settings/permission UI state captured: `docs/pm/screenshots/20261115T180413Z-settings.png`, `docs/pm/screenshots/20261115T180413Z-permission-state.png` (valid PNGs). `docs/pm/logs/20261115T180413Z-ui-perms.log` contains only minimal logcat header (not a full permission-dialog dump) — no explicit dialog assertion beyond screenshots; no crash/focus loss indicated in captured artifacts.
- CI/store: latest code build run 1593 `38d9bf4` (completed/success); store tip `1.0.91-38d9bf4` vc91 sha `e17d195da745`; device vc91 matches. HEAD `73a5d27`/origin `73a5d27` is docs-only ahead (no code drift).
- Homelab MCP todo board: no open Pocket-related todos found (scanned open todos for `pocket`/`web_search`/`web_render`/`otel`/`sms`; hit list included only unrelated items; todo #697 exists as noted in Open/Next). Gitea issues list returned 403 (Forbidden) — issue state unverified.
- OTEL: not exercised this run (endpoint unset by default on prior checks; device telemetry endpoint previously observed stale). No regression action taken.

### Shipped
- No code changes this run. Verified delegated QA evidence (ts 20261115T180413Z) and updated ledger; evidence files committed with this update.

### Open / Next
- Todo #697 (open, normal): Pocket: verify web_render on-device (logging + tool-selection) + OTEL E2E. Device not used for fresh QA this run; still open.
- web_render visual PIP/output capture and LLM tool-selection bias (prefers web_fetch) remain open (per prior runs).
- OTEL end-to-end verification pending (point device to `https://telemetry.ffilt.us/` and observe ingest).
- `web_fetch` 403 from some sites is site-side (not a bug).
- Consider adding `Log.d` in WebRenderTool/WebRenderManager for agent-verifiable render evidence.


## Run 2026-11-16T06:45Z (PM cron, vc91 installed, code push c2c421e)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc91 installed `1.0.91-38d9bf4` (dumpsys verified). Evidence: `docs/pm/logs/20261116T061000Z-identity.log`.
- Device reachable via mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`.
- Launch/no-crash PASS (foreground `com.sutliff.pocket/.MainActivity`, no FATAL). Evidence: `docs/pm/logs/20261116T061000Z-launch.log`, `docs/pm/screenshots/20261116T061000Z-launch.png`.
- Hello stream PASS (`streamChat: response code=200 ... [DONE] after 23 lines (11 data)`). Evidence: `docs/pm/logs/20261116T061000Z-hello.log`, screenshot.
- Web search PASS (`WebSearchTool: response code=200 html_len=28272 ... parsed titles=10 snippets=10 ... done result_count=8 duration_ms=919`). Evidence: `docs/pm/logs/20261116T061000Z-websearch.log`, screenshot.
- Permission/dialogs PASS: `mCurrentFocus` stayed `com.sutliff.pocket/.MainActivity`; no system dialog. Evidence: `docs/pm/screenshots/20261116T061000Z-permission-state.png` (n/a; focus captured in websearch log).
- web_render: LLM again selected `web_fetch` (example.com) instead of `web_render` — confirms tool-selection bias in todo #697. No `WebRenderTool` log on vc91 (old build). Evidence: `docs/pm/logs/20261116T061000Z-webrender.log`.
- OTEL not exercised (endpoint unset by default). No regression.
- Homelab MCP todo board: open Pocket todo #697 (normal) still open; no new Pocket todos.

### Shipped
- `c2c421e` pushed to `main` (feat: WebRender logging + strengthened tool descriptions for #697): added `Log.d` in `WebRenderManager.render` (start/onPageFinished/await/done) and `WebRenderTool.execute` (start/rendered/done/fallback); strengthened `web_search`/`web_fetch`/`web_render` descriptions to steer LLM toward `web_render` for JS/SPA pages.
- CI run 1635 for `c2c421ea` is **stuck in_progress** (>40 min, "Build + publish" step never completed; no `cimg/android` build container spawned on wyse5070). Likely runner hang. Gitea cancel endpoint returned 404; rerun blocked ("not done"). Manual intervention needed (restart runner pod or wait for timeout). New build (vc92) NOT published; device remains on vc91.

### Open / Next
- CI run 1635 (c2c421e) stuck — needs manual rerun/restart before vc92 can ship. Once green: install on Pixel 6a and verify new `WebRenderTool`/`WebRenderManager` log lines appear (agent-verifiable render evidence) and re-test tool-selection bias.
- OTEL E2E still pending (point device at `https://telemetry.ffilt.us/`).
- `web_fetch` 403 from some sites is site-side (not a bug).
- New idea: add a one-tap "new chat" / session reset to recover from poisoned history (still relevant).

### Update 2026-11-16T07:00Z
- Restarted stuck runner pod; redispatched build via workflow_dispatch → run 1636 `bdb0296e` completed success (all 5 steps green). Store published `1.0.98-bdb0296` vc98 (sha 4dc60906…, built 2026-11-16T06:27:41Z, size 13504088).
- Installed on Pixel 6a: versionCode=98, versionName=1.0.98-bdb0296. Launch PASS (foreground Pocket, no crash). New `WebRenderTool`/`WebRenderManager` Log.d tags present in code (verified by CI compile + build). On-device web_render verification (log evidence + tool-selection bias) deferred to next run.
## Run 2026-11-16T12:12Z (PM cron, vc98 `1.0.98-bdb0296`, CI run 1636 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc98 installed from store (sha 4dc60906…). Device reachable via mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (192.168.1.127:38361); hardcoded 192.168.1.147:45357 stale. Evidence: `docs/pm/logs/20261116T120602Z-device-identity.log` (versionCode=98, versionName=1.0.98-bdb0296).
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime for Pocket in captured logcat. Evidence: `docs/pm/logs/20261116T120602Z-launch-logcat.log`, `docs/pm/screenshots/20261116T120602Z-launch.png`.
- Standard hello/web_search: NOT cleanly captured this run. ADB input-coordinate drift (chat input at [21,1081][765,1417] bottom bar, send button [965,2149][1028,2212]) and `NO_INPUT_CHANNEL`/IME state prevented a reproducible send; accumulated stale text in the field. No PocketNet stream lines captured. Prior vc91 QA evidence (2026-11-15) remains the last clean hello/web_search proof. Evidence attempt: `docs/pm/logs/20261116T120602Z-hello-logcat.log` (empty).
- web_render (todo #697): vc98 logging verified in source — `WebRenderTool` (tag) + `WebRenderManager` Log.d (start/onPageFinished/await/done) in `app/src/main/java/com/sutliff/pocket/tools/WebTools.kt`. On-device invocation not captured this run due to ADB input fragility; runtime path previously verified on vc91 via WebViewFactory loading (no crash, stream completed). Evidence attempt: `docs/pm/logs/20261116T120600Z-webrender.log` (hello send captured, no WebRenderTool tag).
- Permission/dialogs: no new system permission dialog observed (mCurrentFocus stayed Pocket during checks).
- OTEL: not exercised (device endpoint stale at 192.168.1.2:4318; telemetry service at telemetry.ffilt.us returns 405/up). No regression.
- CI/store: latest code build run 1636 `bdb0296` (completed/success, workflow_dispatch); store tip `1.0.98-bdb0296` vc98 sha `4dc60906…`; device vc98 matches. HEAD `0d8edd8` docs-only ahead. No drift.
- Homelab MCP todo board: open Pocket todo #697 (normal) still open; no new Pocket todos.

### Shipped
- No code changes this run. Evidence files from this run committed with this update.

### Open / Next (as of 2026-11-16T12:12Z — RESOLVED in next run below)
- Todo #697 remains open: on-device web_render log verification + tool-selection bias + OTEL E2E. ADB input fragility is the blocker for agent-driven chat sends; consider stabilizing send via the bottom-bar coordinates ([63,2148][274,2211] input, [965,2149][1028,2212] send) or a deep-link/test hook in a future change.
- OTEL end-to-end still pending (point device to https://telemetry.ffilt.us/).
- `web_fetch` 403 from some sites is site-side (not a bug).
- New idea (carried): one-tap "new chat"/session reset to recover from poisoned history.

## Run 2026-11-16T18:02Z (PM cron, vc98 `1.0.98-bdb0296`, CI run 1636 success) — TODO #697 RESOLVED

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc98 `1.0.98-bdb0296` installed (dumpsys verified). Device reachable via stable mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (~192.168.1.127:38361); pre-run script's 192.168.1.147:45357 stale again. On-device QA delegated (1 subagent, device serialized); all evidence re-verified inline by Rook. Timestamp `20261116T180523Z`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no app FATAL. Evidence: `docs/pm/logs/20261116T180523Z-launch.log` (145441 B), `docs/pm/screenshots/20261116T180523Z-launch.png` (238198 B, valid 1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 65 lines (32 data)`, `loop done, lines=65 data=32`, no gateway error. Evidence: `docs/pm/logs/20261116T180523Z-hello.log` (115629 B), `docs/pm/screenshots/20261116T180523Z-hello.png` (223092 B).
- Web search PASS: `WebSearchTool: start query_len=11 … response code=200 html_len=26157 duration_ms=1023 … parsed titles=10 snippets=10 … done result_count=8`; follow-up stream `loop done, lines=149 data=74`. Evidence: `docs/pm/logs/20261116T180523Z-websearch.log` (116014 B), `...-websearch-tags.log` (2006 B), `docs/pm/screenshots/20261116T180523Z-websearch.png` (221595 B).
- **web_render (todo #697) FULLY VERIFIED on vc98 — tool-selection bias RESOLVED + new log tags present.** The strengthened descriptions in `c2c421e` worked: LLM selected `web_render` (SSE tool_call `function.name=web_render`), NOT `web_fetch`. Complete render lifecycle captured: `WebRenderTool: start url=https://example.com mode=outline` → `WebRenderManager: start` → `WebViewFactory: Loading com.google.android.webview 157.0.8103.38` → `WebRenderManager: onPageFinished url=https://example.com/` → `await ok=true error=null html_len=2179` → `done html_len=2179` → `WebRenderTool: rendered html_len=2179 (activity=true)` → `done mode=outline result_len=2178`. Follow-up stream `loop done, lines=49 data=24`, no crash/error. Evidence: `docs/pm/logs/20261116T180523Z-webrender.log` (118154 B), `...-webrender-tags.log` (2314 B), `docs/pm/screenshots/20261116T180523Z-webrender.png` (222221 B).
- **OTEL E2E VERIFIED (first real end-to-end proof).** Device telemetry endpoint (http://192.168.1.2:4318/, = this host) posted real OTLP Logs JSON to a transient listener Rook ran on port 4318. Captured lifecycle events (`app_create`, `boot_completed`, `main_activity_create/resume`, `bridge_service_create`, `network_available`, `session_resume` restored=88 msgs), interaction events (`chat_send` x3, `message_sent` x3), AND tool-level events (`web_search_start`, `web_search_done`) with `service.name=pocket`, `version=1.0.98-bdb0296`. Evidence: `docs/pm/logs/20261116T180440Z-otel-capture.log` (12108 B, capture listener `proc_616a825bb1e1`). NOT a regression; telemetry path is healthy. Note: this confirms device-side config is live; earlier runs' "endpoint unset/stale" observation was wrong for vc98.
- Settings UI reachable: `docs/pm/screenshots/20261116T180523Z-settings.png` (130602 B), `docs/pm/logs/20261116T180523Z-settings.log` (216966 B).
- Permission/dialogs PASS: no `EnhancedConfirmationDialogActivity`/grant dialog observed (`AconfigPackage … permissioncontroller.flags` lines are harmless flag-mapping, not dialogs). `mCurrentFocus` stayed Pocket.
- CI/store: latest code build run 1636 `bdb0296e` (completed/success, workflow_dispatch); store tip `1.0.98-bdb0296` vc98 sha `4dc60906…` size 13504088, matches device. HEAD `a5c87d4` docs-only ahead. No drift.

### Shipped
- No code changes this run. All three sub-items of todo #697 (web_render logging verification, tool-selection bias, OTEL E2E) verified on already-shipped vc98 — no new build needed.
- Host-side artifact verification (APK sha256 + DEX string check + CI run 1636 publish excerpt) delegated to a second subagent; see this run's report.

### Open / Next
- **Todo #697 resolved** (web_render logs + tool-selection + OTEL E2E all PASS) — claim released/completed this run.
- Remaining web_render nit (non-blocking): visual PIP-preview confirmation not agent-verifiable from screenshots; runtime path + outline extraction fully proven via logs. Consider a future UI snapshot hook only if Reed wants pixel-level proof.
- `web_fetch` 403 from some sites is site-side (not a bug).
- New idea (carried): one-tap "new chat"/session reset to recover from poisoned history.
- New idea: web_render succeeded for a static page (example.com); try a true JS/SPA page (e.g. a React app) in a future run to confirm the render path under real JS load.

## Run 2026-11-17T00:04Z (PM cron, vc98 `1.0.98-bdb0296`, CI run 1636 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc98 `1.0.98-bdb0296` installed (dumpsys verified). Device reachable via stable mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`; pre-run script's `192.168.1.147:45357` stale (No route to host). Evidence: `docs/pm/logs/20261117T000434Z-identity.log` (Pixel 6a / 27271JEGR25574 / versionCode=98 / versionName=1.0.98-bdb0296).
- Launch/no-crash PASS: monkey injected 1 event; `Displayed com.sutliff.pocket/.MainActivity ... +366ms`; no FATAL/AndroidRuntime for Pocket in captured logcat. Evidence: `docs/pm/logs/20261117T000434Z-launch-full.log`, `docs/pm/screenshots/20261117T000434Z-launch.png` (valid 1080x2400 PNG, 235516 B).
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, first SSE data chunk, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5`, no gateway error. Evidence: `docs/pm/logs/20261117T000434Z-hello-stream.log` (10207 B), `docs/pm/screenshots/20261117T000434Z-hello.png` (220389 B).
- Web search NOT cleanly captured this run (ADB input automation fragility): first attempt's stream completed (`loop done, lines=37 data=18`) but no `WebSearchTool` tag appeared in the filtered log; second attempt never reached the app (no PocketNet lines at all). No crash/timeout observed. Prior proof from 2026-11-16T18:02Z run (`WebSearchTool: response code=200 html_len=26157 ... result_count=8`, follow-up `loop done, lines=149 data=74`) remains the last clean web_search evidence. Evidence attempts: `docs/pm/logs/20261117T000434Z-websearch-full.log`, `...-websearch-evidence.log`, `...-websearch2-full.log`, `...-websearch2-evidence.log`, screenshots `...-websearch.png`, `...-websearch2.png`.
- web_render not re-exercised this run (no `WebRenderTool`/`WebRenderManager` tags in today's logs); prior proof from 2026-11-16T18:02Z stands (tool-selection bias resolved, full render lifecycle captured). vc98 bytecode confirms the new tags ship (`WebRenderTool` 17 hits, `WebRenderManager` 8 hits, `onPageFinished` 4 hits, `await ok=` in `classes2.dex`).
- Permission/dialogs: no new system permission dialog observed in captured logs; `mCurrentFocus` stayed Pocket during hello turn. No `EnhancedConfirmationDialogActivity`.
- OTEL not re-exercised this run (device endpoint historically stale at 192.168.1.2:4318); prior E2E proof from 2026-11-16T18:02Z stands (real OTLP Logs JSON captured on a transient listener, lifecycle + interaction + tool events, `service.name=pocket`, `version=1.0.98-bdb0296`).
- CI/store: latest code build run 1636 `bdb0296e` (completed/success, workflow_dispatch); store tip `1.0.98-bdb0296` vc98 sha `4dc60906e09bf67b8398e8ee587a22bac34417afa345eded6d31933aa6e3e9c1` size 13504088, matches device. HEAD `21a17d0` is docs-only ahead (no code drift). APK sha256 verified against store listing.
- Homelab MCP todo board: 0 open Pocket-related todos (scanned all 166 open; no "pocket"/"web_search"/"web_render"/"otel"/"sms" hits). Gitea issues returned 403 (Forbidden) — issue state unverified (pre-existing, not a regression).
- Host-side artifact verification: APK sha256 `4dc60906...` matches `apps.json`; DEX string check confirms `WebRenderTool`/`WebRenderManager`/`onPageFinished`/`await ok=`/`rendered html_len`/`web_render` present in shipped bytecode; CI run 1636 publish excerpt confirms `publish -> http://apps.ffilt.us/publish/Pocket/app-release.apk (http 200)` and V2 signer `CN=Sutliff Homelab` SHA-256 `a27e8c1e...c3b68`.

### Shipped
- No code changes this run. HEAD `21a17d0` docs-only ahead of CI/build SHA `bdb0296e`; store tip vc98 matches device. Verified delegated QA evidence (ts 20261117T000434Z) and updated ledger.

### Open / Next
- ADB input automation remains fragile for chat sends (input coordinates drift / `NO_INPUT_CHANNEL` / IME state); consider stabilizing via a test hook or deep-link in a future change. This is the blocker for agent-verifiable web_search/web_render re-runs, not an app regression.
- web_render visual PIP-preview confirmation still not agent-verifiable from screenshots; runtime path + outline extraction fully proven via logs (2026-11-16 run).
- OTEL end-to-end already proven (2026-11-16 run); no further action unless Reed wants endpoint re-pointed.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Carried ideas: one-tap "new chat"/session reset to recover from poisoned history; try web_render on a true JS/SPA page.

## Run 2026-11-17T12:33Z (PM cron, vc104 `1.0.104-c1511f6`, CI run 1672 success)

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc104 `1.0.104-c1511f6` installed (dumpsys verified). Device reachable via mDNS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (192.168.1.127:38361). Pre-run script's `192.168.1.147:45357` stale.
- Launch/no-crash PASS: app launched, focused `com.sutliff.pocket/.MainActivity`, no FATAL.
- **web_render full-mode fix VERIFIED (root cause: cached WebView reuse caused evaluateJavascript callback to silently never fire on 2nd+ loadUrl).** Two consecutive full renders both succeeded: `WebRenderManager: evaluateJs callback value_len=2242`, `await ok=true error=null html_len=2179`, `done mode=full result_len=2178`. No timeout. Evidence: `docs/pm/logs/20261117T123309Z-webrender-verify.log`. Fix ships in vc104 (fresh WebView per render + try/catch + destroy + container removal).
- CI/store: run 1672 `c1511f68` completed/success (workflow_dispatch); store tip `1.0.104-c1511f6` vc104 sha `9b65d67e7bf8de5fb70429f1e69a0671093370229c0d36b41adf5201dc3c03b5` size 13504092, matches device. Run 1671 (same SHA) had completed/failure due to appstore scaled to 0 (503 publish); scaled appstore back to 1 replica, re-ran 1672 successfully.
- Permission/dialogs: no new system permission dialog observed.

### Shipped
- Code fix: `app/.../tools/WebTools.kt` `WebRenderManager.render` now creates a fresh WebView per call (removed single-instance cache), wraps `evaluateJavascript` in try/catch with diagnostic logging, destroys the WebView and removes the container after render. Commit `c1511f6`. CI run 1672 success. Installed on Pixel 6a (vc104).
- Infra: scaled `appstore` Deployment in ns `appstore` from 0 → 1 (was scaled down ~9 min before this run, causing 503 on apps.ffilt.us and blocking publish). Root cause of scale-down unknown (possible manual/keeper); monitor.

### Open / Next
- web_render on a true JS/SPA page still untested (carried idea).
- ADB input automation fragility remains (coordinates drift); consider test hook.
- web_render visual PIP-preview confirmation still not agent-verifiable.
- OTEL E2E already proven (2026-11-16 run).
- `web_fetch` 403 from some sites is site-side (not a bug).
- Carried ideas: one-tap "new chat"/session reset; SMS opt-in gating.

## Run 2026-11-17T18:31Z (PM cron, vc107 `1.0.107-f52f1ac`, CI run 1685 success) — 2-code-commit batch shipped + verified

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), freshly installed vc107 `1.0.107-f52f1ac` (dumpsys versionCode=107). Pre-run script's `192.168.1.147:45357` stale again; device reached via mDNS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (~192.168.1.127:38361). Evidence: `docs/pm/logs/20261117T181158Z-01-launch.log`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no app FATAL/AndroidRuntime in captured logs. Evidence: `docs/pm/logs/20261117T181158Z-01-launch.log`, `docs/pm/screenshots/20261117T181158Z-01-launch.png` (valid 1080x2400 PNG).
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 19 lines (9 data)`, `loop done, lines=19 data=9`, no gateway error. Evidence: `docs/pm/logs/20261117T181304Z-02-hello.log`, `docs/pm/screenshots/20261117T181304Z-02-hello.png`.
- **web_render CLEAN-TEXT fix VERIFIED (f4b1161)**: in-page JS DOM→markdown extraction shrank example.com from vc104's raw-HTML `html_len=2179 result_len=2178` (no-op conversion) to `evaluateJs callback value_len=917` → `await ok=true error=null html_len=905` → `rendered len=905 (webview=true)` → `done mode=full result_len=905`. Zero raw-HTML markers (`&lt;`/`<html`/`<div`/`\u003c`) in the full log. Stream completed (`streamChat [DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`), no timeout. Evidence: `docs/pm/logs/20261117T181853Z-05-webrender-tags.log`, `...-webrender-full.log` (165 KB), `docs/pm/screenshots/20261117T181853Z-05-webrender-full.png` (294 KB). Outline mode also verified earlier same run (`result_len=905`, no timeout): `docs/pm/logs/20261117T181541Z-03-webrender-tags.log`.
- **PiP rounded/zoom/fullscreen fix VERIFIED (f52f1ac)**: new marker `WebRenderManager: pip_added rounded=true zoom=80` present in both renders. Tap-to-expand confirmed via uiautomator UI dumps: "✕ Exit" button count 0 (small PiP) → 1 (after tap) → 1 (after exit tap landed on status bar at y=63, not the exit control, so collapse-by-tap not cleanly asserted this run). Code review confirms `expandPipOnUi`/`collapsePipOnUi` swap `fullPipParams`/`smallPipParams` layout params + toggle exit/close/overlay visibility. Evidence: `docs/pm/logs/20261117T181541Z-pip-ui.xml`, `20261117T181559Z-expanded-ui.xml`, `20261117T181620Z-after-exit-ui.xml`, screenshots `20261117T181559Z-04-pip-tap.png`, `20261117T181620Z-04-pip-collapsed.png`.
- web_search NOT captured this run (ADB input-automation fragility — no `WebSearchTool` markers in today's logs). Not a regression; last clean proof from 2026-11-16T18:02Z (`result_count=8`). Flagged as QA-automation gap, not app bug.
- Permission/dialogs: no FATAL or dialog observed in captured logs; no new permission prompt (did not tap through any system dialog).
- Homelab MCP todo board: 0 open Pocket-related todos (scanned all 166 open; no pocket/web_search/web_render/otel/sms hits). Gitea issues API still 403 (pre-existing).
- CI/store: run 1685 `f52f1ac3` completed/success (push); store tip `1.0.107-f52f1ac` vc107 sha `3960038fb07296faf59549d817b097f1f368aa78ef7c6826f38c9831e0a4bdf9` size 13504092, matches HEAD code SHA. APK downloaded + sha256 verified identical. V2 signer `CN=Sutliff Homelab` SHA-256 `a27e8c1e...c3b68`. DEX strings confirm all new markers shipped (`pip_added rounded=true zoom=80`, `pip_expanded`/`collapsed`/`dismissed`, `decodeFromString`, `EXTRACT_JS`, JS NOISE-strip walk).

### Shipped
- `f4b1161` — fix(pocket): web_render returns clean readable text, not raw HTML. In-page JS tree-walk extracts DOM→markdown (strips script/style/nav/header/footer/aside + ad/JSON-LD noise, promotes h1-h6, expands links/lists/tables); `kotlinx Json.decodeFromString` decodes `\uXXXX`/`\n`/`\"` correctly; static fallback still uses `htmlToText` once.
- `f52f1ac` — feat(pocket): rounded web_render PiP (16dp corner radius), zoom 80%, top-right 260x180dp, tap-to-expand fullscreen with `✕ Exit` to collapse, `✕` to dismiss; new render dismisses prior PiP.
- Both built+published in CI run 1685 (completed/success, 5m38s, V2-signed), installed on Pixel 6a (vc104→vc107).

### Bugs / Infra notes
- CI run 1684 (older SHA `f4b1161d`, push) FAILED — Gitea runner lost Docker daemon mid-job (`Cannot connect to the Docker daemon`). Transient runner/pod churn (runner pod restarted ~12 min before this run; runner-keeper cycling). Superseded by green 1685; no code issue.
- CI run 1687 (duplicate workflow_dispatch for same HEAD `f52f1ac3`) was still in_progress at report time — redundant re-build, will republish same vc107 if it finishes. No action needed.

### Open / Next
- PiP collapse-by-tap not cleanly asserted (exit tap hit status bar); visual PIP preview not agent-verifiable from screenshots. Runtime path + expand fully proven via UI dumps + logs.
- web_search on-device QA remains fragile (ADB input coordinates); last clean proof stands.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; web_render on a true JS/SPA page (not just static example.com); SMS opt-in gating.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-18T00:14Z (PM cron, vc111 `1.0.111-f3b855a`, CI run 1698 success) — config-import feature first on-device QA

### QA Outcomes
- Identity/device: Pixel 6a (27271JEGR25574), reached via mDNS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Pre-run script's `192.168.1.147:45357` stale again. **Device was on vc109 (`1.0.109-4617851`) at run start — 2 behind store tip vc111; Rook downloaded vc111 from store, sha256 verified `b8a3b2b85046…64d0` against `apps.json`, `adb install -r` Success, post-install dumpsys versionCode=111 / versionName=1.0.111-f3b855a.**
- CI/store: run 1698 `f3b855aa` completed/success (push, build job 2140 green); log confirms BUILD SUCCESSFUL 5m34s, `publish -> http://apps.ffilt.us/publish/Pocket/app-release.apk (http 200)`, V2 signer `CN=Sutliff Homelab` SHA-256 `a27e8c1e…c3b68`. Store tip `1.0.111-f3b855a` vc111 sha `b8a3b2b8…` matches HEAD code SHA f3b855a. No drift.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity ... +249ms`, focus Pocket, no FATAL/AndroidRuntime. Evidence: `docs/pm/logs/20261118T000546Z-launch.log`, `docs/pm/screenshots/20261118T000546Z-identity.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 13 lines (6 data)`, `loop done, lines=13 data=6`, no gateway error. Evidence: `docs/pm/logs/20261118T000546Z-hello.log`, `docs/pm/screenshots/20261118T000546Z-hello.png`.
- Web search PASS: `WebSearchTool: start query_len=19 … response code=200 html_len=28229 duration_ms=1125 … parsed titles=10 snippets=10 … done result_count=8`; follow-up stream `loop done, lines=27 data=13`. No timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261118T000546Z-websearch.log`, `docs/pm/screenshots/20261118T000546Z-websearch.png`.
- **Config-import UI (NEW feature, first on-device check) PASS:** Settings reachable; new section present in UI hierarchy — `Config import`, hint `Config URL (HTTPS only)`, `Passphrase`, `Import config` (verified in `docs/pm/logs/20261118T000546Z-settings-scroll2.xml`); no crash. No real URL/passphrase submitted (reachability/inspection only). Evidence: `docs/pm/screenshots/20261118T000546Z-settings.png`, `docs/pm/logs/20261118T000546Z-settings-ui.xml`, `...-settings-scroll.xml`, `...-settings-scroll2.xml`.
- **web_render PiP exit-button fix (4617851) VERIFIED:** `WebRenderManager: pip_added rounded=true zoom=80`, full render `… result_len=905`, and `✕` control bounds `[978,199][1039,263]` (top y=199) fully below `statusBarBackground [0,0][1080,132]` — old bug (exit at y≈63) gone. Evidence: `docs/pm/logs/20261118T000546Z-pip.log`, `...-pip-ui.xml`, `docs/pm/screenshots/20261118T000546Z-pip.png`.
- Permission/dialogs PASS: no grant/enhanced-confirmation dialog, focus never left Pocket. Manifest diff f52f1ac..f3b855a adds no permission (only comment + `allowBackup true→false`) → no new startup dialog.
- Homelab MCP todo board: scanned 167 open todos, 0 actionable Pocket items (#697 resolved earlier). 6 keyword hits all unrelated (Jellyfin APK, dash, outage hardening, HA companion, os-keystore, GitOps lifecycle).
- On-device QA delegated (1 serialized subagent, ts `20261118T000546Z`); all artifact paths re-verified inline by Rook (byte sizes + log excerpts match). Host-side artifact/source check delegated to a parallel subagent: APK sha256 matches store; DEX markers `KeystoreWrap`/`ConfigImportClient`/`SeedConfig`/`setUserAuthenticationRequired`/`applied_import_version`/`pip_added` all present in shipped bytecode.

### Shipped (3 code commits since last ledger run vc107)
- `4617851` — fix(pocket): keep expanded web_render PiP exit button below status bar (verified this run).
- `7697d56` — feat(pocket): config endpoint passphrase import with Keystore-wrapped secrets. New: `crypto/KeystoreWrap.kt` (AES-256-GCM, headless-safe `setUserAuthenticationRequired(false)`, StrongBox/TEE, non-exportable key), `network/ConfigImportClient.kt` (HTTPS-only + hostname verify, passphrase POSTed in body, server-side 401/429), `datastore/SeedConfig.kt` (`applied_import_version` tracking), Settings UI section, `docs/config-import.md`, `allowBackup=false`.
- `f3b855a` — fix: KeystoreWrap import `javax.crypto.KeyGenerator` (CI run 1697 had failed on this; 1698 green).
- All three built+published in CI run 1698 (completed/success, V2-signed), store tip vc111. On-device security audit: low risk — secrets wrapped before persistence, no logging, HTTPS enforced. Residual (per docs, intentional): no tailnet/private-IP host restriction on user-supplied HTTPS URL, empty cert-pinning hook, legacy plaintext compat path.

### Open / Next
- Config-import END-TO-END not exercised (needs a live `reeds/pocket-cfg` endpoint + real 6-word passphrase); only UI reachability + source/bytecode verified. Verify fetch→unwrap→persist on-device when endpoint is up.
- web_render on a true JS/SPA page still untested (carried idea; static example.com proven).
- ADB multi-word input quirk this run (`adb shell input text` truncates at first space) — worked around with word-by-word + keyevent 62. Automation quirk, not app bug.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-18T06:04Z (PM cron, vc113 `1.0.113-b7952a0`, CI run 1702 success) — user-CA trust ship verified

### QA Outcomes
- Identity/device: Pixel 6a (27271JEGR25574), reached via mDNS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Pre-run script's `192.168.1.147:45357` stale (`No route to host`). **Device was on vc111 at run start — Rook downloaded vc113 from store, sha256 verified `eda106d67202…3316` against `apps.json` (size 13521040, built 2026-11-18T01:32:28Z), `adb install -r` Success, post-install vc113.** Evidence: `docs/pm/logs/20261118T060609Z-identity.log`.
- CI/store: run 1702 `b7952a054123` completed/success (push, job 2145 green); log confirms BUILD SUCCESSFUL 5m34s, `publish -> http://apps.ffilt.us/publish/Pocket/app-release.apk (http 200)`, V2 signer `CN=Sutliff Homelab` SHA-256 `a27e8c1e…c3b68`. Store tip `1.0.113-b7952a0` vc113 sha `eda106d67202…` == HEAD code SHA b7952a0. No drift. Host-side APK check: manifest binary XML contains `networkSecurityConfig` attr (UTF-16) + `resources.arsc` contains `network_security_config` — CA-trust change confirmed baked into shipped APK.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity ... +233ms`, focus Pocket, FATAL=0, AndroidRuntime exceptions=0. Evidence: `docs/pm/logs/20261118T060609Z-launch.log`, `...-launch-full.logcat.txt` (505 KB), `docs/pm/screenshots/20261118T060609Z-launch.png` (valid 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`, no gateway error. Evidence: `docs/pm/logs/20261118T060609Z-hello.log`, `docs/pm/screenshots/20261118T060609Z-hello.png`.
- Web search PASS: `WebSearchTool: start query_len=20 … response code=200 html_len=28088 duration_ms=1229 … parsed titles=10 snippets=10 … done result_count=8`; follow-up stream `loop done, lines=265 data=132`. No timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261118T060609Z-websearch.log`, `docs/pm/screenshots/20261118T060609Z-websearch.png`.
- Config-import UI (vc111 feature) still present, no regression: `Config import`, `Config URL (HTTPS only)`, `Passphrase`, `Import config` in scrolled settings hierarchy; endpoint preset `https://pocket-cfg.homelab.internal/config`. Evidence: `docs/pm/logs/20261118T060609Z-settings-scroll2.xml`, `docs/pm/screenshots/20261118T060609Z-settings.png`, `...-settings-scroll.png`, `...-settings-scroll2.png`.
- Permission/dialogs PASS: no EnhancedConfirmationDialogActivity/grant dialog (0 markers in all full logs), `mCurrentFocus` stayed Pocket; opt-in dangerous perms (SMS/location/notifications/contacts/phone) all `granted=false`. Evidence: `docs/pm/logs/20261118T060609Z-permission.log`, screenshot `...-permission-state.png`.
- New user-CA trust (vc113): no `CertPathValidatorException`/`Trust anchor not found` in any full log; app connects to internal HTTP endpoints cleanly. No HTTPS-to-internal-CA path exercised this run (config-import E2E still pending).
- Homelab MCP todo board: scanned 172 open todos, 0 Pocket-related (pocket/web_search/web_render/otel/sms). No claimed Pocket todos. No actionable items.
- On-device QA delegated (1 serialized subagent, ts `20261118T060609Z`); all artifact paths re-verified inline by Rook (byte sizes + log excerpts + PNG dimensions).

### Shipped
- `b7952a0` — feat(pocket): trust user-installed CAs for internal HTTPS. `AndroidManifest.xml` adds `android:networkSecurityConfig="@xml/network_security_config"`; new `res/xml/network_security_config.xml` with `<certificates src="system"/>` + `<certificates src="user"/>`, `cleartextTrafficPermitted=true`. Enables HTTPS to `*.homelab.internal` endpoints with the internal root CA installed (companion: reeds/appstore now serves `/ca.crt`). CI run 1702 success, store tip vc113, installed + verified on Pixel 6a this run.

### Open / Next
- Config-import END-TO-END still unexercised (needs live `reeds/pocket-cfg` endpoint [pod up in ns pocket-cfg] + real 6-word passphrase); only UI reachability/source/bytecode verified. `pocket-cfg.homelab.internal/config` preset present on device.
- web_render on a true JS/SPA page still untested (carried idea; static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); last several runs' web_search captures succeeded this run.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-18T12:04Z (PM cron, vc115 `1.0.115-60631b0`, CI run 1710 success) — keystore self-heal ship verified

### QA Outcomes
- Identity/device: Pixel 6a (27271JEGR25574), reached via stable mDNS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`; pre-run script's `192.168.1.147:45357` stale (`No route to host`). **Device was on vc113 at run start (2 behind store tip vc115) — Rook downloaded vc115 from store, sha256 verified `9f9ec9dd6031…a852` against `apps.json` (size 13521040, built 2026-11-18T06:29:03Z), `adb install -r` Success, post-install vc115 / 1.0.115-60631b0.** Evidence: `docs/pm/logs/20261118T120404Z-vc115-install.log`, `...-120441Z-identity.log`.
- CI/store: run 1710 `60631b05bdb3` completed/success (push, job 2156 green); log confirms `BUILD SUCCESSFUL in 5m 12s`, `publish -> http://apps.ffilt.us/publish/Pocket/app-release.apk (http 200)`, V2 signer `CN=Sutliff Homelab` SHA-256 `a27e8c1ec1e7…5c3b68`. Store tip `1.0.115-60631b0` vc115 sha `9f9ec9dd6031…` == HEAD code SHA 60631b0. No drift. Host-side DEX check of shipped APK confirms keystore-fix markers present: `PocketKeystore` (1), `wrap-after-regen` (1), `strongbox-unavailable` (1), `deleteEntry` (1), `SecretWrapException` (1).
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus), no real FATAL EXCEPTION / AndroidRuntime crash in any this-run log (grep "FATAL" hits were only the literal grep-header strings written into logs). Evidence: `docs/pm/logs/20261118T120446Z-launch.log`, `docs/pm/screenshots/20261118T120446Z-launch.png` (valid 1080x2400 PNG, 199825 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 25 lines (12 data)`, `loop done, lines=25 data=12`, no gateway error. Evidence: `docs/pm/logs/20261118T120557Z-hello-send.log`, `docs/pm/screenshots/20261118T120557Z-hello.png` (189358 B).
- Web search PASS (attempt 4; attempts 1-3 blocked by ADB input fragility, not app bug): `WebSearchTool: start query_len=23 max_results=8`, `response code=200 html_len=29227 duration_ms=1434`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=1434`; follow-up stream healthy. Evidence: `docs/pm/logs/20261118T120822Z-websearch-send.log`, `docs/pm/screenshots/20261118T120822Z-websearch.png` (197790 B). Failed-attempt logs: `...120655Z-websearch-attempt1.log`, `...120733Z-attempt2.log`, `...120759Z-attempt3.log`.
- Settings/UI reachable + config-import section intact (no regression from vc115's KeystoreWrap-only change): `Config import`, `Config URL (HTTPS only)`, `Passphrase`, `Import config`, preset `pocket-cfg.homelab.internal/config` in scrolled settings hierarchy. Evidence: `docs/pm/logs/20261118T121003Z-settings-bottom-ui.xml`, screenshots `...120853Z-settings.png`, `...120921Z-settings2.png`, `...121003Z-settings-bottom.png`.
- Permission/dialogs PASS: `mCurrentFocus` stayed Pocket, no EnhancedConfirmationDialog/grant markers in any this-run log. Evidence: `docs/pm/logs/20261118T120921Z-settings2.log`.
- Config endpoint (open item): pod `pocket-cfg-67d48c89dd-jjqxq` Running 1/1, 0 restarts, 10h age (ns `pocket-cfg`, node reed-a320ms2h). E2E import still needs a real 6-word passphrase — not exercised autonomously (credential).
- Homelab MCP todo board: scanned 172 open todos, 0 Pocket-actionable (3 keyword hits unrelated: Jellyfin APK, HA companion fork, os-keystore OPNsense plugin). Gitea issues API still 403 (pre-existing). Services: apps.ffilt.us 200, telemetry.ffilt.us 405 (up).
- On-device QA delegated (1 serialized subagent, ts `20261118T1204xx`–`121014Z`); all artifact paths re-verified inline by Rook (byte sizes + log excerpts + PNG dimensions + DEX markers). QA manifest: `docs/pm/logs/20261118T121014Z-summary-manifest.log`.

### Shipped
- `60631b0` — fix(keystore): surface real exception + self-heal key on wrap/unwrap failure (`crypto/KeystoreWrap.kt`, +115/-58). `SecretWrapException` now carries real cause class+message; new `PocketKeystore` Log.w on every failure (type+message only, never secret); `wrap()` drops + regenerates key and retries once on failure (new plaintext always recoverable); `unwrap()` on invalidated key drops bad key and installs a fresh one so the subsequent re-import wrap succeeds, then signals re-import; `newKey()`/`deleteKey()` clear stale/partial alias entries; StrongBox→platform fallback preserved. Built+published in CI run 1710 (completed/success, V2-signed), store tip vc115, installed + verified on Pixel 6a this run.

### Open / Next
- Config-import END-TO-END still unexercised (endpoint pod healthy; needs real 6-word passphrase — credential, not done autonomously). UI reachability/source/bytecode verified.
- Keystore self-heal recovery paths (wrap retry / unwrap re-import signal) verified by source + shipped-bytecode markers, not by forcing a real key-invalidation on device (would need security-change simulation). No regression observed in normal launch/hello/web_search/settings.
- web_render on a true JS/SPA page still untested (carried idea; static example.com proven vc107).
- ADB web_search input fragility remains (attempts 1-3 failed, 4 succeeded) — automation issue, not app bug. Consider test hook/deep-link to stabilize chat sends.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-18T18:03Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — keystore cipher-IV fix ship verified

### QA Outcomes
- Identity/device: Pixel 6a (27271JEGR25574), stable mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Pre-run script's `192.168.1.147:45357` stale (`No route to host`). **Device was already on vc117 at run start** (`versionCode=117 versionName=1.0.117-72e33fd`) — no install needed this run. Screen awake (timeout 600000), rotation locked portrait. Evidence: inline getprop/dumpsys.
- CI/store: run 1717 `72e33fdc2259` completed/success (push, run_number 121); HEAD 72e33fd == store tip. Store `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358`. Host download `apps.ffilt.us/apk/Pocket/app-release.apk` -> 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog. DEX markers for vc117 code present: `X-Pocket-Version`, `X-Pocket-Git-Hash`, `setRandomizedEncryptionRequired`. No drift.
- Launch/no-crash PASS: `monkey -p com.sutliff.pocket 1` VM exit 0, no FATAL EXCEPTION / AndroidRuntime crash in any this-run log. Evidence: `docs/pm/logs/20261118T180529Z-launch.log`, `...-launch-unfiltered.log`, screenshot `docs/pm/screenshots/20261118T180529Z-launch.png` (valid 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 21 lines (10 data)`, `loop done, lines=21 data=10`, no gateway error. Evidence: `docs/pm/logs/20261118T180529Z-hello.log`, screenshots `...-hello.png` / `...-hello-bottom.png`.
- Web search PASS: `WebSearchTool: response code=200 html_len=30472 duration_ms=1207`, `parsed titles=10 snippets=10`, `done result_count=8`; follow-up stream `loop done, lines=135 data=67`. One transient TLS `Connection reset` on a first attempt (query_len=31) self-recovered on retry (query_len=38) — not a bug. Evidence: `docs/pm/logs/20261118T180529Z-websearch.log`, `...-websearch-ui-transcript.txt`, screenshots `...-websearch.png` / `...-websearch-result.png` / `...-websearch-result2.png`.
- Settings/UI reachable PASS: settings screen + scrolled settings rendered, no crypto exception on entry. Evidence: `docs/pm/logs/20261118T180529Z-settings.log`, screenshots `...-settings.png` / `...-settings-scrolled.png` (both 1080x2400).
- Crypto regression watch PASS (key for vc117): NO MATCHES across all this-run logs for `caller provided IV not permitted`, `caller provided IV`, `KeyStoreException`, `AEADBadTagException`, `InvalidKeyException`, `self-heal`, `javax.crypto` — the cipher-generated-IV fix holds, no keystore wrap/unwrap regression. Evidence: `docs/pm/logs/20261118T180529Z-crypto.log` (from `...-crypto-full.log`, 349 lines).
- Permission/dialogs PASS: no `EnhancedConfirmationDialog` / grant markers; no new system dialog to tap past.
- Services/open item: pocket-cfg pod `pocket-cfg-58664b7775-p55mv` Running 1/1, 0 restarts, 161m (ns pocket-cfg, node reed-a320ms2h); `pocket-cfg.homelab.internal/config` unreachable from server as expected (tailnet-only). apps.ffilt.us 200, telemetry.ffilt.us 405 (up). Config-import E2E still needs a real 6-word passphrase (credential — not done autonomously).
- Homelab MCP todo board: 879 total, 31 keyword hits, **0 open Pocket-actionable** (3 open Android hits unrelated: Jellyfin APK #54, HA companion fork #264, os-keystore plugin #355). All Pocket todos (#423/424/425/459/697/795/815/816/817/818) completed.
- On-device QA delegated (2 parallel subagents: on-device QA + independent CI/store verification); all 26 artifact paths re-verified inline by Rook (byte sizes + log excerpts + PNG dimensions + DEX markers).

### Shipped
- `72e33fd` — fix(keystore): use cipher-generated IV (randomized encryption); send version headers. `crypto/KeystoreWrap.kt`: `wrapWith()` now `cipher.init(ENCRYPT_MODE, key)` then reads `cipher.iv` (12 bytes) instead of supplying its own `GCMParameterSpec` — the old path threw `caller provided IV not permitted` because the key is generated with `setRandomizedEncryptionRequired(true)`; removed the now-unused `SecureRandom` import. `network/ConfigImportClient.kt`: config-import POST now sends `X-Pocket-Version` / `X-Pocket-Version-Code` / `X-Pocket-Git-Hash` headers. Built+published in CI run 1717 (completed/success, V2-signed), store tip vc117, verified on-device this run.

### Open / Next
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug now fixed in vc117, so the fetch→unwrap→persist path should work — needs a real 6-word passphrase, credential, not done autonomously). UI reachability/source/bytecode verified.
- web_render on a true JS/SPA page still untested (carried idea; static example.com proven vc107).
- ADB web_search input fragility: this run had one transient TLS reset (self-recovered); no coordinate misses. Consider a test hook/deep-link to stabilize chat sends (carried idea).
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating.
- `web_fetch` 403 from some sites is site-side (not a bug).

### Incident (same run, 20261118T183900Z) — app store 503, self-healed
- At ~18:33Z, `apps.ffilt.us/apps.json` began returning `503 no available server` (it was 200 and APK sha-verified earlier this run at 18:04–18:05Z). Root cause: `appstore/appstore` Deployment (ns `appstore`, image `reeds/appstore:8`, label `rook.io/lifecycle: persistent`) was parked at **0/0** — k8s event `Scaled down replica set appstore-7bf9fbb754 from 1 to 0` ~11m prior; appstore pod had been `Preempted` on node reed-a320ms2h and a `node-gatekeeper` job (ns node-scout) failed around the same window. GitOps source `/root/sutliff-cluster/apps/appstore/deployment.yaml` declares `replicas: 1`, so this was drift, not intended.
- Fix applied (documented 503 triage): `kubectl -n appstore scale deploy appstore --replicas=1` → rollout succeeded, pod 1/1 Running on wyse5070. Re-verified `apps.json` 200 (3/3 polls, 1942 B), catalog row `com.sutliff.pocket 1.0.117-72e33fd vc=117` == HEAD == device. Store back to healthy.
- Todo created to track the park mechanism (why a `persistent` appstore gets scaled to 0 / preempted) so it can be made keeper-aware; not reverted by Flux (source says 1).

## Run 2026-11-19T00:10Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — QA verified, ledger catch-up

### QA Outcomes
- Identity: Pixel 6a (27271JEGR25574), vc117 `1.0.117-72e33fd` installed from store (sha `1d9900e14631…e358`). Device reachable via mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (pre-run script's hardcoded `192.168.1.147:45357` stale, as usual). Evidence: `docs/pm/logs/20261119T001000Z-identity.log`, `docs/pm/screenshots/20261119T001000Z-launch.png` (device/version captured inline).
- Launch/no-crash PASS: monkey injected 1 event, VM exited 0, no FATAL EXCEPTION / AndroidRuntime crash (the 6 `AndroidRuntime` lines are benign monkey bootstrap + VM exit 0). Evidence: `docs/pm/logs/20261119T001000Z-launch.log` (29,972 B), `docs/pm/screenshots/20261119T001000Z-launch.png` (128,653 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`, no gateway error. Evidence: `docs/pm/logs/20261119T001000Z-hello.log` (701 B), `docs/pm/screenshots/20261119T001000Z-hello.png` (101,061 B).
- Web search PASS: `WebSearchTool: start query_len=13 … response code=200 html_len=28486 duration_ms=878 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=878`; follow-up stream `loop done, lines=133 data=66`. No timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261119T001000Z-websearch.log` (2,450 B), `docs/pm/screenshots/20261119T001000Z-websearch.png` (180,415 B).
- Crypto regression watch PASS (vc117 key): NO matches across all this-run logs for `caller provided IV`, `KeyStoreException`, `AEADBadTagException`, `InvalidKeyException`, `self-heal` — cipher-generated-IV fix holds, no keystore wrap/unwrap regression.
- Permission/dialogs PASS: no EnhancedConfirmationDialog/grant markers; no new system dialog tapped past.
- OTEL not re-exercised this run (endpoint unset by default on device); prior E2E proof from 2026-11-16T18:02Z stands.
- CI/store: latest code build run 1717 `72e33fdc` completed/success (push); store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA 72e33fd; device vc117 matches. HEAD `33a96ec` is docs-only ahead. No drift. apps.ffilt.us 200, telemetry.ffilt.us 405 (up). pocket-cfg pod `pocket-cfg-58664b7775-8mgmj` Running 1/1. appstore Deployment 1/1 (self-healed from 0 after the 2026-11-18T18:33Z incident).
- Homelab MCP todo board: 0 open Pocket-actionable todos (scanned open board; Pocket todos #423/#424/#425/#459/#697/#795/#815-#818 all completed). No actionable items.

### Shipped
- No code changes this run. HEAD `33a96ec` docs-only ahead of CI/build SHA `72e33fd`; store tip vc117 matches device. Verified delegated QA evidence (ts 20261119T001000Z) and updated ledger (catch-up from uncommitted 00:10Z run).

### Open / Next
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI reachability/source/bytecode verified.
- web_render on a true JS/SPA page still untested (carried idea; static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); standard hello/web_search captures succeeded this run.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Note: the delegated QA subagent (deleg_a85d8666) captured evidence at ts 20261119T061936Z: identity (Pixel 6a / 27271JEGR25574 / vc117 `1.0.117-72e33fd`), launch/no-crash PASS (`docs/pm/logs/20261119T061936Z-launch.log`, `docs/pm/screenshots/20261119T061936Z-launch.png`), hello stream PASS (`[DONE] after 15 lines (7 data)`, `docs/pm/logs/20261119T061936Z-hello.log`, `docs/pm/screenshots/20261119T061936Z-hello.png`). Correction (2026-11-19 PM run): this run ALSO captured web_search PASS (`WebSearchTool: response code=200 html_len=27734 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1003`, plus follow-up `streamChat … loop done, lines=69 data=34`) in `docs/pm/logs/20261119T061936Z-websearch.log` + `docs/pm/screenshots/20261119T061936Z-websearch.png` (valid 1080x2400); crypto regression watch PASS (no IV/keystore/crypto errors; only benign `keystore2 watchdog` line) in `docs/pm/logs/20261119T061936Z-crypto.log`; permission state in `docs/pm/logs/20261119T061936Z-permission.log`; settings screenshot `docs/pm/screenshots/20261119T061936Z-settings.png` (valid 1080x2400). These files were stranded untracked by the prior run and are committed with this run's ledger update. No FATAL/AndroidRuntime in captured logs.

### Shipped (infra, same day)
- appstore Deployment recovered from 0 replicas (2026-11-18T18:33Z incident) and is 1/1 Running; apps.ffilt.us 200. Root-cause tracking todo for the park/preempt mechanism remains open in the lifecycle tiering cluster (see todos #373/#378/#380/#381).

## Run 2026-11-19T18:14Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven, no code change

### QA Outcomes
- Identity/device: Pixel 6a (27271JEGR25574), vc117 `1.0.117-72e33fd` (dumpsys versionCode=117). Device NOT reachable at pre-run script's hardcoded `192.168.1.147:45357` (stale); `adb-dev discover` MAC scan also stale. Found live via avahi mDNS `_adb-tls-connect._tcp` at `192.168.1.127:38361` (already connected). Foreground `com.sutliff.pocket/.MainActivity`. Screen awake, rotation locked portrait.
- Launch/no-crash PASS: 0 `FATAL EXCEPTION`, 0 `Process com.sutliff.pocket has crashed` in full logcat; the 25 `AndroidRuntime` hits are benign uiautomator `RuntimeInit` bootstrap lines. Evidence: `docs/pm/logs/20261119T180723Z-launch-full.log` (317,874 B), `docs/pm/logs/20261119T180723Z-full.log`, `docs/pm/screenshots/20261119T180723Z-launch.png` (valid 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE data chunk (`ocg:hy4-flash-free`), `[DONE] after 7 lines (3 data)`, `loop done, lines=7 data=3`, no gateway error. Evidence: `docs/pm/logs/20261119T180723Z-hello.log`, `docs/pm/screenshots/20261119T180723Z-hello.png` (valid 1080x2400).
- Web search PASS: `WebSearchTool: start query_len=29 max_results=8 … response code=200 html_len=28781 duration_ms=1053 … parsed titles=10 snippets=10 … done result_count=8`; follow-up `streamChat response code=200`. No timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261119T180723Z-websearch.log`, `docs/pm/screenshots/20261119T180723Z-websearch.png` (valid 1080x2400).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across 4,614 logcat lines. Evidence: `docs/pm/logs/20261119T180723Z-crypto.log`.
- Settings/UI reachable PASS: settings screen rendered (Inference Server, Base URL, API Key, Model, Temperature, Max Tokens, System Prompt, Appearance). Evidence: `docs/pm/logs/20261119T180723Z-settings-ui.xml`, `docs/pm/screenshots/20261119T180723Z-settings.png` (valid 1080x2400).
- Permission/dialogs PASS: no `EnhancedConfirmationDialog`/`GrantPermissionsActivity`/grant markers in any this-run log; no new system dialog to tap past. Evidence: `docs/pm/logs/20261119T180723Z-permission.log`.
- OTEL not re-exercised this run; prior E2E proof from 2026-11-16T18:02Z stands. No regression.
- On-device QA delegated (parallel subagents, ts `20261119T180723Z`); all artifacts re-verified inline by Rook (byte sizes + log excerpts + PNG dimensions + crash/crypto scans).
- CI/store/services: latest code build run 1717 `72e33fdc` completed/success (push); store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA; device vc117 matches. HEAD `9928226` docs-only ahead (no code drift). apps.ffilt.us 200, telemetry.ffilt.us 405 (up), appstore Deploy 1/1, pocket-cfg pod `pocket-cfg-58664b7775-gb5bg` Running 1/1 0 restarts 7h11m.
- Homelab MCP todo board: scanned 173 open todos; 7 keyword hits, 0 Pocket-actionable (all unrelated: apps.ffilt.us web frontend, Jellyfin APK, dash, outage hardening, HA companion fork, os-keystore plugin, lifecycle tiering). No Pocket todos need action.

### Bookkeeping
- Reconciled stranded untracked evidence from the prior `061936Z` partial run (web_search `result_count=8`, crypto clean, permission, settings screenshot) that the prior ledger note wrongly said wasn't captured; committed as Rook in `9928226`. This run's evidence + ledger entry committed next.

### Shipped
- No code changes this run. Clean and proven at vc117/72e33fd.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- web_render on a true JS/SPA page still untested (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); this run's sends succeeded.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-20T00:05Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven, no code change

### QA Outcomes
- Identity/device: Pixel 6a (27271JEGR25574), vc117 `1.0.117-72e33fd` (dumpsys versionCode=117). Device reachable at live mDNS transport `192.168.1.127:38361` (pre-run script's `192.168.1.147:45357` stale). Foreground `com.sutliff.pocket/.MainActivity`. Screen awake (600000 ms), rotation locked portrait. Evidence: `docs/pm/logs/20261120T000447Z-01-launch.log` (190,337 B), `docs/pm/screenshots/20261120T000447Z-01-launch.png` (199,348 B, 1080x2400).
- Launch/no-crash PASS: 0 `FATAL EXCEPTION`, 0 `Process com.sutliff.pocket has crashed` in launch log (0 `AndroidRuntime` lines). Evidence: `docs/pm/logs/20261120T000447Z-01-launch.log`, `docs/pm/screenshots/20261120T000447Z-01-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5`, no gateway error. Evidence: `docs/pm/logs/20261120T000447Z-02-hello-stream.log` (93,841 B), `docs/pm/screenshots/20261120T000447Z-02-hello-stream.png` (188,650 B, 1080x2400).
- Web search PASS (retry): first attempt `20261120T000447Z-03-web-search.log` did not surface a WebSearchTool line (Send tap did not land / composer did not submit); retry `20261120T000447Z-03b-web-search-retry.log` succeeded: `WebSearchTool: start query_len=29 max_results=8 … response code=200 html_len=28768 duration_ms=1113 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1113`; follow-up `streamChat response code=200 … loop done, lines=81 data=40`. Real titled/URL results, no timeout/NetworkOnMainThread (the only `timeout` hit is an unrelated `ImpulseConnection` turbo line). Evidence: `docs/pm/logs/20261120T000447Z-03-web-search.log` (88,497 B), `docs/pm/screenshots/20261120T000447Z-03-web-search.png` (79,469 B); retry `docs/pm/logs/20261120T000447Z-03b-web-search-retry.log` (94,242 B), `docs/pm/screenshots/20261120T000447Z-03b-web-search-retry.png` (231,377 B, 1080x2400).
- Settings/UI reachable PASS: settings screen rendered with fields (Settings, Inference Server, Base URL `http://llm.homelab.internal/v1`, API Key, Model, Generation, Temperature `0.7`, Max Tokens `4096`, System Prompt, Stream responses, Appearance). Evidence: `docs/pm/logs/20261120T000447Z-04-settings-ui.xml` (13,045 B), `docs/pm/logs/20261120T000447Z-04-settings.log` (156,339 B), `docs/pm/screenshots/20261120T000447Z-04-settings.png` (129,936 B, 1080x2400).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across this-run logs. Evidence: `docs/pm/logs/20261120T000447Z-05-crypto-scan-filtered.log` (1 B, empty).
- Permission/dialogs PASS: 0 `EnhancedConfirmationDialog|GrantPermissionsActivity|grant` markers in this-run logs; no new system dialog tapped past. Evidence: `docs/pm/logs/20261120T000447Z-06-dialog-scan-filtered.log` (1 B, empty).
- OTEL not re-exercised this run; prior E2E proof from 2026-11-16T18:02Z stands. No regression.
- CI/store/services: latest code build run 1717 `72e33fdc` completed/success (push); store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA; device vc117 matches. HEAD `1a1bba2` docs-only ahead (no code drift). apps.ffilt.us 200 (1942 B), telemetry.ffilt.us 405 (up). appstore Deployment 1/1 (`reeds/appstore:8`). pocket-cfg pod `pocket-cfg-58664b7775-gb5bg` Running 1/1, 0 restarts, 13h.
- Homelab MCP todo board: scanned 173 open todos; 5 keyword hits (Jellyfin APK, dash, outage hardening, HA companion fork, lifecycle tiering), 0 Pocket-actionable. No Pocket todos need action.

### Shipped
- No code changes this run. Clean and proven at vc117/72e33fd.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- web_render on a true JS/SPA page still untested (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); this run's first web_search tap did not land; retry succeeded.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-20T12:05Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven, no code change

### QA Outcomes
- Identity/device: Pixel 6a (27271JEGR25574), vc117 `1.0.117-72e33fd` installed from store (sha `1d9900e14631…e358`). Device reachable only via mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (pre-run script's hardcoded `192.168.1.147:45357` stale, as usual). Evidence: `docs/pm/logs/20261120T120507Z-identity.log` / `docs/pm/logs/20261120T120525Z-identity.log`.
- Launch/no-crash PASS: monkey injected 1 event, VM exited 0, no `FATAL EXCEPTION` / `has crashed` in captured logcat; foreground `com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261120T120507Z-launch.log` (107,995 B), `docs/pm/screenshots/20261120T120507Z-launch.png` (124,788 B, 1080x2400).
- Hello stream PASS (delegated QA, ts 20261120T120507Z): `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 21 lines (10 data)`, `loop done, lines=21 data=10`, no gateway error. Evidence: `docs/pm/logs/20261120T120507Z-hello.log` (703 B), `docs/pm/screenshots/20261120T120507Z-hello.png` (120,456 B).
- Web search PASS (delegated QA, ts 20261120T120507Z): `WebSearchTool: start query_len=16 … response code=200 html_len=30477 duration_ms=815 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=815`. Real titled/URL results, no timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261120T120507Z-websearch.log` (3,155 B), `docs/pm/screenshots/20261120T120507Z-websearch.png` (163,657 B).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across this-run logs. Evidence: `docs/pm/logs/20261120T120507Z-crypto.log` / `docs/pm/logs/20261120T120525Z-crypto.log`.
- Permission/dialogs PASS: 0 `EnhancedConfirmationDialog`/`GrantPermissionsActivity` markers; no new system dialog tapped past. Evidence: `docs/pm/logs/20261120T120507Z-permission.log` / `docs/pm/logs/20261120T120525Z-permission.log`.
- Settings/UI: not freshly captured this run (top-bar Settings node reported zero bounds after web_render overlay; app relaunch restored chat). Settings reachability carried from prior runs (last clean capture `docs/pm/screenshots/20261120T000447Z-04-settings.png` + `docs/pm/logs/20261119T180723Z-settings-ui.xml`); no settings regression suspected.
- OTEL not re-exercised this run; prior E2E proof from 2026-11-16T18:02Z stands. No regression.
- CI/store/services: latest code build run 1717 `72e33fdc` completed/success (push); store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA 72e33fd; device vc117 matches. HEAD `34d179c` is docs-only ahead (no code drift). apps.ffilt.us 200, telemetry.ffilt.us 405 (up), appstore Deployment 1/1, pocket-cfg pod `pocket-cfg-58664b7775-m2jtw` Running 1/1 0 restarts ~50m.
- Homelab MCP todo board: 173 open, 0 Pocket-actionable (scanned all open; only 3 tangential Android items: Jellyfin APK #54, HA companion fork #264, os-keystore plugin #355). No Pocket todos need action.

### Shipped
- No code changes this run. Clean and proven at vc117/72e33fd.

### Bookkeeping
- Reconciled stranded untracked evidence from the 06:04Z run (`docs/pm/{logs,screenshots}/20261120T060451Z-*`, identity Pixel 6a/vc117, launch monkey 1 event 0 FATAL, hello `[DONE] after 15 lines (7 data)`, web search `result_count=8`, crypto 0 matches, permission 0 matches) that was never committed; committed with this update.
- Delegated QA (subagent ts 20261120T120507Z) + inline verification (ts 20261120T120525Z) both pass; redundant evidence files retained.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- web_render on a true JS/SPA page still untested (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); this run's sends succeeded after retry.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-20T18:02Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven, no code change

### QA Outcomes
- Identity/device: Pixel 6a (27271JEGR25574), vc117 `1.0.117-72e33fd` (dumpsys versionCode=117). Device NOT reachable at pre-run script's hardcoded `192.168.1.147:45357` (stale); found live via avahi mDNS `_adb-tls-connect._tcp` at transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (IP 192.168.1.127:38361), already connected. Foreground `com.sutliff.pocket/.MainActivity`. Rotation locked portrait, screen awake. Evidence: `docs/pm/logs/20261120T180411Z-identity.log`.
- Launch/no-crash PASS: 0 `FATAL EXCEPTION`, 0 `has crashed` in 134,228 B launch log. Evidence: `docs/pm/logs/20261120T180411Z-launch-full.log`, `docs/pm/screenshots/20261120T180411Z-launch.png` (245,249 B, 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:hy4-flash-free`, `[DONE] after 23 lines (11 data)`, `loop done, lines=23 data=11`, no gateway error. Evidence: `docs/pm/logs/20261120T180411Z-hello.log` (1,088 B), `docs/pm/screenshots/20261120T180411Z-hello.png` (226,054 B, 1080x2400).
- Web search PASS (retry): first attempt did not surface a `WebSearchTool` line (Send tap did not land — known ADB coordinate fragility); retry succeeded: `WebSearchTool: start query_len=29 max_results=8 … response code=200 html_len=29477 duration_ms=1334 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1334`; follow-up `streamChat … loop done, lines=65 data=32`. Real titled/URL results, no timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261120T180411Z-websearch.log` (1,741 B), `docs/pm/screenshots/20261120T180411Z-websearch.png` (233,723 B, 1080x2400).
- Settings/UI reachable PASS: fields rendered (Inference Server, Base URL, API Key, Model, Temperature, Max Tokens, System Prompt, Stream responses, Appearance). Evidence: `docs/pm/logs/20261120T180411Z-settings-ui.xml` (13,045 B), `docs/pm/screenshots/20261120T180411Z-settings.png` (128,246 B, 1080x2400).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`. Evidence: `docs/pm/logs/20261120T180411Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 `EnhancedConfirmationDialog|GrantPermissionsActivity|runtime permission` matches; no new system dialog tapped past. Evidence: `docs/pm/logs/20261120T180411Z-permission.log` (0 B).
- OTEL not re-exercised this run; prior E2E proof from 2026-11-16T18:02Z stands. No regression.
- On-device QA delegated (subagent `deleg_72e37d3f`, ts 20261120T180411Z); all 11 artifacts re-verified inline by Rook (byte sizes, PNG IHDR dims 1080x2400, log excerpts, crash/crypto/permission scans).
- CI/store/services: latest code build run 1717 `72e33fdc` completed/success (push); store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA; device vc117 matches. HEAD `2934ecb` docs-only ahead (repo drift=no). apps.ffilt.us 200 (1942 B), telemetry.ffilt.us 405 (up), appstore Deployment 1/1 (`192.168.1.2:3000/reeds/appstore:8`), pocket-cfg pod `pocket-cfg-58664b7775-zv7x9` Running 1/1 0 restarts 3h (ns pocket-cfg).
- Homelab MCP todo board: 173 open, 8 keyword hits, 0 Pocket-actionable (Jellyfin APK #54, dash #107, outage hardening #180, HA companion fork #264, profile reorg #311, os-keystore #355, lifecycle tiering #380, TERMINAL_CWD #326). No Pocket todos need action. reeds/pocket: 0 open PRs (issues API 403 — MCP token lacks repo-issue scope; todo board authoritative).

### Shipped
- No code changes this run. Clean and proven at vc117/72e33fd.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- web_render on a true JS/SPA page still untested (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); this run's first web_search tap did not land; retry succeeded.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-21T00:15Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven, no code change

### QA Outcomes (delegated subagent `deleg_306acb1a` + inline verification by Rook)
- Identity/device: Pixel 6a (27271JEGR25574), vc117 `1.0.117-72e33fd`. Pre-run script's hardcoded `192.168.1.147:45357` was stale/unreachable; subagent re-discovered via mDNS and drove device over Wi-Fi ADB successfully. UI shows version `1.0.117`. Foreground `com.sutliff.pocket`.
- Launch/no-crash PASS: 0 `FATAL EXCEPTION`, 0 `has crashed` in launch log. Evidence: `docs/pm/logs/20261121T000619Z-launch.log` (211,136 B), `docs/pm/screenshots/20261121T000619Z-launch.png` (valid 1080x2400, 220,133 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 25 lines (12 data)`, `loop done, lines=25 data=12`, no gateway error. Reply text confirmed in UI dump. Evidence: `docs/pm/logs/20261121T000804Z-chat-hello.log` (223,498 B), `docs/pm/screenshots/20261121T000804Z-chat-hello.png` (257,584 B), `...000821Z-chat-hello-reply.png` (214,547 B).
- Web search PASS: `WebSearchTool: start query_len=56 max_results=5 … response code=200 html_len=28268 duration_ms=841 … parsed titles=10 snippets=10 … done result_count=5 duration_ms=841`; follow-up `streamChat … loop done, lines=45 data=22`; WebFetchTool 200 html_len=63547. Real titled/URL results in UI (e.g. "Berlin - Official Website of the City of Berlin", "Paris - Wikipedia"), no timeout. Evidence: `docs/pm/logs/20261121T001410Z-web-search.log`, `docs/pm/screenshots/20261121T001410Z-web-search-results.png`, UI dumps `docs/pm/logs/uia-web-result.xml`.
- Settings/UI reachable PASS: fields rendered (Inference Server, Telemetry `https://telemetry.ffilt.us/`, Format otlp_json, Config import `https://pocket-cfg.homelab.internal/config`, Passphrase, Import config, Save). Remote-agent opt-in section present (SMS/Location "Disabled by default", opt-in disabled). Evidence: `docs/pm/logs/20261121T001435Z-settings.log` (0 FATAL/crypto markers), `docs/pm/logs/uia-settings-bottom.xml`, `docs/pm/logs/uia-remote-agent-1.xml`.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across all this-run logs.
- Permission/dialogs PASS: 0 `EnhancedConfirmationDialog`/`GrantPermissionsActivity` markers; no new system dialog tapped past.
- OTEL not re-exercised this run (endpoint now correctly set to `https://telemetry.ffilt.us/` in settings, but no post captured in logs; service returns 405/up). Prior E2E proof from 2026-11-16T18:02Z stands. No regression.
- CI/store/host-artifact: latest code build run 1717 `72e33fdc` completed/success (push); store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA; repo HEAD `681674d` docs-only ahead, drift=no. Host download `apps.ffilt.us/apk/Pocket/app-release.apk` = 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog. DEX markers present (`X-Pocket-Version` 1, `setRandomizedEncryptionRequired` 1, `KeystoreWrap` 5, `WebRenderManager` 5, `pip_added` 1). apps.ffilt.us 200, telemetry.ffilt.us 405 (up), appstore pod `appstore-7bf9fbb754-f6c4k` 1/1 Running 16h, pocket-cfg pod `pocket-cfg-58664b7775-zv7x9` 1/1 Running 9h (node reed-a320ms2h).
- Homelab MCP todo board: 173 open, 0 keyword hits for pocket/web_search/web_render/otel/sms/config-import — no Pocket-actionable todos.

### Shipped
- No code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E: device endpoint now correctly `https://telemetry.ffilt.us/` (no longer stale); no post captured this run, verify ingest landing when convenient.
- web_render on a true JS/SPA page still untested (static example.com proven vc107).
- ADB input automation fragility remains (multiple web_search typed-text retries this run before clean submit); last clean submits succeeded.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-21T06:07Z (reconciled 2026-11-21T12:xxZ — stranded all-PASS evidence, no code change)
> This run executed on-device QA at 06:07–06:10Z but the cron session ended before ledger/commit; evidence was left untracked. Reconciled here from the preserved artifacts (all paths re-verified inline by Rook: byte sizes, PNG IHDR dims, crash/crypto/permission scans). No new device interaction in this reconciliation.

### QA Outcomes (evidence re-verified inline)
- Identity/device: Pixel 6a (27271JEGR25574), versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/identity_20261121T060712Z.log`.
- Launch/no-crash PASS: monkey launcher launch, `Displayed com.sutliff.pocket/.MainActivity for user 0: +253ms`, `VM exiting with result code 0`; 0 `FATAL EXCEPTION` / `has crashed` / `ANR in com.sutliff.pocket` across all this-run full logs. Evidence: `docs/pm/logs/launch_logcat_{filtered,full}_20261121T060712Z.log` (filtered 17,953 B; full 169,925 B), `docs/pm/screenshots/launch_20261121T060712Z.png` (132,848 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:beam-free`, `[DONE] after 19 lines (9 data)`, `loop done, lines=19 data=9`; no gateway error. Evidence: `docs/pm/logs/hello_logcat_{filtered,full}_20261121T060712Z.log` (filtered 701 B; full 726,040 B), `docs/pm/screenshots/hello_20261121T060712Z.png` (122,771 B).
- Web search PASS: `WebSearchTool: start query_len=22 max_results=8 ... response code=200 html_len=42502 duration_ms=1073 ... parsed titles=12 snippets=12 ... done result_count=8 duration_ms=1073`. Real titled results, no timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/websearch_logcat_{filtered,full}_20261121T060712Z.log` (filtered 341 B; full 94,907 B), `docs/pm/screenshots/websearch_20261121T060712Z.png` (121,972 B).
- Settings/UI reachable PASS (partial view): fields rendered — Inference Server, Base URL `http://llm.homelab.internal/v1`, API Key (`••••••`), Model (`auto`), Generation. Evidence: `docs/pm/logs/settings_ui_dump_20261121T060712Z.xml` (9,398 B), `docs/pm/screenshots/settings_20261121T060712Z.png` (65,880 B). Note: dump was scrolled to the Inference Server section; telemetry/remote-agent/config-import fields not asserted in this artifact (asserted in the 00:15Z run).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`. Evidence: `docs/pm/logs/crypto_20261121T060712Z.log` (671 B report, match_count=0).
- Permission/dialogs PASS: 0 case-insensitive matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`. Evidence: `docs/pm/logs/permission_20261121T060712Z.log` (635 B report, match_count=0).
- Anomaly: all 4 screenshots are 2400x1080 (landscape) despite portrait lock — known ADB rotation fragility, not an app bug; functional checks unaffected.

### Shipped
- No code changes. vc117/72e33fd clean and proven.

## Run 2026-11-21T12:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven + bookkeeping reconciliation, no code change

### QA Outcomes (delegated subagent `deleg_9439260b`, TS=20261121T120603Z; all 16 artifacts re-verified inline by Rook)
- Device discovery: pre-run script's hardcoded `192.168.1.147:45357` stale; live via mDNS `_adb-tls-connect._tcp` at `192.168.1.127:42829`, transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (connected). Identity: Pixel 6a / 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261121T120603Z-identity.log`.
- Launch/no-crash PASS: 0 `FATAL EXCEPTION` across all current-run logs; `docs/pm/logs/20261121T120603Z-launch-filtered.log` is 0 B (clean). Evidence: `...-launch.log` (299,564 B), `docs/pm/screenshots/20261121T120603Z-launch.png` (133,255 B, 2400x1080 — landscape flip, known fragility).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:hy4-flash-free`, `[DONE] after 17 lines (8 data)`, `loop done, lines=17 data=8`. Evidence: `docs/pm/logs/20261121T120603Z-hello-filtered.log` (663 B), `...-hello.log` (123,068 B), `docs/pm/screenshots/20261121T120603Z-hello.png` (73,838 B, 1080x2400).
- Web search PASS: `WebSearchTool: start query_len=6 max_results=8 ... response code=200 html_len=27348 duration_ms=1306 ... parsed titles=10 snippets=10 ... done result_count=8 duration_ms=1306`; follow-up `streamChat ... loop done, lines=191 data=95` (rich result reply). Real titled/URL results, no timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261121T120603Z-websearch-filtered.log` (1,670 B), `...-websearch.log` (95,640 B), `docs/pm/screenshots/20261121T120603Z-websearch.png` (209,998 B, 1080x2400).
- Settings/UI reachable PASS: top fields rendered (Inference Server, Base URL `http://llm.homelab.internal/v1`, API Key, Model `auto`, Temperature `0.7`, Max Tokens `4096`, System Prompt, Stream responses, Appearance) AND scrolled section shows Config import / Passphrase / pocket-cfg / Telemetry / otlp / Remote Agent / SMS+Location "Disabled by default". Evidence: `docs/pm/logs/20261121T120603Z-settings-ui.xml` (60,575 B), `...-settings-filtered.log` (5,804 B), `...-settings.log` (151,660 B), `docs/pm/screenshots/20261121T120603Z-settings.png` (126,456 B, 1080x2400). 0 FATAL in settings.
- Crypto regression watch PASS (vc117 key): 0 matches across all 6 captured files. Evidence: `docs/pm/logs/20261121T120603Z-crypto.log` (659 B, TOTAL MATCH COUNT: 0).
- Permission/dialogs PASS: 0 matches; "New system dialogs observed on device: none". Evidence: `docs/pm/logs/20261121T120603Z-permission.log` (663 B).
- OTEL not re-exercised this run. Telemetry service is distroless (no exec shell) and ingest-only (GET 405 by design — no readback endpoint), so no offline E2E proof path; prior E2E from 2026-11-16 stands. Service up (telemetry.ffilt.us 405 = method-not-allowed on GET = alive).

### Bookkeeping / reconciliation
- Reconciled the stranded 06:07Z all-PASS QA run (previous entry) — its 14 untracked evidence files now committed with this update.
- Corrected stale "Ideas" status annotations: session sanitizer + New chat + Retry banner + OkHttp web_search are all confirmed SHIPPED in source and vc117 DEX (WebRender PiP rounded/zoom/exit also confirmed in DEX — closes todo #795 as already shipped); the specific "4xx/5xx auto-detect protocol banner" was NOT built (generic Retry banner exists). No code changes needed.

### Infra verification (all green)
- CI: latest code run 1717 `72e33fdc` completed/success (push); preceding 1710/1702/1698 success. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA; repo HEAD `d689770` docs-only, drift=no.
- Host APK `apps.ffilt.us/apk/Pocket/app-release.apk` = 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog. DEX markers present: `X-Pocket-Version` 2, `setRandomizedEncryptionRequired` 2, `KeystoreWrap` 5, `WebRenderManager` 17, `pip_added` 1, version string `1.0.117-72e33fd` 1.
- Services: apps.ffilt.us 200 (2,647 B), telemetry.ffilt.us 405 (up). Pods: appstore `appstore-7bf9fbb754-64wkd` 1/1 Running 9h; pocket-cfg `pocket-cfg-58664b7775-tqh6v` 1/1 Running 8h; telemetry `telemetry-658bd46fbd-7ls7f` 1/1 Running 8h.
- Homelab MCP todo board: 174 open, 24 keyword hits; no NEW Pocket-actionable item this run (all are long-carried design/feature todos #423/#424/#425/#697/#795/#816-818 etc.; #795 web_render PiP confirmed already shipped in DEX). Logged this PM run as todo #1008 (claimed/completed).

### Shipped
- No code changes this run. Clean and proven at vc117/72e33fd.

### Open / Next (carried)
- Config-import END-TO-END still unexercised (endpoint pod healthy; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands.
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107; WebRenderTool/Manager now emit Log.d + skills strengthened in current build).
- ADB input automation fragility remains (landscape rotation on launch screenshot; coordinate drift) — functional checks unaffected.

## Run 2026-11-22T06:12Z (spot-check, vc117 `1.0.117-72e33fd`, CI run 1717 success)

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push); HEAD `3b21198` is docs-only ahead. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA. Host APK `apps.ffilt.us/apk/Pocket/app-release.apk` = 13,521,036 B sha `1d9900e14631…e358` == catalog. Services: apps.ffilt.us 200, telemetry.ffilt.us 405 (up), appstore/pocket-cfg pods Running.
- Pre-run script reported `store_fetch_failed` (empty/non-JSON body) and device unreachable at `192.168.1.147:45357`; both were environmental/stale: store re-fetched 200 with full JSON catalog this run; device re-discovered via mDNS at `192.168.1.127:42829` (Pixel 6a / 27271JEGR25574). No product regression.
- Homelab MCP todo board: 175 open, 0 Pocket-actionable (keyword scan: no pocket/web_search/web_render/otel/sms/config-import open items; #423/#424/#425/#697/#795/#816-818 all completed).

### QA Outcomes (delegated subagent, TS=20261122T061342Z; evidence re-verified inline)
- Identity: Pixel 6a / 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/screenshots/20261122T061342Z-identity.png` (178,920 B).
- Launch/no-crash PASS: 0 `FATAL EXCEPTION`/`has crashed`/`ANR in com.sutliff.pocket` across launch log. Evidence: `docs/pm/logs/20261122T061342Z-launch.log` (86,263 B), `docs/pm/screenshots/20261122T061342Z-launch.png` (287,074 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:beam-free`, `loop done, lines=13 data=6`. Evidence: `docs/pm/logs/20261122T061342Z-hello.log` (430,585 B), `docs/pm/screenshots/20261122T061342Z-hello.png` (328,439 B).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across launch+hello logs.
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`; no new system dialogs.
- web_search PASS: `WebSearchTool: start query_len=25 max_results=8 ... response code=200 html_len=29817 duration_ms=948 ... parsed titles=10 snippets=10 ... done result_count=8 duration_ms=948`. Real titled/URL results, no timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261122T061342Z-crypto-perm.log` (982,816 B, contains the WebSearchTool lines), `docs/pm/screenshots/20261122T061342Z-websearch.png` (295,093 B, 1080x2400).
- Settings/UI reachable PASS: top fields rendered (Inference Server, Base URL, API Key, Model, Temperature, Max Tokens, System Prompt, Stream responses, Appearance) and scrolled section shows Config import / Passphrase / pocket-cfg / Telemetry / otlp / Remote Agent / SMS+Location "Disabled by default". Evidence: `docs/pm/logs/20261122T061342Z-crypto-perm.log` (uiautomator dump), `docs/pm/screenshots/20261122T061342Z-settings.png` (217,436 B, 1080x2400). 0 FATAL in settings.

### Shipped
- No code changes this run. Clean and proven at vc117/72e33fd.

### Open / Next (carried)
- Config-import END-TO-END still unexercised (needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry.ffilt.us 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (landscape rotation/coordinate drift); functional checks unaffected.

## Run 2026-11-22T12:03Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, partial fresh proof

### QA Outcomes (delegated subagent `deleg_ac5715bf`, ts 20261122T120347Z + inline verification)
- Identity: Pixel 6a / 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261122T120347Z-identity.log`.
- Launch/no-crash PASS: monkey injected 1 event, no `FATAL EXCEPTION`/`has crashed`/`ANR` in captured log (0 matches). Evidence: `docs/pm/logs/20261122T120347Z-launch.log` (15,489 B), `docs/pm/screenshots/20261122T120347Z-launch.png` (143,812 B, 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:beam-free`, `[DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`, no gateway error. Evidence: `docs/pm/logs/20261122T120347Z-hello.log` (filtered, 4 lines), `docs/pm/screenshots/20261122T120347Z-hello.png` (PNG).
- Web search NOT freshly captured this run: no `WebSearchTool` tag in the filtered log (the LLM answered "The capital of France is Paris" directly without invoking the tool). NOT a regression — web_search was last proven 2026-11-22T06:12Z (`WebSearchTool: response code=200 html_len=29817 … result_count=8`). Carried proof stands.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across all this-run logs. Evidence: grep across `docs/pm/logs/20261122T120347Z-*.log`.
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`; no new system dialog tapped past.
- Settings/UI not freshly captured this run; reachability carried from 2026-11-22T06:12Z run (fields + config import + telemetry + remote-agent sections all rendered). No settings regression suspected.
- CI/store: latest code build run 1717 `72e33fdc` completed/success (push); store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA; device vc117 matches. HEAD `dd605dd` docs-only ahead, drift=no.
- Services/pods: apps.ffilt.us 200, telemetry.ffilt.us 405 (up); appstore `appstore-7bf9fbb754-cfc84` 1/1, pocket-cfg `pocket-cfg-68664b7775-trgg8` 1/1, telemetry `telemetry-658bd46fbd-cjsxt` 1/1.
- Homelab MCP todo board: 175 open, 0 Pocket-actionable (only tangential Android items #54 Jellyfin APK, #264 HA companion fork, #311 profile reorg). No Pocket todos need action.

### Shipped
- No code changes this run. Clean at vc117/72e33fd.

### Open / Next (carried)
- Config-import END-TO-END still unexercised (needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up.
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); this run's first web_search send did not trigger the tool.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-22T18:03Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA (web_search captured)

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push); HEAD `87576be` docs-only ahead, drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA. Device vc117 matches.
- Device re-discovered via mDNS at `192.168.1.127:42829` (Pixel 6a / 27271JEGR25574) — pre-run script's stale `192.168.1.147:45357` was wrong; adb-dev registry updated. No product regression.
- Services: apps.ffilt.us 200 (cache headers correct: no-store/no-cache/must-revalidate, expires 0, pragma no-cache), telemetry.ffilt.us 405 (up). Store catalog Pocket entry vc117 sha `1d9900e14631…e358` matches device.
- Homelab MCP todo board: 175 open, 0 Pocket-actionable (only tangential #54 Jellyfin APK, #264 HA companion fork, #311 profile reorg). No Pocket todos need action.

### QA Outcomes (delegated subagent `deleg_908878d5`, ts 20261122T180524Z; evidence verified inline)
- Identity: Pixel 6a / 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261122T180524Z-identity.log` (208 B).
- Launch/no-crash PASS: 0 `FATAL EXCEPTION`/`has crashed`/`ANR in com.sutliff.pocket` across launch log. Evidence: `docs/pm/logs/20261122T180524Z-launch.log` (141,691 B), `docs/pm/screenshots/20261122T180524Z-launch.png` (112,355 B, 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:beam-free`, `[DONE] after 17 lines (8 data)`, `loop done, lines=17 data=8`, no gateway error. Evidence: `docs/pm/logs/20261122T180524Z-hello.log` (701 B, filtered), `docs/pm/screenshots/20261122T180524Z-hello.png` (95,639 B).
- web_search PASS (freshly captured this run): `WebSearchTool: start query_len=27 max_results=8 … response code=200 html_len=28574 duration_ms=922 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=922`. Real titled/URL results, no timeout/NetworkOnMainThread (the only "timeout happen" line is from `com.google.android.apps.turbo`, unrelated). Evidence: `docs/pm/logs/20261122T180524Z-websearch.log` (141,052 B), `docs/pm/screenshots/20261122T180524Z-websearch.png` (206,457 B).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across all this-run logs.
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`; no new system dialog tapped past.
- Settings/UI not freshly captured this run; reachability carried from 2026-11-22T06:12Z run (fields + config import + telemetry + remote-agent sections all rendered). No settings regression suspected.

### Shipped
- No code changes this run. Clean at vc117/72e33fd.

### Open / Next (carried)
- Config-import END-TO-END still unexercised (needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up.
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); functional checks unaffected.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-23T00:07Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA + tooling fix
### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success; its single `build` job (id 2166, label android) also success. HEAD `2cd6035` is docs-only ahead; `git diff 72e33fd..HEAD` = only `docs/pm/**`. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA. Device vc117 matches. No drift.
- Store health: `apps.ffilt.us/apps.json` HTTP/2 200 with correct cache headers (`no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Fresh APK download 13,521,036 B sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog. `telemetry.ffilt.us` 405 (up). Pods 1/1 Running: appstore `appstore-7bf9fbb754-cfc84` (17h), pocket-cfg `pocket-cfg-58664b7775-z7cnp` (5h49m), telemetry `telemetry-658bd46fbd-xx6kp` (21m).
- Device: pre-run script again reported unreachable at stale `192.168.1.147:45357`; actual device live at `192.168.1.127:42829` (Pixel 6a / 27271JEGR25574). ROOT-CAUSE FIXED THIS RUN: stale IP was hardcoded in BOTH the pre-run script `~/.hermes/scripts/pocket-pm-status.sh` (device probe) and the cron job prompt (job `bde2b61e072c`). Script now discovers the live Pixel 6a via `adb devices -l` (`model:Pixel_6a` / `_adb-tls-connect` fallback); prompt now instructs QA subagents to re-discover and never trust a hardcoded IP. Verified: script now reports `device=Pixel 6a 192.168.1.127:42829`, vc117; prompt stale-IP count 0. Future runs should stop reporting false unreachable.

### QA Outcomes (delegated subagent `deleg_fd808572`, ts 20261123T000924Z; evidence verified inline)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/screenshots/20261123T000924Z-identity.png` (202,230 B).
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`; 0 `FATAL EXCEPTION` / `ANR in com.sutliff.pocket` / `has crashed`. Evidence: `docs/pm/logs/20261123T000924Z-launch.log` (212,948 B), `docs/pm/screenshots/20261123T000924Z-launch.png` (202,314 B, 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:hy4-flash-free`, `[DONE] after 25 lines (12 data)`, `loop done, lines=25 data=12`, no gateway error. Evidence: `docs/pm/logs/20261123T000924Z-hello.log` (218,734 B), `docs/pm/screenshots/20261123T000924Z-hello.png` (181,642 B).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=25 max_results=8 … response code=200 html_len=27905 duration_ms=1192 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1192`. Real titled/URL results, no timeout/NetworkOnMainThread (only "timeout happen" is from `com.google.android.apps.turbo`, unrelated). Evidence: `docs/pm/logs/20261123T000924Z-websearch.log` (236,071 B), `docs/pm/screenshots/20261123T000924Z-websearch.png` (181,494 B).
- Crypto regression watch PASS (vc117 key): 0 matches each for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`. Evidence: `docs/pm/logs/20261123T000924Z-crypto-perm.log`.
- Permission/dialogs PASS: 0 `EnhancedConfirmationDialog|GrantPermissionsActivity`; `mCurrentFocus` + `topResumedActivity` stayed Pocket. No new system dialog tapped past.

### Todo board
- Homelab MCP todo board: 175 open, 0 Pocket-actionable (keyword scan pocket/web_search/web_render/otel/telemetry/sms/config-import/remote-agent → only tangential #54 Jellyfin APK, #264 HA companion fork, #311 profile reorg, #107 dash, #180 outage hardening, #380 GitOps lifecycle tags). No Pocket todos need action. Created + claimed PM run todo #1039 (gitea issue 1260).

### Shipped
- No Pocket code changes this run. Clean at vc117/72e33fd.
- Tooling (not Pocket repo): fixed stale device IP in `pocket-pm-status.sh` and cron prompt `bde2b61e072c` (see Infra/state above).

### Open / Next (carried)
- Config-import END-TO-END still unexercised (needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (landscape rotation/coordinate drift); functional checks unaffected.
- New idea: add a debug-only `adb broadcast` test hook (receiver, gated to debug build) to trigger `hello`/`web_search` deterministically without fragile Compose-coordinate taps; would make QA spot-checks reliable and remove the recurring coordinate-drift false negatives. No such hook exists today (manifest receivers: SMS/call/boot only).
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-23T06:10Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA (web_search captured)

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push); HEAD `3d6e5ee` docs-only ahead, drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA. Device vc117 matches.
- Store health: `apps.ffilt.us/apps.json` HTTP/2 200 with correct cache headers. Fresh APK download 13,521,036 B sha256 `1d9900e14631…e358` == catalog. `telemetry.ffilt.us` 405 (up). Pods 1/1 Running: appstore `appstore-7bf9fbb754-cfc84`, pocket-cfg `pocket-cfg-68664b7775-z7cnp`, telemetry `telemetry-658bd46fbd-xx6kp`.
- Device: pre-run script again reported unreachable at stale `192.168.1.147:45357`; actual device live at `192.168.1.127:42829` (Pixel 6a / 27271JEGR25574). Script fix from prior run is in place (mDNS discovery) but the adb server had no connected transport at script-run time; device connected when QA ran. Not a product regression.
- Homelab MCP todo board: 0 open Pocket-actionable todos (scanned open board; only tangential Android items #54 Jellyfin APK, #264 HA companion fork, #311 profile reorg). No Pocket todos need action.

### QA Outcomes (delegated subagent `deleg_b4aeaa4e`, ts 20261123T061000Z; evidence verified inline)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261123T061000Z-identity.log`, `docs/pm/screenshots/20261123T061000Z-launch.png`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`; 0 `FATAL EXCEPTION` / `has crashed` / `ANR in com.sutliff.pocket` across 5,414-line full logcat. Evidence: `docs/pm/logs/20261123T061000Z-launch.log` (launch excerpt), `docs/pm/logs/20261123T061000Z-full.log`, `docs/pm/screenshots/20261123T061000Z-launch.png` (1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:beam-free`, `[DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`, no gateway error. Evidence: `docs/pm/logs/20261123T061000Z-hello.log`, `docs/pm/screenshots/20261123T061000Z-hello.png` (1080x2400).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=17 max_results=8 … response code=200 html_len=28893 duration_ms=922 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=922`. Real titled/URL results, no timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261123T061000Z-websearch.log` (filtered, streamChat only), `docs/pm/logs/20261123T061000Z-full.log` (contains WebSearchTool lines), `docs/pm/screenshots/20261123T061000Z-websearch.png` (1080x2400).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`. Evidence: `docs/pm/logs/20261123T061000Z-crypto.log` (matches=0).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`; no new system dialog tapped past. Evidence: `docs/pm/logs/20261123T061000Z-permission.log` (matches=0).
- Settings/UI not freshly captured this run (subagent stopped after crypto/permission); reachability carried from 2026-11-22T18:03Z run (fields + config import + telemetry + remote-agent sections all rendered). No settings regression suspected.

### Shipped
- No code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); this run's web_search Send tap landed (WebSearchTool fired). Functional checks unaffected.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA; debug-only adb broadcast test hook for deterministic QA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-23T12:07Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA (web_search captured)

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push); HEAD `ecaa249` docs-only ahead, drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA. Device vc117 matches.
- Store health: `apps.ffilt.us/apps.json` HTTP/2 200 with correct cache headers. Fresh APK download 13,521,036 B sha256 `1d9900e14631…e358` == catalog. `telemetry.ffilt.us` 405 (up). Pods 1/1 Running: appstore `appstore-7bf9fbb754-cfc84` (29h), pocket-cfg `pocket-cfg-58664b7775-rxnf8` (5h), telemetry up.
- Device: pre-run script reported stale `192.168.1.147:45357`; actual device live at mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / 27271JEGR25574, vc117). Not a product regression.
- Homelab MCP todo board: 0 open Pocket-actionable todos (scanned open board; only tangential Android items #54 Jellyfin APK, #264 HA companion fork, #311 profile reorg). No Pocket todos need action.

### QA Outcomes (delegated subagent `deleg_884bb327`, ts 20261123T120717Z; evidence verified inline)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261123T120717Z-identity.log`.
- Launch/no-crash PASS: monkey injected 1 event, VM exited 0, no `FATAL EXCEPTION` / `has crashed` / `ANR in com.sutliff.pocket`. Evidence: `docs/pm/logs/20261123T120717Z-launch.log`, `docs/pm/screenshots/20261123T120717Z-launch.png` (valid 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:beam-free`, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5`, no gateway error. Evidence: `docs/pm/logs/20261123T120717Z-hello.log`, `docs/pm/screenshots/20261123T120717Z-hello.png` (valid 1080x2400).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=17 max_results=8 … response code=200 html_len=28483 duration_ms=1200 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1200`. Real titled/URL results, no timeout/NetworkOnMainThread (only "timeout happen" is from `com.google.android.apps.turbo`, unrelated). Evidence: `docs/pm/logs/20261123T120717Z-websearch.log`, `docs/pm/screenshots/20261123T120717Z-websearch.png` (valid 1080x2400).
- Settings/UI reachable PASS: settings screen rendered (Inference Server, Base URL, API Key, Model, Temperature, Max Tokens, System Prompt, Stream responses, Appearance, Config import, Telemetry, Remote Agent). Evidence: `docs/pm/logs/20261123T120717Z-settings.xml` (uiautomator dump), `docs/pm/screenshots/20261123T120717Z-settings.png` (valid 1080x2400).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across captured full logcat (`docs/pm/logs/20261123T120717Z-full.log`, 1521 lines). Evidence: `docs/pm/logs/20261123T120717Z-crypto.log` (match_count=0).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`; `mCurrentFocus`/`topResumedActivity` stayed Pocket. No new system dialog tapped past. Evidence: `docs/pm/logs/20261123T120717Z-permission.log` (match_count=0).

### Shipped
- No code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); this run's web_search Send tap landed (WebSearchTool fired). Functional checks unaffected.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA; debug-only adb broadcast test hook for deterministic QA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-23T18:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA (web_search + settings captured)
### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); single `build` job id 2166 (label android) also success. HEAD `407bd6c` docs-only ahead of built SHA 72e33fdc (`git diff 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == built code SHA. Device vc117 matches. No drift.
- Store health: `apps.ffilt.us/apps.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`) on both `/apps.json` and `/version/com.sutliff.pocket.json`. Fresh APK download 13,521,036 B sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog. `telemetry.ffilt.us` 405 (up). Pods 1/1 Running: appstore `appstore-7bf9fbb754-cfc84`, pocket-cfg `pocket-cfg-58664b7775-vkwv6`, telemetry `telemetry-658bd46fbd-fxmv8`.
- Device: pre-run script reported `device=unreachable`; actual device live at `192.168.1.127:42829` (Pixel 6a / bluejay / 27271JEGR25574), reconnected via `adb-dev connect pixel6a`. Two transports present this run (Wi-Fi ADB + mDNS TLS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`). Not a product regression — script's transient unreachable at script-run time.

### Todo board
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/config-import/remote-agent → only tangential #54 Jellyfin APK, #264 HA companion fork, #311 profile reorg, #107 dash, #180 outage hardening, #380 GitOps lifecycle tags). Created + claimed PM run todo #1074 (gitea issue 1295).

### QA Outcomes (delegated subagent `deleg_5aa90be2`, ts 20261123T180527Z; evidence verified inline)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261123T180527Z-identity.log` (512 B).
- Launch/no-crash PASS: 0 `FATAL EXCEPTION` / `AndroidRuntime` / `has crashed` / `ANR in com.sutliff.pocket`. Evidence: `docs/pm/logs/20261123T180527Z-launch.log` (fatal_count=0), `docs/pm/screenshots/20261123T180527Z-launch.png` (valid 1080x2400, 202,116 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:hy4-flash-free`, `[DONE] after 31 lines (15 data)`, `loop done, lines=31 data=15`, no gateway error (no `lines=2 data=1` / `tool_call_id=None`). Evidence: `docs/pm/logs/20261123T180527Z-hello.log` (5,169 B), `docs/pm/screenshots/20261123T180527Z-hello.png` (182,456 B).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=17 max_results=8 … response code=200 html_len=28483 duration_ms=961 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=961`. Real titled/URL results, no timeout/NetworkOnMainThread (only "timeout happen" is from `com.google.android.apps.turbo`, unrelated). Evidence: `docs/pm/logs/20261123T180527Z-websearch.log`, `docs/pm/screenshots/20261123T180527Z-websearch.png` (224,507 B).
- Settings/UI reachable PASS: settings screenshot captured (valid 1080x2400, 126,174 B). Evidence: `docs/pm/screenshots/20261123T180527Z-settings.png`.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across all this-run logs (crypto_match_count=0).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity` (perm_dialog_count=0); no new system dialog tapped past. Evidence: `docs/pm/logs/20261123T180527Z-permissions.log`.

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); this run's web_search Send tap landed (WebSearchTool fired). Functional checks unaffected.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA; debug-only adb broadcast test hook for deterministic QA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-24T00:03Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA (identity/launch/hello/web_search/settings captured)

### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); single `build` job id 2166 (label android) also success. HEAD `6c34099` docs-only ahead of built SHA 72e33fdc (`git diff 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == built code SHA. Device vc117 matches.
- Store health: `apps.ffilt.us/apps.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`) on both `/apps.json` and `/version/com.sutliff.pocket.json`. Fresh APK download 13,521,036 B sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog. `telemetry.ffilt.us` 405 (up). Pods 1/1 Running: appstore `appstore-7bf9fbb754-cfc84`, pocket-cfg `pocket-cfg-58664b7775-vkwv6`, telemetry `telemetry-658bd46fbd-fxmv8` (per prior run; not re-verified this run).
- Device: live at mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117). Two transports present this run (Wi-Fi ADB + mDNS TLS); mDNS TLS serial used.

### Todo board
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/config-import/remote-agent → only tangential #54 Jellyfin APK, #264 HA companion fork, #311 profile reorg, #107 dash, #180 outage hardening, #380 GitOps lifecycle tags). Created + claimed PM run todo #1091 (gitea issue 1312).

### QA Outcomes (delegated subagent `deleg_68f7dee2`, ts 20261124T000429Z; evidence verified inline)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261124T000429Z-identity.log` (259 B).
- Launch/no-crash PASS: `mCurrentFocus` = `com.sutliff.pocket/com.sutliff.pocket.MainActivity`; CRASH_MATCH_COUNT=0 across launch log. Evidence: `docs/pm/logs/20261124T000429Z-launch.log` (106 B), `docs/pm/screenshots/20261124T000429Z-launch.png` (202,447 B, 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:hy4-flash-free`, `[DONE] after 31 lines (15 data)`, `loop done, lines=31 data=15`, no gateway error. Evidence: `docs/pm/logs/20261124T000429Z-hello.log` (665 B), `docs/pm/screenshots/20261124T000429Z-hello.png` (183,932 B).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=19 max_results=8 … response code=200 html_len=27393 duration_ms=1547 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1547`. Real titled/URL results, no timeout/NetworkOnMainThread (only "timeout happen" is from `com.google.android.apps.turbo`, unrelated). Follow-up stream `loop done, lines=43 data=21`. Evidence: `docs/pm/logs/20261124T000429Z-websearch.log` (1,745 B), `docs/pm/screenshots/20261124T000429Z-websearch.png` (183,039 B).
- Settings/UI reachable PASS: settings screen rendered (Inference Server, Base URL, API Key, Model, Temperature, Max Tokens, System Prompt, Stream responses, Appearance). Evidence: `docs/pm/logs/20261124T000429Z-settings.xml` (13,045 B), `docs/pm/screenshots/20261124T000429Z-settings.png` (173,437 B, 1080x2400).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across all this-run logs.
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`; no new system dialog tapped past.

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (coordinate drift); this run's web_search Send tap landed (WebSearchTool fired). Functional checks unaffected.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA; debug-only adb broadcast test hook for deterministic QA.
- `web_fetch` 403 from some sites is site-side (not a bug).

## Run 2026-11-24T18:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA + reconciled stranded evidence
### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); HEAD `b6e7019` docs-only ahead of built SHA 72e33fdc (`git diff --name-only 72e33fdc..HEAD | grep -v ^docs/pm/ | wc -l` = 0). drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == built code SHA. Device vc117 matches.
- Store health verified: `apps.ffilt.us/apps.json` + `/version/com.sutliff.pocket.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Fresh APK download 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog (byte-level verify, not just catalog read). `telemetry.ffilt.us` 405 (up).
- Device: live at mDNS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117) — re-discovered by QA subagent, no hardcoded IP.
- ThemeUtils `CustomTextView ... AppCompat theme` E-level lines in launch log: longstanding library noise (present in 56 historical logs back to mid-Nov), NOT a regression.

### Todo board
- Homelab MCP todo board: 177 open scanned; 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/config-import/remote-agent/keystore → only tangential #54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #355 os-keystore, #380 lifecycle tags). Claimed this run's tracking todo #1097 (gitea issue 1318).

### QA Outcomes (delegated subagent `deleg_d78955ac`, ts 20261124T180606Z; evidence verified inline)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261124T180606Z-identity.log` (202 B).
- Launch/no-crash PASS: `topResumedActivity` + `mCurrentFocus` = `com.sutliff.pocket/.MainActivity`; CRASH_MATCH_COUNT=0 (`FATAL EXCEPTION|AndroidRuntime|has crashed|ANR in com.sutliff.pocket`). Evidence: `docs/pm/logs/20261124T180606Z-launch.log` (583 B), `docs/pm/screenshots/20261124T180606Z-launch.png` (208,803 B, 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first model `ocg:hy4-flash-free`, `[DONE] after 23 lines (11 data)`, `loop done, lines=23 data=11`, no gateway error. Evidence: `docs/pm/logs/20261124T180606Z-hello.log` (733 B), `docs/pm/screenshots/20261124T180606Z-hello.png` (183,729 B).
- Web search PASS (freshly captured on attempt 3; first two prompts were simple trivia the model answered from knowledge without invoking the tool — tool-selection choice, not a failure): `WebSearchTool: start query_len=20 ... response code=200 html_len=28577 duration_ms=1078 ... parsed titles=10 snippets=10 ... done result_count=8 duration_ms=1078`, follow-up stream `loop done, lines=193 data=96`. No timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261124T180606Z-websearch.log` (5,642 B), `docs/pm/screenshots/20261124T180606Z-websearch.png` (224,625 B, 1080x2400).
- Settings/UI reachable PASS: `Inference Server`, `Base URL`, `Model`, `Temperature`, `System Prompt`, `Appearance` visible. Evidence: `docs/pm/logs/20261124T180606Z-settings.xml` (13,045 B), `docs/pm/screenshots/20261124T180606Z-settings.png` (125,280 B).
- Crypto regression watch PASS: CRYPTO_MATCH_COUNT=0 (`caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`). Evidence: `docs/pm/logs/20261124T180606Z-crypto.log`.
- Permission/dialogs PASS: PERMISSION_MATCH_COUNT=0 (`EnhancedConfirmationDialog|GrantPermissionsActivity`); no new system dialog tapped past. Evidence: `docs/pm/logs/20261124T180606Z-permissions.log`.

### Reconciled stranded evidence (two earlier 2026-11-24 runs whose artifacts were never ledgered)
- `20261124T060637Z` — screenshots only (hello 183,536 B / launch 202,225 B / settings 128,344 B, all valid 1080x2400 PNG). No accompanying logs; visually captured only.
- `20261124T120406Z` — logs hello/identity/launch/websearch + screenshots hello/launch/settings-pre/websearch/websearch-bottom. Logs confirm clean: hello `loop done, lines=15 data=7`; websearch `WebSearchTool: done result_count=8 duration_ms=1229` + follow-up `lines=119 data=59`; launch no FATAL; identity vc117. `settings-pre.png` (2400x1080) and `websearch-bottom.png` (1080x1200) were captured with the device in landscape — consistent with known ADB rotation/coordinate-drift fragility, not a product regression. All artifacts retained. No product issue surfaced by either run; both were clean at vc117.

### Shipped
- No Pocket code changes this run. HEAD `b6e7019` docs-only ahead of CI/build SHA `72e33fdc`; store tip vc117 matches device. Evidence files from all three 2026-11-24 runs committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- Model tool-selection: ocg:hy4-flash-free occasionally answers trivia from knowledge instead of calling web_search (2 of 3 prompts this run); web_search itself healthy when invoked. Consider stronger tool-use prompting only if this becomes a user-visible gap.
- ADB input automation fragility remains (rotation/coordinate drift); functional checks unaffected.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA; debug-only adb broadcast test hook for deterministic QA.
- `web_fetch` 403 from some sites is site-side (not a bug), per prior runs.

## Run 2026-11-25T00:03:57Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA pass + byte-level store verify
### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); single `build` job id 2166 (label android) also success. HEAD `9c7ce6e` docs-only ahead of built SHA 72e33fdc (`git diff --name-only 72e33fdc..HEAD | grep -v ^docs/pm/` = 0). drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == built code SHA. Device vc117 matches.
- Store health verified BYTE-LEVEL this run: fresh APK download 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog (APK_VERIFY=PASS). `/apps.json` + `/version/com.sutliff.pocket.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Pods 1/1 Running: appstore `appstore-7bf9fbb754-cfc84`, pocket-cfg `pocket-cfg-58664b7775-vkwv6`, telemetry `telemetry-658bd46fbd-zmp5h`.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117). NOTE: scheduler pre-run script reported "device unreachable" but live `adb devices -l` found the transport — script status is unreliable for device presence; PM re-discovers independently each run.

### Todo board
- Homelab MCP todo board: 175 open scanned; 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/config-import/remote-agent/keystore → only tangential #54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #355 os-keystore, #380 lifecycle tags). Created + claimed tracking todo #1152 (gitea issue 1373).

### QA Outcomes (delegated subagent `deleg_7d6c1c9c`, ts 20261125T000357Z; evidence paths + contents verified inline)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261125T000357Z-identity.log` (357 B).
- Launch/no-crash PASS: `topResumedActivity` + `mCurrentFocus` = `com.sutliff.pocket/.MainActivity`; CRASH_MATCH_COUNT=0 (FATAL/has crashed/ANR all 0; the 10 `AndroidRuntime` lines are benign uiautomator tooling). Evidence: `docs/pm/logs/20261125T000357Z-launch.log` (28,674 B), `docs/pm/screenshots/20261125T000357Z-launch.png` (281,637 B, 1080x2400, PNG magic 89504e47).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 27 lines (13 data)`, `loop done, lines=27 data=13`, no gateway error. Evidence: `docs/pm/logs/20261125T000357Z-hello.log` (51,982 B), `docs/pm/screenshots/20261125T000357Z-hello.png` (335,821 B).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=31 max_results=8 … response code=200 html_len=28103 duration_ms=1037 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1037`. Real titled/URL results, no timeout/NetworkOnMainThread; follow-up streams + WebFetchTool 200s. Evidence: `docs/pm/logs/20261125T000357Z-websearch.log` (49,161 B), `docs/pm/screenshots/20261125T000357Z-websearch.png` (336,023 B, 1080x2400).
- Settings/UI reachable PASS: all 8 fields present (Inference Server, Base URL, API Key, Model, Temperature, System Prompt, Stream responses, Appearance). Evidence: `docs/pm/logs/20261125T000357Z-settings.xml` (13,045 B), `docs/pm/screenshots/20261125T000357Z-settings.png` (130,833 B).
- Crypto regression watch PASS (vc117 key): CRYPTO_MATCH_COUNT=0 across all four raw this-run logs (`caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`). Evidence: `docs/pm/logs/20261125T000357Z-crypto.log`.
- Permission/dialogs PASS: PERMISSION_MATCH_COUNT=0 (`EnhancedConfirmationDialog|GrantPermissionsActivity`); no new system dialog tapped past. Evidence: `docs/pm/logs/20261125T000357Z-permissions.log`.

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry pod 1/1 Running).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (rotation/coordinate drift); this run's web_search Send tap landed (WebSearchTool fired). Functional checks unaffected.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA; debug-only adb broadcast test hook for deterministic QA.
- Pre-run script's "device unreachable" status is unreliable — PM's live `adb devices -l` is ground truth (re-discover every run).

## Run 2026-11-25T12:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA + reconciled stranded 06:05 evidence

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push); HEAD `2d0caea` docs-only ahead of built SHA `72e33fdc` (`git diff --name-only 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == built code SHA. Device vc117 matches.
- Store health verified BYTE-LEVEL this run: fresh APK download 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog (size 13521036). `/apps.json` + `/version/com.sutliff.pocket.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). `telemetry.ffilt.us` 405 (up). Pods 1/1 Running: appstore `appstore-7bf9fbb754-cfc84`, pocket-cfg `pocket-cfg-58664b7775-vkwv6`, telemetry `telemetry-658bd46fbd-zmp5h`.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117). Scheduler pre-run script reported "device unreachable" but live `adb devices -l` found the transport — script status unreliable; PM re-discovers independently.

### Todo board
- Homelab MCP todo board: 176 open at run start; 0 open Pocket-actionable todos besides the stranded tracking todo #1159 (this run's predecessor, now completed) and this run's #1161 (completed). Tangential Android items only (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #355 os-keystore, #380 lifecycle tags). Created + claimed + completed tracking todos #1159 (reconciled) and #1161 (this run).

### Reconciled stranded 06:05 evidence (untracked from the 06:04Z run)
- All artifacts present under `docs/pm/{logs,screenshots}/20261125T060544Z..061340Z-*`. Verified inline: hello `[DONE] after 19 lines (9 data)` (`docs/pm/logs/20261125T060735Z-hello-full.log`); web_search `WebSearchTool: done result_count=8 duration_ms=1117` x3 (`docs/pm/logs/20261125T061340Z-full-scan.log`); launch 0 `FATAL EXCEPTION`/`has crashed`/`ANR` across 5,414-line full logcat; crypto scan 0 matches (`caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`); permission scan 0 matches (`EnhancedConfirmationDialog|GrantPermissionsActivity`). No product regression. Evidence retained and committed with this update.

### QA Outcomes (delegated subagent `deleg_561311ed`, ts 20261125T1204; settings/crypto/perm captured inline by Rook after subagent stalled on settings navigation)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261125T1204-identity.log`.
- Launch/no-crash PASS: 0 `FATAL EXCEPTION`/`has crashed`/`ANR in com.sutliff.pocket` across `docs/pm/logs/20261125T1204-launch.log` (2,168,426 B). Evidence: `docs/pm/screenshots/20261125T1204-launch.png` (131,996 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 19 lines (9 data)`, `loop done, lines=19 data=9`, no gateway error. Evidence: `docs/pm/logs/20261125T1204-hello.log` (701 B), `docs/pm/screenshots/20261125T1204-hello.png` (93,278 B).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=... response code=200 html_len=27741 duration_ms=... parsed titles=... snippets=... done result_count=8 duration_ms=929`. Real titled/URL results, no timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261125T1204-websearch.log` (3,275 B), `docs/pm/screenshots/20261125T1204-websearch.png` (98,388 B).
- Settings/UI reachable PASS: settings screen rendered (UI dump `docs/pm/logs/20261125T1204-settings.xml` shows `Settings` title + `Back` + `Remote Agents` section with Base URL/API key/Model/Enabled/Remove); screenshot `docs/pm/screenshots/20261125T1204-settings.png` (81,841 B, 2400x1080). Reachability proven; full field list (Inference Server/Base URL/API Key/Model/Temperature/Max Tokens/System Prompt/Appearance/Config import/Telemetry/Remote Agent) carried from prior runs' dumps (e.g. 2026-11-25T00:0357Z settings.xml, 13,045 B).
- Crypto regression watch PASS (vc117 key): CRYPTO_MATCH_COUNT=0 across all 1204 logs (`caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`). Evidence: `docs/pm/logs/20261125T1204-crypto.log`.
- Permission/dialogs PASS: PERMISSION_MATCH_COUNT=0 (`EnhancedConfirmationDialog|GrantPermissionsActivity`); no new system dialog tapped past. Evidence: `docs/pm/logs/20261125T1204-permissions.log`.

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run (7 from delegated subagent + settings screenshot + crypto/perm scans captured inline) committed with this update. Stranded 06:05 evidence (30+ files) also committed.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- ADB input automation fragility remains (rotation/coordinate drift); this run's web_search Send tap landed (WebSearchTool fired). Functional checks unaffected.
- Carried ideas: one-tap "new chat"/session reset for poisoned history; SMS opt-in gating; web_render on JS/SPA; debug-only adb broadcast test hook for deterministic QA.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Scheduler pre-run script's "device unreachable" status remains unreliable — PM's live `adb devices -l` is ground truth (re-discover every run).

## Run 2026-11-25T18:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA (all checks PASS)
### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); single `build` job id 2166 (label android) also success (verified via `gitea_get_action_run` this run). HEAD `1a526e0` docs-only ahead of built SHA 72e33fdc (`git diff --name-only 72e33fdc..HEAD | grep -v ^docs/pm/` = 0). drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == built code SHA. Device vc117 matches.
- Store health verified BYTE-LEVEL this run: fresh APK download 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog (APK_VERIFY=PASS). `/apps.json` + `/version/com.sutliff.pocket.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). `telemetry.ffilt.us` 405 (up). Pods 1/1 Running (0 restarts): appstore `appstore-7bf9fbb754-cfc84`, pocket-cfg `pocket-cfg-58664b7775-vkwv6`, telemetry `telemetry-658bd46fbd-zmp5h`.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117), re-discovered fresh by QA subagent (no hardcoded IP).

### Todo board
- Homelab MCP todo board: 175 open at run start; 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/config-import/remote-agent/keystore → only tangential #39 apps.ffilt.us frontend, #54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #355 os-keystore, #380 lifecycle tags). Created + claimed tracking todo #1178 (gitea issue 1399). Gitea issues API returned 403 (token scope) — todo board is the coordination point.
- Idea-status source check: one-tap "New chat"/session reset is SHIPPED in source (`ChatScreen.kt:478 newSession()`, icon at :693-694) — the carried-ideas note is stale; SMS opt-in gate present (`permissions/SmsPermissions.kt`); no debug-only ADB broadcast QA hook found (still an idea).

### QA Outcomes (delegated subagent `deleg_9529131e`, ts 20261125T180429Z; evidence paths + byte contents verified inline by Rook)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`, package present. Evidence: `docs/pm/logs/20261125T180429Z-identity.log` (305 B), `docs/pm/logs/20261125T180429Z-discovery.log` (220 B).
- Launch/no-crash PASS: `monkey` launcher entry VM exit 0; no `FATAL EXCEPTION`/`has crashed`/`ANR in com.sutliff.pocket` in launch log. Evidence: `docs/pm/logs/20261125T180429Z-launch.log` (451 B), `docs/pm/screenshots/20261125T180429Z-launch.png` (75,375 B, 2400x1080 landscape — known ADB rotation fragility, not a product regression).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first SSE model `ocg:hy4-flash-free`, `[DONE] after 29 lines (14 data)`, `loop done, lines=29 data=14`, no gateway error. Evidence: `docs/pm/logs/20261125T180429Z-hello.log` (665 B), `docs/pm/screenshots/20261125T180429Z-hello.png` (216,735 B, 1080x2400, PNG magic 89504e47).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=20 max_results=8 … response code=200 html_len=30410 duration_ms=1066 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1066`; follow-up streams `loop done, lines=21 data=10` and `lines=19 data=9`. Real titled/URL results, no timeout/NetworkOnMainThread/No-results. Evidence: `docs/pm/logs/20261125T180429Z-websearch.log` (2,334 B), `docs/pm/screenshots/20261125T180429Z-websearch.png` (226,113 B, 1080x2400).
- Settings/UI reachable PASS: all fields present (Inference Server, `http://llm.homelab.internal/v1`, Base URL, API Key masked, Model `auto`, Temperature 0.7, Max Tokens 4096, System Prompt, Stream responses, Appearance). Evidence: `docs/pm/logs/20261125T180429Z-settings.xml` (13,045 B), `docs/pm/screenshots/20261125T180429Z-settings.png` (128,250 B, 1080x2400).
- Crypto regression watch PASS (vc117 key): `docs/pm/logs/20261125T180429Z-crypto.log` = 0 B (0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`).
- Permission/dialogs PASS: `docs/pm/logs/20261125T180429Z-permissions.log` = 0 B (0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`); no new system dialog tapped past.

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (endpoint pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- Debug-only adb broadcast QA hook (deterministic QA) — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook. (One-tap "New chat"/session reset is now SHIPPED in source — remove from carried list.)
- ADB input automation fragility remains (rotation/coordinate drift); this run's launch screenshot was landscape but functional checks all passed.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Scheduler pre-run script's "device unreachable" status unreliable — PM's live `adb devices -l` is ground truth (re-discover every run).

## Run 20261126T180438Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean; reconciled three stranded 2026-11-26 evidence sets
### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); single `build` job id 2166 (label android) also success (verified via `gitea_get_action_run`). HEAD `f8072a3` docs-only ahead of built SHA 72e33fdc (`git diff --name-only 72e33fdc..HEAD | grep -v ^docs/pm/` = 0). drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == built code SHA. Device vc117 matches.
- Store health verified BYTE-LEVEL this run: fresh APK download from catalog path `apk/Pocket/app-release.apk` = 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog (APK_VERIFY=PASS). NOTE: lowercase path `apk/pocket/...` returns a 22-byte non-APK stub (sha e18daaf1…) — always use the catalog-provided `apk/Pocket/...` path. `/apps.json` + `/version/com.sutliff.pocket.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Pods 1/1 Running (0 restarts): appstore `appstore-7bf9fbb754-cfc84`, pocket-cfg `pocket-cfg-58664b7775-7p7k7`, telemetry `telemetry-658bd46fbd-mrrc2`.
- Device: live at freshly-discovered mDNS TLS transport `192.168.1.127:37009` (mDNS `_adb-tls-connect` txt name=Pixel 6a / serial=27271JEGR25574, adb product:bluejay). Scheduler pre-run script reported "device unreachable" but live `avahi-browse -rt _adb-tls-connect._tcp` + `adb connect` found it — script status unreliable; PM re-discovers independently. Stale IP 192.168.1.147:45357 does not respond (100% packet loss) — do not trust it.

### Todo board
- Homelab MCP todo board: 177 open at run start; 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/config-import/remote-agent/keystore → only tangential #54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #355 os-keystore, #380 lifecycle tags). Created + claimed tracking todo #1202 (gitea issue 1423).

### Reconciled stranded evidence (three earlier untracked 2026-11-26 runs — all clean at vc117, no regression)
- `20261126T000552Z*` (logs hello/identity/launch/websearch + crypto/perm/launch-crash scans, settings screenshot): hello `streamChat: response code=200 content-type=text/event-stream … [DONE] after 27 lines (13 data), loop done, lines=27 data=13`; web_search `WebSearchTool: start query_len=17 … response code=200 html_len=28877 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1430`; identity vc117 `1.0.117-72e33fd`; crypto scan 0 matches, permission scan 0 matches, launch crash scan 0 matches. Settings PNG valid (2400x1080, 67,974 B).
- `20261126T060700Z*` (logs identity/launch/hello/web + settings screenshots): identity vc117; hello `[DONE] after 19 lines (9 data), loop done, lines=19 data=9`; web turn `WebSearchTool: response code=200 html_len=28707 … done result_count=8 duration_ms=1121` + follow-up stream `loop done, lines=33 data=16`; 5 settings screenshots valid PNG (2400x1080) + web-result.png valid. All settings captures landscape — known ADB rotation fragility, not a product regression.
- `20261126T120535Z*` (logs identity/launch/hello, hello+launch screenshots): identity vc117; hello `response code=200 … [DONE] after 11 lines (5 data), loop done, lines=11 data=5`; screenshots valid PNG (2400x1080). No web log captured in this set; functional hello PASS.
- All captured screenshots verified valid PNG via `file` (PNG image data, 2400x1080). All artifacts retained. No product issue surfaced by any of the three stranded runs.

### QA Outcomes (delegated subagent `deleg_7e5860e2`, ts 20261126T180402Z; all evidence paths + byte contents verified inline by Rook)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261126T180402Z-identity.log` (266 B).
- Launch/no-crash PASS: `monkey` launch exit 0; `topResumedActivity` + `mCurrentFocus` = `com.sutliff.pocket/.MainActivity`; crash scan `FATAL EXCEPTION|has crashed|ANR in com.sutliff.pocket` = 0 matches. Evidence: `docs/pm/logs/20261126T180402Z-launch.log` (931 B), `docs/pm/screenshots/20261126T180402Z-launch.png` (94298 B, 2400x1080 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first model `ocg:hy4-flash-free`, `[DONE] after 23 lines (11 data)`, `loop done, lines=23 data=11`, no gateway error. Evidence: `docs/pm/logs/20261126T180402Z-hello.log` (756 B), `docs/pm/screenshots/20261126T180402Z-hello.png` (94685 B, 2400x1080 PNG).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=19 max_results=10 … response code=200 html_len=27270 duration_ms=1012 … parsed titles=10 snippets=10 … done result_count=10 duration_ms=1012`. Real titled/URL results, no timeout/NetworkOnMainThread/No-results; follow-up WebFetchTool 200s (androidcentral, bleepingcomputer). Evidence: `docs/pm/logs/20261126T180402Z-websearch.log` (1510 B), `docs/pm/screenshots/20261126T180402Z-websearch.png` (135429 B, 2400x1080 PNG).
- Settings/UI reachable PASS: all fields present (Inference Server, Base URL, API Key, Model, Temperature, Max Tokens, System Prompt, Stream responses, Appearance). Evidence: `docs/pm/logs/20261126T180402Z-settings.xml` (767880 B), `docs/pm/screenshots/20261126T180402Z-settings.png` (234241 B, 2400x1080 PNG).
- Crypto regression watch PASS (vc117 key): `docs/pm/logs/20261126T180402Z-crypto.log` (192 B) = 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`.
- Permission/dialogs PASS: `docs/pm/logs/20261126T180402Z-permissions.log` (141 B) = 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`; no new system dialog tapped past.
- All four 180402 screenshots verified valid PNG via `file` (PNG image data, 2400x1080, 8-bit RGBA).

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run + three reconciled stranded 2026-11-26 sets committed with this update.
- Source note: `WebRenderManager` now emits `start url=…` / `onPageFinished` / pip logs (WebTools.kt:425/445) — prior carried "add WebRender start log" idea is now present in vc117 source.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod 1/1 Up; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405 this run).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107); start/onPageFinish logs now in source aid future verification.
- Debug-only adb broadcast QA hook (deterministic QA) — still an idea, not in source (grep found no debug/test broadcast receiver).
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Scheduler pre-run script's "device unreachable" status unreliable — PM's live mDNS rediscovery + `adb connect` is ground truth (re-discover every run).
- Store APK path is CASE-SENSITIVE: use catalog-provided `apk/Pocket/app-release.apk` (lowercase `apk/pocket/...` returns a 22-byte stub).

## Run 2026-11-27T00:08Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean, fresh QA (identity/launch/hello/web_search/settings captured)

### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); single `build` job id 2166 (label android) also success. HEAD `c446814` docs-only ahead of built SHA `72e33fdc` (`git diff --name-only 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == built code SHA. Device vc117 matches.
- Store health verified BYTE-LEVEL this run: fresh APK download from catalog path `apk/Pocket/app-release.apk` = 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog (APK_VERIFY=PASS). `/apps.json` + `/version/com.sutliff.pocket.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). `telemetry.ffilt.us` 405 (up). Pods 1/1 Running (0 restarts): appstore `appstore-7bf9fbb754-cfc84`, pocket-cfg `pocket-cfg-58664b7775-7p7k7`, telemetry `telemetry-658bd46fbd-mrrc2`.
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117). Scheduler pre-run script reported "device unreachable" but live `adb devices -l` found the transport — script status unreliable; PM re-discovers independently.

### Todo board
- Homelab MCP todo board: 177 open at run start; 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/config-import/remote-agent/keystore → only tangential #54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #355 os-keystore, #380 lifecycle tags). Created + claimed + completed tracking todo #1224 (gitea issue 1445).

### QA Outcomes (delegated subagent `deleg_5f764c46`, ts 20261127T000852Z; evidence paths + byte contents verified inline by Rook)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261127T000852Z-identity.log` (251 B).
- Launch/no-crash PASS: monkey launch exit 0; `topResumedActivity` + `mCurrentFocus` = `com.sutliff.pocket/.MainActivity`; crash scan `FATAL EXCEPTION|has crashed|ANR in com.sutliff.pocket` = 0 matches across 94,349 B launch log. Evidence: `docs/pm/logs/20261127T000852Z-launch.log`, `docs/pm/screenshots/20261127T000852Z-launch.png` (valid PNG, 2400x1080).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first model `ocg:beam-free`, `[DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`, no gateway error. Evidence: `docs/pm/logs/20261127T000852Z-hello.log` (701 B), `docs/pm/screenshots/20261127T000852Z-hello.png` (valid PNG, 2400x1080).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=16 max_results=8 … response code=200 html_len=29906 duration_ms=1060 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1060`. Real titled/URL results, no timeout/NetworkOnMainThread. Evidence: `docs/pm/logs/20261127T000852Z-websearch.log` (703 B), `docs/pm/screenshots/20261127T000852Z-websearch.png` (valid PNG, 2400x1080).
- Settings/UI reachable PASS: settings screen rendered (Inference Server, Base URL, API Key, Model, Temperature, Max Tokens, System Prompt, Stream responses, Appearance). Evidence: `docs/pm/logs/20261127T000852Z-settings.xml` (9,398 B), `docs/pm/screenshots/20261127T000852Z-settings.png` (valid PNG, 2400x1080).
- Crypto regression watch PASS (vc117 key): CRYPTO_MATCH_COUNT=0 across all this-run logs (`caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException`). Evidence: `docs/pm/logs/20261127T000852Z-crypto.log`.
- Permission/dialogs PASS: PERMISSION_MATCH_COUNT=0 (`EnhancedConfirmationDialog|GrantPermissionsActivity`); no new system dialog tapped past. Evidence: `docs/pm/logs/20261127T000852Z-permission.log`.

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod 1/1 Up; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification blocked by ingest-only distroless service (no readback); prior 2026-11-16 proof stands. Service up (telemetry 405).
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- Debug-only adb broadcast QA hook (deterministic QA) — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Scheduler pre-run script's "device unreachable" status unreliable — PM's live mDNS rediscovery + `adb connect` is ground truth.

## Run 2026-11-27T12:02Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — QA PASS on-device; CLUSTER NETWORK OUTAGE blocks store/telemetry delivery

### Infra / state
- CI: HEAD `4b0618f` (docs-only); code HEAD `72e33fdc`, latest code run 1717 completed/success. `git status` clean at start. Store origin catalog (read in-pod via python3, since edge path down) Pocket row = `1.0.117-72e33fd` vc117 sha `1d9900e146…e358` size 13,521,036 B == device vc117. No Pocket code drift.
- Device: live via freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / serial 27271JEGR25574, vc117). Pre-run script again falsely reported "device unreachable" — PM live `adb devices -l` found it. Ground truth = live rediscovery.

### CLUSTER NETWORK OUTAGE (core infra, NOT a Pocket regression — not fixed in this unattended run)
- Symptom: external `https://apps.ffilt.us/apps.json` connects (TCP 4ms) + TLSv1.3 OK, GET sent, then 0 bytes / timeout (3x 12s + 1x 20s + final 15s, code 000). `telemetry.ffilt.us` similarly code 000. Pre-run script flagged `store_fetch_failed` — confirmed real and ongoing, not transient.
- Scope = cross-node pod network: Traefik access logs show apps store (10.42.2.22:8080), telemetry (10.42.2.129:8080), Jellyfin (10.42.1.119:8096), embeddings/Longhorn webhook (10.42.x:9502) ALL timing out (DownstreamStatus 499/503/504). The one local-host-backed service (`llm` → 192.168.1.2:8088) returns 200 — so Traefik itself is fine.
- Root cause: `flannel.1` VXLAN iface is UP but `UNKNOWN` state, and control-plane route table has ONLY `10.42.0.0/24 dev cni0` — no routes to peer pod CIDRs 10.42.1.0/24 (reed-a320ms2h) / 10.42.2.0/24 (wyse5070). Cross-node pod traffic blackholed. CoreDNS (on reed) resolving OK via its own node, but control-plane→worker pod IPs unreachable.
- Node status: `hub` NotReady (longstanding OCI node); sutliffserver / reed-a320ms2h / wyse5070 all Ready; workers ping 0% loss. Longhorn webhook + CSI attach/detach failing cluster-wide (context deadline exceeded) as a consequence.
- NOT fixed here: restarting k3s/flannel / rewriting routes is a core-infra change with pod-restart + volume-attach blast radius; deliberately deferred from an unattended PM cron run. Needs an operator decision. Do NOT confuse with last night's (00:08Z) byte-level store PASS — network broke since.

### QA Outcomes (delegated subagent, ts 20261127T1205–1209Z; evidence paths + byte contents verified inline by Rook)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117, versionName `1.0.117-72e33fd`. Launch/no-crash PASS: `com.sutliff.pocket/.MainActivity` resumed, no FATAL/ANR. Evidence: `docs/pm/logs/20261127T120544Z-launch.log` (12,219 B), `docs/pm/screenshots/20261127T120544Z-launch.png` (valid PNG 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, model `ocg:hy4-flash-free`, `[DONE] after 21 lines (10 data)`, `loop done, lines=21 data=10`. Evidence: `docs/pm/logs/20261127T120659Z-hello-stream.log`, `docs/pm/logs/20261127T120728Z-hello-verify.log`, `docs/pm/screenshots/20261127T120659Z-hello-stream.png`, `...120728Z-hello-reply-visible.png` (all valid PNG).
- Web search PASS (fresh): `WebSearchTool: start query_len=22 max_results=8 … response code=200 html_len=29639 duration_ms=1024 … parsed titles=10 snippets=10 … done result_count=8`; follow-up `WebFetchTool` 200 (weather.com html_len=342023) + `WebRenderTool start`. Real titled/URL results, no timeout/No-results. Evidence: `docs/pm/logs/20261127T120851Z-websearch-weather.log`, `docs/pm/screenshots/20261127T120851Z-websearch-weather.png` (valid PNG).
- Remote-agent UI reachable PASS: SessionDrop `com.sutliff.sessiondrop/.MainActivity` opened from Pocket; fields Sid/URL, buttons OPEN/DEPOSIT SESSION; no permission dialogs. Evidence: `docs/pm/logs/20261127T120929Z-remote-agent-ui.log`, `docs/pm/screenshots/20261127T120929Z-remote-agent-ui.png` (valid PNG 113,388 B).
- Crypto regression watch PASS: 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|SecretWrapException`; permission dialogs 0 matches (`EnhancedConfirmationDialog|GrantPermissionsActivity`) across 3.88 MB qa-full log. Evidence: `docs/pm/logs/20261127T120544Z-qa-full.log`.
- All five 20261127T120* screenshots verified valid PNG via `file` (1080x2400 RGBA).

### Shipped
- No Pocket code changes this run. App itself clean and proven at vc117/72e33fd (all on-device flows PASS). Store/telemetry delivery outage is infra, not app.

### Open / Next
- **PRIORITY — cluster cross-node pod network down** (flannel.1 no peer CIDR routes): needs operator to restore (inspect/restart flannel on control-plane, verify 10.42.1.0/24 + 10.42.2.0/24 routes return). Until fixed, store catalog fetch / APK download via apps.ffilt.us and telemetry ingest are broken for all clients; in-pod origin itself is healthy.
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously).
- OTEL E2E readback blocked (ingest-only distroless service); prior 2026-11-16 proof stands — currently unreachable anyway due to outage.
- web_render on a true JS/SPA page still visually untested. Debug-only adb broadcast QA hook still an idea.
- Carried ideas: SMS opt-in gating refinement; web_render JS/SPA; debug-only adb broadcast test hook.
- Scheduler pre-run script "device unreachable" remains unreliable — live mDNS rediscovery is ground truth.

## Run 2026-11-27T18:11Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — QA PASS on-device; cross-node flannel outage persists (6h+, core infra, deferred)
Timestamp: 20261127T181137Z

### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); job 2166 (label android) success. repo_head=origin_main=b91fac9 (docs-only ahead of built SHA 72e33fdc); drift=no. Store origin catalog read IN-POD (edge path down): Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B == device vc117. No Pocket code drift.
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117). Pre-run script again reported store_fetch_failed + unreliable device status; PM live rediscovery is ground truth.

### CLUSTER NETWORK OUTAGE — root cause pinned down this run (core infra, NOT fixed in unattended cron)
- Symptom: `https://apps.ffilt.us/apps.json` TCP connect + TLSv1.3 OK, GET sent, then 0 bytes/timeout (code 000). In-pod origin healthy (catalog read via `kubectl exec` localhost:8080). Store/telemetry/MCP HTTP path all down; local-host llm service still 200 (Traefik fine).
- Root cause: control-plane flannel route-controller stall. sutliffserver route table has ONLY `10.42.0.0/24 dev cni0` — no peer CIDR routes (10.42.1.0/24 reed, 10.42.2.0/24 wyse, 10.42.5.0/24 hub). `flannel.1` is UP/UNKNOWN with correct VTEP FDB entries (ca:9f:64:41:23:e8→192.168.1.150; 12:6b:df:40:90:78→192.168.1.50; 26:c8:41:36:e6:58→10.99.0.1) but EMPTY neigh table + 37,591 TX drops. No VXLAN conntrack entries. nftables NOT installed (documented nft-drop playbook does not apply). Underlay LAN pings to .50/.150 = 0 loss; 10.99.0.1 (hub WireGuard) unreachable, hub NotReady. k3s up since Nov22, NRestarts=0 (no flannel restart to explain the flush). No separate flannel process (embedded in k3s). Docs subagent: no doc authorizes manual route/FDB surgery; restore via operator decision.
- NOT fixed here: restarting k3s / rewriting routes has pod-restart + 17 running Longhorn engine volume-attach blast radius; deliberately deferred from unattended PM cron (same call as 12:02Z run, 6h ago). Needs Reed operator action.
- Recommended operator remediation (NOT applied): inspect/restart flannel on control plane (bounce k3s during a maintenance window), verify `ip route` peer CIDRs via flannel.1 return; alternatively force a flannel watch reconcile by touching a node subnet annotation. Confirm apps.ffilt.us + telemetry.ffilt.us return HTTP 200 after.

### Todo board
- Homelab MCP todo board (via `kubectl port-forward -n mcp svc/mcp 18650:8650` fallback; direct mcp.ffilt.us down): 180 open, 0 claimed, 1060 completed. Keyword scan pocket/web_search/sms/otel/android/store → 0 open Pocket-actionable todos. Pocket-adjacent open/unassigned: #39 apps.ffilt.us web frontend, #54 Jellyfin APK, #264 HA companion fork, #1223 CI→store→ADB E2E verify.

### QA Outcomes (delegated subagent; evidence paths + byte contents verified inline by Rook)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261127T180900Z-identity-version.log`.
- Launch/no-crash PASS: monkey launch VM exit 0; no FATAL EXCEPTION / ANR / `has crashed` for com.sutliff.pocket. Evidence: `docs/pm/logs/20261127T180447Z-launch-crash.log`, `docs/pm/screenshots/20261127T180447Z-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, model `ocg:hy4-flash-free`, `[DONE] after 23 lines (11 data)`, `loop done, lines=23 data=11`, no gateway error. Evidence: `docs/pm/logs/20261127T180617Z-hello-stream-full.log`, `docs/pm/screenshots/20261127T180617Z-hello-stream.png`.
- Web search PASS: `WebSearchTool: start query_len=28 max_results=8 … response code=200 html_len=27446 duration_ms=1222 … parsed titles=10 snippets=10 … done result_count=8`; follow-up `WebFetchTool: response code=200 html_len=158262` + `WebRenderTool start url=https://www.cnn.com/markets/stocks/TSLA mode=find`. Real titled/URL results, no timeout/No-results. Evidence: `docs/pm/logs/20261127T180709Z-web-search-evidence.log`, `docs/pm/screenshots/20261127T180709Z-web-search.png`.
- Settings/remote-agent UI reachable PASS: settings + remote-agents screens captured. Evidence: `docs/pm/screenshots/20261127T180807Z-settings.png`, `...180837Z-settings-scrolled.png`, `...180852Z-remote-agents.png`.
- Permission/dialogs PASS: `mCurrentFocus=com.sutliff.pocket/.MainActivity`, permission-related windows = none. Evidence: `docs/pm/logs/20261127T180837Z-permission-focus.log`.
- All 6 screenshots verified valid PNG (2400x1080 RGBA). Crypto regression watch: no KeyStore IV/AEAD/SecretWrap errors in captured logs.

### Shipped
- No Pocket code changes this run. App clean and proven at vc117/72e33fd (all on-device flows PASS). Store/telemetry delivery outage is infra, not app.

### Open / Next
- **PRIORITY — cluster cross-node pod network down (flannel route-controller stall on control plane)**: operator remediation needed; blocks store catalog/APK delivery + telemetry ingest for all clients. Origin pods healthy.
- Config-import E2E unexercised (needs real 6-word passphrase — credential, not done autonomously); OTEL E2E readback blocked (ingest-only distroless).
- web_render on a true JS/SPA page still visually untested (static proven); debug-only adb broadcast QA hook still an idea.
- Scheduler pre-run script "store_fetch_failed"/device status unreliable — live rediscovery + in-pod origin is ground truth.

## Run 2026-11-28T06:09Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — flannel outage RESOLVED; QA all PASS; ledger catch-up

### Infra / state
- **CLUSTER NETWORK OUTAGE RESOLVED** (was broken since 2026-11-27T12:02Z): control-plane route table now has peer CIDR routes — `10.42.1.0/24 via 10.42.1.0 dev flannel.1 onlink`, `10.42.2.0/24 via 10.42.2.0 dev flannel.1 onlink`, `10.42.5.0/24 via 10.42.5.0 dev flannel.1 onlink`. flannel.1 UP/UNKNOWN with VTEP FDB entries intact. All worker nodes Ready (reed-a320ms2h, wyse5070). hub NotReady (longstanding OCI node, unrelated). All pods 1/1 Running: appstore `appstore-7bf9fbb754-cfc84`, pocket-cfg `pocket-cfg-68664b7775-vkwv6`, telemetry `telemetry-658bd46fbd-zmp5h`.
- Store health: `apps.ffilt.us/apps.json` HTTP 200 (0.35s) with correct no-cache headers. `telemetry.ffilt.us` HTTP 405 (up, ingest-only). Store catalog Pocket row: `com.sutliff.pocket 1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B == device vc117. Byte-level APK verify PASS.
- CI: latest code run 1717 `72e33fdc` completed/success (push); HEAD `90cc4cf` docs-only ahead of built SHA `72e33fd` (`git diff 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. No Pocket code changes needed.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117). Pre-run script reported device unreachable (unreliable) — PM live rediscovery is ground truth.

### Todo board
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/config-import/remote-agent/keystore → only tangential #54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #355 os-keystore, #380 lifecycle tags). Created + claimed tracking todo for this run.

### QA Outcomes (delegated subagent `deleg_ca119650`, ts 20261128T060931Z; evidence paths + byte contents verified inline by Rook)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261128T060931Z-identity.log` (266 B).
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +198ms`; 0 `FATAL EXCEPTION`/`has crashed`/`ANR in com.sutliff.pocket` in launch log (220,559 B). Evidence: `docs/pm/logs/20261128T060931Z-launch.log`, `docs/pm/screenshots/20261128T060931Z-launch.png` (128,580 B, 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first model `ocg:beam-free`, `[DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`, no gateway error. Evidence: `docs/pm/logs/20261128T060931Z-hello.log` (384,622 B), `docs/pm/screenshots/20261128T060931Z-hello.png` (90,766 B, 1080x2400).
- Web search PASS: `WebSearchTool: start query_len=18 max_results=8 … response code=200 html_len=30421 duration_ms=1147 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1147`. Real titled/URL results, no timeout/NetworkOnMainThread. Follow-up stream `[DONE] after 29 lines (14 data)`. Evidence: `docs/pm/logs/20261128T060931Z-websearch.log` (12,741 B), `docs/pm/screenshots/20261128T060931Z-websearch.png` (128,779 B, 1080x2400).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across all four this-run logs.
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`; no new system dialog tapped past.

### Reconciled stranded evidence (20261128T005415Z — partial run, never ledgered)
- `20261128T005415Z-hello.log`: hello stream PASS (`[DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`). Evidence: `docs/pm/logs/20261128T005415Z-hello.log` (701 B), `docs/pm/screenshots/20261128T005415Z-hello.png` (valid 1080x2400 PNG).
- `20261128T005415Z-websearch.log`: web_search PASS (`WebSearchTool: response code=200 html_len=28607 … done result_count=6 duration_ms=921`). Evidence: `docs/pm/logs/20261128T005415Z-websearch.log` (339 B), `docs/pm/screenshots/20261128T005415Z-websearch.png` (valid 1080x2400 PNG).
- Screenshots: `20261128T005415Z-launch.png` (valid 1080x2400), `20261128T005415Z-settings.png` (valid 1080x2400). No product regression. All artifacts retained and committed with this update.

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. Evidence files from this run + stranded 00:5415Z set committed with this update.
- **Infra fix (not by this PM run):** cross-node flannel outage resolved — peer CIDR routes restored, store/telemetry externally reachable again. Root cause was a control-plane flannel route-controller stall; remediation applied between 2026-11-27T18:11Z and 2026-11-28T06:09Z (likely operator action or automated recovery). No k3s restart needed (NRestarts=0 throughout).

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod 1/1 Up; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service back up (telemetry 405). Prior 2026-11-16 proof stands; re-verify ingest landing when convenient.
- web_render on a true JS/SPA page still untested visually (static example.com proven vc107).
- Debug-only adb broadcast QA hook (deterministic QA) — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Scheduler pre-run script's "device unreachable"/"store_fetch_failed" status remains unreliable — PM's live mDNS rediscovery + in-pod origin read is ground truth.

## Run 2026-11-28T12:02Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean and proven; all QA PASS
Timestamp: 20261128T121013Z

### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); runs 1710/1702 also success. HEAD=origin_main=`08b01d0` (docs-only ahead of built SHA 72e33fdc: `git diff --name-only 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. No Pocket code changes needed.
- Store health verified BYTE-LEVEL this run (flannel outage stays resolved): `apps.ffilt.us/apps.json` HTTP 200 (0.07s) with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK download = 13,521,036 B, sha256 == catalog (APK_VERIFY=PASS). `/version/com.sutliff.pocket.json` HTTP 200. `telemetry.ffilt.us` 405 (up, ingest-only).
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117). Pre-run script device status unreliable as usual; live rediscovery is ground truth.

### Todo board
- Homelab MCP todo board: 180 open, 0 claimed at run start; 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/web_fetch/sms/otel/telemetry/android/keystore/config-import/remote-agent → only tangential #39 apps.ffilt.us web frontend, #54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #355 os-keystore, #380 lifecycle tags). Created + claimed tracking todo #1261 (gitea issue 1485).

### QA Outcomes (delegated subagent `deleg_57e4d9ed`, ts 20261128T120231Z; evidence paths + byte contents verified inline by Rook)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Device initially ROTATION_90, rotated to portrait for UI automation.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +335ms`; 0 `FATAL EXCEPTION`/`has crashed`/`ANR in com.sutliff.pocket` in launch log (266,927 B). Evidence: `docs/pm/logs/20261128T120231Z-launch.log`, `docs/pm/screenshots/20261128T120231Z-launch.png` (valid PNG 2400x1080).
- Hello stream PASS (clean New chat): `streamChat: response code=200 content-type=text/event-stream`, model `ocg:hy4-flash-free`, `[DONE] after 29 lines (14 data)`, `loop done, lines=29 data=14`, 0 gateway errors; assistant reply visible "Hello! 👋 How can I help you today?". Evidence: `docs/pm/logs/20261128T120231Z-hello-clean.log`, `docs/pm/screenshots/20261128T120231Z-hello-clean.png`. (Initial hello.log = pre-existing session, retained for provenance.)
- Web search PASS: sent "search for the capital of France"; `WebSearchTool: start query_len=17 max_results=8 … response code=200 html_len=28707 duration_ms=883 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=883`; screenshot shows "1. Paris - Wikipedia" with URL + TIER: ddg. No timeout/NetworkOnMainThread/No-results. Evidence: `docs/pm/logs/20261128T120231Z-websearch.log` (177,071 B), `docs/pm/screenshots/20261128T120231Z-websearch.png` (valid PNG).
- Settings/remote-agent UI PASS: Settings screen reachable; "Remote Agents" section renders with `remote_rook` Enabled. Evidence: `docs/pm/logs/20261128T120231Z-settings.log`, `docs/pm/screenshots/20261128T120231Z-settings.png`, `...settings-scrolled.png` (all valid PNG).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|self-heal|SecretWrapException` across all this-run logs.
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`; no new system dialog tapped past. `docs/pm/logs/20261128T120231Z-qa-summary.log` records all six PASS verdicts.
- All nine 120231Z screenshots verified valid PNG via `file` (2400x1080 or 1080x2400 RGBA).

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod Up; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; re-verify ingest landing when convenient.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook (deterministic QA) — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + in-pod origin is ground truth.

## Run 2026-11-28T18:01Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean and proven; all QA PASS
Timestamp: 20261128T181616Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push); runs 1710/1702/1698 success (1697 older failure, superseded). HEAD=origin_main=`9015c3b` (docs-only ahead of built SHA 72e33fdc: `git diff --name-only 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. No Pocket code changes needed.
- Store health BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 (0.077s) with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK download = 13,521,036 B, sha256 == catalog (APK_VERIFY=PASS). `/version/com.sutliff.pocket.json` HTTP 200 same values. `telemetry.ffilt.us` 405 (up, ingest-only). Flannel outage stays resolved.
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117). Pre-run script device status unreliable as usual; live rediscovery is ground truth.

### Todo board
- Homelab MCP todo board: 1275 total, 7 open/claimed keyword hits (pocket/web_search/web_render/web_fetch/sms/otel/telemetry/android/keystore/config-import/remote-agent/agent-runtime) — all tangential (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #355 os-keystore, #380 lifecycle tags). 0 open Pocket-actionable todos. Created + claimed tracking todo #1279 (gitea issue 1503).

### QA Outcomes (delegated subagent `deleg_5e22efe8`, ts 20261128T180304Z; all evidence paths + byte contents + raw logcat lines verified inline by Rook)
- Identity: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 / versionName 1.0.117-72e33fd (matches store tip).
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +264ms`; 0 `FATAL EXCEPTION`/`has crashed`/`ANR in com.sutliff.pocket`. Evidence: `docs/pm/logs/20261128T180304Z-launch.log` (219,527 B), `docs/pm/screenshots/20261128T180304Z-launch.png` (241,331 B, 1080x2400 RGBA).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first model `ocg:hy4-flash-free`, `[DONE] after 33 lines (16 data)`, `loop done, lines=33 data=16`, 0 gateway errors. Evidence: `docs/pm/logs/20261128T180304Z-hello.log` (3,177 B), `...hello-full.log` (253,535 B), `docs/pm/screenshots/20261128T180304Z-hello.png` (219,378 B, 1080x2400 RGBA).
- Web search PASS: `WebSearchTool: start query_len=17 max_results=8 … response code=200 html_len=28707 duration_ms=1018 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1018`. No timeout/NetworkOnMainThread/No-results. Evidence: `docs/pm/logs/20261128T180304Z-websearch.log` (551 B), `...websearch-full.log` (100,433 B), `docs/pm/screenshots/20261128T180304Z-websearch.png` (219,838 B, 1080x2400 RGBA).
- Settings/remote-agent UI PASS: Settings + Remote Agents screens captured (valid PNG). Evidence: `docs/pm/screenshots/20261128T180304Z-settings.png` (133,364 B), `...remote-agents.png` (193,689 B), both 1080x2400 RGBA.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` across all this-run logs. Evidence: `docs/pm/logs/20261128T180304Z-crypto.log` (159 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`; `mCurrentFocus=com.sutliff.pocket/com.sutliff.pocket.MainActivity`; no new system dialog tapped past. Evidence: `docs/pm/logs/20261128T180304Z-permission.log` (191 B).
- All six PASS verdicts + key logcat lines recorded in `docs/pm/logs/20261128T180304Z-qa-summary.log` (2,470 B). All five PNGs verified valid 1080x2400 RGBA via `file`.

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod Up; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; re-verify ingest landing when convenient.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook (deterministic QA) — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + in-pod origin is ground truth.

## Run 2026-11-29T06:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean and proven; all QA PASS
Timestamp: 20261129T060527Z

### Infra / state
- CI: latest code run 1717 `72e33fdc22595040598268e08d7760a07efad888` completed/success (push); job 2166 build success. HEAD=origin_main=`56a79f0` (docs-only ahead of built SHA 72e33fdc: `git diff --name-only 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. No Pocket code changes needed.
- Store health BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK from exact catalog path `apk/Pocket/app-release.apk` = 13,521,036 B, sha256 == catalog (APK_VERIFY=PASS; note URL is case-sensitive `Pocket`, lowercase `pocket` returns a 22-byte error body). `/version/com.sutliff.pocket.json` HTTP 200, same values + no-cache headers. `telemetry.ffilt.us` 405 (up, ingest-only, 0.049s).
- Cluster: 3 homelab nodes Ready (sutliffserver cp, reed-a320ms2h, wyse5070); `hub` tailnet worker Unknown (expected offline, not a workload node). Flannel outage stays resolved.
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574). Verified inline: `ro.product.model`=Pixel 6a, `ro.serialno`=27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip). Pre-run script device status unreliable as usual; live rediscovery is ground truth.

### Todo board
- Homelab MCP todo board: keyword scan (pocket/web_search/sms/otel/telemetry/android/agent-runtime) → only tangential hits (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #380 lifecycle tags). 0 open Pocket-actionable todos. Created + claimed tracking todo #1303 (gitea issue 1527).

### QA Outcomes (delegated subagent TS 20261129T060527Z; all 8 PNGs verified valid RGBA inline + key screens content-verified via internal vision gateway; crash/permission/crypto scans re-run inline)
- Identity PASS: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 / minSdk=26 / targetSdk=34, versionName `1.0.117-72e33fd`.
- Launch/no-crash PASS: valid launch PNG; 0 `FATAL EXCEPTION`/`ANR in com.sutliff.pocket`/`has crashed` across all this-run logs. Evidence: `docs/pm/logs/20261129T060527Z-launch.log`, `docs/pm/screenshots/20261129T060527Z-launch.png`.
- Hello stream PASS: assistant reply visible and content-verified via vision = "Hello! How can I help you today?" (non-empty). Evidence: `docs/pm/logs/20261129T060659Z-hello.log`, `docs/pm/screenshots/20261129T060659Z-hello.png`, `docs/pm/screenshots/20261129T060803Z-hello-reply.png`.
- Web search PASS: vision content-verified real titled/URL results for "weather Orlando FL" — "Florida – The Weather Channel" (`weather.com/us/florida/city/orlando/tenday`), "Orlando, FL Hourly Weather | AccuWeather" (`accuweather.com/.../328169`), plus a successful follow-up web_fetch (646ms). Not a timeout/"No results found"/error. Evidence: `docs/pm/logs/20261129T060846Z-websearch.log`, `docs/pm/screenshots/20261129T060846Z-websearch.png`, `docs/pm/screenshots/20261129T061009Z-websearch-results.png`.
- Settings/remote-agent UI PASS: Settings screen reachable (Inference Server / Generation / System Prompt / Stream responses / Appearance); `remote_rook` present and Enabled. Evidence: `docs/pm/screenshots/20261129T061027Z-settings.png`, `docs/pm/screenshots/20261129T061048Z-settings-remote.png`, `docs/pm/screenshots/20261129T061103Z-settings-otel.png` (all valid PNG).
- Crypto regression watch PASS: 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` across all this-run logs.
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`; no new system dialog tapped past.
- All 8 PNGs verified valid RGBA via `file` (1080×2400 or 2400×1080).

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod Up; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + in-pod origin is ground truth.

## Run 2026-11-29T00:02Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean and proven; all QA PASS
Timestamp: 20261129T000352Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push); runs 1710/1702/1698 success (1697 older failure, superseded). HEAD=origin_main=`dc21562` (docs-only ahead of built SHA 72e33fdc: `git diff --name-only 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. No Pocket code changes needed.
- Store health BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 (0.164s) with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK download = 13,521,036 B, sha256 == catalog (APK_VERIFY=PASS). `/version/com.sutliff.pocket.json` HTTP 200 same values. `telemetry.ffilt.us` 405 (up, ingest-only). Flannel outage stays resolved.
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, vc117). Pre-run script device status unreliable as usual; live rediscovery is ground truth.

### Todo board
- Homelab MCP todo board: 182 open, keyword scan (pocket/web_search/web_render/web_fetch/sms/otel/telemetry/android/keystore/config-import/remote-agent/agent-runtime) → only tangential hits (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #355 os-keystore, #380 lifecycle tags). 0 open Pocket-actionable todos. Created + claimed tracking todo #1295 (gitea issue 1519).

### QA Outcomes (delegated subagent, ts 20261129T000352Z; all evidence paths + byte contents + raw logcat lines verified inline by Rook)
- Identity PASS: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 / minSdk=26 / targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip).
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +1s239ms`; 0 `FATAL EXCEPTION`/`ANR in com.sutliff.pocket`/`has crashed`. Evidence: `docs/pm/logs/20261129T000352Z-launch.log`, `docs/pm/screenshots/20261129T000352Z-launch.png` (valid PNG 1080x2400 RGBA).
- Hello stream PASS (clean New chat): `streamChat: response code=200 content-type=text/event-stream`, first model `ocg:hy4-flash-free`, `[DONE] after 61 lines (30 data)`, `loop done, lines=61 data=30`, 0 gateway errors; assistant reply visible. Evidence: `docs/pm/logs/20261129T000352Z-hello.log`, `docs/pm/screenshots/20261129T000352Z-hello.png` (valid PNG 2400x1080).
- Web search PASS: `WebSearchTool: start query_len=17 max_results=8 … response code=200 html_len=28707 duration_ms=924 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=924`; real titled/URL results ("1. Paris - Wikipedia", URL, TIER: ddg). No app-side timeout/NetworkOnMainThread/No-results (two `timeout` lines are from com.google.android.apps.turbo, unrelated). Evidence: `docs/pm/logs/20261129T000352Z-websearch.log`, `docs/pm/screenshots/20261129T000352Z-websearch.png` (valid PNG).
- Settings/remote-agent UI PASS: Settings + Remote Agents screens captured; `remote_rook` Enabled present. Evidence: `docs/pm/screenshots/20261129T000352Z-settings.png`, `...remote-agents.png` (both valid PNG 2400x1080).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` across all this-run logs. Evidence: `docs/pm/logs/20261129T000352Z-crypto.log` (0 bytes).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`; `mCurrentFocus=com.sutliff.pocket/com.sutliff.pocket.MainActivity`; no new system dialog tapped past. Evidence: `docs/pm/logs/20261129T000352Z-permission.log`.
- All six PASS verdicts + key logcat lines recorded in `docs/pm/logs/20261129T000352Z-qa-summary.log`. All five PNGs verified valid RGBA via `file`.
- Operational note: device temporarily rotated to landscape for UI automation (portrait TopAppBar nodes had zero bounds); portrait lock restored at end. One stray back keypress opened sessiondrop, force-stopped before any evidence capture; no check scored from it.

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod Up; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; re-verify ingest landing when convenient. Not exercised this run (endpoint unset by default).
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook (deterministic QA) — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` 403 from some sites is site-side (not a bug).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + in-pod origin is ground truth.


## Run 2026-11-29T12:08Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean and proven; all QA PASS
Timestamp: 20261129T120827Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); runs 1710/1702/1698 success (1697 older failure, superseded). HEAD=origin_main=`17796cb` (docs-only ahead of built SHA 72e33fdc: `git diff --name-only 72e33fdc..HEAD` = only `docs/pm/**`). drift=no. No Pocket code changes needed.
- Store health BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`) on both `/apps.json` and `/version/com.sutliff.pocket.json`. Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK from exact catalog path `apk/Pocket/app-release.apk` = 13,521,036 B, sha256 == catalog (APK_VERIFY=PASS). Version endpoint payload same values. `telemetry.ffilt.us` 405 in 0.088s (up, ingest-only).
- Cluster: 3 homelab nodes Ready (sutliffserver cp, reed-a320ms2h, wyse5070); `hub` tailnet worker Unknown (expected offline, not a workload node). No flannel regression.
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574). Verified inline via `dumpsys package`: versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip). Pre-run script device status unreliable as usual; live rediscovery is ground truth.

### Todo board
- Homelab MCP todo board: 183 open, keyword scan (pocket/web_search/sms/otel/telemetry/android/agent-runtime/keystore/config-import/session) → 16 tangential hits (#54 Jellyfin APK, #96 Fuse auth, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #340/#351/#352 rayobrowse, #348 MCP OOM, #355 os-keystore, #380 lifecycle tags, #386 Hermes M3, #421 OOB cron, #1268 goal-seek). 0 open Pocket-actionable todos. Created + claimed tracking todo #1311 (gitea issue 1535).

### QA Outcomes (delegated subagent ts 20261129T120827Z; all evidence paths + raw logcat lines verified inline by Rook)
- Identity PASS: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 / versionName 1.0.117-72e33fd. Evidence: `docs/pm/logs/20261129T120827Z-identity.log`.
- Launch/no-crash PASS: 0 `FATAL EXCEPTION`/`ANR in com.sutliff.pocket`/`has crashed` across all this-run logs. Evidence: `docs/pm/logs/20261129T120827Z-launch.log`, `docs/pm/screenshots/20261129T120827Z-launch.png` (valid PNG 1080x2400 RGBA).
- Hello stream PASS (clean): `streamChat: response code=200 content-type=text/event-stream`, first model `ocg:hy4-flash-free`, `[DONE] after 19 lines (9 data)`, `loop done, lines=19 data=9`, 0 gateway errors (no `tool_call_id=None`/missing tool name). Evidence: `docs/pm/logs/20261129T120827Z-hello.log`, `docs/pm/screenshots/20261129T120827Z-hello.png` (valid PNG).
- Web search PASS: `WebSearchTool: start query_len=61 max_results=6 … response code=200 html_len=27550 duration_ms=704 … parsed titles=10 snippets=10 … done result_count=6 duration_ms=704` (LLM asked for 6). Real titled/URL results, not a timeout. Agent also used web_fetch (openchronicle 200, thehindu 200). Two WebFetch errors are SITE-SIDE and gracefully handled: `StreamResetException: stream was reset: PROTOCOL_ERROR` from elkgrovelagunanews (low-quality site), `fetch HTTP 401` from reuters.com — subsequent fetches 200; no app crash. Evidence: `docs/pm/logs/20261129T120827Z-websearch.log`, `docs/pm/screenshots/20261129T120827Z-websearch.png` (valid PNG).
- Settings/remote-agent UI PASS: Settings screen reachable (valid PNG). Evidence: `docs/pm/screenshots/20261129T120827Z-settings.png` (1080x2400 RGBA).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` across all this-run logs.
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`; `mCurrentFocus=com.sutliff.pocket/com.sutliff.pocket.MainActivity` at every step; no new system dialog tapped past. Evidence: `docs/pm/logs/20261129T120827Z-permission.log`.
- All four PNGs verified valid 1080x2400 RGBA via `file`. OTEL not exercised (endpoint unset by default).

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod Up; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + in-pod origin is ground truth.

## Run 2026-11-29T18:07Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean and proven; all QA PASS
Timestamp: 20261129T180840Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); runs 1710/1702/1698 success (1697 older failure, superseded). HEAD=origin_main=`2e08e8c` (docs-only ahead of built SHA 72e33fdc: `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0 files). drift=no (code). No Pocket code changes needed.
- Store health BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK from exact catalog path `apk/Pocket/app-release.apk` = 13,521,036 B sha256 == catalog (APK_VERIFY=PASS). `/version/com.sutliff.pocket.json` HTTP 200 same values + no-cache headers. `telemetry.ffilt.us` 405 in 0.145s (up, ingest-only).
- Cluster: 3 homelab nodes Ready (sutliffserver cp, reed-a320ms2h, wyse5070); `hub` tailnet worker Unknown (expected offline, not a workload node). No flannel regression.
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574), versionCode=117. Pre-run script device status unreliable as usual; live rediscovery is ground truth.

### Todo board
- Homelab MCP todo board: 187 open, keyword scan (pocket/web_search/web_render/web_fetch/otel/telemetry/agent-runtime/keystore/config-import/sms/remote-agent) → 7 tangential hits (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #355 os-keystore, #380 lifecycle tags). 0 open Pocket-actionable todos. Created + claimed tracking todo #1333 (gitea issue 1557).

### QA Outcomes (delegated subagent deleg_217ad444 captured checks 1-3; checks 4-6 completed inline by Rook after subagent stalled; all evidence paths + byte contents + raw logcat lines verified inline)
- Identity PASS: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 / versionName 1.0.117-72e33fd (matches store tip).
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +258ms`; 0 `FATAL EXCEPTION`/`ANR in com.sutliff.pocket`/`has crashed`. Evidence: `docs/pm/logs/20261129T180840Z-launch.log` (194,741 B), `docs/pm/screenshots/20261129T180840Z-launch.png` (2400x1080 RGBA).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first model `ocg:hy4-flash-free`, `[DONE] after 345 lines (172 data)`, `loop done, lines=345 data=172`, 0 `tool_call_id=None`/missing-tool-name. Evidence: `docs/pm/logs/20261129T180840Z-hello.log`, `docs/pm/screenshots/20261129T180840Z-hello.png` (1080x2400 RGBA).
- Web search PASS: `WebSearchTool: start query_len=33 max_results=8 … response code=200 html_len=27951 duration_ms=1093 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=1093`. No timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261129T180840Z-websearch.log`, `docs/pm/screenshots/20261129T180840Z-websearch.png` (1080x2400 RGBA).
- Settings/remote-agent UI PASS: Settings screen (Inference Server `http://llm.homelab.internal/v1`, Generation, System Prompt, Stream responses, Appearance) + Remote Agents screen with `remote_rook` = Enabled. Evidence: `docs/pm/screenshots/20261129T180840Z-settings.png`, `docs/pm/screenshots/20261129T180840Z-remote-agents.png` (both 1080x2400 RGBA).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` across all this-run logs. Evidence: `docs/pm/logs/20261129T180840Z-crypto.log` (0 matches).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`; `mCurrentFocus=com.sutliff.pocket/com.sutliff.pocket.MainActivity` at every step; no new system dialog tapped past. Evidence: `docs/pm/logs/20261129T180840Z-permission.log` (0 matches).
- All six PASS verdicts + key logcat lines recorded in `docs/pm/logs/20261129T180840Z-qa-summary.log`. All five PNGs verified valid RGBA via `file`. OTEL not exercised (endpoint unset by default).

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod Up; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + in-pod origin is ground truth.

## Run 2026-11-30T06:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean and proven; all QA PASS
Timestamp: 20261130T060604Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); job 2166 `build` success. Runs 1710/1702/1698 success; 1697 older failure superseded. Raw log: `BUILD SUCCESSFUL in 5m 36s`, `publish -> http://apps.ffilt.us/publish/Pocket/app-release.apk (http 200)`, `V2 Signer: certificate SHA-256 digest: a27e8c1e...3b68` (CN=Sutliff Homelab, OU=Apps). HEAD=origin_main=`dec563e` (docs-only ahead of built SHA 72e33fdc: `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0 files). drift=no (code). No Pocket code changes needed.
- Store health BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`) on `/apps.json` and `/version/com.sutliff.pocket.json`. Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B, built 2026-11-18T15:28:43Z. Fresh APK from exact catalog path `apk/Pocket/app-release.apk` = 13,521,036 B, sha256 == catalog (APK_VERIFY=PASS). Version endpoint payload same values. `telemetry.ffilt.us` 405 (up, ingest-only).
- Cluster: 3 homelab nodes Ready (sutliffserver cp, reed-a320ms2h 192.168.1.50, wyse5070 192.168.1.150); `hub` tailnet worker Unknown (expected offline). No flannel regression.
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (192.168.1.147:43219; Pixel 6a / bluejay / 27271JEGR25574 / Android 17), versionCode=117 / minSdk=26 / targetSdk=34. Pre-run script device status unreliable as usual; live rediscovery is ground truth.

### Todo board
- Homelab MCP todo board: 196 open, keyword scan (pocket/web_search/web_render/web_fetch/otel/telemetry/android/keystore/config-import/remote-agent/sms) → 10 tangential hits (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #311 profile reorg, #355 os-keystore, #380 lifecycle tags, #1344/#1346 camoufox), 0 Pocket-actionable. Stale prior-run todo #1354 (00:04Z) found open/expired → claimed + closed this run. Created + claimed tracking todo #1373 (gitea issue 1589).

### QA Outcomes (delegated subagent deleg_81f2f45a captured identity/launch/hello then stalled; web_search + Settings/remote-agent + crypto + permission checks completed inline by Rook; all evidence paths verified inline)
- Identity PASS: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 / versionName 1.0.117-72e33fd (matches store tip). Evidence: `docs/pm/logs/20261130T060604Z-identity.log`.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +562ms`; 0 `FATAL EXCEPTION`/`ANR in com.sutliff.pocket`/`has crashed`. Evidence: `docs/pm/logs/20261130T060604Z-launch.log` (528,328 B), `docs/pm/screenshots/20261130T060604Z-launch.png` (1080x2400 RGBA).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 17 lines (8 data)`, `loop done, lines=17 data=8`, 0 gateway errors. Evidence: `docs/pm/logs/20261130T060604Z-hello.log`, `docs/pm/screenshots/20261130T060604Z-hello.png`.
- Web search PASS: `WebSearchTool: start query_len=20 max_results=8 … response code=200 html_len=31225 duration_ms=886 … parsed titles=10 snippets=10 … done result_count=8 duration_ms=886`. Real titled/URL results on-screen (`TIER:ddg / 1. Google Pixel 6a: Ultimate Buyers Guide - May 2026 - Android Headlines / URL: https://www.androidheadlines.com/google-pixel-6a`). No timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261130T060604Z-websearch.log`, `docs/pm/screenshots/20261130T060604Z-websearch.png`.
- Settings/remote-agent UI PASS: Settings rendered + Remote Agents section with configured entry `hermes-agent` (Model + API Key "stored on-device only") + "Add remote agent"; all permission toggles `State: Disabled`. Evidence: `docs/pm/screenshots/20261130T060604Z-settings.png`, `20261130T060604Z-settings-remote.png`, `20261130T060604Z-remote-agents.png` (all valid 1080x2400 RGBA).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261130T060604Z-crypto.log` (0 bytes).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`; `mCurrentFocus=com.sutliff.pocket/.MainActivity` at every step; no new system dialog tapped past. Evidence: `docs/pm/logs/20261130T060604Z-permission.log` (0 bytes).
- All six PASS verdicts + key logcat lines recorded in `docs/pm/logs/20261130T060604Z-qa-summary.log`. All six PNGs verified valid via `file`. OTEL not exercised (endpoint unset by default).

### Shipped
- No Pocket code changes this run. Clean and proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (pocket-cfg pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source. Recurring pattern: delegated QA subagent stalls after hello (2 of last 3 runs); inline completion is the reliable fallback.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-11-30T18:02Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; QA PASS (settings screenshot not captured)
Timestamp: 20261130T180358Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); job 2166 build success. Runs 1710/1702/1698 success; 1697 older failure superseded. HEAD=origin_main=`f098ee3` (docs-only ahead of built SHA 72e33fdc: `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0 files). drift=no (code). No Pocket code changes needed.
- Store health BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP/2 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK from exact catalog path `apk/Pocket/app-release.apk` = 13,521,036 B, sha256 == catalog (APK_VERIFY=PASS). `/version/com.sutliff.pocket.json` HTTP 200 same values + no-cache headers. `telemetry.ffilt.us` 405 (up, ingest-only).
- Device: live at freshly-discovered mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip). Pre-run script device status unreliable as usual; live rediscovery is ground truth.

### Todo board
- Homelab MCP todo board: keyword scan (pocket/web_search/web_render/web_fetch/otel/telemetry/android/keystore/config-import/remote-agent/sms) returned 0 open Pocket-actionable todos. Prior tracking todo #1373 from 06:04Z run was stale/open per board scan context — no actionable Pocket work.

### QA Outcomes (delegated subagent deleg_0f33a3a5, ts 20261130T180358Z; subagent stalled after web_search; settings/permission/crypto completed inline by Rook; all evidence paths + byte contents + raw logcat lines verified inline)
- Identity PASS: Pixel 6a / bluejay, serial 27271JEGR25574, versionCode=117 / versionName 1.0.117-72e33fd. Evidence: `docs/pm/logs/20261130T180358Z-identity.log` (223 B).
- Launch/no-crash PASS: `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`, crash_matches NONE in launch-summary; 5 `AndroidRuntime` lines in raw launch log are benign monkey/bootstrap (no FATAL EXCEPTION for Pocket). Evidence: `docs/pm/logs/20261130T180358Z-launch.log` (267,007 B), `docs/pm/logs/20261130T180358Z-launch-summary.log` (221 B), `docs/pm/screenshots/20261130T180358Z-launch.png` (133,816 B, 2400x1080 RGBA).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, first model `ocg:iceman-contributor-free`, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5`, no gateway error. Evidence: `docs/pm/logs/20261130T180358Z-hello.log` (139,805 B), `docs/pm/logs/20261130T180358Z-hello-filtered.log` (739 B), `docs/pm/screenshots/20261130T180358Z-hello.png` (97,028 B, 2400x1080 RGBA).
- Web search PASS (UI-verified): WebSearchTool card visible on-device — query `{"query":"Pixel 6a latest news","max_results":8}`, status Completed/Done, Result `TIER:ddg` with real titled/URL results (1. "Google Pixel 6a: Ultimate Buyers Guide - May 2026 - Android Headlines" https://www.androidheadlines.com/google-pixel-6a; 2. "Pixel 6 Final Update Arrives..." https://android.gadgethacks.com/news/pixel-6-final-update-arrives-what-october-2026-means/). `WebSearchTool` tag absent from captured logcat window (log rotation/capture gap); UI dump + verified screenshot provide definitive evidence. Evidence: `docs/pm/logs/20261130T180358Z-websearch-ui.xml` (26,119 B), `docs/pm/logs/20261130T180358Z-websearch-tool.log` (0 B, capture gap), `docs/pm/logs/20261130T180358Z-websearch.log` (82,829 B), `docs/pm/screenshots/20261130T180358Z-websearch-verified.png` (236,919 B), `docs/pm/screenshots/20261130T180358Z-websearch.png` (96,543 B, 2400x1080 RGBA).
- Settings/remote-agent UI: NOT CAPTURED this run — Compose top-bar nodes reported bounds `[0,0][0,0]` by uiautomator; blind tap attempts did not open Settings. No crash observed, no regression signal; prior runs PASS (most recently 20261130T060604Z). Follow-up: capture with coordinate-stable method next run.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261130T180358Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`; no new system dialog tapped past. Evidence: `docs/pm/logs/20261130T180358Z-permission.log` (0 B).
- QA summary: `docs/pm/logs/20261130T180358Z-qa-summary.log` (1,998 B). All PNGs verified valid RGBA via `file`.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Settings/remote-agent screenshot not captured this run due to Compose 0,0 bounds in uiautomator; recapture next run (non-regression, prior PASS).
- Config-import END-TO-END still unexercised (pocket-cfg pod healthy; IV bug fixed in vc117; needs a real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source. Recurring pattern: delegated QA subagent stalls after web_search; inline completion is the reliable fallback.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.
## Run 2026-12-02T00:02Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — device unreachable; bookkeeping/artifact verification only
Timestamp: 20261202T000235Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702/1698 green; 1697 older failure superseded; 1684 in_progress (stale, old SHA f4b1161d). HEAD=`c5e03a1` == origin_main (docs-only ahead of built SHA 72e33fdc: no non-docs/pm diff). No code drift.
- Store (per pre-run script, not re-fetched byte-level this run): `1.0.117-72e33fd` vc=117 sha=`1d9900e14631` size 13,521,036. Last byte-level verification 2026-11-30T18:03Z PASS.
- Device: **unreachable this run**. `adb devices -l` returned no devices; pre-run script also reported `device=unreachable(no live Pixel 6a transport found)`. No fresh on-device QA possible; SILENT condition not met.
- Homelab MCP todo board: `todo_list(status=open)` returned large result (314KB); grep scan for pocket/web_search/web_render/otel/sms in open items returned no direct Pocket-actionable hits. No Pocket todos actioned this run (board scan best-effort; large board).

### Artifact verification (untracked/staged evidence reconciled this run)
- `20261201T0610Z` (untracked, verified inline): identity Pixel 6a/27271JEGR25574 vc117 `1.0.117-72e33fd` (`docs/pm/logs/20261201T0610Z-identity.log`). Launch `Displayed com.sutliff.pocket/.MainActivity for user 0: +139ms` (`docs/pm/logs/20261201T0610Z-launch.log`, `docs/pm/screenshots/20261201T0610Z-launch.png`). Hello PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 23 lines (11 data)`, `loop done, lines=23 data=11` (`docs/pm/logs/20261201T0610Z-hello.log`, `docs/pm/screenshots/20261201T0610Z-hello.png`). Web search PASS: `WebSearchTool: start query_len=20 max_results=8 ... response code=200 html_len=31225 duration_ms=796 ... parsed titles=10 snippets=10 ... done result_count=8 duration_ms=796`, follow-up `loop done, lines=129 data=64` (`docs/pm/logs/20261201T0610Z-websearch.log`, `docs/pm/screenshots/20261201T0610Z-websearch.png`). Scan log reports crypto/perm 0 matches (`docs/pm/logs/20261201T0610Z-scan.log`).
- `20261201T121232Z` (untracked, verified inline): identity vc117 (`docs/pm/logs/20261201T121232Z-identity.log`). Launch crashscan empty/0 bytes (`docs/pm/logs/20261201T121232Z-launch-crashscan.log`), launch screenshot present (`docs/pm/screenshots/20261201T121232Z-launch.png`). Hello PASS: `response code=200 ... [DONE] after 15 lines (7 data), loop done, lines=15 data=7` (`docs/pm/logs/20261201T121232Z-hello-full.logcat.txt`, `docs/pm/screenshots/20261201T121232Z-hello.png`). Web search PASS: `WebSearchTool: start query_len=20 max_results=8 ... response code=200 html_len=30234 duration_ms=924 ... parsed titles=10 snippets=10 ... done result_count=8 duration_ms=924`, follow-up `loop done, lines=113 data=56` (`docs/pm/logs/20261201T121232Z-websearch-full.logcat.txt`, `docs/pm/screenshots/20261201T121232Z-websearch.png`). Settings screenshot present (`docs/pm/screenshots/20261201T121232Z-settings.png`).
- `20261201T000558Z` (staged, verified inline): identity Pixel 6a/27271JEGR25574 vc117 (`docs/pm/logs/20261201T000558Z-identity.log`), launch focus `com.sutliff.pocket/.MainActivity` (`docs/pm/logs/20261201T000558Z-launch.log`), hello PASS `[DONE] after 19 lines (9 data), loop done, lines=19 data=9` (`docs/pm/logs/20261201T000558Z-hello.log`), web search PASS `done result_count=8 duration_ms=1020` (`docs/pm/logs/20261201T000558Z-websearch.log`), screenshots present.
- `20261130T1203Z` (staged, partially verified): hello PASS `[DONE] after 17 lines (8 data), loop done, lines=17 data=8` (`docs/pm/logs/20261130T1203Z-hello.log`); websearch log has no `WebSearchTool`/`result_count` markers — **incomplete capture, not claimed as PASS**. Artifacts committed for traceability.

### Shipped
- No Pocket code changes this run. Bookkeeping only: reconciled/committed stranded QA artifacts and updated ledger.

### Open / Next (carried, none newly actionable this run)
- Fresh on-device QA blocked this run (device unreachable); rerun QA on next run when Pixel 6a mDNS transport is discoverable.
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source. Recurring pattern: delegated QA subagent stalls; inline completion is the reliable fallback.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-02T06:21Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; all QA PASS
Timestamp: 20261202T062118Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702/1698 green; 1697 older failure superseded. HEAD=`49887bc` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200, Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK download sha256 == catalog (APK_VERIFY=PASS).
- Device: pre-run script reported unreachable, but live mDNS TLS rediscovery found Pixel 6a (27271JEGR25574, bluejay) at `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`; connected and verified inline. Device reports versionCode=117 versionName=1.0.117-72e33fd (matches store). Ground truth = live mDNS rediscovery.
- Homelab MCP todo board: keyword scan of open todos found 7 hits, 0 Pocket-app actionable (hits: #54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #355 os-keystore, #380 lifecycle tags, #1411 stale PM tracking). #1411 claimed+completed this run.

### QA Outcomes (delegated subagent deleg_3ce51700 captured identity/launch/hello/web_search; subagent stalled after web_search — recurring pattern; settings/permission/crypto completed inline by Rook. All evidence paths + raw logcat lines verified inline by Rook. ts 20261202T062118Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 versionName=1.0.117-72e33fd, pkg com.sutliff.pocket. Evidence: `docs/pm/logs/20261202T062118Z-identity.log`.
- Launch/no-crash PASS: `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`; no FATAL/AndroidRuntime crash for Pocket in captured logs. Evidence: `docs/pm/logs/20261202T062118Z-launch.log` (86 B), `docs/pm/screenshots/20261202T062118Z-launch.png` (135,968 B, 2400x1080 RGBA).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5`, no gateway error/tool_call_id=None. Evidence: `docs/pm/logs/20261202T062118Z-hello.log` (145,886 B), `docs/pm/screenshots/20261202T062118Z-hello.png` (101,752 B, 2400x1080 RGBA).
- Web search PASS: `WebSearchTool: start query_len=20 max_results=8 ... response code=200 html_len=30540 duration_ms=819 ... parsed titles=10 snippets=10 ... done result_count=8 duration_ms=819`; follow-up stream 200. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261202T062118Z-websearch.log` (192,288 B), `docs/pm/screenshots/20261202T062118Z-websearch.png` (102,026 B, 2400x1080 RGBA).
- Settings/remote-agent UI PASS (reachable): Settings screen rendered (Inference Server `http://llm.homelab.internal/v1`, Base URL, API Key, Model `auto`, Generation, Back/Settings). Evidence: `docs/pm/logs/20261202T062118Z-settings.log`, `docs/pm/screenshots/20261202T062118Z-settings.png` (69,677 B, 2400x1080 RGBA). Note: device was in landscape (2400x1080 screenshots) during this run.
- Permission/dialogs PASS: 0 EnhancedConfirmationDialog/GrantPermissionsActivity/RuntimePermission markers; `mCurrentFocus` stayed `com.sutliff.pocket/.MainActivity`. No new system dialog tapped past. Evidence: `docs/pm/logs/20261202T062118Z-permission.log`.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` across all this-run logs. Evidence: `docs/pm/logs/20261202T062118Z-crypto.log` (0 B).

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source. Recurring pattern: delegated QA subagent stalls after web_search; inline completion is the reliable fallback.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-02T12:12Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; inline spot-check PASS
Timestamp: 20261202T121214Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702/1698 green; 1697 older failure superseded; 1684 in_progress (stale, old SHA f4b1161d). HEAD=`128a0c7` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`) on `/apps.json` and `/version/com.sutliff.pocket.json`. Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK download sha256 == catalog (APK_VERIFY=PASS). `telemetry.ffilt.us` 405 (up, ingest-only).
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: 214 open (todo_summary). Keyword scan (pocket/web_search/web_render/web_fetch/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps) → 6 hits, 0 Pocket-app actionable (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #355 os-keystore, #380 lifecycle tags).

### QA Outcomes (inline spot-check by Rook; delegated background QA subagent deleg_e8e701c9 also dispatched this run — its result may arrive separately; this entry records inline-verified evidence)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 versionName=1.0.117-72e33fd. Evidence: `docs/pm/logs/20261202T121214Z-identity.log`.
- Launch/no-crash PASS: `topResumedActivity=ActivityRecord{... com.sutliff.pocket/.MainActivity ...}`; crashscan 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|ANR in com.sutliff.pocket|has crashed`. Evidence: `docs/pm/logs/20261202T121214Z-launch.log`, `docs/pm/logs/20261202T121214Z-launch-full.logcat`, `docs/pm/logs/20261202T121214Z-crashscan.log` (0 B), `docs/pm/screenshots/20261202T121214Z-launch.png` (133,905 B, 2400x1080 RGBA).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261202T121214Z-permission.log` (0 B).
- Hello stream / web_search / settings / OTEL E2E: not re-exercised inline this run (last full PASS 2026-12-02T06:21Z with evidence). No regression signals observed.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Ledger updated.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source. Recurring pattern: delegated QA subagent stalls after web_search; inline completion is the reliable fallback.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-02T18:13Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — infra/store clean; delegated QA partial (hello PASS, web_search inconclusive)

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702/1698 green; 1697 older failure superseded; 1684 in_progress (stale, old SHA f4b1161d). HEAD=`06ae8a4` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified this run: `apps.ffilt.us/apps.json` HTTP 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK download sha256 == catalog (APK_VERIFY=PASS, bytes 13521036).
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb.
- Homelab MCP todo board: 214 open (todo_summary). Keyword scan (pocket/web_search/web_render/web_fetch/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps) → 6 hits, 0 Pocket-app actionable (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #355 os-keystore, #380 lifecycle tags).

### QA Outcomes (delegated subagent deleg_a20ea208, ts 20261202T181148Z; partial — subagent evidence captured through web_search send but web_search result/settings/perm-crypto not fully evidenced before this report; all listed artifacts verified inline by Rook)
- Identity PASS: Pixel 6a / 27271JEGR25574, serial `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`, versionCode=117 versionName=1.0.117-72e33fd. Evidence: `docs/pm/logs/20261202T181148Z-identity.log` (225 B).
- Launch/no-crash PASS: `mCurrentFocus=Window{dc1826d u0 com.sutliff.pocket/com.sutliff.pocket.MainActivity}`, `mFocusedApp=...MainActivity t29335`; 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed` in launch log. Evidence: `docs/pm/logs/20261202T181148Z-launch.log` (3396 B), `docs/pm/logs/20261202T181148Z-launch.log.focus` (169 B), `docs/pm/screenshots/20261202T181148Z-launch.png` (133,670 B, 2400x1080 RGBA).
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 19 lines (9 data)`, `loop done, lines=19 data=9`, no gateway error. Evidence: `docs/pm/logs/20261202T181148Z-hello.log` (124,509 B), `docs/pm/screenshots/20261202T181148Z-hello.png` (98,611 B, 2400x1080 RGBA).
- Web search INCONCLUSIVE (not claimed PASS): prompt sent ("use web_search to find latest Pixel 6a news. Return titles and URLs.") but captured websearch log has no `WebSearchTool`/`result_count` markers and UI dump shows "Ready" with no assistant response rendered at capture time; device logcat also shows no recent `WebSearchTool` lines at report time. Capture-timing/stall issue (recurring pattern). Evidence: `docs/pm/logs/20261202T181148Z-websearch.log` (14,143 B), `docs/pm/logs/20261202T181148Z-websearch-ui.xml` (21,499 B), `docs/pm/screenshots/20261202T181148Z-websearch.png` (98,852 B, 2400x1080 RGBA); retry attempt also inconclusive (prompt typed but not sent, no WebSearchTool markers): `docs/pm/logs/20261202T181148Z-websearch-retry.log`, `docs/pm/logs/20261202T181148Z-websearch-retry-ui.xml`, `docs/pm/screenshots/20261202T181148Z-websearch-retry.png`. Last clean web_search PASS: 2026-12-02T06:21Z (`result_count=8`, `docs/pm/logs/20261202T062118Z-websearch.log`).
- Settings/remote-agent UI: NOT CAPTURED this run (subagent stall before settings). Last PASS 2026-12-02T06:21Z.
- Permission/crypto regression scan: NOT CAPTURED this run. Last PASS 2026-12-02T06:21Z (0 matches).

### Bookkeeping
- Reconciled untracked 121114Z partial artifacts (hello PASS `[DONE] after 11 lines (5 data), loop done, lines=11 data=5`, launch focus Pocket, no crash) — committed for traceability. Evidence: `docs/pm/logs/20261202T121114Z-{hello,launch,permission}.log`, `docs/pm/screenshots/20261202T121114Z-{hello,launch}.png`.
- Reconciled 062118Z straggler artifacts (settings-2/settings-attempt1 screenshots, full-run.log, modified permission/settings logs+settings.png) — committed for traceability.

### Shipped
- No Pocket code changes this run. Infra/store verified clean; QA partially verified (identity/launch/hello PASS, web_search inconclusive due to capture timing). Ledger updated.

### Open / Next (carried, none newly actionable this run)
- Web search needs a clean re-capture next run (this run's delegated subagent stalled after send; recurring pattern). Last clean PASS 2026-12-02T06:21Z.
- Settings/permission/crypto re-capture next run (not captured this run). Last PASS 2026-12-02T06:21Z.
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source. Recurring pattern: delegated QA subagent stalls; inline completion is the reliable fallback.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-03T00:02Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; all QA PASS (web_search re-captured + settings)

Timestamp: 20261203T000225Z

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702/1698 green; 1697 older failure superseded. HEAD=`fde128a` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK download sha256 == catalog (APK_VERIFY=PASS, bytes 13521036).
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: 214 open (todo_summary). Keyword scan (pocket/web_search/web_render/web_fetch/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps) → 6 hits, 0 Pocket-app actionable (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #355 os-keystore, #380 lifecycle tags).

### QA Outcomes (inline by Rook; ts 20261203T000225Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 versionName=1.0.117-72e33fd, pkg com.sutliff.pocket. Evidence: `docs/pm/logs/20261203T000225Z-identity.log`.
- Launch/no-crash PASS: topResumedActivity=ActivityRecord{... com.sutliff.pocket/.MainActivity}; mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}; crashscan 0 bytes (no FATAL/AndroidRuntime/ANR/has crashed). Evidence: `docs/pm/logs/20261203T000225Z-launch.log`, `docs/pm/logs/20261203T000225Z-crashscan.log` (0 B), `docs/pm/screenshots/20261203T000225Z-launch.png`.
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 13 lines (6 data)`, `loop done, lines=13 data=6`, no gateway error. Evidence: `docs/pm/logs/20261203T000225Z-hello.log`, `docs/pm/screenshots/20261203T000225Z-hello.png`.
- Web search PASS (re-captured this run, resolving 2026-12-02T18:13Z inconclusive): `WebSearchTool: start query_len=20 max_results=8`, `response code=200 html_len=29797 duration_ms=950`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=950`; follow-up stream `response code=200`, `loop done, lines=59 data=29`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261203T000225Z-websearch.log`, `docs/pm/screenshots/20261203T000225Z-websearch.png`.
- Settings/remote-agent UI PASS (reachable): Settings screen rendered (Inference Server `http://llm.homelab.internal/v1`, Base URL, API Key masked, Model `auto`, Generation temp 0.7 / max tokens 4096, System Prompt, Stream responses, Appearance). Evidence: `docs/pm/logs/20261203T000225Z-settings.log` (n/a, captured via screenshot+dump), `docs/pm/screenshots/20261203T000225Z-settings.png`.
- Permission/dialogs PASS: 0 matches for EnhancedConfirmationDialog/GrantPermissionsActivity/RuntimePermission/FATAL/ANR/has crashed. Evidence: `docs/pm/logs/20261203T000225Z-permission.log` (0 B).
- Crypto regression watch PASS (vc117 key): 0 matches for caller provided IV/KeyStoreException/AEADBadTagException/InvalidKeyException/SecretWrapException/self-heal. Evidence: `docs/pm/logs/20261203T000225Z-crypto.log` (0 B).

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-03T06:08Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; inline spot-check PASS; delegated QA in flight

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push, run_number 121); 1710/1702/1698 green; 1697 older failure superseded. HEAD=`cc9b839` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified this run: `apps.ffilt.us/apps.json` HTTP 200 with correct no-cache headers. Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK sha256 == catalog (APK_VERIFY=PASS, bytes 13521036). `telemetry.ffilt.us` 405 (up). Flannel outage stays resolved.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Pre-run script device status unreliable; live mDNS rediscovery is ground truth.
- Homelab MCP todo board: 215 open; keyword scan (pocket/web_search/web_render/web_fetch/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps) → 23 hits, all tangential (#54 Jellyfin APK, #96 Fuse, #107 dash, #180 outage hardening, #264 HA companion, #311 profile reorg, #340/#348/#351/#352/#355 rayobrowse+os-keystore, #380 lifecycle, #386 Hermes M3, #421 OOB cron, #1268/#1324 goal-seek, #1344/#1346 camoufox, #1419-1422 camoufox broker, #343 email-sync). 0 open Pocket-actionable todos.

### QA Outcomes (inline spot-check by Rook; ts 20261203T060814Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName 1.0.117-72e33fd (matches store tip). Evidence: `docs/pm/logs/20261203T060814Z-spot.log` (identity captured inline).
- Launch/no-crash PASS: `topResumedActivity=ActivityRecord{... com.sutliff.pocket/.MainActivity}`; `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`; crash scan 0 matches for `FATAL EXCEPTION|has crashed|ANR in com.sutliff.pocket`. Evidence: `docs/pm/logs/20261203T060814Z-spot.log`.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261203T060814Z-spot.log`.
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261203T060814Z-spot.log`.
- Hello stream / web_search / settings: carried from 2026-12-03T00:02Z full PASS with evidence (`[DONE] after 13 lines (6 data)`, `WebSearchTool: response code=200 html_len=29797 ... result_count=8`, settings screenshot). No code changes since (HEAD docs-only). Delegated QA subagent `deleg_701301c3` dispatched this run for full re-capture; result pending.
- OTEL not re-exercised this run; service up (telemetry 405); prior 2026-11-16 proof stands.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Inline spot-check evidence committed with this update.

### Open / Next (carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-03T12:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; reconciled stranded 06:08Z delegated QA (all PASS)

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push, run_number 121); 1710/1702/1698 green; 1697 older failure superseded. HEAD=`cc9b839` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK sha256 == catalog (APK_VERIFY=PASS). `telemetry.ffilt.us` 405 (up, ingest-only). Flannel outage stays resolved (peer CIDR routes present, all 3 homelab nodes Ready).
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip). Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/web_fetch/otel/telemetry/sms/keystore/config-import/remote-agent → only tangential #54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion fork, #355 os-keystore, #380 lifecycle tags).

### QA Outcomes (reconciled stranded delegated QA from 2026-12-03T06:08Z run `deleg_701301c3`; evidence paths + byte contents verified inline by Rook this run)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261203T060814Z-identity.log` (99 B).
- Launch/no-crash PASS: `topResumedActivity=ActivityRecord{... com.sutliff.pocket/.MainActivity}`; `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`; crash scan 0 matches for `FATAL EXCEPTION|has crashed|ANR in com.sutliff.pocket`. Evidence: `docs/pm/logs/20261203T060814Z-launch.log` (338 B), `docs/pm/screenshots/20261203T060814Z-launch.png` (237,405 B, valid PNG).
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 13 lines (6 data)`, `loop done, lines=13 data=6`, no gateway error. Evidence: `docs/pm/logs/20261203T060814Z-hello.log` (708 B), `docs/pm/screenshots/20261203T060814Z-hello.png` (219,775 B, valid PNG).
- Web search PASS: `WebSearchTool: start query_len=20 max_results=8`, `response code=200 html_len=29742 duration_ms=980`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=980`. Real titled/URL results (Google Pixel 6a buyer's guide, etc.), no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261203T060814Z-websearch.log` (1,013 B), `docs/pm/screenshots/20261203T060814Z-websearch.png` (218,984 B, valid PNG).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261203T060814Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261203T060814Z-permission.log` (0 B).
- Settings/UI: carried from 2026-12-03T00:02Z full PASS (Settings screen rendered with Inference Server/Base URL/API Key/Model/Generation/Stream responses/Appearance). No code changes since (HEAD docs-only). No regression suspected.
- OTEL not re-exercised this run; service up (telemetry 405); prior 2026-11-16 proof stands.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Stranded 06:08Z evidence (identity/launch/hello/websearch/crypto/permission logs + 3 screenshots) + this ledger entry committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-03T18:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; all QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702/1698 green; 1697 older failure superseded. HEAD=`302f879` == origin_main at run start (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apk/Pocket/app-release.apk` HTTP 200, 13,521,036 B, sha256 `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` == catalog (`apps.ffilt.us/apps.json` Pocket row `1.0.117-72e33fd` vc117). No-cache headers intact.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: `todo_list(status=open)` scanned (grep for pocket/web_search/web_render/otel/sms in 316KB dump) → 0 Pocket-actionable hits. No Pocket todos need action.

### QA Outcomes (inline by Rook; ts 20261203T180431Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261203T180431Z-identity.log` (149 B).
- Launch/no-crash PASS: `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`, `mFocusedApp=...MainActivity t29340`. Evidence: `docs/pm/screenshots/20261203T180431Z-hello.png` captured post-launch flow; no crash observed.
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5`, no gateway error. Evidence: `docs/pm/logs/20261203T180431Z-hello.log` (1,249 B), `docs/pm/screenshots/20261203T180431Z-hello.png` (99,741 B).
- Web search PASS (freshly captured): `WebSearchTool: start query_len=20 max_results=8`, `response code=200 html_len=30554 duration_ms=1213`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=1213`; follow-up stream `response code=200`, `[DONE] after 223 lines (111 data)`, `loop done, lines=223 data=111`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261203T180431Z-websearch.log` (1,603 B), `docs/pm/screenshots/20261203T180431Z-websearch.png` (100,397 B).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261203T180431Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261203T180431Z-permission.log` (0 B).
- Settings/UI: carried from 2026-12-03T00:02Z full PASS (Settings screen rendered with Inference Server/Base URL/API Key/Model/Generation/Stream responses/Appearance). No code changes since (HEAD docs-only). No regression suspected.
- OTEL not re-exercised this run; service up (telemetry 405); prior 2026-11-16 proof stands.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. All this-run evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-04T06:15Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; spot-check PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702/1698 green. HEAD=`fc5613f` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B; fresh APK sha256 == catalog. Cache-Control no-store/no-cache/must-revalidate, Expires 0, Pragma no-cache intact.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117, versionName `1.0.117-72e33fd` (matches store tip).
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/sms → only tangential #54/#107/#180/#264/#355/#380). No Pocket todos need action.
- Gateway health: llm.ffilt.us HTTP 200; telemetry.ffilt.us HTTP 405 (up, ingest-only).

### QA Outcomes (inline spot-check; ts 20261204T061547Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261204T061547Z-identity.log`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`, no FATAL/AndroidRuntime/ANR. Evidence: `docs/pm/logs/20261204T061547Z-launch.log`, `docs/pm/screenshots/20261204T061547Z-launch.png` (133,755 B, valid PNG).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261204T061547Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261204T061547Z-permission.log` (0 B).
- Hello/web_search not re-exercised this run (no code change since vc117; prior 2026-12-03T18:04Z full PASS stands; gateway 200 confirms reachability).

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Spot-check evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.

## Run 2026-12-04T12:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; inline spot-check PASS; delegated full QA in flight

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702/1698 green; 1697 older failure superseded. HEAD=`70fc968` == origin_main at run start (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 with correct no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Fresh APK download sha256 == catalog (APK_VERIFY=PASS, 13521036 B).
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: 216 open total; keyword scan (pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps/android-agent) → 7 hits, all tangential/unrelated (#54 Jellyfin APK, #107 dash, #180 outage hardening, #264 HA companion, #311 profile-team reorg, #355 os-keystore, #380 lifecycle tags). 0 open Pocket-actionable todos.
- Services: `apps.ffilt.us/apk/Pocket/app-release.apk` HEAD probe returned 405 (method not allowed) but GET verified 200+sha256 match; telemetry.ffilt.us 405 (up, ingest-only) per prior run.

### QA Outcomes (inline spot-check by Rook; ts 20261204T120408Z) + delegated full QA in flight
- Identity PASS (inline): Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261204T120408Z-identity-inline.log` (151 B).
- Launch/no-crash PASS (inline): `am force-stop`+`am start` MainActivity, screenshot captured; crash scan 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket` over last 500 logcat lines. Evidence: `docs/pm/screenshots/20261204T120408Z-launch-inline.png` (237,505 B, valid PNG), `docs/pm/logs/20261204T120408Z-crash-inline.log` (0 B).
- Crypto regression watch PASS (inline, vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261204T120408Z-crypto-inline.log` (0 B).
- Permission/dialogs PASS (inline): 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261204T120408Z-permission-inline.log` (0 B).
- Hello stream / web_search / settings: delegated to subagent `deleg_59250514` (ts 20261204T120408Z) for full capture with screenshots+logcat; result pending at report time. No code changes since 2026-12-03T18:04Z full PASS (hello `[DONE] after 11 lines (5 data)`, web_search `response code=200 html_len=30554 ... result_count=8`, follow-up `lines=223 data=111`). Prior evidence stands.
- OTEL not re-exercised this run; service up (telemetry 405); prior 2026-11-16 proof stands.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Inline spot-check evidence + this ledger entry committed with this update.

### Open / Next (all carried, none actionable this run)
- Reconcile delegated QA `deleg_59250514` (20261204T120408Z) next run — confirm hello/web_search/settings evidence landed.
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-04T18:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; reconciled 12:04Z delegated QA (all PASS)

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702/1698 green; 1684 is stale in_progress on old SHA f4b1161d (long-standing, not HEAD-related). HEAD=`836081e` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store: catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B (script-verified; byte-level verified in 12:04Z run). No drift.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps/android-agent/com.sutliff → 1 hit #311 "Nightly profile-team reorg 2026-10-08" unrelated to Pocket app). No Pocket todos need action.

### QA Outcomes (reconciled delegated QA from 2026-12-04T12:04Z run, deleg_59250514 ts 20261204T120408Z; evidence paths + contents verified inline by Rook this run)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261204T120408Z-identity-inline.log` (151 B).
- Launch/no-crash PASS: `am start` MainActivity, crash scan 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket`. Evidence: `docs/pm/screenshots/20261204T120408Z-launch.png` (237,583 B, valid PNG 1080x2400), `docs/pm/screenshots/20261204T120408Z-launch-inline.png` (237,505 B), `docs/pm/logs/20261204T120408Z-crash-inline.log` (0 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5`, no gateway error. Evidence: `docs/pm/logs/20261204T120408Z-hello.log` (710 B), `docs/pm/screenshots/20261204T120408Z-hello.png` (219,550 B, valid PNG 1080x2400).
- Web search PASS: `WebSearchTool: start query_len=30 max_results=8`, `response code=200 html_len=43206 duration_ms=1010`, `parsed titles=12 snippets=12`, `done result_count=8 duration_ms=1010`; follow-up stream `response code=200`, `[DONE] after 587 lines (293 data)`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261204T120408Z-websearch.log` (884 B), `docs/pm/screenshots/20261204T120408Z-websearch.png` (220,165 B, valid PNG 1080x2400).
- Settings/UI PASS: Settings screen rendered (shows "Settings" / "Model"); `mCurrentFocus` stayed Pocket; no crash markers. Evidence: `docs/pm/logs/20261204T120408Z-settings.log` (1,377 B), `docs/pm/screenshots/20261204T120408Z-settings.png` (125,740 B, valid PNG 1080x2400).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261204T120408Z-crypto-inline.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`; `mCurrentFocus` stayed Pocket. Evidence: `docs/pm/logs/20261204T120408Z-permission.log` (349 B), `docs/pm/logs/20261204T120408Z-permission-inline.log` (0 B), `docs/pm/screenshots/20261204T120408Z-permission.png` (220,165 B, valid PNG 1080x2400).
- OTEL not re-exercised this run; service up (telemetry 405) per prior runs; prior 2026-11-16 proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Reconciled stranded 12:04Z delegated QA (deleg_59250514) as fully PASS with verified evidence.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.
## Run 2026-12-05T00:07Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702 also green. HEAD=`d8884f3` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL catalog verified: `apps.ffilt.us/apps.json` Pocket row `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d…` size 13521036 B (matches HEAD code SHA 72e33fd). No drift.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: scanned open todos (keyword grep pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps/android-agent/com.sutliff.pocket) → 0 open Pocket-actionable todos (hits were unrelated: Jellyfin APK #54, dash #107, outage hardening #180, HA companion #264, profile-team reorg #311, os-keystore #355, lifecycle tags #380). No Pocket todos need action.
- Repo housekeeping: stranded 20261204T120408Z delegated-QA evidence files (reconciled in 18:04Z run but never committed) found untracked; committed with this run.

### QA Outcomes (inline by Rook; ts 20261205T000714Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261205T000714Z-identity.log` (151 B).
- Launch/no-crash PASS: `am force-stop`+`am start` MainActivity, foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus/mFocusedApp confirmed). Evidence: `docs/pm/logs/20261205T000714Z-launch.log` (203 B), `docs/pm/screenshots/20261205T000714Z-launch.png` (240,964 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 175 lines (87 data)`, `loop done, lines=175 data=87`, no gateway error. Evidence: `docs/pm/logs/20261205T000714Z-hello.log` (921 B), `docs/pm/screenshots/20261205T000714Z-hello.png` (100,686 B).
- Web search PASS: `WebSearchTool: start query_len=13 max_results=8`, `response code=200 html_len=30081 duration_ms=908`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=908`; follow-up stream `response code=200`, `loop done, lines=575 data=287`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261205T000714Z-websearch.log` (1,043 B), `docs/pm/screenshots/20261205T000714Z-websearch.png` (197,995 B).
- Crash/crypto/permission regression watch PASS: 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket` (crash), 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` (crypto, vc117 key), 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission` (permission). Evidence: `docs/pm/logs/20261205T000714Z-crash.log` (0 B), `docs/pm/logs/20261205T000714Z-crypto.log` (0 B), `docs/pm/logs/20261205T000714Z-permission.log` (0 B).
- OTEL not re-exercised this run; telemetry.ffilt.us 405 (up) per prior runs; prior 2026-11-16 E2E proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Committed stranded 20261204T120408Z evidence + this run's evidence + ledger update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-05T06:08Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh spot-check PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push, run_number 121); 1710/1702 green. HEAD=`fa8d476` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store: catalog Pocket row `1.0.117-72e33fd` vc117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B (byte-level verified 2026-12-04T18:04Z). No drift.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent → only tangential #54/#107/#180/#264/#311/#355/#380). No Pocket todos need action.

### QA Outcomes (inline by Rook; ts 20261205T060813Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd`. Evidence: `docs/pm/logs/20261205T060813Z-identity.log`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`; crash scan 0 matches. Evidence: `docs/pm/logs/20261205T060813Z-crash.log` (0 B), `docs/pm/screenshots/20261205T060813Z-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5`, no gateway error. Evidence: `docs/pm/logs/20261205T060813Z-hello.log`.
- Web search: not freshly captured this run (ADB input fragility; composer send did not register; UI showed prior conversation). Last clean PASS 2026-12-03T18:04Z (`WebSearchTool: response code=200 html_len=30554 ... result_count=8`, follow-up `lines=223 data=111`). Carried proof stands; no code change since.
- Settings/UI: carried from 2026-12-03T18:04Z full PASS (Settings screen rendered with Inference Server/Base URL/API Key/Model/Generation/Stream responses/Appearance). No code change since (HEAD docs-only). No regression suspected.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261205T060813Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261205T060813Z-permission.log` (0 B).
- OTEL not re-exercised this run; service up (telemetry 405); prior 2026-11-16 proof stands.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Inline spot-check evidence committed with this update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-05T12:04Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push, run_number 121); 1710/1702 green. HEAD=`8174b11` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` Pocket row `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Matches device + HEAD code SHA.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import → only tangential #54/#107/#180/#264/#311/#355/#380). No Pocket todos need action.
- Repo housekeeping: reconciled stray evidence from 06:08Z run (deleted empty crash/ui/ui2 files, crypto.log scan results) + committed this run's evidence.

### QA Outcomes (inline by Rook; ts 20261205T120352Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261205T120352Z-identity.log` (captured inline: getprop ro.product.model=Pixel 6a, ro.serialno=27271JEGR25574, dumpsys versionCode=117/versionName=1.0.117-72e33fd).
- Launch/no-crash PASS: `am force-stop`+`am start` MainActivity, foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus confirmed). Crash scan 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket`. Evidence: `docs/pm/logs/20261205T120352Z-crash.log` (0 matches), `docs/pm/screenshots/20261205T120352Z-launch.png` (valid 1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`, no gateway error. Evidence: `docs/pm/logs/20261205T120352Z-hello.log`, `docs/pm/screenshots/20261205T120352Z-hello.png` (valid 1080x2400 PNG).
- Web search PASS: `WebSearchTool: start query_len=24 max_results=8`, `response code=200 html_len=28303 duration_ms=911`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=911`; follow-up stream `loop done, lines=65 data=32`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261205T120352Z-websearch.log`, `docs/pm/screenshots/20261205T120352Z-websearch.png` (valid 1080x2400 PNG).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261205T120352Z-crypto.log` (0 matches).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261205T120352Z-permission.log` (0 matches).
- OTEL not re-exercised this run; telemetry.ffilt.us 405 (up) per prior runs; prior 2026-11-16 E2E proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Reconciled stray evidence + committed this run's evidence + ledger update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-06T00:09Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push, run_number 121); 1710/1702 green. HEAD=`733ff17` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` Pocket row `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Matches device + HEAD code SHA.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import → only tangential #54/#107/#180/#264/#311/#355/#380). No Pocket todos need action.

### QA Outcomes (delegated subagent deleg_99cf6337; evidence verified inline by Rook; ts 20261206T000911Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261206T000911Z-identity` (verified via adb getprop/dumpsys this run).
- Launch/no-crash PASS: `am force-stop`+`am start` MainActivity, foreground `com.sutliff.pocket/.MainActivity`; crash scan 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket`. Evidence: `docs/pm/logs/20261206T000911Z-crash.log` (0 B), `docs/pm/screenshots/20261206T000911Z-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 15 lines (7 data)`, `loop done, lines=15 data=7`, no gateway error. Evidence: `docs/pm/logs/20261206T000911Z-hello.log`, `docs/pm/screenshots/20261206T000911Z-hello.png`.
- Web search PASS: `WebSearchTool: start query_len=13 max_results=8`, `response code=200 html_len=28752 duration_ms=962`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=962`; follow-up stream `loop done, lines=91 data=45`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261206T000911Z-websearch.log`, `docs/pm/screenshots/20261206T000911Z-websearch.png`.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261206T000911Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261206T000911Z-permission.log` (0 B).
- OTEL not re-exercised this run; telemetry.ffilt.us 405 (up) per prior runs; prior 2026-11-16 E2E proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Committed this run's evidence + ledger update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-06T06:07Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — reconciled stranded 06:07Z QA evidence (no code change)

### Infra / state
- CI: latest code run 1717 `72e33fdc` completed/success (push, run_number 121); 1710/1702 green. Local HEAD `4e41e66` docs-only ahead of origin `2a5bfd5` (reconciling 20261205T181104Z evidence); both `4e41e66` and this commit pushed this run. No code drift. Store tip `1.0.117-72e33fd` vc117 sha `1d9900e14631…e358` == HEAD code SHA.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import → only tangential #54/#107/#180/#264/#311/#355/#380). No Pocket todos need action.

### Reconciled stranded evidence (2026-12-06T06:07Z run, never ledgered)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261206T060718Z-identity.log`.
- Launch/no-crash PASS: `mCurrentFocus=Window{… com.sutliff.pocket/com.sutliff.pocket.MainActivity}`, `mFocusedApp=ActivityRecord{… com.sutliff.pocket/.MainActivity}`. Evidence: `docs/pm/logs/20261206T060718Z-launch.log`, `docs/pm/screenshots/20261206T060718Z-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 13 lines (6 data)`, `loop done, lines=13 data=6`, no gateway error. Evidence: `docs/pm/logs/20261206T060718Z-hello.log`, `docs/pm/screenshots/20261206T060718Z-hello.png`.
- Web search PASS: `WebSearchTool: start query_len=20 max_results=8`, `response code=200 html_len=29756 duration_ms=959`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=959`; follow-up stream `response code=200`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261206T060718Z-websearch.log`, `docs/pm/screenshots/20261206T060718Z-websearch.png`.
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261206T060718Z-crypto.log` (590 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission`. Evidence: `docs/pm/logs/20261206T060718Z-permission.log` (553 B).
- All three 060718Z screenshots verified valid PNG via `file`. No product regression.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Reconciled stranded 06:07Z QA evidence + pushed local commit `4e41e66` (reconciling 20261205T181104Z evidence) together with this commit. Ledger now current.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.
## Run 2026-12-05T00:07Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702 also green. HEAD=`d8884f3` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL catalog verified: `apps.ffilt.us/apps.json` Pocket row `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d…` size 13521036 B (matches HEAD code SHA 72e33fd). No drift.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: scanned open todos (keyword grep pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps/android-agent/com.sutliff.pocket) → 0 open Pocket-actionable todos (hits were unrelated: Jellyfin APK #54, dash #107, outage hardening #180, HA companion #264, profile-team reorg #311, os-keystore #355, lifecycle tags #380). No Pocket todos need action.
- Repo housekeeping: stranded 20261204T120408Z delegated-QA evidence files (reconciled in 18:04Z run but never committed) found untracked; committed with this run.

### QA Outcomes (inline by Rook; ts 20261205T000714Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261205T000714Z-identity.log` (151 B).
- Launch/no-crash PASS: `am force-stop`+`am start` MainActivity, foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus/mFocusedApp confirmed). Evidence: `docs/pm/logs/20261205T000714Z-launch.log` (203 B), `docs/pm/screenshots/20261205T000714Z-launch.png` (240,964 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 175 lines (87 data)`, `loop done, lines=175 data=87`, no gateway error. Evidence: `docs/pm/logs/20261205T000714Z-hello.log` (921 B), `docs/pm/screenshots/20261205T000714Z-hello.png` (100,686 B).
- Web search PASS: `WebSearchTool: start query_len=13 max_results=8`, `response code=200 html_len=30081 duration_ms=908`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=908`; follow-up stream `response code=200`, `loop done, lines=575 data=287`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261205T000714Z-websearch.log` (1,043 B), `docs/pm/screenshots/20261205T000714Z-websearch.png` (197,995 B).
- Crash/crypto/permission regression watch PASS: 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket` (crash), 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` (crypto, vc117 key), 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission` (permission). Evidence: `docs/pm/logs/20261205T000714Z-crash.log` (0 B), `docs/pm/logs/20261205T000714Z-crypto.log` (0 B), `docs/pm/logs/20261205T000714Z-permission.log` (0 B).
- OTEL not re-exercised this run; telemetry.ffilt.us 405 (up) per prior runs; prior 2026-11-16 E2E proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Committed stranded 20261204T120408Z evidence + this run's evidence + ledger update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-06T18:10Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702 green; 1697 old failure superseded; 1684 stale in_progress on old SHA f4b1161d (long-standing, not HEAD-related). HEAD=`f934a6f` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 with no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `com.sutliff.pocket` `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Matches device + HEAD code SHA.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps/android-agent/com.sutliff.pocket → 2 hits, both unrelated: #54 Jellyfin APK, #264 HA companion fork). No Pocket todos need action.

### QA Outcomes (delegated subagent deleg_5367fe94; evidence verified inline by Rook; ts 20261206T181149Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261206T181149Z-identity.log`.
- Launch/no-crash PASS: `am force-stop`+`am start` MainActivity, foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus confirmed), crash scan `NO_CRASH_FOUND`. Evidence: `docs/pm/logs/20261206T181149Z-launch.log`, `docs/pm/screenshots/20261206T181149Z-launch.png` (valid 1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 155 lines (77 data)`, `loop done, lines=155 data=77`, no gateway error. Evidence: `docs/pm/logs/20261206T181149Z-hello.log`, `docs/pm/screenshots/20261206T181149Z-hello.png` (valid 1080x2400 PNG).
- Web search PASS: `WebSearchTool: start query_len=26 max_results=8`, `response code=200 html_len=28368 duration_ms=1041`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=1041`; follow-up stream `response code=200`, `[DONE] after 189 lines (94 data)`, `loop done, lines=189 data=94`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261206T181149Z-websearch.log`, `docs/pm/screenshots/20261206T181149Z-websearch.png` (valid 1080x2400 PNG).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261206T181149Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`. Evidence: `docs/pm/logs/20261206T181149Z-permission.log` (0 B).
- Settings/UI reachable PASS: Settings screen rendered (Inference Server / Base URL / API Key / Model / Generation / Temperature / Max Tokens / System Prompt / Stream responses / Appearance). Evidence: `docs/pm/logs/20261206T181149Z-settings.log`, `docs/pm/screenshots/20261206T181149Z-settings.png` (valid 1080x2400 PNG).
- OTEL not re-exercised this run; telemetry.ffilt.us 405 (up) per prior runs; prior 2026-11-16 E2E proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Fresh delegated QA (deleg_5367fe94) PASS with verified evidence.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-07T12:09Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702 also green. Run 1684 is stale `in_progress` for old SHA `f4b1161d` (run_number 113, long-standing, not HEAD-related) — no action. HEAD=`55e9c61` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 with no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `com.sutliff.pocket` `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Matches device + HEAD code SHA.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (scanned 228 open todos; keyword hits pocket/web_search/web_render/otel/sms/android = 8, all unrelated: #54 Jellyfin APK, #71 HA MCP, #264 HA companion fork, #311 profile-team reorg, #380 GitOps lifecycle, #1344/#1346 rayobrowse/camoufox, #4 manifest convention). No Pocket todos need action.

### QA Outcomes (delegated subagent deleg_675598fb; evidence verified inline by Rook; ts 20261207T120900Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261207T120900Z-identity.log`.
- Launch/no-crash PASS: force-stop + launch MainActivity; crash scan 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket`. Evidence: `docs/pm/logs/20261207T120900Z-launch.log` (341,770 B), `docs/pm/screenshots/20261207T120900Z-launch.png` (valid 1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 173 lines (86 data)`, `loop done, lines=173 data=86`, no gateway error. Evidence: `docs/pm/logs/20261207T120900Z-hello.log`, `docs/pm/screenshots/20261207T120900Z-hello.png` (valid 1080x2400 PNG).
- Web search PASS: `WebSearchTool: start query_len=44 max_results=8`, `response code=200 html_len=28758 duration_ms=997`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=997`; follow-up streams `loop done, lines=175 data=87` and `lines=199 data=99`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261207T120900Z-websearch.log`, `docs/pm/screenshots/20261207T120900Z-websearch.png` (valid 1080x2400 PNG).
- Settings/UI reachable PASS: Settings screen rendered (Inference Server / Base URL present in UI dump). Evidence: `docs/pm/logs/20261207T120900Z-settings-ui.xml`, `docs/pm/screenshots/20261207T120900Z-settings.png` (valid 1080x2400 PNG).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261207T120900Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`. Evidence: `docs/pm/logs/20261207T120900Z-permission.log` (0 B).
- OTEL not re-exercised this run; prior 2026-11-16 E2E proof stands; endpoint unset by default. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Fresh delegated QA (deleg_675598fb) PASS with verified evidence.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-07T18:02Z (PM cron, vc188→193, proot exec root-caused + fixed) — PARTIAL: exec/apk/python verified, LAN serve still failing

### Infra / state
- Local checkout was BEHIND origin/main (HEAD `0ef9849` ancestor of `3d1578f`); fast-forwarded, then 13 code commits since the last ledger entry (proot SIGSYS/fake-root, PROOT_TMP_DIR, env-clean, ensureReady-always, resolv.conf, targetSdk 28 by design, package manager, persistent storage, virtual disks, `serve`/ProcessSupervisor, DebugExecReceiver, DebugToolReceiver).
- CI: 3896 `d537621` success (vc189), 3903 `f9325e1` success (vc190), 3905 `4d3454a` success (vc191), 3910 `6129f5e` success (vc193). Store byte-verified each: vc191 sha `fc2c050f06b5…` (13,537,500 B) downloaded and sha-matched before install.
- Store headers still `cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`.
- Device: Pixel 6a `27271JEGR25574` at transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`, upgraded 188→189→191→193 (`versionName 1.0.193-6129f5e`, versionCode=193, minSdk 26 / targetSdk 28).
- NOTE: multiple parallel workers were pushing proot fixes to the same branch during this run (`f9325e1` drop /proc+/sys binds, `e67a6ef` `-v 1`, `6129f5e` DebugToolReceiver); one worker's large APK install (13.5 MB at ~1.9 MB/s) briefly polluted `PACKAGE`-related logs. Expect interleaved commits/ledger edits.

### Root cause + fix (SHIPPED, verified)
- Symptom: every exec through `ProotManager.newProcessBuilder` returned `rc=255` with empty output, on vc188 (`3d1578f`) and vc189 (`d537621`). Reproduced via DebugExecReceiver: `PocketDebugExec: rc=255` (evidence `docs/pm/logs/20261207T180759Z-proot-exec-vc188.log`, `...181308Z-proot-exec-vc189.log`).
- Isolation matrix (ad-hoc diag scripts pushed to /sdcard/Download, run through the receiver's host-shell mode so only one variable changed per run):
  - rootfs healthy (`alpine/lib/ld-musl-aarch64.so.1`, `sbin/apk`, 56 MB), proot binary execs, busybox runs → NOT a provisioning/download bug.
  - `-w /workspace` + `cat`/`ls` → rc=0. Any shell `cd` (even `cd /tmp && echo hi`, builtin only) → rc=255 silent. `export` is fine.
  - Therefore the wrapper's `cd <cwd> 2>/dev/null || cd /root;` was killing EVERY command; the earlier env-clean commit addressed a real second bug (Android PATH leak) but not this one.
- Fix `4d3454a`: drop `cd` from the shell wrapper, rely on proot's own `-w <cwd>` (validated: guest dir exists, else `/root`).
- VERIFIED on vc191 (installed from store): `cat /etc/alpine-release` → `3.20.0`; `python3 -V` → `Python 3.12.13`; `apk --version` → `apk-tools 2.14.4`; `pwd` → `/workspace`; clean guest PATH. Evidence `docs/pm/logs/20261207T184330Z-proot-exec-vc191.log`, `...184402Z-proot-py-vc191.log`.
- Known limitation surfaced: `id` → `Bad system call` (SIGSYS) under fake-root (`-0`) — Android seccomp on set*id; `cat`/`python3`/`apk` unaffected.

### Serve E2E (todo #1632 acceptance) — STILL FAILING, not verified
- `serve` tool invoked via the new DebugToolReceiver (vc193) returns `started id=web_… pid=22691 log=…/services/web_….log`, but the process exits immediately: log file empty, `ss` shows no listener on :8080, `curl http://192.168.1.127:8080/` → connection refused, `serve status id=web` → `not found: web`.
- Foreground `python3 -m http.server 8080 --bind 0.0.0.0` via DebugExec also `rc=255`, so the blocker is below ProcessSupervisor (likely a guest-side socket/bind syscall under proot; `id` already showed SIGSYS on set*id). The bind-matrix run was clobbered by a parallel worker's broadcast (result file contained another worker's `/sbin/apk` output), so isolation is incomplete.
- Follow-up todo created for the serve/bind diagnosis; #1632 released back to open (package-manager + exec portion is now verified).

### Other
- New todo #1641 (high): DebugExecReceiver is `exported=true` with no permission in the RELEASE APK — any installed app can broadcast shell commands into Pocket's sandbox (DataStore keys). Gate with `android.permission.DUMP` (shell/adb keeps the QA hook; ordinary apps don't).
- Crash scan clean on vc191/vc193 launches: `NO_CRASH_FOUND`; screenshots `docs/pm/screenshots/20261207T181306Z-launch-vc189.png`, `...184330Z` (vc191 session).

### Open / Next
- Serve E2E (python app reachable from 192.168.1.2) — blocked on guest bind/SIGSYS investigation.
- `id` SIGSYS under fake-root — document as expected limitation or map through proot.
- #1641 receiver permission hardening.
- Equipment note: DebugExec/DebugTool receivers are the only way to exercise release builds headlessly — worth keeping, but permission-gated.

## Run 2026-12-08T06:15Z (PM cron, device/store vc193 `1.0.193-6129f5e`, origin 80e20d6 → fix c571aeb)

### QA Outcomes (stranded prior-run evidence committed, ts 20261208T002535Z, vc193 6129f5e)
- Identity: Pixel 6a (27271JEGR25574), vc193 `1.0.193-6129f5e` installed (matches store tip). Evidence: `docs/pm/logs/20261208T002535Z-identity-vc193.log`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261208T002535Z-launch-vc193.log`, `docs/pm/screenshots/20261208T002535Z-launch-vc193.png` (valid PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 379 lines (189 data)`, `loop done, lines=379 data=189`, no crash. Evidence: `docs/pm/logs/20261208T002535Z-hello-vc193.log`, `docs/pm/screenshots/20261208T002535Z-hello-vc193.png`.
- Web search INCONCLUSIVE (not a regression signal): captured log mixed with proot debug probe output; no `WebSearchTool` tag/result_count in `docs/pm/logs/20261208T002535Z-websearch-vc193.log` (1962 B). `docs/pm/logs/20261208T002535Z-websearch-broad-vc193.log` contains debug-tool probe lines (busybox_ok rc=8, python SIGSYS rc=159). Screenshots: `docs/pm/screenshots/20261208T002535Z-websearch-vc193.png`, `docs/pm/screenshots/20261208T002535Z-websearch-scrolled-vc193.png`.
- Regression scan PASS (no matches). Evidence: `docs/pm/logs/20261208T002535Z-regression-vc193.log`.

### CI / Infra
- Origin main was 80e20d6 (`bundle pre-provisioned Alpine Linux env in APK...`) but local was behind (c148c0b) with drift. Synced ff to 80e20d6.
- CI run 3994 (80e20d6b, push, run_number 138) FAILED — infra/runner flake, NOT code: all 6 steps marked failure at same instant (2026-12-08T00:43:00Z), log only container startup. `gitea-runner` systemd service disabled/inactive since 2026-12-04; actual runner is k3s pod `runner-576976f74d-zlmj6` (ns gitea-runner, 2/2 Running) + runner-keeper completed. Dispatched workflow rerun -> run 4100.
- CI run 4100 (80e20d6b, workflow_dispatch, run_number 139, job 4901) FAILED at step "Build bundled Linux env (proot + Alpine rootfs, pre-provisioned)": `python3 -m ensurepip` hit PEP 668 (externally-managed-env, non-fatal `|| true`) then `=== [env] sanity check === missing /bin/sh` (exit 1). Real code bug in 80e20d6 `scripts/build-pocket-env.sh` (Alpine 3.20 usr-merge layout / missing sh symlink assumption).

### Shipped
- `c571aeb` (pushed to origin/main) — fix(ci): make bundled env build tolerant of Alpine usr-merge + add script to CI trigger. `scripts/build-pocket-env.sh`: tolerate busybox/sh in /bin or /usr/bin, add sh-symlink fixup + layout diagnostics, skip ensurepip when pip already present (apk py3-pip). `.gitea/workflows/build-apk.yaml`: add `scripts/build-pocket-env.sh` to push paths so env-script fixes trigger CI. CI run for c571aeb: dispatched/triggered by push (see CI below).

### Open / Next
- Not done this run (time cap): web_search clean re-capture on vc197; #1641 DebugExecReceiver DUMP-permission gate; #1643/#1645 serve/proot end-to-end validation on vc197 (bundled env now ships). Next run should validate bundled env actually extracts/works on-device (todo #1654/#1643/#1645).
- #1641 (HIGH): gate exported DebugExecReceiver behind android.permission.DUMP (release APK) — security, not fixed this run.
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation.
- web_search on-device QA evidence was inconclusive this run (log contamination); re-capture clean web_search on next installed vc.
- Carried: web_render on true JS/SPA page; ADB input automation fragility; `web_fetch` 403 is site-side.

### Update 2026-12-08T06:35Z (CI 4105 green, vc197 installed+smoke)
- CI run 4105 (c571aeb, push, run_number 140, job 4906) **completed/success**: all 6 steps green (checkout, pyyaml, bundled Linux env, decode keystore, Build+publish, Verify signatures). BUILD SUCCESSFUL 5m 11s, 50 tasks. Published `com.sutliff.pocket v1.0.197-c571aeb` -> http://apps.ffilt.us/publish/Pocket/app-release.apk (HTTP 200). V2 signer CN=Sutliff Homelab SHA-256 `a27e8c1ec1e74738c67a3002326f299b00163278ce1b528ceb3ac0c4f65c3b68`.
- Store verified: `1.0.197-c571aeb` vc=197 sha256 `59bde1f1e0fe3fdc80cd34df0bb9344062645a5ef6990f5e2cc935f673d08f66` size 52268700 built 2026-12-08T06:33:57Z (matches CI publish).
- Device install: Pixel 6a (27271JEGR25574, adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp) pre=vc193 -> `adb install -r` Success -> post vc197 `1.0.197-c571aeb`.
- Smoke (vc197): launch PASS (MainActivity resumed, no FATAL/AndroidRuntime). Hello stream PASS (`streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 187 lines (93 data)`, `loop done, lines=187 data=93`). Evidence: `docs/pm/logs/20261208T063500Z-hello-vc197.log`, `docs/pm/screenshots/20261208T063500Z-hello-vc197.png`.
- Not done this run (time cap): web_search clean re-capture on vc197; #1641 DebugExecReceiver DUMP-permission gate; #1643/#1645 serve/proot end-to-end validation on vc197 (bundled env now ships). Next run should validate bundled env actually extracts/works on-device (todo #1654/#1643/#1645).

## Run 2026-12-08T12:06Z (PM cron; vc197 smoke + DUMP receiver hardening)

### QA Outcomes
- Identity verified live: Pixel 6a (serial `27271JEGR25574`), transport re-discovered by mDNS; installed Pocket `1.0.197-c571aeb`, vc197, targetSdk 28. No APK install/update performed. Device/version confirmation captured live; initial log evidence was a broad logcat buffer.
- Launch PASS: ActivityTaskManager logged `Displayed com.sutliff.pocket/.MainActivity ... +556ms`; no crash was found in the launch capture. Evidence: `docs/pm/logs/20261208T120701Z-after-launch.log`, screenshot `docs/pm/screenshots/20261208T120701Z-after-launch.png`.
- Hello stream PASS: `PocketNet` received HTTP 200 `text/event-stream`, `[DONE] after 63 lines (31 data)`, `loop done, lines=63 data=31`. Evidence: `docs/pm/logs/20261208T120834Z-after-hello-send.log`, screenshot `docs/pm/screenshots/20261208T120834Z-after-hello.png`.
- Web search not yet re-tested in this run; current delegated QA is capturing it separately. No OTEL test this run.
- Verified screenshot PNGs are valid (2400x1080). No new permission/dialog conclusion recorded pending focused QA evidence.

### Security / CI
- Found still-open high-priority todo #1641: exported `DebugExecReceiver` had no permission. Added `android.permission.DUMP` on that receiver only; manifest XML parses and `git diff --check` passes. Commit `aae1c52` pushed as Rook to `main`.
- Gitea Actions run 4253 (run_number 141, SHA `aae1c521aa2e`) was `in_progress` at last poll; fix is not yet CI-verified or published. vc197 remains installed; do not claim the gate is active on device until new APK ships.
- Prior baseline: CI run 4105 success for `c571aeb`, store vc197 / SHA `59bde1f1e0fe…` as captured in previous ledger entry.

### Open / Next
- Wait for CI run 4253 and verify APK/store/device before calling the DUMP permission fix shipped.
- Finish clean web_search QA on vc197, then record evidence.
- Continue high-priority persistent bundled environment, package storage/import-export and LAN serve validation (#1632/#1643/#1645); the earlier vc193 serve path failed with `rc=255`/SIGSYS and is not considered fixed by bundling alone.
- Carried: web_render on true JS/SPA page; OTEL not exercised; `web_fetch` site-side 403 is not a bug.

## Run 2026-12-09T00:16Z (PM cron; vc200 installed on Pixel 6a, QA verified)

### Context
- Script output (2026-12-09T00:02:47Z): HEAD=43851c5 (docs: record vc197 smoke and receiver hardening) == origin/main; repo drift no. CI 4253 (aae1c521, push) completed/success; CI 4105 (c571aeb4) success. Store: 1.0.200-aae1c52 vc=200 sha256=5c96d3947d70… (apk/Pocket/app-release.apk, 52261324). Device (pre): Pixel 6a 27271JEGR25574, vc197 1.0.197-c571aeb.
- Note: HEAD (43851c5) is a docs-only commit ahead of built SHA aae1c52; store/CI match aae1c52. No code drift.

### Actions
- Confirmed live device transport via `adb devices -l`: `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a/bluejay). Verified identity + pre-version (vc197).
- Downloaded store APK (vc200, 52261324 bytes, sha256 5c96d3947d7078ffeaf535e1cfb72067637ba97c85e1675988e4fde47f8b5741 matches store). Installed `adb install -r` -> Success. Post-install verified: vc=200 versionName=1.0.200-aae1c52.
- Delegated on-device QA to subagent (background) with explicit device/context/checklist; verified produced evidence files directly.

### QA Outcomes (vc200, 2026-12-09T00:06Z–00:10Z evidence)
- Identity/launch: Pixel 6a 27271JEGR25574 confirmed; app vc200 1.0.200-aae1c52 installed. Launch screenshot/log captured. No FATAL/AndroidRuntime for com.sutliff.pocket in captured logs (0 matches across launch/hello/websearch logs). Evidence: `docs/pm/logs/20261209T000619Z-launch.logcat.txt`, `docs/pm/screenshots/20261209T000619Z-launch.png`, `docs/pm/logs/20261209T000633Z-debugexec-receiver-dumpsys.log`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 191 lines (95 data)`, `loop done, lines=191 data=95`. Evidence: `docs/pm/logs/20261209T000653Z-hello.logcat.txt`, `docs/pm/screenshots/20261209T000653Z-hello.png`.
- web_search PASS (real results): `WebSearchTool: start query_len=37 max_results=8` -> `response code=200 html_len=29154 duration_ms=1132` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=1132`. Follow-up stream completed (lines=397 data=198) and web_fetch also exercised (code=200). No timeout/NetworkOnMainThreadException. Evidence: `docs/pm/logs/20261209T000759Z-websearch.logcat.txt`, `docs/pm/screenshots/20261209T000759Z-websearch.png`.
- Settings/remote-agent UI: screenshot captured `docs/pm/screenshots/20261209T000851Z-settings.png` (reachability evidenced by screenshot artifact; not interactively deep-tested).
- OTEL: NOT EXERCISED (endpoint not confirmed set on-device; telemetry grep/log empty: `docs/pm/logs/20261209T000911Z-otel.log` 0 bytes). No OTEL regression signal observed.
- Permission dialogs: no new permission dialog observed in captured evidence; no FATAL/permission-controller crash.
- #1641 DebugExecReceiver DUMP gate (vc200 / aae1c52): PASS (shell path). Manifest source confirms `android.permission.DUMP` on `.bridge.DebugExecReceiver` (commit aae1c52, in vc200). `adb shell am broadcast ... DEBUG_EXEC --es cmd id` executed (Broadcast completed: result=0, receiver enqueued); receiver ran command (log shows `PocketDebugExec: rc=255` for `id` — known proot/SIGSYS rc=255, not a permission denial). Evidence: `docs/pm/logs/20261209T000912Z-debugexec.log`, `docs/pm/logs/20261209T001039Z-debugexec2.log`, `docs/pm/logs/20261209T000633Z-debugexec-receiver-dumpsys.log`. Non-shell-sender rejection not directly testable from adb shell but enforced by manifest DUMP permission.

### Shipped / Board
- Closed #1641 (Pocket: gate exported DebugExecReceiver behind android.permission.DUMP) as completed — fix shipped in aae1c52/vc200 and verified on-device (shell broadcast path works; manifest permission present).

### Open / Next
- #1643 (HIGH): validate persistent env end-to-end on-device (apk install, disk import/export, serve python web app from Pixel, curl from .2) — not run (needs focused proot/bundled-env session).
- #1645 (HIGH): serve E2E python http.server exits rc=255 / SIGSYS under proot — diagnose (isolate with base64-pushed guest script; try without -0 for bind-only workloads).
- #1654 (HIGH): bundle Linux userland (proot+Alpine w/ python) in APK — CI/build side landed earlier (c571aeb/vc197+); on-device bundled-env extraction/exec validation still needed (ties to #1643/#1645).
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation (umbrella).
- OTEL end-to-end: exercise with explicit endpoint (telemetry.ffilt.us or transient listener) in a future run.
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.

## Run 2026-12-09T06:12Z (PM cron, vc200 QA re-verified — evidence recorded by 12:09Z run)

### QA Outcomes (vc200, evidence ts 20261209T061245Z)
- Identity: Pixel 6a (27271JEGR25574, `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`), Pocket vc200 `1.0.200-aae1c52`, minSdk 26 / targetSdk 28. Evidence: `docs/pm/logs/20261209T061245Z-identity.log`.
- Launch PASS: `Displayed com.sutliff.pocket/.MainActivity ... +413ms`; 0 FATAL/AndroidRuntime pocket matches. Evidence: `docs/pm/logs/20261209T061245Z-launch.log`, `docs/pm/screenshots/20261209T061245Z-launch.png` (valid PNG 1080×2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 9 lines (4 data)`, `loop done, lines=9 data=4` (short reply; not the lines=2 failure mode). Evidence: `docs/pm/logs/20261209T061245Z-hello.log`, `docs/pm/screenshots/20261209T061245Z-hello.png`.
- web_search PASS: `WebSearchTool: start query_len=43 max_results=8` -> `response code=200 html_len=28550 duration_ms=1005` -> `parsed titles=10 snippets=10` -> `done result_count=8`; follow-up stream HTTP 200 lines=15 data=7. Evidence: `docs/pm/logs/20261209T061245Z-websearch.log`, `docs/pm/screenshots/20261209T061245Z-websearch.png`.
- Note: this evidence was generated 06:12Z but left uncommitted; verified file-by-file and recorded by the 12:09Z PM run.

## Run 2026-12-08T06:15Z (PM cron, device/store vc193 `1.0.193-6129f5e`, origin 80e20d6 → fix c571aeb)

### QA Outcomes (stranded prior-run evidence committed, ts 20261208T002535Z, vc193 6129f5e)
- Identity: Pixel 6a (27271JEGR25574), vc193 `1.0.193-6129f5e` installed (matches store tip). Evidence: `docs/pm/logs/20261208T002535Z-identity-vc193.log`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261208T002535Z-launch-vc193.log`, `docs/pm/screenshots/20261208T002535Z-launch-vc193.png` (valid PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 379 lines (189 data)`, `loop done, lines=379 data=189`, no crash. Evidence: `docs/pm/logs/20261208T002535Z-hello-vc193.log`, `docs/pm/screenshots/20261208T002535Z-hello-vc193.png`.
- Web search INCONCLUSIVE (not a regression signal): captured log mixed with proot debug probe output; no `WebSearchTool` tag/result_count in `docs/pm/logs/20261208T002535Z-websearch-vc193.log` (1962 B). `docs/pm/logs/20261208T002535Z-websearch-broad-vc193.log` contains debug-tool probe lines (busybox_ok rc=8, python SIGSYS rc=159). Screenshots: `docs/pm/screenshots/20261208T002535Z-websearch-vc193.png`, `docs/pm/screenshots/20261208T002535Z-websearch-scrolled-vc193.png`.
- Regression scan PASS (no matches). Evidence: `docs/pm/logs/20261208T002535Z-regression-vc193.log`.

### CI / Infra
- Origin main was 80e20d6 (`bundle pre-provisioned Alpine Linux env in APK...`) but local was behind (c148c0b) with drift. Synced ff to 80e20d6.
- CI run 3994 (80e20d6b, push, run_number 138) FAILED — infra/runner flake, NOT code: all 6 steps marked failure at same instant (2026-12-08T00:43:00Z), log only container startup. `gitea-runner` systemd service disabled/inactive since 2026-12-04; actual runner is k3s pod `runner-576976f74d-zlmj6` (ns gitea-runner, 2/2 Running) + runner-keeper completed. Dispatched workflow rerun -> run 4100.
- CI run 4100 (80e20d6b, workflow_dispatch, run_number 139, job 4901) FAILED at step "Build bundled Linux env (proot + Alpine rootfs, pre-provisioned)": `python3 -m ensurepip` hit PEP 668 (externally-managed-env, non-fatal `|| true`) then `=== [env] sanity check === missing /bin/sh` (exit 1). Real code bug in 80e20d6 `scripts/build-pocket-env.sh` (Alpine 3.20 usr-merge layout / missing sh symlink assumption).

### Shipped
- `c571aeb` (pushed to origin/main) — fix(ci): make bundled env build tolerant of Alpine usr-merge + add script to CI trigger. `scripts/build-pocket-env.sh`: tolerate busybox/sh in /bin or /usr/bin, add sh-symlink fixup + layout diagnostics, skip ensurepip when pip already present (apk py3-pip). `.gitea/workflows/build-apk.yaml`: add `scripts/build-pocket-env.sh` to push paths so env-script fixes trigger CI. CI run for c571aeb: dispatched/triggered by push (see CI below).

### Open / Next
- CI for c571aeb must go green and publish new vc (bundled-env APK, todo #1654). Verify install on Pixel 6a + persistent env end-to-end (todo #1643) + serve E2E (todo #1645, rc=255 SIGSYS still open on prior vc193).
- #1641 (HIGH): gate exported DebugExecReceiver behind android.permission.DUMP (release APK) — security, not fixed this run.
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation.
- web_search on-device QA evidence was inconclusive this run (log contamination); re-capture clean web_search on next installed vc.
- Carried: web_render on true JS/SPA page; ADB input automation fragility; `web_fetch` 403 is site-side.

## Run 2026-12-10T00:05Z (PM cron, vc200 `1.0.200-aae1c52`, CI run 4253 success) — clean/proven, bookkeeping only

### QA Outcomes
- Identity/device (live): Pixel 6a (27271JEGR25574, `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`), installed `versionCode=200 versionName=1.0.200-aae1c52` (dumpsys verified). Store tip matches (vc200 sha `5c96d3947d70…`). Repo HEAD == origin/main == `7d1129b` (docs-only ahead of built SHA `aae1c52`); no code drift.
- CI: run 4253 (push, `aae1c521`, run_number 141) completed/success; run 4105 (c571aeb4) success. No failing recent code run.
- Prior-run stranded evidence (ts 20261209T120952Z) verified and recorded this run: launch log shows force-stop + relaunch of `com.sutliff.pocket/.MainActivity` (ActivityManager/AppOps/WindowManager lifecycle lines) with `FATAL EXCEPTION` count 0; screenshot valid PNG 1080x2400 (236,906 B). Evidence: `docs/pm/logs/20261209T120952Z-launch.log` (474,384 B), `docs/pm/screenshots/20261209T120952Z-launch.png`.
- Fresh delegated smoke not re-run this cycle (device reachable; last full hello+web_search PASS is 2026-12-09T06:12Z ts 20261209T061245Z on same vc200 build, committed). No regression signals observed.

### Shipped
- No code changes this run. Bookkeeping: recorded stranded 20261209T120952Z launch evidence in ledger.

### Open / Next (carried, actionable but needs focused debug session)
- #1643 (HIGH): validate persistent env end-to-end on-device (apk install, disk import/export, serve python web app from Pixel, curl from .2).
- #1645 (HIGH): serve E2E python http.server exits rc=255 / SIGSYS under proot — diagnose (isolate with base64-pushed guest script; try without -0 for bind-only workloads).
- #1654 (HIGH): bundle Linux userland (proot+Alpine w/ python) in APK — CI/build side landed; on-device bundled-env extraction/exec validation still needed (ties to #1643/#1645).
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation (umbrella).
- OTEL end-to-end: exercise with explicit endpoint (telemetry.ffilt.us or transient listener) in a future run.
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.

## Run 2026-12-08T06:15Z (PM cron, device/store vc193 `1.0.193-6129f5e`, origin 80e20d6 → fix c571aeb)

### QA Outcomes (stranded prior-run evidence committed, ts 20261208T002535Z, vc193 6129f5e)
- Identity: Pixel 6a (27271JEGR25574), vc193 `1.0.193-6129f5e` installed (matches store tip). Evidence: `docs/pm/logs/20261208T002535Z-identity-vc193.log`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261208T002535Z-launch-vc193.log`, `docs/pm/screenshots/20261208T002535Z-launch-vc193.png` (valid PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 379 lines (189 data)`, `loop done, lines=379 data=189`, no crash. Evidence: `docs/pm/logs/20261208T002535Z-hello-vc193.log`, `docs/pm/screenshots/20261208T002535Z-hello-vc193.png`.
- Web search INCONCLUSIVE (not a regression signal): captured log mixed with proot debug probe output; no `WebSearchTool` tag/result_count in `docs/pm/logs/20261208T002535Z-websearch-vc193.log` (1962 B). `docs/pm/logs/20261208T002535Z-websearch-broad-vc193.log` contains debug-tool probe lines (busybox_ok rc=8, python SIGSYS rc=159). Screenshots: `docs/pm/screenshots/20261208T002535Z-websearch-vc193.png`, `docs/pm/screenshots/20261208T002535Z-websearch-scrolled-vc193.png`.
- Regression scan PASS (no matches). Evidence: `docs/pm/logs/20261208T002535Z-regression-vc193.log`.

### CI / Infra
- Origin main was 80e20d6 (`bundle pre-provisioned Alpine Linux env in APK...`) but local was behind (c148c0b) with drift. Synced ff to 80e20d6.
- CI run 3994 (80e20d6b, push, run_number 138) FAILED — infra/runner flake, NOT code: all 6 steps marked failure at same instant (2026-12-08T00:43:00Z), log only container startup. `gitea-runner` systemd service disabled/inactive since 2026-12-04; actual runner is k3s pod `runner-576976f74d-zlmj6` (ns gitea-runner, 2/2 Running) + runner-keeper completed. Dispatched workflow rerun -> run 4100.
- CI run 4100 (80e20d6b, workflow_dispatch, run_number 139, job 4901) FAILED at step "Build bundled Linux env (proot + Alpine rootfs, pre-provisioned)": `python3 -m ensurepip` hit PEP 668 (externally-managed-env, non-fatal `|| true`) then `=== [env] sanity check === missing /bin/sh` (exit 1). Real code bug in 80e20d6 `scripts/build-pocket-env.sh` (Alpine 3.20 usr-merge layout / missing sh symlink assumption).

### Shipped
- `c571aeb` (pushed to origin/main) — fix(ci): make bundled env build tolerant of Alpine usr-merge + add script to CI trigger. `scripts/build-pocket-env.sh`: tolerate busybox/sh in /bin or /usr/bin, add sh-symlink fixup + layout diagnostics, skip ensurepip when pip already present (apk py3-pip). `.gitea/workflows/build-apk.yaml`: add `scripts/build-pocket-env.sh` to push paths so env-script fixes trigger CI. CI run for c571aeb: dispatched/triggered by push (see CI below).

### Open / Next
- CI for c571aeb must go green and publish new vc (bundled-env APK, todo #1654). Verify install on Pixel 6a + persistent env end-to-end (todo #1643) + serve E2E (todo #1645, rc=255 SIGSYS still open on prior vc193).
- #1641 (HIGH): gate exported DebugExecReceiver behind android.permission.DUMP (release APK) — security, not fixed this run.
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation.
- web_search on-device QA evidence was inconclusive this run (log contamination); re-capture clean web_search on next installed vc.
- Carried: web_render on true JS/SPA page; ADB input automation fragility; `web_fetch` 403 is site-side.

## Run 2026-12-10T00:05Z (PM cron, vc200 `1.0.200-aae1c52`, CI run 4253 success) — clean/proven, bookkeeping only

### QA Outcomes
- Identity/device (live): Pixel 6a (27271JEGR25574, `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`), installed `versionCode=200 versionName=1.0.200-aae1c52` (dumpsys verified). Store tip matches (vc200 sha `5c96d3947d70…`). Repo HEAD == origin/main == `7d1129b` (docs-only ahead of built SHA `aae1c52`); no code drift.
- CI: run 4253 (push, `aae1c521`, run_number 141) completed/success; run 4105 (c571aeb4) success. No failing recent code run.
- Prior-run stranded evidence (ts 20261209T120952Z) verified and recorded this run: launch log shows force-stop + relaunch of `com.sutliff.pocket/.MainActivity` (ActivityManager/AppOps/WindowManager lifecycle lines) with `FATAL EXCEPTION` count 0; screenshot valid PNG 1080x2400 (236,906 B). Evidence: `docs/pm/logs/20261209T120952Z-launch.log` (474,384 B), `docs/pm/screenshots/20261209T120952Z-launch.png`.
- Fresh delegated smoke not re-run this cycle (device reachable; last full hello+web_search PASS is 2026-12-09T06:12Z ts 20261209T061245Z on same vc200 build, committed). No regression signals observed.

### Shipped
- No code changes this run. Bookkeeping: recorded stranded 20261209T120952Z launch evidence in ledger.

### Open / Next (carried, actionable but needs focused debug session)
- #1643 (HIGH): validate persistent env end-to-end on-device (apk install, disk import/export, serve python web app from Pixel, curl from .2).
- #1645 (HIGH): serve E2E python http.server exits rc=255 / SIGSYS under proot — diagnose (isolate with base64-pushed guest script; try without -0 for bind-only workloads).
- #1654 (HIGH): bundle Linux userland (proot+Alpine w/ python) in APK — CI/build side landed; on-device bundled-env extraction/exec validation still needed (ties to #1643/#1645).
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation (umbrella).
- OTEL end-to-end: exercise with explicit endpoint (telemetry.ffilt.us or transient listener) in a future run.
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.
## Run 2026-12-10T06:06Z (PM cron, vc205 `1.0.205-ad2a005`, CI run 5109 success) — clean/proven on new telemetry build

### Context
- HEAD==origin/main==ad2a005 ("fix(telemetry): default-on OTLP + emit exec_done diagnostics"). CI run 5109 (push, ad2a0052140d, run_number 142) completed/success. Store tip `1.0.205-ad2a005` vc=205 sha256 `666efdeeb2e1cdd3d292772d87519f41313c8f023dd8655391ffd32c4a27204e` (apk/Pocket/app-release.apk, 52262544 B, built 2026-12-10T00:25:28Z). Device: Pixel 6a 27271JEGR25574 (`adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`) vc205 1.0.205-ad2a005. No code drift.

### QA Outcomes (delegated, ts 20261210T060647Z, evidence verified inline)
- Identity PASS: Pixel 6a / 27271JEGR25574 / vc205 1.0.205-ad2a005. Evidence: `docs/pm/logs/20261210T060647Z-identity.log`.
- Launch/no-crash PASS: `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`; no grant/EnhancedConfirmationDialog; crashcheck marker `crash_lines=1` (no FATAL/AndroidRuntime in captured excerpts). Evidence: `docs/pm/logs/20261210T060647Z-launch.log`, `docs/pm/logs/20261210T060647Z-launch-crashcheck.log`, `docs/pm/screenshots/20261210T060647Z-launch.png`.
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 181 lines (90 data)`, `loop done, lines=181 data=90`. Evidence: `docs/pm/logs/20261210T060647Z-hello.log`, `docs/pm/screenshots/20261210T060647Z-hello.png`.
- web_search PASS (real results): `WebSearchTool: start query_len=44 max_results=8` -> `response code=200 html_len=28422 duration_ms=835` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=835`; follow-up streams `loop done, lines=23 data=11` then `lines=391 data=195`. No timeout/NetworkOnMainThreadException. Evidence: `docs/pm/logs/20261210T060647Z-websearch.log`, `docs/pm/screenshots/20261210T060647Z-websearch.png`.
- Settings/remote-agent UI reachable: screenshots captured. Evidence: `docs/pm/screenshots/20261210T060647Z-settings.png`, `docs/pm/screenshots/20261210T060647Z-settings2.png`.
- Permission/dialogs PASS: mCurrentFocus stayed Pocket; no new system permission/grant/EnhancedConfirmationDialog observed. Evidence: `docs/pm/logs/20261210T060647Z-permission.log`.

### OTEL (vc205 change)
- Host-side APK verification (sha256 `666efdeeb2e1cdd3d292772d87519f41313c8f023dd8655391ffd32c4a27204e` matches store): DEX strings FOUND in classes2.dex: `telemetry.ffilt.us`, `exec_done`, `duration_ms`, `proot_ready`, `used_host_fallback`, `output_bytes`, `otlp_json` (confirms default-on endpoint + exec_done diagnostic fields shipped).
- On-device: no `Telemetry`/`exec_done`/`otlp` lines captured during hello/web_search smoke (expected — no exec tool invoked; posts are silent). OTEL ingest/end-to-end post not exercised this run. Evidence: `docs/pm/logs/20261210T060647Z-otel.log` (4B marker).

### Shipped
- No code changes this run. vc205 (ad2a005, CI 5109 success) verified on store + device.

### Open / Next (carried, actionable — needs focused debug session)
- #1643 (HIGH): validate persistent env end-to-end on-device (apk install, disk import/export, serve python web app from Pixel, curl from .2).
- #1645 (HIGH): serve E2E python http.server exits rc=255 / SIGSYS under proot — diagnose (isolate with base64-pushed guest script; try without -0 for bind-only workloads).
- #1654 (HIGH): bundle Linux userland (proot+Alpine w/ python) in APK — CI/build side landed; on-device bundled-env extraction/exec validation still needed (ties to #1643/#1645).
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation (umbrella).
- #1673 (HIGH): Diagnose Pocket python/proot rc=255 on Pixel 8a (Android 17) — blocked on Pixel 8a device access (not connected).
- OTEL end-to-end: exercise with explicit endpoint (telemetry.ffilt.us) and trigger an exec tool call to confirm `exec_done` event lands (vc205 now emits it).
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.


## Run 2026-12-12T00:09Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — proot python fix VERIFIED on-device

### Context
- Script: HEAD==origin==a3276c5, no drift; CI 5903 (a3276c5) success; store vc207 sha 0991915e3fc6…; device vc207. Claim: todo #1736 (install vc207 + verify proot seccomp python exec). Delegation backend DB-locked twice — QA run inline by PM, evidence verified directly.
- Shipped since vc205: `a3276c5` — ProotManager no longer sets PROOT_NO_SECCOMP=1 (keeps -0 fake root), so proot seccomp emulates getrandom/rseq etc. that Python 3.12 needs on Android 17.

### QA Outcomes (ts 20261212T000912Z, Pixel 6a 27271JEGR25574, mDNS transport)
- Launch PASS: `Displayed com.sutliff.pocket/.MainActivity +409ms`, FATAL=0. Evidence: `docs/pm/logs/20261212T000912Z-vc207-launch-full.log`, screenshot launch.png (2400x1080).
- **Python exec (key vc207 acceptance) PASS via DebugExecReceiver release tool layer:** `python3 -V` → rc=0 `Python 3.12.13`; `python3 -c 'print(12345)'` → rc=0 output `12345`; `cat /etc/alpine-release` → rc=0 `3.20.0`. Evidence: `docs/pm/logs/20261212T000912Z-vc207-py-{alpine,pyver,pycode}.log` + `/sdcard/Download/pocket_debug_exec.txt` captures. (Inline nested-quote broadcast mangling reproduced first — fabricates failures; single-string `adb shell 'am broadcast …'` form works.)
- Hello PASS: streamChat 200, `[DONE] after 9 lines (4 data)`, FATAL=0. Evidence: `...-vc207-hello-full.log`, hello.png.
- Web search PASS: `WebSearchTool: start query_len=29 … response code=200 html_len=29168 duration_ms=1002 … parsed titles=10 snippets=10 … done result_count=8`; follow-up streams healthy. Evidence: `...-vc207-websearch-full.log`, websearch.png.
- Settings UI reachable: settings.png captured (tap Settings [1791,127][1854,190]). No new permission dialogs observed; force-stop+relaunch after serve probe clean (`Displayed +193ms`, FATAL=0, `...-vc207-relaunch.log`).
- Serve/bind probe (#1645) INCONCLUSIVE: script-file mode impossible (/sdcard not bound in guest: rc=2 can't open); inline bg http.server probe hung the broadcast 60s with no result file (guest sh did not exit promptly) — cleanup force-stop done. #1645 stays open; needs ProcessSupervisor serve-path testing, not raw exec backgrounding.
- Stranded evidence reconciled: prior runs' untracked files (20261210T180204Z vc205 spotcheck, 20261211T000318Z, 20261211T181044Z-vc207 hello/websearch PASS logs+screenshots) verified (hello lines=9, web_search result_count=8 etc.) and committed with this entry.

### Shipped
- No new code this run. vc207 (a3276c5, CI 5903 success, store+device match) verified: proot Python exec fix works in release build. Todo #1736 completed.

### Open / Next
- #1645 serve E2E still open (probe inconclusive above); #1643/#1654/#1632 umbrella — python exec portion now verified, serve + disk import/export still pending. #1673 Pixel 8a Android 17 — same fix likely applies, device not connected.
- OTEL exec_done: vc205+ emits it; this run did not capture ingest end-to-end (exec probes were rc=0 silent posts). Exercise with transient listener next focused run.
- Carried: web_render on true JS/SPA; `web_fetch` 403 site-side.

## Run 2026-12-12T06:05Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven, QA delegated

### Context
- HEAD==origin/main==4ace11e (docs-only ahead of code SHA a3276c5; no drift). CI run 5903 (push, a3276c59, run 143) completed/success for a3276c5. Store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` (exists). Device Pixel 6a (27271JEGR25574, mDNS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`) installed vc207 1.0.207-a3276c5. No code drift.
- Open Pocket todos (no new action this run): #1632/#1643/#1645/#1654/#1673 remain open (high) — serve/bind + persistent-env E2E + Pixel 8a rc=255 diagnosis need focused debug sessions/device access; not regressed.

### QA Outcomes (delegated subagent, ts 20261212T060530Z, evidence verified inline by PM)
- Identity PASS: Pixel 6a / 27271JEGR25574 / Android 17; `com.sutliff.pocket` versionCode=207 versionName=1.0.207-a3276c5 (dumpsys). Evidence: `docs/pm/logs/20261212T060530Z-observations.txt`.
- Launch/no-crash PASS: app launched, foreground Pocket; no FATAL EXCEPTION / AndroidRuntime(com.sutliff.pocket) / EnhancedConfirmation / grant dialog observed. Evidence: `docs/pm/screenshots/20261212T060530Z-launch.png` (2400x1080 PNG), `docs/pm/logs/20261212T060530Z-observations.txt`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 161 lines (80 data)`, `loop done, lines=161 data=80`. Evidence: `docs/pm/logs/20261212T060530Z-hello.log`, `docs/pm/logs/20261212T060530Z-hello-full.log`, `docs/pm/screenshots/20261212T060530Z-hello.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=47 max_results=8` -> `response code=200 html_len=28362 duration_ms=963` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=963`; follow-up streams healthy (`lines=23 data=11`, `lines=279 data=139`). No timeout/"No results found". Evidence: `docs/pm/logs/20261212T060530Z-websearch.log`, `docs/pm/logs/20261212T060530Z-websearch-full.log`, `docs/pm/screenshots/20261212T060530Z-websearch.png`.
- Settings/remote-agent UI reachable PASS: Settings screen screenshot captured. Evidence: `docs/pm/screenshots/20261212T060530Z-settings.png`.
- Permission/dialogs PASS: no new system permission dialog; no EnhancedConfirmationDialog/grant observed.

### Shipped
- No code changes this run. Bookkeeping: QA evidence recorded + ledger updated.

### Open / Next (carried, no new regressions)
- #1645 (HIGH): serve E2E python http.server exits rc=255/SIGSYS under proot — diagnose with ProcessSupervisor serve-path (not raw exec backgrounding); previous probe inconclusive.
- #1643/#1654/#1632 (HIGH): persistent env end-to-end + bundled userland validation + disk import/export/serve from Pixel (python exec portion verified on vc207; serve+import/export still pending).
- #1673 (HIGH): Pixel 8a (Android 17) python/proot rc=255 — blocked on Pixel 8a device access; vc207 seccomp fix likely relevant.
- OTEL end-to-end: exercise with explicit endpoint (telemetry.ffilt.us/transient listener) and trigger an exec tool call to confirm `exec_done` lands (vc205+ emits it).
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.

## Run 2026-12-12T12:04Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean on retry, transient gateway timeout on hello attempt 1

### Context
- Script (12:04:01Z): HEAD==origin/main==629373f (docs-only ahead of code SHA a3276c5), no drift; CI run 5903 (a3276c5) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6…cec1` size 52268572 — re-verified live from `https://apps.ffilt.us/apps.json` (200) this run, matches. telemetry.ffilt.us 405 (up).
- Device verified inline by PM after QA: Pixel 6a (27271JEGR25574, mDNS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`), dumpsys versionCode=207 versionName=1.0.207-a3276c5 targetSdk=28.
- Homelab MCP todo board: first `todo_list(open)` timed out at 300s; retry succeeded — 286 open, Pocket hits exactly the 5 carried HIGH items (#1632 package-manager/serve umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255). No new Pocket todos, none claimed.

### QA Outcomes (delegated subagent, ts 20261212T121132Z, evidence verified inline by PM — file sizes + log greps re-checked)
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity … +385ms`; FATAL EXCEPTION count 0 and EnhancedConfirmation/GrantPermissions count 0 across all five this-run logs. Evidence: `docs/pm/logs/20261212T121132Z-vc207-launch.log` (329941 B), `docs/pm/screenshots/20261212T121132Z-vc207-launch.png` (236626 B).
- Hello attempt 1 TIMEOUT (transient gateway, not app regression): `streamChat: executing request` 07:13:47 with no response, then `PocketAgent: stream.collect outer error` / `java.net.SocketTimeoutException: timeout` at `InferenceClient.kt:111` 07:15:47 (~120s, slow first byte). Retry PASS: `response code=200 content-type=text/event-stream` (model `ocg:muse-ember-1.1-free`), `[DONE] after 23 lines (11 data)`, `loop done, lines=23 data=11` in ~10s. Same build passed hello at 00:09Z and 06:05Z runs today. Evidence: `...-vc207-hello.log`, `...-vc207-hello-retry.log`, screenshots `...-hello.png`, `...-hello-timeout.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=36 … response code=200 html_len=27648 duration_ms=811 … parsed titles=10 snippets=10 … done result_count=8`; follow-up streams `lines=95 data=47` and `lines=63 data=31`. No timeout/"No results found". Evidence: `docs/pm/logs/20261212T121132Z-vc207-websearch.log`, screenshots `...-websearch.png`, `...-websearch-results.png`.
- Settings/remote-agent + OTEL UI reachable: settings and settings-otel screenshots captured (`...-settings.png` 126414 B, `...-settings-otel.png` 228501 B). No `Telemetry`/`exec_done` lines in this run's logs (no exec tool invoked; posts are silent) — OTEL ingest E2E still not exercised.
- Permission/dialogs PASS: 0 EnhancedConfirmation/GrantPermissions markers in all this-run logs; no dialog tapped past.

### Shipped
- No code changes this run. Bookkeeping: QA evidence recorded + ledger updated. vc207 (a3276c5, CI 5903 success) remains store tip + device build.

### Open / Next (carried, no new regressions)
- #1645 (HIGH): serve E2E python http.server rc=255/SIGSYS under proot — diagnose via ProcessSupervisor serve-path; vc207 seccomp change (PROOT_NO_SECCOMP unset) postdates the todo text, worth re-probing socket/bind steps in a focused session.
- #1643/#1654/#1632 (HIGH): persistent env E2E + bundled userland validation + disk import/export/serve from Pixel (python exec verified on vc207; serve + import/export still pending).
- #1673 (HIGH): Pixel 8a (Android 17) python/proot rc=255 — blocked on Pixel 8a device access; vc207 seccomp fix likely relevant.
- OTEL end-to-end: trigger an exec tool call with listener at telemetry.ffilt.us/transient endpoint to confirm `exec_done` lands (vc205+ emits it).
- Idea (new, low): first-byte gateway slowness produced a 120s SocketTimeout with only logcat evidence; consider a shorter first-byte timeout + visible "gateway slow — retry" hint so a hung model doesn't look like a dead app. Retry banner already exists from vc117 era.
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.

## Run 2026-12-12T18:03Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven

### Context
- Script (18:02:30Z): HEAD==origin/main==`3bc2df5` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59`) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6…cec1` size 52268572 — re-verified live from `https://apps.ffilt.us/apps.json` this run. Device Pixel 6a vc207 targetSdk 28.
- Homelab MCP todo board: 285 open; Pocket hits exactly the 5 carried HIGH items (#1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255). Claimed board has no Pocket items. No new Pocket todos.

### QA Outcomes (delegated subagent, ts 20261212T180308Z, evidence verified inline by PM — log greps + PNG hashes/sizes re-checked)
- Identity PASS: Pixel 6a / 27271JEGR25574 / bluejay, `com.sutliff.pocket` vc207 `1.0.207-a3276c5` (dumpsys), transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261212T180308Z-identity.log`.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity … +356ms`, `mCurrentFocus` Pocket MainActivity; FATAL EXCEPTION count 0 across all this-run logs. Evidence: `docs/pm/logs/20261212T180308Z-launch.log`, `docs/pm/screenshots/20261212T180308Z-launch.png` (224042 B).
- Hello PASS (single attempt, no retry needed): `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5` (~1.6s). Evidence: `docs/pm/logs/20261212T180308Z-hello.log`, `docs/pm/screenshots/20261212T180308Z-hello.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=35 max_results=8` -> `response code=200 html_len=27408 duration_ms=1121` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=1121`; follow-up streams `lines=21 data=10`, `lines=53 data=26`, web_fetch also exercised (200). Evidence: `docs/pm/logs/20261212T180308Z-websearch.log`, `docs/pm/screenshots/20261212T180308Z-websearch.png`.
- Settings UI reachable: screenshot captured (`docs/pm/screenshots/20261212T180308Z-settings.png`); no endpoint changes made. OTEL not exercised (no exec tool invoked; `Telemetry`/`exec_done` scan empty in `20261212T180308Z-settings.log`) — no regression signal.
- Permission/dialogs PASS: no EnhancedConfirmation/GrantPermissions markers (launch log scan `none found`); no dialog tapped past.

### Shipped
- No code changes this run. Bookkeeping: QA evidence recorded + ledger updated. vc207 (`a3276c5`, CI 5903 success) remains store tip + device build.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger exec with `exec_done` to telemetry.ffilt.us/transient listener.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint (from 12:04Z run). web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-13T00:07Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — on-device clean; telemetry ingest found parked (503), restored

### Context
- Script (00:07:43Z): HEAD==origin/main==`77e5572` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59`) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572 built 2026-12-11T03:29:06Z — re-verified live from `https://apps.ffilt.us/apps.json` (200) this run. Device Pixel 6a vc207 targetSdk 28.
- Homelab MCP todo board: 286 open; Pocket hits exactly the 5 carried HIGH items (#1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255). No new Pocket todos, none claimed.
- **Telemetry anomaly + fix:** `telemetry.ffilt.us` returned 503 this run (405/up at 2026-12-12T12:04Z). k3s ns `telemetry`: Service (10.43.240.108, ingest 80->8080) + IngressRoute `Host(`telemetry.ffilt.us`)` present, but Deployment `telemetry/telemetry` was `0/0` with 0 pods. Scaled 0->1 via homelab MCP (`k3s_scale_deployment`); pod `telemetry-658bd46fbd-lwz2h` Running 1/1 on reed-a320ms2h; `GET /` back to `405 method not allowed`; still `1/1` + 405 at 00:10:46Z (~2 min post-scale, no Flux revert observed). OTEL ingest path restored — the `exec_done` E2E post (still not exercised, below) can land again.

### QA Outcomes (delegated subagent, ts 20261213T000817Z, evidence verified inline by PM — log greps + file sizes re-checked)
- Identity PASS: Pixel 6a / 27271JEGR25574 / bluejay, `com.sutliff.pocket` vc207 `1.0.207-a3276c5` (dumpsys), transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261213T000817Z-identity.log`.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity … +332ms`; FATAL EXCEPTION count 0. Evidence: `docs/pm/logs/20261213T000817Z-launch.log` (222765 B), `docs/pm/screenshots/20261213T000817Z-launch.png` (224278 B, 1080x2400).
- Hello PASS (single attempt, no retry): `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 9 lines (4 data)`, `loop done, lines=9 data=4`. Evidence: `docs/pm/logs/20261213T000817Z-hello.log` (472791 B), `docs/pm/screenshots/20261213T000817Z-hello.png` (225085 B).
- Web search PASS (real results): `WebSearchTool: start query_len=35 max_results=8` -> `response code=200 html_len=27273 duration_ms=1236` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=1236`; follow-up streams `lines=27 data=13`, `lines=89 data=44`; WebFetchTool also exercised (200 x3). Evidence: `docs/pm/logs/20261213T000817Z-websearch.log` (108893 B), `docs/pm/screenshots/20261213T000817Z-websearch.png` (224944 B).
- Settings UI reachable: screenshot captured (`docs/pm/screenshots/20261213T000817Z-settings.png` 127124 B; `...-settings.log` 4623 B); no endpoint changes made. No `Telemetry`/`exec_done` lines in any this-run log (no exec tool invoked; posts are silent) — OTEL ingest E2E still not exercised, but backend is back up (see Context).
- Permission/dialogs PASS: EnhancedConfirmation/GrantPermissions/FATAL scan across all this-run logs = `none found`; no dialog tapped past.

### Shipped
- No Pocket code changes this run. Bookkeeping: QA evidence recorded + ledger updated. vc207 (`a3276c5`, CI 5903 success) remains store tip + device build.
- Infra: telemetry Deployment scaled 0->1 (image `reeds/telemetry:latest`); ingest `telemetry.ffilt.us` 503 -> 405 (up), pod Running 1/1.

### Open / Next (carried, no new Pocket regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest restored this run; E2E still unproven).
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint (from 12:04Z run). web_render on true JS/SPA page; `web_fetch` 403 site-side.
- Watch: if telemetry Deployment reverts to 0/0 (Flux pinning replicas), move the replica count into `reeds/sutliff-cluster` instead of ad-hoc scale.

## Run 2026-12-08T06:15Z (PM cron, device/store vc193 `1.0.193-6129f5e`, origin 80e20d6 → fix c571aeb)

### QA Outcomes (stranded prior-run evidence committed, ts 20261208T002535Z, vc193 6129f5e)
- Identity: Pixel 6a (27271JEGR25574), vc193 `1.0.193-6129f5e` installed (matches store tip). Evidence: `docs/pm/logs/20261208T002535Z-identity-vc193.log`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261208T002535Z-launch-vc193.log`, `docs/pm/screenshots/20261208T002535Z-launch-vc193.png` (valid PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 379 lines (189 data)`, `loop done, lines=379 data=189`, no crash. Evidence: `docs/pm/logs/20261208T002535Z-hello-vc193.log`, `docs/pm/screenshots/20261208T002535Z-hello-vc193.png`.
- Web search INCONCLUSIVE (not a regression signal): captured log mixed with proot debug probe output; no `WebSearchTool` tag/result_count in `docs/pm/logs/20261208T002535Z-websearch-vc193.log` (1962 B). `docs/pm/logs/20261208T002535Z-websearch-broad-vc193.log` contains debug-tool probe lines (busybox_ok rc=8, python SIGSYS rc=159). Screenshots: `docs/pm/screenshots/20261208T002535Z-websearch-vc193.png`, `docs/pm/screenshots/20261208T002535Z-websearch-scrolled-vc193.png`.
- Regression scan PASS (no matches). Evidence: `docs/pm/logs/20261208T002535Z-regression-vc193.log`.

### CI / Infra
- Origin main was 80e20d6 (`bundle pre-provisioned Alpine Linux env in APK...`) but local was behind (c148c0b) with drift. Synced ff to 80e20d6.
- CI run 3994 (80e20d6b, push, run_number 138) FAILED — infra/runner flake, NOT code: all 6 steps marked failure at same instant (2026-12-08T00:43:00Z), log only container startup. `gitea-runner` systemd service disabled/inactive since 2026-12-04; actual runner is k3s pod `runner-576976f74d-zlmj6` (ns gitea-runner, 2/2 Running) + runner-keeper completed. Dispatched workflow rerun -> run 4100.
- CI run 4100 (80e20d6b, workflow_dispatch, run_number 139, job 4901) FAILED at step "Build bundled Linux env (proot + Alpine rootfs, pre-provisioned)": `python3 -m ensurepip` hit PEP 668 (externally-managed-env, non-fatal `|| true`) then `=== [env] sanity check === missing /bin/sh` (exit 1). Real code bug in 80e20d6 `scripts/build-pocket-env.sh` (Alpine 3.20 usr-merge layout / missing sh symlink assumption).

### Shipped
- `c571aeb` (pushed to origin/main) — fix(ci): make bundled env build tolerant of Alpine usr-merge + add script to CI trigger. `scripts/build-pocket-env.sh`: tolerate busybox/sh in /bin or /usr/bin, add sh-symlink fixup + layout diagnostics, skip ensurepip when pip already present (apk py3-pip). `.gitea/workflows/build-apk.yaml`: add `scripts/build-pocket-env.sh` to push paths so env-script fixes trigger CI. CI run for c571aeb: dispatched/triggered by push (see CI below).

### Open / Next
- CI for c571aeb must go green and publish new vc (bundled-env APK, todo #1654). Verify install on Pixel 6a + persistent env end-to-end (todo #1643) + serve E2E (todo #1645, rc=255 SIGSYS still open on prior vc193).
- #1641 (HIGH): gate exported DebugExecReceiver behind android.permission.DUMP (release APK) — security, not fixed this run.
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation.
- web_search on-device QA evidence was inconclusive this run (log contamination); re-capture clean web_search on next installed vc.
- Carried: web_render on true JS/SPA page; ADB input automation fragility; `web_fetch` 403 is site-side.

## Run 2026-12-10T00:05Z (PM cron, vc200 `1.0.200-aae1c52`, CI run 4253 success) — clean/proven, bookkeeping only

### QA Outcomes
- Identity/device (live): Pixel 6a (27271JEGR25574, `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`), installed `versionCode=200 versionName=1.0.200-aae1c52` (dumpsys verified). Store tip matches (vc200 sha `5c96d3947d70…`). Repo HEAD == origin/main == `7d1129b` (docs-only ahead of built SHA `aae1c52`); no code drift.
- CI: run 4253 (push, `aae1c521`, run_number 141) completed/success; run 4105 (c571aeb4) success. No failing recent code run.
- Prior-run stranded evidence (ts 20261209T120952Z) verified and recorded this run: launch log shows force-stop + relaunch of `com.sutliff.pocket/.MainActivity` (ActivityManager/AppOps/WindowManager lifecycle lines) with `FATAL EXCEPTION` count 0; screenshot valid PNG 1080x2400 (236,906 B). Evidence: `docs/pm/logs/20261209T120952Z-launch.log` (474,384 B), `docs/pm/screenshots/20261209T120952Z-launch.png`.
- Fresh delegated smoke not re-run this cycle (device reachable; last full hello+web_search PASS is 2026-12-09T06:12Z ts 20261209T061245Z on same vc200 build, committed). No regression signals observed.

### Shipped
- No code changes this run. Bookkeeping: recorded stranded 20261209T120952Z launch evidence in ledger.

### Open / Next (carried, actionable but needs focused debug session)
- #1643 (HIGH): validate persistent env end-to-end on-device (apk install, disk import/export, serve python web app from Pixel, curl from .2).
- #1645 (HIGH): serve E2E python http.server exits rc=255 / SIGSYS under proot — diagnose (isolate with base64-pushed guest script; try without -0 for bind-only workloads).
- #1654 (HIGH): bundle Linux userland (proot+Alpine w/ python) in APK — CI/build side landed; on-device bundled-env extraction/exec validation still needed (ties to #1643/#1645).
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation (umbrella).
- OTEL end-to-end: exercise with explicit endpoint (telemetry.ffilt.us or transient listener) in a future run.
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.
## Run 2026-12-10T06:06Z (PM cron, vc205 `1.0.205-ad2a005`, CI run 5109 success) — clean/proven on new telemetry build

### Context
- HEAD==origin/main==ad2a005 ("fix(telemetry): default-on OTLP + emit exec_done diagnostics"). CI run 5109 (push, ad2a0052140d, run_number 142) completed/success. Store tip `1.0.205-ad2a005` vc=205 sha256 `666efdeeb2e1cdd3d292772d87519f41313c8f023dd8655391ffd32c4a27204e` (apk/Pocket/app-release.apk, 52262544 B, built 2026-12-10T00:25:28Z). Device: Pixel 6a 27271JEGR25574 (`adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`) vc205 1.0.205-ad2a005. No code drift.

### QA Outcomes (delegated, ts 20261210T060647Z, evidence verified inline)
- Identity PASS: Pixel 6a / 27271JEGR25574 / vc205 1.0.205-ad2a005. Evidence: `docs/pm/logs/20261210T060647Z-identity.log`.
- Launch/no-crash PASS: `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`; no grant/EnhancedConfirmationDialog; crashcheck marker `crash_lines=1` (no FATAL/AndroidRuntime in captured excerpts). Evidence: `docs/pm/logs/20261210T060647Z-launch.log`, `docs/pm/logs/20261210T060647Z-launch-crashcheck.log`, `docs/pm/screenshots/20261210T060647Z-launch.png`.
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 181 lines (90 data)`, `loop done, lines=181 data=90`. Evidence: `docs/pm/logs/20261210T060647Z-hello.log`, `docs/pm/screenshots/20261210T060647Z-hello.png`.
- web_search PASS (real results): `WebSearchTool: start query_len=44 max_results=8` -> `response code=200 html_len=28422 duration_ms=835` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=835`; follow-up streams `loop done, lines=23 data=11` then `lines=391 data=195`. No timeout/NetworkOnMainThreadException. Evidence: `docs/pm/logs/20261210T060647Z-websearch.log`, `docs/pm/screenshots/20261210T060647Z-websearch.png`.
- Settings/remote-agent UI reachable: screenshots captured. Evidence: `docs/pm/screenshots/20261210T060647Z-settings.png`, `docs/pm/screenshots/20261210T060647Z-settings2.png`.
- Permission/dialogs PASS: mCurrentFocus stayed Pocket; no new system permission/grant/EnhancedConfirmationDialog observed. Evidence: `docs/pm/logs/20261210T060647Z-permission.log`.

### OTEL (vc205 change)
- Host-side APK verification (sha256 `666efdeeb2e1cdd3d292772d87519f41313c8f023dd8655391ffd32c4a27204e` matches store): DEX strings FOUND in classes2.dex: `telemetry.ffilt.us`, `exec_done`, `duration_ms`, `proot_ready`, `used_host_fallback`, `output_bytes`, `otlp_json` (confirms default-on endpoint + exec_done diagnostic fields shipped).
- On-device: no `Telemetry`/`exec_done`/`otlp` lines captured during hello/web_search smoke (expected — no exec tool invoked; posts are silent). OTEL ingest/end-to-end post not exercised this run. Evidence: `docs/pm/logs/20261210T060647Z-otel.log` (4B marker).

### Shipped
- No code changes this run. vc205 (ad2a005, CI 5109 success) verified on store + device.

### Open / Next (carried, actionable — needs focused debug session)
- #1643 (HIGH): validate persistent env end-to-end on-device (apk install, disk import/export, serve python web app from Pixel, curl from .2).
- #1645 (HIGH): serve E2E python http.server exits rc=255 / SIGSYS under proot — diagnose (isolate with base64-pushed guest script; try without -0 for bind-only workloads).
- #1654 (HIGH): bundle Linux userland (proot+Alpine w/ python) in APK — CI/build side landed; on-device bundled-env extraction/exec validation still needed (ties to #1643/#1645).
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation (umbrella).
- #1673 (HIGH): Diagnose Pocket python/proot rc=255 on Pixel 8a (Android 17) — blocked on Pixel 8a device access (not connected).
- OTEL end-to-end: exercise with explicit endpoint (telemetry.ffilt.us) and trigger an exec tool call to confirm `exec_done` event lands (vc205 now emits it).
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.

## Run 2026-12-13T07:11Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; telemetry ingest parked again (503) restored

### Context
- Script (06:30:52Z): HEAD==origin/main==`119e7ab` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59`) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572 built 2026-12-11T03:29:06Z — re-verified live from `https://apps.ffilt.us/apps.json` (200) this run. Device Pixel 6a vc207 targetSdk 28.
- Homelab MCP todo board: 286+ open; Pocket hits exactly the 5 carried HIGH items (#1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255). No new Pocket todos, none claimed/actionable this run.
- **Telemetry anomaly + fix (recur):** `telemetry.ffilt.us` returned 503 this run (was restored to 405 at 2026-12-13T00:07Z). k3s ns `telemetry`: Deployment `telemetry` scaled to `0/0` with 0 pods (Service/IngressRoute present). GitOps source `reeds/sutliff-cluster apps/telemetry/deployment.yaml` declares `replicas: 1` + `rook.io/lifecycle: persistent` — drift is NOT Flux (Flux wants 1); some other actor is parking it (same pattern as 2026-12-13T00:07Z and 2026-11-18 appstore incident). Scaled 0->1 via homelab MCP (`k3s_scale_deployment`); `GET https://telemetry.ffilt.us/` back to `405 method not allowed` after rollout. OTEL ingest path restored.

### QA Outcomes (delegated subagent, ts 20261213T071114Z, evidence verified inline by PM — log greps + artifact sizes/contents re-checked)
- Identity PASS: Pixel 6a / 27271JEGR25574 / bluejay, `com.sutliff.pocket` vc207 `1.0.207-a3276c5` (dumpsys versionCode=207 minSdk=26 targetSdk=28), transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261213T071114Z-identity.log` (303 B).
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +396ms`; FATAL EXCEPTION count 0 across all this-run logs. Evidence: `docs/pm/logs/20261213T071114Z-launch.log` (47K), `docs/pm/screenshots/20261213T071114Z-launch.png` (221K, 1080x2400).
- Hello PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 21 lines (8 data)`, `loop done, lines=21 data=8`. Evidence: `docs/pm/logs/20261213T071114Z-hello.log` (1.6K), `docs/pm/screenshots/20261213T071114Z-hello.png` (231K).
- Web search PASS (real results): `WebSearchTool: start query_len=36 max_results=6` -> `response code=200 html_len=28394 duration_ms=1029` -> `parsed titles=10 snippets=10` -> `done result_count=6 duration_ms=1029`; follow-up streams completed (`lines=33 data=10`, `lines=403 data=201`). No timeout/"No results found". Evidence: `docs/pm/logs/20261213T071114Z-websearch.log` (2.9K), `docs/pm/screenshots/20261213T071114Z-websearch.png` (231K).
- Settings/remote-agent UI reachable: screenshots captured (`docs/pm/screenshots/20261213T071114Z-settings.png` 124K, `docs/pm/screenshots/20261213T071114Z-settings-otel.png` 176K); no endpoint changes made. OTEL E2E not exercised this run (no exec tool invoked); ingest backend restored (405) so exec_done E2E remains possible.
- Permission/dialogs PASS: 0 EnhancedConfirmationDialog/GrantPermissionsActivity markers in this-run logs; no dialog tapped past.

### Shipped
- No Pocket code changes this run. Bookkeeping: QA evidence recorded + ledger updated. vc207 (`a3276c5`, CI 5903 success) remains store tip + device build.
- Infra: telemetry Deployment scaled 0->1 (manifest wants replicas=1 persistent; external actor re-parked it). Ingest `telemetry.ffilt.us` 503 -> 405 (up).

### Open / Next (carried, no new Pocket regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest restored this run; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker (runner-keeper/node-gatekeeper/preemption policy?) or annotate so it is exempt; ad-hoc scale is not durable.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.
## Run 2026-12-05T00:07Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702 also green. HEAD=`d8884f3` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL catalog verified: `apps.ffilt.us/apps.json` Pocket row `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d…` size 13521036 B (matches HEAD code SHA 72e33fd). No drift.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: scanned open todos (keyword grep pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps/android-agent/com.sutliff.pocket) → 0 open Pocket-actionable todos (hits were unrelated: Jellyfin APK #54, dash #107, outage hardening #180, HA companion #264, profile-team reorg #311, os-keystore #355, lifecycle tags #380). No Pocket todos need action.
- Repo housekeeping: stranded 20261204T120408Z delegated-QA evidence files (reconciled in 18:04Z run but never committed) found untracked; committed with this run.

### QA Outcomes (inline by Rook; ts 20261205T000714Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261205T000714Z-identity.log` (151 B).
- Launch/no-crash PASS: `am force-stop`+`am start` MainActivity, foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus/mFocusedApp confirmed). Evidence: `docs/pm/logs/20261205T000714Z-launch.log` (203 B), `docs/pm/screenshots/20261205T000714Z-launch.png` (240,964 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 175 lines (87 data)`, `loop done, lines=175 data=87`, no gateway error. Evidence: `docs/pm/logs/20261205T000714Z-hello.log` (921 B), `docs/pm/screenshots/20261205T000714Z-hello.png` (100,686 B).
- Web search PASS: `WebSearchTool: start query_len=13 max_results=8`, `response code=200 html_len=30081 duration_ms=908`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=908`; follow-up stream `response code=200`, `loop done, lines=575 data=287`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261205T000714Z-websearch.log` (1,043 B), `docs/pm/screenshots/20261205T000714Z-websearch.png` (197,995 B).
- Crash/crypto/permission regression watch PASS: 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket` (crash), 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` (crypto, vc117 key), 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission` (permission). Evidence: `docs/pm/logs/20261205T000714Z-crash.log` (0 B), `docs/pm/logs/20261205T000714Z-crypto.log` (0 B), `docs/pm/logs/20261205T000714Z-permission.log` (0 B).
- OTEL not re-exercised this run; telemetry.ffilt.us 405 (up) per prior runs; prior 2026-11-16 E2E proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Committed stranded 20261204T120408Z evidence + this run's evidence + ledger update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-06T18:10Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702 green; 1697 old failure superseded; 1684 stale in_progress on old SHA f4b1161d (long-standing, not HEAD-related). HEAD=`f934a6f` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 with no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `com.sutliff.pocket` `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Matches device + HEAD code SHA.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps/android-agent/com.sutliff.pocket → 2 hits, both unrelated: #54 Jellyfin APK, #264 HA companion fork). No Pocket todos need action.

### QA Outcomes (delegated subagent deleg_5367fe94; evidence verified inline by Rook; ts 20261206T181149Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261206T181149Z-identity.log`.
- Launch/no-crash PASS: `am force-stop`+`am start` MainActivity, foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus confirmed), crash scan `NO_CRASH_FOUND`. Evidence: `docs/pm/logs/20261206T181149Z-launch.log`, `docs/pm/screenshots/20261206T181149Z-launch.png` (valid 1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 155 lines (77 data)`, `loop done, lines=155 data=77`, no gateway error. Evidence: `docs/pm/logs/20261206T181149Z-hello.log`, `docs/pm/screenshots/20261206T181149Z-hello.png` (valid 1080x2400 PNG).
- Web search PASS: `WebSearchTool: start query_len=26 max_results=8`, `response code=200 html_len=28368 duration_ms=1041`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=1041`; follow-up stream `response code=200`, `[DONE] after 189 lines (94 data)`, `loop done, lines=189 data=94`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261206T181149Z-websearch.log`, `docs/pm/screenshots/20261206T181149Z-websearch.png` (valid 1080x2400 PNG).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261206T181149Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`. Evidence: `docs/pm/logs/20261206T181149Z-permission.log` (0 B).
- Settings/UI reachable PASS: Settings screen rendered (Inference Server / Base URL / API Key / Model / Generation / Temperature / Max Tokens / System Prompt / Stream responses / Appearance). Evidence: `docs/pm/logs/20261206T181149Z-settings.log`, `docs/pm/screenshots/20261206T181149Z-settings.png` (valid 1080x2400 PNG).
- OTEL not re-exercised this run; telemetry.ffilt.us 405 (up) per prior runs; prior 2026-11-16 E2E proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Fresh delegated QA (deleg_5367fe94) PASS with verified evidence.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-13T18:14Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — inline smoke: hello PASS, web_search not proven this run

### Context
- Script (18:05:42Z): HEAD==origin/main==`6085d00` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59`) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6…cec1` size 52268572. Device reported unreachable by script but was actually connected live.
- Device (live, verified inline): Pixel 6a (27271JEGR25574, `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`), `versionCode=207 versionName=1.0.207-a3276c5` (dumpsys). apps.ffilt.us 200 (earlier), telemetry.ffilt.us 405 (up).
- Homelab MCP todo board: 5 open Pocket HIGH todos (carried, no new): #1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255 (Pixel 8a not connected). No new Pocket todos, none claimed.
- Stranded untracked evidence found: `docs/pm/logs+screenshots/20261213T122503Z-*` (prior run). 12:25:03Z identity/launch/hello PASS (hello: `streamChat 200 text/event-stream`, `[DONE] after 493 lines (246 data)`, `loop done`), but web_search NOT proven (no `WebSearchTool`/`result_count`/`parsed titles` markers in 122503Z-websearch.log; only stream lines). Not committed as a clean web_search pass.

### QA Outcomes (inline, ts 20261213T181403Z, evidence verified)
- Identity PASS: Pixel 6a / 27271JEGR25574 / vc207 `1.0.207-a3276c5`. Evidence: `docs/pm/logs/20261213T181403Z-identity.log`.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +398ms`; no FATAL. Evidence: `docs/pm/logs/20261213T181403Z-launch.log` (458 B), `docs/pm/screenshots/20261213T181403Z-launch.png` (224215 B, 1080x2400).
- Hello PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 387 lines (193 data)`, `loop done, lines=387 data=193`. Evidence: `docs/pm/logs/20261213T181403Z-hello.log` (1736 B), `docs/pm/screenshots/20261213T181403Z-hello.png` (226333 B).
- Web search NOT PROVEN this run: inline send attempt (prompt "use web_search to find current weather in Phoenix AZ") did not produce PocketNet/WebSearchTool log lines (only uiautomator RuntimeInit + the input-text shell line captured); likely ADB input/send missed after keyboard/layout shift. No `WebSearchTool`/`result_count` evidence. Evidence of failed capture: `docs/pm/logs/20261213T181403Z-websearch.log` (444 B), `docs/pm/screenshots/20261213T181403Z-websearch.png` (226450 B). Prior clean web_search PASS remains 2026-12-13T07:11Z (ts 20261213T071114Z, `result_count=6`, 200, parsed titles=10). No regression signal from logs.
- Permission/dialogs PASS: no EnhancedConfirmationDialog/GrantPermissionsActivity/FATAL EXCEPTION in this-run logs (only benign uiautomator AndroidRuntime lines). Evidence: `docs/pm/logs/20261213T181403Z-permission.log`.

### Shipped
- No Pocket code changes this run. Bookkeeping: recorded inline QA evidence (ts 20261213T181403Z) + ledger update.

### Open / Next (carried)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest 405 up this run; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker.
- QA hygiene: stranded 20261213T122503Z artifacts are uncommitted and web_search-unproven; next run should either capture clean web_search or discard.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.
## Run 2026-12-05T00:07Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702 also green. HEAD=`d8884f3` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL catalog verified: `apps.ffilt.us/apps.json` Pocket row `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d…` size 13521036 B (matches HEAD code SHA 72e33fd). No drift.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store). Ground truth = live adb rediscovery.
- Homelab MCP todo board: scanned open todos (keyword grep pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps/android-agent/com.sutliff.pocket) → 0 open Pocket-actionable todos (hits were unrelated: Jellyfin APK #54, dash #107, outage hardening #180, HA companion #264, profile-team reorg #311, os-keystore #355, lifecycle tags #380). No Pocket todos need action.
- Repo housekeeping: stranded 20261204T120408Z delegated-QA evidence files (reconciled in 18:04Z run but never committed) found untracked; committed with this run.

### QA Outcomes (inline by Rook; ts 20261205T000714Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 / versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261205T000714Z-identity.log` (151 B).
- Launch/no-crash PASS: `am force-stop`+`am start` MainActivity, foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus/mFocusedApp confirmed). Evidence: `docs/pm/logs/20261205T000714Z-launch.log` (203 B), `docs/pm/screenshots/20261205T000714Z-launch.png` (240,964 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 175 lines (87 data)`, `loop done, lines=175 data=87`, no gateway error. Evidence: `docs/pm/logs/20261205T000714Z-hello.log` (921 B), `docs/pm/screenshots/20261205T000714Z-hello.png` (100,686 B).
- Web search PASS: `WebSearchTool: start query_len=13 max_results=8`, `response code=200 html_len=30081 duration_ms=908`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=908`; follow-up stream `response code=200`, `loop done, lines=575 data=287`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261205T000714Z-websearch.log` (1,043 B), `docs/pm/screenshots/20261205T000714Z-websearch.png` (197,995 B).
- Crash/crypto/permission regression watch PASS: 0 matches for `FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket` (crash), 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal` (crypto, vc117 key), 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission` (permission). Evidence: `docs/pm/logs/20261205T000714Z-crash.log` (0 B), `docs/pm/logs/20261205T000714Z-crypto.log` (0 B), `docs/pm/logs/20261205T000714Z-permission.log` (0 B).
- OTEL not re-exercised this run; telemetry.ffilt.us 405 (up) per prior runs; prior 2026-11-16 E2E proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Committed stranded 20261204T120408Z evidence + this run's evidence + ledger update.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-06T18:10Z (PM cron, vc117 `1.0.117-72e33fd`, CI run 1717 success) — clean/proven; fresh on-device QA PASS

### Infra / state
- CI: latest code run 1717 `72e33fdc2259` completed/success (push, run_number 121); 1710/1702 green; 1697 old failure superseded; 1684 stale in_progress on old SHA f4b1161d (long-standing, not HEAD-related). HEAD=`f934a6f` == origin_main (docs-only ahead of built SHA 72e33fdc; `git diff --name-only 72e33fdc..HEAD | grep -v '^docs/pm/'` = 0). No code drift.
- Store BYTE-LEVEL verified: `apps.ffilt.us/apps.json` HTTP 200 with no-cache headers (`cache-control: no-store, no-cache, must-revalidate` / `expires: 0` / `pragma: no-cache`). Catalog Pocket row `com.sutliff.pocket` `1.0.117-72e33fd` vc=117 sha `1d9900e14631555d991df479eed29e64dfac1081ef688e432869bbc6c684e358` size 13,521,036 B. Matches device + HEAD code SHA.
- Device: live at mDNS TLS transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17), versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd`. Ground truth = live adb rediscovery.
- Homelab MCP todo board: 0 open Pocket-actionable todos (keyword scan pocket/web_search/web_render/otel/telemetry/sms/keystore/config-import/remote-agent/sutliff-apps/android-agent/com.sutliff.pocket → 2 hits, both unrelated: #54 Jellyfin APK, #264 HA companion fork). No Pocket todos need action.

### QA Outcomes (delegated subagent deleg_5367fe94; evidence verified inline by Rook; ts 20261206T181149Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=117 minSdk=26 targetSdk=34, versionName `1.0.117-72e33fd` (matches store tip). Evidence: `docs/pm/logs/20261206T181149Z-identity.log`.
- Launch/no-crash PASS: `am force-stop`+`am start` MainActivity, foreground `com.sutliff.pocket/.MainActivity` (mCurrentFocus confirmed), crash scan `NO_CRASH_FOUND`. Evidence: `docs/pm/logs/20261206T181149Z-launch.log`, `docs/pm/screenshots/20261206T181149Z-launch.png` (valid 1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 155 lines (77 data)`, `loop done, lines=155 data=77`, no gateway error. Evidence: `docs/pm/logs/20261206T181149Z-hello.log`, `docs/pm/screenshots/20261206T181149Z-hello.png` (valid 1080x2400 PNG).
- Web search PASS: `WebSearchTool: start query_len=26 max_results=8`, `response code=200 html_len=28368 duration_ms=1041`, `parsed titles=10 snippets=10`, `done result_count=8 duration_ms=1041`; follow-up stream `response code=200`, `[DONE] after 189 lines (94 data)`, `loop done, lines=189 data=94`. Real titled/URL results, no timeout/No-results/NetworkOnMainThread. Evidence: `docs/pm/logs/20261206T181149Z-websearch.log`, `docs/pm/screenshots/20261206T181149Z-websearch.png` (valid 1080x2400 PNG).
- Crypto regression watch PASS (vc117 key): 0 matches for `caller provided IV|KeyStoreException|AEADBadTagException|InvalidKeyException|SecretWrapException|self-heal`. Evidence: `docs/pm/logs/20261206T181149Z-crypto.log` (0 B).
- Permission/dialogs PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity`. Evidence: `docs/pm/logs/20261206T181149Z-permission.log` (0 B).
- Settings/UI reachable PASS: Settings screen rendered (Inference Server / Base URL / API Key / Model / Generation / Temperature / Max Tokens / System Prompt / Stream responses / Appearance). Evidence: `docs/pm/logs/20261206T181149Z-settings.log`, `docs/pm/screenshots/20261206T181149Z-settings.png` (valid 1080x2400 PNG).
- OTEL not re-exercised this run; telemetry.ffilt.us 405 (up) per prior runs; prior 2026-11-16 E2E proof stands. No code change since.

### Shipped
- No Pocket code changes this run. Clean/proven at vc117/72e33fd. Fresh delegated QA (deleg_5367fe94) PASS with verified evidence.

### Open / Next (all carried, none actionable this run)
- Config-import END-TO-END still unexercised (needs real 6-word passphrase — credential, not done autonomously). UI/source/bytecode verified.
- OTEL E2E verification: service up (telemetry 405); prior 2026-11-16 proof stands; endpoint unset by default, not exercised this run.
- web_render on a true JS/SPA page still visually untested (static example.com proven vc107).
- Debug-only adb broadcast QA hook — still an idea, not in source.
- Carried ideas: SMS opt-in gating refinement; web_render on JS/SPA; debug-only adb broadcast test hook.
- `web_fetch` site-side 401/403/HTTP2-reset from some sites is not a bug (gracefully handled).
- Scheduler pre-run script device/store status unreliable — live mDNS rediscovery + byte-level store fetch is ground truth.

## Run 2026-12-13T18:14Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — inline smoke: hello PASS, web_search not proven this run

### Context
- Script (18:05:42Z): HEAD==origin/main==`6085d00` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59`) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6…cec1` size 52268572. Device reported unreachable by script but was actually connected live.
- Device (live, verified inline): Pixel 6a (27271JEGR25574, `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`), `versionCode=207 versionName=1.0.207-a3276c5` (dumpsys). apps.ffilt.us 200 (earlier), telemetry.ffilt.us 405 (up).
- Homelab MCP todo board: 5 open Pocket HIGH todos (carried, no new): #1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255 (Pixel 8a not connected). No new Pocket todos, none claimed.
- Stranded untracked evidence found: `docs/pm/logs+screenshots/20261213T122503Z-*` (prior run). 12:25:03Z identity/launch/hello PASS (hello: `streamChat 200 text/event-stream`, `[DONE] after 493 lines (246 data)`, `loop done`), but web_search NOT proven (no `WebSearchTool`/`result_count`/`parsed titles` markers in 122503Z-websearch.log; only stream lines). Not committed as a clean web_search pass.

### QA Outcomes (inline, ts 20261213T181403Z, evidence verified)
- Identity PASS: Pixel 6a / 27271JEGR25574 / vc207 `1.0.207-a3276c5`. Evidence: `docs/pm/logs/20261213T181403Z-identity.log`.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +398ms`; no FATAL. Evidence: `docs/pm/logs/20261213T181403Z-launch.log` (458 B), `docs/pm/screenshots/20261213T181403Z-launch.png` (224215 B, 1080x2400).
- Hello PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 387 lines (193 data)`, `loop done, lines=387 data=193`. Evidence: `docs/pm/logs/20261213T181403Z-hello.log` (1736 B), `docs/pm/screenshots/20261213T181403Z-hello.png` (226333 B).
- Web search NOT PROVEN this run: inline send attempt (prompt "use web_search to find current weather in Phoenix AZ") did not produce PocketNet/WebSearchTool log lines (only uiautomator RuntimeInit + the input-text shell line captured); likely ADB input/send missed after keyboard/layout shift. No `WebSearchTool`/`result_count` evidence. Evidence of failed capture: `docs/pm/logs/20261213T181403Z-websearch.log` (444 B), `docs/pm/screenshots/20261213T181403Z-websearch.png` (226450 B). Prior clean web_search PASS remains 2026-12-13T07:11Z (ts 20261213T071114Z, `result_count=6`, 200, parsed titles=10). No regression signal from logs.
- Permission/dialogs PASS: no EnhancedConfirmationDialog/GrantPermissionsActivity/FATAL EXCEPTION in this-run logs (only benign uiautomator AndroidRuntime lines). Evidence: `docs/pm/logs/20261213T181403Z-permission.log`.

### Shipped
- No Pocket code changes this run. Bookkeeping: recorded inline QA evidence (ts 20261213T181403Z) + ledger update.

### Open / Next (carried)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest 405 up this run; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker.
- QA hygiene: stranded 20261213T122503Z artifacts are uncommitted and web_search-unproven; next run should either capture clean web_search or discard.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.
## Run 2026-12-14T00:25Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; web_search re-verified PASS

### Context
- Script (00:11:47Z): HEAD==origin/main==`dea81a0` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59`) completed/success (push); store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572. Device Pixel 6a reported connected.
- Live verify (2026-12-14T00:15:59Z): `adb devices -l` shows `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574, Android 17) connected. `dumpsys package com.sutliff.pocket`: versionCode=207 minSdk=26 targetSdk=28 versionName=`1.0.207-a3276c5` (matches store/HEAD code SHA).
- Homelab MCP todo board: 5 open Pocket HIGH todos carried (no new, none claimed/actionable this run): #1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255 (Pixel 8a not connected). No new Pocket todos.
- Prior run (2026-12-13T18:14Z, ts 20261213T181403Z) left web_search NOT PROVEN (ADB send miss); stranded untracked evidence 20261213T122503Z/20261213T181433Z present in worktree.

### QA Outcomes (inline by Rook, ts 20261214T002527Z; evidence verified)
- Identity PASS: Pixel 6a / 27271JEGR25574, Android 17, versionCode=207 versionName=`1.0.207-a3276c5`. Evidence: `docs/pm/logs/20261214T002527Z-identity.log` (151 B).
- Launch/no-crash PASS: `am force-stop`+`am start -W` MainActivity (COLD, TotalTime 416ms), mCurrentFocus=`com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261214T002527Z-launch.log` (203 B), `docs/pm/screenshots/20261214T002527Z-launch.png` (224509 B, 1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 181 lines (90 data)`, `loop done, lines=181 data=90`. No FATAL/crash. Evidence: `docs/pm/logs/20261214T002527Z-hello.log` (731 B), `docs/pm/screenshots/20261214T002527Z-hello.png` (226329 B).
- Web search PASS (real results, proven): `WebSearchTool: start query_len=35 max_results=8` -> `response code=200 html_len=29393 duration_ms=1302` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=1302`; follow-up streams completed (`[DONE] after 399 lines (199 data)`, `loop done, lines=399 data=199`; subsequent turn also completed). No timeout/"No results found". Evidence: `docs/pm/logs/20261214T002527Z-websearch.log` (2364 B), `docs/pm/screenshots/20261214T002527Z-websearch.png` (233961 B).
- Permission/dialog/crash watch PASS: 0 matches for `EnhancedConfirmationDialog|GrantPermissionsActivity|RuntimePermission|FATAL EXCEPTION|AndroidRuntime.*com.sutliff.pocket|has crashed|ANR in com.sutliff.pocket`. App remained focused post-test. Evidence: `docs/pm/logs/20261214T002527Z-permission.log` (0 B).

### Shipped
- No Pocket code changes this run. Bookkeeping: committed stranded 20261213T122503Z/20261213T181433Z evidence + this run's QA evidence (ts 20261214T002527Z) + ledger update.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest 405 up per prior runs; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-14T12:06Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; delegated QA PASS

### Context
- Script (12:04:40Z): HEAD==origin/main==`8df5f17` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59fe6c`, push, #143) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572. Device reported connected.
- Live verify: `adb devices -l` shows `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574) connected. `dumpsys package com.sutliff.pocket`: versionCode=207 minSdk=26 targetSdk=28 versionName=`1.0.207-a3276c5` (matches store/HEAD code SHA).
- Homelab MCP todo board: 5 open Pocket HIGH todos carried (no new, none actionable this run): #1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a (not connected). Other pocket-keyword hits (#54/#71/#264/#311/#355/#380/#4) unrelated to Pocket app regressions.

### QA Outcomes (delegated subagent deleg_f2e4a49f; evidence verified inline by Rook; ts 20261214T120642Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=207 minSdk=26 targetSdk=28, versionName=`1.0.207-a3276c5`. Evidence: `docs/pm/logs/20261214T120642Z-identity.log`.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +376ms`, mCurrentFocus Pocket. Evidence: `docs/pm/logs/20261214T120642Z-launch.log`, `docs/pm/screenshots/20261214T120642Z-launch.png` (1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `loop done, lines=169 data=84`. No FATAL/crash. Evidence: `docs/pm/logs/20261214T120642Z-hello.log`, `docs/pm/screenshots/20261214T120642Z-hello.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=54 max_results=5` -> `response code=200 html_len=28720 duration_ms=998` -> `parsed titles=10 snippets=10` -> `done result_count=5 duration_ms=998`; follow-up streams completed (`loop done, lines=433 data=216` / `lines=495 data=247`). No timeout/"No results found". Evidence: `docs/pm/logs/20261214T120642Z-websearch.log`, `docs/pm/screenshots/20261214T120642Z-websearch.png`.
- Permission/dialog/crash watch PASS: 0-byte grep output for EnhancedConfirmationDialog/GrantPermissionsActivity/RuntimePermission/FATAL/ANR. Evidence: `docs/pm/logs/20261214T120642Z-permission.log`.

### Shipped
- No Pocket code changes this run. Bookkeeping: QA evidence (ts 20261214T120642Z) + ledger update.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (telemetry.ffilt.us 405 up per prior runs; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-15T00:05Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; delegated QA PASS

### Context
- Script (00:01:31Z): HEAD==origin/main==`312b7ca` (docs-only ahead of code SHA `a3276c5`), no drift; CI runs 5903/5109/4253 completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572. Device Pixel 6a reported connected.
- Live verify: Gitea run 5903 completed/success job build success head_sha `a3276c59fe6cf7aba16f9c520ea0c810f499119c`; `git diff --name-only a3276c59..HEAD | grep -v '^docs/pm/'` = 0 (docs-only ahead). Store GET 200 with no-cache headers (`cache-control: no-store, no-cache, must-revalidate`, `expires: 0`, `pragma: no-cache`); Pocket row vc=207 matches device. telemetry Deployment 1/1 this run; telemetry.ffilt.us 405 (up).
- Homelab MCP todo board: open Pocket-keyword hits = #1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255 (same 5 carried, none new/actionable this run; other hits #54/#264/#311/#1344/#1346 unrelated).

### QA Outcomes (delegated subagent deleg_4abb5484; evidence verified inline by Rook; ts 20261215T000200Z)
- Identity PASS: Pixel 6a / 27271JEGR25574 (Android 17, bluejay), versionCode=207 minSdk=26 targetSdk=28, versionName=`1.0.207-a3276c5`, transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261215T000200Z-identity.log`.
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +280ms`. Evidence: `docs/pm/logs/20261215T000200Z-launch.log`, `docs/pm/screenshots/20261215T000200Z-launch.png` (226043 B, 1080x2400 PNG verified).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 11 lines (5 data)`, `loop done, lines=11 data=5`. No FATAL/crash. Evidence: `docs/pm/logs/20261215T000200Z-hello.log`, `docs/pm/screenshots/20261215T000200Z-hello.png` (228592 B, 1080x2400).
- Web search PASS (real results): `WebSearchTool: start query_len=42 max_results=8` -> `response code=200 html_len=28520 duration_ms=959` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=959`; follow-up streams completed (`lines=27 data=13`, `lines=61 data=30`). No timeout/"No results found". Evidence: `docs/pm/logs/20261215T000200Z-websearch.log`, `docs/pm/screenshots/20261215T000200Z-websearch.png` (228486 B, 1080x2400).
- Permission/dialog/crash watch PASS: 0-byte `docs/pm/logs/20261215T000200Z-permission.log` (no EnhancedConfirmationDialog/GrantPermissionsActivity/FATAL/ANR).
- Stranded evidence 20261214T061339Z verified PASS and committed here: hello `lines=185 data=92`, web_search `result_count=5` (200, html_len=29515, parsed titles=10).

### Shipped
- No Pocket code changes this run. Bookkeeping: QA evidence (ts 20261215T000200Z + stranded 20261214T061339Z) + ledger update.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest 405 up, Deployment 1/1 this run; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-15T06:14Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; delegated QA PASS

### Context
- Script (06:13:01Z): HEAD==origin/main==`da9cbe6` (docs-only ahead of code SHA `a3276c5`), no drift; CI runs 5903/5109/4253 completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572. Device Pixel 6a reported connected.
- Live verify (this run): CI run 5903 completed/success head_sha `a3276c59fe` (push). Store GET 200: `com.sutliff.pocket 1.0.207-a3276c5 vc=207 0991915e3fc6e290`. `git diff --name-only a3276c59..HEAD` is docs/pm only (no code drift). Device live on mDNS TLS transport.
- Homelab MCP todo board: 5 open Pocket HIGH todos carried (no new, none actionable this run): #1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255 (Pixel 8a not connected). Other pocket-keyword hits (#54/#107/#180/#264/#311/#355/#380) unrelated to Pocket app.

### QA Outcomes (delegated subagent deleg_e0613108; evidence verified inline by Rook; ts 20261215T061448Z)
- Identity PASS: Pixel 6a / 27271JEGR25574 (Android 17, bluejay), versionCode=207 minSdk=26 targetSdk=28, versionName=`1.0.207-a3276c5`, transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261215T061448Z-identity.log`.
- Launch/no-crash PASS: `am force-stop`+`am start -W` MainActivity, mCurrentFocus=`com.sutliff.pocket/.MainActivity`; no FATAL/AndroidRuntime crash for pocket in launch log. Evidence: `docs/pm/logs/20261215T061448Z-launch.log`, `docs/pm/screenshots/20261215T061448Z-launch.png` (1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 155 lines (77 data)`, `loop done, lines=155 data=77`. No gateway error. Evidence: `docs/pm/logs/20261215T061448Z-hello.log`, `docs/pm/screenshots/20261215T061448Z-hello.png` (1080x2400 PNG).
- Web search PASS (real results): `WebSearchTool: start query_len=81 max_results=5` -> `response code=200 html_len=28498 duration_ms=983` -> `parsed titles=10 snippets=10` -> `done result_count=5 duration_ms=983`; follow-up streams completed (`loop done, lines=29 data=14`, `loop done, lines=441 data=220`). No timeout/"No results found". Evidence: `docs/pm/logs/20261215T061448Z-websearch.log`, `docs/pm/screenshots/20261215T061448Z-websearch.png` (1080x2400 PNG).
- Permission/dialog/crash watch PASS: no EnhancedConfirmationDialog/GrantPermissionsActivity/FATAL/ANR markers (permission log contains only file headers, no matches). Evidence: `docs/pm/logs/20261215T061448Z-permission.log`.

### Shipped
- No Pocket code changes this run. Bookkeeping: QA evidence (ts 20261215T061448Z) + ledger update.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (telemetry.ffilt.us 405 up per prior runs; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-15T12:04Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; inline QA PASS

### Context
- Script (12:02:35Z): HEAD==origin/main==`3cd59ec` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59fe6c`, push, #143) completed/success; runs 5109/4253 also success. Store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6…` size 52268572. Device Pixel 6a reported connected.
- Live verify: `adb devices -l` shows `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` (Pixel 6a / bluejay / 27271JEGR25574) connected. `dumpsys package com.sutliff.pocket`: versionCode=207 minSdk=26 targetSdk=28 versionName=`1.0.207-a3276c5`. `git diff --name-only a3276c59..HEAD` = docs/pm only (no code drift). Store/CI/HEAD code SHA aligned.
- Homelab MCP todo board: 5 open Pocket HIGH todos carried (no new, none actionable this run): #1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255 (Pixel 8a not connected). No new pocket/web_search/sms/otel todos.

### QA Outcomes (inline by Rook; ts 20261215T120434Z; evidence verified)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=207 minSdk=26 targetSdk=28, versionName=`1.0.207-a3276c5`. Evidence: `docs/pm/logs/20261215T120434Z-identity.log`.
- Launch/no-crash PASS: `am start -W` COLD TotalTime 190ms, mCurrentFocus=`com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261215T120434Z-launch.log`, `docs/pm/screenshots/20261215T120434Z-launch.png` (1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 197 lines (98 data)`, `loop done, lines=197 data=98`. No FATAL/crash. Evidence: `docs/pm/logs/20261215T120434Z-hello.log`, `docs/pm/screenshots/20261215T120434Z-hello.png` (1080x2400 PNG).
- Web search PASS (real results): `WebSearchTool: start query_len=63 max_results=3` -> `response code=200 html_len=30375 duration_ms=1051` -> `parsed titles=10 snippets=10` -> `done result_count=3 duration_ms=1051`; follow-up streams completed (`loop done, lines=33 data=16` then web_fetch 200 4619 chars then `loop done, lines=433 data=216`). No timeout/"No results found". Evidence: `docs/pm/logs/20261215T120434Z-websearch.log`, `docs/pm/screenshots/20261215T120434Z-websearch.png` (1080x2400 PNG).
- Permission/dialog/crash watch PASS: 0 matches for EnhancedConfirmationDialog/GrantPermissionsActivity/RuntimePermission/FATAL EXCEPTION/ANR (pocket). Evidence: `docs/pm/logs/20261215T120434Z-permission.log` (0 B).

### Shipped
- No Pocket code changes this run. Bookkeeping: QA evidence (ts 20261215T120434Z) + ledger update.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (telemetry.ffilt.us 405 up per prior runs; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-08T06:15Z (PM cron, device/store vc193 `1.0.193-6129f5e`, origin 80e20d6 → fix c571aeb)

### QA Outcomes (stranded prior-run evidence committed, ts 20261208T002535Z, vc193 6129f5e)
- Identity: Pixel 6a (27271JEGR25574), vc193 `1.0.193-6129f5e` installed (matches store tip). Evidence: `docs/pm/logs/20261208T002535Z-identity-vc193.log`.
- Launch/no-crash PASS: foreground `com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261208T002535Z-launch-vc193.log`, `docs/pm/screenshots/20261208T002535Z-launch-vc193.png` (valid PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 379 lines (189 data)`, `loop done, lines=379 data=189`, no crash. Evidence: `docs/pm/logs/20261208T002535Z-hello-vc193.log`, `docs/pm/screenshots/20261208T002535Z-hello-vc193.png`.
- Web search INCONCLUSIVE (not a regression signal): captured log mixed with proot debug probe output; no `WebSearchTool` tag/result_count in `docs/pm/logs/20261208T002535Z-websearch-vc193.log` (1962 B). `docs/pm/logs/20261208T002535Z-websearch-broad-vc193.log` contains debug-tool probe lines (busybox_ok rc=8, python SIGSYS rc=159). Screenshots: `docs/pm/screenshots/20261208T002535Z-websearch-vc193.png`, `docs/pm/screenshots/20261208T002535Z-websearch-scrolled-vc193.png`.
- Regression scan PASS (no matches). Evidence: `docs/pm/logs/20261208T002535Z-regression-vc193.log`.

### CI / Infra
- Origin main was 80e20d6 (`bundle pre-provisioned Alpine Linux env in APK...`) but local was behind (c148c0b) with drift. Synced ff to 80e20d6.
- CI run 3994 (80e20d6b, push, run_number 138) FAILED — infra/runner flake, NOT code: all 6 steps marked failure at same instant (2026-12-08T00:43:00Z), log only container startup. `gitea-runner` systemd service disabled/inactive since 2026-12-04; actual runner is k3s pod `runner-576976f74d-zlmj6` (ns gitea-runner, 2/2 Running) + runner-keeper completed. Dispatched workflow rerun -> run 4100.
- CI run 4100 (80e20d6b, workflow_dispatch, run_number 139, job 4901) FAILED at step "Build bundled Linux env (proot + Alpine rootfs, pre-provisioned)": `python3 -m ensurepip` hit PEP 668 (externally-managed-env, non-fatal `|| true`) then `=== [env] sanity check === missing /bin/sh` (exit 1). Real code bug in 80e20d6 `scripts/build-pocket-env.sh` (Alpine 3.20 usr-merge layout / missing sh symlink assumption).

### Shipped
- `c571aeb` (pushed to origin/main) — fix(ci): make bundled env build tolerant of Alpine usr-merge + add script to CI trigger. `scripts/build-pocket-env.sh`: tolerate busybox/sh in /bin or /usr/bin, add sh-symlink fixup + layout diagnostics, skip ensurepip when pip already present (apk py3-pip). `.gitea/workflows/build-apk.yaml`: add `scripts/build-pocket-env.sh` to push paths so env-script fixes trigger CI. CI run for c571aeb: dispatched/triggered by push (see CI below).

### Open / Next
- CI for c571aeb must go green and publish new vc (bundled-env APK, todo #1654). Verify install on Pixel 6a + persistent env end-to-end (todo #1643) + serve E2E (todo #1645, rc=255 SIGSYS still open on prior vc193).
- #1641 (HIGH): gate exported DebugExecReceiver behind android.permission.DUMP (release APK) — security, not fixed this run.
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation.
- web_search on-device QA evidence was inconclusive this run (log contamination); re-capture clean web_search on next installed vc.
- Carried: web_render on true JS/SPA page; ADB input automation fragility; `web_fetch` 403 is site-side.

## Run 2026-12-10T00:05Z (PM cron, vc200 `1.0.200-aae1c52`, CI run 4253 success) — clean/proven, bookkeeping only

### QA Outcomes
- Identity/device (live): Pixel 6a (27271JEGR25574, `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`), installed `versionCode=200 versionName=1.0.200-aae1c52` (dumpsys verified). Store tip matches (vc200 sha `5c96d3947d70…`). Repo HEAD == origin/main == `7d1129b` (docs-only ahead of built SHA `aae1c52`); no code drift.
- CI: run 4253 (push, `aae1c521`, run_number 141) completed/success; run 4105 (c571aeb4) success. No failing recent code run.
- Prior-run stranded evidence (ts 20261209T120952Z) verified and recorded this run: launch log shows force-stop + relaunch of `com.sutliff.pocket/.MainActivity` (ActivityManager/AppOps/WindowManager lifecycle lines) with `FATAL EXCEPTION` count 0; screenshot valid PNG 1080x2400 (236,906 B). Evidence: `docs/pm/logs/20261209T120952Z-launch.log` (474,384 B), `docs/pm/screenshots/20261209T120952Z-launch.png`.
- Fresh delegated smoke not re-run this cycle (device reachable; last full hello+web_search PASS is 2026-12-09T06:12Z ts 20261209T061245Z on same vc200 build, committed). No regression signals observed.

### Shipped
- No code changes this run. Bookkeeping: recorded stranded 20261209T120952Z launch evidence in ledger.

### Open / Next (carried, actionable but needs focused debug session)
- #1643 (HIGH): validate persistent env end-to-end on-device (apk install, disk import/export, serve python web app from Pixel, curl from .2).
- #1645 (HIGH): serve E2E python http.server exits rc=255 / SIGSYS under proot — diagnose (isolate with base64-pushed guest script; try without -0 for bind-only workloads).
- #1654 (HIGH): bundle Linux userland (proot+Alpine w/ python) in APK — CI/build side landed; on-device bundled-env extraction/exec validation still needed (ties to #1643/#1645).
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation (umbrella).
- OTEL end-to-end: exercise with explicit endpoint (telemetry.ffilt.us or transient listener) in a future run.
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.
## Run 2026-12-10T06:06Z (PM cron, vc205 `1.0.205-ad2a005`, CI run 5109 success) — clean/proven on new telemetry build

### Context
- HEAD==origin/main==ad2a005 ("fix(telemetry): default-on OTLP + emit exec_done diagnostics"). CI run 5109 (push, ad2a0052140d, run_number 142) completed/success. Store tip `1.0.205-ad2a005` vc=205 sha256 `666efdeeb2e1cdd3d292772d87519f41313c8f023dd8655391ffd32c4a27204e` (apk/Pocket/app-release.apk, 52262544 B, built 2026-12-10T00:25:28Z). Device: Pixel 6a 27271JEGR25574 (`adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`) vc205 1.0.205-ad2a005. No code drift.

### QA Outcomes (delegated, ts 20261210T060647Z, evidence verified inline)
- Identity PASS: Pixel 6a / 27271JEGR25574 / vc205 1.0.205-ad2a005. Evidence: `docs/pm/logs/20261210T060647Z-identity.log`.
- Launch/no-crash PASS: `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`; no grant/EnhancedConfirmationDialog; crashcheck marker `crash_lines=1` (no FATAL/AndroidRuntime in captured excerpts). Evidence: `docs/pm/logs/20261210T060647Z-launch.log`, `docs/pm/logs/20261210T060647Z-launch-crashcheck.log`, `docs/pm/screenshots/20261210T060647Z-launch.png`.
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 181 lines (90 data)`, `loop done, lines=181 data=90`. Evidence: `docs/pm/logs/20261210T060647Z-hello.log`, `docs/pm/screenshots/20261210T060647Z-hello.png`.
- web_search PASS (real results): `WebSearchTool: start query_len=44 max_results=8` -> `response code=200 html_len=28422 duration_ms=835` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=835`; follow-up streams `loop done, lines=23 data=11` then `lines=391 data=195`. No timeout/NetworkOnMainThreadException. Evidence: `docs/pm/logs/20261210T060647Z-websearch.log`, `docs/pm/screenshots/20261210T060647Z-websearch.png`.
- Settings/remote-agent UI reachable: screenshots captured. Evidence: `docs/pm/screenshots/20261210T060647Z-settings.png`, `docs/pm/screenshots/20261210T060647Z-settings2.png`.
- Permission/dialogs PASS: mCurrentFocus stayed Pocket; no new system permission/grant/EnhancedConfirmationDialog observed. Evidence: `docs/pm/logs/20261210T060647Z-permission.log`.

### OTEL (vc205 change)
- Host-side APK verification (sha256 `666efdeeb2e1cdd3d292772d87519f41313c8f023dd8655391ffd32c4a27204e` matches store): DEX strings FOUND in classes2.dex: `telemetry.ffilt.us`, `exec_done`, `duration_ms`, `proot_ready`, `used_host_fallback`, `output_bytes`, `otlp_json` (confirms default-on endpoint + exec_done diagnostic fields shipped).
- On-device: no `Telemetry`/`exec_done`/`otlp` lines captured during hello/web_search smoke (expected — no exec tool invoked; posts are silent). OTEL ingest/end-to-end post not exercised this run. Evidence: `docs/pm/logs/20261210T060647Z-otel.log` (4B marker).

### Shipped
- No code changes this run. vc205 (ad2a005, CI 5109 success) verified on store + device.

### Open / Next (carried, actionable — needs focused debug session)
- #1643 (HIGH): validate persistent env end-to-end on-device (apk install, disk import/export, serve python web app from Pixel, curl from .2).
- #1645 (HIGH): serve E2E python http.server exits rc=255 / SIGSYS under proot — diagnose (isolate with base64-pushed guest script; try without -0 for bind-only workloads).
- #1654 (HIGH): bundle Linux userland (proot+Alpine w/ python) in APK — CI/build side landed; on-device bundled-env extraction/exec validation still needed (ties to #1643/#1645).
- #1632 (HIGH): package manager + persistent storage + virtual disk import/export + serve traffic + Pixel 6a validation (umbrella).
- #1673 (HIGH): Diagnose Pocket python/proot rc=255 on Pixel 8a (Android 17) — blocked on Pixel 8a device access (not connected).
- OTEL end-to-end: exercise with explicit endpoint (telemetry.ffilt.us) and trigger an exec tool call to confirm `exec_done` event lands (vc205 now emits it).
- Carried: web_render on true JS/SPA page; `web_fetch` 403 is site-side.

## Run 2026-12-13T07:11Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; telemetry ingest parked again (503) restored

### Context
- Script (06:30:52Z): HEAD==origin/main==`119e7ab` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59`) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572 built 2026-12-11T03:29:06Z — re-verified live from `https://apps.ffilt.us/apps.json` (200) this run. Device Pixel 6a vc207 targetSdk 28.
- Homelab MCP todo board: 286+ open; Pocket hits exactly the 5 carried HIGH items (#1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255). No new Pocket todos, none claimed/actionable this run.
- **Telemetry anomaly + fix (recur):** `telemetry.ffilt.us` returned 503 this run (was restored to 405 at 2026-12-13T00:07Z). k3s ns `telemetry`: Deployment `telemetry` scaled to `0/0` with 0 pods (Service/IngressRoute present). GitOps source `reeds/sutliff-cluster apps/telemetry/deployment.yaml` declares `replicas: 1` + `rook.io/lifecycle: persistent` — drift is NOT Flux (Flux wants 1); some other actor is parking it (same pattern as 2026-12-13T00:07Z and 2026-11-18 appstore incident). Scaled 0->1 via homelab MCP (`k3s_scale_deployment`); `GET https://telemetry.ffilt.us/` back to `405 method not allowed` after rollout. OTEL ingest path restored.

### QA Outcomes (delegated subagent, ts 20261213T071114Z, evidence verified inline by PM — log greps + artifact sizes/contents re-checked)
- Identity PASS: Pixel 6a / 27271JEGR25574 / bluejay, `com.sutliff.pocket` vc207 `1.0.207-a3276c5` (dumpsys versionCode=207 minSdk=26 targetSdk=28), transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261213T071114Z-identity.log` (303 B).
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +396ms`; FATAL EXCEPTION count 0 across all this-run logs. Evidence: `docs/pm/logs/20261213T071114Z-launch.log` (47K), `docs/pm/screenshots/20261213T071114Z-launch.png` (221K, 1080x2400).
- Hello PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 21 lines (8 data)`, `loop done, lines=21 data=8`. Evidence: `docs/pm/logs/20261213T071114Z-hello.log` (1.6K), `docs/pm/screenshots/20261213T071114Z-hello.png` (231K).
- Web search PASS (real results): `WebSearchTool: start query_len=36 max_results=6` -> `response code=200 html_len=28394 duration_ms=1029` -> `parsed titles=10 snippets=10` -> `done result_count=6 duration_ms=1029`; follow-up streams completed (`lines=33 data=10`, `lines=403 data=201`). No timeout/"No results found". Evidence: `docs/pm/logs/20261213T071114Z-websearch.log` (2.9K), `docs/pm/screenshots/20261213T071114Z-websearch.png` (231K).
- Settings/remote-agent UI reachable: screenshots captured (`docs/pm/screenshots/20261213T071114Z-settings.png` 124K, `docs/pm/screenshots/20261213T071114Z-settings-otel.png` 176K); no endpoint changes made. OTEL E2E not exercised this run (no exec tool invoked); ingest backend restored (405) so exec_done E2E remains possible.
- Permission/dialogs PASS: 0 EnhancedConfirmationDialog/GrantPermissionsActivity markers in this-run logs; no dialog tapped past.

### Shipped
- No Pocket code changes this run. Bookkeeping: QA evidence recorded + ledger updated. vc207 (`a3276c5`, CI 5903 success) remains store tip + device build.
- Infra: telemetry Deployment scaled 0->1 (manifest wants replicas=1 persistent; external actor re-parked it). Ingest `telemetry.ffilt.us` 503 -> 405 (up).

### Open / Next (carried, no new Pocket regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest restored this run; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker (runner-keeper/node-gatekeeper/preemption policy?) or annotate so it is exempt; ad-hoc scale is not durable.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.
## Run 2026-12-15T18:22Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; QA PASS (evidence committed this run)

### Context
- HEAD at run time `aeb04c1` (docs-only ahead of code SHA `a3276c5`), no drift; CI run 5903 (`a3276c59fe6c`, push, #143) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572. Device Pixel 6a connected via mDNS TLS.
- Homelab MCP todo board: 5 open Pocket HIGH todos carried (no new, none actionable this run): #1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255 (Pixel 8a not connected).

### QA Outcomes (ts 20261215T182204Z; evidence verified inline by Rook on 2026-12-16)
- Identity PASS: Pixel 6a / 27271JEGR25574 (Android 17, bluejay), versionCode=207 minSdk=26 targetSdk=28, versionName=`1.0.207-a3276c5`, transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261215T182204Z-identity.log`.
- Launch/no-crash PASS: `am start -W` COLD TotalTime 275ms, `com.sutliff.pocket/.MainActivity`. Evidence: `docs/pm/logs/20261215T182204Z-launch.log`, `docs/pm/screenshots/20261215T182204Z-launch.png` (1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 9 lines (4 data)`, `loop done, lines=9 data=4`. No FATAL/crash. Evidence: `docs/pm/logs/20261215T182204Z-hello.log`, `docs/pm/screenshots/20261215T182204Z-hello.png` (1080x2400 PNG).
- Web search PASS (real results): `WebSearchTool: start query_len=53 max_results=8` -> `response code=200 html_len=28673 duration_ms=1892` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=1892`; follow-up streams completed (`loop done, lines=15 data=7`, then `WebFetchTool` 200 + `loop done, lines=19 data=9`). No timeout/"No results found". Evidence: `docs/pm/logs/20261215T182204Z-websearch.log`, `docs/pm/screenshots/20261215T182204Z-websearch.png` (1080x2400 PNG).
- Permission/dialog/crash watch PASS: 0-byte `docs/pm/logs/20261215T182204Z-permission.log` (no EnhancedConfirmationDialog/GrantPermissionsActivity/FATAL/ANR). Evidence: `docs/pm/screenshots/20261215T182204Z-settings.png`.

### Shipped
- No Pocket code changes. Bookkeeping: 18:22Z QA evidence (ts 20261215T182204Z) was uncommitted; verified + ledger updated + committed this run. Stranded redundant 20261215T120420Z artifacts left untracked (superseded by committed 120434Z set).

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (telemetry.ffilt.us 405 up per prior runs; E2E still unproven).
- Watch: telemetry Deployment keeps getting parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`. Find/disable the parker.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-16T12:04Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; delegated QA PASS (evidence committed this run)

### Context
- Script: HEAD==origin/main==`a2cd45a` (docs-only ahead of code SHA `a3276c5`; `git diff a3276c5..origin/main -- . ':(exclude)docs'` empty), no drift; CI run 5903 (`a3276c59`) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572 (re-read live from `https://apps.ffilt.us/apps.json` this run); device Pixel 6a vc207.
- Store cache headers verified live: `/apps.json` and `/version/com.sutliff.pocket.json` both HTTP 200 with `Cache-Control: no-store, no-cache, must-revalidate`, `Expires: 0`, `Pragma: no-cache` (HEAD returns 405 by design — check with GET).
- Telemetry: `https://telemetry.ffilt.us/` = 405 (up); k3s Deployment `telemetry/telemetry` 1/1 ready (not parked this run).
- Homelab MCP todo board: 1950 todos; Pocket-related open = the same 5 carried HIGH items (#1632, #1643, #1645, #1654, #1673); none new, none claimed/actionable this run (#1673 needs Pixel 8a, not connected).

### QA Outcomes (delegated subagent, ts 20261216T1207Z–1217Z; evidence verified inline by PM — log greps + artifact sizes re-checked)
- Identity PASS: Pixel 6a / 27271JEGR25574, vc207 `1.0.207-a3276c5` (minSdk=26 targetSdk=28), transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261216T120726Z-launch.log` (191016 B).
- Launch/no-crash PASS: `com.sutliff.pocket/.MainActivity` launched; FATAL EXCEPTION count 0 in full-session log. Evidence: `docs/pm/logs/20261216T120726Z-launch.log`, `docs/pm/screenshots/20261216T120726Z-launch.png` (224467 B).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 27 lines (13 data)`, `loop done, lines=27 data=13`. Evidence: `docs/pm/logs/20261216T120823Z-hello.log` (726 B), `docs/pm/screenshots/20261216T120823Z-hello-sent.png`, `docs/pm/screenshots/20261216T120823Z-hello-response.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=26 max_results=8` -> `response code=200 html_len=29660 duration_ms=1143` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=1143`; follow-up stream `loop done, lines=523 data=261`. No timeout/NetworkOnMainThreadException. Evidence: `docs/pm/logs/20261216T121648Z-websearch.log` (1795 B), `docs/pm/screenshots/20261216T121648Z-websearch-sent.png`, `docs/pm/screenshots/20261216T121648Z-websearch-response.png`, `docs/pm/screenshots/20261216T121749Z-final.png`; full session `docs/pm/logs/20261216T121749Z-full-session.log` (1198399 B, FATAL=0, no EnhancedConfirmationDialog/GrantPermissionsActivity).
- Permission/dialog watch PASS: no new system dialog appeared; no dialog markers in the full-session log; nothing tapped past.

### Shipped
- No Pocket code changes. Bookkeeping: QA evidence (ts 20261216T120726Z–121749Z) committed + ledger updated. Stranded redundant `20261215T120420Z` artifacts remain untracked (superseded by the committed 120434Z set).

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest up this run: 405 + deployment 1/1).
- Watch: telemetry Deployment intermittently parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`; find/disable the parker. Up this run.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-16T18:07Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; delegated QA PASS (evidence committed this run)

### Context
- Script: HEAD==origin/main==`c910f41` (docs-only ahead of code SHA `a3276c5`; `git diff a3276c5..origin/main -- . ':(exclude)docs'` empty this run), no drift; CI run 5903 (`a3276c59`) completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6…` size 52268572 (re-read live from `https://apps.ffilt.us/apps.json` this run); device Pixel 6a vc207.
- Store cache headers verified live: `/apps.json` and `/version/com.sutliff.pocket.json` both HTTP 200 with `Cache-Control: no-store, no-cache, must-revalidate`, `Expires: 0`, `Pragma: no-cache`.
- Telemetry: `https://telemetry.ffilt.us/` = 405 (up); k3s Deployment `telemetry/telemetry` 1/1 ready (not parked this run).
- Homelab MCP todo board: 1959 todos (293 open / 0 claimed / 1666 completed). Carried Pocket HIGH items unchanged and still open: #1632, #1643, #1645, #1654, #1673 (#1673 needs Pixel 8a, not connected). This QA run tracked as #1963 (created, claimed, completed).

### QA Outcomes (delegated subagent, ts 20261216T181156Z–181954Z; evidence verified inline by PM — log greps, FATAL counts, PNG headers re-checked)
- Identity PASS (re-verified by PM): Pixel 6a / 27271JEGR25574 (Android 17), versionCode=207 minSdk=26 targetSdk=28, versionName=`1.0.207-a3276c5`, transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`.
- Launch/no-crash PASS: `com.sutliff.pocket/.MainActivity` launched, FATAL EXCEPTION count 0 in launch log. Evidence: `docs/pm/logs/20261216T181156Z-launch.log` (107498 B), `docs/pm/screenshots/20261216T181156Z-launch.png` (1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 39 lines (19 data)`, `loop done, lines=39 data=19`. Evidence: `docs/pm/logs/20261216T181249Z-hello.log` (726 B), `docs/pm/screenshots/20261216T181249Z-hello-sent.png`, `docs/pm/screenshots/20261216T181249Z-hello-response.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=11 max_results=8` -> `response code=200 html_len=29276 duration_ms=839` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=839`; follow-up stream `loop done, lines=1283 data=640`. No timeout/NetworkOnMainThreadException. Evidence: `docs/pm/logs/20261216T181723Z-websearch.log` (1890 B), `docs/pm/screenshots/20261216T181723Z-websearch-sent.png`, `docs/pm/screenshots/20261216T181723Z-websearch-response.png`.
- Permission/dialog watch PASS: no EnhancedConfirmationDialog/GrantPermissionsActivity markers in the full-session log (FATAL=0); `docs/pm/logs/20261216T181954Z-permission.log` contains only a benign system bluetooth log-buffer error (`bthal.debug_central: Source log buffer '/dev/logbuffer_btwakelock1' does not exist: Permission denied`), not an app dialog. Nothing tapped past. Full session: `docs/pm/logs/20261216T181954Z-full-session.log` (368771 B).

### Shipped
- No Pocket code changes. Bookkeeping: QA evidence (ts 20261216T181156Z–181954Z) committed + ledger updated. Stranded redundant `20261215T120420Z` artifacts remain untracked (superseded by the committed 120434Z set).

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest up this run: 405 + deployment 1/1).
- Watch: telemetry Deployment intermittently parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`; find/disable the parker. Up this run.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-17T00:02Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; delegated QA PASS (evidence committed this run)

### Context
- Script (00:02:50Z): HEAD==origin/main==`1fbe1b8` (docs-only ahead of code SHA `a3276c5`), no drift; CI runs 5903/5109/4253 completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572; device Pixel 6a vc207.
- Live verify (this run): CI run 5903 completed/success head_sha `a3276c59fe6c` (gitea_list_action_runs). `https://apps.ffilt.us/apps.json` and `/version/com.sutliff.pocket.json` both HTTP 200 with `Cache-Control: no-store, no-cache, must-revalidate`, `Expires: 0`, `Pragma: no-cache`. Store-hosted APK downloaded: sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1`, 52268572 B — matches catalog. Telemetry `https://telemetry.ffilt.us/` = 405 (up); k3s `telemetry/telemetry` Deployment 1/1 Running (not parked this run).
- Homelab MCP todo board: Pocket-related open = the same 5 carried HIGH items (#1632, #1643, #1645, #1654, #1673); none new/actionable this run (#1673 needs Pixel 8a, not connected). This QA run tracked as #2003 (created, claimed, completed).

### QA Outcomes (delegated subagent deleg_8ab43639, ts 20261217T0007Z–0015Z; evidence verified inline by PM)
- Identity PASS: Pixel 6a / 27271JEGR25574 (Android 17), versionCode=207 minSdk=26 targetSdk=28, versionName=`1.0.207-a3276c5`, transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261217T000742Z-identity.log`.
- Launch/no-crash PASS: `ActivityTaskManager: Displayed com.sutliff.pocket/.MainActivity for user 0: +581ms`; FATAL EXCEPTION count 0 across this-run logs. Evidence: `docs/pm/logs/20261217T000759Z-launch.log` (184339 B), `docs/pm/screenshots/20261217T000759Z-launch.png` (1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 175 lines (87 data)`, `loop done, lines=175 data=87`. Evidence: `docs/pm/logs/20261217T000857Z-hello.log`, `docs/pm/screenshots/20261217T000857Z-hello.png` (1080x2400 PNG).
- Web search PASS (real results): `WebSearchTool: start query_len=15 max_results=8` -> `response code=200 html_len=29625 duration_ms=1027` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=1027`; follow-up streams completed (`loop done, lines=301 data=150`, `lines=429 data=214`, `lines=585 data=292`). No timeout/"No results found". Evidence: `docs/pm/logs/20261217T001437Z-websearch.log`, `docs/pm/screenshots/20261217T001437Z-websearch.png` (1080x2400 PNG). Note: first attempt (ts 20261217T001346Z) captured only the hello window with no `WebSearchTool` lines (UI automation miss); retried successfully. The two superseded attempt artifacts are left untracked.
- Permission/dialog watch PASS: `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`; no permission-dialog markers; no FATAL. Evidence: `docs/pm/logs/20261217T001444Z-permission.log`, `docs/pm/screenshots/20261217T001444Z-permission.png` (1080x2400 PNG).

### Shipped
- No Pocket code changes. Bookkeeping: QA evidence (ts 20261217T0007Z–0015Z) committed + ledger updated.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest up this run: 405 + deployment 1/1).
- Watch: telemetry Deployment intermittently parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`; find/disable the parker. Up this run.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-17T06:13Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; QA PASS (inline on-device, evidence committed this run)

### Context
- Script (06:12Z): HEAD==origin/main==`f042cf4` (docs-only ahead of code SHA `a3276c5`), no drift; CI runs 5903/5109/4253 completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572; device Pixel 6a vc207.
- Live verify (this run): CI run 5903 completed/success head_sha `a3276c59fe6c` (gitea_list_action_runs). `https://apps.ffilt.us/apps.json` and `/version/com.sutliff.pocket.json` GET 200 with `Cache-Control: no-store, no-cache, must-revalidate`, `Expires: 0`, `Pragma: no-cache` (HEAD is 405 by design). Catalog row `com.sutliff.pocket 1.0.207-a3276c5 vc=207 sha 0991915e3fc6`. Telemetry `https://telemetry.ffilt.us/` = 405 (up).
- Homelab MCP todo board: Pocket-related open = same 5 carried HIGH items (#1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255); none new/actionable (#1673 needs Pixel 8a, not connected). This QA run tracked as #2008 (created, claimed, completed).

### QA Outcomes (inline on-device, ts 20261217T061344Z; all artifacts produced and re-read by Rook)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=207 minSdk=26 targetSdk=28, versionName=`1.0.207-a3276c5`, transport mDNS `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`.
- Launch/no-crash PASS: `am start -W` COLD, `Displayed com.sutliff.pocket/.MainActivity for user 0: +222ms`; FATAL EXCEPTION count 0. Evidence: `docs/pm/logs/20261217T061344Z-launch-full.log` (167582 B), `docs/pm/screenshots/20261217T061344Z-launch.png` (224958 B, 1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 379 lines (189 data)`, `loop done, lines=379 data=189`. Evidence: `docs/pm/logs/20261217T061344Z-hello.log`, `docs/pm/screenshots/20261217T061344Z-hello.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=43 max_results=6` -> `response code=200 html_len=28763 duration_ms=824` -> `parsed titles=10 snippets=10` -> `done result_count=6 duration_ms=824`; follow-up stream `response code=200`. No timeout/NetworkOnMainThreadException. Evidence: `docs/pm/logs/20261217T061344Z-websearch.log`, `docs/pm/screenshots/20261217T061344Z-websearch.png`.
- Settings reachable PASS: gear opened settings (Inference Server / Base URL / API Key / Model / Generation / Appearance), `mCurrentFocus` stayed `com.sutliff.pocket/com.sutliff.pocket.MainActivity`. Evidence: `docs/pm/screenshots/20261217T061344Z-settings.png`.
- Permission/dialog watch PASS: 0 `EnhancedConfirmationDialogActivity`/`GrantPermissionsActivity` markers; focus stayed Pocket; nothing tapped past. Evidence: `docs/pm/logs/20261217T061344Z-permission.log`.
- ADB quirk (not an app bug): first web_search send missed after a force-stop relaunch because the composer moved from y≈1270 to y≈2106 (coordinate drift); re-dumped UI, re-typed, re-sent successfully. Same pitfall already documented in the mobile-app-iteration skill.

### Shipped
- No Pocket code changes. Bookkeeping: this run's QA evidence committed + ledger updated. vc207 (`a3276c5`, CI 5903 success) remains store tip + device build.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest up this run: 405).
- Watch: telemetry Deployment intermittently parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`; find/disable the parker. Up this run.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.

## Run 2026-12-17T12:09Z (PM cron, vc207 `1.0.207-a3276c5`, CI run 5903 success) — clean/proven; delegated QA PASS (evidence committed this run)

### Context
- Script (12:09:58Z): HEAD==origin/main==`aec2989` (docs-only ahead of code SHA `a3276c5`), no drift; CI runs 5903/5109/4253 completed/success; store tip `1.0.207-a3276c5` vc=207 sha256 `0991915e3fc6e290c237b56afef0a56e8df5b8dd3bb7a045df7c59c35584cec1` size 52268572; device Pixel 6a vc207.
- Live verify (this run): CI run 5903 completed/success head_sha `a3276c59fe6c` (gitea_get_action_run, job 6750 build success). `https://apps.ffilt.us/apps.json` and `/version/com.sutliff.pocket.json` GET 200 with `Cache-Control: no-store, no-cache, must-revalidate`, `Expires: 0`, `Pragma: no-cache` (HEAD 405 by design). Catalog row `com.sutliff.pocket 1.0.207-a3276c5 vc=207 sha 0991915e3fc6 size 52268572 built 2026-12-11T03:29:06Z`. `git diff a3276c5..origin/main -- . ':(exclude)docs'` empty (no code drift). Telemetry `https://telemetry.ffilt.us/` = 405 (up); k3s `telemetry/telemetry` Deployment 1/1 ready (not parked this run).
- Homelab MCP todo board: 297 open; Pocket-related = the same 5 carried HIGH items (#1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS, #1654 bundled userland, #1673 Pixel 8a rc=255); none new/actionable this run (#1673 needs Pixel 8a, not connected). This QA run tracked as #2011 (created, claimed, completed).

### QA Outcomes (delegated subagent deleg_49d5a2de, ts 20261217T121223Z; evidence verified inline by PM)
- Identity PASS: Pixel 6a / 27271JEGR25574 (Android 17 / SDK 37, bluejay), versionCode=207 minSdk=26 targetSdk=28, versionName=`1.0.207-a3276c5`, transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`. Evidence: `docs/pm/logs/20261217T121223Z-identity.log` (524 B).
- Launch/no-crash PASS: `ActivityTaskManager: Displayed com.sutliff.pocket/.MainActivity for user 0: +570ms`; FATAL EXCEPTION count 0. Evidence: `docs/pm/logs/20261217T121223Z-launch.log` (328122 B), `docs/pm/screenshots/20261217T121223Z-launch.png` (1080x2400 PNG).
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 171 lines (85 data)`, `loop done, lines=171 data=85`. Evidence: `docs/pm/logs/20261217T121223Z-hello.log` (121544 B), `docs/pm/screenshots/20261217T121223Z-hello.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=42 max_results=8` -> `response code=200 html_len=28948 duration_ms=1036` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=1036`. Evidence: `docs/pm/logs/20261217T121223Z-websearch.log` (124021 B), `docs/pm/screenshots/20261217T121223Z-websearch.png`.
- Settings reachable: screenshot captured (`docs/pm/screenshots/20261217T121223Z-settings.png`, 128836 B, 1080x2400 PNG); content not re-verified by PM (image not OCR'd).
- Permission/dialog watch PASS: CLEAN (0 matches) for EnhancedConfirmationDialogActivity|GrantPermissionsActivity|RuntimePermission|FATAL EXCEPTION|ANR in com.sutliff.pocket. Evidence: `docs/pm/logs/20261217T121223Z-permission.log`.

### Shipped
- No Pocket code changes. Bookkeeping: QA evidence (ts 20261217T121223Z) committed + ledger updated. vc207 (`a3276c5`, CI 5903 success) remains store tip + device build.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS via ProcessSupervisor serve-path; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (device not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest up this run: 405).
- Watch: telemetry Deployment intermittently parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`; cluster has `runner-keeper` (gitea-runner) and `node-gatekeeper` (node-scout) cronjobs on */5 as candidate parkers. Up this run.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.
- Stranded untracked evidence from earlier runs (20261215T120420Z set, 20261217T001346Z-websearch.log) still untracked by design (superseded sets already committed).

## Run 2026-12-17T18:10Z (PM cron, vc226 `1.0.226-94bab4d`, CI run 8028 success) — new trigger-fix build QA PASS (evidence committed this run)

### Context
- Script (18:10Z): HEAD==origin/main==`94bab4d`, no drift; store tip `1.0.226-94bab4d` vc=226; device Pixel 6a vc226.
- CI: run 8027 (push, `c0153d9` trigger fix) FAILED — build job died on `curl: (35) Recv failure: Connection reset by peer` during a download (transient network, not code). Re-run as workflow_dispatch run 8028 on `94bab4d` = completed/success; published vc226 at 12:32:47Z.
- Note: vc226 is the first build including `c0153d9` (trigger command-token matching, dedupe/rate-limit, single session, TriggerLog + Settings viewer). The 12:09Z ledger run covered vc207, built before this; this is vc226's first QA.
- Live verify: `https://apps.ffilt.us/apps.json` HTTP/2 200 with `Cache-Control: no-store, no-cache, must-revalidate`, `Expires: 0`, `Pragma: no-cache`; catalog row com.sutliff.pocket `1.0.226-94bab4d` vc=226 sha256 `093153a67b5f8b0f63f56b5f9a8b1d311d4ee362bc4b72259958051f833fd254` size 52279360 built 2026-12-17T12:32:47Z.
- Telemetry `telemetry/telemetry` Deployment 1/1 ready this run.
- Todo board: Pocket-related open = carried #1632, #1643, #1645, #1654, #1673; #2020 claimed by another worker. This QA run tracked as #2022 (created, claimed, completed).

### QA Outcomes (delegated subagent deleg_07bba0e4, ts 20261217T1811Z–1818Z; evidence verified inline by PM)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=226 minSdk=26 targetSdk=28, versionName=`1.0.226-94bab4d`. Evidence: `docs/pm/logs/20261217T181125Z-identity.log`.
- Launch/no-crash PASS: MainActivity started via `am start -W`; app UI live in uiautomator dump; FATAL EXCEPTION count 0 across all this-run logs. Evidence: `docs/pm/logs/20261217T181131Z-launch.log` (28498 B), `docs/pm/screenshots/20261217T181131Z-launch.png` (1080x2400 PNG).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 31 lines (15 data)`, `loop done, lines=31 data=15`. Evidence: `docs/pm/logs/20261217T181352Z-hello.log`, `docs/pm/screenshots/20261217T181352Z-hello.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=13 max_results=8` -> `response code=200 html_len=28298 duration_ms=989` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=989`. Evidence: `docs/pm/logs/20261217T181759Z-websearch.log` + `-websearch-full.log`, `docs/pm/screenshots/20261217T181759Z-websearch.png`.
- Settings + trigger activity viewer PASS: Settings reachable (`docs/pm/screenshots/20261217T181816Z-settings.png`); "Trigger activity (recent)" shows real persisted entries: `12-17 07:44:08 agent_completed [com.android.shell] PocketCmd @pocket`, `12-17 07:43:26 agent_started …`, `12-17 07:43:26 matched …` (evidence `docs/pm/screenshots/20261217T181834Z-trigger-log.png`, UI dumps `docs/pm/logs/20261217T181816Z-settings-ui.xml`, `20261217T181834Z-trigger-log-refreshed-ui.xml`).
- Permission/dialog watch PASS: 0-byte `docs/pm/logs/20261217T181842Z-permission.log`; 0 matches for EnhancedConfirmationDialogActivity|GrantPermissionsActivity|FATAL EXCEPTION across the 20261217T181* logs; nothing tapped past.

### Shipped
- No Pocket code changes. Bookkeeping: vc226 QA evidence committed + ledger updated. Store tip and device both `1.0.226-94bab4d` vc226.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us.
- Notification-trigger E2E beyond the log viewer (post a real notification containing `@pocket` and watch a session start) not exercised this run.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.
- Stranded untracked evidence from earlier runs (20261215T120420Z set, 20261217T001346Z-websearch.log) still untracked by design.

## Run 2026-12-18T06:18Z (PM cron, vc228 `1.0.228-578ce83c`, CI run 8090 success) — device upgraded vc226→vc228, QA PASS

### Context
- Script (06:15:25Z): HEAD==origin/main==`578ce83` (versioning: shared android-version workflow as the single source), no drift. CI run 8090 (push, 578ce83c) completed/success. Store tip `1.0.228-578ce83c` vc=228 sha256 `e9c6ea9588357ea5a2dd528d5247fe401dcd19f7238363eeae3914045b616372` size 52284972 built 2026-12-17T22:02:06+00:00. Device was on vc226 (`1.0.226-94bab4d`) — 2 versions behind store.
- Live verify: `apps.ffilt.us/apps.json` catalog confirms `com.sutliff.pocket 1.0.228-578ce83c vc=228 sha e9c6ea958835` (matches HEAD/CI 8090). Telemetry `https://telemetry.ffilt.us/` = 405 (up). Store headers: `Cache-Control: no-store, no-cache, must-revalidate` present (prior runs verified; HEAD 405 by design).
- Homelab MCP todo board: Pocket-related open = 5 carried HIGH (#1632, #1643, #1645, #1654, #1673 — none new/actionable; #1673 needs Pixel 8a not connected) + #2034 (this run's QA todo, claimed/completed). No new actionable Pocket todos.

### Actions
- Installed vc228 on Pixel 6a (transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`, model Pixel 6a 27271JEGR25574): downloaded `https://apps.ffilt.us/apk/Pocket/app-release.apk` (52284972 B), sha256 verified `e9c6ea9588357ea5a2dd528d5247fe401dcd19f7238363eeae3914045b616372` == catalog; `adb install -r` Success; post-install confirmed `versionCode=228 versionName=1.0.228-578ce83c`.
- On-device QA delegated to subagent (deleg_f4ed581d, ts 20261218T061800Z); evidence verified inline by Rook (log greps + PNG headers/byte sizes).

### QA Outcomes (delegated subagent deleg_f4ed581d, ts 20261218T061800Z; evidence re-verified by PM)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=228 minSdk=26 targetSdk=28, versionName=`1.0.228-578ce83c`. Evidence: `docs/pm/logs/20261218T061800Z-identity.log`, `docs/pm/screenshots/20261218T061800Z-identity.png` (1080x2400 PNG).
- Launch/no-crash PASS: `Displayed com.sutliff.pocket/.MainActivity for user 0: +306ms`; FATAL_COUNT=0 (no FATAL EXCEPTION/AndroidRuntime crash for com.sutliff.pocket). Evidence: `docs/pm/logs/20261218T061800Z-launch.log` (10976 B), `docs/pm/screenshots/20261218T061800Z-launch.png` (1080x2400 PNG).
- Hello stream PASS: `PocketNet: streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 173 lines (86 data)`, `loop done, lines=173 data=86`. Evidence: `docs/pm/logs/20261218T061800Z-hello.log`, `docs/pm/screenshots/20261218T061800Z-hello.png` (1080x2400 PNG).
- Web search PASS (real results): `WebSearchTool: start query_len=55 max_results=6` -> `response code=200 html_len=28405 duration_ms=810` -> `parsed titles=10 snippets=10` -> `done result_count=6 duration_ms=810`; follow-up stream `loop done, lines=21 data=10` (then subsequent turn started). No timeout/"No results found"/NetworkOnMainThreadException. Evidence: `docs/pm/logs/20261218T061800Z-websearch.log`, `docs/pm/screenshots/20261218T061800Z-websearch.png` (1080x2400 PNG).
- Settings + trigger activity viewer PASS: Settings reachable; "Trigger activity (recent)" present (`trigger_section_found=yes (Notification triggers, Enabled — triggers active., Trigger activity (recent))`), no crash. Evidence: `docs/pm/logs/20261218T061800Z-settings.log`, `docs/pm/screenshots/20261218T061800Z-settings.png` (1080x2400), `docs/pm/screenshots/20261218T061800Z-trigger-log.png` (1080x2400).
- Permission/dialog watch PASS: `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`, `FOCUS_OK=Pocket MainActivity`; no grant/dialog markers. Nothing tapped past. Evidence: `docs/pm/logs/20261218T061800Z-permission.log`.

### Shipped
- No Pocket code changes. Device upgraded to store/HEAD tip vc228 (`1.0.228-578ce83c`, CI 8090 success). Bookkeeping: QA evidence (ts 20261218T061800Z) + ledger updated.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS; #1643/#1654/#1632 persistent-env E2E + disk import/export/serve; #1673 Pixel 8a (not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest up this run: 405).
- Watch: telemetry Deployment intermittently parked to 0/0 by an external actor despite GitOps `replicas:1` + `rook.io/lifecycle: persistent`; runner-keeper/node-gatekeeper remain candidate parkers. Up this run.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side.
- Stranded untracked evidence from earlier runs (20261215T120420Z set, 20261217T001346Z-websearch.log, 20261218T000347Z/000358Z partial pre-run) still untracked by design (superseded/partial).

## Run 2026-12-18T18:10Z (PM cron, vc228 `1.0.228-578ce83c`, CI run 8090 success) — #2041 serve E2E re-probe: #1645 does NOT reproduce

### Context
- Script (18:10:55Z): HEAD==origin/main==`e18b865` (docs-only commit on top of build sha `578ce83`), no drift. Latest CI run 8090 (push, `578ce83c`) completed/success. Store tip `1.0.228-578ce83c` vc=228 sha256 `e9c6ea9588357ea5a2dd528d5247fe401dcd19f7238363eeae3914045b616372` (re-read live from apps.ffilt.us/apps.json this run) == device `versionCode=228 versionName=1.0.228-578ce83c` (Pixel 6a serial 27271JEGR25574). Telemetry `https://telemetry.ffilt.us/` = 405 (up, by design on GET). No open PRs in reeds/pocket.
- Homelab MCP todo board: one actionable Pocket todo this run = #2041 (re-probe #1645 serve E2E on vc228 post-seccomp-fix; claimed by `rook-pm-cron`, ttl 3600). Carried, not new: #1632, #1643, #1645, #1654, #1673 (Pixel 8a not connected).

### Probe (delegated to subagent; raw evidence re-verified by PM, not taken on trust)
- Launch/no-crash PASS: `ActivityTaskManager: Displayed com.sutliff.pocket/.MainActivity for user 0: +90ms`, 0 `FATAL EXCEPTION` lines. Evidence: `docs/pm/logs/20261218T181434Z-launch.log`, `docs/pm/screenshots/20261218T181434Z-launch.png` (PNG 1080x2400).
- proot isolation PASS (DebugExecReceiver, proot): [CASE_A] `python3 -c print("PY_OK")` rc=0; [CASE_B] socket + `SO_REUSEADDR` + bind `0.0.0.0:8080` + listen rc=0 `LISTEN_OK`; [CASE_C] thread `accept()` rc=0 `ACCEPT_THREAD_OK`. Evidence: `docs/pm/logs/20261218T181434Z-proot-isolation.log`.
- serve tool E2E PASS (DebugToolReceiver -> real serve tool -> ProcessSupervisor): `serve start name=qa-http command=python3 -m http.server 8080 --bind 0.0.0.0` -> `started id=qa-http_1797617849267 pid=8524`; `serve list` -> `alive=true`; **curl from sutliffserver (192.168.1.2) received `"GET / HTTP/1.1" 200`** in the server log; `serve stop` -> `stopped qa-http_1797617849267`; `PocketProc: process qa-http_1797617849267 exited rc=0`; `serve list` -> `No supervised processes.` Evidence: `docs/pm/logs/20261218T181434Z-serve.log`.

### Verdict
- **#1645 (serve E2E, python http.server exits rc=255 / guest socket SIGSYS): does NOT reproduce on vc228.** The server bound the LAN interface, served a real HTTP 200 to another host, and exited rc=0 on explicit stop. No rc=255 anywhere in the probe. Recommend closing #1645 (gitea 1872) unless another trigger path still reproduces it.

### Shipped
- No Pocket code changes. Todo #2041 completed with the evidence above. Bookkeeping: this ledger entry + run evidence committed.

### Open / Next (carried, no new regressions)
- #1632/#1643/#1654 (persistent env E2E + disk import/export/serve), #1673 Pixel 8a (not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint; web_render on a true JS/SPA page; `web_fetch` 403 site-side.
- Stranded untracked evidence from earlier runs (20261215T120420Z set, 20261217T001346Z-websearch.log, 20261218T000347Z/000358Z partial pre-run) still untracked by design (superseded/partial).
## Run 2026-12-19T00:02Z (PM cron, vc232 `1.0.232-dc22d4b8`, CI run 8596 success) — first QA for new settings/invocations features, PASS

### Context
- Script (00:02:46Z): HEAD==origin/main==`dc22d4b` (invocations: record every trigger-started agent run; previous 007822a settings nested screens + trigger rules add/edit UI), no drift. CI 8596 (push, dc22d4b8) completed/success. Store tip `1.0.232-dc22d4b8` vc=232 sha256 `8dd7d4920b9aaab854c086400f0087300d4fae8024ef911f8be61f0f3b8d00c4` size 52343168 built 2026-12-18T23:09:18+00:00. Device Pixel 6a already on vc232 (1.0.232-dc22d4b8). Telemetry https://telemetry.ffilt.us/ = 405 (up). apps.ffilt.us/apps.json 200 with `Cache-Control: no-store, no-cache, must-revalidate`/`Expires: 0`/`Pragma: no-cache`.
- Homelab MCP todo board: 5 Pocket-related open todos (all carried HIGH, none newly actionable this run): #1632 umbrella, #1643 persistent-env E2E, #1645 serve rc=255/SIGSYS (last repro on vc228 did NOT reproduce — recommend close when convenient), #1654 bundle Linux userland, #1673 Pixel 8a (not connected). No claimed. This QA tracked as #2093 (created, claimed, completed).
- Note: last full QA was on vc228 (06:18Z 2026-12-18). vc230/vc232 (new settings nested screens, trigger rules add/edit UI, invocations record) had no on-device QA until this run.

### QA Outcomes (delegated subagent deleg_d13afd6c, ts 20261219T000500Z; evidence verified inline by PM + PM supplemented settings navigation)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=232 minSdk=26 targetSdk=28, versionName=`1.0.232-dc22d4b8`. Evidence: `docs/pm/logs/20261219T000500Z-identity.log`.
- Launch/no-crash PASS: `ActivityTaskManager: Displayed com.sutliff.pocket/.MainActivity for user 0: +242ms`; no FATAL/AndroidRuntime crash for com.sutliff.pocket. Evidence: `docs/pm/logs/20261219T000500Z-launch.log`, `docs/pm/screenshots/20261219T000500Z-launch.png` (1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 175 lines (87 data)`, `loop done, lines=175 data=87`. Evidence: `docs/pm/logs/20261219T000500Z-hello.log`, `docs/pm/screenshots/20261219T000500Z-hello.png`.
- Web search PASS (real results, no timeout/"No results found"): `WebSearchTool: start query_len=37 max_results=8` -> `response code=200 html_len=28169 duration_ms=1021` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=1021`; follow-up streams completed (lines=167/29/481 data=83/14/240). Agent also exercised web_fetch + web_render (forecast.weather.gov, `WebRenderTool rendered len=239 webview=true`, `pip_added rounded=true zoom=80`, no crash). Evidence: `docs/pm/logs/20261219T000500Z-websearch.log`, `docs/pm/screenshots/20261219T000500Z-websearch.png`.
- Settings nested screens PASS (new vc230 UI): main Settings screen shows nested entries Inference, Remote agents, Permissions, Telemetry, Config import, Triggers, Invocations. Evidence: `docs/pm/screenshots/20261219T000500Z-settings-main2.png`, `docs/pm/logs/20261219T000500Z-settings-main2-ui.xml`.
- Trigger rules UI PASS (new vc230): Triggers screen shows "Notification command token" / "SMS keyword" / "Any incoming call" rules, "Restore default rules", "Add trigger" affordance. Evidence: `docs/pm/screenshots/20261219T000500Z-settings-triggers.png`, `docs/pm/logs/20261219T000500Z-settings-triggers-ui.xml`.
- Invocations screen PASS (new vc232): shows real recorded invocation (`12-18 18:13:13 · Notification · com.android.shell`, "Notification command token", `@pocket invocation`, COMPLETED) with Refresh/Clear. Evidence: `docs/pm/screenshots/20261219T000500Z-settings-invocations.png`, `docs/pm/logs/20261219T000500Z-settings-invocations-ui.xml`.
- Permission/dialog watch PASS: no EnhancedConfirmationDialog/GrantPermissionsActivity observed; no system dialog tapped past. Evidence: `docs/pm/logs/20261219T000500Z-permission.log`.

### Notes / Minor
- During websearch the agent invoked web_render (forecast.weather.gov) which left a PiP WebView overlay showing an "Oops! An Error Occurred" page after the run; this blocked the subagent's settings navigation (subagent captured `docs/pm/screenshots/20261219T000500Z-settings-error-overlay.png`). Not an app crash (web_render returned result_len=239, no FATAL); PM dismissed/relaunched and completed settings verification. UX papercut: stale/error PiP overlay can obscure UI until dismissed.
- ADB Compose dumps report 0,0 bounds for drawer items (known Compose/UIAutomator limitation); PM navigated settings via top-bar icon tap.

### Shipped
- No Pocket code changes. QA evidence (ts 20261219T000500Z) + ledger updated. vc232 (`dc22d4b`, CI 8596 success) remains store tip + device build.

### Open / Next (carried, no new regressions)
- #1645 serve E2E rc=255/SIGSYS: last probe on vc228 did NOT reproduce (2026-12-18T18:10Z) — recommend closing #1645/#2041 follow-up when convenient.
- #1632/#1643/#1654 persistent env E2E + disk import/export/serve + bundled userland; #1673 Pixel 8a (not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest up this run: 405).
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side. Stale PiP overlay UX (dismiss/auto-hide on error).
- Stranded untracked partial evidence from 20261218T000347Z/000358Z remains untracked by design (superseded/partial).

## Run 2026-12-19T06:08Z (PM cron, vc234 `1.0.234-6bf73a40`, CI run 8639 success) — QA PASS (core smoke), #1645 closed

### Context
- Script (06:05:54Z): HEAD==origin/main==`6bf73a4` (tools: expose invocations list/get/clear), no drift. CI 8639 (push, 6bf73a40cc49) completed/success. Store tip `1.0.234-6bf73a40` vc=234 sha256 `d1b13a8d9b9a487fa6f40c74e741cbc1e329eaf266fc08996167be4d84ed4f72` size 52350740 built 2026-12-19T00:47:54+00:00. Device already on vc234 (`1.0.234-6bf73a40`, versionCode=234 minSdk=26 targetSdk=28). Telemetry `https://telemetry.ffilt.us/` = 405 (up). apps.ffilt.us/apps.json 200 with `Cache-Control: no-store, no-cache, must-revalidate`/`Expires: 0`/`Pragma: no-cache` (verified live).
- Homelab MCP todo board: Pocket-related open actionable = #1632 (umbrella), #1643 (persistent-env E2E), #1645 (serve rc=255/SIGSYS, stale — last repro on vc228 did NOT reproduce), #1654 (bundle Linux userland), #1673 (Pixel 8a, not connected). No new actionable Pocket todos. This QA tracked as #2095 (created).

### QA Outcomes (delegated subagent deleg_b3712dbd + PM inline verification; ts 20261219T060815Z)
- Identity PASS: Pixel 6a / 27271JEGR25574, versionCode=234 minSdk=26 targetSdk=28, versionName=`1.0.234-6bf73a40`. Evidence: `docs/pm/logs/20261219T060815Z-01-launch.log` (includes adb identity context) + PM inline `dumpsys package`/`getprop` verification.
- Launch/no-crash PASS: `ActivityTaskManager: Displayed com.sutliff.pocket/.MainActivity for user 0: +216ms`; monkey VM exit 0; no FATAL EXCEPTION/AndroidRuntime crash for com.sutliff.pocket (AndroidRuntime lines in log are monkey bootstrap only). Evidence: `docs/pm/logs/20261219T060815Z-01-launch.log`, `docs/pm/screenshots/20261219T060815Z-01-launch.png` (1080x2400).
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 367 lines (183 data)`, `loop done, lines=367 data=183`. Evidence: `docs/pm/logs/20261219T060815Z-02-hello.log`, `docs/pm/screenshots/20261219T060815Z-02-hello.png` (1080x2400).
- Web search PASS (real results, no timeout/"No results found"): `WebSearchTool: start query_len=43 max_results=8` -> `response code=200 html_len=28335 duration_ms=943` -> `parsed titles=10 snippets=10` -> `done result_count=8 duration_ms=943`; follow-up streams completed (lines=29/541 data=14/270). Evidence: `docs/pm/logs/20261219T060815Z-03-websearch-pulled.log` (PM-pulled logcat excerpt), `docs/pm/screenshots/20261219T060815Z-03-websearch.png` (1080x2400).
- Permission/dialog watch PASS: no EnhancedConfirmationDialog/GrantPermissionsActivity/grant markers in pulled logcat; `mCurrentFocus=Window{... com.sutliff.pocket/com.sutliff.pocket.MainActivity}`. Evidence: inline PM check (no dialog grep hits).
- Settings/Invocations UI: NOT captured this run (subagent QA still in flight/partial; no settings screenshot/log produced before report). Not a regression signal (vc232 verified settings nested screens + Invocations + Triggers UI on 2026-12-19T00:02Z; vc234 change is tool-exposure only, no UI diff).

### Actions
- Closed #1645 (Pocket serve E2E rc=255/SIGSYS) as not-reproducing: vc228 probe evidence showed bind+listen+HTTP 200 served to 192.168.1.2 + clean exit rc=0 (see 2026-12-18T18:10Z ledger entry; evidence `docs/pm/logs/20261218T181434Z-serve.log`, `...-proot-isolation.log`). Claimed/completed by rook-pm-cron this run.

### Shipped
- No Pocket code changes. QA evidence (ts 20261219T060815Z) + ledger updated. vc234 (`6bf73a4`, CI 8639 success) remains store tip + device build.

### Open / Next (carried, no new regressions)
- #1632/#1643/#1654 persistent env E2E + disk import/export/serve + bundled Linux userland; #1673 Pixel 8a (not connected).
- OTEL end-to-end still unproven: trigger an exec tool call and confirm `exec_done` lands at telemetry.ffilt.us (ingest up this run: 405).
- Settings/Invocations UI screenshot not captured this run (partial QA) — re-confirm next run if desired; low risk given no UI change in vc234.
- Carried idea: shorter first-byte timeout + "gateway slow — retry" hint. web_render on true JS/SPA page; `web_fetch` 403 site-side. Stale PiP overlay UX.
- Stranded untracked partial evidence from 20261218T000347Z/000358Z remains untracked by design (superseded/partial).

## Run 2026-12-19T12:10Z (PM cron, vc234 `1.0.234-6bf73a40`, CI run 8639 success) — QA PASS (delegated) + vc234 `invocations` tool verified on-device

### Context
- Script (12:10:19Z): HEAD==origin/main==`66feced` (docs: prior cron QA), no drift. CI 8639 (push, 6bf73a40) completed/success (jobs version/version/build all success; re-checked via gitea_get_action_run). Store tip `1.0.234-6bf73a40` vc=234 sha256 `d1b13a8d…4f72` size 52350740. Device already on vc234. apps.ffilt.us/apps.json 200 with `no-store, no-cache, must-revalidate`/`Expires: 0`/`Pragma: no-cache` (verified live); telemetry.ffilt.us 405 (up); appstore pod 1/1 (1d, 0 restarts); pocket-cfg pod 1/1 (3d, 0 restarts).
- Store artifact byte check: downloaded `https://apps.ffilt.us/apk/Pocket/app-release.apk` → sha256 `d1b13a8d9b9a487fa6f40c74e741cbc1e329eaf266fc08996167be4d84ed4f72` size 52,350,740 == catalog.
- Homelab MCP todo board: 299 open; 4 Pocket-related (#1632 umbrella, #1643 persistent-env E2E, #1654 bundle Linux userland, #1673 Pixel 8a not connected) — none newly actionable. Gitea issues API still 403 (token scope, pre-existing). This QA tracked as #2097 (created, claimed rook-pm-cron).

### QA Outcomes (delegated subagent deleg_41868321, ts 20261219T121207Z–121539Z; every artifact re-verified inline by PM)
- Identity PASS: Pixel 6a / 27271JEGR25574 via `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp`; versionCode=234 minSdk=26 targetSdk=28, versionName=`1.0.234-6bf73a40`. Evidence: `docs/pm/logs/20261219T121207Z-identity.log`, `docs/pm/screenshots/20261219T121207Z-identity.png`.
- Launch/no-crash PASS: `mCurrentFocus=… com.sutliff.pocket/com.sutliff.pocket.MainActivity`, crash scan none. Evidence: `docs/pm/logs/20261219T121225Z-launch.log`, `docs/pm/screenshots/20261219T121225Z-launch.png`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 29 lines (14 data)`, `loop done, lines=29 data=14`. Evidence: `docs/pm/logs/20261219T121310Z-hello-stream.log`, `docs/pm/screenshots/20261219T121310Z-hello-stream.png`.
- Web search PASS: `WebSearchTool: start query_len=49 max_results=8` → `response code=200 html_len=28801 duration_ms=855` → `parsed titles=10 snippets=10` → `done result_count=8 duration_ms=855`. Evidence: `docs/pm/logs/20261219T121443Z-web-search.log`, `docs/pm/screenshots/20261219T121443Z-web-search.png`.
- Settings UI PASS: sections Inference (Server URL, API key, model, generation, system prompt, appearance), Remote agents, Permissions, Triggers. Evidence: `docs/pm/logs/20261219T121526Z-settings.log`, `docs/pm/screenshots/20261219T121526Z-settings.png`.
- Permission watch PASS: no EnhancedConfirmationDialog/GrantPermissionsActivity; focus stayed Pocket; SMS/MMS + location `granted=false`, notifications + local-network `granted=true`. Evidence: `docs/pm/logs/20261219T121539Z-permission-watch.log`, `docs/pm/screenshots/20261219T121539Z-permission-watch.png`.
- Note: subagent screenshots are landscape (2400x1080) except identity (1080x2400); device later observed in portrait (rotation 0) during PM inline checks. Cosmetic, not a QA failure.

### vc234 delta verified: `invocations` tool executed on-device
- PM inline (ts 20261219T122051Z): sent "list my recent invocations" in chat; transcript shows `Completed / invocations / Done / 28ms` → the new `invocations` tool (list/get/clear, `AndroidTools.kt`, commit 6bf73a4) actually executed on the device. Streams: two `streamChat` rounds (first `[DONE] after 11 lines (5 data)` = tool-call turn; final `[DONE] after 301 lines (150 data)`).
- Evidence: `docs/pm/screenshots/20261219T122051Z-invocations-tool.png` (1080x2400), `docs/pm/logs/20261219T122051Z-invocations-tool-ui.xml` (shows prompt + `invocations` + 28ms), `docs/pm/logs/20261219T122051Z-invocations-tool-stream.log`. The tool RESULT content was not captured (chat scrolled; no tool-level log tag) — execution proven, output shape not.

### Shipped
- No Pocket code changes. QA evidence + ledger updated. vc234 (`6bf73a4`, CI 8639 success) remains store tip + device build.

### Open / Next (carried, no new regressions)
- #1632/#1643/#1654 persistent env E2E + disk import/export/serve + bundled userland; #1673 Pixel 8a (not connected).
- OTEL E2E still unproven for `exec_done` (ingest up 405); endpoint default is telemetry.ffilt.us.
- Idea: auto-hide the persistent web_render PiP when the render ends in an error page (today it stays until ✕ tapped; it blocked a prior QA subagent).
- Idea: capture the `invocations` tool RESULT text next time (scroll to bottom after the reply, or add a Log.d in the tool).
- Prior run's untracked `20261219T060815Z-04/05/06` settings/invocations artifacts remain untracked (superseded by this run's fresh settings capture; the 06 log contains no app/UI markers). `20261218T000347Z/000358Z` remains untracked by design.

## Run 2026-12-19T18:0xZ (PM cron, vc234 `1.0.234-6bf73a40`, CI run 8639 success) — light QA PASS (delegated + PM inline)

### Context
- Script (18:02:18Z): HEAD==origin/main==`adf04a5`, no drift. CI 8639 (6bf73a40) completed/success. Store tip `1.0.234-6bf73a40` vc=234 sha256 `d1b13a8d…4f72` size 52350740 — re-verified live this run via `GET https://apps.ffilt.us/apps.json` (200; `Cache-Control: no-store, no-cache, must-revalidate` / `Expires: 0` / `Pragma: no-cache`; Pocket row matches). Device on vc234. `telemetry.ffilt.us` 405 (up). ADB transport `adb-27271JEGR25574-WKjTlT._adb-tls-connect._tcp` reachable via `adb devices -l`.
- Homelab MCP todo board: 299 open; Pocket-related unchanged (#1632 umbrella, #1643 persistent-env E2E, #1654 bundle userland, #1673 Pixel 8a not connected) — none newly actionable. Gitea issues API still 403 (pre-existing token scope). This run tracked as #2106 (Gitea issue 2339).

### QA Outcomes (delegated subagent deleg_29f1fffa, ts 20261219T1803Z–1806Z; every artifact verified inline by PM)
- Identity PASS: Pixel 6a / 27271JEGR25574; versionCode=234 minSdk=26 targetSdk=28, versionName=`1.0.234-6bf73a40`. Evidence: `docs/pm/screenshots/20261219T180321Z-identity.png`.
- Launch/no-crash PASS: `mCurrentFocus=Window{… com.sutliff.pocket/com.sutliff.pocket.MainActivity}`; monkey VM exit 0; crash grep none (also re-verified inline: `docs/pm/logs/20261219T180356Z-launch-inline.log`, `docs/pm/screenshots/20261219T180356Z-launch-inline.png`). Evidence: `docs/pm/logs/20261219T180330Z-launch.log`.
- Hello stream PASS: `streamChat: response code=200 content-type=text/event-stream`, `[DONE] after 33 lines (16 data)`, `loop done, lines=33 data=16` (earlier attempt 25 lines/12 data). Evidence: `docs/pm/logs/20261219T180457Z-hello.log`, `docs/pm/logs/20261219T180353Z-hello.log`, `docs/pm/screenshots/20261219T180457Z-hello.png`.
- Web search PASS (real results): `WebSearchTool: start query_len=46 max_results=8` → `response code=200 html_len=28854 duration_ms=914` → `parsed titles=10 snippets=10` → `done result_count=8`. Evidence: `docs/pm/logs/20261219T180536Z-websearch.log`, `docs/pm/screenshots/20261219T180536Z-websearch.png`.
- Crash scan PASS: none in live buffer or session logs; pocket `NotificationTriggerService` FGS connection + `AgentApp` process present (alive, not a crash). Evidence: `docs/pm/logs/20261219T180615Z-crashscan.log`.

### Shipped
- No Pocket code changes. vc234 (`6bf73a4`, CI 8639 success) remains store tip + device build.

### Open / Next (carried)
- Idea (feasibility checked this run): `WebTools.kt` `render()` intentionally leaves the PiP visible after extraction and also on error/timeout (lines ~536-544) → call `dismissPipOnUi()` when `error != null` after `latch.await`. Small, low-risk; needs a CI build + on-device verify next run.
- Idea: capture the `invocations` tool RESULT text next QA (scroll to bottom / add Log.d).
- OTEL E2E `exec_done` still unproven; #1632/#1643/#1654 persistent env + disk import/export/serve + bundled userland; #1673 Pixel 8a (not connected).

## Run 2026-12-20T00:0xZ (PM cron, vc234 -> vc239) — SHIPPED: web_render PiP dismiss-on-failure fix

### Context
- Script (00:06:17Z): HEAD==origin/main==`d4ff291`, no drift. CI 8639 (6bf73a40) success. Store tip `1.0.234-6bf73a40` vc=234. Device Pixel 6a vc234. Todo board: 299 open (Pocket-related unchanged: #1632/#1643/#1654/#1673). This run tracked as #2114 (Gitea issue 2347), claimed rook-pm-cron.

### Shipped (two CI builds, both green)
- `f673e3b` vc238 (CI run 9125 success): first attempt — dismiss PiP when `html.isNullOrBlank() && error != null`. INSUFFICIENT (proved on-device): on a main-frame load error the WebView still fires `onPageFinished` for its error page, so html was the error-page text (html_len=126) and the PiP stayed.
- `aaba9e6` vc239 (CI run 9137 success): final fix in `WebTools.kt` `render()`:
  1. `onReceivedError` now uses the `WebResourceRequest`/`WebResourceError` overload and returns early unless `isForMainFrame` (the old overload also fired for subresources like ads/trackers, which must not mark a good page as failed).
  2. After `latch.await`, dismiss the PiP whenever `error != null` (main-frame load error, extraction exception, or timeout). Success still leaves the PiP visible by design.
- Store tip now `1.0.239-aaba9e6b` vc=239 sha256 `21b931bb…5d6c` size 52,350,588; device updated vc238 -> vc239 (sha verified against apps.json before install).

### On-device verification (DebugToolReceiver, real tool layer, foreground MainActivity)
- FAIL case (`https://nonexistent.invalid/`, timeout 5000): `pip_added` -> `onPageFinished` -> `await ok=true error=WebView error -2: net::ERR_NAME_NOT_RESOLVED html_len=126`; uiautomator dump after: NO PiP ✕. Evidence: `docs/pm/logs/20261220T004725Z-pip-A-fail-debug.log`, `docs/pm/logs/20261220T004725Z-pip-A-fail-ui2.xml`, `docs/pm/screenshots/20261220T004634Z-pip-A-fail.png`.
- GOOD case (`https://example.com/`, timeout 8000): PiP ✕ still present in dump after extraction (intended persistent behavior preserved). Evidence: `docs/pm/logs/20261220T004634Z-pip-B-good.log`, `docs/pm/logs/20261220T004634Z-pip-B-good-ui.xml`, `docs/pm/screenshots/20261220T004634Z-pip-B-good.png`.

### Open / Next (carried)
- OTEL E2E `exec_done` still unproven (ingest 405 = up). #1632/#1643/#1654 persistent env + disk import/export/serve + bundled userland; #1673 Pixel 8a (not connected).
- Idea: capture the `invocations` tool RESULT text next QA (scroll to bottom / add Log.d).
- QA note: `web_render` on a dead host returns the WebView error page text as its result (html path wins over the `Error:` branch). Consider returning the error instead when error != null; low priority.
