# Pocket

A native Android app that owns an Alpine proot environment and provides a headless agent runtime with event-driven triggers.

## What This Is

- **Not** a separate app that interops with Termux
- **Is** a self-contained Android app with the agent runtime built directly in
- The app owns its own proot + Alpine environment (no external Termux dependency)
- No terminal emulator — a Compose UI (`MainActivity` hosting `AppNavigation`: `ChatScreen` start destination plus Settings screens for inference/remotes/permissions/telemetry/config-import/triggers/invocations) over a background foreground service; agent sessions also run headless with no UI at all (SMS/call/notification/boot triggers)

## Architecture

```
pocket/
├── app/src/main/java/com/sutliff/pocket/
│   ├── AgentApp.kt              # Application class, starts bridge service
│   ├── AppContext.kt            # Compose LocalContext helper
│   ├── MainActivity.kt          # ComponentActivity hosting Compose AppNavigation
│   ├── agent/
│   │   └── AgentSessionManager.kt  # Interactive (UI) agent sessions, guarded tool dispatch
│   ├── bridge/
│   │   ├── AgentBridgeService.kt    # Foreground keep-alive service (exported=false); admission-bounded runAgentSession (81)
│   │   ├── BridgeSessionAdmission.kt # Pure-JVM bridge session admission: duplicate-id reject + concurrent cap (task 81)
│   │   ├── DebugExecReceiver.kt     # DUMP-gated ADB exec hook (on-device validation)
│   │   └── DebugToolReceiver.kt     # DUMP-gated ADB tool hook (invoke a registered tool)
│   ├── crypto/
│   │   └── KeystoreWrap.kt      # AndroidKeyStore AES-GCM wrapping for on-device secrets
│   ├── data/
│   │   ├── Models.kt            # InferenceConfig, ChatMessage, remote agents, telemetry, opt-ins
│   │   ├── OutboxPolicy.kt      # Pure-JVM outbox cap/trim (max messages + per-message text)
│   │   ├── OutboxStore.kt       # Durable outbox for messages composed while offline (capped, quarantines corrupt/oversized)
│   │   ├── SessionPolicy.kt     # Pure-JVM session write cap (trim oldest, keep latest, >=1) + bounded session-list selection (newest-N by mtime)
│   │   ├── StreamContentPolicy.kt # Pure-JVM streamed-content cap: bounds SSE delta accumulation (4M chars) so a trickle stream cannot OOM the builder
│   │   └── ToolCallPolicy.kt    # Pure-JVM streamed tool-call fragment merge + cap (max 64 calls, 256k arg chars)
│   ├── datastore/
│   │   ├── DataStoreHelper.kt   # Inference/trigger/permission config persistence
│   │   └── SeedConfig.kt        # First-launch application of the gitignored seed config
│   ├── network/
│   │   ├── ConfigImportClient.kt   # Passphrase-protected HTTPS config import (HTTPS only)
│   │   ├── InferenceClient.kt      # OpenAI-compatible inference API client (SSE streaming)
│   │   ├── NetworkMonitor.kt       # Connectivity checks/callbacks (ConnectivityManager)
│   │   ├── RemoteAgentClient.kt    # Generic OpenAI-shaped remote-agent client
│   │   └── RookClient.kt           # Hermes/Rook gateway Responses-API client
│   ├── permissions/
│   │   ├── NotificationOptIns.kt   # Notification-listener opt-in gate (disabled by default)
│   │   └── SmsPermissions.kt       # SMS opt-in runtime-permission helper (disabled by default)
│   ├── runtime/
│   │   ├── HeadlessAgentRuntime.kt  # Headless LLM streaming + tool execution for triggers
│   │   ├── ProcessLogPolicy.kt      # Pure-JVM log cap/rotation/tail + managed-count decisions (bounded pump + logTail)
│   │   ├── ProcessSupervisor.kt     # Supervises long-running proot processes (serve/daemons)
│   │   ├── TarExtractionPolicy.kt   # Pure-JVM tar expansion caps for the pure-Java extractor (entries/decompressed bytes/longname)
│   │   └── ProotManager.kt          # proot/Alpine extraction + provisioning (ensureReady)
│   ├── telemetry/
│   │   └── Telemetry.kt         # OpenTelemetry logs exporter (off unless configured)
│   ├── tools/
│   │   ├── AndroidTools.kt      # Live tool set: core (exec/fs_*/pkg/disk/serve/…) + device tools
│   │   ├── BoundedFileRead.kt   # Length-capped whole-file text read for on-disk JSON stores (oversized treated as corrupt)
│   │   ├── AtomicFileWrite.kt   # Atomic tmp+rename whole-file text write for on-disk JSON stores (crash mid-write keeps previous complete file)
│   │   ├── FsListPolicy.kt      # Bounded fs_list formatting (entry/char caps + truncation marker; pure JVM)
│   │   ├── ContactsPolicy.kt    # Bounded contacts limit/format (limit arg clamped 1..100, char cap + marker; pure JVM)
│   │   ├── DirectorySizePolicy.kt # Bounded workspace-size walk for disk info/health (entry cap + truncated marker; pure JVM)
│   │   ├── ToolTextPolicy.kt    # Pure-JVM char cap for clipboard/SMS tool text (12k chars + truncation marker)
│   │   ├── BoundedProcessOutput.kt # Capped stdout read + timeout/kill for sync proot/host commands
│   │   ├── PathContainment.kt   # Pure-JVM canonical containment check (File.isAtOrUnder) for sandbox + disk confinement
│   │   ├── SandboxPath.kt       # Canonical confinement of host fs_* paths to app roots
│   │   ├── ToolRegistry.kt      # Tool registry + built-in copies + RemoteAgentTool (remote_*)
│   │   └── WebTools.kt          # web_search / web_fetch / web_render tools
│   ├── triggers/
│   │   ├── BootReceiver.kt          # Restart service on boot
│   │   ├── CallReceiver.kt          # Incoming-call ringing → agent session
│   │   ├── HeadlessRunGate.kt       # Pure-JVM one-at-a-time gate for receiver-started headless runs (shared in AgentApp)
│   │   ├── InvocationStore.kt       # Durable record of trigger-started agent runs
│   │   ├── NotificationDecisionGate.kt # Pure-JVM one-in-flight gate bounding notification decisions (drop+log when busy)
│   │   ├── NotificationTriggerService.kt  # Notification listener → agent session
│   │   ├── SmsTriggerReceiver.kt    # SMS regex → agent session (+ SMS reply)
│   │   ├── TriggerLog.kt            # Bounded on-device trigger activity log
│   │   ├── TriggerLogPolicy.kt      # Pure-JVM TriggerLog field caps at the store boundary (event/pkg/preview/detail)
│   │   └── TriggerStore.kt          # Trigger rules (TriggerRule) for SMS/call/notification
│   └── ui/
│       ├── AppNavigation.kt         # NavHost: Chat start destination + Settings routes
│       ├── screens/
│       │   ├── ChatScreen.kt                # Chat UI (start destination)
│       │   ├── ConfigImportSettingsScreen.kt  # Import config from passphrase HTTPS endpoint
│       │   ├── InferenceSettingsScreen.kt     # Inference URL/model/key settings
│       │   ├── InvocationsScreen.kt           # Trigger-started agent runs history
│       │   ├── PermissionsSettingsScreen.kt   # Opt-in toggles (SMS / location / notifications)
│       │   ├── RemoteAgentsSettingsScreen.kt  # Remote-agent registry settings
│       │   ├── SettingsScreen.kt              # Settings hub (categories)
│       │   ├── TelemetrySettingsScreen.kt     # Telemetry exporter settings
│       │   ├── TriggerEditScreen.kt           # Add/edit one trigger rule
│       │   └── TriggersScreen.kt              # Trigger rules list
│       └── theme/
│           └── Theme.kt             # PocketTheme (dark/light)
```

