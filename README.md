# Pocket

A native Android app that owns an Alpine proot environment and provides a headless agent runtime with event-driven triggers.

## What This Is

- **Not** a separate app that interops with Termux
- **Is** a self-contained Android app with the agent runtime built directly in
- The app owns its own proot + Alpine environment (no external Termux dependency)
- No terminal UI — just a minimal status activity + background service

## Architecture

```
pocket/
├── app/src/main/java/com/sutliff/pocket/
│   ├── AgentApp.kt              # Application class, starts bridge service
│   ├── MainActivity.kt          # Minimal status screen (no terminal UI)
│   ├── bridge/
│   │   └── AgentBridgeService.kt    # Foreground service, owns proot + agent
│   ├── data/
│   │   └── Models.kt            # InferenceConfig, ChatMessage, StreamChunk
│   ├── datastore/
│   │   └── DataStoreHelper.kt   # Config persistence
│   ├── network/
│   │   └── InferenceClient.kt   # OpenAI-compatible API client
│   ├── runtime/
│   │   ├── HeadlessAgentRuntime.kt  # LLM streaming + tool execution
│   │   └── ProotManager.kt          # proot/Alpine extraction + provisioning (ensureReady)
│   ├── tools/
│   │   └── ToolRegistry.kt      # exec, fs_read, fs_list, health
│   └── triggers/
│       ├── SmsTriggerReceiver.kt    # SMS regex → agent session (+ SMS reply)
│       ├── CallReceiver.kt          # Incoming-call ringing → agent session
│       ├── NotificationTriggerService.kt  # Notification listener → agent session
│       └── BootReceiver.kt          # Restart service on boot
```

## Key Features

### Agent Runtime
- OpenAI-compatible inference server (configurable URL, API key, model)
- SSE streaming for real-time responses
- Tool calling: `exec`, `fs_read`, `fs_list`, `fs_write`, `fs_exists`, `health`
- Host `fs_*` tools are confined to the app sandbox: paths must canonicalise under `filesDir`/`cacheDir`/app-specific external files, or use the `/tmp`, `/workspace`, `/disks` mappings (backed by `cacheDir/tmp`, `filesDir/workspace`, `filesDir/disks`); `..`/symlink escapes and arbitrary absolute paths are rejected (`SandboxPath.kt`). The `disk` tool likewise confines import/delete names to the canonical `filesDir/disks` root (`resolveDiskFile` in `AndroidTools.kt`): `../`/symlink escapes and the disks dir itself are rejected, while flat names and `.tar.gz` suffix resolution keep working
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

| Permission | Purpose |
|---|---|
| `INTERNET` | Inference server communication |
| `RECEIVE_SMS` | SMS trigger receiver |
| `READ_SMS` | Read SMS content |
| `SEND_SMS` | SMS reply after an SMS-triggered agent session completes |
| `READ_PHONE_STATE` | Call trigger receiver (incoming-call state/number) |
| `RECEIVE_BOOT_COMPLETED` | Auto-start on boot |
| `FOREGROUND_SERVICE` | Keep bridge alive |
| `POST_NOTIFICATIONS` | Service notification |

## Build / CI

This repo is built in CI (Gitea Actions) — **no local Gradle/Android builds on sutliffserver**. The workflows run on the `[android]` runner with the `cimg/android:2026.07-node` image and build/publish via `scripts/ci-build-apks.py`.

Both build workflows bundle the Linux env before building by running `scripts/build-pocket-env.sh`, which fetches an aarch64 Alpine minirootfs + a static proot binary and produces `app/src/main/assets/env/alpine-rootfs.tar.gz` and `app/src/main/assets/env/proot` (the `env/` assets are generated in CI, not committed).

### Workflows

- `.gitea/workflows/build-apk.yaml` (`build-apk`) — triggers on `push` to `app/**`, `app-manifest.yaml`, the workflow itself, or `scripts/ci-*.py` / `scripts/build-pocket-env.sh`, and on `workflow_dispatch`. Builds the normal app using `app-manifest.yaml`.
- `.gitea/workflows/build-pocket-reed.yaml` (`build-pocket-reed`) — manual `workflow_dispatch` only. Injects a seeded config from the `POCKET_SEED_CONFIG_B64` secret into `app/src/main/assets/config.seed.json`, then builds/publishes using `app-manifest.reed.yaml` (private store dir `Pocket-Reed`). The seeded APK is personal and must not be published to the public store.

### Versioning

Both workflows use the same shared version job: `reeds/ci-pipelines/.gitea/workflows/android-version.yml@main` (with `package: com.sutliff.pocket`). The build job depends on that `version` job and passes `VERSION_CODE` / `VERSION_NAME` from its outputs into the build/publish step, keeping versioning consistent across normal and seeded builds.

### Static checks

`scripts/static-checks.py` is a stdlib-only sanity check (no Gradle, no Android SDK) over both workflows, the app manifests, `AndroidManifest.xml`, `app/build.gradle.kts`, the referenced scripts/paths, the secret-file guards in `.gitignore`, `WebTools.kt`'s `web_render` error precedence (`Error:` must win over extracted WebView error-page text on a main-frame failure), and the README Next Steps: shipped proot/trigger/SMS-reply work (verified against `ProotManager.kt`, the trigger receivers, and `SmsTriggerReceiver.kt`'s SMS reply) must not reappear there as TODOs. It runs in `.gitea/workflows/static-checks.yaml` on pushes touching those files, and as a fast pre-build step in both build workflows. Run it locally with:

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
- **Event triggers**: SMS/call/notification/boot receivers start agent sessions via `AgentBridgeService` (see "Event Triggers" / "SMS Triggers").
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

- **proot/Alpine extraction + bootstrapping on first launch** — `runtime/ProotManager.kt` `ensureReady()` extracts the CI-bundled `env/proot` and `env/alpine-rootfs.tar.gz` assets (`extractBundledProot()` / `extractBundledAlpine()`), falls back to downloading proot/Alpine when no bundled env ships, re-extracts when a new bundled image ships (versioned marker), and provisions packages via `provisionPackages()` when not pre-provisioned. `extractTarGz()` prefers `/system/bin/tar` when present and falls back to a pure-Java GZIP+ustar extractor (dirs/files/symlinks/hardlinks, exec bit, traversal/zip-slip guard) so extraction does not depend on the system binary.
- **Notification listener + call receiver triggers** — `triggers/NotificationTriggerService.kt` and `triggers/CallReceiver.kt`, alongside SMS and boot, with rules in `TriggerStore`. SMS and notification triggers are opt-in and disabled by default.
- **SMS reply after agent completes** — `triggers/SmsTriggerReceiver.kt` sends the session result back via `SmsManager` (multipart when long, notification fallback if sending fails).

Still open:

- On-device validation of the first-launch extraction/provisioning path (CI bundles the env into the APK, but extraction on a real device is not exercised by CI or static checks) — including the pure-Java tar fallback on devices without `/system/bin/tar`.
- Add trigger types beyond SMS/call/notification/boot.
- Continue hardening the headless runtime/bridge and keep CI/docs in sync with shipped behavior.