## Key Features

### Agent Runtime
- OpenAI-compatible inference server (configurable URL, API key, model)
- SSE streaming for real-time responses
- Tool calling: core/proot tools `exec`, `fs_read`, `fs_list`, `fs_write`, `fs_exists`, `pkg`, `disk`, `serve`, `invocations`, `health`; device tools `location`, `battery`, `wifi`, `clipboard`, `vibrate`, `notify`, `sms_reply`, `sms_read`, `sms_inbox`, `contacts`, `device_info`, `network`, `launch_app`, `torch`; web tools `web_search`, `web_fetch`, `web_render` (`WebTools.kt`); plus one `remote_<agent>` tool per configured remote agent (`RemoteAgentTool` in `ToolRegistry.kt`, name sanitised via `sanitizeRemoteName`)
- Host `fs_*` tools are confined to the app sandbox: paths must canonicalise under `filesDir`/`cacheDir`/app-specific external files, or use the `/tmp`, `/workspace`, `/disks` mappings (backed by `cacheDir/tmp`, `filesDir/workspace`, `filesDir/disks`); `..`/symlink escapes and arbitrary absolute paths are rejected (`SandboxPath.kt`). The `disk` tool likewise confines import/delete names to the canonical `filesDir/disks` root (`resolveDiskFile` in `AndroidTools.kt`): `../`/symlink escapes and the disks dir itself are rejected, while flat names and `.tar.gz` suffix resolution keep working. `fs_list` output is bounded by `FsListPolicy.kt` (first 500 entries / 12,000 chars, then a truncation marker naming the total) so a huge directory cannot flood the agent context; the `disk list` and `serve list` joined outputs are likewise capped via `ToolTextPolicy.cap(...)` (12,000 chars, truncation marker) so a huge disks directory or many supervised processes (each listing a full command line) cannot flood agent context
- Headless operation — no UI required for agent execution

### Event Triggers
- **SMS Trigger**: Regex match on sender/body → spawns background agent session; the result is sent back by SMS (multipart when needed, notification fallback on failure)
- **Call Trigger**: Incoming-call ringing → agent session (`CallReceiver`, rules in `TriggerStore`)
- **Notification Trigger**: Posted notifications → agent session (`NotificationTriggerService`, opt-in notification listener)
- **Boot Trigger**: Auto-starts bridge service on device boot
- Rules for all triggers come from `TriggerStore` (Settings > Triggers); SMS/notification triggers are opt-in and disabled by default

### Bridge Service
- Foreground (bound) service (`AgentBridgeService`) keeps proot + the agent runtime alive — in-process, no network socket
- Control is in-app (Settings/DataStore for inference + trigger rules) and event-driven (SMS/call/notification/boot triggers start agent sessions)
- For on-device debug/validation there are DUMP-gated ADB receivers (`DebugExecReceiver`, `DebugToolReceiver`); see "Control surfaces (debug / ADB)" below

## Permissions

Every `uses-permission` in `AndroidManifest.xml` is listed here, tied to the code that consumes it (declared ≠ granted: dangerous permissions are opt-in runtime grants from Settings > Permissions, never requested at launch — see `MainActivity`, `SmsPermissions.kt`, `PermissionsSettingsScreen.kt`):

| Permission | Purpose |
|---|---|
| `INTERNET` | Inference/remote-agent/web requests (`InferenceClient`, `RemoteAgentClient`, `RookClient`, web tools) |
| `ACCESS_NETWORK_STATE` | Connectivity state for the `network` tool and `NetworkMonitor` (`ConnectivityManager`) |
| `FOREGROUND_SERVICE` | Keep the bridge service (`AgentBridgeService`) alive |
| `FOREGROUND_SERVICE_DATA_SYNC` | Required on API 34+ for `AgentBridgeService`'s `foregroundServiceType="dataSync"` |
| `POST_NOTIFICATIONS` | Foreground-service and `notify`-tool notifications |
| `RECEIVE_SMS` | SMS trigger receiver (`SmsTriggerReceiver`) |
| `READ_SMS` | `sms_read` / `sms_inbox` tools and the SMS opt-in permission set (`SmsPermissions`) |
| `SEND_SMS` | SMS reply after an SMS-triggered session completes, and the `sms_reply` tool |
| `READ_PHONE_STATE` | Call trigger receiver (incoming-call state/number, `CallReceiver` `EXTRA_INCOMING_NUMBER`) |
| `RECEIVE_BOOT_COMPLETED` | Auto-start on boot (`BootReceiver`) |
| `VIBRATE` | `vibrate` tool (`Vibrator`/`VibratorManager`) |
| `ACCESS_WIFI_STATE` | `wifi` tool connection info / scan results (`WifiManager`) |
| `ACCESS_FINE_LOCATION` | `location` tool GPS provider (opt-in via Settings > Permissions) |
| `ACCESS_COARSE_LOCATION` | `location` tool network-provider fallback; requested alongside fine location in `PermissionsSettingsScreen` |
| `READ_CONTACTS` | `contacts` tool (`ContactsContract` phone lookup; `SecurityException` surfaces as Permission denied) |

Two permissions formerly declared here were **removed** after an audit found no consumer anywhere in the codebase or its history (initial commit `a10156c` included): `RECEIVE_MMS` (no MMS/`WAP_PUSH_DELIVER` receiver exists — only the manifest line ever mentioned MMS) and `WAKE_LOCK` (no `PowerManager` wake lock is ever taken). Rather than documenting permissions as if they were used, both were deleted from `AndroidManifest.xml`; `scripts/static-checks.py` now fails if either reappears without a consumer, and if any declared permission is missing from this table.

## Build / CI

This repo is built in CI (Gitea Actions) — **no local Gradle/Android builds on sutliffserver**. The workflows run on the `[android]` runner with the `cimg/android:2026.07-node` image and build/publish via `scripts/ci-build-apks.py`, which runs the JVM unit tests (`:app:testDebugUnitTest`, JUnit4 tests under `app/src/test/` — pure-logic only, no Android instantiation) before assembling the release APK, and stops the build if they fail. Before the first Gradle invocation it also logs disk usage for the Gradle user home (`GRADLE_USER_HOME`, default `~/.gradle`) and prunes partial downloads and incomplete wrapper dists — the reused runner home can fill across jobs until the wrapper dies unpacking with `No space left on device` — and, only when free space is below 2 GiB, additionally prunes stale wrapper versions and the rebuildable `caches/` tree; pruning is confined to the Gradle user home and best-effort. When the default Gradle home volume is critically low it falls back to a container-local `/tmp/pocket-gradle-home` (if that mount has more free space) and sets `GRADLE_USER_HOME` accordingly, and it emits an explicit `INFRA-BLOCKED` banner when disk remains insufficient (Gradle home or the workspace PVC, where build outputs land) so a full runner PVC is reported as infra rather than a Pocket code failure. If the workspace (ROOT) is still below 2 GiB after prune it fails fast via `fail_fast_if_workspace_low_disk()` (exit 2, INFRA-BLOCKED banner) before running Gradle so full-PVC jobs fail in seconds, not minutes. Both gradlew invocations run through `_run_gradlew()`, which streams output live (stderr merged into stdout) while retaining only a bounded trailing tail (`GRADLE_OUTPUT_TAIL_CHARS`); a failed invocation is retried **once, only** when that tail proves a Gradle wrapper-download network failure (`_is_wrapper_download_failure()`: `Read timed out`/`Connect timed out`/`SocketTimeoutException`, or wrapper-download context such as `Downloading https://services.gradle.org/distributions/` together with an SSL/network failure marker) — the wrapper fetch has flaked twice on the runner (10s timeout, then an SSL read timeout at 120s) before any Kotlin compiled. Real compile/unit-test failures are never retried. `python3 scripts/ci-build-apks.py --self-check` covers the predicate cases (retry markers vs compile/test/context-only/disk/empty non-retry cases) with no Gradle run.

Both build workflows bundle the Linux env before building by running `scripts/build-pocket-env.sh`, which fetches an aarch64 Alpine minirootfs + a static proot binary and produces `app/src/main/assets/env/alpine-rootfs.tar.gz` and `app/src/main/assets/env/proot` (the `env/` assets are generated in CI, not committed).

### Workflows

- `.gitea/workflows/build-apk.yaml` (`build-apk`) — triggers on `push` to `app/**`, `app-manifest.yaml`, the workflow itself, or `scripts/ci-*.py` / `scripts/build-pocket-env.sh`, and on `workflow_dispatch`. Builds the normal app using `app-manifest.yaml`.
- `.gitea/workflows/build-pocket-reed.yaml` (`build-pocket-reed`) — manual `workflow_dispatch` only. Injects a seeded config from the `POCKET_SEED_CONFIG_B64` secret into `app/src/main/assets/config.seed.json`, then builds/publishes using `app-manifest.reed.yaml` (private store dir `Pocket-Reed`). The seeded APK is personal and must not be published to the public store.

### Versioning

Both workflows use the same shared version job: `reeds/ci-pipelines/.gitea/workflows/android-version.yml@main` (with `package: com.sutliff.pocket`). The build job depends on that `version` job and passes `VERSION_CODE` / `VERSION_NAME` from its outputs into the build/publish step, keeping versioning consistent across normal and seeded builds.

### Static checks

`scripts/static-checks.py` is a stdlib-only sanity check (no Gradle, no Android SDK) over both workflows, the app manifests, `AndroidManifest.xml`, `app/build.gradle.kts`, the referenced scripts/paths, the secret-file guards in `.gitignore`, `WebTools.kt`'s `web_render` error precedence (`Error:` must win over extracted WebView error-page text on a main-frame failure), the README inventory (every manifest `uses-permission`, every registered tool name, and every Kotlin source file under `app/src/main/java/com/sutliff/pocket/` must be documented in this README, with permission-bearing code consumers present), and the README Next Steps: shipped proot/trigger/SMS-reply/bounded-subprocess-IO work (verified against `ProotManager.kt`, the trigger receivers, `SmsTriggerReceiver.kt`'s SMS reply, and `BoundedProcessOutput` use in `AndroidTools.kt`/`ToolRegistry.kt`/`DebugExecReceiver.kt`/`ProotManager.kt`) must not reappear there as TODOs, `ProcessSupervisor` log growth is bounded (size-capped/rotated pump + bounded tail read via `ProcessLogPolicy`, no whole-file `readText()`), and the build-critical wrapper files are pinned by size and content (`gradlew` shebang + `CLASSPATH` bootstrap, `gradlew.bat` `GradleWrapperMain`, `gradle/wrapper/gradle-wrapper.jar` ZIP `PK` magic, `gradle.properties` `android.useAndroidX=true`, `scripts/ci-publish-apk.py` `APPSTORE_PUBLISH_TOKEN`, and `gradle/wrapper/gradle-wrapper.properties` `networkTimeout` floored at >= 60000ms (set to 120000; the old 10000ms timed out fetching `gradle-8.11.1-bin.zip` on job 12157 before any Kotlin compiled)) -- commit `a5375b1` once truncated all five to 0 bytes, every build died with `Exec format error './gradlew'`, and the old exec-bit-only check stayed green. It runs in `.gitea/workflows/static-checks.yaml` on pushes touching those files, and as a fast pre-build step in both build workflows. Run it locally with:

```sh
python3 scripts/static-checks.py
```

It works without PyYAML installed (falls back to text checks) and exits non-zero on any drift.

## Configuration

Inference config is stored in DataStore. It can be set via:
- the in-app Settings screen
- `adb shell` / broadcast tooling (device-side)
- a **seeded build** (personal only): place `app/src/main/assets/config.seed.json` (see `config.seed.example.json`) before building; it is applied on first launch. The file is gitignored and must never be committed — it can carry API keys.

Default: `http://llm.homelab.internal/v1`, model `auto`

## SMS Triggers

Default rule: any SMS containing "agent", "run", or "exec" (case-insensitive) triggers a session.

Customize by editing `SmsTriggerReceiver.loadTriggerRules()`:
```kotlin
TriggerRule(
    name = "custom",
    senderPattern = "\\+1234567890",  // exact sender
    bodyPattern = ".*deploy.*",        // regex on body
    promptTemplate = "SMS from {sender}: {body}\n\nDeploy the latest build."
)
```

## Control surfaces (debug / ADB)

There is no localhost socket/JSON bridge. The real control surfaces are:

- **In-app Settings / DataStore** (`DataStoreHelper`): configure the inference server/model/key and trigger rules.
- **Event triggers**: SMS/call/notification triggers run agent sessions headless via `runtime/HeadlessAgentRuntime.kt` directly (see "Event Triggers" / "SMS Triggers"); boot restarts the foreground `AgentBridgeService`, whose real role is keep-alive — started by `BootReceiver`/`AgentApp`/`MainActivity` so the process (and proot runtime) stays alive. The bridge is not the trigger dispatch path: its `runAgentSession` has no callers in the tree (the binder is never bound) and is admission-bounded if ever wired up (see shipped list, 81).
- **ADB debug receivers** (manifest-gated by `android.permission.DUMP`, so only `adb shell` — which holds DUMP — can deliver them; ordinary apps cannot):

```sh
# Run a command inside proot (or on the Android host with --ez host true)
adb shell am broadcast -n com.sutliff.pocket/.bridge.DebugExecReceiver \
  -a com.sutliff.pocket.DEBUG_EXEC --es cmd "echo hi" --es cwd /workspace

# Invoke a registered tool by name (same tool layer the agent uses: exec/pkg/disk/serve/fs_*/...)
adb shell am broadcast -n com.sutliff.pocket/.bridge.DebugToolReceiver \
  -a com.sutliff.pocket.DEBUG_TOOL --es tool health --es args '{}'
```

Results are written to logcat (`PocketDebugExec` / `PocketDebugTool`) and to `/sdcard/Download/pocket_debug_exec.txt` / `/sdcard/Download/pocket_debug_tool.txt` for ADB-side verification.

## Next Steps

Already shipped (earlier versions of this list had these as TODOs — they are implemented, verified against the code below):

- **proot/Alpine extraction + bootstrapping on first launch** — `runtime/ProotManager.kt` `ensureReady()` extracts the CI-bundled `env/proot` and `env/alpine-rootfs.tar.gz` assets (`extractBundledProot()` / `extractBundledAlpine()`), falls back to downloading proot/Alpine when no bundled env ships, re-extracts when a new bundled image ships (versioned marker), and provisions packages via `provisionPackages()` when not pre-provisioned. `extractTarGz()` prefers `/system/bin/tar` when present and falls back to a pure-Java GZIP+ustar extractor (dirs/files/symlinks/hardlinks, exec bit, traversal/zip-slip guard) so extraction does not depend on the system binary. The pure-Java fallback's expansion is bounded (78): `runtime/TarExtractionPolicy.kt` caps entries at `MAX_TAR_ENTRIES` = 100,000, cumulative decompressed payload at `MAX_TAR_TOTAL_BYTES` = 2 GiB, and GNU longname/longlink payloads at `MAX_TAR_LONGNAME_BYTES` = 1 MiB (rejected before any allocation from the header size), throwing `IOException` into the existing `ensureReady()` catch; the system-tar fast path has no such cap and its only bounds are the 256 MiB compressed download cap and free device storage (documented residual).
- **Bounded tar extraction expansion (78)** — the pure-Java `extractTarGzJava()` fallback in `runtime/ProotManager.kt` checks `runtime/TarExtractionPolicy.kt` per entry before any write/allocation: entry count cap (`MAX_TAR_ENTRIES` = 100,000), cumulative decompressed payload cap (`MAX_TAR_TOTAL_BYTES` = 2 GiB, tracked as `totalDecompressedBytes += size`), and GNU longname/longlink payload cap (`MAX_TAR_LONGNAME_BYTES` = 1 MiB, checked via `exceedsLongNamePayload(size)` before the payload allocation), each throwing `IOException` so `ensureReady()` fails setup cleanly instead of filling storage/inodes or OOMing on a crafted header size. The system-tar fast path is NOT capped this way (its bounds are the 256 MiB compressed cap + free storage). Pure cap decisions are covered by `TarExtractionPolicyTest.kt` (JUnit4, plain JVM).
- **Bounded proot/Alpine downloads + bundled copies (67, 68)** — `runtime/ProotManager.kt` `downloadFile(url, dest, maxBytes)` streams the OkHttp body via `BoundedProcessOutput.copyBounded(input, output, maxBytes)`, which refuses a chunk that would cross the cap (throwing `IllegalStateException`, over-cap chunk not written) and deletes the partial destination on failure; a null body throws instead of silently succeeding. Per-artifact caps are well above the real artifacts: `MAX_PROOT_DOWNLOAD_BYTES` = 32 MiB (the proot static binary is single-digit MiB) and `MAX_ALPINE_TAR_BYTES` = 256 MiB (the minirootfs download is a few MiB; the bundled provisioned rootfs tar.gz is tens of MiB). The bundled asset copies in `extractBundledProot()` / `extractBundledAlpine()` route through the same helper with the same caps (partial `prootBin` deleted on failure; the temp Alpine tar is already deleted in `finally`). This bounds first-launch storage use: OkHttp timeouts are idle-only, so an endless trickling download cannot fill app storage without limit. The preseeded-seed path in `downloadProot()` is bounded the same way (68): seeds are only accepted when `BoundedProcessOutput.isPlausibleProotSeedLength(length)` holds (over `MIN_PROOT_SEED_BYTES` = 100,000 and at most `MAX_PROOT_DOWNLOAD_BYTES`, so a junk multi-GB file pushed to `/sdcard/Download/pocket-proot` is skipped), the copy goes through `copyBounded` with the partial `prootBin` deleted on failure, and a failed seed copy falls through to the download URLs instead of aborting setup. Pure copy/cap/seed-length decisions are covered by `BoundedProcessOutputTest.kt` (JUnit4, plain JVM).
- **Notification listener + call receiver triggers** — `triggers/NotificationTriggerService.kt` and `triggers/CallReceiver.kt`, alongside SMS and boot, with rules in `TriggerStore`. SMS and notification triggers are opt-in and disabled by default.
- **SMS reply after agent completes** — `triggers/SmsTriggerReceiver.kt` sends the session result back via `SmsManager` (multipart when long, notification fallback if sending fails).
- **Trigger receivers keep the process alive via `goAsync()`** — `triggers/SmsTriggerReceiver.kt` and `triggers/CallReceiver.kt` call `goAsync()` in `onReceive`, run rule-matching plus the headless agent run on `AgentApp.appScope` (the app-lifetime scope in `AgentApp.kt`, which outlives the per-broadcast receiver instances) as a single launch with no nested launches, and call `pending.finish()` in `finally` on every path including a rule miss. Without that hold, Android could reclaim the process as soon as `onReceive` returns and silently kill a multi-minute trigger run; this mirrors the `goAsync()`/`pending.finish()` pattern used by `bridge/DebugExecReceiver.kt` and `bridge/DebugToolReceiver.kt`, which likewise call `pending.finish()` in `finally` on every path (diagnostic log/file writes included), so a throw in post-result logging or file writes can never skip finishing the pending broadcast result.
- **Bounded bridge sessions + terminal cleanup (81)** — `bridge/AgentBridgeService.kt` `runAgentSession` (currently no callers in the tree; the binder is never bound, the service's real role is foreground keep-alive) is admission-bounded by pure-JVM `bridge/BridgeSessionAdmission.kt`: `tryAdmit()` atomically rejects blank ids, duplicate already-running session ids, and new ids once `MAX_CONCURRENT_BRIDGE_SESSIONS` = 4 sessions are running (rejections record nothing, emit an `AgentEvent.Error` to the caller, and never free another run's slot). Admitted runs remove their `activeSessions` entry and release the admission slot in the launched coroutine's `finally` (remove-then-release) on every terminal path — normal completion, `Error` event, generic failure, and the cancellation rethrow — so Completed/Failed entries no longer linger in the map/notification forever (previously removal only ran while status was still Running). Pure admission decisions are covered by `BridgeSessionAdmissionTest.kt` (JUnit4, plain JVM).
- **Bounded subprocess IO for synchronous commands** — `tools/BoundedProcessOutput.kt` drains stdout/stderr on a daemon thread, caps stored output (default 12,000 chars with a truncation marker, while keeping draining after the cap so a chatty process cannot block on a full pipe), and enforces a wall-clock timeout (`waitFor(timeoutMs, ...)`, default 30s; package provisioning in `ProotManager.kt` passes `timeoutMs = 600_000L`), killing timed-out processes with `destroyForcibly()` and reporting `Exit code: Timeout`. All synchronous sites route through it: `exec` (proot + host fallback), `pkg`, and `disk` export/import in `AndroidTools.kt`; the system-tar fast path and `provisionPackages()` in `ProotManager.kt`; the `ExecTool` proot/host branches in `ToolRegistry.kt`; and both branches of `DebugExecReceiver.kt`. The pure `cap()`/`format()` decisions are covered by `BoundedProcessOutputTest.kt` (JUnit4, plain JVM). `runtime/ProcessSupervisor.kt` is deliberately not sync-bounded: it supervises long-lived managed processes (daemon reaper thread; its `stop()` already waits 3s then `destroyForcibly()`).
- **Bounded disk/serve list output (73)** — `disk list` and `serve list` outputs in `AndroidTools.kt` are capped via `tools/ToolTextPolicy.kt` `cap(...)` (12,000 chars, truncation marker) instead of joining every disk/process line uncapped; the empty-list messages and per-line formats (`DIR`/`FILE` + size; `id=... name=... pid=... cmd=... log=...`) are unchanged. Pure cap decisions are covered by `ToolTextPolicyTest.kt` (JUnit4, plain JVM).
- **Bounded ProcessSupervisor log growth** — `runtime/ProcessLogPolicy.kt` caps managed-process logs at 256 KiB per active file and rotates to a single `.1` backup when the cap is reached (total ~2x cap per process, no unbounded growth). The pump reads lines via `BoundedLineReader` (capped at `MAX_LOG_LINE_BYTES` = 256 KiB per line, no whole-line `forEachLine`/`bufferedReader` buffering) so a newline-free flood is truncated with a marker instead of OOMing; rotation uses `shouldRotate(...)`/`rotatedName(...)` and bytesWritten accounting uses the actually-written bytes. `logTail` reads only a bounded trailing window via `readTail(...)` (RandomAccessFile seek, no whole-file `readText()`). Finished processes' logs are pruned best-effort on supervisor start/stop/reaper-exit via `pruneFinishedLogs(...)`: logs of currently-running processes plus the newest `MAX_FINISHED_LOGS` (= 20) finished log groups (active `.log` + `.log.1` backup, newest group mtime wins) are kept, older finished groups are deleted, confinement is canonical-direct-child of `logsDir` (non-log/nested files untouched, never crashes the supervisor), so restarts cannot accumulate dead logs without limit. Pure cap/rotation/tail/line-cap/retention decisions are covered by `ProcessLogPolicyTest.kt` (JUnit4, plain JVM, temp files).
- **Bounded managed-process count (74)** — `ProcessSupervisor.start()` rejects a new process once `ProcessLogPolicy.MAX_MANAGED_PROCESSES` (= 16) processes are registered: it checks the pure `ProcessLogPolicy.shouldRejectNewStart(...)` decision after same-name replacement (so a same-name restart at the cap still works — the replacement frees its slot first) and before launching, with the `require(...)` failure (`too many managed processes: ...; stop one first`) surfaced by the `serve` tool as an `Error: ...` result. Without this, an agent looping distinct-name `serve start` calls could spawn unbounded proot processes plus pump/reaper threads and running log files (finished-log pruning always keeps running groups, so nothing reclaimed them). Pure count-cap decisions are covered by `ProcessLogPolicyTest.kt` (JUnit4, plain JVM).
- **ProcessSupervisor name confinement + resolver contract** — `ProcessSupervisor.start()` sanitizes the caller-supplied name via `ProcessLogPolicy.sanitizeName` (single authority; the `serve` tool passes the raw name through, no pre-sanitize), builds the log/id from the safe name, and enforces canonical containment of the log path under `logsDir` (fail-closed, no traversal). `stop`/`logTail`/`status` resolve by the shared `ProcessLogPolicy.resolveProcess(...)` contract (exact id, then exact name with most-recently-started winner on same-name duplicates, then pid, then unique id/name/pid/prefix match; ambiguous/empty -> not found) so `serve stop|logs|status name=...` works consistently. `start()` replaces an existing same-name process before launch to avoid orphan/port-conflict leaks. Pure sanitizer/resolver decisions are covered by `ProcessLogPolicyTest.kt` (JUnit4, plain JVM).
- **Bounded on-disk JSON/session reads** — `tools/BoundedFileRead.kt` checks file length against a cap before reading and rejects oversized/missing/non-regular files with `IllegalStateException`, so callers' existing catch/null/empty paths treat a huge or corrupted store as corrupt instead of OOMing on a whole-file read. Wired at all session-store sites in `AgentSessionManager.kt` (cap `MAX_SESSION_BYTES` = 4 MiB) and at the default 1 MiB cap in `OutboxStore.kt`, `TriggerLog.kt`, and `InvocationStore.kt`. Pure cap decisions are covered by `BoundedFileReadTest.kt` (JUnit4, plain JVM, TemporaryFolder). Store writes are likewise atomic (72): `tools/AtomicFileWrite.kt` writes a uniquely-named sibling temp file and renames it over the target (delete+rename fallback, temp cleanup on failure) in `AgentSessionManager.kt` `saveSession`, `OutboxStore.kt`, `TriggerLog.kt`, and `InvocationStore.kt`, so a crash/process death mid-write keeps the previous complete file instead of tearing it into quarantine/data loss; temp names end `.tmp.<nanoTime>` so they never match the session listing's `.json` filter. Pure write behaviour is covered by `AtomicFileWriteTest.kt` (JUnit4, plain JVM, TemporaryFolder).
- **Bounded session-list parsing (71)** — `AgentSessionManager.listSessions()` / `listArchivedSessions()` decode at most `SessionPolicy.MAX_SESSION_FILES_PER_LIST` (= 50) newest session files per call: `SessionPolicy.selectNewestByMtime(...)` (pure JVM) selects regular `.json` files newest-first by mtime (name tie-break), and a shared `decodeListedSessions()` helper decodes only that window (quarantining corrupt/oversized files as before) before filtering archived/active and sorting by `updatedAt`. Previously every list call decoded every retained session (each up to 4 MiB) and ChatScreen calls the lists repeatedly per resume (drawer refresh, latest-pick fallback, auto-archive sweep), so resume cost grew without bound as sessions accumulated. Listing never deletes files: sessions outside the newest-50 window simply do not appear in list output (a window crowded with archived files can likewise crowd out older active ones) but remain loadable by id via `loadSession(...)`; the ChatScreen auto-archive sweep therefore only sees the listed window, so a session older than the window is not auto-archived by that sweep. Pure selection decisions are covered by `SessionPolicyTest.kt` (JUnit4, plain JVM, TemporaryFolder).
- **Bounded streamed assistant content** — `data/StreamContentPolicy.kt` caps total streamed assistant content accumulated in-memory (4,000,000 chars, aligned under the 4 MiB session cap). `AgentSessionManager` (rook + main chat loops) and `runtime/HeadlessAgentRuntime.kt` append via `appendBounded(...)`, emitting only the appended slice to the UI and draining the rest of the stream; when the cap is crossed the kept prefix plus an explicit truncation marker is stored (so the final/persisted message records the cut) and further deltas are dropped. This bounds a trickle/runaway SSE stream that would otherwise grow the StringBuilder without limit (OkHttp readTimeout is idle-only; per-line caps do not bound total content). Pure append/cap decisions are covered by `StreamContentPolicyTest.kt` (JUnit4, plain JVM).

- **Bounded streamed tool-call fragment merge/cap** — `data/ToolCallPolicy.kt` (pure JVM) merges streamed tool-call fragments (id+name first, argument tails later; cumulative or delta; blank ids keyed in arrival order) instead of raw-adding fragments, and caps accumulation at 64 distinct tool calls per turn and 256k chars per tool-call arguments payload (over-cap args truncated with an explicit marker, so dispatch fails safely as an Error: tool result rather than executing malformed/unbounded JSON). `HeadlessAgentRuntime` now merges fragments (fixing the raw `add()` bug that broke fragmented tool calls) and both `AgentSessionManager` and `HeadlessAgentRuntime` enforce the count/arg caps. Covered by `ToolCallPolicyTest.kt` (JUnit4, plain JVM) and `check_bounded_tool_call_fragments`.
- **Bounded web reads and live WebView extraction** — `web_search`/`web_fetch` and the static `web_render` fallback read HTTP bodies via `BoundedProcessOutput.readBounded(...)` (512,000-byte cap). The live WebView path caps in-page too: `EXTRACT_JS` in `WebTools.kt` stops collecting lines past `MAX_EXTRACTED_CHARS` (512,000; `addLine` early-stop) and slices its return with a truncation marker, and `WebRenderManager.render()` re-caps the decoded string after `decodeJsString` via `BoundedProcessOutput.cap(...)`, so a huge rendered page cannot OOM the `outline`/`find`/`section` modes. Pure cap decisions are covered by `BoundedProcessOutputTest.kt` (JUnit4, plain JVM).
- **Web render output capped** — `web_render` mode outputs honour the caller's `max_chars`: `outline` and `find` results in `WebTools.kt` are capped via `ToolTextPolicy.cap(..., maxChars)` (find can otherwise return up to `max_matches` snippets of `2*context_chars` each, and outline every heading on a large page), `section` truncates its body at `max_chars`, and `full` truncates at `max_chars`; all truncations append a marker naming `max_chars`/`webRenderTruncatedMarker`. The `find` loop also hoists its per-page work out of the match loop: headings are computed once (`headingsOf(text)`), line numbers come from a single monotonic walk over precomputed line-start offsets instead of counting newlines in a fresh substring per match, and the heading/anchor/whitespace patterns are compiled once (`headingLineRegex`/`anchorNonAlphanumericRegex`/`whitespaceRunRegex`) instead of per line/match; match output format is unchanged.
- **Bounded web search output** — `web_search` caps its final `TIER:ddg` result list via `ToolTextPolicy.cap(...)` (12,000 chars, truncation marker) so a large/verbose result set cannot flood agent context/memory; `web_fetch` body is bounded (512,000-byte cap) and its extracted text returns via `ToolTextPolicy.cap(text, maxChars)` so truncation past `max_chars` is an explicit marker, not silent. Pure cap decisions are covered by `ToolTextPolicyTest.kt` (JUnit4, plain JVM).
- **Bounded contacts search** — `ContactsTool` in `AndroidTools.kt` resolves its `limit` arg via `tools/ContactsPolicy.kt` (`resolveLimit`: default 50, clamped 1..100), hard-breaks the cursor loop as soon as the limit is reached and one more row exists (that peeked row sets the truncated flag without being materialised), and formats output via `ContactsPolicy.format` (12,000-char cap + `...[contacts truncated: showing first N contacts]` marker) instead of joining every matching row. A broad `%query%` search therefore cannot flood the agent context with the whole address book. Pure limit/format decisions are covered by `ContactsPolicyTest.kt` (JUnit4, plain JVM).
- **Bounded workspace-size walks** — `disk info` and `health` in `AndroidTools.kt` report workspace size via `tools/DirectorySizePolicy.kt` instead of walking the whole tree unbounded: `sizeOf(...)` visits at most `MAX_WALK_ENTRIES` (= 10,000 entries, directories included — every visited node is traversal work), sums file lengths exactly when the walk completes, and stops at the cap with a truncated flag rather than hanging the tool thread on huge trees (clones, `node_modules`, caches under `/workspace`). The formatted size is the plain byte count when complete or `>=N (truncated after M entries)` when capped, so a partial total can never be mistaken for an exact size; a missing root reports 0, as before. Pure walker decisions are covered by `DirectorySizePolicyTest.kt` (JUnit4, plain JVM, TemporaryFolder).
- **Bounded clipboard and SMS tool output** — `clipboard get` returns the clip text capped by `tools/ToolTextPolicy.kt` (12,000 chars, truncation marker) instead of verbatim; `clipboard set` still writes the full text to the system clipboard but echoes only the capped value. `sms_read` caps the joined message list with the same helper (count limit unchanged: 1..100, default 20), and `sms_inbox` delegates to `sms_read` so it inherits the cap. Pure cap decisions are covered by `ToolTextPolicyTest.kt` (JUnit4, plain JVM).
- **Bounded wifi and invocations tool output** — `wifi scan` caps the joined scan-result list and `invocations list` caps the joined invocation-record list via `tools/ToolTextPolicy.kt` (12,000 chars, truncation marker) so dense scans or long histories cannot flood agent context/memory; count/limit semantics (invocations list coerced 1..50) are unchanged.
- **Bounded network/telemetry HTTP bodies + SSE lines** — every remaining whole-body read in `network/RookClient.kt`, `network/RemoteAgentClient.kt`, `network/InferenceClient.kt`, `network/ConfigImportClient.kt`, and `telemetry/Telemetry.kt` now goes through `BoundedProcessOutput.readBounded(...)` over `byteStream()`: success bodies at the 512,000-byte default cap, error bodies at `DEFAULT_MAX_ERROR_BODY_BYTES` (8,000), and the Telemetry drain-and-discard at the error cap. OkHttp execute() responses are closed with .use{} (all network/telemetry call sites, plus runtime/ProotManager.kt downloadFile so a failed proot/Alpine download closes its Response on the non-2xx/null-body path too) so connections are not leaked on repeated agent turns or downloads; every OkHttp client also sets an overall callTimeout from named `BoundedProcessOutput` consts (`STREAM_CALL_TIMEOUT_SECONDS` 600s for the streaming clients, `DOWNLOAD_CALL_TIMEOUT_SECONDS` 900s for `runtime/ProotManager.kt` artifact downloads, `WEB_CALL_TIMEOUT_SECONDS` 60s for the three `WebTools.kt` clients, `TELEMETRY_CALL_TIMEOUT_SECONDS` 30s; `ConfigImportClient` keeps its 20s), because the connect/read/write timeouts are idle-only and a trickling endpoint could otherwise reset them forever -- on expiry OkHttp raises an IOException through the existing stream-collect guards to an Error event with no partial tool execution; `InferenceClient.listModels()` and `ConfigImportClient.fetchConfig()` also rethrow `CancellationException` before generic catches (structured cancellation is not swallowed). The three SSE streaming loops (`RookClient`, `RemoteAgentClient`, `InferenceClient.streamChat`) read lines via `BoundedLineReader` (`MAX_SSE_LINE_BYTES` = 1,000,000 per line, chunk-scanned so a newline-free stream cannot buffer unboundedly); oversized lines are skipped and logged with emit-per-line semantics otherwise unchanged, and a truncated `ConfigImportClient` payload is rejected as invalid. Pure cap/line decisions are covered by `BoundedProcessOutputTest.kt` (JUnit4, plain JVM).
- **Bounded TriggerLog writes** — `triggers/TriggerLog.kt` now routes every append through `triggers/TriggerLogPolicy.kt` (`cap(entry)`): event 64, pkg 128, preview 200, detail 500 chars (limits >= current `NotificationTriggerService` caller `.take()` usage, covers the 120-160 preview and 300 detail shapes unchanged). This defends the 100-entry log at the store boundary so a noisy/future caller cannot bloat it toward the 1 MiB bounded read cap and trigger quarantine/loss. Pure cap decisions are covered by `TriggerLogPolicyTest.kt` (JUnit4, plain JVM).
- **Fail closed on corrupt trigger rules (82)** — `triggers/TriggerStore.kt` `load()` returns `defaultRules()` only when the preferences key is missing (first run); a corrupt/undecodable stored value instead fails closed with `emptyList()` plus a `Log.w` (`corrupt trigger rules; failing closed with no rules`), so `firstMatch` matches nothing for SMS/call/notification instead of resurrecting the default SMS keyword / any-call rules the user may have deleted. The triggers UI then loads empty and the user can re-add rules or explicitly restore defaults from Settings > Triggers. `CancellationException` is rethrown (FQCN) before the generic catch. See `check_trigger_store_fail_closed`.
- **Cancellation contract (layers 51/52/57/58/59/61/76)** — `kotlinx.coroutines.CancellationException` is never swallowed as a fake error/telemetry failure: (51) `runtime/HeadlessAgentRuntime.kt` stream.collect rethrows CancellationException and completes partial/error before tool-call execution; (52) `AgentSessionManager.kt` rook+main stream.collect rethrows and a broken main stream returns before tool-call execution; (57) `network/InferenceClient.kt` / `RookClient.kt` / `RemoteAgentClient.kt` SSE parse loops rethrow before malformed-skip; (58) `ui/screens/ChatScreen.kt` `performSend` rethrows before the generic error-banner/telemetry catch so user Stop is not logged as `ChatScreen_send` failure; (59) `bridge/AgentBridgeService.kt` `runAgentSession` rethrows before the generic failure/telemetry catch so onDestroy scope cancellation is not recorded as a session failure. (61) `ui/screens/ChatScreen.kt` init `LaunchedEffect(Unit)` rethrows before both generic catches so leaving composition mid-init does not log fake `ChatScreen_config`/`ChatScreen_init` telemetry or create a spurious emergency session on a cancelled effect. (76) `ui/screens/ConfigImportSettingsScreen.kt` `runConfigImport` rethrows `CancellationException` before both the inner decode/`applyImportedConfig` catch and the outer `fetchConfig` catch, so navigating away mid-import (rememberCoroutineScope cancellation) is not reported as a fake "invalid config payload"/import failure; the `finally` still clears the passphrase and busy flag. See `check_cancellation_contract_call_sites` / `check_*_stream_collect_guard` / `check_streaming_sse_cancellation_rethrow`.
- **No runBlocking in composition (65)** — settings screens load DataStore state asynchronously via `LaunchedEffect(context)` with the existing default state shown while loading, instead of blocking composition with `remember { runBlocking { ... } }`: `ui/screens/InferenceSettingsScreen.kt` (`readConfig`), `ui/screens/RemoteAgentsSettingsScreen.kt` (`getRemoteAgents`), `ui/screens/TelemetrySettingsScreen.kt` (`getTelemetryConfig`), and `ui/screens/PermissionsSettingsScreen.kt` (`getPermissionOptIns`) all dropped their `kotlinx.coroutines.runBlocking` imports. This matches the `ChatScreen` async-init standard (no runBlocking in composition). See `check_no_runblocking_in_settings_screens`.
- **One headless run at a time for SMS/call triggers (75)** — `triggers/SmsTriggerReceiver.kt` and `triggers/CallReceiver.kt` share the single app-lifetime `AgentApp.headlessRunGate` (`triggers/HeadlessRunGate.kt`, pure-JVM compare-and-set `tryAcquire()`/`release()`): after a rule match they `tryAcquire()` the gate, and a busy trigger is dropped with a log line, telemetry (`*_trigger_ignored_busy`) and a TriggerLog `ignored_busy` entry instead of stacking another overlapping multi-minute proot/LLM session. The gate is released in `finally` only when this launch acquired it (`if (acquired) AgentApp.headlessRunGate.release()` before `pending.finish()`), so a rule-miss/busy path can never clear another run's hold. The gate lives in the `AgentApp` companion because receivers are recreated per broadcast (a per-instance flag would be useless); `NotificationTriggerService` keeps its own service-instance gate (a Service is a singleton). Gate claim/release semantics are covered by `HeadlessRunGateTest.kt` (JUnit4, plain JVM).
- **Bounded notification-decision queue (79)** — `triggers/NotificationTriggerService.kt` claims the single slot of `triggers/NotificationDecisionGate.kt` (pure-JVM compare-and-set `tryAcquire()`/`release()`) on the listener callback thread BEFORE launching `handleNotification`; a notification that loses the claim is dropped with an "Ignored notification … (notification decision already in flight)" log line instead of queueing another decision coroutine behind `decisionMutex` (each queued decision costs an opt-in read plus rule load/decode/regex compile, so an app flooding notifications could grow that queue without bound). The slot is released in the launched coroutine's `finally` (the busy path returns before launch, so a drop can never clear another decision's hold), and deliberately writes no TriggerLog/telemetry record per drop — a per-drop file write would let a flood force work per notification. The gate covers only the decision, not the agent run: inside the single admitted decision the dedupe-window / 10s rate-limit / `sessionRunning` CAS ordering is unchanged, and later decisions still evaluate while an agent session runs. The service is a singleton instance, so one gate field bounds all notifications (unlike per-broadcast receivers). Gate claim/release semantics are covered by `NotificationDecisionGateTest.kt` (JUnit4, plain JVM). See `check_notification_decision_gate`.
- **Async notification-trigger + telemetry reads (66)** — `triggers/NotificationTriggerService.kt` no longer blocks the listener callback thread with `runBlocking` DataStore reads: `onNotificationPosted` captures pkg/key/title/text and launches `handleNotification` on its IO `scope`, where the opt-in (`getPermissionOptIns`) and rule (`TriggerStore.firstMatch`) reads run as suspend calls serialized under `decisionMutex.withLock { ... }` so the dedupe-window / rate-limit / `sessionRunning.compareAndSet(false, true)` ordering is preserved exactly as before (flag reset in the agent launch's `finally`); `CancellationException` is rethrown (FQCN) before the generic catches. `telemetry/Telemetry.kt` `refreshConfig` is likewise async: `log()` kicks a refresh on its IO scope guarded by `configRefreshInFlight.compareAndSet(false, true)` (reset in `finally`) and sends with the currently cached config instead of blocking the caller (e.g. main-thread lifecycle logging) on `getTelemetryConfig` — a refresh kicked by a call lands for later calls, so the first event in a fresh process may use the default off config while loading. See `check_no_runblocking_notification_telemetry`.

Still open:

- On-device validation of the first-launch extraction/provisioning path (CI bundles the env into the APK, but extraction on a real device is not exercised by CI or static checks) — including the pure-Java tar fallback on devices without `/system/bin/tar`.
- Add trigger types beyond SMS/call/notification/boot.