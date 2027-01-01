#!/usr/bin/env python3
"""Lightweight static sanity checks for Pocket's CI + manifests (stdlib only).

Purpose: catch, in seconds and without Gradle/Android tooling, the exact
drift this repo has already shipped once:

  * one build workflow drifting away from the shared ``android-version``
    job (``reeds/ci-pipelines/.../android-version.yml@main``) that the
    other workflow uses, or losing its ``VERSION_CODE``/``VERSION_NAME``
    wiring / ``needs: version`` / ``fetch-depth: 0``;
  * the two app manifests (public vs. personal seeded build) drifting in
    package name, gradle task, or -- worst case -- ``storeDir``, which
    would publish Reed's seeded APK to the public store;
  * workflows/scripts/README referencing files that do not exist;
  * the seeded-build secret file (``config.seed.json``) or the generated
    ``assets/env/`` tree getting committed;
  * ``AndroidManifest.xml`` declaring components whose classes are gone,
    or the package identity in ``app/build.gradle.kts`` diverging from
    the manifests/workflows;
  * ``WebTools.kt`` ``WebRenderManager.render()`` returning extracted
    html before ``Error:`` -- on a main-frame failure the WebView still
    fires ``onPageFinished`` for its internal error page, so html-first
    returns error-page text instead of the real failure (and loses the
    main-frame-only error filter / dismiss-on-error PiP behaviour);
  * host ``fs_read``/``fs_list``/``fs_write``/``fs_exists`` resolving
    arbitrary absolute paths (or ``..``/symlink escapes out of the
    ``/tmp``/``/workspace``/``/disks`` mappings) instead of being
    confined by ``SandboxPath`` to canonical app-owned roots
    (likewise the ``disk`` tool's import/delete names, which used to
    resolve unsanitized under ``filesDir/disks`` -- delete called
    ``deleteRecursively()`` on the result);
  * unguarded tool dispatch in ``AgentSessionManager.run`` /
    ``HeadlessAgentRuntime.run`` (malformed tool-call JSON, nested arg
    values, or a throwing tool crashed the whole session instead of
    returning an ``Error:`` tool result), and ``fs_read`` copies
    throwing on non-numeric offset/limit or at EOF (``read == -1``);
  * the README "Next Steps" re-listing shipped work as TODO -- proot
    extraction/bootstrapping (``ProotManager.ensureReady``), the
    notification/call triggers, and the SMS reply all shipped long ago;
    the guard cross-checks README claims against the implementing code;
  * a new ``android:exported="true"`` manifest component (or a dropped
    gate permission on one) silently widening the app's entry-point
    surface -- exported components are allowlisted with their exact
    permission gate and intent actions (the no-permission Call/Boot
    receivers are the sole exception: system protected broadcasts);
  * the JVM unit tests under ``app/src/test`` (JUnit4, pure logic only)
    disappearing, picking up Android/mock dependencies, or no longer
    running via ``:app:testDebugUnitTest`` before ``assembleRelease``
    in ``scripts/ci-build-apks.py``;
  * the build-critical wrapper files (``gradlew``, ``gradlew.bat``,
    ``gradle/wrapper/gradle-wrapper.jar``, ``gradle.properties``,
    ``scripts/ci-publish-apk.py``) being truncated to zero bytes --
    commit ``a5375b1`` once zeroed all five, every ``build-apk`` run
    died with ``Exec format error './gradlew'``, and static-checks
    stayed green because it only pinned gradlew's exec bit. Sizes and
    content signatures are now pinned so a truncation fails here first;
  * the runner's Gradle user home filling across jobs until the
    wrapper dies unpacking (``No space left on device``) before Gradle
    starts -- ``scripts/ci-build-apks.py`` now logs disk usage and
    prunes partial/incomplete wrapper dists (plus rebuildable caches
    and stale wrapper versions when free space is low) before the
    first gradlew invocation, confined to ``$GRADLE_USER_HOME``.

Design constraints (see AGENTS.md / README "Build / CI"):

  * No Gradle, no Android SDK, no device: this runs in plain CI on
    ``python3`` alone and finishes before any build starts.
  * Stdlib only. If PyYAML happens to be installed (CI installs
    ``python3-yaml`` for ``ci-build-apks.py``) the workflows/manifests
    are also parsed structurally; if it is absent (local dev boxes) the
    same invariants are checked with text/regex fallbacks. A missing
    dependency is a WARNING, never a silent pass of a broken tree and
    never a hard failure of a good one.

Usage:
    python3 scripts/static-checks.py [--root DIR]

Exit codes: 0 = all checks passed, 1 = at least one check failed.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

try:  # Optional: stronger structural parsing when available.
    import yaml
except Exception:  # pragma: no cover - depends on environment
    yaml = None

EXPECTED_PACKAGE = "com.sutliff.pocket"
SHARED_VERSION_WORKFLOW = (
    "reeds/ci-pipelines/.gitea/workflows/android-version.yml@main"
)
BUILD_WORKFLOWS = ["build-apk.yaml", "build-pocket-reed.yaml"]
STATIC_WORKFLOW = "static-checks.yaml"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"

# The placeholder versionCode derivation in app/build.gradle.kts refuses
# shallow clones (count < 2), so checkout MUST use full history.
EXPECTED_PUSH_PATHS = {
    "app/**",
    "app-manifest.yaml",
    ".gitea/workflows/build-apk.yaml",
    "scripts/ci-*.py",
    "scripts/build-pocket-env.sh",
    "scripts/static-checks.py",
}

CORE_COMPONENTS = {
    ".MainActivity",
    ".bridge.AgentBridgeService",
    ".triggers.SmsTriggerReceiver",
    ".triggers.BootReceiver",
}


class Reporter:
    def __init__(self):
        self.passed = 0
        self.failed = []
        self.warnings = []

    def ok(self, msg):
        self.passed += 1
        print(f"PASS  {msg}")

    def fail(self, msg):
        self.failed.append(msg)
        print(f"FAIL  {msg}")

    def warn(self, msg):
        self.warnings.append(msg)
        print(f"WARN  {msg}")

    def check(self, cond, ok_msg, fail_msg):
        if cond:
            self.ok(ok_msg)
        else:
            self.fail(fail_msg)
        return bool(cond)


def read_text(root, rel):
    p = root / rel
    if not p.is_file():
        return None
    return p.read_text(encoding="utf-8", errors="replace")


def dedup_top_level_keys(text):
    keys = re.findall(r"^([A-Za-z0-9_-]+):", text, flags=re.M)
    seen, dupes = set(), []
    for k in keys:
        if k in seen and k not in dupes:
            dupes.append(k)
        seen.add(k)
    return dupes


def extract_push_paths(text):
    """Text fallback: list items under the first `paths:` block."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)paths:\s*$", line)
        if not m:
            continue
        base_indent = len(m.group(1))
        out = []
        for nxt in lines[i + 1:]:
            if not nxt.strip():
                continue
            indent = len(nxt) - len(nxt.lstrip())
            if indent <= base_indent:
                break
            item = re.match(r"^\s*-\s*'?([^'\"]+)'?\s*$", nxt)
            if item:
                out.append(item.group(1).strip())
        return out
    return []


def structured_on(data):
    # PyYAML (YAML 1.1) parses the bare key `on:` as boolean True.
    if not isinstance(data, dict):
        return {}
    on = data.get("on", data.get(True))
    return on if isinstance(on, dict) else {}


def collect_step_envs(data):
    envs = []
    jobs = data.get("jobs") if isinstance(data, dict) else None
    for job in (jobs or {}).values():
        if not isinstance(job, dict):
            continue
        for step in job.get("steps") or []:
            if isinstance(step, dict) and isinstance(step.get("env"), dict):
                envs.append(step["env"])
    return envs


def check_path_exists(rpt, root, rel, label=None):
    return rpt.check(
        (root / rel).exists(),
        f"{label or rel} exists",
        f"{label or rel} MISSING: {rel}",
    )


def check_glob_or_path_matches(rpt, root, pattern, label):
    if any(c in pattern for c in "*?["):
        matches = list(root.glob(pattern))
        rpt.check(
            bool(matches),
            f"{label} pattern {pattern!r} matches {len(matches)} file(s)",
            f"{label} pattern {pattern!r} matches NO files",
        )
    else:
        check_path_exists(rpt, root, pattern, f"{label} path {pattern!r}")


def check_workflows(rpt, root):
    wf_dir = root / ".gitea" / "workflows"
    if not rpt.check(wf_dir.is_dir(), ".gitea/workflows/ exists",
                     ".gitea/workflows/ MISSING"):
        return {}
    files = sorted(
        p for p in wf_dir.iterdir()
        if p.is_file() and p.suffix in (".yaml", ".yml")
    )
    rpt.check(len(files) >= 2,
              f"found {len(files)} workflow file(s)",
              "expected at least 2 workflow files")

    texts = {}
    for path in files:
        rel = f".gitea/workflows/{path.name}"
        text = path.read_text(encoding="utf-8", errors="replace")
        texts[path.name] = text

        rpt.check("\t" not in text,
                  f"{rel}: no tab characters (YAML indentation)",
                  f"{rel}: contains TAB characters")
        dupes = dedup_top_level_keys(text)
        rpt.check(not dupes,
                  f"{rel}: no duplicate top-level keys",
                  f"{rel}: duplicate top-level keys {dupes}")
        for key in ("name", "on", "jobs"):
            rpt.check(re.search(rf"^{key}:", text, flags=re.M) is not None,
                      f"{rel}: has top-level '{key}:'",
                      f"{rel}: missing top-level '{key}:'")

        # Referenced scripts must exist (glob tokens must match something).
        for token in sorted(set(re.findall(r"scripts/[A-Za-z0-9_.\-*]+", text))):
            check_glob_or_path_matches(rpt, root, token,
                                       f"{rel} references")

        if yaml is not None:
            try:
                data = yaml.safe_load(text)
                rpt.check(isinstance(data, dict),
                          f"{rel}: parses as a YAML mapping",
                          f"{rel}: YAML parse did not yield a mapping")
            except Exception as exc:  # yaml.YAMLError and friends
                rpt.fail(f"{rel}: YAML parse error: {exc}")
    return texts


def check_build_workflow_common(rpt, root, name, text):
    rel = f".gitea/workflows/{name}"
    rpt.check(SHARED_VERSION_WORKFLOW in text,
              f"{rel}: uses shared version job {SHARED_VERSION_WORKFLOW}",
              f"{rel}: shared version job MISSING ({SHARED_VERSION_WORKFLOW})")
    rpt.check(re.search(rf"package:\s*{re.escape(EXPECTED_PACKAGE)}\b", text) is not None,
              f"{rel}: version job package is {EXPECTED_PACKAGE}",
              f"{rel}: version job package is not {EXPECTED_PACKAGE}")
    rpt.check(re.search(r"(?:needs:\s*version\b|needs:\s*\n\s*-\s*version\b)", text) is not None,
              f"{rel}: build job needs the version job",
              f"{rel}: build job does not declare `needs: version`")
    rpt.check(re.search(r"VERSION_CODE:\s*\$\{\{\s*needs\.version\.outputs\.version_code\s*\}\}", text) is not None,
              f"{rel}: VERSION_CODE wired from needs.version.outputs",
              f"{rel}: VERSION_CODE not wired from needs.version.outputs.version_code")
    rpt.check(re.search(r"VERSION_NAME:\s*\$\{\{\s*needs\.version\.outputs\.version_name\s*\}\}", text) is not None,
              f"{rel}: VERSION_NAME wired from needs.version.outputs",
              f"{rel}: VERSION_NAME not wired from needs.version.outputs.version_name")
    rpt.check(re.search(r"fetch-depth:\s*0\b", text) is not None,
              f"{rel}: checkout uses fetch-depth: 0 (versionCode needs git history)",
              f"{rel}: checkout missing `fetch-depth: 0`")
    rpt.check(re.search(r"runs-on:.*android", text) is not None,
              f"{rel}: runs on the [android] runner",
              f"{rel}: does not run on the [android] runner")
    rpt.check("bash scripts/build-pocket-env.sh" in text,
              f"{rel}: builds the bundled env via scripts/build-pocket-env.sh",
              f"{rel}: never runs scripts/build-pocket-env.sh")
    rpt.check("python3 scripts/ci-build-apks.py" in text,
              f"{rel}: builds/publishes via scripts/ci-build-apks.py",
              f"{rel}: never runs scripts/ci-build-apks.py")
    rpt.check("python3 scripts/static-checks.py" in text,
              f"{rel}: runs scripts/static-checks.py before building",
              f"{rel}: does not run scripts/static-checks.py")

    if yaml is not None:
        try:
            data = yaml.safe_load(text) or {}
        except Exception:
            return  # parse failure already reported in generic checks
        jobs = data.get("jobs") or {}
        version_job = jobs.get("version") or {}
        rpt.check(version_job.get("uses") == SHARED_VERSION_WORKFLOW,
                  f"{rel}: jobs.version.uses is the shared android-version workflow",
                  f"{rel}: jobs.version.uses != {SHARED_VERSION_WORKFLOW}")
        rpt.check((version_job.get("with") or {}).get("package") == EXPECTED_PACKAGE,
                  f"{rel}: jobs.version.with.package == {EXPECTED_PACKAGE}",
                  f"{rel}: jobs.version.with.package mismatch")
        needs = (jobs.get("build") or {}).get("needs")
        needs_list = [needs] if isinstance(needs, str) else list(needs or [])
        rpt.check("version" in needs_list,
                  f"{rel}: jobs.build.needs includes 'version'",
                  f"{rel}: jobs.build.needs does not include 'version'")
        envs = collect_step_envs(data)
        rpt.check(any(str(e.get("VERSION_CODE", "")).replace(" ", "")
                      == "${{needs.version.outputs.version_code}}" for e in envs),
                  f"{rel}: a step env passes VERSION_CODE from the version job",
                  f"{rel}: no step env passes VERSION_CODE from the version job")
        on = structured_on(data)
        rpt.check("workflow_dispatch" in on,
                  f"{rel}: triggers on workflow_dispatch",
                  f"{rel}: missing workflow_dispatch trigger")


def check_build_apk_specific(rpt, root, text):
    rel = f".gitea/workflows/build-apk.yaml"
    paths = set(extract_push_paths(text))

    if yaml is not None:
        try:
            data = yaml.safe_load(text) or {}
            push = (structured_on(data).get("push") or {})
            if isinstance(push, dict) and isinstance(push.get("paths"), list):
                paths = set(str(p) for p in push["paths"])
        except Exception:
            pass

    rpt.check("app/**" in paths,
              f"{rel}: push trigger watches app/**",
              f"{rel}: push trigger does not watch app/**")
    rpt.check(re.search(r"^\s+push:", text, flags=re.M) is not None,
              f"{rel}: has a push trigger",
              f"{rel}: missing push trigger")
    missing = sorted(EXPECTED_PUSH_PATHS - paths)
    rpt.check(not missing,
              f"{rel}: push paths cover all expected triggers",
              f"{rel}: push paths missing {missing}")
    for pattern in sorted(paths):
        check_glob_or_path_matches(rpt, root, pattern, f"{rel} push path")


def check_reed_specific(rpt, root, text):
    rel = f".gitea/workflows/build-pocket-reed.yaml"
    rpt.check(re.search(r"^\s{2}push:", text, flags=re.M) is None,
              f"{rel}: manual-only (no push trigger; seeded build is personal)",
              f"{rel}: has a push trigger -- seeded build must stay manual-only")
    rpt.check(re.search(r"APP_MANIFEST:\s*app-manifest\.reed\.yaml\b", text) is not None,
              f"{rel}: seeded build selects app-manifest.reed.yaml",
              f"{rel}: APP_MANIFEST is not app-manifest.reed.yaml")
    rpt.check("POCKET_SEED_CONFIG_B64" in text,
              f"{rel}: seeded config comes from the POCKET_SEED_CONFIG_B64 secret",
              f"{rel}: POCKET_SEED_CONFIG_B64 secret reference missing")
    rpt.check(re.search(r"app/src/main/assets/config\.seed\.json", text) is not None,
              f"{rel}: writes the seed to app/src/main/assets/config.seed.json",
              f"{rel}: never writes app/src/main/assets/config.seed.json")
    rpt.check(re.search(r"json\.load\(open\([^)]*config\.seed\.json", text) is not None,
              f"{rel}: validates the seeded config is JSON before building",
              f"{rel}: seeded config is not JSON-validated before building")


def check_static_workflow(rpt, root, texts):
    text = texts.get(STATIC_WORKFLOW)
    if text is None:
        rpt.fail(f".gitea/workflows/{STATIC_WORKFLOW} MISSING")
        return
    rel = f".gitea/workflows/{STATIC_WORKFLOW}"
    rpt.check("python3 scripts/static-checks.py" in text,
              f"{rel}: runs scripts/static-checks.py",
              f"{rel}: does not run scripts/static-checks.py")
    rpt.check("workflow_dispatch:" in text,
              f"{rel}: triggers on workflow_dispatch",
              f"{rel}: missing workflow_dispatch trigger")
    # 'gradlew' as a push-path trigger is fine (and required -- see
    # check_build_critical_files); only an actual build invocation is not.
    rpt.check(re.search(r"(\./gradlew\b|run:\s*[^\n]*\bgradlew\b|run:\s*[^\n]*ci-build-apks)", text) is None,
              f"{rel}: stays lightweight (no Gradle/build step)",
              f"{rel}: contains a Gradle/build step -- this workflow must stay static-only")
    rpt.check("app/src/main/java/com/sutliff/pocket/tools/WebTools.kt" in text,
              f"{rel}: push trigger watches WebTools.kt (web_render error-precedence guard)",
              f"{rel}: push paths do not watch WebTools.kt -- the web_render guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/runtime/ProotManager.kt" in text,
              f"{rel}: push trigger watches ProotManager.kt (README Next Steps guard)",
              f"{rel}: push paths do not watch ProotManager.kt -- the README Next Steps guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/bridge/DebugToolReceiver.kt" in text,
              f"{rel}: push trigger watches DebugToolReceiver.kt (DUMP-gate guard)",
              f"{rel}: push paths do not watch DebugToolReceiver.kt -- the DUMP-gate guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/tools/SandboxPath.kt" in text,
              f"{rel}: push trigger watches SandboxPath.kt (fs_* sandbox-confinement guard)",
              f"{rel}: push paths do not watch SandboxPath.kt -- the sandbox-confinement guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/tools/ToolRegistry.kt" in text,
              f"{rel}: push trigger watches ToolRegistry.kt (fs_* sandbox-confinement guard)",
              f"{rel}: push paths do not watch ToolRegistry.kt -- the sandbox-confinement guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt" in text,
              f"{rel}: push trigger watches AgentSessionManager.kt (tool-dispatch crashproof guard)",
              f"{rel}: push paths do not watch AgentSessionManager.kt -- the tool-dispatch guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/runtime/HeadlessAgentRuntime.kt" in text,
              f"{rel}: push trigger watches HeadlessAgentRuntime.kt (tool-dispatch crashproof guard)",
              f"{rel}: push paths do not watch HeadlessAgentRuntime.kt -- the tool-dispatch guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/tools/AndroidTools.kt" in text,
              f"{rel}: push trigger watches AndroidTools.kt (disk-path confinement guard)",
              f"{rel}: push paths do not watch AndroidTools.kt -- the disk-path confinement guard would only run inside full builds")

    rpt.check("app/src/main/java/com/sutliff/pocket/tools/BoundedProcessOutput.kt" in text,
              f"{rel}: push trigger watches BoundedProcessOutput.kt (bounded subprocess IO guard)",
              f"{rel}: push paths do not watch BoundedProcessOutput.kt -- the bounded subprocess IO guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/network/NetworkMonitor.kt" in text,
              f"{rel}: push trigger watches NetworkMonitor.kt (README permission-consumer guard)",
              f"{rel}: push paths do not watch NetworkMonitor.kt -- the ACCESS_NETWORK_STATE consumer guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/ui/screens/PermissionsSettingsScreen.kt" in text,
              f"{rel}: push trigger watches PermissionsSettingsScreen.kt (README permission-consumer guard)",
              f"{rel}: push paths do not watch PermissionsSettingsScreen.kt -- the location opt-in consumer guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/triggers/BootReceiver.kt" in text,
              f"{rel}: push trigger watches BootReceiver.kt (exported-component inventory guard)",
              f"{rel}: push paths do not watch BootReceiver.kt -- the exported-component guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/bridge/DebugExecReceiver.kt" in text,
              f"{rel}: push trigger watches DebugExecReceiver.kt (exported-component inventory guard)",
              f"{rel}: push paths do not watch DebugExecReceiver.kt -- the exported-component guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/MainActivity.kt" in text,
              f"{rel}: push trigger watches MainActivity.kt (exported-component inventory guard)",
              f"{rel}: push paths do not watch MainActivity.kt -- the exported-component guard would only run inside full builds")
    rpt.check("app/src/main/java/com/sutliff/pocket/bridge/AgentBridgeService.kt" in text,
              f"{rel}: push trigger watches AgentBridgeService.kt (exported-component inventory guard)",
              f"{rel}: push paths do not watch AgentBridgeService.kt -- the exported-component guard would only run inside full builds")
    rpt.check("app/src/test/**" in text,
              f"{rel}: push trigger watches app/src/test/** (JVM unit-test guard)",
              f"{rel}: push paths do not watch app/src/test/** -- the unit-test guard would only run inside full builds")


def parse_manifest(rpt, root, rel):
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING")
        return None
    fields = {}
    if yaml is not None:
        try:
            data = yaml.safe_load(text) or {}
            apk = data.get("apk") or {}
            fields = {
                "top_name": data.get("name"),
                "package": apk.get("package"),
                "apk_name": apk.get("name"),
                "task": apk.get("task"),
                "storeDir": apk.get("storeDir"),
                "publisher": apk.get("publisher"),
            }
        except Exception as exc:
            rpt.fail(f"{rel}: YAML parse error: {exc}")
            return None
    else:
        def grab(pat):
            m = re.search(pat, text, flags=re.M)
            return m.group(1).strip().strip("'\"") if m else None

        fields = {
            "top_name": grab(r"^name:\s*(.+)$"),
            "package": grab(r"^\s+package:\s*(.+)$"),
            "apk_name": grab(r"^\s{2}name:\s*(.+)$"),
            "task": grab(r"^\s+task:\s*(.+)$"),
            "storeDir": grab(r"^\s+storeDir:\s*(.+)$"),
            "publisher": grab(r"^\s+publisher:\s*(.+)$"),
        }
    return fields


def check_manifests(rpt, root):
    public = parse_manifest(rpt, root, "app-manifest.yaml")
    reed = parse_manifest(rpt, root, "app-manifest.reed.yaml")
    parsed = {}
    for rel, fields in (("app-manifest.yaml", public),
                        ("app-manifest.reed.yaml", reed)):
        if fields is None:
            continue
        parsed[rel] = fields
        rpt.check(fields.get("package") == EXPECTED_PACKAGE,
                  f"{rel}: apk.package == {EXPECTED_PACKAGE}",
                  f"{rel}: apk.package is {fields.get('package')!r}, expected {EXPECTED_PACKAGE}")
        rpt.check(fields.get("task") == "assembleRelease",
                  f"{rel}: apk.task == assembleRelease",
                  f"{rel}: apk.task is {fields.get('task')!r}, expected assembleRelease")
        rpt.check(bool(fields.get("top_name")) and bool(fields.get("apk_name")),
                  f"{rel}: name fields present",
                  f"{rel}: name fields missing (top={fields.get('top_name')!r} apk={fields.get('apk_name')!r})")
        rpt.check(bool(fields.get("publisher")),
                  f"{rel}: publisher present ({fields.get('publisher')})",
                  f"{rel}: publisher missing")
    if public and reed:
        rpt.check(public.get("storeDir") == "Pocket",
                  "app-manifest.yaml: storeDir == Pocket (public store)",
                  f"app-manifest.yaml: storeDir is {public.get('storeDir')!r}, expected Pocket")
        rpt.check(reed.get("storeDir") == "Pocket-Reed",
                  "app-manifest.reed.yaml: storeDir == Pocket-Reed (private store)",
                  f"app-manifest.reed.yaml: storeDir is {reed.get('storeDir')!r}, expected Pocket-Reed")
        rpt.check(public.get("storeDir") != reed.get("storeDir"),
                  "manifests: public and seeded storeDirs differ (seed must not go public)",
                  "manifests: storeDirs are IDENTICAL -- seeded APK could publish to the public store!")
    return parsed


def check_gradle_and_manifest_xml(rpt, root):
    gradle = read_text(root, "app/build.gradle.kts")
    if gradle is None:
        rpt.fail("app/build.gradle.kts MISSING")
    else:
        for label, pat in (("namespace", r'namespace\s*=\s*"([^"]+)"'),
                           ("applicationId", r'applicationId\s*=\s*"([^"]+)"')):
            m = re.search(pat, gradle)
            value = m.group(1) if m else None
            rpt.check(value == EXPECTED_PACKAGE,
                      f"app/build.gradle.kts: {label} == {EXPECTED_PACKAGE}",
                      f"app/build.gradle.kts: {label} is {value!r}, expected {EXPECTED_PACKAGE}")
        m = re.search(r"targetSdk\s*=\s*(\d+)", gradle)
        value = m.group(1) if m else None
        rpt.check(value == "28",
                  "app/build.gradle.kts: targetSdk == 28 (deliberate: API 29+ W^X blocks proot execve from filesDir)",
                  f"app/build.gradle.kts: targetSdk is {value!r}, expected 28 (see comment in file: W^X/proot)")
        rpt.check("VERSION_CODE" in gradle and "VERSION_NAME" in gradle,
                  "app/build.gradle.kts: accepts VERSION_CODE/VERSION_NAME from CI",
                  "app/build.gradle.kts: no VERSION_CODE/VERSION_NAME env passthrough")

    settings = read_text(root, "settings.gradle.kts") or ""
    rpt.check('include(":app")' in settings,
              'settings.gradle.kts: includes ":app"',
              'settings.gradle.kts: does not include(":app")')

    rpt.check(os.access(root / "gradlew", os.X_OK),
              "gradlew exists and is executable",
              "gradlew MISSING or not executable")
    check_path_exists(rpt, root, "gradlew.bat", "gradlew.bat")
    wrapper = read_text(root, "gradle/wrapper/gradle-wrapper.properties") or ""
    rpt.check("distributionUrl=" in wrapper,
              "gradle/wrapper/gradle-wrapper.properties: distributionUrl present",
              "gradle/wrapper/gradle-wrapper.properties: no distributionUrl")

    # AndroidManifest.xml: well-formed, declared classes exist on disk.
    manifest_path = root / "app/src/main/AndroidManifest.xml"
    if not rpt.check(manifest_path.is_file(),
                     "app/src/main/AndroidManifest.xml exists",
                     "app/src/main/AndroidManifest.xml MISSING"):
        return
    try:
        tree = ET.parse(manifest_path)
    except Exception as exc:
        rpt.fail(f"app/src/main/AndroidManifest.xml: not well-formed XML: {exc}")
        return
    rpt.ok("app/src/main/AndroidManifest.xml: well-formed XML")

    declared = set()
    for elem in tree.getroot().iter():
        name = elem.get(f"{ANDROID_NS}name")
        if name and elem.tag.split("}")[-1] in (
                "activity", "service", "receiver", "provider"):
            declared.add(name)
    pkg_path = EXPECTED_PACKAGE.replace(".", "/")
    for name in sorted(declared):
        if name.startswith("."):
            kt = (root / "app/src/main/java" / pkg_path
                  / (name[1:].replace(".", "/") + ".kt"))
            rpt.check(kt.is_file(),
                      f"AndroidManifest.xml: component {name} -> {kt.relative_to(root)}",
                      f"AndroidManifest.xml: component {name} class file MISSING ({kt.relative_to(root)})")
    missing_core = sorted(CORE_COMPONENTS - declared)
    rpt.check(not missing_core,
              "AndroidManifest.xml: core components declared (MainActivity/bridge/SMS/boot)",
              f"AndroidManifest.xml: core components missing {missing_core}")

    # Exported debug ADB hooks must both stay DUMP-gated. DebugExecReceiver
    # got android.permission.DUMP in aae1c52 after a QA finding that any app
    # could broadcast shell commands into the sandbox; DebugToolReceiver
    # (added later, vc193) exposed the same class of surface -- arbitrary
    # registered tools (exec/pkg/disk/serve/...) via AndroidToolRegistry --
    # with no permission at all. adb shell holds DUMP, ordinary apps do
    # not, so the gate keeps the QA hook working while denying other apps.
    receivers = {}
    for elem in tree.getroot().iter():
        if elem.tag.split("}")[-1] != "receiver":
            continue
        rname = elem.get(f"{ANDROID_NS}name")
        if rname:
            receivers[rname] = elem
    for debug_receiver in (".bridge.DebugExecReceiver", ".bridge.DebugToolReceiver"):
        elem = receivers.get(debug_receiver)
        perm = elem.get(f"{ANDROID_NS}permission") if elem is not None else None
        exported = elem.get(f"{ANDROID_NS}exported") if elem is not None else None
        rpt.check(perm == "android.permission.DUMP" and exported == "true",
                  f"AndroidManifest.xml: {debug_receiver} is exported but gated by android.permission.DUMP (adb shell only)",
                  f"AndroidManifest.xml: {debug_receiver} permission={perm!r} exported={exported!r} -- exported debug receiver must require android.permission.DUMP (any app could otherwise broadcast to it)")


def check_exported_component_inventory(rpt, root):
    """Every exported manifest component is allowlisted, gate and all.

    ``android:exported="true"`` components are reachable by other apps
    (or by anyone who can broadcast/start them), so the exported set is
    an inventory that must change deliberately, in the same commit as a
    guard update -- not by accident. The allowlist baked in here:

      * ``.MainActivity`` -- launcher entry (MAIN + LAUNCHER), no gate;
      * ``SmsTriggerReceiver`` -- BROADCAST_SMS (deliverable only by the
        system SMS sender holding that permission);
      * ``NotificationTriggerService`` -- BIND_NOTIFICATION_LISTENER_SERVICE;
      * ``DebugExecReceiver`` / ``DebugToolReceiver`` -- DUMP (adb shell
        only; tasks 6 precedent, any app could otherwise drive the
        exec/tool hooks);
      * ``CallReceiver`` / ``BootReceiver`` -- NO permission, the sole
        exception: PHONE_STATE and BOOT_COMPLETED are system protected
        broadcasts that only the OS can send, so ordinary apps cannot
        spoof them. Their intent actions are pinned exactly (any extra
        action would be an unguarded entry point) and the manifest
        comment documents the exception.

    ``AgentBridgeService`` must stay ``exported="false"`` (in-process
    bridge; exporting it would expose the agent runtime surface).
    Every component must also declare ``android:exported`` explicitly
    (omitting it falls back to intent-filter defaults), and the
    exported=true set must equal the allowlist exactly -- a new
    exported component, a flipped ``false``, or a dropped/changed gate
    permission all fail here.
    """
    manifest_rel = "app/src/main/AndroidManifest.xml"
    manifest_path = root / manifest_rel
    if not rpt.check(manifest_path.is_file(),
                     f"{manifest_rel} exists (exported-component inventory guard)",
                     f"{manifest_rel} MISSING (exported-component inventory guard)"):
        return
    try:
        tree = ET.parse(manifest_path)
    except Exception as exc:
        rpt.fail(f"{manifest_rel}: not well-formed XML: {exc}")
        return

    components = {}
    for elem in tree.getroot().iter():
        if elem.tag.split("}")[-1] not in ("activity", "activity-alias",
                                            "service", "receiver", "provider"):
            continue
        name = elem.get(f"{ANDROID_NS}name")
        if not name:
            continue
        actions, categories = set(), set()
        for sub in elem.iter():
            sub_tag = sub.tag.split("}")[-1]
            sub_name = sub.get(f"{ANDROID_NS}name")
            if not sub_name:
                continue
            if sub_tag == "action":
                actions.add(sub_name)
            elif sub_tag == "category":
                categories.add(sub_name)
        components[name] = {
            "exported": elem.get(f"{ANDROID_NS}exported"),
            "permission": elem.get(f"{ANDROID_NS}permission"),
            "actions": actions,
            "categories": categories,
        }
    rpt.check(bool(components),
              f"{manifest_rel}: component inventory parsed for exported-component guard ({len(components)} components)",
              f"{manifest_rel}: no components parsed -- exported-inventory guard would be vacuous")

    launcher_category = "android.intent.category.LAUNCHER"
    allowlist = {
        ".MainActivity": (None, {"android.intent.action.MAIN"}),
        ".triggers.SmsTriggerReceiver": (
            "android.permission.BROADCAST_SMS",
            {"android.provider.Telephony.SMS_RECEIVED"}),
        ".triggers.CallReceiver": (
            None, {"android.intent.action.PHONE_STATE"}),
        ".triggers.BootReceiver": (
            None, {"android.intent.action.BOOT_COMPLETED"}),
        ".triggers.NotificationTriggerService": (
            "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE",
            {"android.service.notification.NotificationListenerService"}),
        ".bridge.DebugExecReceiver": (
            "android.permission.DUMP", {"com.sutliff.pocket.DEBUG_EXEC"}),
        ".bridge.DebugToolReceiver": (
            "android.permission.DUMP", {"com.sutliff.pocket.DEBUG_TOOL"}),
    }
    for name in sorted(allowlist):
        expected_perm, expected_actions = allowlist[name]
        entry = components.get(name)
        gate_label = expected_perm or "no permission (system protected broadcast / launcher)"
        rpt.check(entry is not None and entry["exported"] == "true"
                  and entry["permission"] == expected_perm,
                  f"{manifest_rel}: {name} is exported=true gated by {gate_label}",
                  f"{manifest_rel}: {name} exported={entry['exported'] if entry else None!r} permission={entry['permission'] if entry else None!r} -- allowlisted exported component must stay exported=true with permission {expected_perm!r} (dropped/changed gate = unguarded entry point)")
        intent_ok = (entry is not None and entry["actions"] == expected_actions
                     and (name != ".MainActivity"
                          or launcher_category in entry["categories"]))
        rpt.check(intent_ok,
                  f"{manifest_rel}: {name} intent actions pinned exactly ({sorted(expected_actions)})",
                  f"{manifest_rel}: {name} actions={sorted(entry['actions']) if entry else None!r} -- exported component actions must match the allowlist exactly (extra actions are unguarded entry points; Call/Boot are protected-broadcast-only)")

    exported_now = {n for n, c in components.items() if c["exported"] == "true"}
    rpt.check(exported_now == set(allowlist),
              f"{manifest_rel}: exported=true set equals the allowlist exactly ({len(allowlist)} components)",
              f"{manifest_rel}: exported=true set differs from allowlist -- unexpected {sorted(exported_now - set(allowlist))} missing {sorted(set(allowlist) - exported_now)} (a new exported component must be allowlisted here deliberately, with its gate permission)")
    undeclared = sorted(n for n, c in components.items() if c["exported"] is None)
    rpt.check(not undeclared,
              f"{manifest_rel}: every component declares android:exported explicitly",
              f"{manifest_rel}: components without an explicit android:exported: {undeclared} -- omitted attribute falls back to intent-filter defaults")
    bridge = components.get(".bridge.AgentBridgeService")
    rpt.check(bridge is not None and bridge["exported"] == "false",
              f"{manifest_rel}: AgentBridgeService stays exported=false (in-process bridge only)",
              f"{manifest_rel}: AgentBridgeService exported={bridge['exported'] if bridge else None!r} -- the bridge service must stay exported=false")

    manifest_text = read_text(root, manifest_rel) or ""
    rpt.check("Call and Boot receivers are exported with no android:permission"
              in manifest_text and "system protected broadcasts" in manifest_text,
              f"{manifest_rel}: Call/Boot no-permission exception documented (system protected broadcasts)",
              f"{manifest_rel}: Call/Boot exception comment missing -- document why these two receivers alone are exported with no permission (system protected broadcasts ordinary apps cannot spoof)")


def check_scripts(rpt, root):
    for rel in ("scripts/ci-build-apks.py", "scripts/ci-publish-apk.py",
                "scripts/static-checks.py"):
        check_path_exists(rpt, root, rel, rel)
    env_sh = root / "scripts/build-pocket-env.sh"
    rpt.check(env_sh.is_file() and os.access(env_sh, os.X_OK),
              "scripts/build-pocket-env.sh exists and is executable",
              "scripts/build-pocket-env.sh MISSING or not executable")

    # Python syntax (compile in-memory; never write __pycache__).
    for py in sorted((root / "scripts").glob("*.py")):
        try:
            compile(py.read_text(encoding="utf-8"), str(py), "exec")
            rpt.ok(f"{py.relative_to(root)}: compiles under python3 stdlib")
        except SyntaxError as exc:
            rpt.fail(f"{py.relative_to(root)}: syntax error: {exc}")

    # Shell syntax, when bash is available.
    if env_sh.is_file():
        if shutil.which("bash"):
            res = subprocess.run(["bash", "-n", str(env_sh)],
                                 capture_output=True, text=True)
            rpt.check(res.returncode == 0,
                      "scripts/build-pocket-env.sh: `bash -n` syntax OK",
                      f"scripts/build-pocket-env.sh: `bash -n` failed: {res.stderr.strip()}")
        else:
            rpt.warn("bash not available -- skipped `bash -n` on build-pocket-env.sh")

    ci_build = read_text(root, "scripts/ci-build-apks.py") or ""
    rpt.check("APP_MANIFEST" in ci_build and "app-manifest.yaml" in ci_build,
              "scripts/ci-build-apks.py: defaults to app-manifest.yaml, honours $APP_MANIFEST",
              "scripts/ci-build-apks.py: APP_MANIFEST handling/default changed")
    rpt.check("gradlew" in ci_build,
              "scripts/ci-build-apks.py: invokes gradlew (build entry point)",
              "scripts/ci-build-apks.py: no longer invokes gradlew")

    env_text = read_text(root, "scripts/build-pocket-env.sh") or ""
    rpt.check("app/src/main/assets/env" in env_text
              and "alpine-rootfs.tar.gz" in env_text
              and "proot" in env_text,
              "scripts/build-pocket-env.sh: produces assets/env/{alpine-rootfs.tar.gz,proot}",
              "scripts/build-pocket-env.sh: env output paths changed")

    # Hardened fetch flags (goal 11, task 29): c58d936's build died on the
    # proot curl after 2m31s at 0 bytes -- bare --retry does not retry recv
    # failures (curl 35), and with no timeouts a hung transfer stalls until
    # the job timeout. Pin the CURL_FETCH_OPTS definition, require both
    # fetch lines to use it with an explicit --max-time, and forbid any
    # additional bare curl line (a new fetch must be hardened deliberately).
    rpt.check('CURL_FETCH_OPTS="--retry 8 --retry-all-errors --retry-delay 10 --connect-timeout 60"' in env_text,
              "scripts/build-pocket-env.sh: CURL_FETCH_OPTS pins retry-all-errors + generous timeouts/retries",
              "scripts/build-pocket-env.sh: CURL_FETCH_OPTS definition changed -- fetches must keep --retry 8 --retry-all-errors --retry-delay 10 --connect-timeout 60 (bare --retry misses curl 35 recv failures; task 94: SSL-connect flake to github.com needs headroom)")
    curl_lines = [ln.strip() for ln in env_text.splitlines() if ln.strip().startswith("curl ")]
    rpt.check(len(curl_lines) == 2,
              "scripts/build-pocket-env.sh: exactly the 2 known curl fetch lines (minirootfs + proot)",
              f"scripts/build-pocket-env.sh: {len(curl_lines)} curl lines -- a new fetch needs the hardened flags + this guard updated")
    for ln in curl_lines:
        rpt.check("$CURL_FETCH_OPTS" in ln and re.search(r"--max-time \d+", ln),
                  f"scripts/build-pocket-env.sh: fetch line uses $CURL_FETCH_OPTS + --max-time: {ln[:60]}...",
                  f"scripts/build-pocket-env.sh: fetch line missing $CURL_FETCH_OPTS/--max-time (unbounded hang risk): {ln[:80]}")
    mini_line = next((ln for ln in curl_lines if "MINIROOTFS_URL" in ln), "")
    proot_line = next((ln for ln in curl_lines if "PROOT_URL" in ln), "")
    rpt.check("--max-time 900" in mini_line,
              "scripts/build-pocket-env.sh: minirootfs fetch capped at --max-time 900",
              "scripts/build-pocket-env.sh: minirootfs fetch --max-time 900 missing/changed")
    rpt.check("--max-time 300" in proot_line,
              "scripts/build-pocket-env.sh: proot fetch capped at --max-time 300",
              "scripts/build-pocket-env.sh: proot fetch --max-time 300 missing/changed")
    rpt.check("--retry 3" not in env_text,
              "scripts/build-pocket-env.sh: no legacy weak retry flags remain",
              "scripts/build-pocket-env.sh: --retry 3 reintroduced -- bare retry misses recv failures (curl 35)")
    sc_yaml = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check("'scripts/build-pocket-env.sh'" in sc_yaml,
              "static-checks.yaml: watches scripts/build-pocket-env.sh (fetch-flag changes retrigger checks)",
              "static-checks.yaml: scripts/build-pocket-env.sh watch dropped -- fetch-flag regressions would not be checked")


def check_web_render_error_precedence(rpt, root):
    rel = "app/src/main/java/com/sutliff/pocket/tools/WebTools.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (web_render error-precedence guard)")
        return
    # Only main-frame failures may set `error` (this overload also fires
    # for subresources), matching the dismiss-on-any-error PiP logic below.
    rpt.check("request?.isForMainFrame != true" in text,
              f"{rel}: onReceivedError only records main-frame failures",
              f"{rel}: main-frame filter (isForMainFrame) missing -- subresource errors would fail a good render")
    # Dismiss must be synchronous (awaited) so the stale postDelayed extract
    # callback is actually removed before render() returns (task 133) -- a
    # plain async UI-thread post races the pending callback.
    rpt.check(
        "if (error != null)" in text
        and "dismissPipOnUi()" in text
        and "val dismissed = CountDownLatch(1)" in text
        and "dismissed.countDown()" in text
        and "dismissed.await(2, TimeUnit.SECONDS)" in text,
        f"{rel}: PiP is dismissed synchronously whenever render() recorded an error (stale callback removed before return)",
        f"{rel}: PiP dismiss-on-error must run and be awaited on UI thread -- async-only dismiss races the stale extract callback (task 133)")
    rpt.check("pip.pendingExtract?.let { pip.webView.removeCallbacks(it) }" in text
              and "pip.pendingExtract = null" in text,
              f"{rel}: dismissPipOnUi() cancels the pending extract runnable (removeCallbacks) before destroying the PiP",
              f"{rel}: dismissPipOnUi() must remove the pending postDelayed extract callback (task 133)")
    # The return must test error before html: on a main-frame failure the
    # WebView still fires onPageFinished for its error page, so EXTRACT_JS
    # returns that page's text and an html-first return masks the failure.
    err_branch = re.search(r'!error\.isNullOrBlank\(\)\s*->\s*"Error:', text)
    html_branch = re.search(r'!html\.isNullOrBlank\(\)\s*->', text)
    rpt.check(err_branch is not None and html_branch is not None
              and err_branch.start() < html_branch.start(),
              f"{rel}: render() returns Error: before extracted html (error page must not mask a main-frame failure)",
              f"{rel}: render() must check error before html -- onPageFinished fires for the WebView error page, so html-first returns error-page text instead of Error:")


def check_readme_next_steps(rpt, root):
    """README Next Steps must track shipped reality, cross-checked in code.

    The old Next Steps listed three things as TODOs that had already
    shipped: proot extraction/bootstrapping (``ProotManager.ensureReady``
    + bundled-asset extraction), notification-listener/call triggers,
    and the SMS reply after an SMS-triggered session. Verify the
    implementing code is still there, that README names it, and that the
    stale TODO phrasing never comes back.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    proot_rel = f"{pkg}/runtime/ProotManager.kt"
    proot = read_text(root, proot_rel) or ""
    for needle, label in (
            ("ensureReady(", "ensureReady() first-launch bootstrapping"),
            ("extractBundledProot(", "extractBundledProot() (bundled env/proot asset)"),
            ("extractBundledAlpine(", "extractBundledAlpine() (bundled Alpine rootfs asset)")):
        rpt.check(needle in proot,
                  f"{proot_rel}: {label} present (README proot claim is shipped, not TODO)",
                  f"{proot_rel}: {label} MISSING -- README Next Steps claim would be stale the other way")

    sms_rel = f"{pkg}/triggers/SmsTriggerReceiver.kt"
    sms = read_text(root, sms_rel) or ""
    rpt.check("sendTextMessage" in sms and "sendMultipartTextMessage" in sms,
              f"{sms_rel}: SMS reply on completion present (sendTextMessage/sendMultipartTextMessage)",
              f"{sms_rel}: SMS reply sending MISSING -- README claim would be stale the other way")
    for rel in (f"{pkg}/triggers/CallReceiver.kt",
                f"{pkg}/triggers/NotificationTriggerService.kt",
                f"{pkg}/triggers/BootReceiver.kt"):
        check_path_exists(rpt, root, rel,
                          f"{rel} (shipped trigger named in README)")

    # Bounded subprocess IO shipped (tasks 16/17): every sync site routes
    # through BoundedProcessOutput, so README must document it as shipped
    # (never as a TODO) and name the timeout/kill mechanics. Structural
    # needles on code constructs only -- the helper KDoc mentions the old
    # unbounded pattern, so phrase needles would false-pass.
    bounded_rel = f"{pkg}/tools/BoundedProcessOutput.kt"
    bounded = read_text(root, bounded_rel) or ""
    rpt.check("object BoundedProcessOutput" in bounded and "fun runBounded(" in bounded
              and "fun runBoundedToString(" in bounded and "destroyForcibly()" in bounded,
              f"{bounded_rel}: BoundedProcessOutput runBounded/runBoundedToString + destroyForcibly present (README bounded-IO claim is shipped)",
              f"{bounded_rel}: BoundedProcessOutput missing runBounded/runBoundedToString/destroyForcibly -- README bounded-IO claim would be stale the other way")
    android_tools = read_text(root, f"{pkg}/tools/AndroidTools.kt") or ""
    rpt.check(android_tools.count("BoundedProcessOutput.runBounded") >= 5,
              f"{pkg}/tools/AndroidTools.kt: all sync sites bounded (>=5 BoundedProcessOutput.runBounded* uses: exec x2, pkg, disk export/import)",
              f"{pkg}/tools/AndroidTools.kt: fewer than 5 BoundedProcessOutput.runBounded* uses -- a sync subprocess site may be unbounded again")
    rpt.check("BoundedProcessOutput.runBounded(process, timeoutMs = 600_000L)" in proot,
              f"{proot_rel}: provisionPackages uses bounded run with timeoutMs = 600_000L (README claim)",
              f"{proot_rel}: provisionPackages missing BoundedProcessOutput.runBounded(process, timeoutMs = 600_000L)")
    for rel in (f"{pkg}/tools/ToolRegistry.kt", f"{pkg}/bridge/DebugExecReceiver.kt"):
        text = read_text(root, rel) or ""
        # ToolRegistry passes (process), DebugExecReceiver passes (proc) --
        # needle the call prefix; check_bounded_subprocess_io pins exact args.
        rpt.check(text.count("BoundedProcessOutput.runBoundedToString(") >= 2,
                  f"{rel}: both sync branches bounded via BoundedProcessOutput.runBoundedToString( (>=2 uses)",
                  f"{rel}: fewer than 2 BoundedProcessOutput.runBoundedToString( uses -- a sync branch may be unbounded again")
    # ProcessSupervisor log growth is bounded (task 20): the pump
    # rotates at the cap and logTail reads a bounded trailing window via
    # ProcessLogPolicy (no whole-file readText()). This is shipped, not
    # a still-open TODO.
    supervisor_rel = f"{pkg}/runtime/ProcessSupervisor.kt"
    supervisor = read_text(root, supervisor_rel) or ""
    rpt.check("logFile.bufferedWriter()" in supervisor and "BoundedLineReader(" in supervisor,
              f"{supervisor_rel}: log pump streams via BoundedLineReader to a bufferedWriter (bounded pump present)",
              f"{supervisor_rel}: log pump missing bufferedWriter/BoundedLineReader -- ProcessSupervisor log capture regressed")
    rpt.check(".forEachLine" not in supervisor and "bufferedReader(" not in supervisor,
              f"{supervisor_rel}: pump forbids .forEachLine/bufferedReader() (newline-free flood OOM guard)",
              f"{supervisor_rel}: pump still uses .forEachLine/bufferedReader() -- a newline-free process output can OOM before rotation runs")
    rpt.check("ProcessLogPolicy.MAX_LOG_LINE_BYTES" in supervisor and "ProcessLogPolicy.LINE_TRUNCATED_MARKER" in supervisor,
              f"{supervisor_rel}: pump pins MAX_LOG_LINE_BYTES cap and LINE_TRUNCATED_MARKER",
              f"{supervisor_rel}: pump missing MAX_LOG_LINE_BYTES/LINE_TRUNCATED_MARKER -- oversized log line not bounded/marked")
    rpt.check("ProcessLogPolicy.shouldRotate(" in supervisor and "ProcessLogPolicy.rotatedName(" in supervisor,
              f"{supervisor_rel}: pump uses ProcessLogPolicy.shouldRotate/rotatedName (size-cap rotation wired)",
              f"{supervisor_rel}: pump missing ProcessLogPolicy.shouldRotate/rotatedName -- log rotation not wired (unbounded growth)")
    rpt.check("ProcessLogPolicy.readTail(" in supervisor,
              f"{supervisor_rel}: logTail uses ProcessLogPolicy.readTail (bounded tail read)",
              f"{supervisor_rel}: logTail missing ProcessLogPolicy.readTail -- tail read may be unbounded")
    rpt.check("readText()" not in supervisor,
              f"{supervisor_rel}: no unbounded readText() (logTail must be bounded)",
              f"{supervisor_rel}: contains readText() -- whole-file log read can OOM")

    readme = read_text(root, "README.md") or ""
    rpt.check("ProotManager" in readme,
              "README.md: names ProotManager for the shipped proot extraction/bootstrap",
              "README.md: no longer names ProotManager -- shipped proot reality undocumented")
    rpt.check("Bounded subprocess IO" in readme and "BoundedProcessOutput" in readme
              and "destroyForcibly" in readme and "Exit code: Timeout" in readme
              and "600_000L" in readme,
              "README.md: Next Steps documents BoundedProcessOutput shipped (cap/timeout/destroyForcibly/Exit code: Timeout/600_000L provisioning)",
              "README.md: Next Steps no longer documents bounded subprocess IO as shipped (BoundedProcessOutput/destroyForcibly/Exit code: Timeout/600_000L)")
    rpt.check("ProcessLogPolicy" in readme and "readTail(" in readme and "shouldRotate(" in readme,
              "README.md: documents bounded ProcessSupervisor log growth (ProcessLogPolicy/readTail/shouldRotate)",
              "README.md: missing bounded ProcessSupervisor log-growth documentation (ProcessLogPolicy/readTail/shouldRotate)")
    rpt.check("streams every line to disk without rotation" not in readme.lower()
              and "without rotation (only `logtail`'s read is capped)" not in readme.lower(),
              "README.md: no stale 'streams every line to disk without rotation' still-open claim",
              "README.md: STALE still-open claim says ProcessSupervisor logs stream without rotation -- log growth is now bounded/rotated")
    readme_lower = readme.lower()
    for stale in (
            "Implement proot extraction/bootstrapping on first launch",
            "Add more trigger types (notification listener, call receiver)",
            "Add SMS reply after agent completes",
            "sync subprocess output is unbounded",
            "exec/pkg/disk still read stdout without a timeout"):
        rpt.check(stale.lower() not in readme_lower,
                  f"README.md: stale Next Step gone ({stale!r} -- already shipped)",
                  f"README.md: STALE Next Step re-listed as TODO: {stale!r} -- this already shipped (see ProotManager/triggers/SmsTriggerReceiver)")


def check_proot_tar_fallback(rpt, root):
    """ProotManager.extractTarGz must not depend on /system/bin/tar alone.

    The fallback is the first-launch extraction path on devices that lack
    a system tar binary. It must be pure-Java/stdlib (no new deps), keep
    the system-tar fast path, and be traversal-safe (zip-slip guard).
    """
    rel = "app/src/main/java/com/sutliff/pocket/runtime/ProotManager.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (proot tar fallback guard)")
        return

    rpt.check("/system/bin/tar" in text and "extractTarGzJava(tarFile, destDir)" in text,
              f"{rel}: extractTarGz keeps system-tar fast path and a pure-Java fallback (extractTarGzJava)",
              f"{rel}: missing system-tar fast path or extractTarGzJava fallback call")
    rpt.check("tar not available on this device" not in text.lower()
              and "tar not available" not in text,
              f"{rel}: no 'tar not available' throw (fallback must handle missing system tar)",
              f"{rel}: still throws when tar is unavailable -- first-launch extraction would fail on devices without /system/bin/tar")
    rpt.check("GZIPInputStream" in text and "readFully" in text and "tarOctal" in text,
              f"{rel}: pure-Java GZIP+ustar parsing present",
              f"{rel}: GZIP+ustar parsing helpers missing -- fallback may not be a real tar extractor")
    rpt.check("tar entry escapes destination" in text and "canonicalFile" in text
              and "startsWith(destPrefix)" in text,
              f"{rel}: tar extraction has traversal/zip-slip guard for entry paths",
              f"{rel}: missing traversal/zip-slip guard (entry path must not escape destDir)")
    rpt.check("createSymbolicLink" in text,
              f"{rel}: tar fallback handles symlinks (Alpine rootfs relies on them, e.g. /bin/sh -> busybox)",
              f"{rel}: tar fallback does not handle symlinks -- Alpine rootfs extraction would be broken")
    rpt.check("setExecutable" in text and "applyMode" in text,
              f"{rel}: tar fallback preserves executable bit/mode",
              f"{rel}: tar fallback does not preserve executable bit -- extracted proot/busybox would not run")

    # Bounded expansion (task 78): the compressed download cap (256 MiB)
    # does not bound gzip expansion (~1000:1 for zero-filled tars), entry
    # count, or the GNU longname ByteArray(size) allocation from the
    # 12-octal-digit header. The pure-Java fallback must check a pure-JVM
    # policy per entry BEFORE any write/alloc; the system-tar fast path
    # is a documented residual with no equivalent cap.
    pol_rel = "app/src/main/java/com/sutliff/pocket/runtime/TarExtractionPolicy.kt"
    pol = read_text(root, pol_rel)
    if pol is None:
        rpt.fail(f"{pol_rel} MISSING (tar expansion cap guard)")
    else:
        rpt.check("import android" not in pol and "package com.sutliff.pocket.runtime" in pol,
                  f"{pol_rel}: pure-JVM tar expansion policy (no Android deps)",
                  f"{pol_rel}: must stay pure JVM -- Android import breaks plain-JVM unit tests")
        rpt.check("const val MAX_TAR_ENTRIES: Int = 100_000\n" in pol
                  and "const val MAX_TAR_TOTAL_BYTES: Long = 2L * 1024L * 1024L * 1024L\n" in pol
                  and "const val MAX_TAR_LONGNAME_BYTES: Long = 1024L * 1024L\n" in pol,
                  f"{pol_rel}: tar caps pinned (100k entries / 2 GiB total / 1 MiB longname)",
                  f"{pol_rel}: tar cap VALUES changed -- expansion bounds must not silently drift")
        rpt.check("fun exceedsEntryLimit" in pol and "entryCount > limit" in pol
                  and "fun exceedsTotalBytes" in pol and "entrySize > limit - base" in pol
                  and "fun exceedsLongNamePayload" in pol and "size < 0L || size > limit" in pol,
                  f"{pol_rel}: entry/total/longname exceedance decisions present (overflow-safe total check)",
                  f"{pol_rel}: missing structural exceedance predicates -- tar caps would not actually reject")
    # Segment-scoped to extractTarGzJava: ordering proves caps are checked
    # before writes and before the longname payload allocation.
    seg_start = text.find("private fun extractTarGzJava")
    seg_end = text.find("private fun normalizeTarName", seg_start)
    seg = text[seg_start:seg_end] if seg_start >= 0 and seg_end > seg_start else ""
    i_entry = seg.find("TarExtractionPolicy.exceedsEntryLimit(entryCount)")
    i_total = seg.find("TarExtractionPolicy.exceedsTotalBytes(totalDecompressedBytes, size)")
    i_accum = seg.find("totalDecompressedBytes += size")
    i_long = seg.find("TarExtractionPolicy.exceedsLongNamePayload(size)")
    i_alloc = seg.find("ByteArray(size.toInt())")
    rpt.check(seg and "entryCount++" in seg
              and 0 <= i_entry < i_total < i_accum < i_long < i_alloc,
              f"{rel}: extractTarGzJava checks entry/total caps per entry and longname payload before alloc",
              f"{rel}: tar expansion checks missing/reordered -- caps must run before writes and before ByteArray(size.toInt())")
    rpt.check("tar entry count exceeds limit" in seg and "tar decompressed size exceeds limit" in seg
              and "GNU longname/longlink payload too large" in seg,
              f"{rel}: tar cap violations throw IOException (ensureReady catch fails setup cleanly)",
              f"{rel}: missing tar cap IOException messages -- over-cap archives must abort extraction")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check("'app/src/main/java/com/sutliff/pocket/runtime/TarExtractionPolicy.kt'" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches TarExtractionPolicy.kt (tar expansion cap guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch TarExtractionPolicy.kt -- tar cap guard would not run on changes there")
    test_rel = "app/src/test/java/com/sutliff/pocket/runtime/TarExtractionPolicyTest.kt"
    test_text = read_text(root, test_rel)
    if test_text is None:
        rpt.fail(f"{test_rel} MISSING (tar expansion cap tests)")
    else:
        rpt.check("import android" not in test_text and "class TarExtractionPolicyTest" in test_text
                  and "capPins" in test_text and "entryLimitTrueOverDefaultCap" in test_text
                  and "totalBytesDoesNotOverflow" in test_text
                  and "longNamePayloadTrueOverDefaultCap" in test_text
                  and "MAX_TAR_TOTAL_BYTES" in test_text and "MAX_TAR_LONGNAME_BYTES" in test_text,
                  f"{test_rel}: JUnit4 tar cap tests present (pins/over-cap/overflow/longname, Android-free)",
                  f"{test_rel}: tar cap test needles missing -- expansion cap decisions must stay JVM-tested")

    readme = read_text(root, "README.md") or ""
    readme_lower = readme.lower()
    rpt.check("pure-java" in readme_lower and "fallback" in readme_lower and "extracttargz" in readme_lower,
              "README.md: documents the tar.gz pure-Java fallback",
              "README.md: does not document the extractTarGz pure-Java fallback")
    rpt.check("requires `/system/bin/tar` and throws when tar is absent" not in readme_lower,
              "README.md: stale 'requires /system/bin/tar and throws when tar is absent' claim gone",
              "README.md: STALE claim that extractTarGz requires system tar and throws when absent -- fallback now exists")
    rpt.check("TarExtractionPolicy.kt" in readme and "MAX_TAR_ENTRIES" in readme
              and "MAX_TAR_TOTAL_BYTES" in readme and "MAX_TAR_LONGNAME_BYTES" in readme
              and "system-tar fast path has no such cap" in readme_lower,
              "README.md: documents bounded tar expansion + system-tar fast-path residual (task 78)",
              "README.md: missing TarExtractionPolicy caps / fast-path residual note -- tar expansion bound must stay documented")


def check_sandbox_path_confinement(rpt, root):
    """Host fs_* tools must stay confined to canonical app-owned roots.

    ``SandboxPath.resolveSandboxPath`` used to pass arbitrary absolute
    paths straight through (``return File(trimmed)``), so the agent's
    host fs_read/fs_list/fs_write/fs_exists could read/write anywhere
    the app process could reach. Audit findings baked in here:

      * both fs_* implementations are in scope -- the live ones in
        AndroidTools.kt (via AndroidToolRegistry/ToolContext) AND the
        FsReadTool/FsListTool/FsWriteTool copies in ToolRegistry.kt
        (via DefaultToolRegistry, resolved through AgentApp.instance);
      * mapped aliases (/tmp, /workspace, /disks) must not escape their
        backing dir via `..` or a symlink (zip-slip style);
      * unmapped paths must canonicalise under filesDir/cacheDir/
        app-specific external roots -- a sibling-prefix path such as
        `<filesDir>-evil` must not match (separator-aware prefix).
    """
    pkg = "app/src/main/java/com/sutliff/pocket/tools"
    sandbox_rel = f"{pkg}/SandboxPath.kt"
    sandbox = read_text(root, sandbox_rel)
    if sandbox is None:
        rpt.fail(f"{sandbox_rel} MISSING (fs_* sandbox-confinement guard)")
        return
    rpt.check(all(n in sandbox for n in (
                'File(context.cacheDir, "tmp")',
                'File(context.filesDir, "workspace")',
                'File(context.filesDir, "disks")')),
              f"{sandbox_rel}: /tmp, /workspace and /disks map to their app-owned backing dirs",
              f"{sandbox_rel}: mapped aliases must resolve to cacheDir/tmp, filesDir/workspace and filesDir/disks")
    rpt.check("context.filesDir" in sandbox and "context.cacheDir" in sandbox
              and "getExternalFilesDir(null)" in sandbox,
              f"{sandbox_rel}: allowed roots derive from filesDir/cacheDir/app-specific external files",
              f"{sandbox_rel}: allowed roots must derive from context.filesDir/cacheDir/getExternalFilesDir(null)")
    # The containment predicate itself lives in PathContainment.kt (pure
    # JVM, no Android imports) so host unit tests can pin it; SandboxPath
    # only consumes it here.
    containment_rel = f"{pkg}/PathContainment.kt"
    containment = read_text(root, containment_rel) or ""
    rpt.check("canonicalFile" in sandbox and "isAtOrUnder" in sandbox
              and "internal fun File.isAtOrUnder" in containment
              and "root.canonicalPath" in containment
              and "File.separator" in containment and "startsWith(prefix)" in containment
              and "path == rootPath" in containment,
              f"{sandbox_rel} + {containment_rel}: containment is a canonical-path, separator-aware prefix check (no sibling-prefix or symlink/`..` escape)",
              f"{sandbox_rel}: missing canonical containment check, or {containment_rel} lost the separator-aware isAtOrUnder predicate")
    # Structural needles, not just the error phrases: the KDoc also
    # mentions both phrases, so a phrase-only check would still pass
    # with a require() deleted (caught by mutation testing).
    rpt.check("require(target.isAtOrUnder(canonicalBase))" in sandbox
              and "require(roots.any { candidate.isAtOrUnder(it) })" in sandbox
              and "path escapes sandbox" in sandbox and "path outside sandbox" in sandbox,
              f"{sandbox_rel}: mapped escapes and out-of-root paths are rejected with clear errors (both require() guards present)",
              f"{sandbox_rel}: missing mapped-escape or out-of-root require() rejection -- escapes must fail closed with a clear error")
    rpt.check("return File(trimmed)" not in sandbox and "return java.io.File(trimmed)" not in sandbox,
              f"{sandbox_rel}: no arbitrary-path passthrough (unmapped paths are root-checked)",
              f"{sandbox_rel}: still passes arbitrary paths through unchanged -- fs_* could reach outside the app roots")

    android_rel = f"{pkg}/AndroidTools.kt"
    android_tools = read_text(root, android_rel) or ""
    rpt.check(android_tools.count("resolveSandboxPath(path, ctx)") >= 4,
              f"{android_rel}: fs_read/fs_list/fs_write/fs_exists all resolve via resolveSandboxPath(path, ctx)",
              f"{android_rel}: expected >=4 resolveSandboxPath(path, ctx) calls (fs_read/fs_list/fs_write/fs_exists) -- a host fs_* tool is bypassing the sandbox")

    registry_rel = f"{pkg}/ToolRegistry.kt"
    registry = read_text(root, registry_rel) or ""
    rpt.check("java.io.File(path)" not in registry and registry.count("resolveSandboxPath(path") >= 3,
              f"{registry_rel}: FsReadTool/FsListTool/FsWriteTool all resolve via resolveSandboxPath (no raw File(path))",
              f"{registry_rel}: a host fs_* tool still uses raw java.io.File(path) or skips resolveSandboxPath -- sandbox bypass")

    readme = read_text(root, "README.md") or ""
    rpt.check("confined to the app sandbox" in readme.lower(),
              "README.md: documents that host fs_* tools are confined to the app sandbox",
              "README.md: no longer documents fs_* sandbox confinement -- docs drift about where the agent can read/write")


def check_disk_path_confinement(rpt, root):
    """Disk-tool import/delete names must stay inside canonical /disks.

    ``resolveDiskFile`` in AndroidTools.kt used to build
    ``File(disksDir, name)`` unsanitized, so import/delete names like
    ``../proot_env`` escaped ``filesDir/disks`` host-side -- and the
    delete path then called ``deleteRecursively()`` on whatever it
    resolved to. The resolver must canonicalise every candidate
    (exact, ``<name>.tar.gz``, suffix-stripped plain) and require it
    ``isAtOrUnder`` the canonical disks base (separator-aware, so a
    sibling ``disks-evil`` dir does not match), and must reject the
    base itself (``.``/``a/..``) so delete can never wipe all disks.
    Segment-scoped structural needles (the function's own KDoc
    mentions the old raw join, so a whole-file needle would be
    meaningless); legit flat names + ``.tar.gz`` suffix resolution
    must be preserved.
    """
    pkg = "app/src/main/java/com/sutliff/pocket/tools"
    containment_rel = f"{pkg}/PathContainment.kt"
    containment = read_text(root, containment_rel) or ""
    rpt.check("internal fun File.isAtOrUnder" in containment,
              f"{containment_rel}: isAtOrUnder is internal (shared with the disk resolver; separator-aware canonical containment)",
              f"{containment_rel}: isAtOrUnder must be `internal fun File.isAtOrUnder` so AndroidTools' resolveDiskFile can reuse the canonical containment check")

    android_rel = f"{pkg}/AndroidTools.kt"
    text = read_text(root, android_rel) or ""
    start = text.find("private fun resolveDiskFile")
    seg = text[start:start + 2000] if start >= 0 else ""
    rpt.check("require(candidate.isAtOrUnder(canonicalBase)" in seg
              and "disk name escapes /disks root" in seg,
              f"{android_rel}: resolveDiskFile rejects candidates escaping the canonical /disks root (require + isAtOrUnder)",
              f"{android_rel}: resolveDiskFile lacks the canonical isAtOrUnder require -- disk import/delete names like ../proot_env would escape filesDir/disks")
    rpt.check("candidate.path != canonicalBase.path" in seg,
              f"{android_rel}: resolveDiskFile rejects the disks dir itself (delete must not recursively wipe every disk)",
              f"{android_rel}: resolveDiskFile does not reject the disks base itself -- a name like `.` or `a/..` would resolve to the whole /disks dir for deleteRecursively")
    rpt.check("disksDir.canonicalFile" in seg
              and "java.io.File(canonicalBase, candidateName).canonicalFile" in seg,
              f"{android_rel}: resolveDiskFile canonicalises base and every candidate (resolves ../symlink escapes)",
              f"{android_rel}: resolveDiskFile does not canonicalise candidates against the canonical base -- ../ and symlink escapes would slip through")
    rpt.check('"$trimmed.tar.gz"' in seg
              and 'trimmed.removeSuffix(".tar.gz").removeSuffix(".tgz")' in seg,
              f"{android_rel}: resolveDiskFile preserves legit flat-name + .tar.gz/.tgz suffix resolution",
              f"{android_rel}: resolveDiskFile lost the .tar.gz suffix / stripped-name resolution -- legit disk names (mydisk, mydisk.tar.gz) would stop resolving")
    rpt.check("java.io.File(disksDir, name)" not in seg
              and 'java.io.File(disksDir, "$name.tar.gz")' not in seg,
              f"{android_rel}: resolveDiskFile has no raw unsanitized File(disksDir, name) join left",
              f"{android_rel}: resolveDiskFile still joins the raw name onto disksDir -- import/delete escape filesDir/disks")
    rpt.check(text.count("resolveDiskFile(disksHost, name)") >= 2,
              f"{android_rel}: both disk import and delete resolve via resolveDiskFile(disksHost, name)",
              f"{android_rel}: expected >=2 resolveDiskFile(disksHost, name) callers (import + delete) -- a disk action is bypassing the confined resolver")

    readme = read_text(root, "README.md") or ""
    rpt.check("resolveDiskFile" in readme,
              "README.md: documents disk-tool confinement (resolveDiskFile)",
              "README.md: no longer documents disk-tool name confinement -- docs drift about where disk import/delete names may point")


def check_readme_bridge_protocol(rpt, root):
    """README must not advertise the phantom localhost:8765 JSON bridge.

    There is no ServerSocket/8765/agent_run bridge in the app (git history
    shows the 8765 claim was README-only since a10156c). The real control
    surfaces are the in-process AgentBridgeService, DUMP-gated ADB debug
    receivers (DebugExec/DebugTool, same tool layer as the agent), and
    in-app Settings/DataStore + event triggers. Guard both directions so
    the phantom protocol can't creep back and the real surfaces stay named.
    """
    readme = read_text(root, "README.md") or ""
    readme_lower = readme.lower()

    # Positive: real control surfaces documented.
    for needle, label in (
            ("DebugExecReceiver", "DebugExecReceiver (DUMP-gated ADB exec hook)"),
            ("DebugToolReceiver", "DebugToolReceiver (DUMP-gated ADB tool hook)"),
            ("com.sutliff.pocket.DEBUG_EXEC", "DEBUG_EXEC broadcast action"),
            ("com.sutliff.pocket.DEBUG_TOOL", "DEBUG_TOOL broadcast action"),
            ("android.permission.DUMP", "DUMP permission gate for debug receivers"),
            ("AgentBridgeService", "AgentBridgeService (in-process bridge service)"),
            ("DataStoreHelper", "DataStoreHelper (in-app settings/config surface)")):
        rpt.check(needle in readme,
                  f"README.md: documents real control surface ({label})",
                  f"README.md: missing real control surface {label} -- README must describe actual debug/control surfaces, not a phantom socket")

    rpt.check("no network socket" in readme_lower or "no localhost socket" in readme_lower,
              "README.md: states the bridge is in-process / no network socket (not a localhost JSON server)",
              "README.md: does not make clear there is no localhost/socket bridge -- phantom bridge protocol can be misread as real")

    # Negative: phantom bridge protocol must not return.
    for stale, label in (
            ("8765", "localhost:8765 socket port"),
            ("agent_run", "phantom agent_run JSON command"),
            ("socket server on `localhost", "phantom socket-server bridge claim")):
        rpt.check(stale.lower() not in readme_lower,
                  f"README.md: stale phantom-bridge phrasing gone ({label})",
                  f"README.md: STALE phantom bridge phrasing present ({label}: {stale!r}) -- no ServerSocket/8765/agent_run exists in app code; document DebugExec/DebugTool + Settings/triggers instead")


def check_tool_dispatch_crashproof(rpt, root):
    """Tool dispatch and fs_read must survive malformed model-supplied args.

    Both agent loops (``AgentSessionManager.run`` and
    ``HeadlessAgentRuntime.run``) used to parse tool-call JSON and call
    ``tool.execute`` unguarded, so invalid JSON, a non-object payload,
    a nested (non-primitive) argument value, or any exception thrown by
    a tool crashed the whole session instead of returning an ``Error:``
    tool result. ``DebugToolReceiver`` already wrapped dispatch the
    same way; these checks pin the guarded shape in both runtimes
    (try around parse+execute, ``Error: tool ... failed:`` result,
    tool message / ToolCallResult still emitted, cancellation not
    swallowed). Segment-scoped structural needles (not phrases that
    also live in comments) so deleting the wrapper fails the guard.

    Both ``fs_read`` implementations (the live copy in AndroidTools.kt
    and FsReadTool in ToolRegistry.kt) used to parse offset/limit with
    ``toInt()`` *outside* try (non-numeric values threw out of the
    tool) and pass ``read == -1`` (EOF) as a length to ``String``.
    Pin the safe parse (``toIntOrNull`` + ``coerceIn`` inside try) and
    the EOF empty return.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"

    def segment(text, marker, length):
        start = text.find(marker) if text else -1
        return text[start:start + length] if start >= 0 else ""

    err_needle = "\"Error: tool '${toolCall.function.name}' failed:"
    runtimes = (
        (f"{pkg}/agent/AgentSessionManager.kt",
         "for (toolCall in toolCalls.values)", 2800,
         ('role = "tool"', "content = result",
          "AgentEvent.ToolCallResult(toolCall.id, result)")),
        (f"{pkg}/runtime/HeadlessAgentRuntime.kt",
         "for (toolCall in mergedToolCalls)", 2400,
         ('role = "tool"', "content = result")),
    )
    for rel, marker, seglen, emit_needles in runtimes:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (tool-dispatch crashproof guard)")
            continue
        seg = segment(text, marker, seglen)
        i_try = seg.find("val result = try")
        i_parse = seg.find("json.parseToJsonElement(toolCall.function.arguments)")
        i_exec = seg.find("tool.execute(")
        i_err = seg.find(err_needle)
        rpt.check(0 <= i_try < i_parse < i_exec < i_err,
                  f"{rel}: tool dispatch wraps JSON-arg parsing + tool.execute in try/catch returning an Error: tool result",
                  f"{rel}: tool dispatch is unguarded (parse/execute outside try, or no Error: result) -- malformed tool args would crash the session")
        i_cancel = seg.find("kotlinx.coroutines.CancellationException")
        i_throw = seg.find("throw e", i_cancel) if i_cancel >= 0 else -1
        rpt.check(i_cancel >= 0 and i_throw > i_cancel,
                  f"{rel}: dispatch rethrows CancellationException (coroutine cancellation is not swallowed as a tool error)",
                  f"{rel}: dispatch does not rethrow CancellationException -- cancelling the session would be swallowed as a tool result")
        emit_ok = (i_err >= 0 and all(n in seg for n in emit_needles)
                   and seg.find(emit_needles[-1]) > i_err)
        rpt.check(emit_ok,
                  f"{rel}: dispatch failures still emit the tool message/result ({emit_needles[-1]}) after the catch",
                  f"{rel}: tool message/result emission after the dispatch catch is missing -- the model would never see the Error: result")
        rpt.check("v.jsonPrimitive.content" not in text,
                  f"{rel}: tool-arg values use safe primitive-or-stringified conversion (no fragile jsonPrimitive cast)",
                  f"{rel}: still casts arg values via v.jsonPrimitive.content -- nested/non-primitive arg values would throw")

    for rel in (f"{pkg}/tools/AndroidTools.kt", f"{pkg}/tools/ToolRegistry.kt"):
        text = read_text(root, rel) or ""
        if not text:
            rpt.fail(f"{rel} MISSING (fs_read crashproof guard)")
            continue
        seg = segment(text, 'override val name = "fs_read"', 2800)
        i_try = seg.find("return try")
        i_off = seg.find('args["offset"]?.toIntOrNull()')
        rpt.check(0 <= i_try < i_off
                  and "coerceAtLeast(0)" in seg
                  and "coerceIn(0, 1048576)" in seg
                  and "?.toInt()" not in seg,
                  f"{rel}: fs_read parses offset/limit with toIntOrNull/coerceIn inside try (no throwing toInt())",
                  f"{rel}: fs_read still parses offset/limit with throwing toInt() (or outside try) -- non-numeric model args would crash the tool")
        rpt.check('if (read <= 0) "" else String(buffer, 0, read)' in seg,
                  f"{rel}: fs_read returns empty at EOF (read <= 0) instead of passing -1 as a String length",
                  f"{rel}: fs_read lacks the EOF read<=0 guard -- String(buffer, 0, read) with read==-1 would throw")


def check_readme_inventory(rpt, root):
    """README inventory must match the manifest and the code, dynamically.

    The Permissions table used to document only 8 of 17 declared
    ``uses-permission``\ s (and the architecture tree / tool list had
    drifted to a fraction of the real components). This guard derives
    the truth from the tree instead of a hand-kept list, so drift
    fails in either direction:

    * every ``<uses-permission>`` parsed out of AndroidManifest.xml
      must be named in README.md (documented, with its consumer);
    * ``RECEIVE_MMS`` / ``WAKE_LOCK`` must stay undeclared -- an audit
      found no consumer for either (no MMS/WAP_PUSH receiver, no
      PowerManager wake lock; checked the current tree and the
      initial commit a10156c), so they were removed, not documented
      as if used. (The check reads the parsed uses-permission list,
      not raw text, so the README removal note may name them.)
    * permission-bearing features must still have their consuming
      code (structural needles: ConnectivityManager, dataSync
      foreground type, EXTRA_INCOMING_NUMBER, VibratorManager,
      WIFI_SERVICE, the location runtime request, ContactsContract);
    * every tool registered with a literal ``override val name`` in
      AndroidTools.kt / WebTools.kt / ToolRegistry.kt must appear
      backticked in README.md, and the RemoteAgentTool
      (``remote_<agent>``) shape must be documented;
    * every ``*.kt`` file under the pocket package must be named in
      README.md (architecture tree) -- a new component without docs
      fails here;
    * the stale "minimal status screen/activity" claim (MainActivity
      hosts the full Compose Chat/Settings UI) must not return.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    manifest_rel = "app/src/main/AndroidManifest.xml"
    readme = read_text(root, "README.md") or ""
    readme_lower = readme.lower()
    manifest = read_text(root, manifest_rel) or ""
    if not manifest:
        rpt.fail(f"{manifest_rel} MISSING (README inventory guard)")
        return
    perms = re.findall(r'<uses-permission[^>]*android:name="android\.permission\.([A-Z_]+)"', manifest)
    rpt.check(bool(perms),
              f"{manifest_rel}: uses-permission inventory parsed for README cross-check ({len(perms)} declared)",
              f"{manifest_rel}: no uses-permission entries parsed -- inventory guard would be vacuous")
    for perm in perms:
        rpt.check(perm in readme,
                  f"README.md: documents manifest permission {perm}",
                  f"README.md: manifest declares {perm} but the Permissions table does not document it -- add a row tied to its code consumer")
    for dead in ("RECEIVE_MMS", "WAKE_LOCK"):
        rpt.check(dead not in perms,
                  f"{manifest_rel}: dead permission {dead} stays removed (no consumer exists)",
                  f"{manifest_rel}: {dead} redeclared -- audit found no MMS receiver / wake-lock consumer (see README Permissions note); remove it or land the consuming code + docs together")
    consumer_checks = (
        ("ACCESS_NETWORK_STATE", f"{pkg}/network/NetworkMonitor.kt", "ConnectivityManager",
         "NetworkMonitor connectivity checks"),
        ("FOREGROUND_SERVICE_DATA_SYNC", manifest_rel,
         'android:foregroundServiceType="dataSync"',
         "AgentBridgeService dataSync foreground-service type"),
        ("READ_PHONE_STATE", f"{pkg}/triggers/CallReceiver.kt", "EXTRA_INCOMING_NUMBER",
         "CallReceiver incoming-number extra"),
        ("VIBRATE", f"{pkg}/tools/AndroidTools.kt", "VibratorManager",
         "vibrate tool VibratorManager"),
        ("ACCESS_WIFI_STATE", f"{pkg}/tools/AndroidTools.kt", "WIFI_SERVICE",
         "wifi tool WifiManager"),
        ("ACCESS_FINE_LOCATION", f"{pkg}/ui/screens/PermissionsSettingsScreen.kt",
         "Manifest.permission.ACCESS_FINE_LOCATION", "location opt-in runtime request"),
        ("READ_CONTACTS", f"{pkg}/tools/AndroidTools.kt", "ContactsContract",
         "contacts tool ContactsContract lookup"),
    )
    consumer_texts = {}
    for perm, rel, needle, label in consumer_checks:
        if rel not in consumer_texts:
            consumer_texts[rel] = read_text(root, rel) or ""
        rpt.check(perm in perms and needle in consumer_texts[rel],
                  f"{manifest_rel}: {perm} has a live code consumer ({label}: {needle!r} in {rel})",
                  f"{rel}: {perm} consumer needle {needle!r} missing ({label}) -- README/manifest would claim a permission nothing consumes")
    tool_names = set()
    tool_texts = {}
    for rel in (f"{pkg}/tools/AndroidTools.kt", f"{pkg}/tools/WebTools.kt",
                f"{pkg}/tools/ToolRegistry.kt"):
        text = read_text(root, rel) or ""
        tool_texts[rel] = text
        tool_names.update(re.findall(r'override val name =\s*"([a-z_]+)"', text))
    for name in sorted(tool_names):
        rpt.check(f"`{name}`" in readme,
                  f"README.md: documents registered tool `{name}`",
                  f"README.md: registered tool `{name}` (AndroidTools/WebTools/ToolRegistry) is not documented -- tool list drift")
    rpt.check("RemoteAgentTool" in readme
              and "sanitizeRemoteName" in tool_texts.get(f"{pkg}/tools/ToolRegistry.kt", ""),
              "README.md + ToolRegistry.kt: remote-agent tools documented (RemoteAgentTool, sanitizeRemoteName -> remote_<agent>)",
              "README.md/ToolRegistry.kt: RemoteAgentTool remote_<agent> tools are not documented as such")
    src_root = root / pkg
    kt_files = sorted(src_root.rglob("*.kt")) if src_root.is_dir() else []
    rpt.check(bool(kt_files),
              f"{pkg}: Kotlin sources found for README architecture cross-check ({len(kt_files)} files)",
              f"{pkg}: no Kotlin sources found -- file-inventory guard would be vacuous")
    for kt in kt_files:
        rpt.check(kt.name in readme,
                  f"README.md: architecture tree documents {kt.name}",
                  f"README.md: {kt.relative_to(root)} is not named in the README architecture tree -- new components must be documented")
    for stale in ("minimal status screen", "minimal status activity"):
        rpt.check(stale not in readme_lower,
                  f"README.md: stale '{stale}' claim gone (MainActivity hosts the full Compose UI)",
                  f"README.md: STALE '{stale}' claim present -- MainActivity now hosts AppNavigation (ChatScreen + Settings screens), there is no minimal status screen")



def check_bounded_subprocess_io(rpt, root):
    """Sync proot/host subprocess tools must be bounded (no OOM/hang).

    exec/pkg/disk export|import in AndroidTools.kt used to do
    process.inputStream.bufferedReader().readText() + process.waitFor()
    with no timeout and no size cap — an unbounded-output or hanging
    command OOMs the app or hangs the agent session forever. The fix is
    a single helper (BoundedProcessOutput.runBounded/runBoundedToString)
    that drains on a daemon thread, caps stored output, enforces a
    wall-clock waitFor(timeout), destroyForcibly() kills on timeout, and
    formats timed-out runs as "Exit code: Timeout" with a truncation
    marker. The cap/format decision is pure (cap/format) for plain-JVM
    unit tests. Structural needles: no readText()/bare waitFor() in
    AndroidTools sync paths, and the helper owns the timeout+kill+cap.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    helper_rel = f"{pkg}/tools/BoundedProcessOutput.kt"
    tools_rel = f"{pkg}/tools/AndroidTools.kt"
    helper = read_text(root, helper_rel)
    tools = read_text(root, tools_rel)
    if helper is None:
        rpt.fail(f"{helper_rel} MISSING (bounded subprocess IO guard)")
    else:
        rpt.check("object BoundedProcessOutput" in helper,
                  f"{helper_rel}: declares BoundedProcessOutput helper",
                  f"{helper_rel}: missing BoundedProcessOutput object")
        rpt.check("fun cap(" in helper and "TRUNCATED_MARKER" in helper,
                  f"{helper_rel}: exposes pure cap() decision with a truncation marker",
                  f"{helper_rel}: missing pure cap() / TRUNCATED_MARKER (cap decision must be testable)")
        rpt.check('fun format(' in helper and 'if (timedOut) "Timeout"' in helper and '"Exit code: $code' in helper,
                  f"{helper_rel}: exposes pure format() that renders Exit code: Timeout for timed-out runs",
                  f"{helper_rel}: missing pure format() / Timeout rendering")
        rpt.check("fun runBounded(" in helper and "fun runBoundedToString(" in helper,
                  f"{helper_rel}: exposes runBounded/runBoundedToString for sync tool paths",
                  f"{helper_rel}: missing runBounded/runBoundedToString entry points")
        rpt.check("waitFor(timeoutMs, TimeUnit.MILLISECONDS)" in helper,
                  f"{helper_rel}: enforces wall-clock timeout via waitFor(timeoutMs, ...)",
                  f"{helper_rel}: missing timeout waitFor(timeoutMs, ...) -- a hanging command would hang the agent")
        rpt.check("destroyForcibly()" in helper,
                  f"{helper_rel}: kills timed-out process with destroyForcibly()",
                  f"{helper_rel}: missing destroyForcibly() -- timed-out process would leak")
        rpt.check("DEFAULT_MAX_CHARS" in helper and "DEFAULT_TIMEOUT_MS" in helper,
                  f"{helper_rel}: defines DEFAULT_MAX_CHARS/DEFAULT_TIMEOUT_MS bounds",
                  f"{helper_rel}: missing default bound constants")
        # structural: bounded drain loop (NOT readText(), which would hang on
        # an unclosed stream / ignore the cap). Needle the actual read loop.
        rpt.check("val buf = CharArray(" in helper and "reader.read(buf)" in helper and "sb.append(buf, 0, minOf(n, remaining))" in helper,
                  f"{helper_rel}: drains stream via bounded reader loop (CharArray/read/append capped), not readText()",
                  f"{helper_rel}: missing bounded reader loop -- output collection is not capped/drained safely")
        # structural: drain keeps reading after cap (pipe-deadlock guard)
        rpt.check("n > remaining" in helper and "truncated.set(true)" in helper,
                  f"{helper_rel}: caps stored output but keeps draining to avoid pipe-full deadlock",
                  f"{helper_rel}: missing drain-after-cap logic -- capped process may block on a full pipe")

    if tools is None:
        rpt.fail(f"{tools_rel} MISSING (bounded subprocess IO guard)")
    else:
        rpt.check("readText()" not in tools,
                  f"{tools_rel}: no unbounded readText() in sync subprocess paths",
                  f"{tools_rel}: still contains readText() -- unbounded stdout read can OOM/hang the agent")
        rpt.check(".waitFor()" not in tools,
                  f"{tools_rel}: no bare waitFor() without timeout in sync subprocess paths",
                  f"{tools_rel}: still contains bare waitFor() with no timeout -- a hanging command would hang the agent")
        rpt.check("BoundedProcessOutput.runBounded(process)" in tools,
                  f"{tools_rel}: exec path collects bounded result via BoundedProcessOutput.runBounded(process)",
                  f"{tools_rel}: exec path missing BoundedProcessOutput.runBounded(process)")
        rpt.check(tools.count("BoundedProcessOutput.runBoundedToString(process)") >= 3,
                  f"{tools_rel}: pkg + disk export/import use BoundedProcessOutput.runBoundedToString(process)",
                  f"{tools_rel}: pkg/disk sync paths missing BoundedProcessOutput.runBoundedToString(process) (need >=3)")
        rpt.check("BoundedProcessOutput.format(result.exitCode, result.output, result.timedOut)" in tools,
                  f"{tools_rel}: exec formats bounded result (preserving Exit code: Timeout semantics)",
                  f"{tools_rel}: exec missing BoundedProcessOutput.format(...) on bounded result")

    # remaining sync subprocess sites outside AndroidTools: ProotManager
    # tar fast-path + package provisioning, ToolRegistry ExecTool
    # (proot + host fallback), DebugExecReceiver (host + proot). Same
    # structural needles: no raw stream read / bare wait in file, both
    # call sites route through BoundedProcessOutput. File-wide needles
    # are safe here: these files have no legitimate File-read of that
    # form (only writeText-style calls). ProcessSupervisor is NOT in
    # scope: its bare waitFor() is a long-lived-process reaper thread.
    extra_sites = (
        (f"{pkg}/runtime/ProotManager.kt", "BoundedProcessOutput.runBounded(", 2, True),
        (f"{pkg}/tools/ToolRegistry.kt", "BoundedProcessOutput.runBoundedToString(process)", 2, False),
        (f"{pkg}/bridge/DebugExecReceiver.kt", "BoundedProcessOutput.runBoundedToString(proc)", 2, True),
    )
    for rel, needle, minimum, needs_import in extra_sites:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (bounded subprocess IO guard)")
            continue
        rpt.check("readText()" not in text,
                  f"{rel}: no unbounded readText() in sync subprocess paths",
                  f"{rel}: still contains readText() -- unbounded stdout read can OOM/hang the caller")
        rpt.check(".waitFor()" not in text,
                  f"{rel}: no bare waitFor() without timeout in sync subprocess paths",
                  f"{rel}: still contains bare waitFor() with no timeout -- a hanging command would hang the caller")
        rpt.check(text.count(needle) >= minimum,
                  f"{rel}: sync subprocess sites collect via {needle} (>= {minimum})",
                  f"{rel}: missing {needle} x{minimum} -- a sync subprocess path bypasses the bounded helper")
        if needs_import:
            rpt.check("import com.sutliff.pocket.tools.BoundedProcessOutput" in text,
                      f"{rel}: imports BoundedProcessOutput helper",
                      f"{rel}: missing BoundedProcessOutput import (different package)")

    # workflow watch
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check("app/src/main/java/com/sutliff/pocket/tools/BoundedProcessOutput.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches BoundedProcessOutput.kt (bounded subprocess IO guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch BoundedProcessOutput.kt -- the bounded subprocess IO guard would only run inside full builds")
    for watched in (f"{pkg}/runtime/ProotManager.kt", f"{pkg}/tools/ToolRegistry.kt", f"{pkg}/bridge/DebugExecReceiver.kt"):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded subprocess IO guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded subprocess IO guard would not run on changes there")

    # unit test coverage for the pure cap/format decision
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/BoundedProcessOutputTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (bounded subprocess IO cap/format unit tests)")
    else:
        for needle, label in (
                ("class BoundedProcessOutputTest", "BoundedProcessOutputTest class"),
                ("BoundedProcessOutput.cap(", "cap() pure-decision coverage"),
                ("BoundedProcessOutput.format(", "format() pure-decision coverage"),
                ('"Exit code: Timeout', "Exit code: Timeout formatting expectation"),
                ("TRUNCATED_MARKER", "truncation-marker coverage"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- cap/format unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- cap/format tests must stay Android-free pure logic")


def check_bounded_web_body_read(rpt, root):
    """Web fetch/search must cap HTTP response body reads (no OOM on large pages).

    web_fetch/web_search used to do `response.body?.string()` which reads the
    ENTIRE response body into memory before any truncation. A large or hostile
    page can OOM the agent. The fix: read at most DEFAULT_MAX_BODY_BYTES via
    BoundedProcessOutput.readBounded(InputStream) (pure JVM, testable with
    ByteArrayInputStream) and use the capped string. (Goal 8 / task 23.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    web_rel = f"{pkg}/tools/WebTools.kt"
    helper_rel = f"{pkg}/tools/BoundedProcessOutput.kt"
    web = read_text(root, web_rel)
    helper = read_text(root, helper_rel)

    if web is None:
        rpt.fail(f"{web_rel} MISSING (bounded web body read guard)")
    else:
        # Forbid unbounded full-body reads (OkHttp 4 property style and method style).
        rpt.check("body?.string()" not in web and "body()?.string()" not in web,
                  f"{web_rel}: no unbounded response.body string() read (OOM risk on large pages)",
                  f"{web_rel}: still contains unbounded response.body...string() -- full body read can OOM the agent")
        # Pin the bounded helper usage for web_search + web_fetch + web_render static fallback.
        rpt.check(web.count("BoundedProcessOutput.readBounded(") >= 3,
                  f"{web_rel}: web_search + web_fetch + web_render fallback read bodies via BoundedProcessOutput.readBounded(...) (>=3)",
                  f"{web_rel}: missing BoundedProcessOutput.readBounded(...) usage (need >=3) -- a web tool bypasses the bounded body read")
        rpt.check(web.count(".byteStream()") >= 3,
                  f"{web_rel}: web body reads go through byteStream() into bounded reader (>=3)",
                  f"{web_rel}: missing byteStream() -> bounded read wiring (need >=3)")
        rpt.check("bodyRead.truncated" in web,
                  f"{web_rel}: logs/propagates bounded-read truncation flag",
                  f"{web_rel}: missing bodyRead.truncated handling (truncation not observable)")

    if helper is None:
        rpt.fail(f"{helper_rel} MISSING (bounded web body read guard)")
    else:
        rpt.check("fun readBounded(" in helper and "InputStream" in helper,
                  f"{helper_rel}: exposes pure readBounded(InputStream, maxBytes) helper",
                  f"{helper_rel}: missing readBounded(InputStream, ...) helper")
        rpt.check("data class BoundedRead(" in helper and "val truncated: Boolean" in helper,
                  f"{helper_rel}: exposes BoundedRead(text, truncated) result",
                  f"{helper_rel}: missing BoundedRead(text, truncated) result type")
        rpt.check("const val DEFAULT_MAX_BODY_BYTES" in helper and "= 512_000" in helper,
                  f"{helper_rel}: defines DEFAULT_MAX_BODY_BYTES = 512_000 cap for web bodies",
                  f"{helper_rel}: missing DEFAULT_MAX_BODY_BYTES constant declaration (bounded web body cap)")
        # Structural: actually caps (reads at most limit bytes, probes for truncation) — not a full read.
        rpt.check("while (remaining > 0)" in helper and "out.write(buf, 0, n)" in helper,
                  f"{helper_rel}: readBounded reads in bounded chunks (remaining/write loop)",
                  f"{helper_rel}: readBounded missing bounded chunk loop")
        rpt.check("val extra = inputStream.read()" in helper and "val truncated = extra != -1" in helper,
                  f"{helper_rel}: readBounded probes one byte to detect truncation without draining full stream",
                  f"{helper_rel}: readBounded missing truncation probe")

    # workflow watch (WebTools.kt and BoundedProcessOutput.kt must trigger static-checks)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check("app/src/main/java/com/sutliff/pocket/tools/WebTools.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches WebTools.kt (bounded web body read guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch WebTools.kt -- bounded web body read guard would not run on WebTools changes")
    rpt.check("app/src/main/java/com/sutliff/pocket/tools/BoundedProcessOutput.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches BoundedProcessOutput.kt (bounded web body read guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch BoundedProcessOutput.kt -- bounded web body read guard would not run on helper changes")

    # unit test coverage for the pure readBounded decision
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/BoundedProcessOutputTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (readBounded unit tests)")
    else:
        for needle, label in (
                ("readBounded(", "readBounded() coverage"),
                ("truncated", "truncation flag assertion"),
                ("toByteArray", "byte/UTF-8 boundary setup"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- readBounded unit-test coverage was gutted")
        # pin the specific cases the task asked for
        rpt.check("readBoundedEmptyStream" in test or ("empty" in test.lower() and "readBounded" in test),
                  f"{test_rel}: covers empty-stream case",
                  f"{test_rel}: missing empty-stream readBounded case")
        rpt.check("OverLimit" in test or "over limit" in test.lower() or ("truncated" in test and "abcd" in test),
                  f"{test_rel}: covers over-limit readBounded truncation case",
                  f"{test_rel}: missing over-limit readBounded truncation case")
        rpt.check("Utf8" in test or "UTF-8" in test or "UTF8" in test,
                  f"{test_rel}: covers UTF-8 boundary readBounded case",
                  f"{test_rel}: missing UTF-8 boundary readBounded case")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM for readBounded tests (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- readBounded tests must stay Android-free pure logic")


def check_bounded_web_render_live_cap(rpt, root):
    """Live WebView extraction must be size-capped in page and in Kotlin.

    Task 23 bounded the HTTP/static-fallback body reads, but the live
    WebRenderManager path returned the full EXTRACT_JS text: the JS built
    its lines array unbounded in-page and Kotlin kept the whole decoded
    string, which WebRenderTool's outline/find/section modes then
    processed in memory. The fix: EXTRACT_JS stops collecting lines once
    past MAX_EXTRACTED_CHARS and slices its return value at the same
    limit (with the truncation marker), and render() re-caps the decoded
    string via BoundedProcessOutput.cap before returning it. Structural
    needles on code constructs only -- never strings that also appear in
    comments (the cap call site must not be documentable in prose).
    (Task 25.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    web_rel = f"{pkg}/tools/WebTools.kt"
    helper_rel = f"{pkg}/tools/BoundedProcessOutput.kt"
    web = read_text(root, web_rel)
    helper = read_text(root, helper_rel)

    if web is None:
        rpt.fail(f"{web_rel} MISSING (bounded web_render live-cap guard)")
    else:
        rpt.check("const val MAX_EXTRACTED_CHARS: Int = 512_000" in web,
                  f"{web_rel}: declares MAX_EXTRACTED_CHARS = 512_000 live-extraction cap",
                  f"{web_rel}: missing MAX_EXTRACTED_CHARS const declaration (live extraction cap)")
        rpt.check("${MAX_EXTRACTED_CHARS}" in web,
                  f"{web_rel}: EXTRACT_JS interpolates the Kotlin MAX_EXTRACTED_CHARS cap into the in-page LIMIT",
                  f"{web_rel}: EXTRACT_JS LIMIT is not the MAX_EXTRACTED_CHARS const -- in-page and Kotlin caps can drift")
        rpt.check("function addLine(" in web and "wasTruncated = true" in web
                  and "if (wasTruncated) return;" in web,
                  f"{web_rel}: EXTRACT_JS stops collecting lines past the cap (addLine/wasTruncated early stop)",
                  f"{web_rel}: EXTRACT_JS has no capped line collection -- a huge page still builds unbounded in-page lines")
        rpt.check(web.count("lines.push(") == 1,
                  f"{web_rel}: the only in-page lines.push is inside the capped addLine helper",
                  f"{web_rel}: direct lines.push calls bypass the capped addLine helper (found {web.count('lines.push(')} -- need exactly 1)")
        rpt.check("return text.slice(0, LIMIT)" in web and "...[output truncated]" in web,
                  f"{web_rel}: EXTRACT_JS slices its return value at LIMIT with the truncation marker",
                  f"{web_rel}: EXTRACT_JS return is not sliced at LIMIT -- full page text still crosses the evaluateJavascript bridge")
        rpt.check("BoundedProcessOutput.cap(decodeJsString(value), MAX_EXTRACTED_CHARS)" in web,
                  f"{web_rel}: render() re-caps the decoded evaluateJavascript result via BoundedProcessOutput.cap at MAX_EXTRACTED_CHARS",
                  f"{web_rel}: render() does not cap the decoded extraction -- Kotlin retains the whole string for outline/find/section processing")
        rpt.check("html = capped" in web and "extracted text truncated" in web,
                  f"{web_rel}: render() returns the capped extraction and logs truncation",
                  f"{web_rel}: render() does not assign/log the capped extraction")

    if helper is None:
        rpt.fail(f"{helper_rel} MISSING (bounded web_render live-cap guard)")
    else:
        rpt.check("const val TRUNCATED_MARKER" in helper and "[output truncated]" in helper
                  and "const val DEFAULT_MAX_BODY_BYTES" in helper and "= 512_000" in helper,
                  f"{helper_rel}: TRUNCATED_MARKER + DEFAULT_MAX_BODY_BYTES = 512_000 (marker cap() appends; live cap aligns with it)",
                  f"{helper_rel}: missing TRUNCATED_MARKER / DEFAULT_MAX_BODY_BYTES consts the live-cap alignment relies on")

    # workflow watch (WebTools.kt must trigger static-checks on change)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check("app/src/main/java/com/sutliff/pocket/tools/WebTools.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches WebTools.kt (bounded web_render live-cap guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch WebTools.kt -- live-cap guard would not run on WebTools changes")

    # unit test coverage for the pure cap decision at web_render scale
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/BoundedProcessOutputTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (web_render-scale cap tests)")
    else:
        rpt.check("capAtWebRenderScaleTruncatesWithMarker" in test and "512_000" in test and "TRUNCATED_MARKER" in test,
                  f"{test_rel}: covers cap() at the 512_000 web_render scale with marker (capAtWebRenderScaleTruncatesWithMarker)",
                  f"{test_rel}: missing web_render-scale cap coverage (capAtWebRenderScaleTruncatesWithMarker / 512_000 / TRUNCATED_MARKER)")

    readme = read_text(root, "README.md") or ""
    rpt.check("MAX_EXTRACTED_CHARS" in readme and "decodeJsString" in readme,
              "README.md: Next Steps documents the bounded live WebView extraction (MAX_EXTRACTED_CHARS/decodeJsString)",
              "README.md: Next Steps no longer documents the bounded live WebView extraction (MAX_EXTRACTED_CHARS/decodeJsString)")


def check_process_supervisor_log_cap(rpt, root):
    """ProcessSupervisor managed-process logs must be size-capped and tail reads bounded.

    The log pump used to append forever (chatty long-lived proot service
    fills app storage) and logTail used File.readText() (whole-file into
    memory, OOM on big logs). The fix: a pure-JVM helper
    (runtime/ProcessLogPolicy.kt) owns the cap/rotation/tail decisions
    (shouldRotate / rotatedName / capTail / readTail via RandomAccessFile
    seek), the pump rotates to a single .1 backup at MAX_LOG_BYTES, and
    logTail delegates to readTail (no whole-file read). The pump reads
    lines via BoundedLineReader (not bufferedReader().forEachLine) so a
    newline-free flood cannot OOM the app (task 39, same class as the
    SSE readline fix): an oversized line is truncated to
    MAX_LOG_LINE_BYTES with a marker and the rest of the line is
    consumed to its newline. Structural needles: no readText()/no
    forEachLine/no bufferedReader() pump shape in ProcessSupervisor,
    BoundedLineReader wired with MAX_LOG_LINE_BYTES, rotation wired,
    bounded tail read wired, helper is pure JVM, and the unit test pins
    the decisions. (Tasks 20, 39.)

    Retention (task 40): finished-process log files are pruned
    best-effort on start/stop/reaper-exit via the pure-JVM
    planLogPrune/pruneFinishedLogs decisions in ProcessLogPolicy
    (keep running ids + newest MAX_FINISHED_LOGS finished groups by
    mtime, canonical direct-child confinement under logsDir). Segment-
    scoped structural needles pin the three call sites (a finish-prune
    only in a comment or in a single path does not satisfy the guard).

    Count cap (task 74): start() rejects new processes once
    MAX_MANAGED_PROCESSES are registered, via the pure
    shouldRejectNewStart() decision checked AFTER same-name
    replacement (a same-name restart at cap frees its slot first)
    and BEFORE the process is launched -- otherwise an agent looping
    distinct-name serve starts spawns unbounded proot processes,
    pump/reaper threads, and running logs (which the finished-log
    prune always keeps). The serve tool try/catch surfaces the
    require() as an Error: result.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    sup_rel = f"{pkg}/runtime/ProcessSupervisor.kt"
    pol_rel = f"{pkg}/runtime/ProcessLogPolicy.kt"
    sup = read_text(root, sup_rel)
    pol = read_text(root, pol_rel)

    if sup is None:
        rpt.fail(f"{sup_rel} MISSING (ProcessSupervisor log cap guard)")
    else:
        rpt.check("readText()" not in sup,
                  f"{sup_rel}: no unbounded readText() (log tail must be bounded)",
                  f"{sup_rel}: still contains readText() -- whole-file log read can OOM/fill memory")
        rpt.check(".forEachLine" not in sup,
                  f"{sup_rel}: no .forEachLine pump (whole-line buffer OOM risk on newline-free flood)",
                  f"{sup_rel}: still uses .forEachLine -- a newline-free process output can OOM before rotation runs")
        rpt.check("bufferedReader(" not in sup,
                  f"{sup_rel}: no bufferedReader() pump shape (use BoundedLineReader)",
                  f"{sup_rel}: still uses bufferedReader() -- pump must read via BoundedLineReader to cap line memory")
        rpt.check("BoundedLineReader(" in sup and "ProcessLogPolicy.MAX_LOG_LINE_BYTES" in sup,
                  f"{sup_rel}: pump wired to BoundedLineReader with ProcessLogPolicy.MAX_LOG_LINE_BYTES cap",
                  f"{sup_rel}: missing BoundedLineReader/MAX_LOG_LINE_BYTES wiring -- log line reads are not bounded")
        rpt.check("ProcessLogPolicy.shouldRotate(" in sup and "ProcessLogPolicy.rotatedName(" in sup,
                  f"{sup_rel}: pump wired to ProcessLogPolicy.shouldRotate/rotatedName (size-cap rotation)",
                  f"{sup_rel}: pump missing ProcessLogPolicy.shouldRotate/rotatedName -- log rotation not wired")
        rpt.check("ProcessLogPolicy.readTail(" in sup,
                  f"{sup_rel}: logTail wired to ProcessLogPolicy.readTail (bounded tail read)",
                  f"{sup_rel}: logTail missing ProcessLogPolicy.readTail -- tail read is not bounded")
        rpt.check("logFile.bufferedWriter()" in sup and "reader.nextLine()" in sup,
                  f"{sup_rel}: log pump still present (bufferedWriter + BoundedLineReader nextLine loop)",
                  f"{sup_rel}: log pump missing bufferedWriter/nextLine loop -- process log capture regressed")
        rpt.check("read.truncated" in sup and "ProcessLogPolicy.LINE_TRUNCATED_MARKER" in sup,
                  f"{sup_rel}: oversized pumped line is truncated with LINE_TRUNCATED_MARKER (not buffered whole)",
                  f"{sup_rel}: missing read.truncated/LINE_TRUNCATED_MARKER handling -- oversized line not marked/truncated in pump")
        rpt.check("MAX_LOG_BYTES" in sup or "ProcessLogPolicy.MAX_LOG_BYTES" in sup,
                  f"{sup_rel}: references the log-cap constant (MAX_LOG_BYTES)",
                  f"{sup_rel}: missing MAX_LOG_BYTES reference -- cap constant not pinned in pump")
        # Retention prune wiring (task 40): one best-effort helper called
        # from start() tail, stop(), and the reaper-exit path.
        rpt.check("ProcessLogPolicy.pruneFinishedLogs(dir, running.keys + meta.keys)" in sup,
                  f"{sup_rel}: prune helper delegates to ProcessLogPolicy.pruneFinishedLogs with running ids",
                  f"{sup_rel}: missing ProcessLogPolicy.pruneFinishedLogs(dir, running.keys + meta.keys) -- retention prune not wired")
        rpt.check(sup.count("pruneFinishedLogFiles(") >= 4,
                  f"{sup_rel}: pruneFinishedLogFiles defined + called from start/stop/reaper (>=4 occurrences)",
                  f"{sup_rel}: pruneFinishedLogFiles occurrences={sup.count('pruneFinishedLogFiles(')} (<4) -- a start/stop/reaper prune call site was dropped")
        rpt.check(".deleteRecursively()" not in sup,
                  f"{sup_rel}: no recursive delete (prune is per-file, confined by the policy)",
                  f"{sup_rel}: uses .deleteRecursively() -- finished-log prune must stay per-file confined")

        def _segment(start_needle, end_needle):
            a = sup.find(start_needle)
            b = sup.find(end_needle, a + 1) if a >= 0 else -1
            return sup[a:b] if a >= 0 and b > a else ""

        rpt.check("pruneFinishedLogFiles(dir)" in _segment("meta[id] = m", "fun list()"),
                  f"{sup_rel}: start() prunes finished logs after registering the new process",
                  f"{sup_rel}: start() no longer prunes finished logs after meta registration")
        rpt.check("pruneFinishedLogFiles(finishedDir)" in _segment("fun stop(", "fun logTail("),
                  f"{sup_rel}: stop() prunes finished logs after removing the stopped process",
                  f"{sup_rel}: stop() no longer prunes finished logs -- stopped logs accumulate")
        rpt.check("pruneFinishedLogFiles(dir)" in _segment("val rc = process.waitFor()", '"pocket-reaper-$id"'),
                  f"{sup_rel}: reaper-exit path prunes finished logs",
                  f"{sup_rel}: reaper-exit path no longer prunes finished logs")
        # Managed-process count cap (task 74): checked in start() after
        # same-name replacement and before ProcessBuilder launch.
        rpt.check("ProcessLogPolicy.shouldRejectNewStart(meta.size)" in sup,
                  f"{sup_rel}: start() enforces managed-process cap via ProcessLogPolicy.shouldRejectNewStart(meta.size)",
                  f"{sup_rel}: missing ProcessLogPolicy.shouldRejectNewStart(meta.size) -- serve start loop can spawn unbounded managed processes")
        _start_i = sup.find("fun start(")
        _replace_i = sup.find("meta.values.filter { it.name == safeName }", _start_i)
        _cap_i = sup.find("ProcessLogPolicy.shouldRejectNewStart(meta.size)", _start_i)
        _launch_i = sup.find("pm.newProcessBuilder", _start_i)
        rpt.check(-1 < _start_i < _replace_i < _cap_i < _launch_i,
                  f"{sup_rel}: count cap checked after same-name replacement and before launch (replacement < cap < newProcessBuilder)",
                  f"{sup_rel}: count-cap ordering broken (start={_start_i} replace={_replace_i} cap={_cap_i} launch={_launch_i}) -- check must run after replacement frees its slot and before launch")

    if pol is None:
        rpt.fail(f"{pol_rel} MISSING (ProcessLogPolicy helper)")
    else:
        rpt.check("object ProcessLogPolicy" in pol,
                  f"{pol_rel}: declares ProcessLogPolicy helper",
                  f"{pol_rel}: missing ProcessLogPolicy object")
        rpt.check("const val MAX_LOG_BYTES" in pol and "256L * 1024L" in pol,
                  f"{pol_rel}: pins MAX_LOG_BYTES = 256 KiB cap",
                  f"{pol_rel}: missing MAX_LOG_BYTES = 256L * 1024L cap constant")
        rpt.check("const val MAX_LOG_LINE_BYTES" in pol and "256 * 1024" in pol,
                  f"{pol_rel}: pins MAX_LOG_LINE_BYTES per-line pump cap (newline-free flood OOM guard)",
                  f"{pol_rel}: missing MAX_LOG_LINE_BYTES = 256 * 1024 per-line cap -- pump line reads not bounded by a named const")
        rpt.check("const val LINE_TRUNCATED_MARKER" in pol,
                  f"{pol_rel}: pins LINE_TRUNCATED_MARKER for oversized pumped lines",
                  f"{pol_rel}: missing LINE_TRUNCATED_MARKER -- oversized pumped lines have no truncation marker")
        rpt.check("const val DEFAULT_TAIL_CHARS" in pol,
                  f"{pol_rel}: pins DEFAULT_TAIL_CHARS tail bound",
                  f"{pol_rel}: missing DEFAULT_TAIL_CHARS constant")
        rpt.check("fun shouldRotate(" in pol and "bytesWritten >= maxBytes" in pol,
                  f"{pol_rel}: exposes pure shouldRotate(bytesWritten,maxBytes) decision",
                  f"{pol_rel}: missing shouldRotate decision -- rotation cap is not testable")
        rpt.check("fun capTail(" in pol and "TRUNCATED_MARKER" in pol and "takeLast(" in pol,
                  f"{pol_rel}: exposes pure capTail() with TRUNCATED_MARKER + takeLast",
                  f"{pol_rel}: missing capTail/TRUNCATED_MARKER/takeLast -- tail-cap decision not testable")
        rpt.check("fun readTail(" in pol and "RandomAccessFile(" in pol and "raf.seek(" in pol,
                  f"{pol_rel}: readTail() uses RandomAccessFile seek (bounded, not whole-file)",
                  f"{pol_rel}: missing readTail() RandomAccessFile seek -- tail read is not bounded")
        rpt.check("fun rotatedName(" in pol and ".1" in pol,
                  f"{pol_rel}: exposes rotatedName() single-backup naming (.1)",
                  f"{pol_rel}: missing rotatedName()/.1 backup naming")
        rpt.check("const val MAX_FINISHED_LOGS: Int = 20\n" in pol,
                  f"{pol_rel}: pins MAX_FINISHED_LOGS = 20 finished-group retention cap",
                  f"{pol_rel}: missing MAX_FINISHED_LOGS = 20 -- finished-log retention cap not pinned")
        # Newline-pinned value: a bare "= 16" needle prefix-matches "= 160" (tasks 40/41 trap).
        rpt.check("const val MAX_MANAGED_PROCESSES: Int = 16\n" in pol,
                  f"{pol_rel}: pins MAX_MANAGED_PROCESSES = 16 managed-process count cap",
                  f"{pol_rel}: missing MAX_MANAGED_PROCESSES = 16 -- managed-process count cap not pinned")
        rpt.check("fun shouldRejectNewStart(" in pol and "currentCount >= limit" in pol,
                  f"{pol_rel}: exposes pure shouldRejectNewStart() decision (currentCount >= limit)",
                  f"{pol_rel}: missing shouldRejectNewStart/currentCount >= limit -- count-cap decision not pure/testable")
        rpt.check("fun logBaseId(" in pol and '".log.1"' in pol,
                  f"{pol_rel}: exposes logBaseId() grouping active log + .1 backup",
                  f"{pol_rel}: missing logBaseId()/.log.1 grouping -- prune cannot pair a log with its backup")
        rpt.check("fun planLogPrune(" in pol and "it.key !in runningIds" in pol and "maxOfOrNull" in pol and "lastModified()" in pol,
                  f"{pol_rel}: exposes pure planLogPrune() (runningIds kept, newest finished by group mtime)",
                  f"{pol_rel}: missing planLogPrune runningIds/max-mtime structure -- retention decision not pure/testable")
        rpt.check("fun pruneFinishedLogs(" in pol and "isAtOrUnder(canonicalDir)" in pol and ".deleteRecursively()" not in pol,
                  f"{pol_rel}: pruneFinishedLogs() is canonical-confined per-file (no recursive delete)",
                  f"{pol_rel}: pruneFinishedLogs missing isAtOrUnder(canonicalDir) confinement (or uses recursive delete)")
        # Pure-JVM: no Android deps (must stay host-testable).
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in pol,
                      f"{pol_rel}: pure JVM (no {forbidden!r})",
                      f"{pol_rel}: references {forbidden!r} -- ProcessLogPolicy must stay Android-free pure logic")

    # README documents the retention prune (task 40).
    readme = read_text(root, "README.md") or ""
    rpt.check("MAX_FINISHED_LOGS" in readme and "pruneFinishedLogs(" in readme,
              "README.md: documents finished-log retention prune (MAX_FINISHED_LOGS/pruneFinishedLogs)",
              "README.md: missing MAX_FINISHED_LOGS/pruneFinishedLogs retention documentation -- finished-log accumulation could return undocumented")
    rpt.check("MAX_MANAGED_PROCESSES" in readme and "shouldRejectNewStart(" in readme,
              "README.md: documents managed-process count cap (MAX_MANAGED_PROCESSES/shouldRejectNewStart)",
              "README.md: missing MAX_MANAGED_PROCESSES/shouldRejectNewStart documentation -- managed-process count cap could regress undocumented")

    # workflow watch: ProcessSupervisor + ProcessLogPolicy must trigger static-checks
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for watched in (sup_rel, pol_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (ProcessSupervisor log cap guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the log-cap guard would not run on changes there")

    # unit test coverage for the pure cap/rotation/tail decisions
    test_rel = "app/src/test/java/com/sutliff/pocket/runtime/ProcessLogPolicyTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (ProcessSupervisor log cap/rotation/tail unit tests)")
    else:
        for needle, label in (
                ("class ProcessLogPolicyTest", "ProcessLogPolicyTest class"),
                ("shouldRotate", "shouldRotate() coverage"),
                ("capTail", "capTail() coverage"),
                ("readTail", "readTail() bounded-read coverage"),
                ("rotatedName", "rotatedName() coverage"),
                ("MAX_LOG_BYTES", "MAX_LOG_BYTES cap pinned"),
                ("MAX_LOG_LINE_BYTES", "MAX_LOG_LINE_BYTES per-line pump cap pinned"),
                ("LINE_TRUNCATED_MARKER", "line truncation-marker coverage"),
                ("BoundedLineReader", "BoundedLineReader over-cap line-read coverage"),
                ("nextLine", "BoundedLineReader nextLine() over-cap coverage"),
                ("TRUNCATED_MARKER", "truncation-marker coverage"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- log-cap unit-test coverage was gutted")
        for needle, label in (
                ("MAX_FINISHED_LOGS", "MAX_FINISHED_LOGS retention cap pinned"),
                ("planLogPrune", "planLogPrune() retention-decision coverage"),
                ("pruneFinishedLogs", "pruneFinishedLogs() filesystem prune coverage"),
                ("planPruneKeepsRunningAndNewestFinished", "retention keeps running + newest finished case"),
                ("pruneFinishedLogsDeletesOnlyPlanned", "prune deletes only planned files case"),
                ("MAX_MANAGED_PROCESSES", "MAX_MANAGED_PROCESSES count cap pinned"),
                ("shouldRejectNewStart", "shouldRejectNewStart() count-cap coverage"),
                ("maxManagedProcessesPinned", "count-cap value pinned case"),
                ("shouldRejectNewStartUnderCapAllows", "under-cap allows case"),
                ("shouldRejectNewStartAtCapRejects", "at-cap rejects case"),
                ("shouldRejectNewStartZeroAndNegativeCapsRejectEverything", "zero/negative cap rejects case"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- retention unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- log-cap tests must stay Android-free pure logic")


def check_process_supervisor_name_confinement(rpt, root):
    """ProcessSupervisor.start() must sanitize the caller-supplied name and confine the log file.

    The name used to flow raw into the log filename/id (`%s_%d`.format(name,...)
    -> File(dir, "$id.log")), so a crafted name could inject path separators or
    surprising chars. Fix: sanitize at source via ProcessLogPolicy.sanitizeName
    (shared [a-zA-Z0-9._-] allow-class regex, safe fallback for empty/dot-only),
    build the id from the sanitized name only, and confine the resolved log path
    under logsDir by canonical containment (isAtOrUnder + not-the-dir). (Task 31.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    sup_rel = f"{pkg}/runtime/ProcessSupervisor.kt"
    pol_rel = f"{pkg}/runtime/ProcessLogPolicy.kt"
    sup = read_text(root, sup_rel)
    pol = read_text(root, pol_rel)

    if sup is None:
        rpt.fail(f"{sup_rel} MISSING (ProcessSupervisor name confinement guard)")
    else:
        # no raw name in the id/log path: id is formatted from safeName
        rpt.check('ProcessLogPolicy.sanitizeName(name)' in sup,
                  f"{sup_rel}: sanitizes name at source via ProcessLogPolicy.sanitizeName(name)",
                  f"{sup_rel}: missing ProcessLogPolicy.sanitizeName(name) -- raw name reaches the log path")
        rpt.check('"%s_%d".format(safeName,' in sup,
                  f"{sup_rel}: id formatted from safeName (not raw name)",
                  f"{sup_rel}: id is not formatted from safeName -- raw name may flow into the log id/path")
        rpt.check('"%s_%d".format(name,' not in sup,
                  f"{sup_rel}: raw name not formatted into the log id",
                  f"{sup_rel}: raw name still formatted into the log id -- unsanitized name reaches the log path")
        rpt.check('File(dir, "$id.log")' in sup,
                  f"{sup_rel}: log file still built from the id under logsDir",
                  f"{sup_rel}: log file construction changed unexpectedly (File(dir, \"$id.log\") missing)")
        # canonical containment under logsDir
        rpt.check('val canonicalDir = dir.canonicalFile' in sup
                  and 'val canonicalLog = logFile.canonicalFile' in sup,
                  f"{sup_rel}: resolves canonical dir/log paths for containment check",
                  f"{sup_rel}: missing canonical dir/log resolution -- containment cannot be verified")
        rpt.check('canonicalLog.isAtOrUnder(canonicalDir)' in sup
                  and 'canonicalLog.path != canonicalDir.path' in sup,
                  f"{sup_rel}: confines log file under logsDir by canonical containment (isAtOrUnder, not-the-dir)",
                  f"{sup_rel}: missing canonical containment (isAtOrUnder / not-the-dir) -- log path may escape logsDir")
        rpt.check('require(canonicalLog.isAtOrUnder(canonicalDir)' in sup,
                  f"{sup_rel}: containment is enforced with require() (fail closed)",
                  f"{sup_rel}: containment not enforced with require() -- escape would not be rejected")
        rpt.check('import com.sutliff.pocket.tools.isAtOrUnder' in sup,
                  f"{sup_rel}: imports shared isAtOrUnder containment predicate",
                  f"{sup_rel}: missing isAtOrUnder import -- confinement predicate not wired")
        rpt.check('Managed(id, safeName,' in sup,
                  f"{sup_rel}: Managed stores sanitized name (not raw name)",
                  f"{sup_rel}: Managed still stores raw name -- unsanitized name leaks into metadata")

    if pol is None:
        rpt.fail(f"{pol_rel} MISSING (ProcessSupervisor name sanitizer guard)")
    else:
        rpt.check('fun sanitizeName(name: String): String' in pol,
                  f"{pol_rel}: exposes pure sanitizeName(name) sanitizer",
                  f"{pol_rel}: missing sanitizeName(name) -- no pure-JVM sanitizer to test/guard")
        rpt.check('Regex("[^a-zA-Z0-9._-]")' in pol,
                  f"{pol_rel}: uses shared [a-zA-Z0-9._-] allow-class regex (disallowed-char replacer)",
                  f"{pol_rel}: missing Regex(\"[^a-zA-Z0-9._-]\") -- name sanitizer regex not pinned")
        rpt.check('const val DEFAULT_PROCESS_NAME' in pol and '"proc"' in pol,
                  f"{pol_rel}: defines DEFAULT_PROCESS_NAME safe fallback (\"proc\")",
                  f"{pol_rel}: missing DEFAULT_PROCESS_NAME fallback -- empty names not safely handled")
        rpt.check("cleaned.isEmpty() || cleaned.all { it == '.' }" in pol,
                  f"{pol_rel}: falls back for empty/dot-only names",
                  f"{pol_rel}: missing empty/dot-only fallback -- '.'/'..' can survive sanitization")
        rpt.check('UNSAFE_NAME_CHAR.replace(name, "_")' in pol,
                  f"{pol_rel}: replaces disallowed chars via the shared regex",
                  f"{pol_rel}: sanitizer does not replace via UNSAFE_NAME_CHAR -- regex not actually applied")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in pol,
                      f"{pol_rel}: pure JVM (no {forbidden!r})",
                      f"{pol_rel}: references {forbidden!r} -- sanitizer must stay Android-free pure logic")

    # serve tool must defer name sanitization to ProcessSupervisor/ProcessLogPolicy (single source of truth).
    # The old AndroidTools serve start pre-sanitized with the same regex but diverged semantically
    # (no dot-only/empty fallback, duplicated authority) — task 35 removed it.
    at_rel = f"{pkg}/tools/AndroidTools.kt"
    at = read_text(root, at_rel)
    if at is None:
        rpt.fail(f"{at_rel} MISSING (ProcessSupervisor name-confinement serve-start wiring guard)")
    else:
        bad_presanitize = '(args["name"] ?: "svc").replace(Regex("[^a-zA-Z0-9._-]"), "_")'
        rpt.check(bad_presanitize not in at,
                  f"{at_rel}: serve start has no redundant/divergent name pre-sanitize (defers to ProcessSupervisor.sanitizeName)",
                  f"{at_rel}: serve start reintroduced redundant name pre-sanitize -- diverges from ProcessLogPolicy.sanitizeName (dot-only/empty fallback) and duplicates authority")
        # positive: start passes the raw/default name through to the supervisor
        rpt.check('val name = args["name"] ?: "svc"' in at
                  and 'com.sutliff.pocket.runtime.ProcessSupervisor.start(ctx.context, name, command, cwd)' in at,
                  f"{at_rel}: serve start passes raw name to ProcessSupervisor.start (single sanitization source of truth)",
                  f"{at_rel}: serve start does not pass raw name to ProcessSupervisor.start as expected")
        # disk create/export regex is a different domain (disk archive naming) — must remain
        rpt.check('val safe = name.replace(Regex("[^a-zA-Z0-9._-]"), "_")' in at,
                  f"{at_rel}: disk create/export keep their own filename sanitization (different domain)",
                  f"{at_rel}: disk filename sanitization missing -- unrelated disk-name guard regressed")

    # README documents the name sanitization+confinement and resolver contract (tasks 31/33/34/35)
    readme = read_text(root, "README.md") or ""
    for needle, label in (
            ("ProcessLogPolicy.sanitizeName", "ProcessLogPolicy.sanitizeName named as sanitization authority"),
            ("sanitizes the caller-supplied name via `ProcessLogPolicy.sanitizeName`", "start() sanitizes name via ProcessLogPolicy.sanitizeName (task 31)"),
            ("canonical containment of the log path under `logsDir`", "log-path canonical containment under logsDir documented"),
            ("ProcessLogPolicy.resolveProcess(", "resolveProcess resolver documented"),
            ("replaces an existing same-name process before launch", "same-name replacement on start documented"),
            ("id/name/pid/prefix", "id/name/pid/prefix resolution contract documented"),
    ):
        rpt.check(needle in readme,
                  f"README.md: documents {label} ({needle!r})",
                  f"README.md: missing {label} ({needle!r}) -- ProcessSupervisor name/resolution contract drifted undocumented")

    # workflow watch (also asserted by log-cap guard, but pinned here too)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for watched in (sup_rel, pol_rel, at_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (ProcessSupervisor name confinement guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- name-confinement guard would not run on changes there")

    # unit test coverage for the pure sanitizer
    test_rel = "app/src/test/java/com/sutliff/pocket/runtime/ProcessLogPolicyTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (ProcessSupervisor name sanitizer unit tests)")
    else:
        for needle, label in (
                ("sanitizeNameKeepsSafeChars", "sanitizeName keeps safe chars"),
                ("sanitizeNameReplacesSlashesAndSpaces", "sanitizeName replaces slashes/spaces"),
                ("sanitizeNameBlocksPathTraversal", "sanitizeName blocks path traversal"),
                ("sanitizeNameFallsBackForEmpty", "sanitizeName empty fallback"),
                ("sanitizeNameFallsBackForDotOnly", "sanitizeName dot-only fallback"),
                ("sanitizeNameFallsBackForAllUnsafe", "sanitizeName all-unsafe fallback"),
                ("DEFAULT_PROCESS_NAME", "DEFAULT_PROCESS_NAME pinned"),
                ('"hello-world_1.2"', "safe-char case pinned"),
                ('"../../etc/passwd"', "path-traversal case pinned"),
                ('sanitizeName("..")', "dot-dot fallback case pinned"),
                ('sanitizeName("")', "empty-name fallback case pinned"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- name-sanitizer unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- name-sanitizer tests must stay Android-free pure logic")


def check_process_supervisor_name_resolution(rpt, root):
    """ProcessSupervisor stop() must resolve by name (consistent with logTail/tool contract) and start() must replace same-name.

    stop() used to match only exact id / id-prefix / pid and missed name,
    so `serve stop name=foo` (tool passes id||name) returned "not found"
    while logTail could resolve by name. start() never replaced an existing
    same-name process, leaking orphans and causing port conflicts on
    restart. Fix: pure-JVM ProcessLogPolicy.resolveProcess() (id -> name
    most-recent -> pid -> unique id-prefix) is the single resolver used by
    stop() and logTail(); start() stops existing same-name entries before
    launching. (Task 33.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    sup_rel = f"{pkg}/runtime/ProcessSupervisor.kt"
    pol_rel = f"{pkg}/runtime/ProcessLogPolicy.kt"
    sup = read_text(root, sup_rel)
    pol = read_text(root, pol_rel)

    at_rel = f"{pkg}/tools/AndroidTools.kt"
    at = read_text(root, at_rel)

    if sup is None:
        rpt.fail(f"{sup_rel} MISSING (ProcessSupervisor name-resolution guard)")
    else:
        # resolver wired (no old inline id-only stop / inline logTail match)
        rpt.check("ProcessLogPolicy.resolveProcess(" in sup,
                  f"{sup_rel}: stop/logTail resolve via ProcessLogPolicy.resolveProcess (name-aware, consistent)",
                  f"{sup_rel}: missing ProcessLogPolicy.resolveProcess use -- stop/logTail name resolution not wired to pure helper")
        rpt.check("fun resolveManaged(query: String)" in sup and "fun resolveId(query: String)" in sup,
                  f"{sup_rel}: exposes resolveManaged/resolveId helpers backed by the pure resolver",
                  f"{sup_rel}: missing resolveManaged/resolveId -- resolution not centralized in ProcessSupervisor")
        rpt.check("running.keys.firstOrNull { it == idOrPid }" not in sup,
                  f"{sup_rel}: old id-only stop resolution removed",
                  f"{sup_rel}: old id-only stop resolution still present -- stop will miss name lookups")
        rpt.check("meta.values.firstOrNull { it.id == idOrName || it.name == idOrName || it.pid.toString() == idOrName }" not in sup,
                  f"{sup_rel}: old inline logTail resolution removed (uses shared resolver)",
                  f"{sup_rel}: old inline logTail resolution still present -- logTail/stop resolution is duplicated/inconsistent")
        # start() replaces existing same-name process before launching
        rpt.check("meta.values.filter { it.name == safeName }" in sup,
                  f"{sup_rel}: start() finds existing same-name managed processes for replacement",
                  f"{sup_rel}: start() does not find existing same-name processes -- restart leaks orphan/port-conflict")
        rpt.check("stop(existingId)" in sup,
                  f"{sup_rel}: start() stops existing same-name process before launching replacement",
                  f"{sup_rel}: start() does not stop existing same-name process -- orphan/port-conflict leak on restart")
        # stop() cleans meta even when process handle is gone (stale-meta safe)
        rpt.check("meta.remove(id)" in sup and 'return if (p != null) "stopped $id" else "not running: $id"' in sup,
                  f"{sup_rel}: stop() removes meta and reports stopped/not-running consistently",
                  f"{sup_rel}: stop() meta-cleanup/status contract regressed")
        # status() resolves by name/prefix (same contract as stop/logs) — no ad-hoc match in tools
        rpt.check("fun status(idOrName: String): String" in sup,
                  f"{sup_rel}: exposes status(idOrName) backed by shared resolver (name/prefix/pid/id consistent with stop/logs)",
                  f"{sup_rel}: missing status(idOrName) -- serve status action has no resolver-backed entry point")
        rpt.check("val m = resolveManaged(idOrName) ?: return \"not found: $idOrName\"" in sup and "return \"id=${m.id} pid=${m.pid} alive=$alive" in sup,
                  f"{sup_rel}: status() resolves via resolveManaged and reports not-found/identity consistently",
                  f"{sup_rel}: status() not backed by resolveManaged/not-found contract regressed")

    if pol is None:
        rpt.fail(f"{pol_rel} MISSING (ProcessSupervisor name-resolution helper guard)")
    else:
        rpt.check("data class ProcessHandle(" in pol,
                  f"{pol_rel}: declares pure ProcessHandle identity (no Android deps)",
                  f"{pol_rel}: missing ProcessHandle data class -- resolve helper not a pure-JVM extract")
        rpt.check("fun resolveProcess(" in pol,
                  f"{pol_rel}: exposes pure resolveProcess(entries, query) helper",
                  f"{pol_rel}: missing resolveProcess() -- name resolution not extracted as pure helper")
        rpt.check("it.id == query" in pol and "it.name == query" in pol,
                  f"{pol_rel}: resolveProcess matches exact id and exact name",
                  f"{pol_rel}: resolveProcess missing exact id/name match -- name resolution broken")
        rpt.check("maxByOrNull { it.startedAt }" in pol,
                  f"{pol_rel}: resolveProcess prefers most-recently-started same-name entry",
                  f"{pol_rel}: resolveProcess missing most-recent name selection -- ambiguous name restart can resolve wrongly")
        rpt.check("pid.toString() == query" in pol,
                  f"{pol_rel}: resolveProcess matches pid string",
                  f"{pol_rel}: resolveProcess missing pid-string match")
        rpt.check("it.id.startsWith(query)" in pol and "prefixMatches.size == 1" in pol,
                  f"{pol_rel}: resolveProcess allows unique id-prefix match (ambiguous -> null)",
                  f"{pol_rel}: resolveProcess missing unique-prefix resolution/ambiguity guard")
        rpt.check("if (query.isEmpty()) return null" in pol,
                  f"{pol_rel}: resolveProcess rejects empty query",
                  f"{pol_rel}: resolveProcess missing empty-query guard")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in pol,
                      f"{pol_rel}: resolve helper stays pure JVM (no {forbidden!r})",
                      f"{pol_rel}: references {forbidden!r} -- resolve helper must stay Android-free pure logic")

    if at is None:
        rpt.fail(f"{at_rel} MISSING (ProcessSupervisor name-resolution serve-tool wiring guard)")
    else:
        # serve status action must use the shared resolver (no ad-hoc id/name/pid match in tool)
        rpt.check("ProcessSupervisor.status(" in at,
                  f"{at_rel}: serve status action wired to ProcessSupervisor.status() (shared resolver)",
                  f"{at_rel}: serve status action not wired to ProcessSupervisor.status() -- status bypasses name/prefix resolution")
        rpt.check("items.firstOrNull { it.id == id || it.name == id || it.pid.toString() == id }" not in at,
                  f"{at_rel}: no ad-hoc serve-status id/name/pid resolution (uses ProcessSupervisor.status)",
                  f"{at_rel}: ad-hoc serve-status resolution still present -- status contradicts stop/logs name+prefix contract")

    # unit test coverage
    test_rel = "app/src/test/java/com/sutliff/pocket/runtime/ProcessLogPolicyTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (ProcessSupervisor name-resolution unit tests)")
    else:
        for needle, label in (
                ("resolveProcessExactId", "exact-id resolution"),
                ("resolveProcessExactName", "exact-name resolution"),
                ("resolveProcessPidString", "pid-string resolution"),
                ("resolveProcessUniqueIdPrefix", "unique-prefix resolution"),
                ("resolveProcessAmbiguousPrefixReturnsNull", "ambiguous-prefix rejection"),
                ("resolveProcessNamePrefersMostRecentlyStarted", "most-recent same-name selection"),
                ("resolveProcessEmptyQueryReturnsNull", "empty-query rejection"),
                ("resolveProcessUnknownReturnsNull", "unknown-query rejection"),
                ("ProcessLogPolicy.resolveProcess(", "resolveProcess exercised"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- name-resolution unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- name-resolution tests must stay Android-free pure logic")


def check_process_supervisor_reaper_race(rpt, root):
    """ProcessSupervisor.start() must register before reaper and reaper must be ownership-conditional.

    A fast-exiting process can be reaped before start() registers the
    running/meta entries, then start() re-adds a dead ghost that consumes
    the MAX_MANAGED_PROCESSES cap and stays listed. Fix: register
    running+meta before starting the reaper thread, and make the reaper
    remove only when it still owns the same process/meta (conditional
    remove), so it never clobbers a replacement or resurrects a ghost.
    (Task 93.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    sup_rel = f"{pkg}/runtime/ProcessSupervisor.kt"
    sup = read_text(root, sup_rel)
    if sup is None:
        rpt.fail(f"{sup_rel} MISSING (ProcessSupervisor reaper-race guard)")
        return

    # Register before starting the reaper thread.
    reg_i = sup.find("running[id] = process")
    meta_reg_i = sup.find("meta[id] = m")
    reaper_i = sup.find('"pocket-reaper-$id"')
    start_i = sup.find("fun start(")
    rpt.check(-1 < start_i < reg_i < reaper_i and -1 < start_i < meta_reg_i < reaper_i,
              f"{sup_rel}: start() registers running/meta before starting the reaper thread",
              f"{sup_rel}: registration/reaper ordering broken (start={start_i} running={reg_i} meta={meta_reg_i} reaper={reaper_i}) -- fast-exit can leave a dead ghost entry")

    # Reaper removes only if it still owns the same process/meta.
    reaper_seg = sup[reaper_i - 600:reaper_i + 400] if reaper_i >= 0 else ""
    rpt.check("running.remove(id, process)" in reaper_seg,
              f"{sup_rel}: reaper removes running entry only when it still owns the same Process",
              f"{sup_rel}: reaper missing conditional running.remove(id, process) -- may clobber a replacement or race registration")
    rpt.check("meta.remove(id, m)" in reaper_seg,
              f"{sup_rel}: reaper removes meta entry only when it still owns the same Managed record",
              f"{sup_rel}: reaper missing conditional meta.remove(id, m) -- may clobber a replacement or race registration")
    rpt.check("val removed = running.remove(id, process)" in reaper_seg,
              f"{sup_rel}: reaper captures ownership-conditional removal result",
              f"{sup_rel}: reaper missing ownership-conditional removal result binding")

    # No unconditional remove in reaper segment (stop() keeps its own unconditional removes elsewhere).
    rpt.check("running.remove(id)\n" not in reaper_seg and "meta.remove(id)\n" not in reaper_seg,
              f"{sup_rel}: reaper does not unconditionally remove running/meta by id alone",
              f"{sup_rel}: reaper still unconditionally removes by id -- ownership race/ghost fix regressed")

    # Prune still happens when the reaper actually removed.
    rpt.check("if (removed || metaRemoved)" in reaper_seg and "pruneFinishedLogFiles(dir)" in reaper_seg,
              f"{sup_rel}: reaper prunes finished logs only when it actually removed the owned entry",
              f"{sup_rel}: reaper prune gating missing/broken -- may prune incorrectly or skip prune on owned removal")

    # README note.
    readme = read_text(root, "README.md") or ""
    rpt.check("registers running/meta before starting the reaper" in readme and "conditional remove" in readme,
              "README.md: documents ProcessSupervisor reaper/register race fix (register before reaper + conditional remove)",
              "README.md: missing ProcessSupervisor reaper/register race documentation -- ghost-process-cap race could regress undocumented")


def check_changelog_bounded_and_wired(rpt, root):
    """Changelog (task 127) must not regress to raw/OOM/blocked-main/lose-ack.

    72a36ac added the What's New feature; 127 hardened it: the bundled asset
    is read via BoundedProcessOutput.readBounded (1 MiB cap, SeedConfig task-50
    pattern) on Dispatchers.IO (not composition/main), and the user-visible
    "seen" ack is app-scoped via AppScopedSaver (task-108 pattern) so disposing
    ChatScreen mid-dismiss cannot cancel it and resurface the dialog. This
    guard pins the structural wiring (no raw readText, cap value + truncated
    handling, IO dispatch, app-scoped ack, workflow watches). (Task 127.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    cl_rel = f"{pkg}/data/Changelog.kt"
    wn_rel = f"{pkg}/ui/screens/WhatsNewScreen.kt"
    cs_rel = f"{pkg}/ui/screens/ChatScreen.kt"
    cl = read_text(root, cl_rel)
    wn = read_text(root, wn_rel)
    cs = read_text(root, cs_rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if cl is None:
        rpt.fail(f"{cl_rel} MISSING (changelog bounded-read/IO guard)")
    else:
        rpt.check(".readText()" not in cl,
                  f"{cl_rel}: no unbounded readText() on changelog asset (bounded read)",
                  f"{cl_rel}: still contains .readText() -- a bloated bundled changelog asset can OOM first launch")
        rpt.check("BoundedProcessOutput.readBounded(" in cl,
                  f"{cl_rel}: changelog asset read wired to BoundedProcessOutput.readBounded(...)",
                  f"{cl_rel}: missing BoundedProcessOutput.readBounded(...) wiring -- changelog asset read is not size-capped")
        rpt.check("MAX_CHANGELOG_BYTES = 1024 * 1024\n" in cl,
                  f"{cl_rel}: pins MAX_CHANGELOG_BYTES = 1 MiB changelog cap",
                  f"{cl_rel}: missing MAX_CHANGELOG_BYTES = 1024 * 1024 declaration -- changelog read cap changed or unwired")
        rpt.check("maxBytes = MAX_CHANGELOG_BYTES" in cl,
                  f"{cl_rel}: readBounded uses MAX_CHANGELOG_BYTES cap",
                  f"{cl_rel}: readBounded is not wired to MAX_CHANGELOG_BYTES -- cap constant exists but is not applied")
        rpt.check("if (read.truncated)" in cl and "emptyList()" in cl,
                  f"{cl_rel}: truncated/oversized changelog fails soft (truncated -> emptyList)",
                  f"{cl_rel}: missing truncated->emptyList handling -- an over-cap changelog could be partially parsed")
        rpt.check("withContext(Dispatchers.IO)" in cl,
                  f"{cl_rel}: changelog asset/JSON load runs on Dispatchers.IO (off main)",
                  f"{cl_rel}: missing withContext(Dispatchers.IO) -- changelog load can block composition/main thread")
        rpt.check("suspend fun loadChangelog(" in cl,
                  f"{cl_rel}: loadChangelog is suspend (IO-dispatchable)",
                  f"{cl_rel}: loadChangelog is not suspend -- callers cannot dispatch it off main cleanly")
        rpt.check("catch (e: kotlinx.coroutines.CancellationException)" in cl and "throw e" in cl,
                  f"{cl_rel}: rethrows CancellationException (no swallowed cancel on IO load)",
                  f"{cl_rel}: missing CancellationException rethrow -- cancelled changelog load may be mis-reported as a failure")

    if wn is None:
        rpt.fail(f"{wn_rel} MISSING (changelog screen off-main guard)")
    else:
        rpt.check("LaunchedEffect(Unit)" in wn and "allChangelogEntries(context)" in wn,
                  f"{wn_rel}: loads changelog in LaunchedEffect (off main composition)",
                  f"{wn_rel}: missing LaunchedEffect+allChangelogEntries load -- WhatsNewScreen may read/decode asset on main thread")
        rpt.check("remember { allChangelogEntries" not in wn and "remember { unseenChangelogEntries" not in wn,
                  f"{wn_rel}: no synchronous remember-block changelog load on main thread",
                  f"{wn_rel}: synchronous remember {{ allChangelogEntries(...) }} blocks composition on main")

    if cs is None:
        rpt.fail(f"{cs_rel} MISSING (changelog ack wiring guard)")
    else:
        rpt.check("saver.save({ setLastSeenVersionCode(" in cs,
                  f"{cs_rel}: What's New ack persisted via AppScopedSaver (dispose-safe)",
                  f"{cs_rel}: missing saver.save setLastSeenVersionCode ack -- dismiss ack is not app-scoped")
        rpt.check("setLastSeenVersionCode(context, current); true" not in cs
                  and "setLastSeenVersionCode(context, BuildConfig.VERSION_CODE); true" not in cs,
                  f"{cs_rel}: What's New ack consumes setLastSeenVersionCode Boolean result (no hardcoded true wrapper, task 128)",
                  f"{cs_rel}: hardcoded '; true' wrapper discards setLastSeenVersionCode Boolean result -- ack failure becomes silent (task 128)")
        rpt.check("scope.launch { setLastSeenVersionCode(" not in cs and "scope.launch{setLastSeenVersionCode(" not in cs,
                  f"{cs_rel}: What's New ack not on composition scope.launch (no cancel-on-dispose ack loss)",
                  f"{cs_rel}: setLastSeenVersionCode is launched on composition scope -- disposing ChatScreen can cancel the ack and resurface the dialog")

    for watched in (cl_rel, wn_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (changelog guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the changelog guard would not run on changes there")

    readme = read_text(root, "README.md") or ""
    rpt.check("What's New changelog reads are bounded (127)" in readme
              and "MAX_CHANGELOG_BYTES" in readme
              and "check_changelog_bounded_and_wired" in readme
              and "setLastSeenVersionCode` returns Boolean (CE rethrow + Log.w + false on failure, true on success)" in readme
              and "no hardcoded `true` wrapper) (128)" in readme,
              "README.md: documents bounded/off-main changelog wiring (127) + Boolean ack (128)",
              "README.md: missing task-127/128 changelog hardening note (What's New changelog reads are bounded (127) / setLastSeenVersionCode returns Boolean (128))")


def check_bounded_file_reads(rpt, root):
    """On-disk JSON/session reads must be length-capped (no OOM on huge/corrupt stores).

    AgentSessionManager (x7 paths via 6 readTextBounded sites after task 71
    merged both list paths into one shared bounded-window helper),
    OutboxStore, TriggerLog, and InvocationStore
    used to load their JSON files with unbounded whole-file reads. A long
    session or a corrupted/hostile store can be arbitrarily large and OOM
    the app on load. The fix: pure-JVM BoundedFileRead.readTextBounded
    checks file.length() against a cap before reading (and rejects files
    that grow past the cap mid-read) with IllegalStateException, so the
    callers' existing catch/null/empty paths treat oversized as corrupt.
    Caps: MAX_SESSION_BYTES = 4 MiB for sessions, 1 MiB default elsewhere.
    Guard is scoped to the 4 File-backed store files for the BoundedFileRead
    wiring. SeedConfig's bundled asset is a stream (not a File) so it is
    bounded via BoundedProcessOutput.readBounded (~1MiB) and guarded
    separately below (no raw readText(), truncated => no-op). Structural
    needles only (the length-guard code construct and the constant VALUES,
    never names alone). (Tasks 24, 50.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    helper_rel = f"{pkg}/tools/BoundedFileRead.kt"
    helper = read_text(root, helper_rel)
    stores = {
        # 6 sites serve 7 paths: listSessions/listArchivedSessions share decodeListedSessions (task 71)
        f"{pkg}/agent/AgentSessionManager.kt": 6,
        f"{pkg}/data/OutboxStore.kt": 1,
        f"{pkg}/triggers/TriggerLog.kt": 1,
        f"{pkg}/triggers/InvocationStore.kt": 1,
    }
    for rel, minimum in stores.items():
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (bounded file read guard)")
            continue
        rpt.check(".readText()" not in text,
                  f"{rel}: no unbounded whole-file readText() (store reads are capped)",
                  f"{rel}: still contains .readText() -- unbounded store read can OOM on a large/corrupted file")
        rpt.check(text.count("readTextBounded(") >= minimum,
                  f"{rel}: store reads wired to BoundedFileRead.readTextBounded (>= {minimum})",
                  f"{rel}: missing BoundedFileRead.readTextBounded wiring (need >= {minimum}) -- a store site bypasses the cap")
    asm = read_text(root, f"{pkg}/agent/AgentSessionManager.kt") or ""
    rpt.check("const val MAX_SESSION_BYTES" in asm and "= 4L * 1024L * 1024L" in asm,
              f"{pkg}/agent/AgentSessionManager.kt: pins MAX_SESSION_BYTES = 4L * 1024L * 1024L session cap",
              f"{pkg}/agent/AgentSessionManager.kt: missing MAX_SESSION_BYTES = 4L * 1024L * 1024L declaration -- session cap changed or unwired")
    if helper is None:
        rpt.fail(f"{helper_rel} MISSING (bounded file read helper)")
    else:
        rpt.check("object BoundedFileRead" in helper and "fun readTextBounded(" in helper,
                  f"{helper_rel}: exposes pure readTextBounded(file, maxBytes) helper",
                  f"{helper_rel}: missing BoundedFileRead.readTextBounded helper")
        rpt.check("const val DEFAULT_MAX_BYTES" in helper and "= 1L * 1024L * 1024L" in helper,
                  f"{helper_rel}: pins DEFAULT_MAX_BYTES = 1 MiB default cap",
                  f"{helper_rel}: missing DEFAULT_MAX_BYTES = 1L * 1024L * 1024L declaration")
        rpt.check("file.length() > limit" in helper,
                  f"{helper_rel}: length-guards before reading (file.length() > limit reject)",
                  f"{helper_rel}: missing length guard (file.length() > limit) -- oversized files would be read whole")
        rpt.check("FileInputStream(file)" in helper and "total > limit" in helper,
                  f"{helper_rel}: capped chunked read with grew-past-cap probe (FileInputStream + total > limit)",
                  f"{helper_rel}: missing capped FileInputStream read / total>limit probe")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in helper,
                      f"{helper_rel}: pure JVM (no {forbidden!r})",
                      f"{helper_rel}: references {forbidden!r} -- BoundedFileRead must stay Android-free pure logic")
    seed_rel = f"{pkg}/datastore/SeedConfig.kt"
    seed = read_text(root, seed_rel)
    if seed is None:
        rpt.fail(f"{seed_rel} MISSING (bounded seed-asset read guard)")
    else:
        rpt.check(".readText()" not in seed,
                  f"{seed_rel}: no unbounded readText() on seed asset stream",
                  f"{seed_rel}: still contains .readText() -- a bloated bundled seed asset can OOM first launch")
        rpt.check("BoundedProcessOutput.readBounded(" in seed,
                  f"{seed_rel}: seed asset read wired to BoundedProcessOutput.readBounded(...)",
                  f"{seed_rel}: missing BoundedProcessOutput.readBounded(...) wiring -- seed asset read is not size-capped")
        rpt.check("maxBytes = 1024 * 1024" in seed,
                  f"{seed_rel}: seed asset read capped at ~1MiB (maxBytes = 1024 * 1024)",
                  f"{seed_rel}: missing 1MiB seed-asset cap (maxBytes = 1024 * 1024) -- seed read cap changed or unwired")
        rpt.check("if (read.truncated) return" in seed,
                  f"{seed_rel}: truncated seed asset treated as malformed/no-op (if (read.truncated) return)",
                  f"{seed_rel}: missing truncated-seed no-op guard -- an over-cap seed could be partially parsed")

    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for watched in (helper_rel, f"{pkg}/agent/AgentSessionManager.kt", f"{pkg}/data/OutboxStore.kt",
                    f"{pkg}/triggers/TriggerLog.kt", f"{pkg}/triggers/InvocationStore.kt", seed_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded file read guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded-file-read guard would not run on changes there")
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/BoundedFileReadTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (bounded file read unit tests)")
    else:
        for needle, label in (
                ("class BoundedFileReadTest", "BoundedFileReadTest class"),
                ("readTextBounded", "readTextBounded() coverage"),
                ("TemporaryFolder", "TemporaryFolder fixtures"),
                ("OverLimit", "over-limit rejection case"),
                ("Missing", "missing-file rejection case"),
                ("DEFAULT_MAX_BYTES", "default-cap pin"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- bounded-file-read unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- bounded-file-read tests must stay Android-free pure logic")



def check_no_readtext_calls(rpt, root):
    """Repo-wide: no raw .readText( code calls in app/src/main/java (OOM / whole-file risk).

    Tasks 24/50/127 eliminated every raw readText() call (File.readText(),
    stream readText()) in favor of bounded readers
    (BoundedFileRead.readTextBounded, BoundedProcessOutput.readBounded).
    This guard prevents regressions in ANY main Kotlin/Java file — including
    newly added ones not covered by file-scoped guards. It scans code (not
    // or /* */ block comments / KDoc) so doc mentions of the forbidden
    pattern do not false-fire. (Task 130.)
    """
    base = root / "app/src/main/java"
    if not base.is_dir():
        rpt.fail("app/src/main/java MISSING (repo-wide readText guard)")
        return
    offenders = []
    for path in sorted(base.rglob("*")):
        if path.suffix not in (".kt", ".java"):
            continue
        in_block = False
        for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            code = line
            if in_block:
                end = code.find("*/")
                if end == -1:
                    continue
                code = code[end + 2:]
                in_block = False
            # left-to-right scan: respect // comments and /* */ blocks
            out = []
            i = 0
            while i < len(code):
                if in_block:
                    end = code.find("*/", i)
                    if end == -1:
                        i = len(code)
                        break
                    i = end + 2
                    in_block = False
                    continue
                two = code[i:i + 2]
                if two == "//":
                    break
                if two == "/*":
                    end = code.find("*/", i + 2)
                    if end == -1:
                        in_block = True
                        break
                    i = end + 2
                    continue
                out.append(code[i])
                i += 1
            code_out = "".join(out)
            if ".readText(" in code_out:
                rel = path.relative_to(root).as_posix()
                offenders.append(f"{rel}:{lineno}: {line.strip()}")
    rpt.check(
        not offenders,
        "app/src/main/java: no raw .readText( code calls repo-wide (bounded readers only)",
        "app/src/main/java: raw .readText( code call(s) found (use BoundedFileRead.readTextBounded / "
        "BoundedProcessOutput.readBounded instead):\n    " + "\n    ".join(offenders))
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check(
        "app/src/main/java/**" in wf,
        ".gitea/workflows/static-checks.yaml: watches app/src/main/java/** (repo-wide readText guard runs on main source)",
        ".gitea/workflows/static-checks.yaml: missing app/src/main/java/** watch -- repo-wide readText guard would not run on new main source files")


def check_outbox_write_cap(rpt, root):
    """Outbox writes must be capped and corrupt/oversized loads quarantined.

    OutboxStore used to append unbounded messages and, on an oversized/corrupt
    load (BoundedFileRead throws), silently return empty while leaving the bad
    file in place - so the next add() overwrote it and lost the queue. The fix:
    OutboxPolicy.trim caps MAX_MESSAGES + per-message text on write, and load()
    quarantines the unreadable file (rename to *.corrupt.<ts>) before returning
    empty so the bad file is preserved and cannot be silently overwritten.
    Pure-JVM trim helper + JUnit4 tests (no Android). (Task 36.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    store_rel = f"{pkg}/data/OutboxStore.kt"
    policy_rel = f"{pkg}/data/OutboxPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/data/OutboxPolicyTest.kt"
    store = read_text(root, store_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if store is None:
        rpt.fail(f"{store_rel} MISSING (outbox write cap guard)")
    else:
        rpt.check("OutboxPolicy.trim(" in store,
                  f"{store_rel}: write path caps via OutboxPolicy.trim(...)",
                  f"{store_rel}: missing OutboxPolicy.trim(...) wiring -- outbox writes are unbounded and can grow past the 1MiB read cap")
        rpt.check(store.count("quarantineCorrupt") >= 2,
                  f"{store_rel}: quarantines corrupt/oversized outbox on load (quarantineCorrupt defined + called)",
                  f"{store_rel}: quarantineCorrupt missing or never called -- an oversized/corrupt outbox would be silently replaced by the next add()")
        rpt.check('".corrupt."' in store,
                  f'{store_rel}: quarantine renames to a .corrupt.<ts> sibling (preserves bad file)',
                  f'{store_rel}: missing ".corrupt." quarantine rename -- oversized/corrupt outbox is not preserved for inspection')
        rpt.check("BoundedFileRead.readTextBounded(" in store,
                  f"{store_rel}: still reads via BoundedFileRead.readTextBounded (bounded load)",
                  f"{store_rel}: missing BoundedFileRead.readTextBounded read -- load regressed to unbounded read")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (outbox write cap policy)")
    else:
        rpt.check("object OutboxPolicy" in policy and "fun trim(" in policy,
                  f"{policy_rel}: exposes pure OutboxPolicy.trim(...) helper",
                  f"{policy_rel}: missing OutboxPolicy.trim helper (pure-JVM cap/trim)")
        rpt.check("const val MAX_MESSAGES" in policy and "= 200" in policy,
                  f"{policy_rel}: pins MAX_MESSAGES = 200",
                  f"{policy_rel}: missing MAX_MESSAGES = 200 constant -- outbox message count cap is not pinned")
        rpt.check("const val MAX_MESSAGE_TEXT_CHARS" in policy and "= 4000" in policy,
                  f"{policy_rel}: pins MAX_MESSAGE_TEXT_CHARS = 4000",
                  f"{policy_rel}: missing MAX_MESSAGE_TEXT_CHARS = 4000 constant -- per-message text cap is not pinned")
        rpt.check("takeLast(" in policy,
                  f"{policy_rel}: keeps newest messages via takeLast (trims oldest on overflow)",
                  f"{policy_rel}: missing takeLast(...) -- outbox overflow must trim oldest messages, not newest")
        rpt.check(".take(textLimit)" in policy or ".take(maxTextChars)" in policy,
                  f"{policy_rel}: caps per-message text via take(textLimit)",
                  f"{policy_rel}: missing per-message text cap (take(textLimit)) -- oversized message text can bloat the outbox")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- OutboxPolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (outbox write cap unit tests)")
    else:
        for needle, label in (
                ("class OutboxPolicyTest", "OutboxPolicyTest class"),
                ("trim", "trim() coverage"),
                ("trimsOldest", "oldest-trim case"),
                ("capsPerMessageText", "per-message text cap case"),
                ("MAX_MESSAGES", "MAX_MESSAGES pin case"),
                ("MAX_MESSAGE_TEXT_CHARS", "MAX_MESSAGE_TEXT_CHARS pin case"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- outbox write-cap unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- OutboxPolicy tests must stay Android-free pure logic")

    for watched in (store_rel, policy_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (outbox write cap guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the outbox write-cap guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches outbox policy tests (outbox write cap guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the outbox write-cap guard would not run on test changes")


def check_corrupt_quarantine_logging_retention(rpt, root):
    """Task 122: corrupt-store quarantine is logged and corrupt siblings are pruned.

    OutboxStore/TriggerLog/InvocationStore/AgentSessionManager move a
    corrupt/oversized store to *.corrupt.<ts>; that used to be silent, and
    the siblings accumulated forever. Pin Log.w evidence at each site,
    the CorruptQuarantinePolicy wiring, the pure retention helper, and
    CorruptQuarantinePolicyTest needles.
    """
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    sites = [
        ("app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt",
         'Log.w("AgentSessionManager", "quarantined corrupt session '),
        ("app/src/main/java/com/sutliff/pocket/data/OutboxStore.kt",
         'Log.w(tag, "quarantined corrupt outbox '),
        ("app/src/main/java/com/sutliff/pocket/triggers/TriggerLog.kt",
         'Log.w(TAG, "quarantined corrupt trigger log '),
        ("app/src/main/java/com/sutliff/pocket/triggers/InvocationStore.kt",
         'Log.w(TAG, "quarantined corrupt invocation store '),
    ]
    for rel, needle in sites:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (corrupt-quarantine logging/retention guard)")
            continue
        rpt.check(needle in text,
                  f"{rel}: quarantineCorrupt logs Log.w evidence on corrupt/oversized store ({needle!r})",
                  f"{rel}: quarantineCorrupt missing Log.w evidence needle {needle!r} -- quarantined data loss is invisible")
        rpt.check(text.count("CorruptQuarantinePolicy.pruneCorruptSiblings(target)") == 1,
                  f"{rel}: wires CorruptQuarantinePolicy.pruneCorruptSiblings(target) into quarantineCorrupt",
                  f"{rel}: missing/duplicate CorruptQuarantinePolicy.pruneCorruptSiblings(target) -- corrupt siblings not pruned")
        rpt.check("import com.sutliff.pocket.data.CorruptQuarantinePolicy" in text or "import com.sutliff.pocket.data.*" in text or "package com.sutliff.pocket.data" in text[:200],
                  f"{rel}: imports CorruptQuarantinePolicy (explicit import, data.* wildcard, or same-package)",
                  f"{rel}: missing CorruptQuarantinePolicy import -- quarantine retention unwired")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (corrupt-quarantine logging/retention guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {rel} -- the corrupt-quarantine guard would not run on changes there")
    rel = "app/src/main/java/com/sutliff/pocket/data/CorruptQuarantinePolicy.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (corrupt-quarantine retention helper)")
    else:
        for needle, label in [
            ("const val MAX_CORRUPT_KEEP: Int = 5\n", "MAX_CORRUPT_KEEP pinned at 5"),
            ("fun corruptPrefix(baseName: String): String", "corruptPrefix builder"),
            ("if (!fileName.startsWith(prefix) || fileName.length <= prefix.length) return false", "sibling match rejects non-prefix and empty suffix"),
            ("val suffix = fileName.substring(prefix.length)", "sibling match extracts suffix"),
            ("return suffix.all { it.isDigit() }", "sibling match requires digits-only suffix (rejects .corrupt.123.bak)"),
            ("fun planPrune(files: Collection<File>, baseName: String", "pure planPrune decision"),
            ("sorted.drop(keep).sortedBy { it.name }", "plan drops oldest beyond keep, name-sorted"),
            ("fun pruneCorruptSiblings(target: File", "pruneCorruptSiblings helper"),
            ("c.isAtOrUnder(canonicalDir) && c.parentFile?.path == canonicalDir.path", "canonical direct-child confinement"),
        ]:
            rpt.check(needle in text,
                      f"{rel}: contains {label} ({needle!r})",
                      f"{rel}: missing {label} needle {needle!r} -- quarantine retention weakened")
        rpt.check("import android" not in text,
                  f"{rel}: pure JVM (no android imports) so host tests load it Android-free",
                  f"{rel}: references android imports -- CorruptQuarantinePolicy must stay pure JVM")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (corrupt-quarantine retention guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- the retention guard would not run on changes there")
    test_rel = "app/src/test/java/com/sutliff/pocket/data/CorruptQuarantinePolicyTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (corrupt-quarantine retention tests)")
    else:
        for needle, label in [
            ("class CorruptQuarantinePolicyTest", "test class"),
            ("planPruneKeepsNewestByMtime", "planPrune newest-kept case"),
            ("planPruneIgnoresNonMatchingFiles", "planPrune non-matching ignored case"),
            ("pruneCorruptSiblingsDeletesOnlyOldMatches", "filesystem prune case"),
        ]:
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: missing {label} needle {needle!r} -- retention cases not covered")
    readme = read_text(root, "README.md") or ""
    for needle in ("CorruptQuarantinePolicy.kt", "check_corrupt_quarantine_logging_retention", "(122)"):
        rpt.check(needle in readme,
                  f"README.md: documents corrupt-quarantine logging/retention ({needle!r})",
                  f"README.md: missing corrupt-quarantine logging/retention needle {needle!r}")


def check_stale_temp_prune(rpt, root):
    """Task 131: orphaned AtomicFileWrite temps are pruned with a pure-JVM policy.

    AtomicFileWrite.writeTextAtomic cleans its `<name>.tmp.<nano>` sibling in a
    finally block -- in-process only. A crash/SIGKILL mid-write (our proot
    first-launch OOM history) orphans temps forever (up to 4 MiB each in the
    sessions dir). tools/StaleTempPolicy.kt must keep the anchored temp-name
    shape (never `.corrupt.<ts>` or plain `.json`), the strict age cap
    (MAX_TEMP_AGE_MS = 1 h so concurrent instances' in-flight temps are safe),
    canonical direct-child confinement (re-checked before each delete), and be
    wired best-effort at the four store load paths. Pin wiring, helper
    structure, StaleTempPolicyTest cases, workflow watches, README docs.
    """
    rel = "app/src/main/java/com/sutliff/pocket/tools/StaleTempPolicy.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (stale-temp retention helper)")
    else:
        for needle, label in [
            ("const val MAX_TEMP_AGE_MS: Long = 60L * 60L * 1000L\n", "MAX_TEMP_AGE_MS pinned at 1 hour (newline-delimited value, not a substring of a larger cap)"),
            (r'Regex("^.+\\.tmp\\.\\d+$")', "anchored temp-name pattern `<base>.tmp.<digits>` (rejects .corrupt.<ts> and non-digit suffixes)"),
            ("fun isStaleTempName(name: String): Boolean", "pure name-shape decision"),
            ("fun isStaleTemp(", "pure staleness decision"),
            ("return nowMs - lastModified > maxAgeMs", "staleness requires age STRICTLY over cap"),
            ("fun planStaleTempDeletes(dir: File, nowMs: Long", "pure delete plan"),
            ("if (!dir.isDirectory) return emptyList()", "missing/non-dir yields empty plan"),
            ("fun pruneStaleTemps(dir: File?): Int", "best-effort prune entry point"),
            ("if (!f.isFile || !isCanonicalDirectChild(f, canonicalDir)) continue", "confinement re-checked immediately before each delete"),
            ("c.isAtOrUnder(canonicalDir) && c.parentFile?.path == canonicalDir.path", "canonical direct-child confinement"),
        ]:
            rpt.check(needle in text,
                      f"{rel}: contains {label} ({needle!r})",
                      f"{rel}: missing {label} needle {needle!r} -- stale-temp retention weakened")
        rpt.check("import android" not in text,
                  f"{rel}: pure JVM (no android imports) so host tests load it Android-free",
                  f"{rel}: references android imports -- StaleTempPolicy must stay pure JVM")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check(rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (stale-temp guard)",
              f".gitea/workflows/static-checks.yaml: missing {rel} watch -- orphaned temps could be un-wired without CI noticing")
    wiring = [
        ("app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt",
         "StaleTempPolicy.pruneStaleTemps(sessionsDir)"),
        ("app/src/main/java/com/sutliff/pocket/data/OutboxStore.kt",
         "StaleTempPolicy.pruneStaleTemps(file.parentFile)"),
        ("app/src/main/java/com/sutliff/pocket/triggers/TriggerLog.kt",
         "StaleTempPolicy.pruneStaleTemps(f.parentFile)"),
        ("app/src/main/java/com/sutliff/pocket/triggers/InvocationStore.kt",
         "StaleTempPolicy.pruneStaleTemps(f.parentFile)"),
    ]
    for store_rel, call in wiring:
        store = read_text(root, store_rel)
        if store is None:
            rpt.fail(f"{store_rel} MISSING (stale-temp wiring guard)")
            continue
        rpt.check(call in store,
                  f"{store_rel}: store load path calls {call}",
                  f"{store_rel}: no {call!r} call -- orphaned AtomicFileWrite temps never pruned here")
        rpt.check(store.count("StaleTempPolicy.pruneStaleTemps(") == 1,
                  f"{store_rel}: exactly one pruneStaleTemps call site (load path only)",
                  f"{store_rel}: pruneStaleTemps call count != 1 -- wiring duplicated or removed")
        rpt.check("import com.sutliff.pocket.tools.StaleTempPolicy" in store or "package com.sutliff.pocket.tools" in store[:200],
                  f"{store_rel}: imports StaleTempPolicy",
                  f"{store_rel}: missing StaleTempPolicy import -- prune call cannot resolve")
        rpt.check(store_rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {store_rel} (stale-temp wiring guard)",
                  f".gitea/workflows/static-checks.yaml: missing {store_rel} watch -- stale-temp wiring could regress unobserved")
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/StaleTempPolicyTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (stale-temp retention tests)")
    else:
        for needle, label in [
            ("class StaleTempPolicyTest", "test class"),
            ("fun capIsOneHour", "MAX_TEMP_AGE_MS cap-pin case"),
            ("fun tempNameShapeMatchesOnlyAtomicWriteTemps", "name-shape non-match case (.corrupt./.tmp.abc/plain.json)"),
            ("fun isStaleTempRequiresAgeStrictlyOverCap", "strict age-boundary case"),
            ("fun planListsOnlyStaleRegularDirectChildren", "plan keeps fresh/nested/non-matching untouched"),
            ("fun pruneStaleTempsDeletesOnlyStaleAndCounts", "filesystem prune + count case"),
            ("fun pruneStaleTempsHandlesMissingAndNullDir", "missing/null dir case"),
        ]:
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: missing {label} needle {needle!r} -- stale-temp cases not covered")
        rpt.check("import android" not in test,
                  f"{test_rel}: pure JVM (no android imports) -- runs under testDebugUnitTest without Robolectric",
                  f"{test_rel}: references android imports -- StaleTempPolicyTest must stay pure JVM")
    readme = read_text(root, "README.md") or ""
    # Tree-drawing prefix pins the architecture-tree line itself: the shipped
    # bullet also mentions `tools/StaleTempPolicy.kt`, so a filename-only
    # needle false-passes when the tree line is deleted (task 42 lesson).
    for needle in ("├── StaleTempPolicy.kt", "check_stale_temp_prune", "(131)"):
        rpt.check(needle in readme,
                  f"README.md: documents orphaned temp-file retention ({needle!r})",
                  f"README.md: missing stale-temp retention needle {needle!r}")


def check_atomic_store_writes(rpt, root):
    """On-disk JSON store writes must be atomic (tmp+rename via helper).

    OutboxStore already wrote tmp+rename, but AgentSessionManager
    saveSession(), TriggerLog.append() and InvocationStore.writeUnlocked()
    wrote the target file directly (file.writeText(json...)): a crash or
    process death mid-write tears the file, and the next bounded read
    quarantines it -- lost chat history / outbox / trigger evidence. All
    four stores now write via pure-JVM AtomicFileWrite.writeTextAtomic
    (unique System.nanoTime() temp sibling + renameTo with
    delete+rename fallback + temp cleanup in finally; unique temp names
    keep orphaned temps out of the session listing's .json filter, and
    make cross-instance AgentSessionManager saves safe). Negative
    needles are the direct-write forms at those sites. (Task 72.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    helper_rel = f"{pkg}/tools/AtomicFileWrite.kt"
    mgr_rel = f"{pkg}/agent/AgentSessionManager.kt"
    outbox_rel = f"{pkg}/data/OutboxStore.kt"
    tlog_rel = f"{pkg}/triggers/TriggerLog.kt"
    inv_rel = f"{pkg}/triggers/InvocationStore.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/AtomicFileWriteTest.kt"
    helper = read_text(root, helper_rel)
    mgr = read_text(root, mgr_rel)
    outbox = read_text(root, outbox_rel)
    tlog = read_text(root, tlog_rel)
    inv = read_text(root, inv_rel)
    test = read_text(root, test_rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""

    if helper is None:
        rpt.fail(f"{helper_rel} MISSING (atomic store-write guard)")
    else:
        rpt.check("object AtomicFileWrite" in helper and "fun writeTextAtomic(target: File, text: String)" in helper,
                  f"{helper_rel}: exposes pure AtomicFileWrite.writeTextAtomic(target, text) helper",
                  f"{helper_rel}: missing AtomicFileWrite.writeTextAtomic helper -- stores would hand-roll torn direct writes")
        rpt.check('target.name + ".tmp." + System.nanoTime()' in helper,
                  f"{helper_rel}: temp sibling name is unique per write (.tmp. + System.nanoTime())",
                  f"{helper_rel}: missing unique .tmp.<nanoTime> temp name -- concurrent/cross-instance writers would share one temp file")
        rpt.check("tmp.writeText(text)" in helper,
                  f"{helper_rel}: payload is written to the temp file first (tmp.writeText(text))",
                  f"{helper_rel}: missing tmp.writeText(text) -- payload must never be written straight to the target")
        rpt.check(helper.count("tmp.renameTo(target)") >= 2,
                  f"{helper_rel}: rename-over-target with delete+rename fallback (2 renameTo sites)",
                  f"{helper_rel}: fewer than 2 tmp.renameTo(target) sites -- atomic rename + replace-on-delete fallback not both present")
        rpt.check("target.delete()" in helper,
                  f"{helper_rel}: rename fallback deletes the old target before re-renaming",
                  f"{helper_rel}: missing target.delete() rename fallback -- replace-on-delete path gone")
        rpt.check("if (tmp.exists())" in helper and "tmp.delete()" in helper,
                  f"{helper_rel}: orphaned temp is cleaned up on failure (finally: tmp.exists() -> delete)",
                  f"{helper_rel}: missing temp cleanup -- a failed write would orphan .tmp files in the store dir")
        rpt.check("import android." not in helper and "import androidx." not in helper,
                  f"{helper_rel}: pure JVM (no android/androidx imports)",
                  f"{helper_rel}: references android/androidx -- AtomicFileWrite must stay Android-free pure logic")

    direct_write = ".writeText(json.encodeToString"
    sites = [
        (mgr_rel, mgr, "AtomicFileWrite.writeTextAtomic(file,"),
        (outbox_rel, outbox, "AtomicFileWrite.writeTextAtomic(file,"),
        (tlog_rel, tlog, "AtomicFileWrite.writeTextAtomic(f,"),
        (inv_rel, inv, "AtomicFileWrite.writeTextAtomic(f,"),
    ]
    for rel, text, needle in sites:
        if text is None:
            rpt.fail(f"{rel} MISSING (atomic store-write guard)")
        else:
            rpt.check(direct_write not in text,
                      f"{rel}: no direct torn write left ({direct_write!r} absent)",
                      f"{rel}: still contains {direct_write!r} -- a crash mid-write tears this store file into quarantine/data loss")
            rpt.check(needle in text,
                      f"{rel}: writes atomically via {needle}...)",
                      f"{rel}: missing {needle}...) -- store write is not routed through AtomicFileWrite")
    if outbox is not None:
        rpt.check('file.name + ".tmp"' not in outbox and "tmp.writeText(" not in outbox,
                  f"{outbox_rel}: hands the write to AtomicFileWrite (no hand-rolled fixed tmp.left)",
                  f"{outbox_rel}: still hand-rolls a fixed-name tmp file -- should use AtomicFileWrite.writeTextAtomic")

    # Task 117: fs_write overwrite must be atomic in BOTH implementations
    # (AndroidTools live tool + ToolRegistry FsWriteTool). Overwrite routes
    # through AtomicFileWrite.writeTextAtomic; append keeps the streaming
    # FileWriter(file, true) (never truncates; an atomic rewrite would need
    # an unbounded read first). Segment-scoped to the fs_write execute body
    # (anchored on the unique append-arg read); the truncating-var form is
    # forbidden file-wide (the only FileWriter sites in these files are
    # fs_write, grep-verified).
    for rel in (f"{pkg}/tools/AndroidTools.kt", f"{pkg}/tools/ToolRegistry.kt"):
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (fs_write atomic guard)")
        else:
            seg_start = text.find('val append = args["append"]')
            seg = text[seg_start:seg_start + 1500] if seg_start >= 0 else ""
            i_branch = seg.find("if (append)")
            i_append = seg.find("java.io.FileWriter(file, true)")
            i_atomic = seg.find("AtomicFileWrite.writeTextAtomic(file, content)")
            rpt.check(seg_start >= 0 and 0 <= i_branch < i_append < i_atomic,
                      f"{rel}: fs_write append branch (FileWriter(file, true)) then atomic overwrite (AtomicFileWrite.writeTextAtomic(file, content)) in order",
                      f"{rel}: fs_write segment missing/reordered append-then-atomic branches -- overwrite must route through AtomicFileWrite and append must keep FileWriter(file, true)")
            rpt.check("FileWriter(file, append)" not in text and text.count("java.io.FileWriter(") == 1,
                      f"{rel}: truncating FileWriter(file, append) form gone; exactly one streaming FileWriter (the append branch)",
                      f"{rel}: truncating fs_write writer restored -- overwrite would tear the workspace file on crash mid-write")
            rpt.check(f"'{rel}'" in wf,
                      f"static-checks.yaml: watches {rel}",
                      f"static-checks.yaml: missing watch for {rel} -- fs_write atomic regressions would not run this guard")
    rpt.check("fs_write overwrite is atomic (117)" in readme,
              "README.md: documents fs_write atomic overwrite (task 117)",
              "README.md: missing the fs_write atomic-overwrite (117) shipped bullet")

    for rel in (helper_rel, mgr_rel, outbox_rel, tlog_rel, inv_rel):
        rpt.check(f"'{rel}'" in wf,
                  f"static-checks.yaml: watches {rel}",
                  f"static-checks.yaml: missing watch for {rel} -- atomic-write regressions would not run this guard")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (atomic store-write tests)")
    else:
        rpt.check("class AtomicFileWriteTest" in test and "TemporaryFolder" in test,
                  f"{test_rel}: JUnit4 TemporaryFolder tests for AtomicFileWrite exist",
                  f"{test_rel}: missing AtomicFileWriteTest/TemporaryFolder -- atomic write behaviour is untested")
        rpt.check(test.count("AtomicFileWrite.writeTextAtomic(target,") >= 3,
                  f"{test_rel}: exercises writeTextAtomic on real files (>=3 cases)",
                  f"{test_rel}: fewer than 3 writeTextAtomic(target, cases -- create/overwrite/no-residue behaviour not covered")
        rpt.check("import android." not in test and "import androidx." not in test,
                  f"{test_rel}: pure JVM (no android/androidx imports)",
                  f"{test_rel}: references android/androidx -- atomic-write tests must stay Android-free")

    rpt.check("Store writes are likewise atomic (72)" in readme,
              "README.md: documents atomic store writes (AtomicFileWrite, task 72)",
              "README.md: missing the atomic store-writes (72) shipped bullet -- AtomicFileWrite wiring is undocumented")
    rpt.check("Atomic tmp+rename whole-file text write" in readme,
              "README.md: architecture tree names tools/AtomicFileWrite.kt",
              "README.md: architecture tree missing the AtomicFileWrite.kt line -- tree inventory drift")


def check_session_write_cap(rpt, root):
    """Session writes must be capped and corrupt/oversized reads quarantined.

    AgentSessionManager used to write sessions uncapped: a long conversation
    could grow session JSON past MAX_SESSION_BYTES (4 MiB), after which every
    read site silently returned null/skip (load/list/listArchived) or ignored
    the failure (archive/unarchive/pin/unpin) -- the oversized session became
    permanently inaccessible and the dead file was never preserved. The fix:
    SessionPolicy.trimToFit drops oldest messages (keeping the latest turn,
    messages.size >= 1) until the serialized JSON fits MAX_SESSION_BYTES and
    is wired into saveSession(); every read/decode failure in
    loadSession/listSessions/listArchivedSessions/archive/unarchive/pin/unpin
    quarantines the file to *.corrupt.<ts> (OutboxStore pattern). Pure-JVM
    trim helper + JUnit4 tests (no Android). Structural needles only.
    (Task 37.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    mgr_rel = f"{pkg}/agent/AgentSessionManager.kt"
    policy_rel = f"{pkg}/data/SessionPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/data/SessionPolicyTest.kt"
    mgr = read_text(root, mgr_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if mgr is None:
        rpt.fail(f"{mgr_rel} MISSING (session write cap guard)")
    else:
        rpt.check("SessionPolicy.trimToFit(" in mgr,
                  f"{mgr_rel}: save path caps via SessionPolicy.trimToFit(...)",
                  f"{mgr_rel}: missing SessionPolicy.trimToFit(...) wiring -- session writes are unbounded and can grow past MAX_SESSION_BYTES")
        rpt.check(mgr.count("quarantineCorrupt") >= 2,
                  f"{mgr_rel}: quarantines corrupt/oversized sessions on read (quarantineCorrupt defined + called)",
                  f"{mgr_rel}: quarantineCorrupt missing or never called -- an oversized/corrupt session would be silently skipped with no evidence preserved")
        rpt.check('".corrupt."' in mgr,
                  f"{mgr_rel}: quarantine renames to a .corrupt.<ts> sibling (preserves bad session)",
                  f"{mgr_rel}: missing \".corrupt.\" quarantine rename -- oversized/corrupt sessions are not preserved for inspection")
        rpt.check(mgr.count("quarantineCorrupt(") >= 6,
                  f"{mgr_rel}: every corrupt/oversized read site quarantines (load/list/listArchived/archive/unarchive/pin/unpin)",
                  f"{mgr_rel}: fewer than 6 quarantineCorrupt( call sites -- a read/decode failure path silently ignores an oversized/corrupt session (expected load/list/listArchived/archive/unarchive/pin/unpin)")
        rpt.check("catch (e: Exception) { null }" not in mgr and "/* ignore */" not in mgr,
                  f"{mgr_rel}: no silent-ignore left on corrupt/oversized session reads",
                  f"{mgr_rel}: still contains a silent-ignore catch (catch (e: Exception) {{ null }} or /* ignore */) -- oversized/corrupt sessions must be quarantined, not silently skipped")
        rpt.check("BoundedFileRead.readTextBounded(" in mgr,
                  f"{mgr_rel}: still reads via BoundedFileRead.readTextBounded (bounded load)",
                  f"{mgr_rel}: missing BoundedFileRead.readTextBounded read -- session load regressed to unbounded read")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (session write cap policy)")
    else:
        rpt.check("object SessionPolicy" in policy and "fun trimToFit(" in policy,
                  f"{policy_rel}: exposes pure SessionPolicy.trimToFit(...) helper",
                  f"{policy_rel}: missing SessionPolicy.trimToFit helper (pure-JVM cap/trim)")
        rpt.check("const val MAX_SESSION_BYTES" in policy and "= 4L * 1024L * 1024L" in policy,
                  f"{policy_rel}: pins MAX_SESSION_BYTES = 4L * 1024L * 1024L",
                  f"{policy_rel}: missing MAX_SESSION_BYTES = 4L * 1024L * 1024L constant -- session size cap is not pinned")
        rpt.check("messages.drop(1)" in policy,
                  f"{policy_rel}: drops oldest messages via drop(1) (keeps newest)",
                  f"{policy_rel}: missing drop(1) oldest-trim -- session overflow must drop oldest messages, not newest")
        rpt.check("messages.size > 1" in policy,
                  f"{policy_rel}: always keeps the latest message (messages.size > 1 loop guard)",
                  f"{policy_rel}: missing messages.size > 1 guard -- trimming must keep at least the latest turn")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- SessionPolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (session write cap unit tests)")
    else:
        for needle, label in (
                ("class SessionPolicyTest", "SessionPolicyTest class"),
                ("trimToFit", "trimToFit() coverage"),
                ("trimsOldest", "oldest-trim case"),
                ("keepsAtLeast", "keeps-latest case"),
                ("MAX_SESSION_BYTES", "MAX_SESSION_BYTES pin case"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- session write-cap unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- SessionPolicy tests must stay Android-free pure logic")

    for watched in (policy_rel, mgr_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (session write cap guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the session write-cap guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches session policy tests (session write cap guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the session write-cap guard would not run on test changes")

def check_session_list_bound(rpt, root):
    """Session listing must decode only the newest N session files per call.

    listSessions/listArchivedSessions used to decode EVERY session .json
    (each up to MAX_SESSION_BYTES) on every call, and ChatScreen calls them
    repeatedly per resume (drawer refresh, latest-pick fallback,
    auto-archive sweep); nothing prunes retained sessions, so resume cost
    grew without bound. Fix: pure-JVM SessionPolicy.selectNewestByMtime
    selects at most MAX_SESSION_FILES_PER_LIST newest .json files by mtime
    (name tie-break), AgentSessionManager.decodeListedSessions decodes only
    those (quarantining failures as before) and both list functions filter
    archived/active from that shared window. No file is deleted by listing;
    older sessions stay loadable by id. Structural needles only. (Task 71.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    mgr_rel = f"{pkg}/agent/AgentSessionManager.kt"
    policy_rel = f"{pkg}/data/SessionPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/data/SessionPolicyTest.kt"
    mgr = read_text(root, mgr_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if mgr is None:
        rpt.fail(f"{mgr_rel} MISSING (session list bound guard)")
    else:
        rpt.check("SessionPolicy.selectNewestByMtime(" in mgr,
                  f"{mgr_rel}: listing decodes via SessionPolicy.selectNewestByMtime(...) (bounded window)",
                  f"{mgr_rel}: missing SessionPolicy.selectNewestByMtime(...) wiring -- session listing decodes every session file again")
        rpt.check(mgr.count("decodeListedSessions()") >= 2,
                  f"{mgr_rel}: both list functions share the bounded decodeListedSessions() helper",
                  f"{mgr_rel}: fewer than 2 decodeListedSessions() calls -- a list function bypasses the bounded listing window")
        rpt.check('.filter { it.extension == "json" }' not in mgr,
                  f"{mgr_rel}: no unbounded decode-every-.json listing path left (selection owned by SessionPolicy)",
                  f"{mgr_rel}: still selects session files inline -- listing must route through SessionPolicy.selectNewestByMtime so the newest-N bound applies")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (session list bound policy)")
    else:
        rpt.check("const val MAX_SESSION_FILES_PER_LIST" in policy and "= 50\n" in policy,
                  f"{policy_rel}: pins MAX_SESSION_FILES_PER_LIST = 50 (newline-delimited)",
                  f"{policy_rel}: missing MAX_SESSION_FILES_PER_LIST = 50 declaration -- per-list decode bound is not pinned")
        rpt.check("fun selectNewestByMtime(" in policy,
                  f"{policy_rel}: exposes pure SessionPolicy.selectNewestByMtime(...) selector",
                  f"{policy_rel}: missing selectNewestByMtime selector -- session listing has no bounded newest-N selection")
        rpt.check("lastModified()" in policy and "thenBy { it.name }" in policy,
                  f"{policy_rel}: selects newest-first by mtime with deterministic name tie-break",
                  f"{policy_rel}: selector does not order by lastModified()/name -- newest-first selection regressed")
        rpt.check(".take(maxFiles.coerceAtLeast(0))" in policy,
                  f"{policy_rel}: caps selection via take(maxFiles.coerceAtLeast(0))",
                  f"{policy_rel}: missing take(maxFiles.coerceAtLeast(0)) cap -- selector can return an unbounded file list")
        rpt.check('it.isFile && it.extension == "json"' in policy,
                  f"{policy_rel}: only regular .json session files are selectable",
                  f"{policy_rel}: missing isFile/.json selector filter -- directories or quarantined siblings could enter the listing window")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- SessionPolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (session list bound unit tests)")
    else:
        for needle, label in (
                ("selectNewestByMtimeReturnsNewestFirstUnderCap", "newest-first under-cap case"),
                ("selectNewestByMtimeCapsAtNewestFiles", "newest-N cap case"),
                ("selectNewestByMtimeIgnoresNonSessionFiles", "non-session files ignored case"),
                ("selectNewestByMtimeNullAndEmptyAreEmpty", "null/empty case"),
                ("defaultMaxSessionFilesPerListIsPinned", "MAX_SESSION_FILES_PER_LIST pin case"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- session-list-bound unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- SessionPolicy tests must stay Android-free pure logic")

    for watched in (policy_rel, mgr_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (session list bound guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the session list bound guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches session policy tests (session list bound guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the session list bound guard would not run on test changes")
    if readme is not None:
        rpt.check("MAX_SESSION_FILES_PER_LIST" in readme and "selectNewestByMtime" in readme and "loadable by id" in readme,
                  "README.md: documents bounded session-list parsing (newest-window selector, loadable by id)",
                  "README.md: missing bounded session-list documentation (MAX_SESSION_FILES_PER_LIST / selectNewestByMtime / loadable by id) -- shipped behaviour is undocumented")


def check_bounded_fs_list(rpt, root):
    """fs_list output in both implementations must be capped (no unbounded join).

    AndroidTools fs_list and ToolRegistry FsListTool used to join every
    entry from listFiles() into one string, so a directory with thousands
    of files flooded the agent context/memory -- same unbounded-materialisation
    class as the subprocess/web/file reads capped elsewhere. Fix: pure-JVM
    FsListPolicy.formatEntries caps entries (MAX_FS_LIST_ENTRIES) and chars
    (MAX_FS_LIST_CHARS), keeps the first entries in the original DIR/FILE +
    size format, and appends a truncation marker with the total count; null/
    empty listings keep the historical (empty) result. Structural needles only.
    (Task 41.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    android_rel = f"{pkg}/tools/AndroidTools.kt"
    registry_rel = f"{pkg}/tools/ToolRegistry.kt"
    policy_rel = f"{pkg}/tools/FsListPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/FsListPolicyTest.kt"
    android_text = read_text(root, android_rel)
    registry = read_text(root, registry_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    for rel, text in ((android_rel, android_text), (registry_rel, registry)):
        if text is None:
            rpt.fail(f"{rel} MISSING (bounded fs_list guard)")
        else:
            rpt.check("FsListPolicy.formatEntries(dir.listFiles())" in text,
                      f"{rel}: fs_list routes through FsListPolicy.formatEntries (bounded)",
                      f"{rel}: missing FsListPolicy.formatEntries(dir.listFiles()) wiring -- fs_list is unbounded again")
            rpt.check("dir.listFiles()?.joinToString" not in text,
                      f"{rel}: no uncapped listFiles join (raw joinToString forbidden)",
                      f"{rel}: still contains dir.listFiles()?.joinToString -- unbounded fs_list materialisation regressed")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (bounded fs_list policy)")
    else:
        rpt.check("object FsListPolicy" in policy and "fun formatEntries(" in policy,
                  f"{policy_rel}: exposes pure FsListPolicy.formatEntries(...) helper",
                  f"{policy_rel}: missing FsListPolicy.formatEntries helper")
        rpt.check("const val MAX_FS_LIST_ENTRIES: Int = 500\n" in policy,
                  f"{policy_rel}: pins MAX_FS_LIST_ENTRIES = 500",
                  f"{policy_rel}: missing MAX_FS_LIST_ENTRIES = 500 constant -- fs_list entry cap is not pinned")
        rpt.check("const val MAX_FS_LIST_CHARS: Int = 12_000\n" in policy,
                  f"{policy_rel}: pins MAX_FS_LIST_CHARS = 12_000",
                  f"{policy_rel}: missing MAX_FS_LIST_CHARS = 12_000 constant -- fs_list char cap is not pinned")
        rpt.check("shown >= entryCap" in policy,
                  f"{policy_rel}: stops collecting at the entry cap (shown >= entryCap)",
                  f"{policy_rel}: missing shown >= entryCap stop -- fs_list entries are not capped")
        rpt.check("nextLength > charCap" in policy,
                  f"{policy_rel}: stops collecting at the char cap (nextLength > charCap)",
                  f"{policy_rel}: missing nextLength > charCap stop -- fs_list chars are not capped")
        rpt.check("files.isNullOrEmpty()" in policy and '"(empty)"' in policy,
                  f"{policy_rel}: null/empty listings keep the historical (empty) result",
                  f"{policy_rel}: missing (empty) semantics for null/empty listings")
        rpt.check("fs_list truncated: showing first " in policy,
                  f"{policy_rel}: truncation marker names shown/total counts",
                  f"{policy_rel}: missing fs_list truncated marker -- truncation would be silent")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- FsListPolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (bounded fs_list unit tests)")
    else:
        for needle, label in (
                ("class FsListPolicyTest", "FsListPolicyTest class"),
                ("nullListingIsEmpty", "null listing (empty) case"),
                ("overEntryCapKeepsFirstWithTruncationMarkerAndTotal", "over-cap marker+total case"),
                ("charCapTruncatesWithMarker", "char-cap case"),
                ("MAX_FS_LIST_ENTRIES", "entry-cap pin case"),
                ("MAX_FS_LIST_CHARS", "char-cap pin case"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- bounded fs_list unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- FsListPolicy tests must stay Android-free pure logic")

    for watched in (policy_rel, android_rel, registry_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded fs_list guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded fs_list guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches fs_list policy tests (bounded fs_list guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the bounded fs_list guard would not run on test changes")


def check_bounded_contacts(rpt, root):
    """ContactsTool cursor iteration + output must be bounded (no unbounded loop/join).

    ContactsTool used to iterate the whole contacts cursor with no limit
    and join every matching row, so a broad %query% search returned every
    contact into the agent context/memory -- same unbounded-materialisation
    class as fs_list (task 41). Fix: pure-JVM ContactsPolicy resolves the
    limit arg (default DEFAULT_CONTACTS, clamped 1..MAX_CONTACTS); the
    cursor loop breaks (truncated = true) as soon as results reach the
    limit and one more row exists, without reading that peeked row; output
    goes through ContactsPolicy.format (char cap + marker). Segment-scoped
    to class ContactsTool so other tools' joins/loops do not false-fire.
    Structural needles only. (Task 42.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    android_rel = f"{pkg}/tools/AndroidTools.kt"
    policy_rel = f"{pkg}/tools/ContactsPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/ContactsPolicyTest.kt"
    android_text = read_text(root, android_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if android_text is None:
        rpt.fail(f"{android_rel} MISSING (bounded contacts guard)")
    else:
        a = android_text.find("class ContactsTool")
        b = android_text.find("class DeviceInfoTool", a + 1) if a >= 0 else -1
        seg = android_text[a:b] if 0 <= a < b else ""
        rpt.check(bool(seg),
                  f"{android_rel}: ContactsTool segment found (bounded contacts guard)",
                  f"{android_rel}: ContactsTool segment missing -- bounded contacts guard cannot scope")
        for needle, label in (
                ('putJsonObject("limit")', "limit arg declared in tool parameters"),
                ("ContactsPolicy.resolveLimit(args[\"limit\"]?.toIntOrNull())", "limit resolved via ContactsPolicy.resolveLimit (bounded cursor)"),
                ("results.size >= limit", "cursor loop hard-breaks at the limit (peek row)"),
                ("truncated = true", "peek sets truncated for the marker"),
                ("ContactsPolicy.format(results, truncated)", "output formats via ContactsPolicy.format (bounded)"),
        ):
            rpt.check(needle in seg,
                      f"{android_rel}: ContactsTool -- {label}",
                      f"{android_rel}: ContactsTool missing {needle!r} -- {label} regressed, contacts output may be unbounded again")
        rpt.check("break" in seg,
                  f"{android_rel}: ContactsTool cursor loop breaks at the limit",
                  f"{android_rel}: ContactsTool cursor loop has no break -- unbounded while(moveToNext()) regressed")
        rpt.check("results.joinToString" not in seg,
                  f"{android_rel}: ContactsTool has no uncapped results join",
                  f"{android_rel}: ContactsTool still contains results.joinToString -- unbounded contacts materialisation regressed")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (bounded contacts policy)")
    else:
        rpt.check("object ContactsPolicy" in policy and "fun format(" in policy and "fun resolveLimit(" in policy,
                  f"{policy_rel}: exposes pure ContactsPolicy.format/resolveLimit helpers",
                  f"{policy_rel}: missing ContactsPolicy format/resolveLimit helpers")
        for needle, label in (
                ("const val MAX_CONTACTS: Int = 100\n", "MAX_CONTACTS = 100"),
                ("const val DEFAULT_CONTACTS: Int = 50\n", "DEFAULT_CONTACTS = 50"),
                ("const val MAX_CONTACTS_CHARS: Int = 12_000\n", "MAX_CONTACTS_CHARS = 12_000"),
                ("coerceIn(1, MAX_CONTACTS)", "resolveLimit clamps to 1..MAX_CONTACTS"),
                ("nextLength > charCap", "format stops at the char cap (nextLength > charCap)"),
                ("contacts truncated: showing first ", "truncation marker names the shown count"),
        ):
            rpt.check(needle in policy,
                      f"{policy_rel}: {label}",
                      f"{policy_rel}: missing {needle!r} -- {label} regressed")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- ContactsPolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (bounded contacts unit tests)")
    else:
        for needle, label in (
                ("class ContactsPolicyTest", "ContactsPolicyTest class"),
                ("resolveLimitDefaultsAndClamps", "limit default/clamp case"),
                ("formatUnderLimitHasNoMarker", "under-limit no-marker case"),
                ("formatTruncatedFlagAppendsMarkerWithShownCount", "truncated marker case"),
                ("formatCharCapTruncatesWithMarker", "char-cap case"),
                ("formatEmptyIsEmpty", "empty case"),
                ("MAX_CONTACTS", "MAX_CONTACTS pin case"),
                ("DEFAULT_CONTACTS", "DEFAULT_CONTACTS pin case"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- bounded contacts unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- ContactsPolicy tests must stay Android-free pure logic")

    if readme is None:
        rpt.fail("README.md MISSING (bounded contacts guard)")
    else:
        rpt.check("ContactsPolicy" in readme and "contacts truncated" not in readme.lower() or "ContactsPolicy" in readme,
                  "README.md: documents bounded contacts output (ContactsPolicy)",
                  "README.md: does not document bounded contacts output (ContactsPolicy) -- docs drift from the contacts cap")
        rpt.check("ContactsPolicy.kt" in readme and "# Bounded contacts" in readme,
                  "README.md: architecture tree names ContactsPolicy.kt",
                  "README.md: architecture tree does not name ContactsPolicy.kt -- new main source file is undocumented")

    for watched in (policy_rel, android_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded contacts guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded contacts guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches contacts policy tests (bounded contacts guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the bounded contacts guard would not run on test changes")


def check_bounded_directory_size_walk(rpt, root):
    """Workspace-size walks in disk info + health must be entry-capped.

    Both `disk info` and the `health` tool used to sum file lengths by
    walking the entire workspace tree, so an agent-created huge tree
    (clones, node_modules, caches under /workspace) hung the tool thread
    traversing every entry before returning one number -- the traversal
    twin of the unbounded joins/reads capped elsewhere. Fix: pure-JVM
    DirectorySizePolicy.sizeOf caps visited entries at MAX_WALK_ENTRIES
    (directories included), sums exactly when the walk completes, and
    sets truncated at the cap so sizeText renders an explicit lower
    bound instead of a silently partial total; missing roots report 0.
    Structural needles only. (Task 70.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    android_rel = f"{pkg}/tools/AndroidTools.kt"
    policy_rel = f"{pkg}/tools/DirectorySizePolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/DirectorySizePolicyTest.kt"
    android_text = read_text(root, android_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if android_text is None:
        rpt.fail(f"{android_rel} MISSING (bounded directory-size guard)")
    else:
        rpt.check("walkTopDown" not in android_text,
                  f"{android_rel}: no raw recursive size walk (walkTopDown forbidden; DirectorySizePolicy owns traversal)",
                  f"{android_rel}: still contains walkTopDown -- unbounded workspace-size traversal regressed (route through DirectorySizePolicy)")
        rpt.check(android_text.count("DirectorySizePolicy.sizeText(") >= 2,
                  f"{android_rel}: both size sites route through DirectorySizePolicy.sizeText (bounded)",
                  f"{android_rel}: fewer than 2 DirectorySizePolicy.sizeText( sites -- a workspace-size walk is unbounded again")
        for needle, label in (
                ("DirectorySizePolicy.sizeText(workspaceHost)", "disk info size wired via DirectorySizePolicy"),
                ("DirectorySizePolicy.sizeText(workspace)", "health size wired via DirectorySizePolicy"),
        ):
            rpt.check(needle in android_text,
                      f"{android_rel}: {label}",
                      f"{android_rel}: missing {needle!r} -- {label} regressed")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (bounded directory-size policy)")
    else:
        rpt.check("object DirectorySizePolicy" in policy and "fun sizeOf(" in policy and "fun sizeText(" in policy and "data class SizeResult" in policy,
                  f"{policy_rel}: exposes pure DirectorySizePolicy.sizeOf/sizeText/SizeResult helpers",
                  f"{policy_rel}: missing DirectorySizePolicy sizeOf/sizeText/SizeResult helpers")
        for needle, label in (
                ("const val MAX_WALK_ENTRIES: Int = 10_000\n", "MAX_WALK_ENTRIES = 10_000"),
                ("seen >= entryCap", "walker stops at the entry cap (seen >= entryCap)"),
                ("truncated = true", "cap-crossing sets the truncated flag"),
                ("bytes += entry.length()", "walker sums file lengths (bytes += entry.length())"),
                ("(truncated after ", "truncated sizes render an explicit lower-bound marker"),
                ("root == null || !root.exists()", "missing/null roots report zero"),
        ):
            rpt.check(needle in policy,
                      f"{policy_rel}: {label}",
                      f"{policy_rel}: missing {needle!r} -- {label} regressed")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- DirectorySizePolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (bounded directory-size unit tests)")
    else:
        for needle, label in (
                ("class DirectorySizePolicyTest", "DirectorySizePolicyTest class"),
                ("missingRootIsZeroNotTruncated", "missing-root case"),
                ("emptyDirIsZeroNotTruncated", "empty-dir case"),
                ("underCapSumsAllFilesExactly", "under-cap exact-sum case"),
                ("exactlyAtCapIsCompleteNotTruncated", "exactly-at-cap case"),
                ("overCapTruncatesWithPartialBytesAndMarker", "over-cap marker+partial case"),
                ("overCapNestedChainDoesNotReachDeepFile", "nested over-cap case"),
                ("zeroAndNegativeCapsTruncateNonemptyTree", "zero/negative cap case"),
                ("capConstantPinned", "cap pin case"),
                ("MAX_WALK_ENTRIES", "entry-cap pin reference"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- bounded directory-size unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- DirectorySizePolicy tests must stay Android-free pure logic")

    if readme is None:
        rpt.fail("README.md MISSING (bounded directory-size guard)")
    else:
        rpt.check("DirectorySizePolicy" in readme and "MAX_WALK_ENTRIES" in readme,
                  "README.md: documents bounded workspace-size walks (DirectorySizePolicy, MAX_WALK_ENTRIES)",
                  "README.md: does not document bounded workspace-size walks -- docs drift from the walk cap")
        rpt.check("DirectorySizePolicy.kt" in readme and "# Bounded workspace-size" in readme,
                  "README.md: architecture tree names DirectorySizePolicy.kt",
                  "README.md: architecture tree does not name DirectorySizePolicy.kt -- new main source file is undocumented")

    for watched in (policy_rel, android_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded directory-size guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded directory-size guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches directory-size policy tests (bounded directory-size guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the bounded directory-size guard would not run on test changes")


def check_bounded_clipboard_sms(rpt, root):
    """ClipboardTool and SmsReadTool output must be char-capped (no unbounded echo/join).

    ClipboardTool.get returned the clip text verbatim and set echoed the
    full text, while SmsReadTool joined all message bodies into one string
    with only a count limit (sms_inbox delegates to it) -- a large
    clipboard or SMS thread can flood agent context/memory. Fix: pure-JVM
    ToolTextPolicy.cap (MAX_TOOL_TEXT_CHARS = 12_000, truncation marker)
    caps the returned clip text, the set echo (the full text is still
    written to the system clipboard), and the joined SMS output.
    Segment-scoped to each tool. Structural needles only. (Task 43.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    android_rel = f"{pkg}/tools/AndroidTools.kt"
    policy_rel = f"{pkg}/tools/ToolTextPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/ToolTextPolicyTest.kt"
    android_text = read_text(root, android_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if android_text is None:
        rpt.fail(f"{android_rel} MISSING (bounded clipboard/sms guard)")
    else:
        # ClipboardTool segment
        a = android_text.find("class ClipboardTool")
        b = android_text.find("class VibrateTool", a + 1) if a >= 0 else -1
        seg = android_text[a:b] if 0 <= a < b else ""
        rpt.check(bool(seg),
                  f"{android_rel}: ClipboardTool segment found (bounded clipboard/sms guard)",
                  f"{android_rel}: ClipboardTool segment missing -- bounded clipboard/sms guard cannot scope")
        rpt.check("val raw = clip.getItemAt(0).text?.toString()" in seg,
                  f"{android_rel}: ClipboardTool.get captures clip text before capping",
                  f"{android_rel}: ClipboardTool.get no longer captures clip text as raw -- cap wiring regressed")
        rpt.check("ToolTextPolicy.cap(raw)" in seg,
                  f"{android_rel}: ClipboardTool.get caps clip text via ToolTextPolicy.cap(raw)",
                  f"{android_rel}: ClipboardTool.get missing ToolTextPolicy.cap(raw) -- verbatim clipboard text can flood agent context")
        rpt.check("ToolTextPolicy.cap(text)" in seg,
                  f"{android_rel}: ClipboardTool.set echoes capped text via ToolTextPolicy.cap(text)",
                  f"{android_rel}: ClipboardTool.set missing ToolTextPolicy.cap(text) -- full-text echo can flood agent context")
        rpt.check('"Clipboard set: $text"' not in seg,
                  f"{android_rel}: ClipboardTool.set has no uncapped full-text echo",
                  f"{android_rel}: ClipboardTool.set still echoes uncapped full text -- context-flood regressed")
        rpt.check('ClipData.newPlainText("agent", text)' in seg,
                  f"{android_rel}: ClipboardTool.set still writes the full text to the system clipboard",
                  f"{android_rel}: ClipboardTool.set no longer writes the full text to the system clipboard -- cap must only apply to the echo")

        # SmsReadTool segment
        a = android_text.find("class SmsReadTool")
        b = android_text.find("class SmsInboxTool", a + 1) if a >= 0 else -1
        seg = android_text[a:b] if 0 <= a < b else ""
        rpt.check(bool(seg),
                  f"{android_rel}: SmsReadTool segment found (bounded clipboard/sms guard)",
                  f"{android_rel}: SmsReadTool segment missing -- bounded clipboard/sms guard cannot scope")
        rpt.check('ToolTextPolicy.cap(results.joinToString("\\n"))' in seg,
                  f"{android_rel}: SmsReadTool caps joined output via ToolTextPolicy.cap(results.joinToString)",
                  f"{android_rel}: SmsReadTool missing ToolTextPolicy.cap(results.joinToString) -- uncapped SMS body join regressed")
        rpt.check('results.joinToString("\\n")\n        } catch' not in seg,
                  f"{android_rel}: SmsReadTool does not return an uncapped join",
                  f"{android_rel}: SmsReadTool still returns an uncapped results.joinToString -- SMS body flood regressed")
        rpt.check("coerceIn(1, 100)" in seg,
                  f"{android_rel}: SmsReadTool keeps the count limit (coerceIn(1, 100))",
                  f"{android_rel}: SmsReadTool lost the count limit -- message-count bound regressed")

        # SmsInboxTool delegates (inherits cap)
        a = android_text.find("class SmsInboxTool")
        b = android_text.find("class ContactsTool", a + 1) if a >= 0 else -1
        seg = android_text[a:b] if 0 <= a < b else ""
        rpt.check("SmsReadTool().execute(" in seg,
                  f"{android_rel}: SmsInboxTool delegates to SmsReadTool (inherits bounded output)",
                  f"{android_rel}: SmsInboxTool no longer delegates to SmsReadTool -- bounded-output inheritance lost")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (bounded clipboard/sms policy)")
    else:
        rpt.check("object ToolTextPolicy" in policy and "fun cap(" in policy,
                  f"{policy_rel}: exposes pure ToolTextPolicy.cap helper",
                  f"{policy_rel}: missing ToolTextPolicy.cap helper")
        for needle, label in (
                ("const val MAX_TOOL_TEXT_CHARS: Int = 12_000\n", "MAX_TOOL_TEXT_CHARS = 12_000"),
                ("const val TRUNCATED_MARKER: String = \"\\n...[text truncated]\"\n", "TRUNCATED_MARKER constant"),
                ("text.take(limit)", "cap takes the bounded prefix"),
                ("coerceAtLeast(0)", "negative maxChars clamped to 0"),
        ):
            rpt.check(needle in policy,
                      f"{policy_rel}: {label}",
                      f"{policy_rel}: missing {needle!r} -- {label} regressed")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- ToolTextPolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (bounded clipboard/sms unit tests)")
    else:
        for needle, label in (
                ("class ToolTextPolicyTest", "ToolTextPolicyTest class"),
                ("capUnderLimitReturnsUnchanged", "under-limit case"),
                ("capExactlyAtLimitReturnsUnchanged", "exact-limit case"),
                ("capOverLimitTruncatesAndAppendsMarker", "over-limit truncation case"),
                ("capNegativeLimitTreatedAsZero", "negative-limit case"),
                ("capEmptyString", "empty-string case"),
                ("capDefaultLimitPinsTwelveThousand", "default 12_000 limit pin case"),
                ("12_000", "12_000 literal pinned in test"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- clipboard/SMS cap unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- ToolTextPolicy tests must stay Android-free pure logic")

    if readme is None:
        rpt.fail("README.md MISSING (bounded clipboard/sms guard)")
    else:
        rpt.check("ToolTextPolicy.kt" in readme and "Bounded clipboard and SMS tool output" in readme,
                  "README.md: documents bounded clipboard/SMS output (ToolTextPolicy)",
                  "README.md: missing bounded clipboard/SMS ToolTextPolicy documentation -- docs drift from the cap")
        rpt.check("clipboard get" in readme and "sms_inbox" in readme and "ToolTextPolicyTest.kt" in readme,
                  "README.md: names clipboard/sms_inbox and ToolTextPolicyTest.kt",
                  "README.md: missing clipboard/sms_inbox/ToolTextPolicyTest.kt mention -- docs drift")

    for watched in (policy_rel, android_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded clipboard/sms guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded clipboard/sms guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches clipboard/SMS policy tests (bounded clipboard/sms guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the bounded clipboard/sms guard would not run on test changes")


def check_bounded_disk_serve_list(rpt, root):
    """disk list and serve list output must be char-capped (no unbounded join).

    Both joined every entry into one string with no size cap (serve lines
    carry the full command line), so a huge /disks directory or many
    supervised processes can flood agent context/memory. Fix:
    ToolTextPolicy.cap() (MAX_TOOL_TEXT_CHARS = 12_000, truncation marker)
    wraps both joins; empty-list messages and per-line formats unchanged.
    Segment-scoped to each tool. Structural needles only. (Task 73.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    android_rel = f"{pkg}/tools/AndroidTools.kt"
    policy_rel = f"{pkg}/tools/ToolTextPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/ToolTextPolicyTest.kt"
    android_text = read_text(root, android_rel)
    policy = read_text(root, policy_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if android_text is None:
        rpt.fail(f"{android_rel} MISSING (bounded disk/serve list guard)")
    else:
        # disk tool segment (list action)
        a = android_text.find('override val name = "disk"')
        b = android_text.find("// Background process / serve tool", a + 1) if a >= 0 else -1
        seg = android_text[a:b] if 0 <= a < b else ""
        rpt.check(bool(seg),
                  f"{android_rel}: disk tool segment found (bounded disk/serve list guard)",
                  f"{android_rel}: disk tool segment missing -- bounded disk/serve list guard cannot scope")
        rpt.check('ToolTextPolicy.cap(files.joinToString("\\n")' in seg,
                  f"{android_rel}: disk list caps joined output via ToolTextPolicy.cap(files.joinToString)",
                  f"{android_rel}: disk list missing ToolTextPolicy.cap(files.joinToString) -- uncapped disk join regressed")
        rpt.check("else files.joinToString" not in seg,
                  f"{android_rel}: disk list does not return an uncapped join",
                  f"{android_rel}: disk list still returns an uncapped files.joinToString -- context-flood regressed")
        rpt.check('"No virtual disks in /disks. Use action=create or action=export."' in seg,
                  f"{android_rel}: disk list keeps the empty-disks message",
                  f"{android_rel}: disk list lost the empty-disks message -- list semantics regressed")
        rpt.check('"$kind ${f.name} (${f.length()} bytes)"' in seg,
                  f"{android_rel}: disk list keeps the DIR/FILE + size per-line format",
                  f"{android_rel}: disk list lost the per-line format -- list output shape regressed")

        # serve tool segment (list action)
        a = android_text.find('override val name = "serve"')
        b = android_text.find("// Android service tools", a + 1) if a >= 0 else -1
        seg = android_text[a:b] if 0 <= a < b else ""
        rpt.check(bool(seg),
                  f"{android_rel}: serve tool segment found (bounded disk/serve list guard)",
                  f"{android_rel}: serve tool segment missing -- bounded disk/serve list guard cannot scope")
        rpt.check('ToolTextPolicy.cap(items.joinToString("\\n")' in seg,
                  f"{android_rel}: serve list caps joined output via ToolTextPolicy.cap(items.joinToString)",
                  f"{android_rel}: serve list missing ToolTextPolicy.cap(items.joinToString) -- uncapped serve join regressed")
        rpt.check("else items.joinToString" not in seg,
                  f"{android_rel}: serve list does not return an uncapped join",
                  f"{android_rel}: serve list still returns an uncapped items.joinToString -- context-flood regressed")
        rpt.check('"No supervised processes."' in seg,
                  f"{android_rel}: serve list keeps the no-processes message",
                  f"{android_rel}: serve list lost the no-processes message -- list semantics regressed")
        rpt.check("cmd=${m.command} log=${m.logPath}" in seg,
                  f"{android_rel}: serve list keeps the id/name/pid/cmd/log per-line format",
                  f"{android_rel}: serve list lost the per-line format -- list output shape regressed")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (bounded disk/serve list guard)")
    else:
        rpt.check("object ToolTextPolicy" in policy and "fun cap(" in policy,
                  f"{policy_rel}: exposes pure ToolTextPolicy.cap helper",
                  f"{policy_rel}: missing ToolTextPolicy.cap helper")
        rpt.check("const val MAX_TOOL_TEXT_CHARS: Int = 12_000\n" in policy,
                  f"{policy_rel}: MAX_TOOL_TEXT_CHARS = 12_000",
                  f"{policy_rel}: MAX_TOOL_TEXT_CHARS no longer 12_000 -- disk/serve cap regressed")

    if readme is None:
        rpt.fail("README.md MISSING (bounded disk/serve list guard)")
    else:
        rpt.check("Bounded disk/serve list output" in readme and "ToolTextPolicy.kt" in readme,
                  "README.md: documents bounded disk/serve list output (ToolTextPolicy)",
                  "README.md: missing bounded disk/serve list ToolTextPolicy documentation -- docs drift from the cap")
        rpt.check("deliberately not capped" not in readme,
                  "README.md: no stale deliberately-not-capped claim for disk/serve lists",
                  "README.md: still claims disk/serve lists are deliberately not capped -- stale docs regressed")

    for watched in (policy_rel, android_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded disk/serve list guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded disk/serve list guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches disk/serve cap policy tests (bounded disk/serve list guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the bounded disk/serve list guard would not run on test changes")


def check_bounded_wifi_invocations(rpt, root):
    """Wifi scan and invocations list output must be char-capped (no unbounded join).

    WifiTool.scan joined every scan result into one string with no size cap,
    and the invocations list tool joined all selected records (each with
    event/result previews) into one string with only a count limit — dense
    Wi-Fi environments or long invocation histories can flood agent
    context/memory. Fix: ToolTextPolicy.cap() (MAX_TOOL_TEXT_CHARS = 12_000,
    truncation marker) caps both joined outputs. Segment-scoped. Structural
    needles only. (Task 44.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    android_rel = f"{pkg}/tools/AndroidTools.kt"
    policy_rel = f"{pkg}/tools/ToolTextPolicy.kt"
    android_text = read_text(root, android_rel)
    policy = read_text(root, policy_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if android_text is None:
        rpt.fail(f"{android_rel} MISSING (bounded wifi/invocations guard)")
    else:
        # WifiTool.scan segment
        a = android_text.find("class WifiTool")
        b = android_text.find("class ClipboardTool", a + 1) if a >= 0 else -1
        seg = android_text[a:b] if 0 <= a < b else ""
        rpt.check(bool(seg),
                  f"{android_rel}: WifiTool segment found (bounded wifi/invocations guard)",
                  f"{android_rel}: WifiTool segment missing -- bounded wifi/invocations guard cannot scope")
        rpt.check('ToolTextPolicy.cap(results.joinToString("\\n")' in seg,
                  f"{android_rel}: WifiTool.scan caps joined scan results via ToolTextPolicy.cap",
                  f"{android_rel}: WifiTool.scan missing ToolTextPolicy.cap on joined scan results -- wifi scan output can flood agent context")
        # The uncapped form would be `return`/expression of joinToString without cap wrapping;
        # pin that no raw joinToString result is returned uncapped in scan branch.
        rpt.check('                    results.joinToString("\\n") { r ->' not in seg,
                  f"{android_rel}: WifiTool.scan has no uncapped joinToString return",
                  f"{android_rel}: WifiTool.scan still returns uncapped joinToString -- wifi scan output flood regressed")
        rpt.check('if (results.isEmpty()) return "No networks found"' in seg,
                  f"{android_rel}: WifiTool.scan keeps empty-results case",
                  f"{android_rel}: WifiTool.scan lost empty-results case -- scan behavior regressed")
        rpt.check('"scan" -> {' in seg and '"info" -> {' in seg,
                  f"{android_rel}: WifiTool keeps scan/info actions",
                  f"{android_rel}: WifiTool missing scan/info actions -- wifi tool structure regressed")

        # Invocations list segment (anonymous Tool registered inline)
        a = android_text.find('override val name = "invocations"')
        b = android_text.find("// Virtual disk / persistent storage tools", a + 1) if a >= 0 else -1
        seg = android_text[a:b] if 0 <= a < b else ""
        rpt.check(bool(seg),
                  f"{android_rel}: invocations tool segment found (bounded wifi/invocations guard)",
                  f"{android_rel}: invocations tool segment missing -- bounded wifi/invocations guard cannot scope")
        rpt.check('ToolTextPolicy.cap(records.joinToString("\\n\\n")' in seg,
                  f"{android_rel}: invocations list caps joined output via ToolTextPolicy.cap",
                  f"{android_rel}: invocations list missing ToolTextPolicy.cap on joined records -- invocations output can flood agent context")
        rpt.check('                        records.joinToString("\\n\\n") { rec ->' not in seg,
                  f"{android_rel}: invocations list has no uncapped joinToString return",
                  f"{android_rel}: invocations list still returns uncapped joinToString -- invocations output flood regressed")
        rpt.check('coerceIn(1, 50)' in seg,
                  f"{android_rel}: invocations list keeps limit coercion (1..50)",
                  f"{android_rel}: invocations list lost limit coercion -- record-count bound regressed")
        rpt.check('if (records.isEmpty()) return "No invocations recorded."' in seg,
                  f"{android_rel}: invocations list keeps empty case",
                  f"{android_rel}: invocations list lost empty case -- invocations list behavior regressed")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (bounded wifi/invocations policy)")
    else:
        rpt.check("object ToolTextPolicy" in policy and "fun cap(" in policy,
                  f"{policy_rel}: exposes pure ToolTextPolicy.cap helper (wifi/invocations guard)",
                  f"{policy_rel}: missing ToolTextPolicy.cap helper")
        rpt.check("const val MAX_TOOL_TEXT_CHARS: Int = 12_000\n" in policy,
                  f"{policy_rel}: MAX_TOOL_TEXT_CHARS = 12_000 (wifi/invocations guard)",
                  f"{policy_rel}: MAX_TOOL_TEXT_CHARS = 12_000 missing -- cap limit regressed")

    if readme is None:
        rpt.fail("README.md MISSING (bounded wifi/invocations guard)")
    else:
        rpt.check("Bounded wifi and invocations tool output" in readme,
                  "README.md: documents bounded wifi/invocations output (ToolTextPolicy)",
                  "README.md: missing bounded wifi/invocations ToolTextPolicy documentation -- docs drift from the cap")
        rpt.check("wifi scan" in readme and "invocations list" in readme and "ToolTextPolicy" in readme,
                  "README.md: names wifi scan and invocations list bounded by ToolTextPolicy",
                  "README.md: missing wifi scan/invocations list ToolTextPolicy mention -- docs drift")

    for watched in (android_rel,):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded wifi/invocations guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded wifi/invocations guard would not run on changes there")


def check_web_render_mode_caps(rpt, root):
    """web_render outline/find modes must honour max_chars (no uncapped mode output).

    WebRenderTool.execute parsed a caller-supplied max_chars but only the
    section and full modes used it: outline joined every heading into one
    string with no cap, and find returned up to max_matches snippets (each
    ~2*context_chars plus section header) also uncapped -- a large rendered
    page can return hundreds of thousands of chars and flood agent context.
    Fix: outline and find results are capped via ToolTextPolicy.cap(..., maxChars)
    and the section/full truncations share a webRenderTruncatedMarker naming
    max_chars. Structural needles only. (Task 45 / goal 26.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    web_rel = f"{pkg}/tools/WebTools.kt"
    policy_rel = f"{pkg}/tools/ToolTextPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/ToolTextPolicyTest.kt"
    web = read_text(root, web_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if web is None:
        rpt.fail(f"{web_rel} MISSING (web_render mode caps guard)")
    else:
        a = web.find("class WebRenderTool")
        seg = web[a:] if a >= 0 else ""
        rpt.check(bool(seg),
                  f"{web_rel}: WebRenderTool segment found (web_render mode caps guard)",
                  f"{web_rel}: WebRenderTool segment missing -- web_render mode caps guard cannot scope")
        rpt.check('ToolTextPolicy.cap(outline, maxChars)' in seg,
                  f"{web_rel}: outline mode caps output via ToolTextPolicy.cap(outline, maxChars)",
                  f"{web_rel}: outline mode missing ToolTextPolicy.cap(outline, maxChars) -- outline output ignores max_chars")
        rpt.check('ToolTextPolicy.cap(findOut, maxChars)' in seg,
                  f"{web_rel}: find mode caps output via ToolTextPolicy.cap(findOut, maxChars)",
                  f"{web_rel}: find mode missing ToolTextPolicy.cap(findOut, maxChars) -- find output ignores max_chars")
        rpt.check('val outline = if (hs.isEmpty())' in seg and 'val findOut = buildString {' in seg,
                  f"{web_rel}: outline/find results are materialised (outline/findOut) before capping",
                  f"{web_rel}: outline/find results not materialised before the caps -- mode-cap wiring regressed")
        # positive structural: the outline branch materialises `val outline = ...` (capped shape);
        # the uncapped bare-branch shape has no such assignment before the cap call.
        rpt.check('val outline = if (hs.isEmpty())' in seg,
                  f"{web_rel}: outline branch materialises val outline before capping",
                  f"{web_rel}: outline branch does not materialise val outline -- outline output is the uncapped bare branch")
        rpt.check('webRenderTruncatedMarker' in seg and 'body.take(maxChars) + webRenderTruncatedMarker' in seg,
                  f"{web_rel}: section truncation uses the shared webRenderTruncatedMarker",
                  f"{web_rel}: section mode missing webRenderTruncatedMarker truncation")
        rpt.check('body.take(maxChars) + "\\n[... section truncated ...]"' not in seg,
                  f"{web_rel}: section mode has no stale literal truncation marker",
                  f"{web_rel}: section mode still uses stale literal truncation marker instead of webRenderTruncatedMarker")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (web_render mode caps policy)")
    else:
        rpt.check("object ToolTextPolicy" in policy and "fun cap(" in policy,
                  f"{policy_rel}: exposes pure ToolTextPolicy.cap helper (web_render mode caps guard)",
                  f"{policy_rel}: missing ToolTextPolicy.cap helper")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (web_render mode caps tests)")
    else:
        rpt.check("webRenderModeCapHonoursCallerMaxChars" in test,
                  f"{test_rel}: covers web_render-mode cap at caller max_chars (webRenderModeCapHonoursCallerMaxChars)",
                  f"{test_rel}: missing webRenderModeCapHonoursCallerMaxChars case -- web_render mode-cap coverage was gutted")
        rpt.check("ToolTextPolicy.cap" in test,
                  f"{test_rel}: exercises ToolTextPolicy.cap (web_render mode caps guard)",
                  f"{test_rel}: missing ToolTextPolicy.cap usage -- web_render mode-cap tests gutted")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM web_render-mode-cap tests (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- web_render mode-cap tests must stay Android-free")

    if readme is None:
        rpt.fail("README.md MISSING (web_render mode caps guard)")
    else:
        rpt.check("outline" in readme and "find" in readme and "max_chars" in readme,
                  "README.md: documents web_render outline/find max_chars capping",
                  "README.md: missing web_render outline/find max_chars documentation -- docs drift from the cap")
        rpt.check("Web render output capped" in readme,
                  "README.md: names the bounded web_render output bullet",
                  "README.md: missing 'Web render output capped' bullet -- docs drift from the web_render mode caps")

    rpt.check(web_rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {web_rel} (web_render mode caps guard)",
              f".gitea/workflows/static-checks.yaml: push paths do not watch {web_rel} -- the web_render mode caps guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches the web_render mode-cap tests (app/src/test/**)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the web_render mode caps guard would not run on test changes")


def check_web_render_find_hoisted(rpt, root):
    """web_render find mode must hoist headings/line offsets/Regex out of the match loop.

    The find branch used to recompute headingsOf(text) for every match (which
    itself recompiled the heading and anchor Regex for every line), count
    newlines via a fresh text.substring(0, match.start) copy per match, and
    recompile the whitespace Regex per snippet -- O(matches * page) work on a
    512k-char page, repeated for up to max_matches matches. Fix: headings and
    line-start offsets are computed once before re.findAll, a monotonic
    lineIdx pointer derives lineNo, nearest uses the hoisted hs list, and
    headingLineRegex/anchorNonAlphanumericRegex/whitespaceRunRegex are
    compiled once as class vals. Match output format is unchanged.
    Structural needles only. (Task 83 / goal 54.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    web_rel = f"{pkg}/tools/WebTools.kt"
    web = read_text(root, web_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if web is None:
        rpt.fail(f"{web_rel} MISSING (web_render find-hoist guard)")
    else:
        a = web.find("class WebRenderTool")
        seg = web[a:] if a >= 0 else ""
        fa = seg.find('"find" -> {')
        fb = seg.find('"section" -> {', fa + 1) if fa >= 0 else -1
        find_seg = seg[fa:fb] if fa >= 0 and fb > fa else ""
        ha = seg.find("private fun headingsOf")
        hb = seg.find("override fun execute", ha + 1) if ha >= 0 else -1
        headings_body = seg[ha:hb] if ha >= 0 and hb > ha else ""
        rpt.check(bool(seg) and bool(find_seg) and bool(headings_body),
                  f"{web_rel}: WebRenderTool find + headingsOf segments found (web_render find-hoist guard)",
                  f"{web_rel}: WebRenderTool find/headingsOf segment missing -- web_render find-hoist guard cannot scope")
        # compiled-once patterns as class vals, used by the hot bodies
        rpt.check('val headingLineRegex = Regex(' in seg and 'val anchorNonAlphanumericRegex = Regex(' in seg
                  and 'val whitespaceRunRegex = Regex(' in seg,
                  f"{web_rel}: heading/anchor/whitespace patterns are compiled once as vals",
                  f"{web_rel}: headingLineRegex/anchorNonAlphanumericRegex/whitespaceRunRegex vals missing -- patterns recompiled per line/match")
        rpt.check('headingLineRegex.matchEntire' in headings_body and 'replace(anchorNonAlphanumericRegex,' in headings_body,
                  f"{web_rel}: headingsOf uses the hoisted heading/anchor patterns",
                  f"{web_rel}: headingsOf does not use headingLineRegex/anchorNonAlphanumericRegex -- per-line Regex compilation is back")
        rpt.check('Regex(' not in headings_body,
                  f"{web_rel}: headingsOf body compiles no Regex per line",
                  f"{web_rel}: headingsOf body still contains Regex( -- pattern recompiled for every line")
        # find loop: headings + line offsets hoisted before findAll, pointer lineNo
        rpt.check(find_seg.count('headingsOf(text)') == 1 and seg.count('headingsOf(text)') == 3,
                  f"{web_rel}: find computes headingsOf(text) exactly once (3 call sites total)",
                  f"{web_rel}: find headingsOf(text) count is not exactly 1 -- per-match heading recomputation is back")
        rpt.check('val lineStarts = mutableListOf(0)' in find_seg and "if (text[i] == '\\n') lineStarts.add(i + 1)" in find_seg,
                  f"{web_rel}: find precomputes line-start offsets once before the match loop",
                  f"{web_rel}: find missing lineStarts precomputation -- per-match newline counting is back")
        rpt.check('while (lineIdx + 1 < lineStarts.size && lineStarts[lineIdx + 1] <= m.range.first) lineIdx++' in find_seg
                  and 'val lineNo = lineIdx + 1' in find_seg,
                  f"{web_rel}: find derives lineNo from the monotonic lineIdx pointer over lineStarts",
                  f"{web_rel}: find lineNo not derived from lineStarts pointer -- substring newline count regression")
        hs_i = find_seg.find('val hs = headingsOf(text)')
        ls_i = find_seg.find('val lineStarts = mutableListOf(0)')
        loop_i = find_seg.find('re.findAll(text).forEach')
        ln_i = find_seg.find('val lineNo = lineIdx + 1')
        nr_i = find_seg.find('val nearest = hs.lastOrNull { it.line <= lineNo }')
        rpt.check(0 <= hs_i < ls_i < loop_i < ln_i < nr_i,
                  f"{web_rel}: find hoists hs + lineStarts before findAll and resolves nearest from hoisted hs",
                  f"{web_rel}: find hoist ordering regressed -- hs/lineStarts must precede findAll and nearest must use hoisted hs")
        rpt.check('headingsOf(text).lastOrNull' not in seg,
                  f"{web_rel}: no per-match headingsOf(text).lastOrNull remains",
                  f"{web_rel}: per-match headingsOf(text).lastOrNull is back -- headings recomputed per match")
        rpt.check('text.substring(0, m.range.first).count' not in seg,
                  f"{web_rel}: no per-match substring newline count remains",
                  f"{web_rel}: text.substring(0, m.range.first).count is back -- per-match substring copy regression")
        rpt.check('replace(whitespaceRunRegex, " ")' in find_seg and find_seg.count('Regex(') == 1,
                  f"{web_rel}: find snippet uses hoisted whitespaceRunRegex (only the query Regex compiled in-branch)",
                  f"{web_rel}: find snippet Regex not hoisted -- whitespace pattern recompiled per match")

    if readme is None:
        rpt.fail("README.md MISSING (web_render find-hoist guard)")
    else:
        rpt.check('headingLineRegex' in readme and 'anchorNonAlphanumericRegex' in readme
                  and 'whitespaceRunRegex' in readme and 'hoists its per-page work' in readme,
                  "README.md: documents web_render find hoisting (compiled patterns + line offsets computed once)",
                  "README.md: missing web_render find-hoist documentation -- docs drift from the hoist")

    rpt.check(web_rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {web_rel} (web_render find-hoist guard)",
              f".gitea/workflows/static-checks.yaml: push paths do not watch {web_rel} -- the web_render find-hoist guard would not run on changes there")


def check_bounded_web_search(rpt, root):
    """WebSearchTool final output must be char-capped (no uncapped result-list join).

    WebSearchTool built the final result as "TIER:ddg\n" + results.joinToString("\n\n")
    with no size cap (only a max_results count, default 8) -- a verbose result
    set can flood agent context/memory. web_fetch is already arg-capped
    (max_chars) and its body reads are bounded; the static-render fallback is
    bounded too. Fix: wrap the final output in ToolTextPolicy.cap(...).
    Segment-scoped to WebSearchTool. Structural needles only. (Task 46 / goal 27.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    web_rel = f"{pkg}/tools/WebTools.kt"
    policy_rel = f"{pkg}/tools/ToolTextPolicy.kt"
    web = read_text(root, web_rel)
    policy = read_text(root, policy_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if web is None:
        rpt.fail(f"{web_rel} MISSING (bounded web_search guard)")
    else:
        a = web.find("class WebSearchTool")
        b = web.find("class WebFetchTool", a + 1) if a >= 0 else -1
        seg = web[a:b] if 0 <= a < b else ""
        rpt.check(bool(seg),
                  f"{web_rel}: WebSearchTool segment found (bounded web_search guard)",
                  f"{web_rel}: WebSearchTool segment missing -- bounded web_search guard cannot scope")
        # positive: final output capped via ToolTextPolicy.cap
        rpt.check('ToolTextPolicy.cap("TIER:ddg' in seg and 'results.joinToString("\\n\\n"))' in seg,
                  f'{web_rel}: web_search final output capped via ToolTextPolicy.cap("TIER:ddg" + results.joinToString)',
                  f'{web_rel}: web_search final output missing ToolTextPolicy.cap wrapping -- uncapped result-list can flood agent context')
        # negative: forbid the uncapped bare join return (bare "TIER:ddg expression at line start)
        rpt.check(re.search(r'^\s*"TIER:ddg', seg, re.MULTILINE) is None,
                  f"{web_rel}: web_search has no uncapped TIER:ddg join expression",
                  f"{web_rel}: web_search still has an uncapped TIER:ddg join expression -- context-flood regressed")
        # keep count limit
        rpt.check("coerceIn(1, 20)" in seg,
                  f"{web_rel}: web_search keeps the max_results count limit (coerceIn(1, 20))",
                  f"{web_rel}: web_search lost the max_results count limit -- result-count bound regressed")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (bounded web_search policy)")
    else:
        rpt.check("object ToolTextPolicy" in policy and "fun cap(" in policy,
                  f"{policy_rel}: exposes pure ToolTextPolicy.cap helper (bounded web_search guard)",
                  f"{policy_rel}: missing ToolTextPolicy.cap helper")

    if readme is None:
        rpt.fail("README.md MISSING (bounded web_search guard)")
    else:
        rpt.check("Bounded web search output" in readme,
                  "README.md: documents bounded web_search output",
                  "README.md: missing 'Bounded web search output' bullet -- docs drift from the web_search cap")
        rpt.check("web_search" in readme and "ToolTextPolicy.cap" in readme,
                  "README.md: names web_search ToolTextPolicy.cap",
                  "README.md: missing web_search/ToolTextPolicy.cap mention -- docs drift")

    rpt.check(web_rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {web_rel} (bounded web_search guard)",
              f".gitea/workflows/static-checks.yaml: push paths do not watch {web_rel} -- the bounded web_search guard would not run on changes there")


def check_web_fetch_explicit_truncation(rpt, root):
    """WebFetchTool must mark truncation explicitly (no silent take truncation).

    WebFetchTool returned the extracted text cut bare at max_chars: the size
    was bounded, but truncation was silent, so the agent could not tell a
    truncated page from a complete one -- unlike every other capped tool.
    Fix: return ToolTextPolicy.cap(text, maxChars), which appends the shared
    TRUNCATED_MARKER. Segment-scoped to WebFetchTool (web_render section/full
    modes legitimately truncate with their own max_chars marker). The cap
    behaviour itself is already covered by the pure-JVM ToolTextPolicyTest
    caller-max_chars/marker cases, reused here -- no new test needed.
    Structural needles only. (Task 48 / goal 29.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    web_rel = f"{pkg}/tools/WebTools.kt"
    policy_rel = f"{pkg}/tools/ToolTextPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/ToolTextPolicyTest.kt"
    web = read_text(root, web_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if web is None:
        rpt.fail(f"{web_rel} MISSING (web_fetch explicit-truncation guard)")
    else:
        a = web.find("class WebFetchTool")
        b = web.find("object WebRenderManager", a + 1) if a >= 0 else -1
        seg = web[a:b] if 0 <= a < b else ""
        rpt.check(bool(seg),
                  f"{web_rel}: WebFetchTool segment found (web_fetch explicit-truncation guard)",
                  f"{web_rel}: WebFetchTool segment missing -- web_fetch explicit-truncation guard cannot scope")
        rpt.check("ToolTextPolicy.cap(text, maxChars)" in seg,
                  f"{web_rel}: web_fetch returns ToolTextPolicy.cap(text, maxChars)",
                  f"{web_rel}: web_fetch missing ToolTextPolicy.cap(text, maxChars) -- truncation regressed to silent")
        rpt.check("text.take(maxChars)" not in seg,
                  f"{web_rel}: web_fetch has no silent bare take truncation",
                  f"{web_rel}: web_fetch still truncates silently via take(maxChars) -- agent cannot tell partial from complete")
        rpt.check("coerceIn(500, 20000)" in seg,
                  f"{web_rel}: web_fetch keeps the max_chars arg bound (coerceIn(500, 20000))",
                  f"{web_rel}: web_fetch lost the max_chars arg bound -- caller-supplied cap regressed")
        rpt.check('"No content extracted from: $url"' in seg,
                  f"{web_rel}: web_fetch keeps the blank-page message",
                  f"{web_rel}: web_fetch lost the blank-page message -- empty-extraction behaviour regressed")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (web_fetch explicit-truncation policy)")
    else:
        rpt.check("object ToolTextPolicy" in policy and "fun cap(" in policy and "const val TRUNCATED_MARKER" in policy,
                  f"{policy_rel}: exposes pure ToolTextPolicy.cap + TRUNCATED_MARKER (web_fetch guard)",
                  f"{policy_rel}: missing ToolTextPolicy.cap/TRUNCATED_MARKER helper")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (web_fetch explicit-truncation tests)")
    else:
        rpt.check("capOverLimitTruncatesAndAppendsMarker" in test and "ToolTextPolicy.TRUNCATED_MARKER" in test,
                  f"{test_rel}: reused cap coverage pins the truncation marker (capOverLimitTruncatesAndAppendsMarker)",
                  f"{test_rel}: missing capOverLimitTruncatesAndAppendsMarker/TRUNCATED_MARKER coverage -- web_fetch marker behaviour untested")
        rpt.check("webRenderModeCapHonoursCallerMaxChars" in test,
                  f"{test_rel}: reused caller-max_chars cap coverage present (webRenderModeCapHonoursCallerMaxChars)",
                  f"{test_rel}: missing caller-max_chars cap coverage -- web_fetch max_chars behaviour untested")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM web_fetch cap tests (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- web_fetch cap tests must stay Android-free")

    if readme is None:
        rpt.fail("README.md MISSING (web_fetch explicit-truncation guard)")
    else:
        rpt.check("ToolTextPolicy.cap(text, maxChars)" in readme and "explicit marker" in readme,
                  "README.md: documents web_fetch ToolTextPolicy.cap(text, maxChars) explicit marker",
                  "README.md: missing web_fetch ToolTextPolicy.cap(text, maxChars)/explicit-marker mention -- docs drift")
        rpt.check("web_fetch" in readme,
                  "README.md: names web_fetch",
                  "README.md: missing web_fetch mention -- docs drift")

    rpt.check(web_rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {web_rel} (web_fetch explicit-truncation guard)",
              f".gitea/workflows/static-checks.yaml: push paths do not watch {web_rel} -- the web_fetch guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches the web_fetch cap tests (app/src/test/**)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the web_fetch guard would not run on test changes")


def check_trigger_log_invocation_quarantine(rpt, root):
    """TriggerLog/InvocationStore must quarantine corrupt/oversized reads (no silent evidence loss).

    TriggerLog and InvocationStore used to catch any read/decode failure
    (including BoundedFileRead's oversize rejection) and return emptyList()
    while leaving the bad file in place. The next append()/finish() then
    wrote a fresh list, silently overwriting the corrupt/oversized evidence.
    Same class of bug as OutboxStore (task 36) and AgentSessionManager
    (task 37). Fix: on read failure quarantine the file to *.corrupt.<ts>
    (rename, best-effort delete fallback) before returning emptyList(), so
    the bad file is preserved for inspection and cannot be silently
    replaced. Structural needles only. (Task 38.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    targets = {
        f"{pkg}/triggers/TriggerLog.kt": "trigger log",
        f"{pkg}/triggers/InvocationStore.kt": "invocation store",
    }
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for rel, label in targets.items():
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING ({label} quarantine guard)")
            continue
        rpt.check(text.count("quarantineCorrupt") >= 2,
                  f"{rel}: quarantines corrupt/oversized {label} on read (quarantineCorrupt defined + called)",
                  f"{rel}: quarantineCorrupt missing or never called -- an oversized/corrupt {label} would be silently replaced by the next append/write")
        rpt.check('".corrupt."' in text,
                  f'{rel}: quarantine renames to a .corrupt.<ts> sibling (preserves bad {label})',
                  f'{rel}: missing ".corrupt." quarantine rename -- oversized/corrupt {label} is not preserved for inspection')
        rpt.check("quarantineCorrupt(f)" in text,
                  f"{rel}: read failure path calls quarantineCorrupt(f)",
                  f"{rel}: read failure path does not call quarantineCorrupt(f) -- corrupt/oversized {label} is not quarantined before returning empty")
        rpt.check("BoundedFileRead.readTextBounded(" in text,
                  f"{rel}: still reads via BoundedFileRead.readTextBounded (bounded load)",
                  f"{rel}: missing BoundedFileRead.readTextBounded read -- load regressed to unbounded read")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} ({label} quarantine guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {rel} -- the {label} quarantine guard would not run on changes there")


def check_trigger_log_field_caps(rpt, root):
    """TriggerLog writes must be capped at the store boundary (TriggerLogPolicy).

    TriggerLog.append() used to persist Entry fields as-is. Current callers
    .take() previews/details, but the store was undefended: a noisy or future
    caller could bloat the 100-entry log toward the 1 MiB bounded read cap
    (BoundedFileRead.readTextBounded), causing quarantine/loss on next read.
    Fix: pure-JVM TriggerLogPolicy.cap caps event/pkg/preview/detail with
    limits >= current caller usage, wired into append() before write.
    Structural needles only (never comments). (Task 47.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    store_rel = f"{pkg}/triggers/TriggerLog.kt"
    policy_rel = f"{pkg}/triggers/TriggerLogPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/triggers/TriggerLogPolicyTest.kt"
    store = read_text(root, store_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    if store is None:
        rpt.fail(f"{store_rel} MISSING (trigger log field caps guard)")
    else:
        rpt.check("TriggerLogPolicy.cap(entry)" in store,
                  f"{store_rel}: write path caps via TriggerLogPolicy.cap(entry)",
                  f"{store_rel}: missing TriggerLogPolicy.cap(entry) wiring -- TriggerLog writes are unbounded and can grow past the 1MiB read cap")
        rpt.check("list.add(TriggerLogPolicy.cap(entry))" in store,
                  f"{store_rel}: capped entry is what gets appended (list.add)",
                  f"{store_rel}: capped entry not appended -- append() must persist the capped copy")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (trigger log field caps policy)")
    else:
        rpt.check("object TriggerLogPolicy" in policy and "fun cap(" in policy,
                  f"{policy_rel}: exposes pure TriggerLogPolicy.cap(...) helper",
                  f"{policy_rel}: missing TriggerLogPolicy.cap helper (pure-JVM store-boundary caps)")
        for const_name, value in (
            ("MAX_EVENT_CHARS", "64"),
            ("MAX_PKG_CHARS", "128"),
            ("MAX_PREVIEW_CHARS", "200"),
            ("MAX_DETAIL_CHARS", "500"),
        ):
            rpt.check(f"const val {const_name}: Int = {value}\n" in policy,
                      f"{policy_rel}: pins {const_name} = {value}",
                      f"{policy_rel}: missing {const_name} = {value} constant -- trigger log field cap is not pinned")
        rpt.check("event = entry.event.take(e)" in policy,
                  f"{policy_rel}: caps event via take(e)",
                  f"{policy_rel}: missing event cap (take(e)) -- oversized event token can bloat the log")
        rpt.check("preview = entry.preview.take(pr)" in policy,
                  f"{policy_rel}: caps preview via take(pr)",
                  f"{policy_rel}: missing preview cap (take(pr)) -- oversized preview can bloat the log")
        rpt.check("detail = entry.detail.take(d)" in policy,
                  f"{policy_rel}: caps detail via take(d)",
                  f"{policy_rel}: missing detail cap (take(d)) -- oversized detail can bloat the log")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- TriggerLogPolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (trigger log field caps unit tests)")
    else:
        for needle, label in (
                ("class TriggerLogPolicyTest", "TriggerLogPolicyTest class"),
                ("capsAllStringFields", "caps-all-fields case"),
                ("knownCallerShapesUnchanged", "caller-shapes-preserved case"),
                ("MAX_EVENT_CHARS", "MAX_EVENT_CHARS pin case"),
                ("MAX_PREVIEW_CHARS", "MAX_PREVIEW_CHARS pin case"),
                ("MAX_DETAIL_CHARS", "MAX_DETAIL_CHARS pin case"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- trigger log field-cap unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- TriggerLogPolicy tests must stay Android-free pure logic")

    for watched in (store_rel, policy_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (trigger log field caps guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the trigger log field-caps guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches trigger log field caps tests (trigger log field caps guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the trigger log field-caps guard would not run on test changes")


def check_bounded_network_bodies(rpt, root):
    """Network/telemetry HTTP bodies must be read through the bounded helper.

    The network clients (Rook, RemoteAgent, Inference, ConfigImport) and
    the Telemetry exporter used to read whole response bodies (and whole
    error pages) into memory before any truncation. A large/hostile body
    from a configured endpoint can OOM the app. The fix routes every body
    read through BoundedProcessOutput.readBounded over byteStream():
    success bodies at the default cap, error bodies at
    DEFAULT_MAX_ERROR_BODY_BYTES. The three SSE streaming loops no longer
    use OkHttp's whole-line buffered read either: BoundedLineReader scans
    chunks for the newline, caps stored bytes per line, and oversized
    lines are skipped + logged (`read.truncated`) with emit-per-line
    semantics otherwise unchanged. Guard is scoped to the 5 client files,
    so the helper's own KDoc (which discusses the old API by name) and
    unrelated stream reads are not flagged. Structural needles only.
    (Task 26.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    helper_rel = f"{pkg}/tools/BoundedProcessOutput.kt"
    helper = read_text(root, helper_rel)
    # rel -> (min readBounded sites, min error-cap sites, is-SSE-streaming)
    clients = {
        f"{pkg}/network/RookClient.kt": (3, 2, True),
        f"{pkg}/network/RemoteAgentClient.kt": (3, 2, True),
        f"{pkg}/network/InferenceClient.kt": (4, 2, True),
        f"{pkg}/network/ConfigImportClient.kt": (1, 0, False),
        f"{pkg}/telemetry/Telemetry.kt": (1, 1, False),
    }
    for rel, (minimum, error_min, is_sse) in clients.items():
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (bounded network body guard)")
            continue
        rpt.check("body?.string()" not in text and "body()?.string()" not in text,
                  f"{rel}: no unbounded whole-body read (bodies go through the bounded helper)",
                  f"{rel}: still contains an unbounded whole-body read -- a large/hostile response can OOM the app")
        rpt.check("import com.sutliff.pocket.tools.BoundedProcessOutput" in text,
                  f"{rel}: imports BoundedProcessOutput (bounded body reads)",
                  f"{rel}: missing BoundedProcessOutput import -- bounded body read unwired")
        rpt.check(text.count("readBounded(") >= minimum,
                  f"{rel}: body reads wired to BoundedProcessOutput.readBounded (>= {minimum})",
                  f"{rel}: missing readBounded wiring (need >= {minimum}) -- a body site bypasses the cap")
        rpt.check(text.count(".byteStream()") >= minimum,
                  f"{rel}: bodies read via byteStream() into the bounded reader (>= {minimum})",
                  f"{rel}: missing byteStream() -> bounded read wiring (need >= {minimum})")
        if error_min:
            rpt.check(text.count("DEFAULT_MAX_ERROR_BODY_BYTES") >= error_min,
                      f"{rel}: error bodies capped at DEFAULT_MAX_ERROR_BODY_BYTES (>= {error_min} sites)",
                      f"{rel}: missing error-body cap wiring (need >= {error_min} DEFAULT_MAX_ERROR_BODY_BYTES uses)")
        if is_sse:
            rpt.check("BoundedLineReader(" in text and ".nextLine()" in text,
                      f"{rel}: SSE loop reads lines via BoundedLineReader.nextLine()",
                      f"{rel}: SSE loop not wired to BoundedLineReader.nextLine() -- whole-line buffering can OOM on a newline-free stream")
            rpt.check("read.truncated" in text,
                      f"{rel}: oversized SSE lines are skipped via the read.truncated flag (skip + log)",
                      f"{rel}: missing read.truncated skip handling -- oversized SSE lines would be parsed/emitted partial")
            rpt.check("readUtf8Line" not in text and ".source()" not in text,
                      f"{rel}: no whole-line buffered SSE read remains (chunk-scanned bounded lines only)",
                      f"{rel}: still uses the whole-line buffered SSE read -- a huge single line can OOM before any length check")
    if helper is None:
        rpt.fail(f"{helper_rel} MISSING (bounded network body guard)")
    else:
        rpt.check("class BoundedLineReader" in helper and "fun nextLine()" in helper,
                  f"{helper_rel}: exposes BoundedLineReader.nextLine() for bounded SSE lines",
                  f"{helper_rel}: missing BoundedLineReader class / nextLine()")
        rpt.check("const val DEFAULT_MAX_ERROR_BODY_BYTES: Int = 8_000" in helper,
                  f"{helper_rel}: pins DEFAULT_MAX_ERROR_BODY_BYTES = 8_000 error-body cap",
                  f"{helper_rel}: missing DEFAULT_MAX_ERROR_BODY_BYTES = 8_000 declaration -- error-body cap changed or unwired")
        rpt.check("const val MAX_SSE_LINE_BYTES: Int = 1_000_000" in helper,
                  f"{helper_rel}: pins MAX_SSE_LINE_BYTES = 1_000_000 per-line SSE cap",
                  f"{helper_rel}: missing MAX_SSE_LINE_BYTES = 1_000_000 declaration -- SSE line cap changed or unwired")
        rpt.check("while (i < limit && buf[i] != NEWLINE_BYTE) i++" in helper
                  and "val take = minOf(i - pos, remaining)" in helper,
                  f"{helper_rel}: BoundedLineReader chunk-scans for the newline and stores at most the remaining cap",
                  f"{helper_rel}: BoundedLineReader lost its chunk-scan/cap structure -- lines would again be buffered whole")
        rpt.check("import android" not in helper,
                  f"{helper_rel}: pure JVM (no android imports) so line-reader tests load Android-free",
                  f"{helper_rel}: gained an android import -- BoundedLineReader tests must stay Android-free")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for watched in clients:
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded network body guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded-network-body guard would not run on changes there")
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/BoundedProcessOutputTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (bounded network body unit tests)")
    else:
        for needle, label in (
                ("BoundedLineReader", "BoundedLineReader coverage"),
                ("nextLine()", "nextLine() coverage"),
                ("DEFAULT_MAX_ERROR_BODY_BYTES", "error-body cap pin"),
                ("MAX_SSE_LINE_BYTES", "SSE line-cap pin"),
                ("lineReaderOverLimitLineIsTruncatedAndNextLineIntact", "oversized-line truncation case")):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- bounded-network-body unit-test coverage was gutted")


def check_sandbox_path_unit_tests(rpt, root):
    """Sandbox confinement predicate is pinned by pure-JVM unit tests.

    ``File.isAtOrUnder`` (PathContainment.kt) is the separator-aware
    canonical containment check both the fs_* sandbox resolver and
    the disk tool's resolveDiskFile depend on: root itself and real
    children pass, but a sibling-prefix path such as ``/foo/bar2``
    (string-prefix of root ``/foo/bar``) and ``..`` escapes must not.
    The predicate lives in a pure-JVM file (java.io.File only, no
    Android imports) so SandboxPathTest can exercise it on the host
    JVM with no Context/mocks; ``:app:testDebugUnitTest`` wiring is
    pinned by check_jvm_unit_tests. Structural needles only: code
    constructs (File("/foo/bar2") assertions, the canonicalPath +
    separator prefix logic), never phrases that also appear in
    comments/KDoc.
    """
    pkg = "app/src/main/java/com/sutliff/pocket/tools"
    containment_rel = f"{pkg}/PathContainment.kt"
    containment = read_text(root, containment_rel)
    if containment is None:
        rpt.fail(f"{containment_rel} MISSING (sandbox containment unit-test guard)")
    else:
        rpt.check("internal fun File.isAtOrUnder" in containment
                  and "root.canonicalPath" in containment
                  and "File.separator" in containment
                  and "startsWith(prefix)" in containment
                  and "path == rootPath" in containment,
                  f"{containment_rel}: isAtOrUnder is the canonical, separator-aware predicate (root itself or root+separator prefix)",
                  f"{containment_rel}: isAtOrUnder lost its canonical/separator-aware structure -- sibling-prefix escapes like /foo/bar2 would match root /foo/bar")
        rpt.check("import java.io.File" in containment and "import android" not in containment,
                  f"{containment_rel}: pure JVM (java.io.File only, no android imports) so host tests load it Android-free",
                  f"{containment_rel}: must stay pure JVM (import java.io.File, no android imports) -- SandboxPathTest must not need a Context/class-load of Android stubs")

    test_rel = "app/src/test/java/com/sutliff/pocket/tools/SandboxPathTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (SandboxPath isAtOrUnder unit tests)")
    else:
        for needle, label in (
                ("class SandboxPathTest", "SandboxPathTest class"),
                (".isAtOrUnder(", "isAtOrUnder call coverage"),
                ('File("/foo/bar")', "root-itself/child cases against /foo/bar"),
                ('assertFalse(File("/foo/bar2")', "sibling-prefix /foo/bar2 escape case (assertFalse)"),
                ('File("/")', "filesystem-root separator-boundary case"),
                ('"/foo/bar/../bar2"', "dot-dot canonical-escape case")):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- isAtOrUnder boundary coverage was gutted")
        rpt.check(test.count("@Test") >= 10,
                  f"{test_rel}: pins the boundary contract with >=10 @Test cases ({test.count('@Test')} found)",
                  f"{test_rel}: fewer than 10 @Test cases -- the root/child/sibling/parent/root-boundary matrix must stay pinned")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- isAtOrUnder tests must stay Android-free (no Context, no mocks)")

    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check("app/src/main/java/com/sutliff/pocket/tools/PathContainment.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches PathContainment.kt (sandbox containment unit-test guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch PathContainment.kt -- changes to the containment predicate would not run this guard on push")


def check_jvm_unit_tests(rpt, root):
    """First JVM unit tests exist, stay pure-logic, and gate the build.

    ``app/src/test`` carries JUnit4 host-side tests (no Android
    instantiation, no mock frameworks) for pure logic: ToolRegistry
    register/get/getToolDefinitions and RemoteAgentTool's public name
    sanitization (``remote_<agent>`` via the private sanitize helper).
    ``scripts/ci-build-apks.py`` must run ``:app:testDebugUnitTest``
    BEFORE the ``:app:<task>`` release assembly and fail the build on
    a test failure -- otherwise the tests would be decorative. CI is
    the first compile evidence for the Kotlin tests; this guard keeps
    the wiring (JUnit dep, test sources, step ordering) from drifting.
    """
    gradle = read_text(root, "app/build.gradle.kts") or ""
    rpt.check('testImplementation("junit:junit:4.13.2")' in gradle,
              'app/build.gradle.kts: declares testImplementation("junit:junit:4.13.2") for JVM unit tests',
              'app/build.gradle.kts: junit testImplementation missing -- app/src/test unit tests cannot compile/run')

    registry_test_rel = "app/src/test/java/com/sutliff/pocket/tools/ToolRegistryTest.kt"
    check_path_exists(rpt, root, registry_test_rel,
                      f"{registry_test_rel} (ToolRegistry/RemoteAgentTool JVM tests)")
    test_root = root / "app/src/test"
    kt_files = sorted(test_root.rglob("*.kt")) if test_root.is_dir() else []
    rpt.check(bool(kt_files),
              f"app/src/test: JVM unit-test Kotlin sources present ({len(kt_files)} file(s))",
              "app/src/test: no Kotlin unit-test sources -- the testDebugUnitTest step would run zero tests")
    combined = ""
    for path in kt_files:
        try:
            combined += path.read_text(encoding="utf-8", errors="replace") + "\n"
        except OSError:
            pass
    for forbidden in ("import android.", "import androidx.", "org.mockito",
                      "io.mockk", "androidx.test"):
        rpt.check(forbidden not in combined,
                  f"app/src/test: pure-logic only (no {forbidden!r} in unit tests)",
                  f"app/src/test: unit tests reference {forbidden!r} -- tests must stay Android-free pure logic on the host JVM (no Android instantiation, no mock frameworks)")
    for needle, label in (
            ("class ToolRegistryTest", "ToolRegistryTest class"),
            ("@Test", "JUnit4 @Test methods"),
            ("ToolRegistry()", "ToolRegistry register/get/definitions coverage"),
            ("RemoteAgentTool(", "RemoteAgentTool public-name sanitization coverage"),
            ('"remote_my_agent"', "sanitized remote_<agent> name expectation"),
            ('"remote_agent"', "remote_agent fallback expectation (all-invalid agent name)")):
        rpt.check(needle in combined,
                  f"app/src/test: contains {label} ({needle!r})",
                  f"app/src/test: {label} missing ({needle!r}) -- unit-test coverage was gutted or drifted from ToolRegistry/RemoteAgentTool")

    ci_build = read_text(root, "scripts/ci-build-apks.py") or ""
    i_test = ci_build.find(":app:testDebugUnitTest")
    i_asm = ci_build.find('f":app:{task}"')
    rpt.check(i_test >= 0 and "unit tests FAILED" in ci_build,
              "scripts/ci-build-apks.py: runs :app:testDebugUnitTest and fails the build on test failure",
              "scripts/ci-build-apks.py: testDebugUnitTest step missing (or does not abort on failure) -- unit tests must gate the build")
    rpt.check(0 <= i_test < i_asm,
              "scripts/ci-build-apks.py: :app:testDebugUnitTest is ordered BEFORE the :app:<task> release assembly",
              "scripts/ci-build-apks.py: testDebugUnitTest is not ordered before release assembly -- a broken build could ship untested")

    readme = read_text(root, "README.md") or ""
    rpt.check("testDebugUnitTest" in readme and "app/src/test" in readme,
              "README.md: documents the JVM unit tests (app/src/test, testDebugUnitTest)",
              "README.md: no longer documents the unit tests -- docs drift about what CI runs before assembly")


def check_redirect_error_stream(rpt, root):
    """Every ProcessBuilder subprocess site must merge stderr into stdout.

    BoundedProcessOutput.runBounded* drains only process.stdout. If
    redirectErrorStream(true) is dropped, stderr goes to a separate pipe
    that nobody drains; a noisy process fills that pipe and blocks forever
    (deadlock) while the stdout-side drain hangs waiting for EOF. The same
    deadlock applies to ProcessSupervisor's manual log pump (it reads
    inputStream only). This guard pins redirectErrorStream(true) in every
    file that starts a ProcessBuilder / uses BoundedProcessOutput.runBounded*
    / pumps process output so a refactor cannot silently reintroduce the
    stderr-pipe deadlock. (Goal 7, task 22.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    # (relative path, minimum redirectErrorStream(true) count, reason label)
    # Minimums equal the known process-start / pump sites so removing any one
    # redirectErrorStream(true) fails the guard (mutation-verified).
    sites = (
        (f"{pkg}/tools/AndroidTools.kt", 5,
         "5 sync tool sites (exec proot+host, pkg, disk export/import) use BoundedProcessOutput"),
        (f"{pkg}/runtime/ProotManager.kt", 2,
         "2 sync sites (tar fast-path + provisionPackages) use BoundedProcessOutput"),
        (f"{pkg}/tools/ToolRegistry.kt", 2,
         "2 ExecTool sites (proot + host fallback) use BoundedProcessOutput"),
        (f"{pkg}/bridge/DebugExecReceiver.kt", 2,
         "2 debug-exec sites (host + proot) use BoundedProcessOutput"),
        (f"{pkg}/runtime/ProcessSupervisor.kt", 1,
         "1 managed-process pump site reads process stdout"),
    )
    for rel, minimum, label in sites:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (redirectErrorStream stderr-pipe deadlock guard)")
            continue
        count = text.count("redirectErrorStream(true)")
        rpt.check(count >= minimum,
                  f"{rel}: redirectErrorStream(true) present >= {minimum} ({label})",
                  f"{rel}: redirectErrorStream(true) appears {count} time(s), need >= {minimum} "
                  f"({label}) -- without redirectErrorStream(true) stderr is a separate "
                  f"undrained pipe and a noisy process deadlocks (stdout drain hangs on EOF "
                  f"while the process blocks on a full stderr pipe)")

    # Workflow watch: these files are already watched by static-checks.yaml
    # (push.paths). Pin them so a workflow refactor can't drop the trigger.
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for rel, _, _ in sites:
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (redirectErrorStream guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {rel} -- "
                  f"the redirectErrorStream stderr-deadlock guard would not run on changes there")


def check_build_critical_files(rpt, root):
    """Pin size + content of the 5 build-critical files a5375b1 truncated.

    Rogue commit a5375b1 zeroed gradlew (8762B), gradle-wrapper.jar
    (43583B), gradle.properties (480B), gradlew.bat (2966B) and
    scripts/ci-publish-apk.py (1379B). An empty gradlew keeps its +x bit,
    so the old exec-bit-only check passed while every CI build died with
    ``OSError Errno 8 Exec format error './gradlew'``. Minimum sizes are
    well below the real files (legit wrapper upgrades only grow them) and
    content needles are structural code, not comments: shebang + wrapper
    CLASSPATH in gradlew, GradleWrapperMain in gradlew.bat, PK magic in
    the jar, android.useAndroidX in gradle.properties, and
    APPSTORE_PUBLISH_TOKEN in ci-publish-apk.py. networkTimeout in
    gradle-wrapper.properties is floored at >= 60000ms (120000 set):
    the shipped 10000ms timed out fetching gradle-8.11.1-bin.zip on a
    slow runner (job 12157) before any Kotlin compiled. (Goal 11,
    task 28; goal 38, task 60.)
    """
    specs = (
        # (rel, min_bytes, [content needles], label)
        ("gradlew", 1000,
         ["CLASSPATH=$APP_HOME/gradle/wrapper/gradle-wrapper.jar"],
         "shell wrapper bootstrapping gradle-wrapper.jar"),
        ("gradlew.bat", 1000,
         ["org.gradle.wrapper.GradleWrapperMain", "@rem"],
         "Windows wrapper bootstrapping GradleWrapperMain"),
        ("gradle.properties", 100,
         ["android.useAndroidX=true"],
         "AndroidX gradle properties"),
        ("scripts/ci-publish-apk.py", 1000,
         ["APPSTORE_PUBLISH_TOKEN", "def main():"],
         "APK store publisher authenticated by APPSTORE_PUBLISH_TOKEN"),
    )
    for rel, minimum, needles, label in specs:
        p = root / rel
        size = p.stat().st_size if p.is_file() else 0
        rpt.check(size > minimum,
                  f"{rel}: non-trivial size ({size}B > {minimum}B; {label})",
                  f"{rel}: size {size}B <= {minimum}B -- file truncated or "
                  f"missing (a5375b1 zeroed it; every build would fail)")
        text = read_text(root, rel) or ""
        for needle in needles:
            rpt.check(needle in text,
                      f"{rel}: contains {needle!r} ({label})",
                      f"{rel}: missing {needle!r} -- content gutted "
                      f"(a5375b1-style truncation; {label})")
    # gradlew shebang: the interpreter line an empty file loses, and the
    # first thing the kernel needs to exec it at all.
    gradlew_head = (read_text(root, "gradlew") or "").splitlines()
    rpt.check(bool(gradlew_head) and gradlew_head[0].startswith("#!/bin/sh"),
              "gradlew: starts with #!/bin/sh shebang",
              "gradlew: missing #!/bin/sh shebang on line 1 -- truncated or corrupt")
    # Wrapper jar is binary: pin ZIP local-file magic + size, not text.
    jar = root / "gradle/wrapper/gradle-wrapper.jar"
    jar_bytes = jar.read_bytes()[:4] if jar.is_file() else b""
    jar_size = jar.stat().st_size if jar.is_file() else 0
    rpt.check(jar_size > 10000,
              f"gradle/wrapper/gradle-wrapper.jar: non-trivial size ({jar_size}B > 10000B)",
              f"gradle/wrapper/gradle-wrapper.jar: size {jar_size}B <= 10000B -- truncated or missing")
    rpt.check(jar_bytes == b"PK\x03\x04",
              "gradle/wrapper/gradle-wrapper.jar: starts with PK\\x03\\x04 ZIP magic",
              f"gradle/wrapper/gradle-wrapper.jar: magic {jar_bytes!r} != PK\\x03\\x04 -- not a ZIP/jar (truncated or corrupt)")

    # Wrapper download timeout floor: gradle-wrapper.properties shipped
    # networkTimeout=10000 (10s), which timed out fetching
    # gradle-8.11.1-bin.zip on a slow runner (SocketTimeoutException,
    # job 12157) before any Kotlin compiled. Require >= 60000ms.
    wrapper_props = read_text(root, "gradle/wrapper/gradle-wrapper.properties") or ""
    m_timeout = re.search(r"^networkTimeout=(\d+)\s*$", wrapper_props, re.MULTILINE)
    timeout_ms = int(m_timeout.group(1)) if m_timeout else None
    rpt.check(timeout_ms is not None and timeout_ms >= 60000,
              f"gradle/wrapper/gradle-wrapper.properties: networkTimeout >= 60000ms (is {timeout_ms})",
              f"gradle/wrapper/gradle-wrapper.properties: networkTimeout={timeout_ms!r} missing or < 60000ms -- "
              f"the wrapper download timed out at 10000ms on job 12157; raise it (120000 set)")

    # Workflow watch: static-checks.yaml must trigger on changes to these
    # files (scripts/ci-*.py already covers ci-publish-apk.py, but pin the
    # literal paths so a workflow refactor can't silently drop the trigger).
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for rel in ("gradlew", "gradlew.bat", "gradle.properties",
                "gradle/wrapper/gradle-wrapper.jar",
                "gradle/wrapper/gradle-wrapper.properties",
                "scripts/ci-publish-apk.py"):
        # Quoted needle: bare 'gradlew' is a substring of 'gradlew.bat',
        # so an unquoted check false-passes when the gradlew watch drops.
        rpt.check(f"'{rel}'" in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (build-critical files guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {rel} -- "
                  f"the build-critical truncation guard would not run on changes there")

    readme = read_text(root, "README.md") or ""
    rpt.check("gradle/wrapper/gradle-wrapper.jar" in readme and "a5375b1" in readme and "networkTimeout" in readme,
              "README.md: documents the build-critical wrapper-files guard (a5375b1 truncation + networkTimeout floor)",
              "README.md: no longer documents the a5375b1 build-critical-files guard or the networkTimeout floor -- docs drift")


def check_ci_build_disk_prune(rpt, root):
    """Pin the pre-Gradle disk diagnostics + Gradle-home prune in CI.

    Three build attempts died at wrapper unzip (``No space left on
    device``, /root/.gradle) before Gradle started: the reused runner
    home accumulates dists/caches across jobs and nothing logged or
    reclaimed it. ``scripts/ci-build-apks.py`` must therefore, BEFORE
    the first gradlew invocation: resolve GRADLE_USER_HOME (default
    ~/.gradle), log disk usage (shutil.disk_usage + df), prune partial
    downloads and incomplete wrapper dists (no bin/gradle), and -- only
    when free space is below LOW_DISK_FREE_BYTES -- stale wrapper
    versions + the rebuildable caches/ tree. Removals go through a
    commonpath-confined safe_remove under the Gradle home only (never
    the workspace) and are best-effort. Structural code needles only.
    (Goal 11, task 29.)
    """
    rel = "scripts/ci-build-apks.py"
    ci_build = read_text(root, rel) or ""
    for needle, label in (
            ("def prune_gradle_home() -> None:", "prune_gradle_home definition"),
            ('os.path.expanduser("~/.gradle")', "default GRADLE_USER_HOME ~/.gradle resolution"),
            ("GRADLE_USER_HOME", "$GRADLE_USER_HOME override"),
            ("LOW_DISK_FREE_BYTES = 2 * 1024 * 1024 * 1024", "low-disk threshold (2 GiB) constant"),
            ("shutil.disk_usage", "disk_usage free-space probe"),
            ("\"*.part\"", "partial-download (*.part) prune"),
            ('os.path.join(hash_dir, "*", "bin", "gradle")', "incomplete-dist detection (no bin/gradle)"),
            ("os.path.commonpath([ap, gradle_home]) != gradle_home", "commonpath confinement to GRADLE_USER_HOME"),
            ("shutil.rmtree(ap)", "confined safe_remove rmtree"),
            ("_desired_wrapper_dir()", "desired wrapper version lookup (gradle-wrapper.properties)")):
        rpt.check(needle in ci_build,
                  f"{rel}: {label} ({needle!r})",
                  f"{rel}: {label} missing ({needle!r}) -- pre-Gradle disk prune was gutted; "
                  f"a filling runner ~/.gradle would again kill the wrapper unzip silently")
    # Aggressive (low-disk) branch: stale versions + rebuildable caches.
    rpt.check("free < LOW_DISK_FREE_BYTES" in ci_build
              and '"caches"' in ci_build
              and "rebuildable Gradle cache (low-disk prune)" in ci_build,
              f"{rel}: low-disk branch prunes stale wrapper versions + rebuildable caches/",
              f"{rel}: low-disk aggressive prune missing -- when free space is low only the light prune would run and the build would still die at wrapper unzip")
    # Ordering: the (indented, in-main) prune call precedes any gradlew run.
    i_prune = ci_build.find("\n    prune_gradle_home()\n")
    i_gradlew = ci_build.find('"./gradlew"')
    rpt.check(0 <= i_prune < i_gradlew,
              f"{rel}: prune_gradle_home() is called in main() BEFORE the first ./gradlew invocation",
              f"{rel}: prune call missing or ordered after gradlew -- the prune must run before the wrapper can die unpacking")
    # Safety: within the prune function, removals must never target ROOT.
    i0 = ci_build.find("def prune_gradle_home")
    i1 = ci_build.find("\ndef main()", i0) if i0 >= 0 else -1
    segment = ci_build[i0:i1] if 0 <= i0 < i1 else ""
    rpt.check(bool(segment) and "rmtree(ROOT" not in segment and "unlink(ROOT" not in segment
              and "safe_remove(ROOT" not in segment and segment.count("safe_remove(") >= 5,
              f"{rel}: prune removals go through confined safe_remove (>=5 sites), never ROOT/workspace",
              f"{rel}: prune segment missing, targets ROOT, or safe_remove sites dropped -- prune must stay confined to GRADLE_USER_HOME")
    # Workflow watch + README documentation.
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check("'scripts/ci-build-apks.py'" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches scripts/ci-build-apks.py (disk-prune guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch scripts/ci-build-apks.py -- the disk-prune guard would not run on changes there")
    readme = read_text(root, "README.md") or ""
    rpt.check("GRADLE_USER_HOME" in readme and "prunes partial downloads" in readme,
              "README.md: documents the pre-Gradle disk diagnostics/prune (GRADLE_USER_HOME)",
              "README.md: no longer documents the GRADLE_USER_HOME disk prune -- docs drift about what CI does before Gradle")


def check_ci_build_gradle_fallback(rpt, root):
    """Pin the GRADLE_USER_HOME fallback + INFRA-BLOCKED banner in ci-build-apks.py.

    Task 29 showed the runner workspace PVC at 100% (150MiB free) and /root
    also full, so the Gradle wrapper unzip dies with "No space left on device"
    before any Kotlin compiles (goal 11). Pruning ~/.gradle cannot help when
    the whole volume is full. Mitigation (task 30): when the default gradle
    home volume is critically low, prefer a container-local fallback path
    (e.g. /tmp/pocket-gradle-home, often a separate tmpfs mount) IF it has
    more free space, set os.environ["GRADLE_USER_HOME"] so ./gradlew uses it,
    and emit an explicit grep-able INFRA-BLOCKED banner when disk remains
    insufficient (workspace PVC or gradle home) so infra cause is unmistakable.
    Structural needles only.
    """
    rel = "scripts/ci-build-apks.py"
    ci_build = read_text(root, rel) or ""
    for needle, label in (
            ('FALLBACK_GRADLE_HOME = "/tmp/pocket-gradle-home"', "fallback gradle home constant (/tmp/pocket-gradle-home)"),
            ("def _pick_gradle_home()", "gradle-home resolver/fallback function"),
            ("def _emit_infra_blocked_if_low(", "INFRA-BLOCKED banner emitter function"),
            ("INFRA-BLOCKED: insufficient disk for Gradle build", "INFRA-BLOCKED banner string"),
            ('os.makedirs(chosen, exist_ok=True)\n        os.environ[\"GRADLE_USER_HOME\"] = chosen', "fallback creates dir and sets GRADLE_USER_HOME env for ./gradlew"),
            ("free_fallback > free_default", "fallback selected only when it has more free space"),
            ("gradle_home, used_fallback = _pick_gradle_home()", "prune_gradle_home uses the resolver/fallback (call-site wired)"),
            ('_log_disk_usage("after prune", gradle_home)\n    _emit_infra_blocked_if_low(gradle_home, "after prune")', "INFRA-BLOCKED banner emitted after prune (wired after disk log)"),
            ("INFRA-BLOCKED: workspace volume low on disk", "workspace-PVC low-disk INFRA-BLOCKED banner"),
            ("LOW_DISK_FREE_BYTES", "low-disk threshold referenced by fallback/banner")):
        rpt.check(needle in ci_build,
                  f"{rel}: {label} ({needle!r})",
                  f"{rel}: {label} missing ({needle!r}) -- PVC-full mitigation (fallback to /tmp + INFRA-BLOCKED banner) was gutted; "
                  f"runner disk exhaustion would again fail opaquely at wrapper unzip")
    # Fallback must be guarded by the critical-low condition, not unconditional.
    rpt.check("free_default is not None and free_default < LOW_DISK_FREE_BYTES" in ci_build
              and "use_fallback = True" in ci_build,
              f"{rel}: fallback is gated on default being critically low (< LOW_DISK_FREE_BYTES)",
              f"{rel}: fallback gating missing -- fallback must trigger only when the default gradle home is critically low")
    # Banner must name the real cause (runner PVC / host-side infra), not blame code.
    rpt.check("Runner workspace/PVC is likely full" in ci_build
              and "NOT a code/build-logic failure in Pocket" in ci_build,
              f"{rel}: INFRA-BLOCKED banner names runner PVC / not-a-code-failure cause",
              f"{rel}: INFRA-BLOCKED banner lost the infra-cause wording -- CI log would be ambiguous")
    # Workspace volume is checked too (build outputs land under ROOT/app/build).
    rpt.check("ws_free = _free_bytes(ROOT)" in ci_build
              and "ws_free < LOW_DISK_FREE_BYTES" in ci_build,
              f"{rel}: workspace (ROOT) free space checked against LOW_DISK_FREE_BYTES",
              f"{rel}: workspace free-space check missing -- a full PVC would still fail opaquely even with GRADLE_USER_HOME on /tmp")
    # README documents the fallback + banner.
    readme = read_text(root, "README.md") or ""
    rpt.check("/tmp/pocket-gradle-home" in readme and "INFRA-BLOCKED" in readme,
              "README.md: documents /tmp/pocket-gradle-home fallback and INFRA-BLOCKED banner",
              "README.md: no longer documents the gradle-home fallback / INFRA-BLOCKED banner -- docs drift about the PVC-full mitigation")


def check_ci_build_workspace_fail_fast(rpt, root):
    """Pin the workspace-PVC fail-fast in ci-build-apks.py (goal 13 task 32).

    ``prune_gradle_home()`` logs/banners when the runner PVC is full but
    does NOT exit: the job then spends minutes in Gradle (wrapper
    download/unzip, testDebugUnitTest, assembleRelease) only to die with
    a generic "No space left on device". The build must instead detect a
    critically-low workspace (ROOT) free space AFTER prune and exit early
    with the INFRA-BLOCKED banner + nonzero code BEFORE the first gradlew
    invocation, so full-PVC jobs fail in seconds with an unambiguous
    infra cause. Structural needles only (segment-scoped to the function
    so a needle can't be satisfied by prune_gradle_home's own workspace
    check).
    """
    rel = "scripts/ci-build-apks.py"
    ci_build = read_text(root, rel) or ""
    # Segment-scope to the fail-fast function body (def .. next def).
    i0 = ci_build.find("def fail_fast_if_workspace_low_disk() -> None:")
    i1 = ci_build.find("\ndef ", i0 + 1) if i0 >= 0 else -1
    seg = ci_build[i0:i1] if 0 <= i0 < i1 else ""
    rpt.check(bool(seg),
              f"{rel}: fail_fast_if_workspace_low_disk() function exists",
              f"{rel}: fail_fast_if_workspace_low_disk() function missing -- workspace-PVC fail-fast was gutted")
    for needle, label in (
            ("free = _free_bytes(ROOT)", "workspace ROOT free-space probe"),
            ("free < LOW_DISK_FREE_BYTES", "critically-low threshold check (ROOT)"),
            ("sys.exit(2)", "nonzero fail-fast exit code"),
            ("INFRA-BLOCKED: insufficient disk for Gradle build", "INFRA-BLOCKED banner string"),
            ("  context: workspace ROOT critically low before Gradle", "workspace fail-fast context string"),
            ("  root: {ROOT}", "banner reports ROOT path"),
            ("Runner workspace/PVC is likely full (host-side infra).", "infra-cause wording (PVC)"),
            ("NOT a code/build-logic failure in Pocket.", "not-a-code-failure wording")):
        rpt.check(needle in seg,
                  f"{rel}: fail_fast body: {label} ({needle!r})",
                  f"{rel}: fail_fast body: {label} missing ({needle!r}) -- workspace-PVC fail-fast was gutted; "
                  f"a full runner PVC would again waste minutes in Gradle before dying opaquely")

    # Ordering: prune -> fail_fast -> first gradlew (all in main).
    i_prune = ci_build.find("\n    prune_gradle_home()\n")
    i_failfast = ci_build.find("\n    fail_fast_if_workspace_low_disk()\n")
    i_gradlew = ci_build.find('"./gradlew"')
    rpt.check(0 <= i_prune < i_failfast < i_gradlew,
              f"{rel}: fail_fast_if_workspace_low_disk() called after prune_gradle_home() and BEFORE first ./gradlew in main()",
              f"{rel}: workspace fail-fast missing or mis-ordered (prune@{i_prune} failfast@{i_failfast} gradlew@{i_gradlew}) -- "
              f"must exit before Gradle on a full PVC")

    # Lightweight python self-check (no Gradle) is wired and exercises the fail-fast.
    rpt.check("def _self_check() -> int:" in ci_build and "--self-check" in ci_build,
              f"{rel}: lightweight --self-check mode exists (no Gradle)",
              f"{rel}: --self-check mode missing -- no lightweight python self-check for the fail-fast path")
    rpt.check("fail_fast_if_workspace_low_disk()" in ci_build and "sys.exit(_self_check())" in ci_build,
              f"{rel}: --self-check invokes _self_check() and exercises fail_fast_if_workspace_low_disk()",
              f"{rel}: self-check does not wire fail_fast_if_workspace_low_disk() -- self-check would not cover the fail-fast")
    rpt.check('self-check: PASS' in ci_build and "exit 2 with INFRA-BLOCKED banner" in ci_build,
              f"{rel}: self-check asserts exit 2 + INFRA-BLOCKED banner and prints PASS",
              f"{rel}: self-check missing exit-2/banner/PASS assertions -- lightweight self-check is hollow")

    readme = read_text(root, "README.md") or ""
    rpt.check("fail_fast_if_workspace_low_disk" in readme and "INFRA-BLOCKED" in readme,
              "README.md: documents the workspace-PVC fail-fast (fail_fast_if_workspace_low_disk / INFRA-BLOCKED)",
              "README.md: no longer documents the workspace-PVC fail-fast -- docs drift about the pre-Gradle PVC guard")


def check_ci_build_wrapper_retry(rpt, root):
    """Pin the wrapper-download-failure retry-once in ci-build-apks.py (goal 51, task 77).

    The Gradle wrapper download flaked twice on the runner (job 12157:
    Read timed out at the old 10s networkTimeout; job 12234: SSL read
    timeout at 120s, API rerun green) before any Kotlin compiled. Both
    gradlew invocations must therefore stream live (Popen, stderr merged,
    line-by-line echo with only a bounded retained tail) and retry ONCE
    only when the tail proves a wrapper-download network failure
    (_is_wrapper_download_failure: timeout markers alone, or download
    context + a network-failure marker). Real compile/unit-test failures
    must never be blind-retried. The --self-check must cover predicate
    cases for both polarities. Structural needles only.
    """
    rel = "scripts/ci-build-apks.py"
    ci_build = read_text(root, rel) or ""
    # Predicate segment (def .. next def at top level).
    i0 = ci_build.find("def _is_wrapper_download_failure(output: str) -> bool:")
    i1 = ci_build.find("\ndef ", i0 + 1) if i0 >= 0 else -1
    seg_p = ci_build[i0:i1] if 0 <= i0 < i1 else ""
    rpt.check(bool(seg_p),
              f"{rel}: _is_wrapper_download_failure() predicate exists",
              f"{rel}: _is_wrapper_download_failure() missing -- wrapper-download retry predicate was gutted")
    for needle, label in (
            ('"Read timed out"', "Read timed out marker"),
            ('"Connect timed out"', "Connect timed out marker"),
            ('"SocketTimeoutException"', "SocketTimeoutException marker"),
            ('"Downloading https://services.gradle.org/distributions/"', "wrapper-download context marker"),
            ('"SSLHandshakeException"', "network-failure (SSL) marker"),
            ("if any(marker in output for marker in _WRAPPER_TIMEOUT_MARKERS):", "timeout markers conclusive alone"),
            ("return has_context and has_failure", "context+failure conjunction (no blind retry on context alone)"),
            ("if not output:", "empty output is not a wrapper failure")):
        rpt.check(needle in seg_p or needle in ci_build,
                  f"{rel}: wrapper-failure predicate: {label} ({needle!r})",
                  f"{rel}: wrapper-failure predicate: {label} missing ({needle!r}) -- retry predicate was gutted or loosened toward blind retries")
    # _run_gradlew segment (def .. def main).
    j0 = ci_build.find("def _run_gradlew(cmd: list[str]) -> int:")
    j1 = ci_build.find("\ndef main()", j0 + 1) if j0 >= 0 else -1
    seg_r = ci_build[j0:j1] if 0 <= j0 < j1 else ""
    rpt.check(bool(seg_r),
              f"{rel}: _run_gradlew() streaming helper exists",
              f"{rel}: _run_gradlew() missing -- gradlew invocations must stream via the retry helper")
    for needle, label in (
            ("subprocess.Popen(", "Popen streaming invocation"),
            ("stderr=subprocess.STDOUT", "stderr merged into the single drained pipe"),
            ("for line in proc.stdout:", "line-by-line drain of merged output"),
            ('print(line, end="", flush=True)', "live streaming echo preserved"),
            ("parts: deque[str] = deque()", "bounded tail accumulator"),
            ("while stored > GRADLE_OUTPUT_TAIL_CHARS and parts:", "tail bounded at GRADLE_OUTPUT_TAIL_CHARS"),
            ("parts[0] = first[overflow:]", "oversized single line sliced into the bounded tail"),
            ('tail = "".join(parts)', "retained tail fed to the predicate"),
            ("if attempts >= 2 or not _is_wrapper_download_failure(tail):", "retry gated on marker match, at most once"),
            ('"=== gradlew wrapper download failure detected; retrying once ==="', "retry banner"),
            ("attempt {attempts + 1} of 2", "retry attempt announcement")):
        rpt.check(needle in seg_r,
                  f"{rel}: _run_gradlew: {label} ({needle!r})",
                  f"{rel}: _run_gradlew: {label} missing ({needle!r}) -- streaming/retry-once wrapper-download handling was gutted")
    # Segment ordering: stream -> wait -> predicate -> banner.
    idx = [seg_r.find(n) for n in ("for line in proc.stdout:", "returncode = proc.wait()",
                                   "_is_wrapper_download_failure(tail)",
                                   "gradlew wrapper download failure detected")]
    rpt.check(all(i >= 0 for i in idx) and idx == sorted(idx),
              f"{rel}: _run_gradlew ordering stream<wait<predicate<retry banner",
              f"{rel}: _run_gradlew ordering broken (indices {idx}) -- must drain, wait, predicate-check, then retry")
    rpt.check("GRADLE_OUTPUT_TAIL_CHARS = 200_000" in ci_build,
              f"{rel}: GRADLE_OUTPUT_TAIL_CHARS pinned at 200_000",
              f"{rel}: GRADLE_OUTPUT_TAIL_CHARS missing/changed -- retained output tail must stay bounded at 200_000 chars")
    # Both gradlew invocations go through the helper; no bare run remains.
    rpt.check(ci_build.count("_run_gradlew(") >= 3
              and 'subprocess.run(["./gradlew"' not in ci_build
              and "subprocess.run(cmd, cwd=ROOT)" not in ci_build,
              f"{rel}: both gradlew invocations use _run_gradlew (no bare subprocess.run gradlew)",
              f"{rel}: a gradlew invocation bypasses _run_gradlew (bare subprocess.run) -- wrapper-download retry would be skipped there")
    # --self-check covers predicate cases of both polarities.
    rpt.check("_is_wrapper_download_failure(output)" in ci_build
              and '"java.net.SocketTimeoutException: Read timed out", True' in ci_build
              and '"No space left on device", False' in ci_build
              and '("", False)' in ci_build
              and "wrapper-download-failure predicate cases (3 retry / 5 no-retry)" in ci_build,
              f"{rel}: --self-check exercises _is_wrapper_download_failure retry/no-retry cases",
              f"{rel}: --self-check wrapper-predicate cases missing/gutted -- retry polarity is untested lightweight")
    # Workflow watch + README documentation.
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check("'scripts/ci-build-apks.py'" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches scripts/ci-build-apks.py (wrapper-retry guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch scripts/ci-build-apks.py -- the wrapper-retry guard would not run on changes there")
    readme = read_text(root, "README.md") or ""
    rpt.check("_run_gradlew()" in readme and "_is_wrapper_download_failure()" in readme
              and "retried **once, only**" in readme and "GRADLE_OUTPUT_TAIL_CHARS" in readme,
              "README.md: documents _run_gradlew once-only wrapper-download retry",
              "README.md: no longer documents the _run_gradlew wrapper-download retry -- docs drift about CI retry behaviour")


def check_datastore_inference_config_fail_soft(rpt, root):
    """DataStoreHelper inference config + remote agents reads must fail soft (task 85).

    getInferenceConfig previously decoded JSON and unwrapped the apiKey with no
    try/catch -- it was the only DataStore getter without fail-soft. Corrupt
    JSON or an invalidated Keystore key (SecretWrapException from
    KeystoreWrap.unwrap) crashed MainActivity on every launch, the Inference
    settings screen, and every trigger's readConfig path. Fix: inside the
    Flow.map, decode failure logs Log.w and falls back to InferenceConfig();
    apiKey unwrap failure logs Log.w and clears only apiKey while preserving
    the decoded fields (baseUrl/model/systemPrompt/darkMode); CancellationException
    (FQCN) is rethrown before both generic catches. getRemoteAgents keeps its
    decode fallback but now unwraps per agent, so one invalidated key clears
    only that agent's apiKey instead of collapsing the whole registry to
    emptyList (which a subsequent re-save would persist, wiping all agents).
    Segment-scoped structural needles only; the segment is bounded and the
    strings never appear in the file's comments.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    rel = f"{pkg}/datastore/DataStoreHelper.kt"
    text = read_text(root, rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    if text is None:
        rpt.fail(f"{rel} MISSING (datastore inference fail-soft guard)")
        return
    rpt.check("import android.util.Log" in text,
              f"{rel}: imports android.util.Log for corrupt/unwrap warnings",
              f"{rel}: missing android.util.Log import -- corrupt config/unwrap failures must be logged")
    rpt.check('private const val TAG = "DataStoreHelper"' in text,
              f"{rel}: defines private const TAG DataStoreHelper",
              f"{rel}: missing DataStoreHelper TAG const")

    inf_anchor = text.find("suspend fun getInferenceConfig(context: Context): Flow<InferenceConfig> {")
    rc_anchor_for_seg = text.find("suspend fun readConfig(context: Context): InferenceConfig {")
    inf_end = rc_anchor_for_seg if (inf_anchor >= 0 and rc_anchor_for_seg > inf_anchor) else (inf_anchor + 2600)
    inf_seg = text[inf_anchor:inf_end] if inf_anchor >= 0 else ""
    rpt.check(inf_anchor >= 0,
              f"{rel}: getInferenceConfig(context) present (fail-soft guard anchor)",
              f"{rel}: getInferenceConfig(context) missing -- fail-soft guard anchor not found")
    inf_chain = [
        "val decoded = try {",
        "decodeFromString(InferenceConfig.serializer(), jsonString)",
        "catch (e: kotlinx.coroutines.CancellationException)",
        "throw e",
        "catch (e: Exception)",
        'Log.w(TAG, "corrupt inference config; falling back to defaults", e)',
        "return@map InferenceConfig()",
        "val apiKey = try {",
        "KeystoreWrap.unwrap(decoded.apiKey)",
        "catch (e: kotlinx.coroutines.CancellationException)",
        "throw e",
        "catch (e: Exception)",
        'Log.w(TAG, "inference apiKey unwrap failed; keeping config with empty apiKey", e)',
        '""',
        "decoded.copy(apiKey = apiKey)",
    ]
    idxs = []
    pos = 0
    for needle in inf_chain:
        i = inf_seg.find(needle, pos)
        idxs.append(i)
        if i < 0:
            break
        pos = i + len(needle)
    rpt.check(bool(inf_seg) and len(idxs) == len(inf_chain) and all(i >= 0 for i in idxs),
              f"{rel}: getInferenceConfig decode try < CE rethrow < generic Log.w/default, then unwrap try < CE rethrow < generic Log.w/empty apiKey < preserved copy",
              f"{rel}: getInferenceConfig fail-soft chain broken {list(zip(inf_chain, idxs))} -- corrupt JSON must default and unwrap failure must clear only apiKey")
    rpt.check(inf_seg.count("KeystoreWrap.unwrap(") == 1,
              f"{rel}: getInferenceConfig unwraps exactly once (inside the guarded try)",
              f"{rel}: getInferenceConfig KeystoreWrap.unwrap count != 1 -- all unwraps must be guarded")
    rpt.check(inf_seg.count("decodeFromString(InferenceConfig.serializer()") == 1,
              f"{rel}: getInferenceConfig decodes exactly once (inside the guarded try)",
              f"{rel}: getInferenceConfig decode count != 1 -- decode must be guarded")
    rpt.check(inf_seg.count("kotlinx.coroutines.CancellationException") == 2,
              f"{rel}: getInferenceConfig rethrows CancellationException before both generic catches",
              f"{rel}: expected 2 CancellationException rethrows (decode + unwrap) in getInferenceConfig")

    ra_anchor = text.find("suspend fun getRemoteAgents(context: Context): List<RemoteAgent> {")
    ra_seg = text[ra_anchor:ra_anchor + 1800] if ra_anchor >= 0 else ""
    rpt.check(ra_anchor >= 0,
              f"{rel}: getRemoteAgents(context) present (fail-soft guard anchor)",
              f"{rel}: getRemoteAgents(context) missing -- fail-soft guard anchor not found")
    ra_chain = [
        "val decoded = try {",
        "decodeFromString<List<RemoteAgent>>(jsonString)",
        "catch (e: kotlinx.coroutines.CancellationException)",
        "catch (e: Exception)",
        'Log.w(TAG, "corrupt remote agents config; falling back to empty registry", e)',
        "return emptyList()",
        "return decoded.map { agent ->",
        "try {",
        "agent.copy(apiKey = KeystoreWrap.unwrap(agent.apiKey))",
        "catch (e: kotlinx.coroutines.CancellationException)",
        "catch (e: Exception)",
        "Log.w(TAG, \"remote agent '${agent.name}' apiKey unwrap failed; keeping agent with empty apiKey\", e)",
        'agent.copy(apiKey = "")',
    ]
    idxs2 = []
    pos = 0
    for needle in ra_chain:
        i = ra_seg.find(needle, pos)
        idxs2.append(i)
        if i < 0:
            break
        pos = i + len(needle)
    rpt.check(bool(ra_seg) and len(idxs2) == len(ra_chain) and all(i >= 0 for i in idxs2),
              f"{rel}: getRemoteAgents decode try/CE/generic-log-emptyList then per-agent try/CE/generic-log-clear-apiKey",
              f"{rel}: getRemoteAgents per-agent unwrap guard chain broken {list(zip(ra_chain, idxs2))} -- one bad key must clear only that agent")
    rpt.check(ra_seg.count("KeystoreWrap.unwrap(") == 1,
              f"{rel}: getRemoteAgents unwraps per agent exactly once (inside the guarded try)",
              f"{rel}: getRemoteAgents KeystoreWrap.unwrap count != 1 -- per-agent guard expects one unwrap in the map")
    rpt.check(ra_seg.count("kotlinx.coroutines.CancellationException") == 3,
              f"{rel}: getRemoteAgents rethrows CancellationException before read+decode+unwrap generic catches",
              f"{rel}: expected 3 CancellationException rethrows in getRemoteAgents (read + decode + unwrap)")
    rpt.check("decoded.map { it.copy(apiKey = KeystoreWrap.unwrap(it.apiKey)) }" not in text,
              f"{rel}: old whole-registry unwrap map (one bad key -> empty registry) is gone",
              f"{rel}: old unguarded whole-list unwrap restored -- one bad key would wipe the registry")

    # Task 88: getTelemetryConfig/getPermissionOptIns are suspend getters (direct
    # DataStore read, not Flow.map) that must rethrow CancellationException (FQCN)
    # before the generic decode-failure catch and log the corrupt payload.
    for fn_name, default_ctor, log_msg in [
        ("getTelemetryConfig", "TelemetryConfig()", "corrupt telemetry config; falling back to defaults"),
        ("getPermissionOptIns", "PermissionOptIns()", "corrupt permission opt-ins; falling back to defaults"),
    ]:
        anchor = text.find(f"suspend fun {fn_name}(context: Context):")
        seg = text[anchor:anchor + 950] if anchor >= 0 else ""
        rpt.check(anchor >= 0,
                  f"{rel}: {fn_name}(context) present (fail-soft guard anchor)",
                  f"{rel}: {fn_name}(context) missing -- fail-soft guard anchor not found")
        chain = [
            "return try {",
            "decodeFromString<",
            "catch (e: kotlinx.coroutines.CancellationException)",
            "throw e",
            "catch (e: Exception)",
            f'Log.w(TAG, "{log_msg}", e)',
            default_ctor,
        ]
        idxs = []
        pos = 0
        for needle in chain:
            i = seg.find(needle, pos)
            idxs.append(i)
            if i < 0:
                break
            pos = i + len(needle)
        rpt.check(bool(seg) and len(idxs) == len(chain) and all(i >= 0 for i in idxs),
                  f"{rel}: {fn_name} decode try < CE rethrow < generic Log.w/default ({default_ctor})",
                  f"{rel}: {fn_name} fail-soft chain broken {list(zip(chain, idxs))} -- corrupt JSON must log and default, and CancellationException must rethrow")
        rpt.check(seg.count("kotlinx.coroutines.CancellationException") >= 1,
                  f"{rel}: {fn_name} rethrows CancellationException before generic catch",
                  f"{rel}: {fn_name} missing CancellationException rethrow -- coroutine cancellation must not be swallowed")

    # Task 101: DataStore .first() reads must be guarded (IO/corruption IOException
    # escapes decode/unwrap guards when .first() is outside try/catch).
    rc_anchor = text.find("suspend fun readConfig(context: Context): InferenceConfig {")
    rc_seg = text[rc_anchor:rc_anchor + 500] if rc_anchor >= 0 else ""
    rpt.check(rc_anchor >= 0,
              f"{rel}: readConfig(context) present (DataStore read guard anchor)",
              f"{rel}: readConfig(context) missing -- DataStore read guard anchor not found")
    rc_chain = [
        "return try {",
        "getInferenceConfig(context).first()",
        "catch (e: kotlinx.coroutines.CancellationException)",
        "throw e",
        "catch (e: Exception)",
        'Log.w(TAG, "inference config DataStore read failed; falling back to defaults", e)',
        "InferenceConfig()",
    ]
    idxs = []; pos = 0
    for needle in rc_chain:
        i = rc_seg.find(needle, pos); idxs.append(i)
        if i < 0: break
        pos = i + len(needle)
    rpt.check(bool(rc_seg) and len(idxs) == len(rc_chain) and all(i >= 0 for i in idxs),
              f"{rel}: readConfig wraps getInferenceConfig().first() in try < CE rethrow < generic Log.w/default",
              f"{rel}: readConfig DataStore read guard broken {list(zip(rc_chain, idxs))} -- getInferenceConfig().first() IO/corruption must not escape")

    cs_anchor = text.find("suspend fun getCurrentSessionId(context: Context): String? {")
    cs_seg = text[cs_anchor:cs_anchor + 500] if cs_anchor >= 0 else ""
    rpt.check(cs_anchor >= 0,
              f"{rel}: getCurrentSessionId(context) present (DataStore read guard anchor)",
              f"{rel}: getCurrentSessionId(context) missing -- DataStore read guard anchor not found")
    cs_chain = [
        "return try {",
        "context.dataStore.data.first()[CURRENT_SESSION_ID_KEY]",
        "catch (e: kotlinx.coroutines.CancellationException)",
        "throw e",
        "catch (e: Exception)",
        'Log.w(TAG, "current session id DataStore read failed; falling back to null", e)',
        "null",
    ]
    idxs = []; pos = 0
    for needle in cs_chain:
        i = cs_seg.find(needle, pos); idxs.append(i)
        if i < 0: break
        pos = i + len(needle)
    rpt.check(bool(cs_seg) and len(idxs) == len(cs_chain) and all(i >= 0 for i in idxs),
              f"{rel}: getCurrentSessionId wraps dataStore.data.first() in try < CE rethrow < generic Log.w/null",
              f"{rel}: getCurrentSessionId DataStore read guard broken {list(zip(cs_chain, idxs))} -- IO/corruption must not crash session resume")

    # getRemoteAgents: the .first() read must be guarded (decode guard exists below it).
    ra_read_chain = [
        "val jsonString = try {",
        "context.dataStore.data.first()[REMOTE_AGENTS_KEY]",
        "catch (e: kotlinx.coroutines.CancellationException)",
        "throw e",
        "catch (e: Exception)",
        'Log.w(TAG, "remote agents DataStore read failed; falling back to empty registry", e)',
        "return emptyList()",
    ]
    idxs = []; pos = 0
    for needle in ra_read_chain:
        i = ra_seg.find(needle, pos); idxs.append(i)
        if i < 0: break
        pos = i + len(needle)
    rpt.check(bool(ra_seg) and len(idxs) == len(ra_read_chain) and all(i >= 0 for i in idxs),
              f"{rel}: getRemoteAgents wraps dataStore.data.first() in try < CE rethrow < generic Log.w/emptyList",
              f"{rel}: getRemoteAgents DataStore read guard broken {list(zip(ra_read_chain, idxs))} -- IO/corruption must not crash registry reads")

    # getTelemetryConfig/getPermissionOptIns: .first() read must be guarded (decode guard exists below it).
    for fn_name, key_name, log_msg, default_ret in [
        ("getTelemetryConfig", "TELEMETRY_CONFIG_KEY", "telemetry config DataStore read failed; falling back to defaults", "return TelemetryConfig()"),
        ("getPermissionOptIns", "PERMISSION_OPT_INS_KEY", "permission opt-ins DataStore read failed; falling back to defaults", "return PermissionOptIns()"),
    ]:
        anchor = text.find(f"suspend fun {fn_name}(context: Context):")
        seg = text[anchor:anchor + 950] if anchor >= 0 else ""
        read_chain = [
            "val jsonString = try {",
            f"context.dataStore.data.first()[{key_name}]",
            "catch (e: kotlinx.coroutines.CancellationException)",
            "throw e",
            "catch (e: Exception)",
            f'Log.w(TAG, "{log_msg}", e)',
            default_ret,
        ]
        idxs = []; pos = 0
        for needle in read_chain:
            i = seg.find(needle, pos); idxs.append(i)
            if i < 0: break
            pos = i + len(needle)
        rpt.check(bool(seg) and len(idxs) == len(read_chain) and all(i >= 0 for i in idxs),
                  f"{rel}: {fn_name} wraps dataStore.data.first() in try < CE rethrow < generic Log.w/default",
                  f"{rel}: {fn_name} DataStore read guard broken {list(zip(read_chain, idxs))} -- IO/corruption must not crash callers")

    # Task 102: SeedConfig.kt and TriggerStore.kt DataStore .first() reads must be
    # guarded (CE rethrow + Log.w + safe fallback). SeedConfig runs at startup /
    # explicit import so an unguarded .first() can crash onCreate or the import
    # screen on DataStore IO/corruption; TriggerStore.load() had .first() outside
    # its decode try so IO escaped the fail-closed path (task 82 intent broken).
    seed_rel = f"{pkg}/datastore/SeedConfig.kt"
    seed = read_text(root, seed_rel)
    if seed is None:
        rpt.fail(f"{seed_rel} MISSING (datastore first-read guard task 102)")
    else:
        rpt.check('import android.util.Log' in seed,
                  f"{seed_rel}: imports android.util.Log (DataStore read failure warnings)",
                  f"{seed_rel}: missing android.util.Log import -- DataStore read failures must be logged")
        rpt.check('private const val TAG = "SeedConfig"' in seed,
                  f"{seed_rel}: defines private const TAG SeedConfig",
                  f"{seed_rel}: missing SeedConfig TAG const")
        # appliedImportVersion: return null on read failure
        aiv_anchor = seed.find("suspend fun appliedImportVersion(context: Context): String? = try {")
        aiv_seg = seed[aiv_anchor:aiv_anchor + 450] if aiv_anchor >= 0 else ""
        aiv_chain = [
            "suspend fun appliedImportVersion(context: Context): String? = try {",
            "context.dataStore.data.first()[IMPORTED_VERSION_KEY]",
            "catch (e: kotlinx.coroutines.CancellationException)",
            "throw e",
            "catch (e: Exception)",
            'Log.w(TAG, "applied import version DataStore read failed; falling back to null", e)',
            "null",
        ]
        idxs = []; pos = 0
        for needle in aiv_chain:
            i = aiv_seg.find(needle, pos); idxs.append(i)
            if i < 0: break
            pos = i + len(needle)
        rpt.check(bool(aiv_seg) and len(idxs) == len(aiv_chain) and all(i >= 0 for i in idxs),
                  f"{seed_rel}: appliedImportVersion wraps dataStore.data.first() in try < CE rethrow < Log.w/null",
                  f"{seed_rel}: appliedImportVersion DataStore read guard broken {list(zip(aiv_chain, idxs))} -- IO/corruption must not crash callers")
        # seedConfigIfPresent: skip seed apply on read failure (no-op, no startup crash/reapply risk)
        scp_anchor = seed.find("val applied = try {")
        scp_seg = seed[scp_anchor:scp_anchor + 500] if scp_anchor >= 0 else ""
        scp_chain = [
            "val applied = try {",
            "context.dataStore.data.first()[SEEDED_VERSION_KEY] ?: \"\"",
            "catch (e: kotlinx.coroutines.CancellationException)",
            "throw e",
            "catch (e: Exception)",
            'Log.w(TAG, "seed version DataStore read failed; skipping seed apply", e)',
            "return // fail closed: do not risk reapplying or crashing startup on IO",
        ]
        idxs = []; pos = 0
        for needle in scp_chain:
            i = scp_seg.find(needle, pos); idxs.append(i)
            if i < 0: break
            pos = i + len(needle)
        rpt.check(bool(scp_seg) and len(idxs) == len(scp_chain) and all(i >= 0 for i in idxs),
                  f"{seed_rel}: seedConfigIfPresent wraps seed version first() in try < CE rethrow < Log.w/return-no-op",
                  f"{seed_rel}: seedConfigIfPresent seed-version read guard broken {list(zip(scp_chain, idxs))} -- startup must not crash/reapply on DataStore IO")
        # applyImportedConfig: treat as unapplied on read failure (explicit user action may proceed)
        aic_anchor = seed.find("    val applied = try {", scp_anchor + 1 if scp_anchor >= 0 else 0)
        aic_seg = seed[aic_anchor:aic_anchor + 550] if aic_anchor >= 0 else ""
        aic_chain = [
            "val applied = try {",
            "context.dataStore.data.first()[IMPORTED_VERSION_KEY] ?: \"\"",
            "catch (e: kotlinx.coroutines.CancellationException)",
            "throw e",
            "catch (e: Exception)",
            'Log.w(TAG, "imported version DataStore read failed; treating as unapplied", e)',
            "\"\" // explicit user action: prefer proceeding over blocking on transient read failure",
        ]
        idxs = []; pos = 0
        for needle in aic_chain:
            i = aic_seg.find(needle, pos); idxs.append(i)
            if i < 0: break
            pos = i + len(needle)
        rpt.check(bool(aic_seg) and len(idxs) == len(aic_chain) and all(i >= 0 for i in idxs),
                  f"{seed_rel}: applyImportedConfig wraps imported version first() in try < CE rethrow < Log.w/treat-unapplied",
                  f"{seed_rel}: applyImportedConfig imported-version read guard broken {list(zip(aic_chain, idxs))} -- explicit import must not crash on DataStore IO")
        # Task 103: seedConfigIfPresent() must not crash startup when a save/edit
        # fails (DataStore IO / Keystore / etc.). The apply block (4 save* calls +
        # final SEEDED_VERSION_KEY edit) is wrapped in try/CE-rethrow/generic-catch
        # that logs and returns without marking the version applied, so the seed is
        # retried next launch. Version key stays unapplied on any non-CE failure.
        scp_apply_anchor = seed.find("try {\n        val saved = (seed.inference?.let { saveInferenceConfig(context, it) } ?: true)")
        scp_apply_seg = seed[scp_apply_anchor:scp_apply_anchor + 1300] if scp_apply_anchor >= 0 else ""
        scp_apply_chain = [
            "try {",
            "val saved = (seed.inference?.let { saveInferenceConfig(context, it) } ?: true) &&",
            "(seed.remoteAgents?.let { saveRemoteAgents(context, it) } ?: true) &&",
            "(seed.telemetry?.let { saveTelemetryConfig(context, it) } ?: true) &&",
            "(seed.permissions?.let { savePermissionOptIns(context, it) } ?: true)",
            'Log.w(TAG, "seed apply incomplete; leaving version unapplied for retry next launch")',
            "return",
            "context.dataStore.edit { prefs ->",
            "prefs[SEEDED_VERSION_KEY] = version",
            "catch (e: kotlinx.coroutines.CancellationException)",
            "throw e",
            "catch (e: Exception)",
            'Log.w(TAG, "seed apply failed; leaving version unapplied for retry next launch", e)',
            "return",
        ]
        idxs = []; pos = 0
        for needle in scp_apply_chain:
            i = scp_apply_seg.find(needle, pos); idxs.append(i)
            if i < 0: break
            pos = i + len(needle)
        rpt.check(bool(scp_apply_seg) and len(idxs) == len(scp_apply_chain) and all(i >= 0 for i in idxs),
                  f"{seed_rel}: seedConfigIfPresent wraps save*/edit apply in try < CE rethrow < Log.w/return (version unapplied for retry)",
                  f"{seed_rel}: seedConfigIfPresent save/edit apply guard broken {list(zip(scp_apply_chain, idxs))} -- startup must not crash on seed apply DataStore IO (task 103)")
        # Task 105: save* became fail-soft (returns false instead of throwing),
        # so both apply paths MUST consult the results before writing their
        # version key -- otherwise a silently failed save would be marked
        # applied and never retried (seed) or reported as success (import).
        rpt.check("if (!saved) {" in scp_apply_seg and "if (!saved)" in seed,
                  f"{seed_rel}: apply paths check the saved result before writing the version key (task 105)",
                  f"{seed_rel}: saved-result gate missing -- fail-soft save* would let a failed write be marked applied")
        # 4-space indent pins applyImportedConfig's copy (seedConfigIfPresent's
        # is inside a try at 8-space indent, matched via scp_apply_seg above).
        aic_save_anchor = seed.find("\n    val saved = (seed.inference?.let { saveInferenceConfig(context, it) } ?: true)")
        aic_save_seg = seed[aic_save_anchor:aic_save_anchor + 700] if aic_save_anchor >= 0 else ""
        aic_save_chain = [
            "(seed.telemetry?.let { saveTelemetryConfig(context, it) } ?: true) &&",
            "(seed.permissions?.let { savePermissionOptIns(context, it) } ?: true)",
            'if (!saved) throw IllegalStateException("config persistence failed; import not marked applied")',
            "context.dataStore.edit { prefs ->",
            "prefs[IMPORTED_VERSION_KEY] = version",
            "return true",
        ]
        idxs = []; pos = 0
        for needle in aic_save_chain:
            i = aic_save_seg.find(needle, pos); idxs.append(i)
            if i < 0: break
            pos = i + len(needle)
        rpt.check(bool(aic_save_seg) and len(idxs) == len(aic_save_chain) and all(i >= 0 for i in idxs),
                  f"{seed_rel}: applyImportedConfig throws on a failed save* before marking IMPORTED_VERSION_KEY (task 105)",
                  f"{seed_rel}: applyImportedConfig saved-result gate broken {list(zip(aic_save_chain, idxs))} -- an explicit import must not silently report success on persistence failure")
        rpt.check(seed.count("kotlinx.coroutines.CancellationException") >= 5,
                  f"{seed_rel}: CancellationException rethrow present for all DataStore .first() read guards + seed apply guard (+ existing catches)",
                  f"{seed_rel}: expected >=5 CancellationException mentions -- each read/apply guard must rethrow CE")
        rpt.check(seed.count("dataStore.data.first()") == 3,
                  f"{seed_rel}: exactly 3 dataStore.data.first() reads (all guarded: appliedImportVersion/seedConfigIfPresent/applyImportedConfig)",
                  f"{seed_rel}: expected exactly 3 dataStore.data.first() reads but found {seed.count('dataStore.data.first()')} -- unguarded read added?")
        rpt.check(seed_rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {seed_rel} (datastore first-read guard task 102)",
                  f".gitea/workflows/static-checks.yaml: missing {seed_rel} watch -- the first-read guard would not run on changes there")

    trig_rel = f"{pkg}/triggers/TriggerStore.kt"
    trig = read_text(root, trig_rel)
    if trig is None:
        rpt.fail(f"{trig_rel} MISSING (trigger-store DataStore first-read guard task 102)")
    else:
        load_anchor = trig.find("suspend fun load(context: Context): List<TriggerRule> {")
        load_seg = trig[load_anchor:load_anchor + 900] if load_anchor >= 0 else ""
        # .first() must be inside the try that fails closed (not before it)
        trig_chain = [
            "return try {",
            "context.dataStore.data.first()[KEY] ?: return defaultRules()",
            "json.decodeFromString<List<TriggerRule>>(raw)",
            "catch (e: kotlinx.coroutines.CancellationException)",
            "throw e",
            "catch (e: Exception)",
            'Log.w(TAG, "corrupt trigger rules; failing closed with no rules", e)',
            "emptyList()",
        ]
        idxs = []; pos = 0
        for needle in trig_chain:
            i = load_seg.find(needle, pos); idxs.append(i)
            if i < 0: break
            pos = i + len(needle)
        rpt.check(bool(load_seg) and len(idxs) == len(trig_chain) and all(i >= 0 for i in idxs),
                  f"{trig_rel}: load() reads dataStore.data.first() inside try < CE rethrow < generic fail-closed (task 102)",
                  f"{trig_rel}: load() DataStore read not guarded inside fail-closed try {list(zip(trig_chain, idxs))} -- IO must fail closed, not escape")
        # No unguarded .first() outside the try: the only .first() is the one in the chain.
        rpt.check(trig.count("dataStore.data.first()") == 1,
                  f"{trig_rel}: exactly one dataStore.data.first() read (guarded inside load try)",
                  f"{trig_rel}: expected exactly 1 dataStore.data.first() but found {trig.count('dataStore.data.first()')} -- unguarded read?")
        rpt.check(trig_rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {trig_rel} (trigger-store first-read guard task 102)",
                  f".gitea/workflows/static-checks.yaml: missing {trig_rel} watch -- the first-read guard would not run on changes there")

    # Task 104: MainActivity produceState reads getInferenceConfig().first()
    # unguarded -- DataStore IO/corruption IOException crashes startup
    # composition (the last unguarded .first() outside hardened helpers).
    ma_rel = "app/src/main/java/com/sutliff/pocket/MainActivity.kt"
    ma = read_text(root, ma_rel)
    if ma is None:
        rpt.fail(f"{ma_rel} MISSING (MainActivity DataStore first-read guard task 104)")
    else:
        ma_anchor = ma.find("val config by produceState(initialValue = com.sutliff.pocket.data.InferenceConfig()) {")
        ma_seg = ma[ma_anchor:ma_anchor + 900] if ma_anchor >= 0 else ""
        rpt.check(ma_anchor >= 0,
                  f"{ma_rel}: produceState inference config read present (task 104 anchor)",
                  f"{ma_rel}: produceState inference config read missing -- task 104 guard anchor not found")
        ma_chain = [
            "value = try {",
            "com.sutliff.pocket.datastore.getInferenceConfig(this@MainActivity).first()",
            "catch (e: kotlinx.coroutines.CancellationException)",
            "throw e",
            "catch (e: Exception)",
            "android.util.Log.w(",
            '"MainActivity"',
            '"main activity produceState inference config read failed; falling back to defaults"',
            "com.sutliff.pocket.data.InferenceConfig()",
        ]
        idxs = []; pos = 0
        for needle in ma_chain:
            i = ma_seg.find(needle, pos); idxs.append(i)
            if i < 0: break
            pos = i + len(needle)
        rpt.check(bool(ma_seg) and len(idxs) == len(ma_chain) and all(i >= 0 for i in idxs),
                  f"{ma_rel}: produceState wraps getInferenceConfig().first() in try < CE rethrow < Log.w/InferenceConfig() default (task 104)",
                  f"{ma_rel}: produceState DataStore read guard broken {list(zip(ma_chain, idxs))} -- startup composition must not crash on DataStore IO (task 104)")
        rpt.check(ma_seg.count("getInferenceConfig(this@MainActivity).first()") == 1,
                  f"{ma_rel}: exactly one getInferenceConfig().first() read in produceState (guarded)",
                  f"{ma_rel}: expected exactly 1 getInferenceConfig().first() in produceState segment -- unguarded/duplicate read?")
        rpt.check(ma_rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {ma_rel} (MainActivity first-read guard task 104)",
                  f".gitea/workflows/static-checks.yaml: missing {ma_rel} watch -- the MainActivity read guard would not run on changes there")

    # Task 105: every DataStore WRITE must be fail-soft too. DataStoreHelper's
    # save*/setCurrentSessionId and TriggerStore.save ran context.dataStore.edit
    # unguarded: a DataStore IO failure (disk full, torn journal) threw out of
    # callers that launch inside bare scope.launch { ... } (settings screens,
    # ChatScreen session pointer, TriggersScreen) -- uncaught coroutine
    # exceptions crash the app, so one failing write could kill the UI. Fix:
    # CE rethrow (FQCN) + generic catch + Log.w; save* return Boolean so
    # SeedConfig still refuses to mark its version applied on failure, and
    # applyImportedConfig turns a failed save into an explicit import error.
    dh_save_sigs = [
        ("saveInferenceConfig", "suspend fun saveInferenceConfig(context: Context, config: InferenceConfig): Boolean {",
         "prefs[INFERENCE_CONFIG_KEY] = jsonString",
         'Log.w(TAG, "inference config save failed; not persisted", e)',
         "suspend fun saveInferenceConfig(context: Context, config: InferenceConfig) {"),
        ("saveRemoteAgents", "suspend fun saveRemoteAgents(context: Context, agents: List<RemoteAgent>): Boolean {",
         "prefs[REMOTE_AGENTS_KEY] = jsonString",
         'Log.w(TAG, "remote agents save failed; registry not persisted", e)',
         "suspend fun saveRemoteAgents(context: Context, agents: List<RemoteAgent>) {"),
        ("saveTelemetryConfig", "suspend fun saveTelemetryConfig(context: Context, config: TelemetryConfig): Boolean {",
         "prefs[TELEMETRY_CONFIG_KEY] = jsonString",
         'Log.w(TAG, "telemetry config save failed; not persisted", e)',
         "suspend fun saveTelemetryConfig(context: Context, config: TelemetryConfig) {"),
        ("savePermissionOptIns", "suspend fun savePermissionOptIns(context: Context, optIns: PermissionOptIns): Boolean {",
         "prefs[PERMISSION_OPT_INS_KEY] = jsonString",
         'Log.w(TAG, "permission opt-ins save failed; not persisted", e)',
         "suspend fun savePermissionOptIns(context: Context, optIns: PermissionOptIns) {"),
    ]
    for name, sig, edit_line, log_line, old_sig in dh_save_sigs:
        sv_anchor = text.find(sig)
        sv_seg = text[sv_anchor:sv_anchor + 1000] if sv_anchor >= 0 else ""
        sv_chain = [
            "return try {",
            edit_line,
            "}\n        true\n    } catch (e: kotlinx.coroutines.CancellationException) {",
            "throw e",
            "} catch (e: Exception) {",
            log_line,
            "false",
        ]
        idxs = []; pos = 0
        for needle in sv_chain:
            i = sv_seg.find(needle, pos); idxs.append(i)
            if i < 0: break
            pos = i + len(needle)
        rpt.check(sv_anchor >= 0 and len(idxs) == len(sv_chain) and all(i >= 0 for i in idxs),
                  f"{rel}: {name} wraps its dataStore.edit in return try < CE rethrow < Log.w/false (task 105 fail-soft write)",
                  f"{rel}: {name} save guard broken {list(zip(sv_chain, idxs))} -- unguarded DataStore write crashes bare scope.launch callers")
        rpt.check(old_sig not in text,
                  f"{rel}: {name} keeps the guarded Boolean signature (no unguarded Unit form)",
                  f"{rel}: {name} reverted to the unguarded Unit signature -- save failures would crash coroutine callers again")
        rpt.check(sv_seg.count("context.dataStore.edit") == 1,
                  f"{rel}: {name} segment holds exactly one dataStore.edit (guarded)",
                  f"{rel}: {name} edit count != 1 -- duplicate/unguarded write site?")

    csi_anchor = text.find("suspend fun setCurrentSessionId(context: Context, sessionId: String) {")
    csi_seg = text[csi_anchor:csi_anchor + 700] if csi_anchor >= 0 else ""
    csi_chain = [
        "try {",
        "prefs[CURRENT_SESSION_ID_KEY] = sessionId",
        "}\n    } catch (e: kotlinx.coroutines.CancellationException) {",
        "throw e",
        "\n    } catch (e: Exception) {",
        'Log.w(TAG, "current session id save failed; resume may pick another session", e)',
    ]
    idxs = []; pos = 0
    for needle in csi_chain:
        i = csi_seg.find(needle, pos); idxs.append(i)
        if i < 0: break
        pos = i + len(needle)
    rpt.check(csi_anchor >= 0 and len(idxs) == len(csi_chain) and all(i >= 0 for i in idxs),
              f"{rel}: setCurrentSessionId wraps its dataStore.edit in try < CE rethrow < Log.w (task 105 fail-soft write)",
              f"{rel}: setCurrentSessionId save guard broken {list(zip(csi_chain, idxs))} -- ChatScreen launches this without a catch")

    lsv_anchor = text.find("suspend fun setLastSeenVersionCode(context: Context, versionCode: Int): Boolean {")
    lsv_seg = text[lsv_anchor:lsv_anchor + 700] if lsv_anchor >= 0 else ""
    lsv_chain = [
        "return try {",
        "prefs[LAST_SEEN_VERSION_CODE_KEY] = versionCode",
        "true",
        "} catch (e: kotlinx.coroutines.CancellationException) {",
        "throw e",
        "} catch (e: Exception) {",
        'Log.w(TAG, "last_seen_version_code save failed; dialog may reappear", e)',
        "false",
    ]
    idxs = []; pos = 0
    for needle in lsv_chain:
        i = lsv_seg.find(needle, pos); idxs.append(i)
        if i < 0: break
        pos = i + len(needle)
    rpt.check(lsv_anchor >= 0 and len(idxs) == len(lsv_chain) and all(i >= 0 for i in idxs),
              f"{rel}: setLastSeenVersionCode returns Boolean via try < edit < true < CE rethrow < Log.w < false (tasks 105/128 fail-soft write)",
              f"{rel}: setLastSeenVersionCode Boolean save guard broken {list(zip(lsv_chain, idxs))} -- What's New ack must surface persistence failure, not crash callers")
    rpt.check(text.count("context.dataStore.edit") == 6,
              f"{rel}: exactly 6 dataStore.edit write sites, all inside guarded save fns",
              f"{rel}: expected 6 dataStore.edit sites but found {text.count('context.dataStore.edit')} -- a new/unguarded write site appeared (task 105)")

    tsg_anchor = trig.find("    suspend fun save(context: Context, rules: List<TriggerRule>): Boolean {")
    tsg_seg = trig[tsg_anchor:tsg_anchor + 900] if tsg_anchor >= 0 else ""
    tsg_chain = [
        "return try {",
        "context.dataStore.edit { prefs -> prefs[KEY] = json.encodeToString(rules) }",
        "true",
        "} catch (e: kotlinx.coroutines.CancellationException) {",
        "throw e",
        "} catch (e: Exception) {",
        'Log.w(TAG, "trigger rules save failed; rules not persisted", e)',
        "false",
    ]
    idxs = []; pos = 0
    for needle in tsg_chain:
        i = tsg_seg.find(needle, pos); idxs.append(i)
        if i < 0: break
        pos = i + len(needle)
    rpt.check(tsg_anchor >= 0 and len(idxs) == len(tsg_chain) and all(i >= 0 for i in idxs),
              f"{trig_rel}: save() returns Boolean via try < edit < true < CE rethrow < Log.w < false (tasks 105/106 fail-soft write)",
              f"{trig_rel}: save() Boolean guard broken {list(zip(tsg_chain, idxs))} -- TriggersScreen/TriggerEditScreen check the result to show persistence errors")
    rpt.check(trig.count("context.dataStore.edit") == 1,
              f"{trig_rel}: exactly 1 dataStore.edit write site (the guarded save)",
              f"{trig_rel}: expected 1 context.dataStore.edit but found {trig.count('context.dataStore.edit')} -- unguarded write added?")

    rpt.check(rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (datastore fail-soft guard)",
              f".gitea/workflows/static-checks.yaml: missing {rel} watch -- the fail-soft guard would not run on changes there")
    for needle, label in [
        ("Inference config fail-soft on corrupt JSON / invalid Keystore secret (85)", "names the inference fail-soft bullet"),
        ("corrupt inference config; falling back to defaults", "names the corrupt-JSON Log.w message"),
        ("inference apiKey unwrap failed; keeping config with empty apiKey", "names the inference unwrap Log.w message"),
        ("remote agent '${agent.name}' apiKey unwrap failed; keeping agent with empty apiKey", "names the per-agent unwrap Log.w message"),
        ("corrupt telemetry config; falling back to defaults", "names the telemetry Log.w message"),
        ("corrupt permission opt-ins; falling back to defaults", "names the permission opt-ins Log.w message"),
        ("the direct suspend getters/readConfig also guard the `dataStore.data.first()` read itself", "names the task 101 read-guard bullet"),
        ("current session id DataStore read failed; falling back to null", "names the current-session read Log.w message"),
        ("inference config DataStore read failed; falling back to defaults", "names the readConfig read Log.w message"),
        ("remote agents DataStore read failed; falling back to empty registry", "names the remote-agents read Log.w message"),
        ("telemetry config DataStore read failed; falling back to defaults", "names the telemetry read Log.w message"),
        ("permission opt-ins DataStore read failed; falling back to defaults", "names the permission opt-ins read Log.w message"),
        ("applied import version DataStore read failed; falling back to null", "names the applied-import-version read Log.w message (task 102)"),
        ("seed version DataStore read failed; skipping seed apply", "names the seed-version read Log.w message (task 102)"),
        ("imported version DataStore read failed; treating as unapplied", "names the imported-version read Log.w message (task 102)"),
        ("seed apply failed; leaving version unapplied for retry next launch", "names the seed-apply save/edit Log.w message (task 103)"),
        ("main activity produceState inference config read failed; falling back to defaults", "names the MainActivity produceState read Log.w message (task 104)"),
        ("the fail-soft discipline extends to writes too", "documents that DataStore writes became fail-soft (task 105)"),
        ("inference config save failed; not persisted", "names the inference save Log.w message (task 105)"),
        ("current session id save failed; resume may pick another session", "names the session-pointer save Log.w message (task 105)"),
        ("remote agents save failed; registry not persisted", "names the remote-agents save Log.w message (task 105)"),
        ("seed apply incomplete; leaving version unapplied for retry next launch", "names the seed saved-result gate log (task 105)"),
        ("config persistence failed; import not marked applied", "names the import saved-result throw (task 105)"),
        ("check_datastore_inference_config_fail_soft", "names this guard"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: datastore fail-soft bullet {label}",
                  f"README.md: missing datastore fail-soft bullet {label} (task 85/88)")


def check_secrets_and_readme(rpt, root):
    gitignore = read_text(root, ".gitignore") or ""
    rpt.check("config.seed.json" in gitignore,
              ".gitignore: covers config.seed.json (seeded config carries secrets)",
              ".gitignore: does NOT cover config.seed.json -- secret-leak risk!")
    rpt.check("assets/env" in gitignore,
              ".gitignore: covers app/src/main/assets/env/ (generated in CI)",
              ".gitignore: does not cover assets/env/")
    rpt.check("__pycache__" in gitignore,
              ".gitignore: covers __pycache__/ (Python bytecode is regenerated, never source)",
              ".gitignore: does NOT cover __pycache__/ -- .pyc artifacts will creep back into the tree")

    if shutil.which("git"):
        res = subprocess.run(["git", "-C", str(root), "ls-files"],
                             capture_output=True, text=True)
        if res.returncode == 0:
            tracked = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
            leaked = [t for t in tracked
                      if t in ("config.seed.json",
                               "app/src/main/assets/config.seed.json")
                      or t.startswith("app/src/main/assets/env/")
                      or t.startswith("__pycache__/")
                      or "/__pycache__/" in t
                      or t.endswith(".pyc")]
            rpt.check(not leaked,
                      "git: no tracked config.seed.json / assets/env / __pycache__/*.pyc files",
                      f"git: tracked files that must never be committed: {leaked}")
        else:
            rpt.warn(f"git ls-files unavailable ({res.stderr.strip()[:80]}) -- "
                     "skipped tracked-secret check")
    else:
        rpt.warn("git not available -- skipped tracked-secret check")

    example = read_text(root, "config.seed.example.json")
    if example is None:
        rpt.fail("config.seed.example.json MISSING (README references it)")
    else:
        try:
            json.loads(example)
            rpt.ok("config.seed.example.json: valid JSON")
        except Exception as exc:
            rpt.fail(f"config.seed.example.json: invalid JSON: {exc}")

    readme = read_text(root, "README.md") or ""
    for needle, label in (
            (".gitea/workflows/build-apk.yaml", "build-apk workflow"),
            (".gitea/workflows/build-pocket-reed.yaml", "build-pocket-reed workflow"),
            ("app-manifest.reed.yaml", "seeded manifest"),
            ("scripts/build-pocket-env.sh", "bundled-env script"),
            ("scripts/static-checks.py", "this static-checks script"),
            (SHARED_VERSION_WORKFLOW, "shared android-version workflow")):
        rpt.check(needle in readme,
                  f"README.md: mentions {label} ({needle})",
                  f"README.md: no longer mentions {label} ({needle}) -- docs drift")


def check_bounded_tool_call_fragments(rpt, root):
    """Streamed tool-call fragments must be merged (not raw-added) and capped.

    HeadlessAgentRuntime previously did raw toolCalls.add(fragment) — breaking
    fragmented/cumulative tool-call argument assembly and allowing unbounded
    arg/count growth. Both runtimes must merge fragments via the pure-JVM
    ToolCallPolicy (mergeToolCall + MAX_TOOL_CALLS count gate) and cap arg
    size so a runaway stream cannot OOM or persist malformed tool calls.
    (Task 53.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    asm_rel = f"{pkg}/agent/AgentSessionManager.kt"
    headless_rel = f"{pkg}/runtime/HeadlessAgentRuntime.kt"
    policy_rel = f"{pkg}/data/ToolCallPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/data/ToolCallPolicyTest.kt"
    asm = read_text(root, asm_rel)
    headless = read_text(root, headless_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    # HeadlessAgentRuntime: no raw add(), merges fragments + caps count/args.
    if headless is None:
        rpt.fail(f"{headless_rel} MISSING (bounded tool-call fragments guard)")
    else:
        rpt.check("toolCalls.add(" not in headless,
                  f"{headless_rel}: no raw toolCalls.add() (must merge fragments)",
                  f"{headless_rel}: raw toolCalls.add() remains -- fragmented tool-call merge regressed")
        rpt.check("val toolCalls = LinkedHashMap<String, ToolCall>()" in headless,
                  f"{headless_rel}: accumulates tool calls in LinkedHashMap for fragment merge",
                  f"{headless_rel}: missing LinkedHashMap tool-call accumulator -- fragment merge regressed")
        rpt.check("ToolCallPolicy.mergeToolCall(toolCalls[key], fragment.copy(id = key))" in headless,
                  f"{headless_rel}: merges fragments via ToolCallPolicy.mergeToolCall",
                  f"{headless_rel}: missing ToolCallPolicy.mergeToolCall wiring -- tool-call merge/arg cap regressed")
        rpt.check("toolCalls.size >= ToolCallPolicy.MAX_TOOL_CALLS" in headless,
                  f"{headless_rel}: caps distinct tool-call count (MAX_TOOL_CALLS gate)",
                  f"{headless_rel}: missing MAX_TOOL_CALLS count cap -- unbounded tool-call count regressed")
        rpt.check("val mergedToolCalls = toolCalls.values.toList()" in headless,
                  f"{headless_rel}: uses merged tool-call list (not raw fragments)",
                  f"{headless_rel}: missing merged toolCalls.values.toList() -- raw fragment list regressed")

    # AgentSessionManager: uses ToolCallPolicy merge + count cap, no private mergeToolCall.
    if asm is None:
        rpt.fail(f"{asm_rel} MISSING (bounded tool-call fragments guard)")
    else:
        rpt.check("private fun mergeToolCall(" not in asm,
                  f"{asm_rel}: no private mergeToolCall (moved to ToolCallPolicy)",
                  f"{asm_rel}: private mergeToolCall still present -- should use pure-JVM ToolCallPolicy")
        rpt.check("ToolCallPolicy.mergeToolCall(toolCalls[key], fragment.copy(id = key))" in asm,
                  f"{asm_rel}: merges fragments via ToolCallPolicy.mergeToolCall",
                  f"{asm_rel}: missing ToolCallPolicy.mergeToolCall wiring -- tool-call merge/arg cap regressed")
        rpt.check("toolCalls.size >= ToolCallPolicy.MAX_TOOL_CALLS" in asm,
                  f"{asm_rel}: caps distinct tool-call count (MAX_TOOL_CALLS gate)",
                  f"{asm_rel}: missing MAX_TOOL_CALLS count cap -- unbounded tool-call count regressed")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (ToolCallPolicy)")
    else:
        rpt.check("object ToolCallPolicy" in policy and "fun mergeToolCall(" in policy,
                  f"{policy_rel}: exposes pure ToolCallPolicy.mergeToolCall helper",
                  f"{policy_rel}: missing ToolCallPolicy.mergeToolCall helper")
        for needle, label in (
                ("const val MAX_TOOL_CALLS: Int = 64", "MAX_TOOL_CALLS = 64"),
                ("const val MAX_TOOL_CALL_ARGS_CHARS: Int = 256 * 1024", "MAX_TOOL_CALL_ARGS_CHARS = 256k chars"),
                ("ARGS_TRUNCATED_MARKER", "ARGS_TRUNCATED_MARKER constant"),
                ("fun capArguments(arguments: String, maxChars: Int = MAX_TOOL_CALL_ARGS_CHARS): String" in policy and "if (arguments.length <= cap) return arguments" in policy, "capArguments bounds argument length"),
                ("val arguments = when {" in policy and "existingArgs + incomingArgs" in policy, "merge handles delta/cumulative fragments"),
                ("incomingArgs.startsWith(existingArgs) -> incomingArgs" in policy, "merge keeps cumulative server payload"),
                ("capArguments(arguments, maxArgChars)" in policy, "merged arguments capped"),
        ):
            if isinstance(needle, bool):
                ok = needle
                needle_desc = label
            else:
                ok = needle in policy
                needle_desc = needle
            rpt.check(ok,
                      f"{policy_rel}: {label}",
                      f"{policy_rel}: missing {needle_desc!r} -- {label} regressed")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- ToolCallPolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (ToolCallPolicy unit tests)")
    else:
        for needle, label in (
                ("class ToolCallPolicyTest", "ToolCallPolicyTest class"),
                ("fun mergeDeltaFragmentsConcatenates()", "delta merge case"),
                ("fun mergeCumulativeServerUsesIncoming()", "cumulative merge case"),
                ("fun mergeCapsDeltaGrowth()", "arg-cap growth case"),
                ("fun capArgumentsOverLimitWithRoomForMarker()", "arg-cap marker case"),
                ("fun constantsPinned()", "constants pinned"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: {label}",
                      f"{test_rel}: missing {needle!r} -- {label} regressed")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: no {forbidden!r} (pure JVM test)",
                      f"{test_rel}: forbidden {forbidden!r} in ToolCallPolicy tests")

    # Workflow watch
    rpt.check("data/ToolCallPolicy.kt" in wf,
              "static-checks.yaml: watches ToolCallPolicy.kt",
              "static-checks.yaml: missing ToolCallPolicy.kt watch")
    rpt.check("data/ToolCallPolicyTest.kt" in wf or "app/src/test/**" in wf,
              "static-checks.yaml: watches ToolCallPolicy tests (or test tree)",
              "static-checks.yaml: missing ToolCallPolicy test watch")

    # README inventory/tree mention (check_readme_inventory enforces tree; this is a soft hint not needed,
    # but keep the policy named for humans)
    if readme:
        rpt.check("ToolCallPolicy" in readme,
                  "README: mentions ToolCallPolicy (bounded tool-call fragment merge/cap)",
                  "README: missing ToolCallPolicy mention")


def check_bounded_stream_content_accumulation(rpt, root):
    """Streamed assistant content must be char-capped (no unbounded StringBuilder growth).

    AgentSessionManager (rook + main chat loops) and HeadlessAgentRuntime
    appended every SSE content delta to a StringBuilder with no total cap.
    BoundedLineReader caps each SSE *line* and SessionPolicy caps at save
    time, but a trickle/runaway stream can still grow the in-memory builder
    without bound (OkHttp readTimeout is idle-only). Fix: pure-JVM
    StreamContentPolicy.appendBounded (MAX_STREAM_CONTENT_CHARS = 4 MiB
    chars, aligned under session cap) appends only the in-cap slice,
    appends an explicit truncation marker once on the stored builder, and
    callers emit only the appended slice to the UI while still draining the
    stream. Structural needles only. (Task 49.)
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    asm_rel = f"{pkg}/agent/AgentSessionManager.kt"
    headless_rel = f"{pkg}/runtime/HeadlessAgentRuntime.kt"
    policy_rel = f"{pkg}/data/StreamContentPolicy.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/data/StreamContentPolicyTest.kt"
    asm = read_text(root, asm_rel)
    headless = read_text(root, headless_rel)
    policy = read_text(root, policy_rel)
    test = read_text(root, test_rel)
    readme = read_text(root, "README.md")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""

    # AgentSessionManager: no raw contentBuilder.append, uses bounded append + slice-only emit.
    if asm is None:
        rpt.fail(f"{asm_rel} MISSING (bounded stream content guard)")
    else:
        rpt.check("contentBuilder.append(" not in asm,
                  f"{asm_rel}: no raw contentBuilder.append() (stream content cap)",
                  f"{asm_rel}: raw contentBuilder.append() remains -- unbounded streamed content accumulation regressed")
        rpt.check("val appended = StreamContentPolicy.appendBounded(contentBuilder, delta)" in asm,
                  f"{asm_rel}: rook loop caps content via StreamContentPolicy.appendBounded(..., delta)",
                  f"{asm_rel}: rook loop missing StreamContentPolicy.appendBounded(..., delta) -- unbounded rook stream regressed")
        rpt.check("val appended = StreamContentPolicy.appendBounded(contentBuilder, it)" in asm,
                  f"{asm_rel}: main chat loop caps content via StreamContentPolicy.appendBounded(..., it)",
                  f"{asm_rel}: main chat loop missing StreamContentPolicy.appendBounded(..., it) -- unbounded chat stream regressed")
        rpt.check(asm.count("if (appended.isNotEmpty()) onEvent(AgentEvent.ContentDelta(appended))") >= 2,
                  f"{asm_rel}: both stream loops emit only the appended slice to UI",
                  f"{asm_rel}: missing slice-only ContentDelta emission (>=2) -- dropped-tail/UI consistency regressed")

    # HeadlessAgentRuntime: no raw contentBuilder.append, uses bounded append.
    if headless is None:
        rpt.fail(f"{headless_rel} MISSING (bounded stream content guard)")
    else:
        rpt.check("contentBuilder.append(" not in headless,
                  f"{headless_rel}: no raw contentBuilder.append() (stream content cap)",
                  f"{headless_rel}: raw contentBuilder.append() remains -- unbounded headless stream content regressed")
        rpt.check("StreamContentPolicy.appendBounded(contentBuilder, it)" in headless,
                  f"{headless_rel}: headless loop caps content via StreamContentPolicy.appendBounded",
                  f"{headless_rel}: headless loop missing StreamContentPolicy.appendBounded -- unbounded headless stream regressed")

    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (bounded stream content policy)")
    else:
        rpt.check("object StreamContentPolicy" in policy and "fun appendBounded(" in policy,
                  f"{policy_rel}: exposes pure StreamContentPolicy.appendBounded helper",
                  f"{policy_rel}: missing StreamContentPolicy.appendBounded helper")
        for needle, label in (
                ("const val MAX_STREAM_CONTENT_CHARS: Int = 4 * 1024 * 1024", "MAX_STREAM_CONTENT_CHARS = 4 MiB chars"),
                ("TRUNCATED_MARKER", "TRUNCATED_MARKER constant"),
                ("val cap = if (maxChars < 0) 0 else maxChars", "negative maxChars clamped to 0"),
                ("val remaining = cap - builder.length", "remaining capacity computed from builder length"),
                ("if (remaining <= 0) return \"\"", "at-cap drops further deltas"),
                ("builder.append(delta)", "under-cap appends full delta"),
                ("val slice = delta.substring(0, remaining)", "over-cap keeps bounded prefix"),
                ("builder.append(TRUNCATED_MARKER)", "over-cap appends explicit truncation marker once"),
                ("return slice", "returns appended slice (not marker)"),
        ):
            rpt.check(needle in policy,
                      f"{policy_rel}: {label}",
                      f"{policy_rel}: missing {needle!r} -- {label} regressed")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in policy,
                      f"{policy_rel}: pure JVM (no {forbidden!r})",
                      f"{policy_rel}: references {forbidden!r} -- StreamContentPolicy must stay Android-free pure logic")

    if test is None:
        rpt.fail(f"{test_rel} MISSING (bounded stream content unit tests)")
    else:
        for needle, label in (
                ("class StreamContentPolicyTest", "StreamContentPolicyTest class"),
                ("underCapAppendsAndReturnsFullDelta", "under-cap case"),
                ("exactCapAppendsWithoutMarker", "exact-cap case"),
                ("overCapAppendsSliceAndMarkerReturnsSliceOnly", "over-cap slice+marker case"),
                ("subsequentAppendsAfterCapReturnEmptyAndDoNotGrow", "post-cap drop case"),
                ("emptyDeltaIsNoOp", "empty-delta case"),
                ("negativeCapTreatedAsZero", "negative-cap case"),
                ("capConstantAlignedUnderSessionCap", "cap aligned under session cap case"),
                ("singleHugeDeltaIsCapped", "single-huge-delta case"),
                ("4 * 1024 * 1024", "4 MiB char cap literal pinned in test"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- streamed-content cap unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- StreamContentPolicy tests must stay Android-free pure logic")

    if readme is None:
        rpt.fail("README.md MISSING (bounded stream content guard)")
    else:
        rpt.check("StreamContentPolicy" in readme,
                  "README.md: documents bounded streamed content (StreamContentPolicy)",
                  "README.md: missing StreamContentPolicy documentation -- docs drift from streamed-content cap")
        rpt.check("StreamContentPolicyTest.kt" in readme,
                  "README.md: names StreamContentPolicyTest.kt",
                  "README.md: missing StreamContentPolicyTest.kt mention -- docs drift")

    for watched in (policy_rel, asm_rel, headless_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded stream content guard)",
                  f".gitea/workflows/static-checks.yaml: push paths do not watch {watched} -- the bounded stream content guard would not run on changes there")
    rpt.check("app/src/test/**" in wf or test_rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches stream content policy tests (bounded stream content guard)",
              ".gitea/workflows/static-checks.yaml: push paths do not watch app/src/test/** -- the bounded stream content guard would not run on test changes")


def check_headless_stream_collect_guard(rpt, root):
    """HeadlessAgentRuntime must survive a broken stream.collect (trigger runs must not crash).

    stream.collect threw uncaught (network/SSE/parse) which crashed trigger
    SMS/call/notification runs and left onComplete never called. Fix:
    catch Exception around stream.collect (rethrow CancellationException),
    capture streamError, then complete with partial content or
    "Error: $streamError" and return BEFORE any tool-call execution so a
    broken stream cannot execute partial/malformed tool calls. (Task 51.)
    """
    rel = "app/src/main/java/com/sutliff/pocket/runtime/HeadlessAgentRuntime.kt"
    text = read_text(root, rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    if text is None:
        rpt.fail(f"{rel} MISSING (headless stream.collect guard)")
        return
    # Structural ordering inside the collect region.
    start = text.find("var streamError: String? = null")
    seg = text[start:start + 2000] if start >= 0 else ""
    i_try = seg.find("try {")
    i_collect = seg.find("stream.collect { chunk ->")
    i_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {")
    i_rethrow = seg.find("throw e", i_cancel) if i_cancel >= 0 else -1
    i_err = seg.find("} catch (e: Exception) {")
    i_seterr = seg.find('streamError = e.message ?: "stream error"', i_err) if i_err >= 0 else -1
    i_guard = seg.find("if (streamError != null) {")
    i_partial = seg.find("val partial = contentBuilder.toString()", i_guard) if i_guard >= 0 else -1
    i_complete = seg.find('onComplete(if (partial.isNotBlank()) partial else "Error: $streamError")', i_guard) if i_guard >= 0 else -1
    # Standalone return line (not a comment mentioning "return") followed by the if-block close.
    i_return = seg.find("                return\n            }", i_complete) if i_complete >= 0 else -1
    i_tool = text.find("if (toolCalls.isEmpty()) {")
    rpt.check(0 <= i_try < i_collect < i_cancel < i_rethrow < i_err < i_seterr < i_guard < i_partial < i_complete < i_return,
              f"{rel}: stream.collect wrapped in try/catch (CancellationException rethrown) capturing streamError and completing with partial/error text",
              f"{rel}: stream.collect is not safely guarded -- a broken stream would crash the trigger run or execute partial tool calls")
    rpt.check(i_return >= 0 and i_tool > (start + i_return),
              f"{rel}: broken-stream guard returns before tool-call handling (no partial tool-call execution)",
              f"{rel}: broken-stream guard does not return before tool-call handling -- partial/malformed tool calls may execute after a broken stream")
    rpt.check("kotlinx.coroutines.CancellationException" in seg,
              f"{rel}: rethrows CancellationException by FQCN (no swallow)",
              f"{rel}: CancellationException not rethrown by FQCN in stream.collect guard")
    rpt.check("app/src/main/java/com/sutliff/pocket/runtime/HeadlessAgentRuntime.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches HeadlessAgentRuntime.kt (stream-collect guard)",
              ".gitea/workflows/static-checks.yaml: missing HeadlessAgentRuntime.kt watch -- stream-collect guard would not run on relevant pushes")


def check_agent_session_stream_collect_guard(rpt, root):
    """AgentSessionManager must not swallow CancellationException or execute partial tool calls after a broken stream.

    Main chat loop + @rook path both collect SSE streams. Task 51 fixed the
    HeadlessAgentRuntime; task 52 applies the same invariant to
    AgentSessionManager: rethrow CancellationException in stream-collect
    catches, and on a main-loop stream error skip executing possibly-partial
    tool calls / do not fake normal completion (persist partial safely,
    return). (Task 52.)
    """
    rel = "app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt"
    text = read_text(root, rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    if text is None:
        rpt.fail(f"{rel} MISSING (agent session stream.collect guard)")
        return

    # --- @rook path: CancellationException must not be swallowed ---
    rook_anchor = text.find("client.streamResponses(rookInput, onPhase = onStatus).collect")
    rook_seg = text[rook_anchor:rook_anchor + 1200] if rook_anchor >= 0 else ""
    i_rook_collect = rook_seg.find("client.streamResponses(rookInput, onPhase = onStatus).collect")
    i_rook_cancel = rook_seg.find("} catch (e: kotlinx.coroutines.CancellationException) {")
    i_rook_rethrow = rook_seg.find("throw e", i_rook_cancel) if i_rook_cancel >= 0 else -1
    i_rook_err = rook_seg.find("} catch (e: Exception) {")
    i_rook_finally = rook_seg.find("} finally {")
    rpt.check(0 <= i_rook_collect < i_rook_cancel < i_rook_rethrow < i_rook_err < i_rook_finally,
              f"{rel}: @rook stream.collect rethrows CancellationException before generic error handling",
              f"{rel}: @rook stream.collect swallows CancellationException or lacks structured catches -- cancellation can be misreported as a Rook connection error")

    # --- Main chat loop: broken stream must not execute partial tool calls / fake completion ---
    main_anchor = text.find("var streamError: String? = null")
    main_seg = text[main_anchor:main_anchor + 3800] if main_anchor >= 0 else ""
    i_decl = main_seg.find("var streamError: String? = null")
    i_collect = main_seg.find("stream.collect { chunk ->")
    i_inner_cancel = main_seg.find("} catch (e: kotlinx.coroutines.CancellationException) {")
    i_inner_rethrow = main_seg.find("throw e", i_inner_cancel) if i_inner_cancel >= 0 else -1
    i_inner_err = main_seg.find("} catch (e: Exception) {")
    # outer catches come after the inner try closes; find the next CancellationException catch after inner_err
    i_outer_cancel = main_seg.find("} catch (e: kotlinx.coroutines.CancellationException) {", i_inner_err) if i_inner_err >= 0 else -1
    i_outer_rethrow = main_seg.find("throw e", i_outer_cancel) if i_outer_cancel >= 0 else -1
    i_outer_err = main_seg.find("} catch (e: Exception) {", i_outer_cancel) if i_outer_cancel >= 0 else -1
    i_seterr = main_seg.find('streamError = e.message ?: "connection error"', i_outer_err) if i_outer_err >= 0 else -1
    i_guard = main_seg.find("if (streamError != null) {")
    i_partial = main_seg.find("val partial = contentBuilder.toString()", i_guard) if i_guard >= 0 else -1
    i_save = main_seg.find("saveCurrentSession()", i_guard) if i_guard >= 0 else -1
    # Standalone return (not a comment). Use a distinctive indentation+newline.
    # (Indented inside try{ while{ ... } } after task 89 wrapped the main loop.)
    i_return = main_seg.find("                    return\n                }", i_save) if i_save >= 0 else -1
    i_tool_empty = main_seg.find("if (toolCalls.isEmpty()) {")
    rpt.check(0 <= i_decl < i_collect < i_inner_cancel < i_inner_rethrow < i_inner_err < i_outer_cancel < i_outer_rethrow < i_outer_err < i_seterr < i_guard < i_partial < i_save < i_return < i_tool_empty,
              f"{rel}: main loop stream.collect rethrows CancellationException (inner+outer), captures streamError, and returns after persisting partial before tool-call handling",
              f"{rel}: main loop stream.collect guard missing/misordered -- broken stream may swallow cancellation, execute partial tool calls, or fake normal completion")
    rpt.check(i_return >= 0 and (main_anchor + i_return) < (main_anchor + i_tool_empty),
              f"{rel}: broken-stream guard returns before tool-call execution/completion (no partial tool-call execution)",
              f"{rel}: broken-stream guard does not return before tool-call execution -- possibly-partial tool calls may run after a broken stream")
    rpt.check(main_seg.count("kotlinx.coroutines.CancellationException") >= 2,
              f"{rel}: main loop rethrows CancellationException by FQCN in both inner and outer stream-collect catches",
              f"{rel}: main loop missing CancellationException FQCN rethrow in one or both stream-collect catches")
    rpt.check("app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches AgentSessionManager.kt (stream-collect guard)",
              ".gitea/workflows/static-checks.yaml: missing AgentSessionManager.kt watch -- stream-collect guard would not run on relevant pushes")


def check_max_rounds_limit_fallthrough(rpt, root):
    """Max-rounds exhaustion must not emit a silent/empty assistant completion.

    When the tool-call loop exhausts maxRounds, both runtimes used to fall
    through to a raw contentBuilder.toString() completion (empty, because the
    builder is reset each round) after tool calls were already executed —
    producing a silent empty chat/trigger result. (Task 55.)
    The fallthrough must emit an explicit limit-reached message naming
    maxRounds instead. Structural needles catch the real revert: the raw
    fallthrough makes the normal-completion pattern appear twice.
    """
    am_rel = "app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt"
    hr_rel = "app/src/main/java/com/sutliff/pocket/runtime/HeadlessAgentRuntime.kt"
    am = read_text(root, am_rel)
    hr = read_text(root, hr_rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for rel, txt in ((am_rel, am), (hr_rel, hr)):
        if txt is None:
            rpt.fail(f"{rel} MISSING (max-rounds limit fallthrough guard)")
    if am is None or hr is None:
        return

    limit = "reached tool-call round limit ($maxRounds rounds) without a final response"

    def _live(txt, needle):
        return any(needle in line and not line.lstrip().startswith("//") for line in txt.splitlines())

    # --- HeadlessAgentRuntime: explicit limit message, raw fallthrough gone ---
    rpt.check(_live(hr, limit),
              f"{hr_rel}: max-rounds exhaustion emits explicit limit-reached message (names maxRounds)",
              f"{hr_rel}: missing explicit max-rounds limit message -- exhausted tool loop can complete with an empty/silent result")
    rpt.check(_live(hr, 'onComplete("Error: reached tool-call round limit ($maxRounds rounds) without a final response")'),
              f"{hr_rel}: onComplete() uses the explicit limit-reached message on max-rounds exhaustion",
              f"{hr_rel}: onComplete() does not carry the explicit max-rounds limit message")
    # Normal completion is the only legitimate raw contentBuilder completion.
    raw_complete = "onComplete(contentBuilder.toString())"
    rpt.check(hr.count(raw_complete) == 1,
              f"{hr_rel}: raw onComplete(contentBuilder.toString()) appears exactly once (normal completion only; no fallthrough)",
              f"{hr_rel}: raw onComplete(contentBuilder.toString()) appears {hr.count(raw_complete)} times (expected 1) -- max-rounds fallthrough may emit an empty/silent completion")

    # --- AgentSessionManager: explicit limit message, raw fallthrough gone ---
    rpt.check(_live(am, limit),
              f"{am_rel}: max-rounds exhaustion emits explicit limit-reached message (names maxRounds)",
              f"{am_rel}: missing explicit max-rounds limit message -- exhausted tool loop can emit an empty/silent assistant completion")
    rpt.check(_live(am, 'content = "Error: reached tool-call round limit ($maxRounds rounds) without a final response"'),
              f"{am_rel}: limit ChatMessage carries the explicit limit-reached message",
              f"{am_rel}: limit ChatMessage missing explicit max-rounds limit message")
    # The normal-completion finalMsg is the only legitimate raw-contentBuilder assistant completion.
    raw_final = 'val finalMsg = ChatMessage(role = "assistant", content = contentBuilder.toString())'
    rpt.check(am.count(raw_final) == 1,
              f"{am_rel}: raw contentBuilder finalMsg appears exactly once (normal completion only; no fallthrough)",
              f"{am_rel}: raw contentBuilder finalMsg appears {am.count(raw_final)} times (expected 1) -- max-rounds fallthrough may emit an empty/silent assistant completion")
    # Limit path must be persisted (not a silent drop). Line-level (not just
    # substring) so a commented-out needle doesn't false-pass.
    def _live(txt, needle):
        return any(needle in line and not line.lstrip().startswith("//") for line in txt.splitlines())
    rpt.check(_live(am, "val limitMsg = ChatMessage(") and _live(am, "onEvent(AgentEvent.MessageComplete(limitMsg))") and _live(am, "currentMessages.add(limitMsg)"),
              f"{am_rel}: limit-reached path persists+emits the explicit limit message",
              f"{am_rel}: limit-reached path does not persist/emit an explicit limit ChatMessage")

    # Workflow watches both files (also asserted by other guards; cheap defense-in-depth).
    rpt.check("app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches AgentSessionManager.kt (max-rounds limit guard)",
              ".gitea/workflows/static-checks.yaml: missing AgentSessionManager.kt watch -- max-rounds limit guard would not run on relevant pushes")
    rpt.check("app/src/main/java/com/sutliff/pocket/runtime/HeadlessAgentRuntime.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches HeadlessAgentRuntime.kt (max-rounds limit guard)",
              ".gitea/workflows/static-checks.yaml: missing HeadlessAgentRuntime.kt watch -- max-rounds limit guard would not run on relevant pushes")


def check_session_io_dispatch(rpt, root):
    """AgentSessionManager session-store IO must run on Dispatchers.IO (task 110).

    Session persistence used to run on the caller's dispatcher: ChatScreen
    (Main) launches called saveSession after every streamed round --
    trimToFit encode loop + AtomicFileWrite on Main -- and listSessions /
    loadSession decoded up to 50 session files (<=4MiB each) on Main at
    resume/auto-archive. The store functions are now suspend and dispatch
    internally via withContext(Dispatchers.IO); ChatScreen's
    refreshSessions/deleteSession became suspend/launch-based. Structural
    needles (suspend signatures + withContext forms + bare-form absence),
    not phrases that also live in comments, so reverting to sync IO fails.
    CancellationException/quarantine/atomic semantics unchanged (90/71/72).
    """
    mgr_rel = "app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt"
    chat_rel = "app/src/main/java/com/sutliff/pocket/ui/screens/ChatScreen.kt"
    mgr = read_text(root, mgr_rel) or ""
    chat = read_text(root, chat_rel) or ""
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    if not mgr:
        rpt.fail(f"{mgr_rel} MISSING (session IO dispatch guard)")
        return

    def seg(marker, length):
        i = mgr.find(marker)
        return mgr[i:i + length] if i >= 0 else ""

    for needle, label in [
        ("suspend fun createSession(): ChatSession {", "createSession is suspend"),
        ("suspend fun loadSession(sessionId: String): ChatSession? = withContext(Dispatchers.IO) {", "loadSession suspend + IO-dispatched"),
        ("suspend fun saveSession(session: ChatSession", "saveSession is suspend"),
        ("private suspend fun decodeListedSessions(): List<ChatSession> = withContext(Dispatchers.IO) {", "decodeListedSessions suspend + IO-dispatched"),
        ("suspend fun listSessions(): List<ChatSession> {", "listSessions is suspend"),
        ("suspend fun listArchivedSessions(): List<ChatSession> {", "listArchivedSessions is suspend"),
        ("suspend fun archiveSession(sessionId: String) {", "archiveSession is suspend"),
        ("suspend fun unarchiveSession(sessionId: String) {", "unarchiveSession is suspend"),
        ("suspend fun pinSession(sessionId: String) {", "pinSession is suspend"),
        ("suspend fun unpinSession(sessionId: String) {", "unpinSession is suspend"),
        ("suspend fun deleteSession(sessionId: String) {", "deleteSession is suspend"),
        ("private suspend fun saveCurrentSession() {", "saveCurrentSession is suspend"),
    ]:
        rpt.check(needle in mgr,
                  f"{mgr_rel}: {label} (task 110)",
                  f"{mgr_rel}: missing {label} (task 110) -- session IO may block the caller/Main dispatcher")

    s = seg("suspend fun saveSession(", 900)
    rpt.check(0 <= s.find("withContext(Dispatchers.IO)") < s.find("SessionPolicy.trimToFit(") < s.find("AtomicFileWrite.writeTextAtomic("),
              f"{mgr_rel}: saveSession runs trimToFit encode + atomic write inside withContext(Dispatchers.IO)",
              f"{mgr_rel}: saveSession trim/write not inside a Dispatchers.IO block (task 110)")
    s = seg("suspend fun loadSession(", 700)
    rpt.check(0 <= s.find("withContext(Dispatchers.IO)") < s.find("readTextBounded("),
              f"{mgr_rel}: loadSession bounded decode inside withContext(Dispatchers.IO)",
              f"{mgr_rel}: loadSession decode not inside Dispatchers.IO block (task 110)")
    s = seg("private suspend fun decodeListedSessions", 700)
    rpt.check(0 <= s.find("withContext(Dispatchers.IO)") < s.find("selectNewestByMtime(") < s.find("readTextBounded("),
              f"{mgr_rel}: decodeListedSessions newest-N decode inside withContext(Dispatchers.IO)",
              f"{mgr_rel}: decodeListedSessions not inside Dispatchers.IO block (task 110)")
    for fn in ("archiveSession", "unarchiveSession", "pinSession", "unpinSession", "deleteSession"):
        s = seg(f"suspend fun {fn}(sessionId: String)", 300)
        rpt.check("withContext(Dispatchers.IO) {" in s,
                  f"{mgr_rel}: {fn} body wrapped in withContext(Dispatchers.IO) (task 110)",
                  f"{mgr_rel}: {fn} body not IO-dispatched (task 110)")
    for bare in ("createSession", "loadSession", "saveSession", "listSessions", "listArchivedSessions", "archiveSession", "unarchiveSession", "pinSession", "unpinSession", "deleteSession"):
        rpt.check(f"\n    fun {bare}(" not in mgr,
                  f"{mgr_rel}: no bare non-suspend {bare}() signature (task 110)",
                  f"{mgr_rel}: bare non-suspend {bare}() present -- session IO must be suspend IO-dispatched (task 110)")
    for bare in ("decodeListedSessions", "saveCurrentSession"):
        rpt.check(f"\n    private fun {bare}(" not in mgr,
                  f"{mgr_rel}: no bare non-suspend private {bare}() signature (task 110)",
                  f"{mgr_rel}: bare non-suspend private {bare}() present -- session IO must be suspend IO-dispatched (task 110)")

    if not chat:
        rpt.fail(f"{chat_rel} MISSING (session IO dispatch ChatScreen guard)")
    else:
        rpt.check("suspend fun refreshSessions() {" in chat,
                  f"{chat_rel}: refreshSessions is suspend (calls IO-dispatched listSessions)",
                  f"{chat_rel}: refreshSessions not suspend -- listSessions would block Main (task 110)")
        d = chat.find("fun deleteSession(session: ChatSession) {")
        dseg = chat[d:d + 1400] if d >= 0 else ""
        rpt.check(0 <= dseg.find("saver.save({") < dseg.find("sessionManager.deleteSession(sessionId)") and "refreshSessions()" in dseg,
                  f"{chat_rel}: drawer deleteSession runs suspend store IO via the app-scoped saver (task 115; supersedes the task-110 scope.launch form)",
                  f"{chat_rel}: deleteSession does not run suspend session IO app-scoped off the click handler (task 115)")
        i_ign = chat.find("} catch (ignored: Exception) {")
        before = chat[max(0, i_ign - 260):i_ign] if i_ign >= 0 else ""
        i_ce = before.find("catch (e: kotlinx.coroutines.CancellationException)")
        i_th = before.find("throw e", i_ce) if i_ce >= 0 else -1
        i_em = chat.find("val emergency = sessionManager.createSession()")
        rpt.check(0 <= i_em < i_ign and 0 <= i_ce < i_th,
                  f"{chat_rel}: emergency createSession (now suspend) rethrows CancellationException before the ignored catch (task 110)",
                  f"{chat_rel}: emergency createSession catch swallows CancellationException or createSession call missing (task 110)")
    for rel in (mgr_rel, chat_rel):
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (session IO dispatch guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- session IO dispatch guard would not run on relevant pushes")
    for needle, label in [
        ("(110)", "names task 110"),
        ("Session IO off the caller dispatcher", "describes the session IO dispatch shipped bullet"),
        ("withContext(Dispatchers.IO)", "names the IO dispatch mechanism"),
        ("AgentSessionManager", "names AgentSessionManager"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: session IO dispatch bullet {label}",
                  f"README.md: missing session IO dispatch bullet {label} (task 110)")


def check_outbox_trigger_store_io_dispatch(rpt, root):
    """OutboxStore suspend+IO; TriggerLog/InvocationStore UI reads off Main (task 111).

    Task 110 moved AgentSessionManager session IO to Dispatchers.IO internally but left the
    twin stores on the caller/Main dispatcher: ChatScreen called OutboxStore synchronously
    from composition-adjacent paths (refreshQueued on session load/resume, outbox.add in the
    non-suspend sendMessage click handler, outbox.remove in performSend's finally), and
    InvocationsScreen / PermissionsSettingsScreen read TriggerLog/InvocationStore JSON
    synchronously inside remember{} and click handlers. All are bounded reads, but bounded is
    not free: a 1 MiB decode + atomic write on every send/resume/refresh blocks the UI thread.

    OutboxStore is now suspend with internal withContext(Dispatchers.IO) wrappers over
    @Synchronized private sync impls (the coroutine never suspends while holding the monitor:
    sync impls have no suspension points and are invoked inside the IO block, nested loadSync()
    re-enters on the same thread). ChatScreen: refreshQueued became suspend (all callers are
    launches/effects), performSend's finally removal runs under withContext(NonCancellable)
    so a just-cancelled send still always removes the queued origin exactly as the old sync
    call did, and sendMessage's queue-add launches on AgentApp.appScope (navigating away cannot
    cancel the queued write -- task-108 class) then hops to Main to flush only after the add
    landed. TriggerLog/InvocationStore object APIs stay synchronous for their non-UI callers
    (trigger services, AndroidTools invocations tool, DebugToolReceiver -- already off Main);
    the two screens dispatch read/clear through withContext(Dispatchers.IO) (async LaunchedEffect
    loads, composition-scope launch refresh/clear). Structural needles throughout.
    """
    outbox_rel = "app/src/main/java/com/sutliff/pocket/data/OutboxStore.kt"
    chat_rel = "app/src/main/java/com/sutliff/pocket/ui/screens/ChatScreen.kt"
    inv_rel = "app/src/main/java/com/sutliff/pocket/ui/screens/InvocationsScreen.kt"
    perm_rel = "app/src/main/java/com/sutliff/pocket/ui/screens/PermissionsSettingsScreen.kt"
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    outbox = read_text(root, outbox_rel)
    chat = read_text(root, chat_rel)
    inv = read_text(root, inv_rel)
    perm = read_text(root, perm_rel)
    if outbox is None or chat is None or inv is None or perm is None:
        rpt.fail(f"missing one of {outbox_rel}/{chat_rel}/{inv_rel}/{perm_rel} (outbox/trigger store IO guard)")
        return

    # --- OutboxStore: suspend wrappers + synchronized sync impls, no bare public sync API.
    for needle, label in [
        ("suspend fun load(): List<QueuedMessage> = withContext(Dispatchers.IO) { loadSync() }", "load() suspend+IO wrapper"),
        ("suspend fun entriesFor(sessionId: String): List<QueuedMessage> =", "entriesFor() suspend wrapper"),
        ("suspend fun add(message: QueuedMessage): Boolean {", "add() suspend wrapper returns Boolean (task 121)"),
        ("suspend fun remove(message: QueuedMessage) {", "remove() suspend wrapper"),
        ("suspend fun removeForSession(sessionId: String) {", "removeForSession() suspend wrapper"),
        ("private fun loadSync(): List<QueuedMessage> {", "loadSync() private impl"),
        ("private fun entriesForSync(sessionId: String): List<QueuedMessage> =", "entriesForSync() private impl"),
        ("private fun addSync(message: QueuedMessage): Boolean {", "addSync() private impl returns Boolean (task 121)"),
        ("private fun removeSync(message: QueuedMessage) {", "removeSync() private impl"),
        ("private fun removeForSessionSync(sessionId: String) {", "removeForSessionSync() private impl"),
        ("import kotlinx.coroutines.Dispatchers", "Dispatchers import"),
        ("import kotlinx.coroutines.withContext", "withContext import"),
        ("catch (e: kotlinx.coroutines.CancellationException)", "loadSync CancellationException rethrow"),
    ]:
        rpt.check(needle in outbox,
                  f"{outbox_rel}: {label}",
                  f"{outbox_rel}: missing {label} (task 111)")
    rpt.check(outbox.count("@Synchronized") >= 6,
              f"{outbox_rel}: @Synchronized guards the sync impls (>=6)",
              f"{outbox_rel}: @Synchronized count {outbox.count('@Synchronized')} < 6 -- sync impls lost their monitor (task 111)")
    for bare in ("\n    fun load():", "\n    fun entriesFor(", "\n    fun add(message: QueuedMessage)",
                 "\n    fun remove(message: QueuedMessage) {", "\n    fun removeForSession("):
        rpt.check(bare not in outbox,
                  f"{outbox_rel}: no bare synchronous public API {bare.strip()}",
                  f"{outbox_rel}: bare synchronous public API {bare.strip()!r} restored -- IO must go through the suspend+IO wrappers (task 111)")
    # Each sync impl must call loadSync(), never the suspend load() (cannot suspend in sync fn).
    rpt.check(outbox.count("loadSync()") >= 5,
              f"{outbox_rel}: sync impls route through loadSync()",
              f"{outbox_rel}: loadSync() calls {outbox.count('loadSync()')} < 5 (task 111)")

    # --- Task 121: write() rethrows CE + Log.w, add() returns Boolean, ChatScreen surfaces failure.
    for needle, label in [
        ("private fun write(messages: List<QueuedMessage>): Boolean {", "write() returns Boolean (task 121)"),
        ('Log.w(tag, "outbox write failed; keeping previous file", e)', "write() logs failure (task 121)"),
        ("return withContext(Dispatchers.IO) { addSync(message) }", "add() returns write result (task 121)"),
        ("return write(loadSync() + message)", "addSync() returns write result (task 121)"),
        ("import android.util.Log", "Log import (task 121)"),
    ]:
        rpt.check(needle in outbox,
                  f"{outbox_rel}: {label}",
                  f"{outbox_rel}: missing {label} (task 121)")
    # write() must rethrow CancellationException (not just loadSync) and return false on generic failure.
    rpt.check(outbox.count("catch (e: kotlinx.coroutines.CancellationException)") >= 2,
              f"{outbox_rel}: CE rethrow present in both loadSync and write (task 121)",
              f"{outbox_rel}: only {outbox.count('catch (e: kotlinx.coroutines.CancellationException)')} CE-rethrow catch(es) -- write() must rethrow CancellationException (task 121)")
    # ordering inside write(): trim -> atomic write -> true -> CE rethrow -> Log.w -> false
    i_trim = outbox.find("val capped = OutboxPolicy.trim(messages)")
    i_atomic = outbox.find("AtomicFileWrite.writeTextAtomic(file, json.encodeToString(capped))")
    i_true = outbox.find("true", i_atomic)
    i_ce_write = outbox.find("catch (e: kotlinx.coroutines.CancellationException)", i_atomic)
    i_log = outbox.find('Log.w(tag, "outbox write failed; keeping previous file", e)')
    i_false = outbox.find("false", i_log)
    rpt.check(0 <= i_trim < i_atomic < i_true < i_ce_write < i_log < i_false,
              f"{outbox_rel}: write() ordering trim<atomic<true<CE-rethrow<Log.w<false (task 121)",
              f"{outbox_rel}: write() ordering broken -- expected trim->atomic write->true->CE rethrow->Log.w->false (task 121)")

    # --- ChatScreen wiring: suspend refreshQueued, NonCancellable finally removal,
    #     appScope queue-add that flushes only after the add landed.
    for needle, label in [
        ("suspend fun refreshQueued(sessionId: String) {", "refreshQueued is suspend"),
        ("import kotlinx.coroutines.NonCancellable", "NonCancellable import"),
        ("withContext(NonCancellable) { outbox.remove(origin) }", "performSend finally removal under NonCancellable"),
        ("AgentApp.appScope.launch {", "queue-add launches on AgentApp.appScope"),
        ("import com.sutliff.pocket.AgentApp", "AgentApp import"),
    ]:
        rpt.check(needle in chat,
                  f"{chat_rel}: {label}",
                  f"{chat_rel}: missing {label} (task 111)")
    rpt.check(chat.count("outbox.remove(origin)") == 1 and "withContext(NonCancellable) { outbox.remove(origin) }" in chat,
              f"{chat_rel}: the only outbox.remove(origin) is the NonCancellable finally removal",
              f"{chat_rel}: bare outbox.remove(origin) outside NonCancellable finally (task 111)")
    i_add = chat.find("outbox.add(qm)")
    i_scope = chat.rfind("AgentApp.appScope.launch {", 0, i_add) if i_add >= 0 else -1
    rpt.check(i_add >= 0 and i_scope >= 0 and i_add - i_scope < 400,
              f"{chat_rel}: outbox.add(qm) sits inside the appScope launch (off Main, uncancellable by navigation)",
              f"{chat_rel}: outbox.add(qm) not inside AgentApp.appScope.launch (task 111)")
    # Task 121 rewrote the hop to `withContext(Main){ if(!persisted){...} else if(isOnline){ flushQueue() } }`;
    # still require the Main hop right after the add and the online flush in the else branch.
    i_flush = chat.find("withContext(Dispatchers.Main) {", i_add) if i_add >= 0 else -1
    i_flush_ok = chat.find("} else if (isOnline) {", i_flush) if i_flush >= 0 else -1
    i_flush_call = chat.find("flushQueue()", i_flush_ok) if i_flush_ok >= 0 else -1
    rpt.check(0 <= i_add < i_flush < i_add + 400 and 0 <= i_flush_ok < i_flush_call < i_add + 1500,
              f"{chat_rel}: flush starts on Main only after the queued add landed",
              f"{chat_rel}: missing post-add Main flush hop after outbox.add(qm) (tasks 111/121)")

    # --- Task 121: ChatScreen consumes add() Boolean; surfaces not-persisted + failure telemetry.
    rpt.check("val persisted = outbox.add(qm)" in chat,
              f"{chat_rel}: consumes outbox.add() Boolean result (task 121)",
              f"{chat_rel}: missing `val persisted = outbox.add(qm)` -- queued-write failure is invisible (task 121)")
    rpt.check("message_queued_failed" in chat,
              f"{chat_rel}: logs message_queued_failed telemetry on add() failure (task 121)",
              f"{chat_rel}: missing message_queued_failed telemetry -- add() failure not observable (task 121)")
    rpt.check("Message queued but not persisted to outbox; it may be lost on restart." in chat,
              f"{chat_rel}: shows not-persisted error message on add() failure (task 121)",
              f"{chat_rel}: missing not-persisted user-facing error message (task 121)")
    rpt.check('"message_queued"' in chat and '"message_queued_failed"' in chat,
              f"{chat_rel}: original message_queued telemetry still present (success path unchanged, task 121)",
              f"{chat_rel}: original message_queued telemetry missing -- success path regressed (task 121)")
    i_persisted = chat.find("val persisted = outbox.add(qm)")
    i_not_persisted = chat.find("if (!persisted) {", i_persisted)
    i_failed_tel = chat.find('"message_queued_failed"', i_not_persisted)
    i_flush_ok = chat.find("} else if (isOnline) {", i_not_persisted)
    rpt.check(0 <= i_persisted < i_not_persisted < i_failed_tel < i_flush_ok,
              f"{chat_rel}: ordering persisted->!persisted branch->failure telemetry->else flush (task 121)",
              f"{chat_rel}: ChatScreen add() result handling ordering broken (task 121)")
    rpt.check("Outbox durable-write failure is visible (121)" in readme,
              "README: documents outbox durable-write failure visibility (task 121)",
              "README: missing task 121 outbox durable-write failure visibility note")

    # --- Screens: every TriggerLog/InvocationStore read/clear call is inside withContext(IO).
    for rel, text, kind in ((inv_rel, inv, "InvocationStore"), (perm_rel, perm, "TriggerLog")):
        io_read = f"withContext(Dispatchers.IO) {{ {kind}.read(context) }}"
        io_clear = f"withContext(Dispatchers.IO) {{ {kind}.clear(context) }}"
        rpt.check(text.count(f"{kind}.read(context)") == text.count(io_read) and text.count(io_read) >= 2,
                  f"{rel}: every {kind}.read(context) is inside withContext(Dispatchers.IO) (>=2)",
                  f"{rel}: bare {kind}.read(context) on Main or IO-wrapped reads < 2 (task 111)")
        rpt.check(text.count(f"{kind}.clear(context)") == text.count(io_clear) and text.count(io_clear) == 1,
                  f"{rel}: {kind}.clear(context) is inside withContext(Dispatchers.IO)",
                  f"{rel}: bare {kind}.clear(context) on Main (task 111)")
        rpt.check("import kotlinx.coroutines.withContext" in text and "import kotlinx.coroutines.Dispatchers" in text,
                  f"{rel}: Dispatchers/withContext imports for screen-side IO dispatch",
                  f"{rel}: missing Dispatchers/withContext imports (task 111)")
    rpt.check("LaunchedEffect(context)" in inv and "mutableStateOf(InvocationStore.read" not in inv,
              f"{inv_rel}: initial read is an async LaunchedEffect load, not a remember{{}} sync read",
              f"{inv_rel}: initial InvocationStore.read still synchronous in remember{{}} (task 111)")
    rpt.check("LaunchedEffect(context)" in perm and "mutableStateOf(TriggerLog.read" not in perm,
              f"{perm_rel}: initial read is an async LaunchedEffect load, not a remember{{}} sync read",
              f"{perm_rel}: initial TriggerLog.read still synchronous in remember{{}} (task 111)")

    for rel in (outbox_rel, chat_rel, inv_rel, perm_rel):
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (outbox/trigger store IO guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- outbox/trigger store IO guard would not run on relevant pushes (task 111)")
    for needle, label in [
        ("(111)", "names task 111"),
        ("Outbox/trigger-log IO off Main", "describes the outbox/trigger-log shipped bullet"),
        ("OutboxStore", "names OutboxStore"),
        ("NonCancellable", "names the performSend finally NonCancellable removal"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: outbox/trigger-log IO bullet {label}",
                  f"README.md: missing outbox/trigger-log IO bullet {label} (task 111)")


def check_agent_session_main_idle_finally(rpt, root):
    """AgentSessionManager.run() main (non-rook) path must always reset status to IDLE.

    The @rook remote path already had a try/finally calling onStatus(AgentStatus.IDLE).
    The main gateway loop did not: the streamError early return, the no-tool-calls
    normal return, and the maxRounds fall-through all exited without resetting status,
    leaving the UI/status observer stuck in SENDING/WAITING/STREAMING. (Task 89.)
    Guard pins: rook finally remains, and the main loop is wrapped in try/finally that
    calls onStatus(AgentStatus.IDLE) covering every exit.
    """
    am_rel = "app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt"
    am = read_text(root, am_rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    if am is None:
        rpt.fail(f"{am_rel} MISSING (main-path IDLE finally guard)")
        return

    idle = "onStatus(AgentStatus.IDLE)"
    rpt.check(am.count(idle) >= 2,
              f"{am_rel}: onStatus(AgentStatus.IDLE) appears >=2 times (rook finally + main-path finally)",
              f"{am_rel}: onStatus(AgentStatus.IDLE) appears {am.count(idle)} times (expected >=2) -- main path may exit without resetting status")

    # Rook path: finally + IDLE remains, before the main config setup.
    rook_collect = "client.streamResponses(rookInput, onPhase = onStatus).collect"
    i_rook_collect = am.find(rook_collect)
    i_main_setup = am.find("val config = currentConfig")
    rpt.check(i_rook_collect >= 0 and i_main_setup > i_rook_collect,
              f"{am_rel}: rook collect and main config setup anchors present in order",
              f"{am_rel}: missing/ misordered anchors for rook/main path split (rook collect or main config setup)")
    if i_rook_collect >= 0 and i_main_setup > i_rook_collect:
        rook_seg = am[i_rook_collect:i_main_setup]
        i_finally = rook_seg.find("} finally {")
        i_idle = rook_seg.find(idle)
        i_return = rook_seg.find("return", i_idle) if i_idle >= 0 else -1
        rpt.check(i_finally >= 0 and i_idle > i_finally and i_return > i_idle,
                  f"{am_rel}: @rook path keeps finally {{ onStatus(AgentStatus.IDLE) }} before return",
                  f"{am_rel}: @rook path lost its finally/onStatus(IDLE) guard (regression)")

    # Main path: try wraps the while loop, and a finally+IDLE covers the
    # limit-reached fallthrough / normal returns / streamError return.
    i_wire = am.find("var wireMessages: List<ChatMessage> = messagesForModel")
    i_while = am.find("while (rounds < maxRounds) {")
    i_try_main = am.find("try {", i_wire) if i_wire >= 0 else -1
    i_limit = am.find('val limitMsg = ChatMessage(')
    i_limit_save = am.find("saveCurrentSession()", i_limit) if i_limit >= 0 else -1
    # The main-path finally must come after the limit save (covers fallthrough).
    i_main_finally = am.find("} finally {", i_limit_save) if i_limit_save >= 0 else -1
    i_main_idle = am.find(idle, i_main_finally) if i_main_finally >= 0 else -1
    # try must be the one immediately wrapping the while (not some earlier try like the rook path).
    rpt.check(i_wire >= 0 and i_try_main > i_wire and i_while > i_try_main and (i_while - i_try_main) < 120,
              f"{am_rel}: main loop is wrapped by try {{ immediately before while (rounds < maxRounds) }}",
              f"{am_rel}: main loop is not wrapped in try {{ -- streamError/no-tool-calls/maxRounds exits can skip IDLE status reset")
    rpt.check(i_limit >= 0 and i_limit_save > i_limit and i_main_finally > i_limit_save and i_main_idle > i_main_finally,
              f"{am_rel}: main path finally {{ onStatus(AgentStatus.IDLE) }} comes after limit-reached save (covers all exits)",
              f"{am_rel}: main path missing finally/onStatus(IDLE) after limit-reached save -- status may stay stuck after exits")
    # The main finally must be the one that closes run() scope for the non-rook path:
    # it should appear after the tool-loop/limit block and before deriveTitle().
    i_derive = am.find("private fun deriveTitle(")
    rpt.check(i_main_finally >= 0 and i_derive > i_main_finally and i_main_idle < i_derive,
              f"{am_rel}: main-path IDLE finally is inside run() (before deriveTitle)",
              f"{am_rel}: main-path IDLE finally not positioned before deriveTitle() as expected")

    # Workflow watches AgentSessionManager.kt (defense-in-depth; also asserted elsewhere).
    rpt.check("app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches AgentSessionManager.kt (main-path IDLE finally guard)",
              ".gitea/workflows/static-checks.yaml: missing AgentSessionManager.kt watch -- main-path IDLE finally guard would not run on relevant pushes")


def check_tool_execute_io_dispatch(rpt, root):
    """Tool execution must run on Dispatchers.IO in both runtimes (blocking work off caller dispatcher).

    AgentSessionManager already wrapped tool.execute in withContext(Dispatchers.IO);
    HeadlessAgentRuntime ran it on the caller coroutine context (trigger SMS/call/notification
    runs) so blocking tools (exec/web/fs/network) could stall the trigger dispatcher. (Task 56.)
    Both runtimes must wrap tool.execute(args) in withContext(Dispatchers.IO) and no bare call
    may remain.
    """
    am_rel = "app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt"
    hr_rel = "app/src/main/java/com/sutliff/pocket/runtime/HeadlessAgentRuntime.kt"
    am = read_text(root, am_rel)
    hr = read_text(root, hr_rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for rel, txt in ((am_rel, am), (hr_rel, hr)):
        if txt is None:
            rpt.fail(f"{rel} MISSING (tool.execute IO-dispatch guard)")
    if am is None or hr is None:
        return

    wrapped = "withContext(Dispatchers.IO) { tool.execute(args) }"
    bare = "tool.execute(args)"

    for rel, txt in ((am_rel, am), (hr_rel, hr)):
        n_wrapped = txt.count(wrapped)
        n_bare = txt.count(bare)
        rpt.check(n_wrapped >= 1,
                  f"{rel}: tool.execute(args) wrapped in withContext(Dispatchers.IO) (blocking tool work off caller dispatcher)",
                  f"{rel}: missing withContext(Dispatchers.IO) {{ tool.execute(args) }} -- blocking tools can stall caller/trigger dispatcher")
        rpt.check(n_bare == n_wrapped,
                  f"{rel}: no bare tool.execute(args) call outside withContext(Dispatchers.IO) ({n_wrapped} wrapped)",
                  f"{rel}: found {n_bare} tool.execute(args) call(s) but only {n_wrapped} wrapped in withContext(Dispatchers.IO) -- bare blocking tool execution remains")
        rpt.check("import kotlinx.coroutines.Dispatchers" in txt,
                  f"{rel}: imports kotlinx.coroutines.Dispatchers (IO-dispatch)",
                  f"{rel}: missing Dispatchers import -- IO-dispatch wrapper cannot compile")
        rpt.check("import kotlinx.coroutines.withContext" in txt,
                  f"{rel}: imports kotlinx.coroutines.withContext (IO-dispatch)",
                  f"{rel}: missing withContext import -- IO-dispatch wrapper cannot compile")

    # Workflow watches both runtimes (also asserted by other guards; cheap defense-in-depth).
    rpt.check("app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches AgentSessionManager.kt (tool.execute IO-dispatch guard)",
              ".gitea/workflows/static-checks.yaml: missing AgentSessionManager.kt watch -- tool.execute IO-dispatch guard would not run on relevant pushes")
    rpt.check("app/src/main/java/com/sutliff/pocket/runtime/HeadlessAgentRuntime.kt" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches HeadlessAgentRuntime.kt (tool.execute IO-dispatch guard)",
              ".gitea/workflows/static-checks.yaml: missing HeadlessAgentRuntime.kt watch -- tool.execute IO-dispatch guard would not run on relevant pushes")


def check_streaming_sse_cancellation_rethrow(rpt, root):
    """Streaming SSE parse loops must not swallow CancellationException.

    InferenceClient.streamChat, RookClient.streamResponses, and
    RemoteAgentClient.streamResponses parse SSE lines inside a try/catch that
    logs-and-skips malformed chunks. A bare `catch (e: Exception)` also swallows
    kotlinx.coroutines.CancellationException, breaking structured coroutine
    cancellation (same class fixed in runtimes by tasks 51/52). Each loop must
    rethrow CancellationException (FQCN) before the generic skip catch. (Task 57.)
    """
    cases = [
        (
            "app/src/main/java/com/sutliff/pocket/network/InferenceClient.kt",
            'Log.w("PocketNet", "streamChat: skip malformed chunk:',
            "InferenceClient.streamChat",
        ),
        (
            "app/src/main/java/com/sutliff/pocket/network/RookClient.kt",
            'Log.w("RookClient", "skip malformed SSE:',
            "RookClient.streamResponses",
        ),
        (
            "app/src/main/java/com/sutliff/pocket/network/RemoteAgentClient.kt",
            'Log.w("RemoteAgentClient", "skip malformed SSE:',
            "RemoteAgentClient.streamResponses",
        ),
    ]
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for rel, malformed_anchor, label in cases:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (SSE CancellationException rethrow guard)")
            continue
        i_malformed = text.find(malformed_anchor)
        # Look in the window ending at the malformed-skip log for the cancel guard.
        window_start = max(0, i_malformed - 600) if i_malformed >= 0 else 0
        seg = text[window_start:i_malformed] if i_malformed >= 0 else ""
        i_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {")
        i_rethrow = seg.find("throw e", i_cancel) if i_cancel >= 0 else -1
        i_generic = seg.find("} catch (e: Exception) {")
        rpt.check(i_malformed >= 0,
                  f"{rel}: {label} SSE parse loop present (malformed-chunk skip anchor)",
                  f"{rel}: {label} malformed-chunk skip anchor missing -- SSE parse loop shape changed; update guard")
        rpt.check(0 <= i_cancel < i_rethrow < i_generic,
                  f"{rel}: {label} rethrows CancellationException before generic malformed-SSE skip",
                  f"{rel}: {label} catches Exception without rethrowing CancellationException first -- structured cancellation is swallowed")
        rpt.check("kotlinx.coroutines.CancellationException" in seg,
                  f"{rel}: {label} uses FQCN kotlinx.coroutines.CancellationException (no swallow)",
                  f"{rel}: {label} missing FQCN CancellationException rethrow in SSE parse loop")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (SSE CancellationException rethrow guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- SSE CancellationException rethrow guard would not run on relevant pushes")


def check_network_execute_use_and_cancel(rpt, root):
    """OkHttp execute() responses must be closed (.use{}) and cancel must propagate.

    Task 62: InferenceClient/RookClient/RemoteAgentClient leaked 7 OkHttp
    Response objects (execute() never closed) risking connection-pool
    exhaustion on repeated agent turns. Every execute() call in the network
    clients must be wrapped with .use { } (the response consumed inside the
    block). ConfigImportClient/Telemetry already used .use{} — the guard
    covers them too so regressions are caught. Also pins CancellationException
    rethrows in InferenceClient.listModels() and ConfigImportClient.fetchConfig()
    (generic catches that would otherwise swallow structured cancellation).
    Task 63: ProotManager.downloadFile() was the last uncovered execute()
    site -- it threw on non-2xx (and no-oped on a null body) without ever
    closing the Response, leaking the connection on every failed proot/
    Alpine download. It is now wrapped the same way and covered here.
    Structural needles only.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    # (rel, cancel_anchor_or_None, label) — cancel_anchor pins a CancellationException
    # rethrow that must appear before the generic catch in that file's guarded site.
    cases = [
        (f"{pkg}/network/InferenceClient.kt",
         'catch (e: kotlinx.coroutines.CancellationException) {\n                throw e\n            } catch (e: Exception) {\n                emptyList()',
         "InferenceClient.listModels"),
        (f"{pkg}/network/RookClient.kt", None, "RookClient"),
        (f"{pkg}/network/RemoteAgentClient.kt", None, "RemoteAgentClient"),
        (f"{pkg}/network/ConfigImportClient.kt",
         'catch (e: kotlinx.coroutines.CancellationException) {\n            throw e\n        } catch (e: Exception) {\n            ConfigImportResult.NetworkError(e)',
         "ConfigImportClient.fetchConfig"),
        (f"{pkg}/telemetry/Telemetry.kt", None, "Telemetry"),
        (f"{pkg}/runtime/ProotManager.kt", None, "ProotManager.downloadFile"),
    ]
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for rel, cancel_anchor, label in cases:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (network execute().use/cancel guard)")
            continue
        # Real OkHttp calls are `.execute()` (method call). The ConfigImportClient
        # KDoc mentions `execute()` in backticks without a leading dot — excluded.
        execute_calls = [ln for ln in text.splitlines() if ".execute()" in ln]
        use_calls = [ln for ln in execute_calls if ".execute().use" in ln]
        rpt.check(len(execute_calls) > 0,
                  f"{rel}: has OkHttp execute() call sites ({len(execute_calls)})",
                  f"{rel}: no .execute() call sites found -- guard anchor missing; network client shape changed")
        rpt.check(len(execute_calls) == len(use_calls),
                  f"{rel}: every OkHttp execute() is closed with .use{{}} ({len(use_calls)}/{len(execute_calls)})",
                  f"{rel}: {len(execute_calls) - len(use_calls)} OkHttp execute() call(s) not wrapped in .use{{}} -- leaked Response risks connection-pool exhaustion")
        if cancel_anchor is not None:
            rpt.check(cancel_anchor in text,
                      f"{rel}: {label} rethrows CancellationException before generic catch (no swallow)",
                      f"{rel}: {label} missing CancellationException rethrow before generic catch -- structured cancellation swallowed")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (network execute().use/cancel guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- network execute().use/cancel guard would not run on relevant pushes")

    # Task 63 structural anchor: the non-2xx throw (and the whole body copy)
    # must sit INSIDE the .use{} block, so a failed/null-body download still
    # closes the Response. The per-line count above alone would pass a
    # `.execute().use { }` with the old bare code restored after it.
    proot_text = read_text(root, f"{pkg}/runtime/ProotManager.kt") or ""
    rpt.check("client.newCall(request).execute().use { response ->\n            if (!response.isSuccessful)" in proot_text,
              "ProotManager.downloadFile: execute().use{} wraps the non-2xx throw + body copy (Response closed on failure/null body)",
              "ProotManager.downloadFile: execute().use{} must wrap the isSuccessful throw/body copy -- bare execute() leaks the Response on download failure")

    readme = read_text(root, "README.md") or ""
    rpt.check("OkHttp execute() responses are closed with .use{}" in readme,
              "README.md: documents OkHttp execute().use{} response closure (network leak guard)",
              "README.md: missing OkHttp execute().use{} response-closure note (task 62)")
    rpt.check("runtime/ProotManager.kt downloadFile" in readme,
              "README.md: documents ProotManager.downloadFile execute().use{} closure (task 63)",
              "README.md: missing ProotManager.downloadFile execute().use{} note (task 63)")


def check_sse_call_cancellation(rpt, root):
    """Streaming SSE flows must cancel the blocking OkHttp call on collector cancellation.

    Task 118: InferenceClient.streamChat, RookClient.streamResponses, and
    RemoteAgentClient.streamResponses are `flow { ... }.flowOn(Dispatchers.IO)` loops
    blocked in OkHttp execute()/BoundedLineReader.nextLine(). Cancelling the collector
    (ChatScreen Stop, trigger teardown) cannot interrupt a blocking read, so without
    cancelling the Call the read waits for the idle readTimeout (120s/300s) or the 600s
    callTimeout, holding the connection and the IO thread meanwhile -- Stop during a
    long first-token wait appears dead. Each flow captures `val call = client.newCall(
    request)`, registers `currentCoroutineContext()[Job]?.invokeOnCompletion {
    call.cancel() }` before execute(), and translates the post-cancel IOException out
    of execute()/nextLine() into CancellationException via ensureActive() (genuine IO
    failures on an active job propagate unchanged), so the task 51/52/57 collect
    guards see cancellation instead of a fake stream error. Structural needles only.

    Task 120: use Job.invokeOnCompletion { call.cancel() } (Job member, no import) to
    interrupt the blocking read on any completion. Do NOT import/use
    kotlinx.coroutines.invokeOnCancellation -- that extension resolves to internal
    CancellableContinuation.invokeOnCancellation, fails to compile (cannot access
    internal) and poisons type inference in the flow builders (cascade "Argument type
    mismatch K" / suspension errors). ensureActive() IS a kotlinx.coroutines extension
    on CoroutineContext and must stay imported.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    cases = [
        (f"{pkg}/network/InferenceClient.kt", "InferenceClient.streamChat"),
        (f"{pkg}/network/RookClient.kt", "RookClient.streamResponses"),
        (f"{pkg}/network/RemoteAgentClient.kt", "RemoteAgentClient.streamResponses"),
    ]
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for rel, label in cases:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (SSE call-cancellation guard)")
            continue
        # imports
        rpt.check("import kotlinx.coroutines.Job" in text,
                  f"{rel}: {label} imports kotlinx.coroutines.Job (cancel hook)",
                  f"{rel}: {label} missing kotlinx.coroutines.Job import -- invokeOnCancellation hook would not compile/run")
        rpt.check("import kotlinx.coroutines.currentCoroutineContext" in text,
                  f"{rel}: {label} imports currentCoroutineContext (cancel hook + ensureActive)",
                  f"{rel}: {label} missing currentCoroutineContext import -- cancellation hook/ensureActive unavailable")
        rpt.check("invokeOnCancellation" not in text,
                  f"{rel}: {label} contains no invokeOnCancellation (wrong API/import; use Job.invokeOnCompletion member, task 120)",
                  f"{rel}: {label} must NOT contain invokeOnCancellation -- wrong extension import breaks compile/type inference and the call name is unresolved on Job in this coroutines version; use invokeOnCompletion (task 120)")
        rpt.check("import kotlinx.coroutines.ensureActive" in text,
                  f"{rel}: {label} imports kotlinx.coroutines.ensureActive (extension used for post-cancel IO translation)",
                  f"{rel}: {label} missing kotlinx.coroutines.ensureActive import -- ensureActive is an extension and will not compile without its import")
        # segment from the captured call to the post-cancel translation catch
        i_call = text.find("val call = client.newCall(request)")
        rpt.check(i_call >= 0,
                  f"{rel}: {label} captures `val call = client.newCall(request)` for cancellation",
                  f"{rel}: {label} missing captured Call -- nothing to cancel on collector cancellation")
        if i_call < 0:
            continue
        seg = text[i_call:i_call + 9000]
        i_invoke = seg.find("currentCoroutineContext()[Job]?.invokeOnCompletion { call.cancel() }")
        i_execute = seg.find("call.execute().use { response ->")
        i_catch = seg.find("} catch (e: IOException) {")
        rpt.check(i_invoke >= 0,
                  f"{rel}: {label} registers invokeOnCompletion {{ call.cancel() }} on the collector Job",
                  f"{rel}: {label} missing invokeOnCompletion/call.cancel hook -- a blocked SSE read cannot be interrupted by collector cancellation")
        rpt.check(0 <= i_invoke < i_execute,
                  f"{rel}: {label} registers the cancel hook before execute() (hook armed before the blocking read)",
                  f"{rel}: {label} must register invokeOnCompletion before call.execute() -- registering after execute() leaves the first blocking read uncancellable")
        rpt.check(i_catch >= 0,
                  f"{rel}: {label} wraps the execute()/nextLine() body in catch (IOException) for post-cancel translation",
                  f"{rel}: {label} missing catch (IOException) around execute()/nextLine() -- post-cancel IOException would surface as a fake stream error")
        catch_seg = seg[i_catch:i_catch + 700] if i_catch >= 0 else ""
        rpt.check("currentCoroutineContext().ensureActive()" in catch_seg and "throw e" in catch_seg,
                  f"{rel}: {label} post-cancel IOException rethrows CancellationException via ensureActive() (genuine IO propagates)",
                  f"{rel}: {label} IOException catch must call ensureActive() before throw e -- post-cancel failures must become CancellationException, not stream errors")
        rpt.check(i_execute < i_catch,
                  f"{rel}: {label} execute() sits inside the try whose IOException catch translates post-cancel failures",
                  f"{rel}: {label} must execute inside the try (execute before catch) -- otherwise cancel-induced IOExceptions bypass the translation")
        rpt.check(text.count("invokeOnCompletion { call.cancel() }") >= 1,
                  f"{rel}: {label} has at least one invokeOnCompletion/call.cancel site",
                  f"{rel}: {label} has no invokeOnCompletion/call.cancel site -- SSE flow cannot be cancelled promptly")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (SSE call-cancellation guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- SSE call-cancellation guard would not run on relevant pushes")
    readme = read_text(root, "README.md") or ""
    rpt.check("invokeOnCompletion { call.cancel() }" in readme,
              "README.md: documents invokeOnCompletion/call.cancel prompt SSE cancellation (task 118)",
              "README.md: missing invokeOnCompletion/call.cancel note (task 118)")
    rpt.check("(118)" in readme and "first-token" in readme,
              "README.md: documents the first-token-wait prompt-cancellation behaviour (task 118)",
              "README.md: missing first-token prompt-cancellation note (task 118)")


def check_okhttp_call_timeouts(rpt, root):
    """Every OkHttpClient must set an overall call timeout (task 80).

    The connect/read/write timeouts are idle-only: a trickling endpoint
    that sends a byte every so often resets them forever, so one agent
    turn could hang indefinitely (per-line/content caps bound memory,
    not duration). ConfigImportClient already set callTimeout(20s) as
    precedent. Fix: generous named consts in the pure-JVM
    BoundedProcessOutput (streaming 600s, artifact download 900s, web
    60s, telemetry 30s -- all above the sum of each client's idle
    connect/read/write timeouts so legit slow-but-progressing calls are
    not cut); on expiry OkHttp raises IOException through the existing
    stream-collect guards to an Error event (no partial tool execution).
    Structural needles only (const VALUES newline-pinned); per-file and
    builder-vs-callTimeout sweep so a NEW builder without a callTimeout
    fails too.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    helper_rel = f"{pkg}/tools/BoundedProcessOutput.kt"
    helper = read_text(root, helper_rel) or ""
    for const_name, value in [
        ("STREAM_CALL_TIMEOUT_SECONDS", "600L"),
        ("DOWNLOAD_CALL_TIMEOUT_SECONDS", "900L"),
        ("WEB_CALL_TIMEOUT_SECONDS", "60L"),
        ("TELEMETRY_CALL_TIMEOUT_SECONDS", "30L"),
    ]:
        needle = f"const val {const_name}: Long = {value}\n"
        rpt.check(needle in helper,
                  f"{helper_rel}: {const_name} pinned at {value}s (overall call timeout const)",
                  f"{helper_rel}: missing '{const_name} = {value}' const declaration -- overall call timeout value changed/removed (task 80)")
    # (rel, const name, expected callTimeout applications)
    cases = [
        (f"{pkg}/network/InferenceClient.kt", "STREAM_CALL_TIMEOUT_SECONDS", 1),
        (f"{pkg}/network/RookClient.kt", "STREAM_CALL_TIMEOUT_SECONDS", 1),
        (f"{pkg}/network/RemoteAgentClient.kt", "STREAM_CALL_TIMEOUT_SECONDS", 1),
        (f"{pkg}/runtime/ProotManager.kt", "DOWNLOAD_CALL_TIMEOUT_SECONDS", 1),
        (f"{pkg}/tools/WebTools.kt", "WEB_CALL_TIMEOUT_SECONDS", 3),
        (f"{pkg}/telemetry/Telemetry.kt", "TELEMETRY_CALL_TIMEOUT_SECONDS", 1),
    ]
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    builder_rels = [rel for rel, _, _ in cases]
    for rel, const_name, expected in cases:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (OkHttp callTimeout guard)")
            continue
        needle = f".callTimeout(BoundedProcessOutput.{const_name}, TimeUnit.SECONDS)"
        applied = text.count(needle)
        rpt.check(applied == expected,
                  f"{rel}: callTimeout({const_name}) applied x{expected} (overall timeout bounds trickle-hangs)",
                  f"{rel}: expected {expected} '.callTimeout(BoundedProcessOutput.{const_name}, TimeUnit.SECONDS)' application(s), found {applied} -- overall call timeout missing/wrong (task 80)")
        total = text.count(".callTimeout(")
        rpt.check(total == expected,
                  f"{rel}: exactly {expected} .callTimeout( application(s) -- no builder lacks (or double-sets) the overall timeout",
                  f"{rel}: {total} raw .callTimeout( application(s), expected {expected} -- a builder may lack the overall timeout or use a non-const value (task 80)")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (OkHttp callTimeout guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- OkHttp callTimeout guard would not run on relevant pushes")
    # ProotManager previously used the bare default client (no builder at
    # all, hence no timeouts of any kind).
    proot = read_text(root, f"{pkg}/runtime/ProotManager.kt") or ""
    rpt.check("OkHttpClient()" not in proot,
              "ProotManager.kt: no bare OkHttpClient() default client (builder with DOWNLOAD_CALL_TIMEOUT_SECONDS instead)",
              "ProotManager.kt: bare OkHttpClient() restored -- download client has no overall call timeout (task 80)")
    # ConfigImportClient is the precedent: its literal 20s stays pinned.
    config_rel = f"{pkg}/network/ConfigImportClient.kt"
    config = read_text(root, config_rel) or ""
    rpt.check(".callTimeout(20, TimeUnit.SECONDS)" in config,
              "ConfigImportClient.kt: keeps precedent .callTimeout(20, TimeUnit.SECONDS)",
              "ConfigImportClient.kt: precedent callTimeout(20, TimeUnit.SECONDS) removed/changed (task 80)")
    rpt.check(config_rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {config_rel} (OkHttp callTimeout guard)",
              f".gitea/workflows/static-checks.yaml: missing {config_rel} watch -- OkHttp callTimeout guard would not run on relevant pushes")
    # Builder sweep: every OkHttpClient.Builder() in a guarded file must be
    # matched by a .callTimeout( application, so a new builder cannot be
    # added without an overall timeout.
    for rel in builder_rels + [config_rel]:
        text = read_text(root, rel) or ""
        builders = text.count("OkHttpClient.Builder()")
        timeouts = text.count(".callTimeout(")
        rpt.check(builders == timeouts and builders > 0,
                  f"{rel}: every OkHttpClient.Builder() ({builders}) has a matching .callTimeout( ({timeouts})",
                  f"{rel}: {builders} OkHttpClient.Builder() vs {timeouts} .callTimeout( -- a builder lacks an overall timeout (task 80)")
    rpt.check(helper_rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {helper_rel} (OkHttp callTimeout guard)",
              f".gitea/workflows/static-checks.yaml: missing {helper_rel} watch -- OkHttp callTimeout guard would not run on relevant pushes")
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/BoundedProcessOutputTest.kt"
    test = read_text(root, test_rel) or ""
    rpt.check("callTimeoutConstantsAreGenerousAndOrdered" in test
              and all(n in test for n in ("STREAM_CALL_TIMEOUT_SECONDS", "DOWNLOAD_CALL_TIMEOUT_SECONDS",
                                          "WEB_CALL_TIMEOUT_SECONDS", "TELEMETRY_CALL_TIMEOUT_SECONDS")),
              "BoundedProcessOutputTest.kt: pins all four callTimeout consts + ordering/sum invariants",
              "BoundedProcessOutputTest.kt: callTimeout const pin test missing/gutted (task 80)")
    readme = read_text(root, "README.md") or ""
    rpt.check("overall callTimeout from named" in readme
              and "STREAM_CALL_TIMEOUT_SECONDS" in readme
              and "DOWNLOAD_CALL_TIMEOUT_SECONDS" in readme
              and "WEB_CALL_TIMEOUT_SECONDS" in readme
              and "TELEMETRY_CALL_TIMEOUT_SECONDS" in readme,
              "README.md: documents per-client overall callTimeout consts/values (task 80)",
              "README.md: missing overall callTimeout documentation/const names (task 80)")


def check_bounded_download_copy(rpt, root):
    """Proot/Alpine download + bundled-asset copies must be byte-capped (task 67).

    ProotManager.downloadFile used to copy the OkHttp body stream to the
    destination file with an unbounded stream copy: OkHttp readTimeout is
    idle-only, so an endless trickling peer filled app storage without
    limit during first-launch setup. The bundled asset copies
    (env/proot, env/alpine-rootfs.tar.gz) used the same unbounded copy.
    Fix: pure-JVM BoundedProcessOutput.copyBounded refuses (throws) a
    chunk that would cross maxBytes without writing it; downloadFile
    takes a per-artifact cap and deletes the partial dest on failure
    (and throws on a null body instead of silently no-oping);
    extractBundledProot deletes prootBin on failure and
    extractBundledAlpine already deletes its temp tar in finally.
    Caps (newline-pinned values, 32->320 substring trap): proot 32 MiB,
    Alpine tar 256 MiB -- both well above the real artifacts (single-
    digit MiB proot binary; few-MiB minirootfs download / tens-of-MiB
    bundled provisioned rootfs). Task 68 closes the twin in
    downloadProot: the preseeded seed copy was guarded only by a
    lower-bound length check, so a junk multi-GB seed (e.g. pushed to
    /sdcard/Download/pocket-proot for validation) filled app storage
    on first launch. Seeds must now satisfy the pure
    isPlausibleProotSeedLength predicate (> MIN_PROOT_SEED_BYTES and
    <= MAX_PROOT_DOWNLOAD_BYTES), the copy goes through copyBounded,
    the partial prootBin is deleted on failure, and a failed seed
    copy falls through to the download URLs. Structural needles only.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    helper_rel = f"{pkg}/tools/BoundedProcessOutput.kt"
    proot_rel = f"{pkg}/runtime/ProotManager.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/tools/BoundedProcessOutputTest.kt"
    helper = read_text(root, helper_rel)
    proot = read_text(root, proot_rel)
    test = read_text(root, test_rel)
    readme = read_text(root, "README.md") or ""
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    if helper is None:
        rpt.fail(f"{helper_rel} MISSING (bounded download copy guard)")
    else:
        rpt.check("fun copyBounded(inputStream: InputStream, outputStream: OutputStream, maxBytes: Long): Long" in helper,
                  f"{helper_rel}: exposes copyBounded(inputStream, outputStream, maxBytes) helper",
                  f"{helper_rel}: missing BoundedProcessOutput.copyBounded helper -- download copies would be unbounded")
        rpt.check("val limit = maxBytes.coerceAtLeast(0L)" in helper and "if (total + n > limit)" in helper,
                  f"{helper_rel}: copyBounded clamps cap and refuses over-cap chunk before writing (total + n > limit)",
                  f"{helper_rel}: copyBounded missing limit clamp / over-cap refuse check -- over-cap chunk could be written")
        rpt.check('throw IllegalStateException("bounded copy exceeds $limit bytes")' in helper,
                  f"{helper_rel}: copyBounded throws IllegalStateException on over-cap (partial dest is caller's to delete)",
                  f"{helper_rel}: copyBounded does not throw on over-cap -- endless download would silently truncate instead of failing")
        rpt.check("const val MAX_PROOT_DOWNLOAD_BYTES: Long = 32L * 1024L * 1024L\n" in helper,
                  f"{helper_rel}: pins MAX_PROOT_DOWNLOAD_BYTES = 32 MiB proot cap",
                  f"{helper_rel}: missing 32 MiB proot download cap declaration -- proot download/bundled copy cap changed or unwired")
        rpt.check("const val MAX_ALPINE_TAR_BYTES: Long = 256L * 1024L * 1024L\n" in helper,
                  f"{helper_rel}: pins MAX_ALPINE_TAR_BYTES = 256 MiB Alpine tar cap",
                  f"{helper_rel}: missing 256 MiB Alpine tar cap declaration -- Alpine download/bundled copy cap changed or unwired")
        rpt.check("const val MIN_PROOT_SEED_BYTES: Long = 100_000L\n" in helper,
                  f"{helper_rel}: pins MIN_PROOT_SEED_BYTES = 100000 seed floor",
                  f"{helper_rel}: missing 100000-byte proot seed floor declaration -- seed plausibility floor changed or unwired")
        rpt.check("fun isPlausibleProotSeedLength(length: Long, maxBytes: Long = MAX_PROOT_DOWNLOAD_BYTES): Boolean" in helper and "length > MIN_PROOT_SEED_BYTES && length <= maxBytes.coerceAtLeast(0L)" in helper,
                  f"{helper_rel}: isPlausibleProotSeedLength rejects at/below-floor and over-cap seed lengths (pure predicate)",
                  f"{helper_rel}: missing isPlausibleProotSeedLength structural predicate -- oversized seeds would not be skipped")
        for forbidden in ("import android.", "import androidx."):
            rpt.check(forbidden not in helper,
                      f"{helper_rel}: pure JVM (no {forbidden!r})",
                      f"{helper_rel}: references {forbidden!r} -- copyBounded must stay Android-free pure logic")
    if proot is None:
        rpt.fail(f"{proot_rel} MISSING (bounded download copy guard)")
    else:
        rpt.check("input.copyTo(" not in proot and ".copyTo(output)" not in proot,
                  f"{proot_rel}: no unbounded stream-to-file copy left (no input stream copy into output)",
                  f"{proot_rel}: still contains an unbounded stream copy into the destination output -- a trickling download fills app storage")
        rpt.check(proot.count("BoundedProcessOutput.copyBounded(") >= 4,
                  f"{proot_rel}: bounded copy wired at >= 4 sites (bundled proot, bundled Alpine, downloadFile, preseeded seed)",
                  f"{proot_rel}: BoundedProcessOutput.copyBounded wiring missing at a bundled/download/seed site (need >= 4)")
        rpt.check("downloadFile(url, prootBin, BoundedProcessOutput.MAX_PROOT_DOWNLOAD_BYTES)" in proot,
                  f"{proot_rel}: proot download passes MAX_PROOT_DOWNLOAD_BYTES cap",
                  f"{proot_rel}: proot downloadFile call missing MAX_PROOT_DOWNLOAD_BYTES cap -- proot download not byte-bounded")
        rpt.check("downloadFile(url, tarFile, BoundedProcessOutput.MAX_ALPINE_TAR_BYTES)" in proot,
                  f"{proot_rel}: Alpine download passes MAX_ALPINE_TAR_BYTES cap",
                  f"{proot_rel}: Alpine downloadFile call missing MAX_ALPINE_TAR_BYTES cap -- Alpine download not byte-bounded")
        i_dl = proot.find("private fun downloadFile")
        dl_seg = proot[i_dl:i_dl + 1600] if i_dl >= 0 else ""
        rpt.check("BoundedProcessOutput.copyBounded(input, output, maxBytes)" in dl_seg and dl_seg.count("dest.delete()") >= 2,
                  f"{proot_rel}: downloadFile copies via copyBounded(input, output, maxBytes) and deletes partial dest on non-2xx and copy failure",
                  f"{proot_rel}: downloadFile missing bounded copy / partial-dest delete (non-2xx + copy failure) -- failed download leaves a partial file")
        rpt.check("Download empty body" in dl_seg,
                  f"{proot_rel}: downloadFile throws on null body (no silent empty-dest success)",
                  f"{proot_rel}: downloadFile missing null-body throw -- a null body could leave a stale/empty dest treated as downloaded")
        i_bp = proot.find("private fun extractBundledProot")
        bp_seg = proot[i_bp:i_bp + 1200] if i_bp >= 0 else ""
        rpt.check("MAX_PROOT_DOWNLOAD_BYTES" in bp_seg and "prootBin.delete()" in bp_seg,
                  f"{proot_rel}: bundled proot copy is capped and partial prootBin deleted on failure",
                  f"{proot_rel}: bundled proot extraction missing cap / partial-binary delete")
        i_ba = proot.find("private fun extractBundledAlpine")
        ba_seg = proot[i_ba:i_ba + 1200] if i_ba >= 0 else ""
        rpt.check("MAX_ALPINE_TAR_BYTES" in ba_seg,
                  f"{proot_rel}: bundled Alpine copy passes MAX_ALPINE_TAR_BYTES cap",
                  f"{proot_rel}: bundled Alpine extraction missing MAX_ALPINE_TAR_BYTES cap")
        rpt.check("seed.copyTo(" not in proot,
                  f"{proot_rel}: no unbounded preseeded seed file copy left",
                  f"{proot_rel}: still contains the unbounded preseeded seed copy -- a junk multi-GB seed fills app storage")
        i_dp = proot.find("private fun downloadProot")
        dp_seg = proot[i_dp:i_dp + 2400] if i_dp >= 0 else ""
        i_pred = dp_seg.find("BoundedProcessOutput.isPlausibleProotSeedLength(it.length())")
        i_copy = dp_seg.find("BoundedProcessOutput.copyBounded(", i_pred) if i_pred >= 0 else -1
        i_seeded = dp_seg.find("proot seeded from", i_copy) if i_copy >= 0 else -1
        i_del = dp_seg.find("prootBin.delete()", i_seeded) if i_seeded >= 0 else -1
        i_fall = dp_seg.find("falling back to download", i_del) if i_del >= 0 else -1
        rpt.check(0 <= i_pred < i_copy < i_seeded < i_del < i_fall and "FileInputStream(seed).use {" in dp_seg and "input, output, BoundedProcessOutput.MAX_PROOT_DOWNLOAD_BYTES" in dp_seg and "it.length() > 100000" not in dp_seg,
                  f"{proot_rel}: downloadProot seed path is plausible-length gated, copyBounded at MAX_PROOT_DOWNLOAD_BYTES with partial prootBin deleted on failure, then falls through to downloads",
                  f"{proot_rel}: downloadProot seed path missing ordered plausible-length predicate < copyBounded < seeded-success < partial delete < fall-back -- oversized/failed seed could fill storage or abort setup")
    if test is None:
        rpt.fail(f"{test_rel} MISSING (bounded download copy unit tests)")
    else:
        for needle, label in (
                ("copyBounded", "copyBounded coverage"),
                ("copyBoundedUnderLimitCopiesAllAndReturnsCount", "under-limit copy case"),
                ("copyBoundedExactLimitCopiesAll", "exact-limit copy case"),
                ("copyBoundedOverLimitThrowsAndDestStaysWithinCap", "over-limit rejection case"),
                ("copyBoundedEmptyStreamReturnsZero", "empty-stream case"),
                ("copyBoundedLargeStreamIsBounded", "large-stream bounded case"),
                ("downloadCapsAreWellAboveRealArtifacts", "artifact-cap pin case"),
                ("MAX_PROOT_DOWNLOAD_BYTES", "proot cap pin"),
                ("MAX_ALPINE_TAR_BYTES", "Alpine cap pin"),
                ("isPlausibleProotSeedLength", "seed-length plausibility case"),
                ("prootSeedLengthPlausibilityRejectsTinyAndOversized", "seed tiny/oversized rejection case"),
                ("MIN_PROOT_SEED_BYTES", "seed minimum pin"),
        ):
            rpt.check(needle in test,
                      f"{test_rel}: contains {label} ({needle!r})",
                      f"{test_rel}: {label} missing ({needle!r}) -- bounded-copy unit-test coverage was gutted")
        for forbidden in ("import android.", "import androidx.", "org.mockito", "io.mockk", "androidx.test"):
            rpt.check(forbidden not in test,
                      f"{test_rel}: pure JVM (no {forbidden!r})",
                      f"{test_rel}: references {forbidden!r} -- bounded-copy tests must stay Android-free pure logic")
    for watched in (proot_rel, helper_rel):
        rpt.check(watched in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {watched} (bounded download copy guard)",
                  f".gitea/workflows/static-checks.yaml: missing {watched} watch -- bounded-download-copy guard would not run on relevant pushes")
    rpt.check("BoundedProcessOutput.copyBounded" in readme and "MAX_ALPINE_TAR_BYTES" in readme and "MAX_PROOT_DOWNLOAD_BYTES" in readme,
              "README.md: documents bounded download/bundled copies via copyBounded with proot/Alpine caps (task 67)",
              "README.md: missing bounded download copy note naming copyBounded + MAX_PROOT_DOWNLOAD_BYTES/MAX_ALPINE_TAR_BYTES (task 67)")
    rpt.check("isPlausibleProotSeedLength" in readme and "falls through to the download URLs" in readme,
              "README.md: documents bounded preseeded seed path with fall-through to downloads (task 68)",
              "README.md: missing preseeded seed bound note naming isPlausibleProotSeedLength + fall-through to downloads (task 68)")


def check_trigger_receiver_go_async(rpt, root):
    """Trigger receivers must keep the process alive via goAsync() (task 64).

    SmsTriggerReceiver/CallReceiver previously launched the multi-minute
    headless agent run on an instance-level scope with NO goAsync() --
    onReceive returned instantly and Android could reclaim the process
    mid-run, silently killing SMS/call triggers. They must now take a
    PendingResult via goAsync(), run everything (rule match + headless
    run, inlined as a suspend call -- no nested launches that could skip
    finish) on AgentApp.appScope, and call pending.finish() in a finally
    covering every path including a rule miss. Structural needles only:
    ordering goAsync < launch < cancel-rethrow < generic catch < finally
    < finish, exactly one launch per receiver, and no instance scope /
    locally-constructed CoroutineScope in either receiver file.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    for rel, label in [
        (f"{pkg}/triggers/SmsTriggerReceiver.kt", "SmsTriggerReceiver"),
        (f"{pkg}/triggers/CallReceiver.kt", "CallReceiver"),
    ]:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (trigger-receiver goAsync guard)")
            continue
        i_goasync = text.find("val pending = goAsync()")
        i_launch = text.find("AgentApp.appScope.launch {", i_goasync) if i_goasync >= 0 else -1
        i_cancel = text.find("} catch (e: kotlinx.coroutines.CancellationException) {", i_launch) if i_launch >= 0 else -1
        i_rethrow = text.find("throw e", i_cancel) if i_cancel >= 0 else -1
        i_generic = text.find("} catch (e: Exception) {", i_cancel) if i_cancel >= 0 else -1
        i_finally = text.find("} finally {", i_generic) if i_generic >= 0 else -1
        i_finish = text.find("pending.finish()", i_finally) if i_finally >= 0 else -1
        rpt.check(0 <= i_goasync < i_launch < i_cancel < i_rethrow < i_generic < i_finally < i_finish,
                  f"{rel}: goAsync() < AgentApp.appScope.launch < CancellationException rethrow < generic catch < finally < pending.finish() (no skipped finish on any path)",
                  f"{rel}: missing/!ordered goAsync()/appScope.launch/cancel-rethrow/generic/finally/finish -- Android may reclaim the process mid-run or finish() can be skipped")
        rpt.check(text.count(".launch {") == 1 and "AgentApp.appScope.launch {" in text,
                  f"{rel}: exactly one launch, on AgentApp.appScope (no nested launches that could skip pending.finish())",
                  f"{rel}: must launch exactly once via AgentApp.appScope.launch -- nested/second launches can skip pending.finish()")
        rpt.check("private val scope" not in text and "CoroutineScope(" not in text and "SupervisorJob" not in text,
                  f"{rel}: no instance-level receiver scope (scope lives in AgentApp companion)",
                  f"{rel}: instance-level CoroutineScope found -- per-broadcast receiver instances die with their scope; use AgentApp.appScope")
        rpt.check("import com.sutliff.pocket.AgentApp" in text,
                  f"{rel}: imports AgentApp for the app-lifetime scope",
                  f"{rel}: missing AgentApp import -- appScope launch cannot be the long-lived host")
        rpt.check("private suspend fun startAgentSession" in text,
                  f"{rel}: startAgentSession is a suspend fun inlined in the single launch (no nested launch)",
                  f"{rel}: startAgentSession must be suspend and called inline -- a nested launch would outlive/finish-before the pending result")
        rpt.check(text.count("pending.finish()") == 1,
                  f"{rel}: pending.finish() called exactly once (in finally)",
                  f"{rel}: pending.finish() must appear exactly once in the finally block")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (trigger-receiver goAsync guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- trigger-receiver goAsync guard would not run on relevant pushes")
    rel = f"{pkg}/AgentApp.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (trigger-receiver goAsync guard)")
    else:
        rpt.check("val appScope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)" in text,
                  f"{rel}: companion defines appScope = CoroutineScope(SupervisorJob() + Dispatchers.IO) (outlives receiver instances)",
                  f"{rel}: missing companion appScope definition -- trigger receivers have no long-lived scope to launch on")
        rpt.check("import kotlinx.coroutines.CoroutineScope" in text and "import kotlinx.coroutines.Dispatchers" in text and "import kotlinx.coroutines.SupervisorJob" in text,
                  f"{rel}: imports CoroutineScope/Dispatchers/SupervisorJob for appScope",
                  f"{rel}: missing coroutine imports for appScope definition")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (trigger-receiver goAsync guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- trigger-receiver goAsync guard would not run on relevant pushes")
    for needle, label in [
        ("goAsync()", "names goAsync()"),
        ("AgentApp.appScope", "names AgentApp.appScope"),
        ("call `pending.finish()` in `finally` on every path including a rule miss", "names pending.finish() in finally incl. rule-miss"),
        ("keep the process alive", "describes the process-hold rationale"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: trigger-receiver goAsync bullet {label}",
                  f"README.md: missing goAsync bullet {label} (task 64)")


def check_headless_run_gate(rpt, root):
    """SMS/call receivers must not stack overlapping headless runs (task 75).

    SmsTriggerReceiver/CallReceiver previously launched a multi-minute
    HeadlessAgentRuntime run per matching broadcast with no concurrency
    bound -- anyone who can SMS/call the phone could stack unbounded
    overlapping proot/LLM sessions. Both receivers now share one
    app-lifetime HeadlessRunGate (CAS tryAcquire/release, held in the
    AgentApp companion because receivers are recreated per broadcast):
    acquire AFTER the rule match, busy triggers log + telemetry
    ignored_busy + TriggerLog ignored_busy and skip the run, and the
    gate is released in finally ONLY if this launch acquired it (a
    rule-miss/busy path must never clear another run's hold).
    Structural needles only: gate purity + CAS/set, companion wiring,
    firstMatch < tryAcquire < busy-event < startAgentSession ordering,
    conditional release < pending.finish() in finally, no per-instance
    gate state (no AtomicBoolean) in either receiver, test needles,
    workflow watches, README bullet.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    gate_rel = f"{pkg}/triggers/HeadlessRunGate.kt"
    gate = read_text(root, gate_rel)
    if gate is None:
        rpt.fail(f"{gate_rel} MISSING (headless-run gate guard)")
    else:
        rpt.check("class HeadlessRunGate" in gate,
                  f"{gate_rel}: defines HeadlessRunGate",
                  f"{gate_rel}: missing HeadlessRunGate class")
        rpt.check("AtomicBoolean(false)" in gate and "running.compareAndSet(false, true)" in gate,
                  f"{gate_rel}: single-slot CAS claim (AtomicBoolean(false) + compareAndSet(false, true))",
                  f"{gate_rel}: missing CAS claim -- tryAcquire must be one atomic compare-and-set")
        rpt.check("running.set(false)" in gate,
                  f"{gate_rel}: release() frees the slot (running.set(false))",
                  f"{gate_rel}: missing release() slot-free -- acquired runs would block all later triggers")
        rpt.check("import android" not in gate and "androidx" not in gate,
                  f"{gate_rel}: pure JVM (no Android imports, plain-JVM testable)",
                  f"{gate_rel}: Android import found -- gate must stay pure JVM for unit tests")
        rpt.check(gate_rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {gate_rel} (headless-run gate guard)",
                  f".gitea/workflows/static-checks.yaml: missing {gate_rel} watch -- headless-run gate guard would not run on relevant pushes")
    app_rel = f"{pkg}/AgentApp.kt"
    app = read_text(root, app_rel)
    if app is None:
        rpt.fail(f"{app_rel} MISSING (headless-run gate guard)")
    else:
        rpt.check("import com.sutliff.pocket.triggers.HeadlessRunGate" in app and "val headlessRunGate: HeadlessRunGate = HeadlessRunGate()" in app,
                  f"{app_rel}: companion holds the single app-lifetime headlessRunGate",
                  f"{app_rel}: missing companion headlessRunGate -- receivers are recreated per broadcast, the gate must outlive them")
        rpt.check(app_rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {app_rel} (headless-run gate guard)",
                  f".gitea/workflows/static-checks.yaml: missing {app_rel} watch -- headless-run gate guard would not run on relevant pushes")
    for rel, busy_event in [
        (f"{pkg}/triggers/SmsTriggerReceiver.kt", "sms_trigger_ignored_busy"),
        (f"{pkg}/triggers/CallReceiver.kt", "call_trigger_ignored_busy"),
    ]:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (headless-run gate guard)")
            continue
        rpt.check("AtomicBoolean" not in text,
                  f"{rel}: no per-instance AtomicBoolean (gate state is the shared AgentApp.headlessRunGate)",
                  f"{rel}: per-instance AtomicBoolean found -- receivers are recreated per broadcast, a local flag gates nothing")
        rpt.check("var acquired = false" in text,
                  f"{rel}: tracks local acquired flag for release-only-if-acquired",
                  f"{rel}: missing local acquired flag -- finally release must be conditional on this launch's acquire")
        i_match = text.find("TriggerStore.firstMatch")
        i_acquire = text.find("AgentApp.headlessRunGate.tryAcquire()", i_match) if i_match >= 0 else -1
        i_busy = text.find(busy_event, i_acquire) if i_acquire >= 0 else -1
        i_start = text.find("startAgentSession(context, rule", i_acquire) if i_acquire >= 0 else -1
        rpt.check(0 <= i_match < i_acquire < i_busy < i_start,
                  f"{rel}: firstMatch < headlessRunGate.tryAcquire() < {busy_event} telemetry < startAgentSession (acquire after rule match, busy skips the run)",
                  f"{rel}: missing/!ordered firstMatch/tryAcquire/busy/startAgentSession -- gate must be claimed only after a rule match and busy triggers must not start a run")
        rpt.check('event = "ignored_busy"' in text,
                  f"{rel}: busy path records TriggerLog ignored_busy entry",
                  f"{rel}: missing TriggerLog ignored_busy entry on the busy path")
        i_finally = text.find("} finally {", i_start) if i_start >= 0 else -1
        i_release = text.find("if (acquired) AgentApp.headlessRunGate.release()", i_finally) if i_finally >= 0 else -1
        i_finish = text.find("pending.finish()", i_release) if i_release >= 0 else -1
        rpt.check(0 <= i_finally < i_release < i_finish and text.count("AgentApp.headlessRunGate.release()") == 1,
                  f"{rel}: finally releases gate only if acquired (single conditional release) before pending.finish()",
                  f"{rel}: missing/!ordered conditional release in finally -- an unconditional release would clear another run's hold")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (headless-run gate guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- headless-run gate guard would not run on relevant pushes")
    test_rel = "app/src/test/java/com/sutliff/pocket/triggers/HeadlessRunGateTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (headless-run gate guard)")
    else:
        for needle, label in [
            ("class HeadlessRunGateTest", "test class"),
            ("fun firstAcquireSucceedsSecondAcquireFails", "exclusivity case"),
            ("fun releaseThenReacquireSucceeds", "release-then-reacquire case"),
            ("fun doubleReleaseIsHarmlessAndReacquirable", "double-release case"),
            ("fun releaseWithoutAcquireIsHarmless", "release-without-acquire case"),
        ]:
            rpt.check(needle in test,
                      f"{test_rel}: {label} present",
                      f"{test_rel}: missing {label} ({needle}) -- gate semantics need plain-JVM coverage")
        rpt.check("import android" not in test and "androidx" not in test,
                  f"{test_rel}: Android-free (fresh pure-JVM gate per test, no mocks)",
                  f"{test_rel}: Android import found -- gate tests must stay plain JVM")
    for needle, label in [
        ("HeadlessRunGate", "names HeadlessRunGate"),
        ("AgentApp.headlessRunGate", "names AgentApp.headlessRunGate"),
        ("tryAcquire()", "names tryAcquire()"),
        ("ignored_busy", "names ignored_busy handling"),
        ("released in `finally` only when this launch acquired it", "names release-only-if-acquired"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: headless-run gate bullet {label}",
                  f"README.md: missing headless-run gate bullet {label} (task 75)")


def check_notification_decision_gate(rpt, root):
    """Notification decisions must be bounded to one in flight (task 79).

    NotificationTriggerService previously launched a handleNotification
    coroutine per posted notification with no bound: every launch queued
    on decisionMutex and each queued decision pays an opt-in DataStore
    read plus TriggerStore load/decode/per-rule regex compile, so an
    app flooding notifications grew the queue without bound. The service
    is a singleton instance, so one pure-JVM NotificationDecisionGate
    field bounds all notifications: the slot is claimed on the callback
    thread BEFORE scope.launch (claiming inside the launched coroutine
    would not bound the launch queue itself), a busy claim drops+logs
    and returns before launch (no TriggerLog/telemetry write per drop),
    and the slot is freed in the launched coroutine's finally. The gate
    covers only the decision -- dedupe/rate-limit/sessionRunning CAS
    ordering inside the single admitted decision is unchanged (pinned
    by check_no_runblocking_notification_telemetry). Structural needles
    only (CAS/set code, exact finally-release block, ordering).
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    gate_rel = f"{pkg}/triggers/NotificationDecisionGate.kt"
    gate = read_text(root, gate_rel)
    if gate is None:
        rpt.fail(f"{gate_rel} MISSING (notification-decision gate guard)")
    else:
        rpt.check("class NotificationDecisionGate" in gate,
                  f"{gate_rel}: defines NotificationDecisionGate",
                  f"{gate_rel}: missing NotificationDecisionGate class")
        rpt.check("AtomicBoolean(false)" in gate and "inFlight.compareAndSet(false, true)" in gate,
                  f"{gate_rel}: single-slot CAS claim (AtomicBoolean(false) + compareAndSet(false, true))",
                  f"{gate_rel}: missing CAS claim -- tryAcquire must be one atomic compare-and-set")
        rpt.check("inFlight.set(false)" in gate,
                  f"{gate_rel}: release() frees the slot (inFlight.set(false))",
                  f"{gate_rel}: missing release() slot-free -- a stuck slot would drop every later decision")
        rpt.check("fun tryAcquire(): Boolean" in gate and "fun release()" in gate and "fun isInFlight(): Boolean" in gate,
                  f"{gate_rel}: tryAcquire/release/isInFlight surface",
                  f"{gate_rel}: missing tryAcquire/release/isInFlight -- gate API changed")
        rpt.check("import android" not in gate and "androidx" not in gate,
                  f"{gate_rel}: pure JVM (no Android imports, plain-JVM testable)",
                  f"{gate_rel}: Android import found -- gate must stay pure JVM for unit tests")
        rpt.check(gate_rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {gate_rel} (notification-decision gate guard)",
                  f".gitea/workflows/static-checks.yaml: missing {gate_rel} watch -- notification-decision gate guard would not run on relevant pushes")
    rel = f"{pkg}/triggers/NotificationTriggerService.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (notification-decision gate guard)")
    else:
        rpt.check("private val decisionGate = NotificationDecisionGate()" in text,
                  f"{rel}: service holds one NotificationDecisionGate (singleton service bounds all notifications)",
                  f"{rel}: missing decisionGate field -- a Service singleton gate must bound every decision")
        finally_finish = "} finally {\n                decisionGate.release()\n            }"
        i_acquire = text.find("if (!decisionGate.tryAcquire()) {")
        i_busy = text.find('Log.d(TAG, "Ignored notification from $pkg (notification decision already in flight)")', i_acquire) if i_acquire >= 0 else -1
        i_launch = text.find("scope.launch {", i_busy) if i_busy >= 0 else -1
        i_handle = text.find("handleNotification(pkg, notificationKey, fullText)", i_launch) if i_launch >= 0 else -1
        i_finally = text.find(finally_finish, i_launch) if i_launch >= 0 else -1
        busy_segment = text[i_busy:i_launch] if 0 <= i_busy < i_launch else ""
        rpt.check(0 <= i_acquire < i_busy < i_launch < i_handle < i_finally
                  and "return" in busy_segment
                  and text.count("decisionGate.tryAcquire()") == 1
                  and text.count("decisionGate.release()") == 1,
                  f"{rel}: tryAcquire < busy drop+log+return < scope.launch < handleNotification < finally-release (claim before launch, single release)",
                  f"{rel}: missing/!ordered tryAcquire/busy/launch/handle/finally-release -- the decision queue bound must claim before launch and free exactly once in finally")
        i_mutex = text.find("decisionMutex.withLock {", i_handle) if i_handle >= 0 else -1
        i_cas = text.find("sessionRunning.compareAndSet(false, true)", i_mutex) if i_mutex >= 0 else -1
        rpt.check(0 <= i_handle < i_mutex < i_cas,
                  f"{rel}: admitted decision still runs under decisionMutex with sessionRunning CAS after it (79 preserves 66 ordering)",
                  f"{rel}: decisionMutex/sessionRunning ordering broken -- gate must not replace the serialized decision")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (notification-decision gate guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- notification-decision gate guard would not run on relevant pushes")
    test_rel = "app/src/test/java/com/sutliff/pocket/triggers/NotificationDecisionGateTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (notification-decision gate guard)")
    else:
        for needle, label in [
            ("class NotificationDecisionGateTest", "test class"),
            ("fun firstAcquireSucceedsSecondAcquireFails", "exclusivity case"),
            ("fun releaseThenReacquireSucceeds", "release-then-reacquire case"),
            ("fun doubleReleaseIsHarmlessAndReacquirable", "double-release case"),
            ("fun releaseWithoutAcquireIsHarmless", "release-without-acquire case"),
            ("fun instancesAreIndependent", "independent-instances case"),
        ]:
            rpt.check(needle in test,
                      f"{test_rel}: {label} present",
                      f"{test_rel}: missing {label} ({needle}) -- gate semantics need plain-JVM coverage")
        rpt.check("import android" not in test and "androidx" not in test,
                  f"{test_rel}: Android-free (fresh pure-JVM gate per test, no mocks)",
                  f"{test_rel}: Android import found -- gate tests must stay plain JVM")
    for needle, label in [
        ("NotificationDecisionGate", "names NotificationDecisionGate"),
        ("tryAcquire()", "names tryAcquire()"),
        ("notification decision already in flight", "names the busy drop log"),
        ("check_notification_decision_gate", "names this guard"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: notification-decision gate bullet {label}",
                  f"README.md: missing notification-decision gate bullet {label} (task 79)")


def check_trigger_store_fail_closed(rpt, root):
    """TriggerStore.load() must fail closed on corrupt JSON (task 82).

    load() previously caught any decode failure and returned
    defaultRules(), so a corrupt stored value resurrected the default
    SMS keyword rule and the any-call rule even if the user had deleted
    every rule of that source (fail open). Fix: a missing key still
    returns defaults (first run, unchanged), but a decode failure logs
    Log.w and returns emptyList() so firstMatch matches nothing for
    SMS/call/notification; CancellationException (FQCN) is rethrown
    before the generic catch. Segment-scoped structural needles only:
    the load() segment must contain defaultRules() exactly once (the
    missing-key return -- a second occurrence is the fail-open catch),
    with missing < decode < cancel-rethrow < generic < Log.w <
    emptyList ordering, plus the Log import/TAG, the workflow watch,
    and README needles. The guard reads only TriggerStore.kt / README
    / the workflow, never itself, so naming the literals is safe.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    rel = f"{pkg}/triggers/TriggerStore.kt"
    text = read_text(root, rel)
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    if text is None:
        rpt.fail(f"{rel} MISSING (trigger-store fail-closed guard)")
        return
    rpt.check("import android.util.Log" in text,
              f"{rel}: imports android.util.Log (corrupt-load warning)",
              f"{rel}: missing android.util.Log import -- corrupt trigger rules must be logged, not silently swallowed")
    rpt.check('private const val TAG = "TriggerStore"' in text,
              f"{rel}: defines private const TAG TriggerStore for the corrupt-load Log.w",
              f"{rel}: missing TriggerStore TAG const -- the fail-closed Log.w needs its tag")
    anchor = text.find("suspend fun load(context: Context): List<TriggerRule> {")
    seg = text[anchor:anchor + 1200] if anchor >= 0 else ""
    i_missing = seg.find("?: return defaultRules()")
    i_decode = seg.find("json.decodeFromString<List<TriggerRule>>(raw)", i_missing) if i_missing >= 0 else -1
    i_cancel = seg.find("catch (e: kotlinx.coroutines.CancellationException) {", i_decode) if i_decode >= 0 else -1
    i_rethrow = seg.find("throw e", i_cancel) if i_cancel >= 0 else -1
    i_generic = seg.find("catch (e: Exception) {", i_cancel) if i_cancel >= 0 else -1
    i_log = seg.find('Log.w(TAG, "corrupt trigger rules; failing closed with no rules", e)', i_generic) if i_generic >= 0 else -1
    i_empty = seg.find("emptyList()", i_log) if i_log >= 0 else -1
    rpt.check(anchor >= 0,
              f"{rel}: load(context) present (fail-closed guard anchor)",
              f"{rel}: load(context) missing -- fail-closed guard anchor not found")
    rpt.check(0 <= i_missing < i_decode < i_cancel < i_rethrow < i_generic < i_log < i_empty,
              f"{rel}: missing-key defaults < decode < CancellationException rethrow < generic < Log.w < emptyList ordering",
              f"{rel}: missing/!ordered missing-key/decode/cancel/generic/Log.w/emptyList -- corrupt rules must fail closed (emptyList + Log.w), never fall back to defaults")
    rpt.check(seg.count("defaultRules()") == 1,
              f"{rel}: load() segment calls defaultRules() exactly once (missing-key path only; corrupt catch fails closed)",
              f"{rel}: load() segment defaultRules() count != 1 -- a second call is the fail-open corrupt catch resurrecting deleted rules")
    rpt.check(rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (trigger-store fail-closed guard)",
              f".gitea/workflows/static-checks.yaml: missing {rel} watch -- the fail-closed guard would not run on changes there")
    for needle, label in [
        ("Fail closed on corrupt trigger rules (82)", "names the fail-closed bullet"),
        ("corrupt trigger rules; failing closed with no rules", "names the Log.w message"),
        ("emptyList()", "names the emptyList fail-closed result"),
        ("check_trigger_store_fail_closed", "names this guard"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: trigger-store fail-closed bullet {label}",
                  f"README.md: missing trigger-store fail-closed bullet {label} (task 82)")


def check_trigger_save_visible_feedback(rpt, root):
    """Trigger persistence failures must be visible in the UI (task 106).

    TriggerStore.save returns Boolean (task-105 anchor repointed from the old
    Unit signature), TriggersScreen shows an inline not-saved banner when the
    write fails, and TriggerEditScreen stays on screen with an inline error for
    BOTH Save and Delete when the write fails -- onNavigateBack() runs only in
    the success branch. Structural needles pin the exact conditional call
    forms and forbid the old unconditional navigate-after-save shapes; the
    workflow must watch both screen files; README needles pin the messages.
    The guard reads only the target files / workflow / README, never itself.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    trig_rel = f"{pkg}/triggers/TriggerStore.kt"
    list_rel = f"{pkg}/ui/screens/TriggersScreen.kt"
    edit_rel = f"{pkg}/ui/screens/TriggerEditScreen.kt"
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""

    trig = read_text(root, trig_rel) or ""
    rpt.check("suspend fun save(context: Context, rules: List<TriggerRule>): Boolean {" in trig,
              f"{trig_rel}: save() returns Boolean so callers can surface persistence failures",
              f"{trig_rel}: save() no longer returns Boolean -- screens cannot detect failed writes")
    rpt.check("            true\n" in trig and "            false\n" in trig,
              f"{trig_rel}: save() returns explicit true/false branch values",
              f"{trig_rel}: save() missing true/false branch returns")

    ts = read_text(root, list_rel)
    if ts is None:
        rpt.fail(f"{list_rel} MISSING (trigger save feedback guard)")
    else:
        rpt.check("var saveError by remember { mutableStateOf<String?>(null) }" in ts,
                  f"{list_rel}: saveError state holds persistence failure",
                  f"{list_rel}: missing saveError state -- write failures would be invisible")
        rpt.check("val saver = rememberAppScopedSaver()" in ts and
                  "saver.save({ TriggerStore.save(context, newRules) }) { ok ->" in ts and
                  "saveError = if (ok) null" in ts,
                  f"{list_rel}: persist() routes the write through AppScopedSaver and consults the Boolean result (task 108)",
                  f"{list_rel}: persist() no longer combines the app-lifetime saver with the save-result banner update")
        rpt.check("scope.launch { TriggerStore.save(context, newRules) }" not in ts,
                  f"{list_rel}: old fire-and-forget save shape is absent",
                  f"{list_rel}: old unchecked `scope.launch {{ TriggerStore.save(context, newRules) }}` restored -- failures would be silent")
        rpt.check("val saveMessage = saveError" in ts and "if (saveMessage != null) {" in ts,
                  f"{list_rel}: save banner renders when saveError is set",
                  f"{list_rel}: save banner render block missing")
        rpt.check("color = MaterialTheme.colorScheme.error," in ts,
                  f"{list_rel}: save banner uses the error color",
                  f"{list_rel}: save banner does not use MaterialTheme.colorScheme.error")

    te = read_text(root, edit_rel)
    if te is None:
        rpt.fail(f"{edit_rel} MISSING (trigger save feedback guard)")
    else:
        rpt.check("var saveError by remember { mutableStateOf<String?>(null) }" in te,
                  f"{edit_rel}: saveError state holds persistence failure",
                  f"{edit_rel}: missing saveError state -- write failures would be invisible")
        rpt.check("val saver = rememberAppScopedSaver()" in te and
                  te.count("if (ok) onNavigateBack()") == 2,
                  f"{edit_rel}: both Save and Delete write via AppScopedSaver and navigate back only on success (exactly 2, task 108)",
                  f"{edit_rel}: `if (ok) onNavigateBack()` count {te.count('if (ok) onNavigateBack()')} != 2 -- navigation must stay conditional on the saver result")
        i_save = te.find("TriggerStore.save(context, updated)\n                    }) { ok ->")
        i_nav = te.find("onNavigateBack()", i_save) if i_save >= 0 else -1
        i_err = te.find('saveError = "Could not save the trigger rule', i_save) if i_save >= 0 else -1
        rpt.check(0 <= i_save < i_nav < i_err,
                  f"{edit_rel}: Save navigates back only on success, otherwise sets saveError",
                  f"{edit_rel}: Save success/failure branches broken (save={i_save}, nav={i_nav}, err={i_err}) -- user input must not be silently discarded")
        i_del = te.find("saver.save({ TriggerStore.save(context, TriggerStore.load(context).filterNot { it.id == current.id }) }) { ok ->")
        i_dnav = te.find("onNavigateBack()", i_del) if i_del >= 0 else -1
        i_derr = te.find('saveError = "Could not delete the trigger rule', i_del) if i_del >= 0 else -1
        rpt.check(0 <= i_del < i_dnav < i_derr,
                  f"{edit_rel}: Delete navigates back only on success, otherwise sets saveError",
                  f"{edit_rel}: Delete success/failure branches broken (save={i_del}, nav={i_dnav}, err={i_derr})")
        rpt.check("saveError?.let { msg ->" in te,
                  f"{edit_rel}: save banner renders when saveError is set",
                  f"{edit_rel}: save banner render block missing")
        rpt.check("TriggerStore.save(context, updated)\n                        onNavigateBack()" not in te,
                  f"{edit_rel}: old unconditional navigate-after-save shape is absent",
                  f"{edit_rel}: old unconditional Save -> navigate shape restored (screen would close despite failed write)")
        rpt.check("it.id == current.id })\n                        onNavigateBack()" not in te,
                  f"{edit_rel}: old unconditional navigate-after-delete shape is absent",
                  f"{edit_rel}: old unconditional Delete -> navigate shape restored")

    for rel in (list_rel, edit_rel):
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (task 106 save feedback guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- the save feedback guard would not run on changes there")

    for needle, label in [
        ("(106) Trigger changes report persistence failures", "names the task-106 shipped clause"),
        ("returns `Boolean`", "states save() returns Boolean"),
        ("navigate back only on success", "states conditional navigation"),
        ("Trigger changes could not be saved", "quotes the list-screen banner message"),
        ("Could not save the trigger rule", "quotes the editor save-failure message"),
        ("Could not delete the trigger rule", "quotes the editor delete-failure message"),
        ("check_trigger_save_visible_feedback", "names this guard"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: trigger save feedback bullet {label}",
                  f"README.md: missing trigger save feedback bullet {label} (task 106)")


def check_settings_save_visible_feedback(rpt, root):
    """The 4 settings screens must consume the Boolean save results (task 107).

    Task 105 made DataStoreHelper saveInferenceConfig/saveRemoteAgents/
    saveTelemetryConfig/savePermissionOptIns return Boolean; task 106 wired
    that discipline into the trigger screens. This guard pins the same shape
    for the remaining four screens: a saveError state var, the write routed
    through AppScopedSaver (task 108, app-lifetime scope so navigation
    cannot cancel it) with `saveError = if (ok) null` in the callback, the
    old bare fire-and-forget `scope.launch { saveX(...) }` form forbidden,
    and an inline banner rendered from saveError in the error color. Structural
    code needles only -- no comment/KDoc strings. Workflow watches + README
    needles pinned. The guard reads only the target files / workflow / README.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    screens = [
        (f"{pkg}/ui/screens/InferenceSettingsScreen.kt",
         "saver.save({ saveInferenceConfig(context, snapshot) }) { ok ->",
         "scope.launch { saveInferenceConfig(context, config) }",
         "Inference settings could not be saved"),
        (f"{pkg}/ui/screens/RemoteAgentsSettingsScreen.kt",
         "saver.save({ saveRemoteAgents(context, list) }) { ok ->",
         "scope.launch { saveRemoteAgents(context, list) }",
         "Remote agent changes could not be saved"),
        (f"{pkg}/ui/screens/TelemetrySettingsScreen.kt",
         "saver.save({ saveTelemetryConfig(context, snapshot) }) { ok ->",
         "scope.launch { saveTelemetryConfig(context, telemetryConfig) }",
         "Telemetry settings could not be saved"),
        (f"{pkg}/ui/screens/PermissionsSettingsScreen.kt",
         "saver.save({ savePermissionOptIns(context, newOptIns) }) { ok ->",
         "scope.launch { savePermissionOptIns(context, newOptIns) }",
         "Opt-in changes could not be saved"),
    ]
    for rel, consume_needle, bare_forbidden, msg_needle in screens:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (settings save feedback guard)")
            continue
        rpt.check("var saveError by remember { mutableStateOf<String?>(null) }" in text,
                  f"{rel}: saveError state holds persistence failure",
                  f"{rel}: missing saveError state -- DataStore write failures would be invisible")
        rpt.check("val saver = rememberAppScopedSaver()" in text and consume_needle in text and
                  "saveError = if (ok) null" in text,
                  f"{rel}: save routes through AppScopedSaver and consults the Boolean result (clears banner on success, sets it on failure)",
                  f"{rel}: no longer routes the save through AppScopedSaver via {consume_needle!r} with `saveError = if (ok) null`")
        rpt.check(bare_forbidden not in text,
                  f"{rel}: old bare ignored `scope.launch {{ saveX(...) }}` form is absent",
                  f"{rel}: fire-and-forget save restored ({bare_forbidden!r}) -- failures would be silent again")
        rpt.check(f'{msg_needle} ' in text,
                  f"{rel}: failure banner message present ({msg_needle!r})",
                  f"{rel}: missing persistence-failure message {msg_needle!r}")
        rpt.check("saveError?.let { msg ->" in text,
                  f"{rel}: save banner renders when saveError is set",
                  f"{rel}: saveError banner render block missing")
        rpt.check("color = MaterialTheme.colorScheme.error)" in text,
                  f"{rel}: save banner uses the error color",
                  f"{rel}: save banner does not render in MaterialTheme.colorScheme.error")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (task 107 save feedback guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- the settings save feedback guard would not run on changes there")
    for needle, label in [
        ("Settings-screen saves report persistence failures (107)", "names the task-107 shipped clause"),
        ("InferenceSettingsScreen", "names the Inference screen"),
        ("RemoteAgentsSettingsScreen", "names the RemoteAgents screen"),
        ("TelemetrySettingsScreen", "names the Telemetry screen"),
        ("PermissionsSettingsScreen", "names the Permissions screen"),
        ("check_settings_save_visible_feedback", "names this guard"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: settings save feedback bullet {label}",
                  f"README.md: missing settings save feedback bullet {label} (task 107)")


def check_app_scoped_persistence(rpt, root):
    """Settings/trigger saves must run on an app-lifetime scope (task 108).

    rememberCoroutineScope launches are cancelled on navigate-away/rotate
    mid-save, silently dropping the DataStore/TriggerStore write. This pins
    ui/AppScopedPersistence.kt: the saver dispatches on AgentApp.appScope,
    rethrows CancellationException, reports non-CE block failures as false,
    and delivers the result on the injected main context only while the
    composition is alive (checked before AND after the hop), with
    rememberAppScopedSaver flipping alive=false in DisposableEffect.
    Structural needles only. Workflow watch + README bullet + JUnit needles.
    """
    rel = "app/src/main/java/com/sutliff/pocket/ui/AppScopedPersistence.kt"
    test_rel = "app/src/test/java/com/sutliff/pocket/ui/AppScopedSaverTest.kt"
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (app-scoped persistence guard)")
        return
    needles = [
        ("class AppScopedSaver internal constructor(", "saver class with injected scope/context/liveness"),
        ("AgentApp.appScope, Dispatchers.Main", "rememberAppScopedSaver wires appScope + Main"),
        ("onDispose { alive.value = false }", "disposal flips the alive flag"),
        ("workScope.launch {", "write launches on the injected work scope"),
        ("} catch (e: kotlinx.coroutines.CancellationException) {", "cancellation rethrown, never fake failure"),
        ("withContext(mainContext) {", "result delivered on the injected main context"),
    ]
    for needle, label in needles:
        rpt.check(needle in text,
                  f"{rel}: {label}",
                  f"{rel}: missing {needle!r} ({label})")
    rpt.check(text.count("if (isAlive())") >= 2,
              f"{rel}: liveness checked before and after the main hop",
              f"{rel}: isAlive() guard count {text.count('if (isAlive())')} < 2 -- a late result could navigate a disposed screen")
    rpt.check("DisposableEffect(Unit)" in text,
              f"{rel}: DisposableEffect drives disposal",
              f"{rel}: DisposableEffect(Unit) missing -- alive flag would never flip")
    rpt.check(rel in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches AppScopedPersistence.kt (task 108 guard)",
              ".gitea/workflows/static-checks.yaml: missing AppScopedPersistence.kt watch -- the app-scoped persistence guard would not run on changes there")
    test = read_text(root, test_rel) or ""
    for needle in ("class AppScopedSaverTest", "successIsDeliveredWhileAlive",
                   "deadCompositionNeverReceivesResult", "cancellationIsRethrownNotReportedAsFailure",
                   "thrownExceptionReportsFailureNotFakeSuccess"):
        rpt.check(needle in test,
                  f"{test_rel}: contains {needle}",
                  f"{test_rel}: missing {needle} -- AppScopedSaver would lose pure-JVM coverage")
    for needle, label in [
        ("Settings/trigger saves survive navigation (108)", "names the task-108 shipped clause"),
        ("AppScopedSaver", "names the saver"),
        ("AgentApp.appScope", "names the app-lifetime scope"),
        ("check_app_scoped_persistence", "names this guard"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: app-scoped persistence bullet {label}",
                  f"README.md: missing app-scoped persistence bullet needle {needle!r} ({label})")


    # --- Task 114: InvocationsScreen / PermissionsSettingsScreen Clear writes must
    #     dispatch on the app-lifetime saver, never rememberCoroutineScope (a navigate-
    #     away mid-clear cancelled the IO hop and silently reverted the clear). Refresh
    #     loads stay composition-scoped (exactly one scope.launch per screen: Refresh).
    inv_rel = "app/src/main/java/com/sutliff/pocket/ui/screens/InvocationsScreen.kt"
    perm_rel = "app/src/main/java/com/sutliff/pocket/ui/screens/PermissionsSettingsScreen.kt"
    inv = read_text(root, inv_rel)
    perm = read_text(root, perm_rel)
    if inv is None or perm is None:
        rpt.fail(f"missing {inv_rel} or {perm_rel} (clear-dispatch guard)")
    else:
        for rel, text, kind, state_var in (
            (inv_rel, inv, "InvocationStore.clear(context)", "records = emptyList()"),
            (perm_rel, perm, "TriggerLog.clear(context)", "triggerLog = emptyList()"),
        ):
            rpt.check("import com.sutliff.pocket.ui.rememberAppScopedSaver" in text,
                      f"{rel}: imports rememberAppScopedSaver (task 114)",
                      f"{rel}: missing rememberAppScopedSaver import -- Clear cannot dispatch app-scoped (task 114)")
            rpt.check("val saver = rememberAppScopedSaver()" in text,
                      f"{rel}: holds a rememberAppScopedSaver (task 114)",
                      f"{rel}: missing `val saver = rememberAppScopedSaver()` (task 114)")
            i_clear = text.find(kind)
            i_save = text.rfind("saver.save({", 0, i_clear) if i_clear >= 0 else -1
            i_state = text.find(state_var, i_clear) if i_clear >= 0 else -1
            rpt.check(0 <= i_save < i_clear < i_state and i_clear - i_save < 200,
                      f"{rel}: {kind} runs inside saver.save (app-lifetime dispatch)",
                      f"{rel}: {kind} not inside saver.save{{...}} -- Clear is not app-scoped (task 114)")
            rpt.check(f"if (ok) {state_var}" in text,
                      f"{rel}: UI list emptied only on alive-guarded saver result",
                      f"{rel}: missing `if (ok) {state_var}` -- clear result not delivered via saver callback (task 114)")
            rpt.check(text.count("scope.launch {") == 1,
                      f"{rel}: exactly one composition-scope launch remains (Refresh load only)",
                      f"{rel}: scope.launch count {text.count('scope.launch {')} != 1 -- a write (Clear) is back on rememberCoroutineScope (task 114)")
            rpt.check(rel in wf,
                      f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (task 114 guard)",
                      f".gitea/workflows/static-checks.yaml: missing {rel} watch (task 114)")
    for needle, label in [
        ("Clear survives navigation (114)", "names the task-114 shipped clause"),
        ("InvocationStore.clear", "names InvocationStore.clear"),
        ("TriggerLog.clear", "names TriggerLog.clear"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: clear-survives-navigation bullet {label}",
                  f"README.md: missing clear-survives-navigation bullet needle {needle!r} ({label})")

    # --- Task 115: ChatScreen drawer deleteSession writes (session-file delete
    #     + outbox.removeForSession) must dispatch on the app-lifetime saver,
    #     never rememberCoroutineScope: disposing ChatScreen mid-delete cancelled
    #     them and resurrected the session/queued rows. UI follow-ups (queued
    #     filter, refreshSessions, current replacement, telemetry) ride the
    #     alive-guarded saver result; refreshSessions keeps a composition
    #     scope.launch INSIDE the result (a load, correctly composition-scoped).
    chat_rel = "app/src/main/java/com/sutliff/pocket/ui/screens/ChatScreen.kt"
    chat = read_text(root, chat_rel)
    if chat is None:
        rpt.fail(f"{chat_rel} MISSING (deleteSession saver guard)")
    else:
        rpt.check("import com.sutliff.pocket.ui.rememberAppScopedSaver" in chat,
                  f"{chat_rel}: imports rememberAppScopedSaver (task 115)",
                  f"{chat_rel}: missing rememberAppScopedSaver import -- deleteSession cannot dispatch app-scoped (task 115)")
        rpt.check("val saver = rememberAppScopedSaver()" in chat,
                  f"{chat_rel}: holds a rememberAppScopedSaver (task 115)",
                  f"{chat_rel}: missing `val saver = rememberAppScopedSaver()` (task 115)")
        d = chat.find("fun deleteSession(session: ChatSession) {")
        dseg = chat[d:d + 1400] if d >= 0 else ""
        i_save = dseg.find("saver.save({")
        i_del = dseg.find("sessionManager.deleteSession(sessionId)")
        i_out = dseg.find("outbox.removeForSession(sessionId)")
        i_true = dseg.find("true\n        }) { ok ->", i_del) if i_del >= 0 else -1
        i_ok = dseg.find("if (ok) {", i_del) if i_del >= 0 else -1
        i_launch = dseg.find("scope.launch {", i_del) if i_del >= 0 else -1
        i_ref = dseg.find("refreshSessions()", i_launch) if i_launch >= 0 else -1
        i_filt = dseg.find("queuedMessages = queuedMessages.filterNot { it.sessionId == sessionId }", i_del)
        rpt.check(0 <= i_save < i_del < i_out < i_true < i_ok < i_launch < i_ref and i_ok < i_filt < i_launch,
                  f"{chat_rel}: deleteSession writes run inside saver.save; UI follow-ups ride the alive-guarded result",
                  f"{chat_rel}: deleteSession write/result ordering broken -- session delete is not app-scoped (task 115)")
        rpt.check(dseg.find("scope.launch {") > i_del >= 0,
                  f"{chat_rel}: no composition-scope launch before the saver writes in deleteSession (task 115)",
                  f"{chat_rel}: a scope.launch precedes the saver writes in deleteSession -- disposing mid-delete would cancel them (task 115)")
        rpt.check(chat_rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {chat_rel} (task 115 guard)",
                  f".gitea/workflows/static-checks.yaml: missing {chat_rel} watch (task 115)")
    for needle, label in [
        ("Session delete survives navigation (115)", "names the task-115 shipped clause"),
        ("deleteSession", "names deleteSession"),
        ("removeForSession", "names removeForSession"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: session-delete bullet {label}",
                  f"README.md: missing session-delete bullet needle {needle!r} ({label})")

    # --- Task 116: ChatScreen editMessage persist / newSession create+current /
    #     loadSession switch+current writes must dispatch on the app-lifetime
    #     saver, never rememberCoroutineScope: disposing ChatScreen mid-operation
    #     cancelled them (edit vanished after showing in the timeline, new
    #     session lost, drawer pick not kept as current). UI follow-ups ride
    #     the alive-guarded saver result; the suspend refreshes keep a
    #     composition scope.launch INSIDE the result (loads, 115 precedent).
    #     A completed null load is reported not-found while a thrown load
    #     failure (saver ok=false) reports load-failed -- told apart via the
    #     captured loaded session. exportSession deliberately stays
    #     composition-scoped (clipboard side-effect, no persisted state).
    if chat is not None:
        rpt.check(chat.count("saver.save({") >= 4,
                  f"{chat_rel}: saver.save dispatches >=4 ChatScreen writes (delete + edit/new/load, task 116)",
                  f"{chat_rel}: saver.save count {chat.count('saver.save({')} < 4 -- an edit/new/load write is not app-scoped (task 116)")
        e = chat.find("fun editMessage(original: ChatMessage, newText: String) {")
        eseg = chat[e:e + 3000] if e >= 0 else ""
        i_esave = eseg.find("saver.save({")
        i_eload = eseg.find("sessionManager.loadSession(currentSessionId)", i_esave) if i_esave >= 0 else -1
        i_esess = eseg.find("sessionManager.saveSession(updated)", i_eload) if i_eload >= 0 else -1
        i_eok = eseg.find("if (ok) {", i_esess) if i_esess >= 0 else -1
        i_etel = eseg.find('Telemetry.log(context, "message_edit")', i_eok) if i_eok >= 0 else -1
        i_erel = eseg.find("streamJob = scope.launch { performSend(newText, null) }", i_etel) if i_etel >= 0 else -1
        rpt.check(0 <= i_esave < i_eload < i_esess < i_eok < i_etel < i_erel,
                  f"{chat_rel}: editMessage persist runs inside saver.save; message_edit telemetry + relaunch ride the alive-guarded result",
                  f"{chat_rel}: editMessage persist/result ordering broken -- edit persist is not app-scoped (task 116)")
        rpt.check(i_esave > 0 and "scope.launch {" not in eseg[:i_esave],
                  f"{chat_rel}: no composition-scope launch before the editMessage saver write (task 116)",
                  f"{chat_rel}: a scope.launch precedes the editMessage saver write -- disposing mid-edit would cancel the persist (task 116)")
        n = chat.find("fun newSession() {")
        nseg = chat[n:n + 1600] if n >= 0 else ""
        i_nsave = nseg.find("saver.save({")
        i_ncreate = nseg.find("sessionManager.createSession()", i_nsave) if i_nsave >= 0 else -1
        i_ncap = nseg.find("createdSession = session", i_ncreate) if i_ncreate >= 0 else -1
        i_nset = nseg.find("setCurrentSessionId(context, session.id)", i_ncreate) if i_ncreate >= 0 else -1
        i_nok = nseg.find("if (ok && session != null) {", i_nset) if i_nset >= 0 else -1
        i_nlaunch = nseg.find("scope.launch {", i_nok) if i_nok >= 0 else -1
        i_nref = nseg.find("refreshQueued(session.id)", i_nlaunch) if i_nlaunch >= 0 else -1
        i_ntel = nseg.find('Telemetry.log(context, "session_new")', i_nok) if i_nok >= 0 else -1
        rpt.check(0 <= i_nsave < i_ncreate < i_ncap < i_nset < i_nok < i_nlaunch < i_nref and i_nok < i_ntel,
                  f"{chat_rel}: newSession create+capture+setCurrent run inside saver.save; reset/refresh/telemetry ride the alive-guarded result",
                  f"{chat_rel}: newSession write/result ordering broken -- new-session create is not app-scoped (task 116)")
        rpt.check(i_nsave > 0 and "scope.launch {" not in nseg[:i_nsave] and "var createdSession: ChatSession? = null" in nseg,
                  f"{chat_rel}: no composition-scope launch before the newSession saver write; created session captured in outer var (task 116)",
                  f"{chat_rel}: a scope.launch precedes the newSession saver write or the captured-session var is gone -- new session not app-scoped (task 116)")
        ld = chat.find("fun loadSession(sessionId: String) {")
        lseg = chat[ld:ld + 3000] if ld >= 0 else ""
        i_lsave = lseg.find("saver.save({")
        i_lload = lseg.find("sessionManager.loadSession(sessionId)", i_lsave) if i_lsave >= 0 else -1
        i_lcap = lseg.find("loadedSession = session", i_lload) if i_lload >= 0 else -1
        i_lset = lseg.find("setCurrentSessionId(context, session.id)", i_lload) if i_lload >= 0 else -1
        i_lok = lseg.find("if (!ok) {", i_lset) if i_lset >= 0 else -1
        i_lfail = lseg.find('errorMessage = "Session load failed"', i_lok) if i_lok >= 0 else -1
        i_lnf = lseg.find('errorMessage = "Session not found"', i_lfail) if i_lfail >= 0 else -1
        i_lapply = lseg.find("applySession(session)", i_lnf) if i_lnf >= 0 else -1
        i_lref = lseg.find("refreshQueued(session.id)", i_lapply) if i_lapply >= 0 else -1
        i_ltel = lseg.find('Telemetry.log(context, "session_switch")', i_lref) if i_lref >= 0 else -1
        i_lflush = lseg.find("flushQueue()", i_ltel) if i_ltel >= 0 else -1
        rpt.check(0 <= i_lsave < i_lload < i_lcap < i_lset < i_lok < i_lfail < i_lnf < i_lapply < i_lref < i_ltel < i_lflush,
                  f"{chat_rel}: loadSession load+capture+setCurrent run inside saver.save; thrown failure (load-failed) told apart from completed null (not-found); apply/refresh/telemetry/flush ride the result",
                  f"{chat_rel}: loadSession write/result ordering broken -- session switch is not app-scoped or not-found/failure conflated (task 116)")
        rpt.check(i_lsave > 0 and "scope.launch {" not in lseg[:i_lsave] and "var loadedSession: ChatSession? = null" in lseg,
                  f"{chat_rel}: no composition-scope launch before the loadSession saver write; loaded session captured in outer var (task 116)",
                  f"{chat_rel}: a scope.launch precedes the loadSession saver write or the captured-session var is gone -- session switch not app-scoped (task 116)")
    for needle, label in [
        ("Session edit/new/switch survives navigation (116)", "names the task-116 shipped clause"),
        ("editMessage", "names editMessage"),
        ("newSession", "names newSession"),
        ("loadSession", "names loadSession"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: session edit/new/switch bullet {label}",
                  f"README.md: missing session edit/new/switch bullet needle {needle!r} ({label})")


def check_bridge_session_admission(rpt, root):
    """AgentBridgeService.runAgentSession must be admission-bounded with terminal cleanup (task 81).

    runAgentSession currently has no callers in the tree (the binder is
    never bound; the service is foreground keep-alive), but as a public
    surface it previously started a session entry per call with no
    duplicate/concurrency bound, and on terminal paths the entry
    lingered forever: MessageComplete/Error set Completed/Failed via
    updateSessionStatus, removal only ran while status was still
    Running, and the generic-catch path never removed the entry at
    all -- the map (and foreground notification) grew without bound.
    Admission now goes through the pure-JVM BridgeSessionAdmission
    (blank -> duplicate -> capacity, recorded atomically under one
    lock, MAX_CONCURRENT_BRIDGE_SESSIONS = 4): rejected attempts
    record nothing, emit AgentEvent.Error, and never free another
    run's slot. Admitted runs remove the activeSessions entry and
    release the slot in the launched coroutine's finally
    (remove-then-release) on every path incl. the generic catch and
    the CancellationException rethrow. Structural needles only:
    policy branch lines + ordering + const VALUE newline-pinned,
    service segment ordering scope-check < tryAdmit < duplicate/
    capacity reject < startSession < launch < cancel-rethrow <
    generic < finally < completeSession < release (single release
    in the segment), the old Running-only removal conditional
    forbidden, test needles, workflow watches, README needles +
    the stale via-the-bridge trigger-dispatch claim forbidden.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    policy_rel = f"{pkg}/bridge/BridgeSessionAdmission.kt"
    policy = read_text(root, policy_rel)
    if policy is None:
        rpt.fail(f"{policy_rel} MISSING (bridge-session admission guard)")
    else:
        rpt.check("enum class BridgeSessionAdmissionDecision" in policy and "class BridgeSessionAdmission" in policy,
                  f"{policy_rel}: defines BridgeSessionAdmissionDecision + BridgeSessionAdmission",
                  f"{policy_rel}: missing admission decision enum / gate class")
        rpt.check("const val MAX_CONCURRENT_BRIDGE_SESSIONS = 4\n" in policy,
                  f"{policy_rel}: MAX_CONCURRENT_BRIDGE_SESSIONS pinned at 4 (value newline-pinned)",
                  f"{policy_rel}: MAX_CONCURRENT_BRIDGE_SESSIONS != 4 -- bridge concurrency cap changed without re-audit")
        i_blank = policy.find("sessionId.isBlank() -> BridgeSessionAdmissionDecision.BlankId")
        i_dup = policy.find("sessionId in admitted -> BridgeSessionAdmissionDecision.Duplicate")
        i_cap = policy.find("admitted.size >= limit -> BridgeSessionAdmissionDecision.AtCapacity")
        i_add = policy.find("admitted.add(sessionId)", i_cap) if i_cap >= 0 else -1
        rpt.check(0 <= i_blank < i_dup < i_cap < i_add,
                  f"{policy_rel}: tryAdmit checks blank < duplicate < capacity < record (atomic under lock)",
                  f"{policy_rel}: missing/!ordered blank/duplicate/capacity/record branches -- admission must reject before recording, duplicate before capacity")
        rpt.check("synchronized(lock)" in policy and "admitted.add(sessionId)" in policy,
                  f"{policy_rel}: admission recorded under synchronized(lock) (racing callers cannot both pass the cap)",
                  f"{policy_rel}: missing synchronized admission record -- check-and-add must be atomic")
        rpt.check("admitted.remove(sessionId)" in policy and "admitted.clear()" in policy,
                  f"{policy_rel}: release() removes, clear() frees all slots",
                  f"{policy_rel}: missing release/clear slot-free -- admitted runs would hold slots forever")
        rpt.check("maxConcurrent.coerceAtLeast(0)" in policy and "admitted.size >= limit" in policy,
                  f"{policy_rel}: capacity check coerces negative max to 0 and compares admitted.size >= limit",
                  f"{policy_rel}: missing coerced capacity comparison -- a zero/negative cap must reject everything, not admit past it")
        rpt.check("import android" not in policy and "androidx" not in policy,
                  f"{policy_rel}: pure JVM (no Android imports, plain-JVM testable)",
                  f"{policy_rel}: Android import found -- admission policy must stay pure JVM for unit tests")
        rpt.check(policy_rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {policy_rel} (bridge-session admission guard)",
                  f".gitea/workflows/static-checks.yaml: missing {policy_rel} watch -- bridge-session admission guard would not run on relevant pushes")
    rel = f"{pkg}/bridge/AgentBridgeService.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (bridge-session admission guard)")
    else:
        rpt.check("val sessionAdmission = BridgeSessionAdmission()" in text,
                  f"{rel}: service holds one BridgeSessionAdmission instance",
                  f"{rel}: missing sessionAdmission field -- admission state must live in one service-lifetime gate")
        rpt.check("sessionAdmission.clear()" in text,
                  f"{rel}: onDestroy clears the admission gate beside activeSessions.clear()",
                  f"{rel}: missing sessionAdmission.clear() -- teardown must free every admitted slot")
        rpt.check("if (activeSessions[sessionId]?.status == SessionStatus.Running)" not in text,
                  f"{rel}: Running-only terminal removal conditional gone (linger-forever bug)",
                  f"{rel}: still removes the terminal entry only while status is Running -- Completed/Failed entries linger forever")
        anchor = text.find("fun runAgentSession(sessionId: String, prompt: String, onEvent: (AgentEvent) -> Unit) {")
        seg = text[anchor:anchor + 4200] if anchor >= 0 else ""
        i_scope = seg.find("if (currentScope == null)")
        i_admit = seg.find("sessionAdmission.tryAdmit(sessionId)", i_scope) if i_scope >= 0 else -1
        i_dup = seg.find("BridgeSessionAdmissionDecision.Duplicate", i_admit) if i_admit >= 0 else -1
        i_cap = seg.find("BridgeSessionAdmissionDecision.AtCapacity", i_admit) if i_admit >= 0 else -1
        i_start = seg.find("startSession(sessionId, prompt.take(50))", i_admit) if i_admit >= 0 else -1
        i_launch = seg.find("currentScope.launch {", i_start) if i_start >= 0 else -1
        i_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {", i_launch) if i_launch >= 0 else -1
        i_rethrow = seg.find("throw e", i_cancel) if i_cancel >= 0 else -1
        i_generic = seg.find("} catch (e: Exception) {", i_cancel) if i_cancel >= 0 else -1
        i_finally = seg.find("} finally {", i_generic) if i_generic >= 0 else -1
        i_complete = seg.find("completeSession(sessionId)", i_finally) if i_finally >= 0 else -1
        i_release = seg.find("sessionAdmission.release(sessionId)", i_complete) if i_complete >= 0 else -1
        rpt.check(anchor >= 0,
                  f"{rel}: runAgentSession present (bridge-session admission guard anchor)",
                  f"{rel}: runAgentSession missing -- bridge-session admission guard anchor not found")
        rpt.check(0 <= i_scope < i_admit < i_dup < i_cap < i_start < i_launch < i_cancel < i_rethrow < i_generic < i_finally < i_complete < i_release,
                  f"{rel}: scope-check < tryAdmit < duplicate/capacity reject < startSession < launch < cancel-rethrow < generic < finally < completeSession < release (remove-then-release) ordering",
                  f"{rel}: missing/!ordered admission/reject/start/launch/finally-cleanup -- admission must gate entry creation and every terminal path must remove-then-release in finally")
        rpt.check(seg.count("sessionAdmission.release(sessionId)") == 1,
                  f"{rel}: exactly one admission release in runAgentSession (finally only; rejects never free another run's slot)",
                  f"{rel}: release count != 1 in runAgentSession -- a release outside finally (e.g. on a reject path) would free a live run's slot")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (bridge-session admission guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- bridge-session admission guard would not run on relevant pushes")
    test_rel = "app/src/test/java/com/sutliff/pocket/bridge/BridgeSessionAdmissionTest.kt"
    test = read_text(root, test_rel)
    if test is None:
        rpt.fail(f"{test_rel} MISSING (bridge-session admission guard)")
    else:
        for needle, label in [
            ("class BridgeSessionAdmissionTest", "test class"),
            ("fun firstAdmitSucceedsAndIsRecorded", "first-admit case"),
            ("fun duplicateIdRejectedWhileRunning", "duplicate-reject case"),
            ("fun distinctIdsAdmitUpToCapThenAtCapacityRejected", "at-capacity case"),
            ("fun duplicateAtCapacityStillReportsDuplicate", "duplicate-precedence case"),
            ("fun releaseFreesSlotForSameIdAndNewId", "release-frees-slot case"),
            ("fun blankIdsRejectedAndNotRecorded", "blank-id case"),
            ("fun zeroAndNegativeCapRejectEverything", "zero/negative-cap case"),
            ("fun defaultCapIsFour", "cap-pin case"),
        ]:
            rpt.check(needle in test,
                      f"{test_rel}: {label} present",
                      f"{test_rel}: missing {label} ({needle}) -- admission semantics need plain-JVM coverage")
        rpt.check("import android" not in test and "androidx" not in test,
                  f"{test_rel}: Android-free (fresh pure-JVM gate per test, no mocks)",
                  f"{test_rel}: Android import found -- admission tests must stay plain JVM")
    for needle, label in [
        ("BridgeSessionAdmission.kt", "names BridgeSessionAdmission.kt"),
        ("MAX_CONCURRENT_BRIDGE_SESSIONS", "names MAX_CONCURRENT_BRIDGE_SESSIONS"),
        ("no callers in the tree", "documents the zero-caller dead surface"),
        ("in the launched coroutine's `finally`", "names finally remove-then-release"),
        ("runAgentSession", "names runAgentSession"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: bridge-session admission bullet {label}",
                  f"README.md: missing bridge-session admission bullet {label} (task 81)")
    rpt.check("start agent sessions via `AgentBridgeService`" not in readme,
              "README.md: stale trigger-via-bridge dispatch claim gone",
              "README.md: still claims trigger receivers start sessions via AgentBridgeService -- they run HeadlessAgentRuntime directly (task 81)")


def check_debug_receiver_go_async_finally(rpt, root):
    """Debug receivers must finish their goAsync() PendingResult in finally (task 69).

    DebugExecReceiver/DebugToolReceiver (DUMP-gated ADB hooks) previously
    called pending.finish() AFTER unguarded post-catch diagnostic logging
    and file writes; a throw there (e.g. from the catch block's own Log.e)
    skipped finish(), leaving the broadcast pending result dangling. Both
    bodies now nest the work in an outer try whose finally calls
    pending.finish() on every path (task-64 pattern). DebugExecReceiver is
    coroutine-based, so it also rethrows CancellationException (FQCN)
    before its generic catch. Structural needles only: goAsync < generic
    catch < diagnostic Log.i < finally-finish block, the exact finally
    block containing the single pending.finish() call, and workflow
    watches for both receiver files.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    finally_finish = "} finally {\n                pending.finish()\n            }"
    for rel, label, diag in [
        (f"{pkg}/bridge/DebugExecReceiver.kt", "DebugExecReceiver", 'Log.i("PocketDebugExec"'),
        (f"{pkg}/bridge/DebugToolReceiver.kt", "DebugToolReceiver", 'Log.i("PocketDebugTool"'),
    ]:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (debug-receiver goAsync finally guard)")
            continue
        i_goasync = text.find("val pending = goAsync()")
        i_generic = text.find("} catch (e: Exception) {", i_goasync) if i_goasync >= 0 else -1
        i_diag = text.find(diag, i_generic) if i_generic >= 0 else -1
        i_finally = text.find("} finally {", i_diag) if i_diag >= 0 else -1
        i_finish = text.find("pending.finish()", i_finally) if i_finally >= 0 else -1
        rpt.check(0 <= i_goasync < i_generic < i_diag < i_finally < i_finish,
                  f"{rel}: goAsync() < generic catch < diagnostic log < finally < pending.finish() (finish on every path)",
                  f"{rel}: missing/!ordered goAsync()/catch/diagnostic/finally/finish -- a throw in post-result logging or writes can skip pending.finish()")
        rpt.check(finally_finish in text,
                  f"{rel}: pending.finish() is inside the finally block (exact finally-finish structural block)",
                  f"{rel}: pending.finish() is not the finally-block call -- finish moved outside finally can be skipped on error paths")
        rpt.check(text.count("pending.finish()") == 1,
                  f"{rel}: pending.finish() called exactly once (in finally)",
                  f"{rel}: pending.finish() must appear exactly once, inside finally")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (debug-receiver goAsync finally guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- debug-receiver goAsync finally guard would not run on relevant pushes")
    rel = f"{pkg}/bridge/DebugExecReceiver.kt"
    text = read_text(root, rel)
    if text is not None:
        i_cancel = text.find("} catch (e: kotlinx.coroutines.CancellationException) {")
        i_rethrow = text.find("throw e", i_cancel) if i_cancel >= 0 else -1
        i_generic = text.find("} catch (e: Exception) {", i_cancel) if i_cancel >= 0 else -1
        rpt.check(0 <= i_cancel < i_rethrow < i_generic,
                  f"{rel}: CancellationException (FQCN) rethrown before generic catch (finally still finishes)",
                  f"{rel}: coroutine cancellation swallowed by generic catch -- rethrow FQCN CancellationException before catch (e: Exception)")
    for needle, label in [
        ("`bridge/DebugToolReceiver.kt`", "names DebugToolReceiver in the goAsync bullet"),
        ("can never skip finishing the pending broadcast result", "states the finally-finish guarantee"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: debug-receiver goAsync finally bullet {label}",
                  f"README.md: missing debug-receiver goAsync finally bullet {label} (task 69)")


def check_proot_ensure_ready_mutex(rpt, root):
    """Task 92: ProotManager.ensureReady() must be serialised across instances.

    ProotManager is instantiated fresh per caller (chat, headless trigger,
    debug receiver). A per-instance guard would not prevent concurrent
    first-launch extraction/provision races (delete+extract+download+marker
    writes), so ensureReady() must hold a companion-object Mutex.
    """
    rel = "app/src/main/java/com/sutliff/pocket/runtime/ProotManager.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (proot ensureReady mutex guard)")
        return
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""

    rpt.check("import kotlinx.coroutines.sync.Mutex" in text,
              f"{rel}: imports kotlinx.coroutines.sync.Mutex (ensureReady mutex guard)",
              f"{rel}: missing Mutex import -- ensureReady() cannot be serialised across instances")
    rpt.check("import kotlinx.coroutines.sync.withLock" in text,
              f"{rel}: imports kotlinx.coroutines.sync.withLock (ensureReady mutex guard)",
              f"{rel}: missing withLock import -- ensureReady() cannot be serialised across instances")

    comp_start = text.find("companion object {")
    comp_end = text.find("}", comp_start) if comp_start >= 0 else -1
    comp = text[comp_start:comp_end] if (comp_start >= 0 and comp_end > comp_start) else ""
    rpt.check(comp_start >= 0 and "private val ensureReadyMutex = Mutex()" in comp,
              f"{rel}: companion object owns ensureReadyMutex = Mutex() (shared across fresh ProotManager instances)",
              f"{rel}: ensureReadyMutex missing from companion object -- per-instance/fresh callers would still race first-launch setup")

    rpt.check("suspend fun ensureReady(): Boolean = ensureReadyMutex.withLock { ensureReadyImpl() }" in text,
              f"{rel}: ensureReady() acquires ensureReadyMutex.withLock and delegates to ensureReadyImpl()",
              f"{rel}: ensureReady() not guarded by ensureReadyMutex.withLock -- concurrent callers can race extraction/provision")
    rpt.check("private suspend fun ensureReadyImpl(): Boolean = withContext(Dispatchers.IO) {" in text,
              f"{rel}: ensureReadyImpl() retains suspend withContext(IO) body under the mutex",
              f"{rel}: ensureReadyImpl() withContext(IO) body missing -- mutex guard may have dropped the real setup implementation")

    i_ensure = text.find("suspend fun ensureReady(): Boolean = ensureReadyMutex.withLock { ensureReadyImpl() }")
    i_impl = text.find("private suspend fun ensureReadyImpl(): Boolean = withContext(Dispatchers.IO) {")
    rpt.check(0 <= i_ensure < i_impl,
              f"{rel}: ensureReady() mutex entry appears before ensureReadyImpl() body",
              f"{rel}: ensureReady()/ensureReadyImpl() ordering broken -- mutex may not guard the setup body")

    rpt.check(rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (proot ensureReady mutex guard)",
              f".gitea/workflows/static-checks.yaml: missing {rel} watch -- proot ensureReady mutex guard would not run on relevant pushes")

    for needle, label in [
        ("ensureReadyMutex", "names ensureReadyMutex"),
        ("companion-object `Mutex`", "documents companion-object Mutex"),
        ("concurrent first-launch callers cannot race delete/extract/download/marker writes", "documents the first-launch race being prevented"),
        ("headless trigger", "names headless trigger caller class"),
        ("debug receiver", "names debug receiver caller class"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: proot ensureReady mutex note {label}",
                  f"README.md: missing proot ensureReady mutex note {label} (task 92)")


def check_proot_marker_atomic_writes(rpt, root):
    """ProotManager marker/config writes must be atomic (no torn markers).

    ProotManager writes /etc/resolv.conf and the bundled/proot/provision
    markers directly with File.writeText(); a crash mid-write can tear a
    marker so ensureReady() false-reports ready or skips provisioning.
    Route these writes through AtomicFileWrite.writeTextAtomic (same
    temp+rename helper as the JSON stores). (Task 96.)
    """
    rel = "app/src/main/java/com/sutliff/pocket/runtime/ProotManager.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (proot marker atomic-write guard)")
        return
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""

    rpt.check("import com.sutliff.pocket.tools.AtomicFileWrite" in text,
              f"{rel}: imports AtomicFileWrite (proot marker atomic-write guard)",
              f"{rel}: missing AtomicFileWrite import -- resolv.conf/marker writes can tear on crash")
    rpt.check(".writeText(" not in text,
              f"{rel}: no direct File.writeText() left (all marker/resolv writes atomic)",
              f"{rel}: still contains direct .writeText() -- a torn marker can false-report ready or skip provisioning")
    for needle, label in [
        ('AtomicFileWrite.writeTextAtomic(File(etc, "resolv.conf"), lines)', "resolv.conf write is atomic"),
        ('AtomicFileWrite.writeTextAtomic(bundledMarker, BUNDLE_VERSION)', "bundled marker write is atomic"),
        ('AtomicFileWrite.writeTextAtomic(prootMarker, "1")', "proot marker write is atomic"),
        ('AtomicFileWrite.writeTextAtomic(provisionMarker, "bundled-${BUNDLE_VERSION}")', "bundled provision marker write is atomic"),
        ('AtomicFileWrite.writeTextAtomic(provisionMarker, "1")', "provision marker write is atomic"),
    ]:
        rpt.check(needle in text,
                  f"{rel}: {label}",
                  f"{rel}: missing atomic write ({needle!r}) -- marker/resolv write may be torn on crash")
    rpt.check(text.count("AtomicFileWrite.writeTextAtomic(") >= 7,
              f"{rel}: >=7 AtomicFileWrite.writeTextAtomic call sites (resolv + 2 bundled + 2 proot + 2 provision markers)",
              f"{rel}: fewer than 7 AtomicFileWrite.writeTextAtomic calls -- a marker/resolv write regressed to direct writeText")

    rpt.check(rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (proot marker atomic-write guard)",
              f".gitea/workflows/static-checks.yaml: missing {rel} watch -- proot marker atomic-write guard would not run on relevant pushes")

    for needle, label in [
        ("ProotManager marker/resolv.conf writes", "names ProotManager marker/resolv.conf atomic writes"),
        ("torn marker cannot false-report ready or skip provisioning", "documents torn-marker risk"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: proot marker atomic-write note {label}",
                  f"README.md: missing proot marker atomic-write note {label} (task 96)")


def check_service_scope_lifecycle(rpt, root):
    """Every Service owning a CoroutineScope(SupervisorJob) must cancel it on destroy.

    A Service that creates a CoroutineScope(SupervisorJob + IO) but never
    cancels it in onDestroy() leaks the scope and in-flight coroutines when the
    service is unbound/destroyed (task 97). Guard generically: any
    app/src/main/java Kotlin class extending a *Service* that declares a
    CoroutineScope(SupervisorJob...) field must override onDestroy() and cancel
    that scope, and must call super.onDestroy(). Workflow watches and README are
    pinned so the guard runs on relevant pushes.
    """
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    svc_dir = root / "app/src/main/java"
    offenders = []
    checked = 0
    if svc_dir.is_dir():
        for p in sorted(svc_dir.rglob("*.kt")):
            try:
                t = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            # Service class (extends *Service, incl. NotificationListenerService)
            # that owns a SupervisorJob-backed CoroutineScope field.
            if not re.search(r"class\s+\w+\s*:\s*[\w.]*Service\b", t):
                continue
            if "CoroutineScope(SupervisorJob" not in t:
                continue
            checked += 1
            rel = str(p.relative_to(root))
            rpt.check("override fun onDestroy()" in t,
                      f"{rel}: Service with CoroutineScope(SupervisorJob) overrides onDestroy()",
                      f"{rel}: Service declares a CoroutineScope(SupervisorJob) field but does not override onDestroy() -- scope/coroutines leak on service teardown (task 97)")
            # cancel the scope (scope.cancel() or scope?.cancel())
            has_cancel = bool(re.search(r"\bscope\??\.cancel\(\)", t))
            rpt.check(has_cancel,
                      f"{rel}: onDestroy cancels the CoroutineScope (scope.cancel())",
                      f"{rel}: Service overrides/owns a CoroutineScope but never calls scope.cancel() -- in-flight coroutines leak on destroy (task 97)")
            rpt.check("super.onDestroy()" in t,
                      f"{rel}: onDestroy() calls super.onDestroy()",
                      f"{rel}: onDestroy() missing super.onDestroy() call (task 97)")
            # cancel must appear inside onDestroy (not just anywhere) -- structural ordering
            od_idx = t.find("override fun onDestroy()")
            cancel_idx = t.find(".cancel()", od_idx) if od_idx != -1 else -1
            super_idx = t.find("super.onDestroy()", od_idx) if od_idx != -1 else -1
            rpt.check(od_idx != -1 and cancel_idx > od_idx and super_idx > od_idx,
                      f"{rel}: scope.cancel() and super.onDestroy() are inside onDestroy()",
                      f"{rel}: scope.cancel()/super.onDestroy() must appear inside onDestroy() body (task 97)")
            # Workflow watch so the guard runs when this service changes.
            rpt.check(rel in wf,
                      f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (service scope lifecycle guard)",
                      f".gitea/workflows/static-checks.yaml: missing {rel} watch -- service scope lifecycle guard would not run on relevant pushes (task 97)")
    rpt.check(checked >= 2,
              f"service scope lifecycle guard: found >=2 Service(s) with CoroutineScope(SupervisorJob) ({checked} found)",
              f"service scope lifecycle guard: expected >=2 Services with CoroutineScope(SupervisorJob) (AgentBridgeService, NotificationTriggerService) but found {checked} -- guard may be scanning wrong tree")

    for needle, label in [
        ("Service scope cancelled on destroy (97)", "names service-scope-on-destroy rule (97)"),
        ("triggers/NotificationTriggerService.kt", "names NotificationTriggerService"),
        ("scope.cancel()", "names scope.cancel()"),
        ("bridge/AgentBridgeService.kt", "names AgentBridgeService as precedent"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: service scope lifecycle note {label}",
                  f"README.md: missing service scope lifecycle note {label} (task 97)")


def check_cancellation_contract_call_sites(rpt, root):
    """UI/service call sites must not swallow CancellationException as a fake failure.

    Tasks 51/52/57 fixed runtime + SSE stream layers. Task 58: ChatScreen.performSend
    must rethrow kotlinx.coroutines.CancellationException before the generic catch so
    user Stop (streamJob.cancel) does not show a spurious "Job was cancelled" error
    banner or log fake ChatScreen_send telemetry. Task 59: AgentBridgeService.runAgentSession
    rethrows on service-scope cancellation (onDestroy scope.cancel) so teardown is not
    recorded as a session failure / telemetry error. Task 61/132: ChatScreen init
    LaunchedEffect (config + session resume incl. emergency-session fallback)
    rethrows before generic catches (config, nested whatsNew, init) so leaving
    composition mid-init does not log fake ChatScreen_config/whatsNew/init telemetry
    or spuriously create an emergency session on a cancelled effect. Task 112: ChatScreen.editMessage
    rethrows before its generic ignore catch around the now-suspend (task 110)
    loadSession/saveSession persist so leaving composition mid-edit does not
    fall through to fake message_edit telemetry / a spurious relaunch. Task 87: unnamed best-effort
    cleanup catches inside suspend ProotManager.ensureReady() must also rethrow
    CancellationException (suspend context) — '_' catches are NOT safe there.
    """
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""

    # --- Task 58: ChatScreen.performSend ---
    rel = "app/src/main/java/com/sutliff/pocket/ui/screens/ChatScreen.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (cancellation-contract call-site guard)")
    else:
        anchor = text.find("val performSend: suspend (String, QueuedMessage?) -> Boolean = handler@{")
        seg = text[anchor:anchor + 6500] if anchor >= 0 else ""
        i_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {")
        i_rethrow = seg.find("throw e", i_cancel) if i_cancel >= 0 else -1
        i_generic = seg.find("} catch (e: Exception) {")
        i_errmsg = seg.find('errorMessage = e.message ?: "Unknown error"', i_generic) if i_generic >= 0 else -1
        i_telemetry = seg.find('Telemetry.logError(context, "ChatScreen_send", e)', i_generic) if i_generic >= 0 else -1
        i_finally = seg.find("} finally {", i_generic) if i_generic >= 0 else -1
        rpt.check(anchor >= 0,
                  f"{rel}: performSend present (cancellation-contract guard anchor)",
                  f"{rel}: performSend missing -- cancellation-contract guard anchor not found")
        rpt.check(0 <= i_cancel < i_rethrow < i_generic < i_errmsg < i_telemetry < i_finally,
                  f"{rel}: performSend rethrows CancellationException before generic error banner/telemetry catch",
                  f"{rel}: performSend catches Exception without rethrowing CancellationException first -- user Stop logs fake ChatScreen_send error / shows spurious cancelled banner")
        rpt.check("kotlinx.coroutines.CancellationException" in seg,
                  f"{rel}: performSend uses FQCN kotlinx.coroutines.CancellationException (no swallow)",
                  f"{rel}: performSend missing FQCN CancellationException rethrow")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (cancellation-contract call-site guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- cancellation-contract call-site guard would not run on relevant pushes")

    # --- Task 61/132: ChatScreen init LaunchedEffect (config + session resume + whatsNew) ---
    rel = "app/src/main/java/com/sutliff/pocket/ui/screens/ChatScreen.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (cancellation-contract call-site guard)")
    else:
        anchor = text.find("LaunchedEffect(Unit) {")
        seg = text[anchor:anchor + 4000] if anchor >= 0 else ""
        cfg_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {")
        cfg_rethrow = seg.find("throw e", cfg_cancel) if cfg_cancel >= 0 else -1
        cfg_generic = seg.find("} catch (e: Exception) {", cfg_cancel) if cfg_cancel >= 0 else -1
        cfg_tel = seg.find('Telemetry.logError(context, "ChatScreen_config", e)')
        wn_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {", cfg_tel) if cfg_tel >= 0 else -1
        wn_rethrow = seg.find("throw e", wn_cancel) if wn_cancel >= 0 else -1
        wn_generic = seg.find("} catch (e: Exception) {", wn_cancel) if wn_cancel >= 0 else -1
        wn_tel = seg.find('Telemetry.logError(context, "ChatScreen_whatsNew", e)')
        init_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {", wn_tel) if wn_tel >= 0 else -1
        init_rethrow = seg.find("throw e", init_cancel) if init_cancel >= 0 else -1
        init_generic = seg.find("} catch (e: Exception) {", init_cancel) if init_cancel >= 0 else -1
        init_tel = seg.find('Telemetry.logError(context, "ChatScreen_init", e)')
        emerg = seg.find("val emergency = sessionManager.createSession()", init_tel) if init_tel >= 0 else -1
        rpt.check(anchor >= 0,
                  f"{rel}: init LaunchedEffect(Unit) present (cancellation-contract guard anchor)",
                  f"{rel}: init LaunchedEffect(Unit) missing -- cancellation-contract guard anchor not found")
        rpt.check(
            0 <= cfg_cancel < cfg_rethrow < cfg_generic < cfg_tel
            < wn_cancel < wn_rethrow < wn_generic < wn_tel
            < init_cancel < init_rethrow < init_generic < init_tel < emerg,
            f"{rel}: init effect rethrows CancellationException before generic config/whatsNew/init catches (telemetry + emergency fallback)",
            f"{rel}: init effect catches Exception without rethrowing CancellationException first -- leaving composition mid-init logs fake ChatScreen_config/whatsNew/init telemetry / creates spurious emergency session")
        rpt.check(seg.count("kotlinx.coroutines.CancellationException") >= 3,
                  f"{rel}: init effect uses FQCN kotlinx.coroutines.CancellationException at config/whatsNew/init catches (no swallow)",
                  f"{rel}: init effect missing FQCN CancellationException rethrow at config/whatsNew/init catches (task-61 trap: nested whatsNew catch must rethrow)")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (cancellation-contract init guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- cancellation-contract init guard would not run on relevant pushes")

    # --- Task 112: ChatScreen.editMessage persist (now suspend since task 110) ---
    rel = "app/src/main/java/com/sutliff/pocket/ui/screens/ChatScreen.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (cancellation-contract editMessage guard)")
    else:
        anchor = text.find("fun editMessage(original: ChatMessage, newText: String) {")
        seg = text[anchor:anchor + 2500] if anchor >= 0 else ""
        i_load = seg.find("sessionManager.loadSession(currentSessionId)")
        i_save = seg.find("sessionManager.saveSession(updated)")
        ce_block = "} catch (e: kotlinx.coroutines.CancellationException) {\n                throw e\n            } catch (e: Exception) { /* ignore */ }"
        i_cancel = seg.find(ce_block)
        i_rethrow = seg.find("throw e", i_cancel) if i_cancel >= 0 else -1
        i_generic = seg.find("} catch (e: Exception) { /* ignore */ }", i_cancel) if i_cancel >= 0 else -1
        i_tel = seg.find('Telemetry.log(context, "message_edit")', i_generic) if i_generic >= 0 else -1
        i_relaunch = seg.find("streamJob = scope.launch { performSend(newText, null) }", i_tel) if i_tel >= 0 else -1
        rpt.check(0 <= i_load < i_save < i_cancel < i_rethrow < i_generic < i_tel < i_relaunch,
                  f"{rel}: editMessage rethrows CancellationException (FQCN) before generic ignore catch around suspend loadSession/saveSession persist (message_edit telemetry/relaunch only after non-CE)",
                  f"{rel}: editMessage catches Exception without rethrowing CancellationException first -- leaving composition mid-edit swallows cancel and falls through to fake message_edit telemetry / spurious relaunch on dead scope")
        rpt.check(seg.count("kotlinx.coroutines.CancellationException") >= 1,
                  f"{rel}: editMessage uses FQCN kotlinx.coroutines.CancellationException (no swallow)",
                  f"{rel}: editMessage missing FQCN CancellationException rethrow")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (cancellation-contract editMessage guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- cancellation-contract editMessage guard would not run on relevant pushes")

    # --- Task 59: AgentBridgeService.runAgentSession ---
    rel = "app/src/main/java/com/sutliff/pocket/bridge/AgentBridgeService.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (cancellation-contract call-site guard)")
    else:
        anchor = text.find("fun runAgentSession(sessionId: String, prompt: String, onEvent: (AgentEvent) -> Unit) {")
        seg = text[anchor:anchor + 3000] if anchor >= 0 else ""
        i_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {")
        i_rethrow = seg.find("throw e", i_cancel) if i_cancel >= 0 else -1
        i_generic = seg.find("} catch (e: Exception) {")
        i_log = seg.find('Log.e(TAG, "Agent session failed", e)', i_generic) if i_generic >= 0 else -1
        i_telemetry = seg.find('Telemetry.logError(applicationContext, "AgentBridgeService", e)', i_generic) if i_generic >= 0 else -1
        i_failed = seg.find('updateSessionStatus(sessionId, SessionStatus.Failed)', i_generic) if i_generic >= 0 else -1
        rpt.check(anchor >= 0,
                  f"{rel}: runAgentSession present (cancellation-contract guard anchor)",
                  f"{rel}: runAgentSession missing -- cancellation-contract guard anchor not found")
        rpt.check(0 <= i_cancel < i_rethrow < i_generic < i_log < i_telemetry < i_failed,
                  f"{rel}: runAgentSession rethrows CancellationException before generic failure/telemetry catch",
                  f"{rel}: runAgentSession catches Exception without rethrowing CancellationException first -- onDestroy scope.cancel() recorded as session failure / telemetry error")
        rpt.check("kotlinx.coroutines.CancellationException" in seg,
                  f"{rel}: runAgentSession uses FQCN kotlinx.coroutines.CancellationException (no swallow)",
                  f"{rel}: runAgentSession missing FQCN CancellationException rethrow")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (cancellation-contract call-site guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- cancellation-contract call-site guard would not run on relevant pushes")

    # --- Task 76: ConfigImportSettingsScreen.runConfigImport ---
    rel = "app/src/main/java/com/sutliff/pocket/ui/screens/ConfigImportSettingsScreen.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (cancellation-contract call-site guard)")
    else:
        anchor = text.find("fun runConfigImport() {")
        seg = text[anchor:anchor + 3500] if anchor >= 0 else ""
        i_appscope = seg.find("AgentApp.appScope.launch {")
        i_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {", i_appscope) if i_appscope >= 0 else -1
        i_rethrow = seg.find("throw e", i_cancel) if i_cancel >= 0 else -1
        i_generic = seg.find("} catch (e: Exception) {", i_rethrow) if i_rethrow >= 0 else -1
        i_msg = seg.find('"Import failed: invalid config payload', i_generic) if i_generic >= 0 else -1
        i_insecure = seg.find("} catch (e: InsecureConfigUrlException) {", i_msg) if i_msg >= 0 else -1
        o_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {", i_insecure) if i_insecure >= 0 else -1
        o_rethrow = seg.find("throw e", o_cancel) if o_cancel >= 0 else -1
        o_generic = seg.find("} catch (e: Exception) {", o_rethrow) if o_rethrow >= 0 else -1
        i_finally = seg.find("} finally {", o_generic) if o_generic >= 0 else -1
        i_noncancel = seg.find("withContext(NonCancellable + Dispatchers.Main) {", i_finally) if i_finally >= 0 else -1
        i_clear = seg.find('importPassphrase = ""', i_noncancel) if i_noncancel >= 0 else -1
        rpt.check(anchor >= 0,
                  f"{rel}: runConfigImport present (cancellation-contract guard anchor)",
                  f"{rel}: runConfigImport missing -- cancellation-contract guard anchor not found")
        rpt.check(0 <= i_appscope < i_cancel < i_rethrow < i_generic < i_msg < i_insecure < o_cancel < o_rethrow < o_generic < i_finally < i_noncancel < i_clear,
                  f"{rel}: runConfigImport dispatches on AgentApp.appScope, rethrows CancellationException before inner decode/apply and outer fetch generic catches, and clears passphrase in a NonCancellable main-hop finally",
                  f"{rel}: runConfigImport must launch on AgentApp.appScope (task 113: composition-scope dispatch strands a silent partial apply on back-press), rethrow CancellationException before generic catches, and clear passphrase via NonCancellable+Main in finally")
        rpt.check(seg.count("kotlinx.coroutines.CancellationException") >= 2,
                  f"{rel}: runConfigImport uses FQCN kotlinx.coroutines.CancellationException at both catches (no swallow)",
                  f"{rel}: runConfigImport missing FQCN CancellationException rethrow at either inner/outer catch")
        rpt.check("rememberCoroutineScope" not in text,
                  f"{rel}: no composition-scope dispatch remains -- back-press cannot cancel the import (task 113)",
                  f"{rel}: rememberCoroutineScope present -- navigating away mid-import cancels fetch+apply and strands a silent partial apply")
        rpt.check("import com.sutliff.pocket.AgentApp" in text and "AgentApp.appScope.launch {" in text,
                  f"{rel}: import dispatch wired to AgentApp.appScope (task 113)",
                  f"{rel}: AgentApp.appScope import/launch missing -- import must dispatch on the app-lifetime scope")
        rpt.check("DisposableEffect(Unit)" in text and "onDispose { importAlive.value = false }" in text,
                  f"{rel}: DisposableEffect alive flag flips on disposal (task 113)",
                  f"{rel}: DisposableEffect/importAlive disposal flag missing -- post-disposal UI-state writes would be unguarded")
        rpt.check("if (importAlive.value) importNotice = notice" in seg and "if (importAlive.value) {" in seg,
                  f"{rel}: notice + finally state writes alive-guarded on the main hop (task 113)",
                  f"{rel}: alive-guarded main-hop state writes missing -- notice/passphrase/busy writes must drop after disposal while the apply completes")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (cancellation-contract call-site guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- cancellation-contract call-site guard would not run on relevant pushes")

    # --- Task 86: ProotManager ensureReady/setup paths (suspend) ---
    rel = "app/src/main/java/com/sutliff/pocket/runtime/ProotManager.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (cancellation-contract ProotManager guard)")
    else:
        # ensureReady is the suspend entry point (task 92: mutex-guarded, delegates to IO impl).
        rpt.check("suspend fun ensureReady(): Boolean = ensureReadyMutex.withLock { ensureReadyImpl() }" in text,
                  f"{rel}: ensureReady() is suspend + mutex-guarded (cancellation-contract guard anchor)",
                  f"{rel}: ensureReady() suspend mutex-guarded anchor missing -- cancellation guard scope unclear")
        rpt.check("private suspend fun ensureReadyImpl(): Boolean = withContext(Dispatchers.IO) {" in text,
                  f"{rel}: ensureReadyImpl() is suspend withContext(IO) (cancellation-contract guard anchor)",
                  f"{rel}: ensureReadyImpl() suspend withContext(IO) anchor missing -- cancellation guard scope unclear")
        # Every named `catch (<var>: Exception)` must either be preceded by a FQCN
        # CancellationException rethrow OR itself rethrow the same exception (`throw <var>`).
        # (Task 98 widened from `e`-only to any name so cleanup catches are also verified.)
        # Unnamed `_` catches are forbidden file-wide below (task 98).
        named = list(re.finditer(r'catch \((\w+): Exception\) \{', text))
        bad = []
        for m in named:
            var = m.group(1)
            # Look back for a preceding CE rethrow catch within ~160 chars.
            before = text[max(0, m.start() - 160):m.start()]
            preceded = f"catch ({var}: kotlinx.coroutines.CancellationException)" in before and f"throw {var}" in before
            # Or the catch body itself rethrows the same exception — CE propagates.
            after = text[m.end():m.end() + 600]
            body_to_next = after.split("\n        } catch")[0]
            rethrows_same = bool(re.search(rf'\bthrow {re.escape(var)}\b', body_to_next))
            # Also accept explicit CE rethrow inside body (inline cleanup pattern).
            rethrows_ce_inline = f"is kotlinx.coroutines.CancellationException) throw {var}" in body_to_next
            if not (preceded or rethrows_same or rethrows_ce_inline):
                line = text[:m.start()].count("\n") + 1
                bad.append(f"line {line} ({var})")
        rpt.check(len(bad) == 0,
                  f"{rel}: every named catch(var: Exception) rethrows CancellationException or rethrows var (no swallow) ({len(named)} catches checked)",
                  f"{rel}: named catch(var: Exception) swallows CancellationException without CE rethrow/rethrow-var at {', '.join(bad)}")
        rpt.check(text.count("catch (e: kotlinx.coroutines.CancellationException)") >= 10,
                  f"{rel}: CancellationException FQCN rethrow guards present across setup paths (>=10)",
                  f"{rel}: too few CancellationException FQCN rethrow guards in setup paths -- cancelled first-launch setup may report fake failure/fall through fallbacks")
        # Task 87: unnamed cleanup catches inside suspend ensureReady() must rethrow
        # CancellationException. '_' swallow is NOT safe in suspend code (structured
        # cancellation is lost). Scope to ensureReadyImpl segment only (task 92 moved body).
        er_anchor = text.find("private suspend fun ensureReadyImpl(): Boolean = withContext(Dispatchers.IO) {")
        er_end = text.find("private fun ensurePersistentDirs()", er_anchor) if er_anchor >= 0 else -1
        er_seg = text[er_anchor:er_end] if (er_anchor >= 0 and er_end > er_anchor) else ""
        unnamed_in_er = list(re.finditer(r'catch \(_: Exception\)', er_seg))
        rpt.check(er_anchor >= 0 and er_end > er_anchor,
                  f"{rel}: ensureReadyImpl() segment located for unnamed-catch cancellation guard",
                  f"{rel}: ensureReadyImpl() segment missing -- cannot verify unnamed cleanup catches rethrow CancellationException")
        rpt.check(len(unnamed_in_er) == 0,
                  f"{rel}: no unnamed catch(_: Exception) in ensureReadyImpl() suspend segment (cleanup catches rethrow CE)",
                  f"{rel}: unnamed catch(_: Exception) in ensureReadyImpl() suspend segment swallows CancellationException ({len(unnamed_in_er)} found) -- use named catch + FQCN CE rethrow")
        rpt.check(er_seg.count("if (e is kotlinx.coroutines.CancellationException) throw e") >= 4,
                  f"{rel}: ensureReadyImpl() cleanup catches rethrow FQCN CancellationException (>=4 best-effort guards)",
                  f"{rel}: ensureReadyImpl() cleanup catches missing FQCN CancellationException rethrow (need >=4)")
        # Task 98: no unnamed catch(_: Exception) anywhere in ProotManager.kt (file-wide).
        # All suspend-reachable/best-effort cleanup catches must name the exception and
        # rethrow kotlinx.coroutines.CancellationException; keep non-CE best-effort behavior.
        unnamed_all = list(re.finditer(r'catch \(_: Exception\)', text))
        rpt.check(len(unnamed_all) == 0,
                  f"{rel}: no unnamed catch(_: Exception) anywhere in ProotManager.kt (task 98 file-wide guard)",
                  f"{rel}: unnamed catch(_: Exception) found in ProotManager.kt ({len(unnamed_all)}) -- name the exception and rethrow kotlinx.coroutines.CancellationException for non-CE best-effort")
        # Key setup-path anchors (segment-scoped by function names).
        for needle, label in [
            ("suspend fun ensureReady(): Boolean = ensureReadyMutex.withLock { ensureReadyImpl() }", "ensureReady mutex-guarded suspend entry (92)"),
            ("private suspend fun ensureReadyImpl(): Boolean = withContext(Dispatchers.IO) {", "ensureReadyImpl suspend IO body (92)"),
            ('Log.e(TAG, "Failed to set up proot environment", e)', "ensureReady top-level failure log"),
            ('Log.w(TAG, "Bundled proot extract failed, falling back to download: ${e.message}")', "ensureProotPresent bundled-proot fallback"),
            ('Log.w(TAG, "proot install failed: ${e.message}")', "ensureProotPresent download failure"),
            ('Log.w(TAG, "proot seed copy failed ${seed.absolutePath}: ${e.message}; falling back to download")', "downloadProot seed fallback"),
            ('Log.w(TAG, "proot download failed $url: ${e.message}")', "downloadProot per-URL failure"),
            ('Log.e(TAG, "Provision failed", e)', "provisionPackages failure"),
            ('Log.w(TAG, "resolv.conf write failed: ${e.message}")', "writeResolvConf failure"),
        ]:
            rpt.check(needle in text,
                      f"{rel}: setup-path catch anchor present ({label})",
                      f"{rel}: setup-path catch anchor missing ({label})")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (cancellation-contract ProotManager guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- cancellation-contract ProotManager guard would not run on relevant pushes")

    # --- Task 90: AgentSessionManager session-store catches (suspend/coroutine-call paths) ---
    rel = "app/src/main/java/com/sutliff/pocket/agent/AgentSessionManager.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (cancellation-contract AgentSessionManager session-store guard)")
    else:
        anchor = text.find("fun loadSession(sessionId: String): ChatSession?")
        end = text.find("fun deleteSession(sessionId: String) {", anchor) if anchor >= 0 else -1
        seg = text[anchor:end] if (anchor >= 0 and end > anchor) else ""
        named = list(re.finditer(r'catch \(e: Exception\) \{', seg))
        bad = []
        for m in named:
            before = seg[max(0, m.start() - 160):m.start()]
            preceded = "catch (e: kotlinx.coroutines.CancellationException)" in before and "throw e" in before
            if not preceded:
                line = text[:anchor + m.start()].count("\n") + 1
                bad.append(f"line {line}")
        rpt.check(anchor >= 0 and end > anchor,
                  f"{rel}: session-store segment located (loadSession..deleteSession) for cancellation guard",
                  f"{rel}: session-store segment missing -- cannot verify CancellationException rethrows in save/load/list/archive/unarchive/pin/unpin")
        rpt.check(len(named) >= 7,
                  f"{rel}: session-store segment has >=7 named catch(e: Exception) sites ({len(named)} found)",
                  f"{rel}: session-store segment has too few named catch(e: Exception) sites ({len(named)}) -- expected load/save/list-decode/archive/unarchive/pin/unpin")
        rpt.check(len(bad) == 0,
                  f"{rel}: every session-store catch(e: Exception) rethrows CancellationException (FQCN) first; quarantine/best-effort kept for non-CE ({len(named)} catches checked)",
                  f"{rel}: session-store catch(e: Exception) swallows CancellationException without FQCN rethrow at {', '.join(bad)}")
        rpt.check(seg.count("catch (e: kotlinx.coroutines.CancellationException)") >= 7,
                  f"{rel}: session-store CancellationException FQCN rethrow guards present (>=7)",
                  f"{rel}: too few CancellationException FQCN rethrow guards in session-store segment -- coroutine cancellation may be swallowed")
        # quarantineCorrupt remains best-effort non-suspend helper (unnamed catch) — do not require CE rethrow there.
        qc_anchor = seg.find("private fun quarantineCorrupt(target: File) {")
        qc_next = seg.find("\n    private fun ", qc_anchor + 1) if qc_anchor >= 0 else -1
        qc_seg = seg[qc_anchor:(qc_next if qc_next > qc_anchor else qc_anchor + 1200)] if qc_anchor >= 0 else ""
        rpt.check(qc_anchor >= 0 and "catch (_: Exception)" in qc_seg,
                  f"{rel}: quarantineCorrupt remains best-effort non-suspend helper (unnamed catch) — not a CE-swallow site",
                  f"{rel}: quarantineCorrupt missing/changed -- best-effort quarantine helper should remain non-suspend with unnamed catch")
        for needle, label in [
            ("fun loadSession(sessionId: String): ChatSession?", "loadSession"),
            ("fun saveSession(session: ChatSession", "saveSession"),
            ("private suspend fun decodeListedSessions(): List<ChatSession>", "decodeListedSessions"),
            ("fun archiveSession(sessionId: String) {", "archiveSession"),
            ("fun unarchiveSession(sessionId: String) {", "unarchiveSession"),
            ("fun pinSession(sessionId: String) {", "pinSession"),
            ("fun unpinSession(sessionId: String) {", "unpinSession"),
        ]:
            rpt.check(needle in seg,
                      f"{rel}: session-store cancellation guard anchor present ({label})",
                      f"{rel}: session-store cancellation guard anchor missing ({label})")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (AgentSessionManager session-store cancellation guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- AgentSessionManager session-store cancellation guard would not run on relevant pushes")

    # --- Task 99: SeedConfig.seedConfigIfPresent (suspend, DataStore/asset read) ---
    rel = "app/src/main/java/com/sutliff/pocket/datastore/SeedConfig.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (cancellation-contract SeedConfig.seedConfigIfPresent guard)")
    else:
        anchor = text.find("suspend fun seedConfigIfPresent(context: Context) {")
        end = text.find("fun seedConfigBlocking(context: Context) {", anchor) if anchor >= 0 else -1
        seg = text[anchor:end] if (anchor >= 0 and end > anchor) else ""
        # Needle the exact rethrow line (indented) — not just the string "throw e"
        # which can appear in comments.
        ce_block = "} catch (e: kotlinx.coroutines.CancellationException) {\n        throw e\n    } catch (e: Exception) {"
        c1 = seg.find(ce_block)
        g1_note = seg.find("no seed asset (public build)", c1) if c1 >= 0 else -1
        c2 = seg.find(ce_block, g1_note) if g1_note >= 0 else -1
        g2_note = seg.find("malformed seed", c2) if c2 >= 0 else -1
        rpt.check(anchor >= 0 and end > anchor,
                  f"{rel}: seedConfigIfPresent() segment located (cancellation-contract guard)",
                  f"{rel}: seedConfigIfPresent() segment missing -- cannot verify CancellationException rethrows")
        rpt.check(0 <= c1 < g1_note < c2 < g2_note,
                  f"{rel}: seedConfigIfPresent rethrows CancellationException before both generic catches (asset-read + decode) so coroutine cancellation is not swallowed",
                  f"{rel}: seedConfigIfPresent catches Exception without rethrowing CancellationException first -- suspend seeding can swallow cancellation (task 99)")
        rpt.check(seg.count("kotlinx.coroutines.CancellationException") >= 2,
                  f"{rel}: seedConfigIfPresent uses FQCN kotlinx.coroutines.CancellationException at both catches (no swallow)",
                  f"{rel}: seedConfigIfPresent missing FQCN CancellationException rethrow at either catch")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (cancellation-contract SeedConfig guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- cancellation-contract SeedConfig guard would not run on relevant pushes")

    # --- Task 123: TriggerLog + InvocationStore CE rethrows (trigger/store coroutine paths) ---
    for rel, fns, min_ce in [
        ("app/src/main/java/com/sutliff/pocket/triggers/TriggerLog.kt",
         ["fun append(", "fun read(", "fun clear(", "private fun readUnlocked(", "private fun quarantineCorrupt("], 5),
        ("app/src/main/java/com/sutliff/pocket/triggers/InvocationStore.kt",
         ["fun start(", "fun finish(", "fun read(", "fun clear(", "private fun append(", "private fun readUnlocked(", "private fun quarantineCorrupt("], 6),
    ]:
        t = read_text(root, rel)
        if t is None:
            rpt.fail(f"{rel} MISSING (cancellation-contract TriggerLog/InvocationStore guard)")
            continue
        # Every generic catch (_: Exception or e: Exception) must be preceded by a FQCN CE rethrow.
        generic = list(re.finditer(r'catch \((?:_: Exception|e: Exception)\) \{', t))
        bad = []
        for m in generic:
            before = t[max(0, m.start() - 180):m.start()]
            preceded = "catch (e: kotlinx.coroutines.CancellationException)" in before and "throw e" in before
            if not preceded:
                line = t[:m.start()].count("\n") + 1
                bad.append(f"line {line}")
        ce_count = t.count("catch (e: kotlinx.coroutines.CancellationException)")
        rpt.check(len(generic) >= min_ce,
                  f"{rel}: trigger/store cancellation guard sees >= {min_ce} generic catch sites ({len(generic)} found)",
                  f"{rel}: too few generic catch sites ({len(generic)}, expected >= {min_ce}) -- CE-guard anchor drift or catches removed")
        rpt.check(len(bad) == 0,
                  f"{rel}: every generic catch rethrows kotlinx.coroutines.CancellationException first; best-effort kept for non-CE ({len(generic)} catches checked)",
                  f"{rel}: generic catch swallows CancellationException without FQCN rethrow at {', '.join(bad)}")
        rpt.check(ce_count >= min_ce,
                  f"{rel}: CancellationException FQCN rethrow guards present (>= {min_ce}, found {ce_count})",
                  f"{rel}: too few CancellationException FQCN rethrow guards ({ce_count}, expected >= {min_ce})")
        for needle in fns:
            rpt.check(needle in t,
                      f"{rel}: cancellation-contract guard anchor present ({needle})",
                      f"{rel}: cancellation-contract guard anchor missing ({needle})")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (TriggerLog/InvocationStore cancellation guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- TriggerLog/InvocationStore cancellation guard would not run on relevant pushes")

    # --- Task 124: SmsTriggerReceiver/NotificationTriggerService onComplete callbacks (suspend-called) CE rethrows ---
    for rel, min_ce, anchors in [
        ("app/src/main/java/com/sutliff/pocket/triggers/SmsTriggerReceiver.kt",
         4, ["onComplete = { result ->", "sendMultipartTextMessage", "sms_reply_sent", "startAgentSession("]),
        ("app/src/main/java/com/sutliff/pocket/triggers/NotificationTriggerService.kt",
         4, ["onComplete = { agentResult ->", "NotificationChannel", "onDestroy()", "sessionRunning.set(false)"]),
    ]:
        t = read_text(root, rel)
        if t is None:
            rpt.fail(f"{rel} MISSING (cancellation-contract trigger onComplete guard)")
            continue
        generic = list(re.finditer(r'catch \((?:\w+|_): Exception\) \{', t))
        bad = []
        for m in generic:
            before = t[max(0, m.start() - 220):m.start()]
            preceded = (("catch (e: kotlinx.coroutines.CancellationException)" in before and "throw e" in before) or
                        ("catch (ignored: kotlinx.coroutines.CancellationException)" in before and "throw ignored" in before))
            if not preceded:
                line = t[:m.start()].count("\n") + 1
                bad.append(f"line {line}")
        ce_count = t.count("catch (e: kotlinx.coroutines.CancellationException)") + t.count("catch (ignored: kotlinx.coroutines.CancellationException)")
        rpt.check(len(generic) >= min_ce,
                  f"{rel}: trigger onComplete/callback cancellation guard sees >= {min_ce} generic catch sites ({len(generic)} found)",
                  f"{rel}: too few generic catch sites ({len(generic)}, expected >= {min_ce}) -- CE-guard anchor drift or catches removed")
        rpt.check(len(bad) == 0,
                  f"{rel}: every generic catch (including onComplete callbacks) rethrows CancellationException (FQCN) first; best-effort/notification kept for non-CE ({len(generic)} catches checked)",
                  f"{rel}: generic catch swallows CancellationException without FQCN rethrow at {', '.join(bad)} (task 124)")
        rpt.check(ce_count >= min_ce,
                  f"{rel}: CancellationException FQCN rethrow guards present (>= {min_ce}, found {ce_count})",
                  f"{rel}: too few CancellationException FQCN rethrow guards ({ce_count}, expected >= {min_ce}) -- onComplete/callback cancellation may be swallowed")
        for needle in anchors:
            rpt.check(needle in t,
                      f"{rel}: trigger onComplete cancellation guard anchor present ({needle})",
                      f"{rel}: trigger onComplete cancellation guard anchor missing ({needle})")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (trigger onComplete cancellation guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- trigger onComplete cancellation guard would not run on relevant pushes")

    # --- Task 126: Telemetry.drain() post coroutine must not swallow CancellationException ---
    rel = "app/src/main/java/com/sutliff/pocket/telemetry/Telemetry.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (cancellation-contract Telemetry.drain guard)")
    else:
        anchor = text.find("private fun drain() {")
        seg = text[anchor:anchor + 2000] if anchor >= 0 else ""
        i_launch = seg.find("scope.launch {")
        i_cancel = seg.find("} catch (e: kotlinx.coroutines.CancellationException) {", i_launch) if i_launch >= 0 else -1
        # Indentation-pinned standalone rethrow line directly before the Throwable catch
        # (comment-trap hardening: a `// throw e` comment alone must not satisfy the needle).
        i_rethrow = seg.find("\n                throw e\n            } catch (e: Throwable) {", i_cancel) if i_cancel >= 0 else -1
        i_log = seg.find('"telemetry post failed: ${e.message}"', i_rethrow) if i_rethrow >= 0 else -1
        i_finally = seg.find("} finally {", i_log) if i_log >= 0 else -1
        i_release = seg.find("inFlight.set(false)", i_finally) if i_finally >= 0 else -1
        rpt.check(anchor >= 0,
                  f"{rel}: drain() present (cancellation-contract Telemetry.drain guard anchor)",
                  f"{rel}: private fun drain() missing -- cancellation-contract Telemetry.drain guard anchor not found")
        rpt.check(0 <= i_launch < i_cancel < i_rethrow < i_log < i_finally < i_release,
                  f"{rel}: drain() launch rethrows CancellationException (FQCN, standalone throw e) before the Throwable post-failure catch, with in-flight release in finally after it",
                  f"{rel}: drain() post coroutine catches Throwable without rethrowing CancellationException first -- scope cancellation would be swallowed as a fake telemetry post failure, or the in-flight guard released before the rethrow chain")
        rpt.check(seg.count("} catch (e: Throwable) {") == 1,
                  f"{rel}: drain() keeps exactly one Throwable catch (the post-failure catch)",
                  f"{rel}: drain() Throwable catch count is not 1 -- guard segment/shape drifted")
        rpt.check(text.count("kotlinx.coroutines.CancellationException") >= 2,
                  f"{rel}: file rethrows CancellationException at both refreshConfig and drain (>= 2 FQCN catches, found {text.count('kotlinx.coroutines.CancellationException')})",
                  f"{rel}: fewer than 2 FQCN CancellationException catches in Telemetry.kt -- refreshConfig/drain cancellation contract broken")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (cancellation-contract Telemetry.drain guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- cancellation-contract Telemetry.drain guard would not run on relevant pushes")

    # --- README contract bullet (names 51/52/57/58/59/61/76/86/87/88/90/98/99/112/113/123/124/126 layers) ---
    for needle, label in [
        ("CancellationException", "names CancellationException"),
        ("51", "names task 51 layer"),
        ("52", "names task 52 layer"),
        ("57", "names task 57 layer"),
        ("58", "names task 58 layer"),
        ("59", "names task 59 layer"),
        ("61", "names task 61 layer"),
        ("76", "names task 76 layer"),
        ("86", "names task 86 layer"),
        ("87", "names task 87 layer"),
        ("88", "names task 88 layer"),
        ("90", "names task 90 layer"),
        ("98", "names task 98 layer"),
        ("99", "names task 99 layer"),
        ("112", "names task 112 layer"),
        ("113", "names task 113 layer"),
        ("silent partial apply", "describes partial-apply prevention (113)"),
        ("alive flag", "names DisposableEffect alive flag gating post-disposal writes (113)"),
        ("editMessage", "names editMessage call site (112)"),
        ("mid-edit", "describes editMessage cancellation contract (112)"),
        ("seedConfigIfPresent", "names seedConfigIfPresent call site (99)"),
        ("ConfigImportSettingsScreen", "names ConfigImportSettingsScreen call site"),
        ("runConfigImport", "names runConfigImport call site"),
        ("ChatScreen", "names ChatScreen call site"),
        ("getTelemetryConfig()", "names getTelemetryConfig call site"),
        ("getPermissionOptIns()", "names getPermissionOptIns call site"),
        ("AgentBridgeService", "names AgentBridgeService call site"),
        ("ProotManager", "names ProotManager setup path"),
        ("ensureReady", "names ensureReady suspend setup path"),
        ("cancelled first-launch setup cancels instead of reporting fake failure", "describes ProotManager cancellation contract (86)"),
        ("NOT safe in suspend code", "notes unnamed cleanup catches are not safe in suspend code (87)"),
        ("87/98 file-wide", "names ProotManager unnamed-catch file-wide rule (98)"),
        ("loadSession", "names AgentSessionManager loadSession session-store call site (90)"),
        ("saveSession", "names AgentSessionManager saveSession session-store call site (90)"),
        ("decodeListedSessions", "names AgentSessionManager decodeListedSessions session-store call site (90)"),
        ("session-store catches", "describes AgentSessionManager session-store cancellation contract (90)"),
        ("123", "names task 123 layer"),
        ("trigger/log/history bookkeeping never swallows coroutine cancellation", "describes TriggerLog/InvocationStore cancellation contract (123)"),
        ("124", "names task 124 layer"),
        ("onComplete callbacks", "describes trigger onComplete cancellation contract (124)"),
        ("126", "names task 126 layer"),
        ("drain()", "names Telemetry drain() call site (126)"),
        ("never reported as a fake telemetry post failure", "describes Telemetry.drain cancellation contract (126)"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: cancellation-contract bullet {label}",
                  f"README.md: missing cancellation-contract bullet {label} (tasks 51/52/57/58/59/61/76/86/87/88/90/98/99/112/113/123/124/126)")


def check_no_runblocking_in_settings_screens(rpt, root):
    """Task 65: no runBlocking in composition under ui/screens/.

    The 4 settings screens previously read DataStore inside
    remember { runBlocking { ... } }, blocking the UI thread during
    composition and violating the ChatScreen async-init standard.
    They now load via LaunchedEffect(context) with sane default state
    while loading. Needle the import + runBlocking{ call form, NOT the
    bare word: ChatScreen's comment contains "runBlocking" textually.
    """
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""
    screens = [
        ("app/src/main/java/com/sutliff/pocket/ui/screens/InferenceSettingsScreen.kt",
         "LaunchedEffect(context) { config = readConfig(context) }",
         "mutableStateOf(InferenceConfig())"),
        ("app/src/main/java/com/sutliff/pocket/ui/screens/RemoteAgentsSettingsScreen.kt",
         "LaunchedEffect(context) { remoteAgents = getRemoteAgents(context) }",
         "mutableStateOf<List<RemoteAgent>>(emptyList())"),
        ("app/src/main/java/com/sutliff/pocket/ui/screens/TelemetrySettingsScreen.kt",
         "LaunchedEffect(context) { telemetryConfig = getTelemetryConfig(context) }",
         "mutableStateOf(TelemetryConfig())"),
        ("app/src/main/java/com/sutliff/pocket/ui/screens/PermissionsSettingsScreen.kt",
         "optIns = getPermissionOptIns(context)",
         "mutableStateOf(PermissionOptIns())"),
    ]
    for rel, needle, default_needle in screens:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (no-runBlocking settings guard)")
            continue
        rpt.check("import androidx.compose.runtime.LaunchedEffect" in text,
                  f"{rel}: imports LaunchedEffect for async DataStore load (no-runBlocking guard)",
                  f"{rel}: missing LaunchedEffect import -- async settings load unwired")
        rpt.check(needle in text,
                  f"{rel}: loads config via LaunchedEffect(context) (no-runBlocking guard)",
                  f"{rel}: missing {needle!r} -- settings screen no longer loads DataStore asynchronously")
        rpt.check(default_needle in text,
                  f"{rel}: keeps sane default state while loading (no-runBlocking guard)",
                  f"{rel}: missing default-state needle {default_needle!r} -- loading state would be blank/invalid")
        rpt.check("import kotlinx.coroutines.runBlocking" not in text and "runBlocking {" not in text,
                  f"{rel}: no runBlocking import/call in composition (no-runBlocking guard)",
                  f"{rel}: still blocks composition with runBlocking -- use LaunchedEffect like ChatScreen async init")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (no-runBlocking guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- no-runBlocking guard would not run on relevant pushes")
    # Directory-wide sweep: no screen under ui/screens/ may reintroduce it.
    # (ChatScreen's prose comment mentioning runBlocking is safe: neither
    # the import nor the runBlocking{ call form appears there.)
    screens_dir = root / "app/src/main/java/com/sutliff/pocket/ui/screens"
    offenders = []
    if screens_dir.is_dir():
        for p in sorted(screens_dir.glob("*.kt")):
            t = p.read_text(encoding="utf-8", errors="ignore")
            if "import kotlinx.coroutines.runBlocking" in t or "runBlocking {" in t:
                offenders.append(p.name)
    rpt.check(not offenders,
              "ui/screens/*.kt: no runBlocking import/call anywhere under ui/screens/ (no-runBlocking directory sweep)",
              f"ui/screens/*.kt: runBlocking import/call found in {offenders} -- blocking composition is forbidden under ui/screens/")
    for needle, label in [
        ("no runBlocking in composition", "names the no-runBlocking-in-composition standard"),
        ("LaunchedEffect(context)", "names LaunchedEffect(context) async load"),
        ("check_no_runblocking_in_settings_screens", "names this guard"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: no-runBlocking bullet {label}",
                  f"README.md: missing no-runBlocking bullet {label} (task 65)")


def check_runblocking_allowlist(rpt, root):
    """Task 91: whole-source runBlocking allowlist.

    runBlocking blocks the calling thread. It is only allowed in the
    three files that legitimately bridge suspend work from a non-suspend
    entry point (and that are NOT UI composition / callback-thread
    paths): SeedConfig.kt (onCreate seeding, before UI), HeadlessAgentRuntime.kt
    (lazy tool-registry init), and AndroidTools.kt (synchronous Tool.execute
    bridge). Any other .kt file under app/src/ using a runBlocking
    import/call form fails the build.

    Match import/call forms (``import kotlinx.coroutines.runBlocking``,
    ``runBlocking {``, ``runBlocking(``) -- NOT the bare word, so a prose
    comment like ChatScreen's "no runBlocking in composition" does not
    false-fire.

    Mutations that must fail:
    - add runBlocking to a non-allowlisted file -> non-allowlisted file has form
    - remove an allowlist entry from this guard -> the real file's form is then
      flagged as non-allowlisted
    """
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""

    allow = {
        "app/src/main/java/com/sutliff/pocket/datastore/SeedConfig.kt",
        "app/src/main/java/com/sutliff/pocket/runtime/HeadlessAgentRuntime.kt",
        "app/src/main/java/com/sutliff/pocket/tools/AndroidTools.kt",
    }
    # Match real import/call forms only (not the bare word in comments/prose).
    form_re = re.compile(
        r'import\s+kotlinx\.coroutines\.runBlocking\b'
        r'|(?<![A-Za-z_])runBlocking\s*\('
        r'|(?<![A-Za-z_])runBlocking\s*\{'
    )

    # Scan all Kotlin sources under app/src (main + test) for runBlocking forms.
    offenders = []
    found_allowlisted = set()
    app_src = root / "app/src"
    if app_src.is_dir():
        for p in sorted(app_src.rglob("*.kt")):
            rel = p.relative_to(root).as_posix()
            t = p.read_text(encoding="utf-8", errors="ignore")
            if not form_re.search(t):
                continue
            if rel in allow:
                found_allowlisted.add(rel)
            else:
                offenders.append(rel)
    else:
        rpt.fail("app/src MISSING (runBlocking allowlist guard)")

    rpt.check(not offenders,
              "app/src/**/*.kt: no runBlocking import/call outside allowlist (runBlocking allowlist guard)",
              f"app/src/**/*.kt: runBlocking import/call in non-allowlisted file(s): {offenders} -- only {sorted(allow)} may use runBlocking")

    # Every allowlisted file must actually contain a runBlocking form, so the
    # allowlist cannot silently grow stale and so "removed allowlist entry" is a
    # meaningful mutation (the real file would then be flagged above).
    for rel in sorted(allow):
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING (runBlocking allowlist guard)")
            continue
        rpt.check(form_re.search(text) is not None,
                  f"{rel}: allowlisted runBlocking form present (runBlocking allowlist guard)",
                  f"{rel}: allowlisted by runBlocking guard but contains no runBlocking import/call form -- stale allowlist entry or missing guard wiring")

    # Workflow watches the guard's anchor files (and this script) so regressions run in CI.
    for needle, label in [
        ("scripts/static-checks.py", "static-checks script"),
        ("app/src/main/java/com/sutliff/pocket/datastore/SeedConfig.kt", "SeedConfig.kt (allowlisted runBlocking)"),
        ("app/src/main/java/com/sutliff/pocket/runtime/HeadlessAgentRuntime.kt", "HeadlessAgentRuntime.kt (allowlisted runBlocking)"),
        ("app/src/main/java/com/sutliff/pocket/tools/AndroidTools.kt", "AndroidTools.kt (allowlisted runBlocking)"),
    ]:
        rpt.check(needle in wf,
                  f"static-checks.yaml: watches {label} (runBlocking allowlist guard)",
                  f"static-checks.yaml: missing {label!r} watch (runBlocking allowlist guard)")

    for needle, label in [
        ("runBlocking allowlist", "names the runBlocking allowlist guard"),
        ("SeedConfig.kt", "names SeedConfig.kt allowlist entry"),
        ("HeadlessAgentRuntime.kt", "names HeadlessAgentRuntime.kt allowlist entry"),
        ("AndroidTools.kt", "names AndroidTools.kt allowlist entry"),
        ("check_runblocking_allowlist", "names this guard"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: runBlocking allowlist bullet {label}",
                  f"README.md: missing runBlocking allowlist bullet {label} (task 91)")


def check_no_runblocking_notification_telemetry(rpt, root):
    """Task 66: no blocking DataStore reads on caller threads in the
    notification listener service or the telemetry logger.

    NotificationTriggerService previously did two runBlocking DataStore
    reads (opt-ins, then trigger rules) on the listener callback thread
    for EVERY system notification; it now launches handleNotification on
    its IO scope and serializes the opt-in/rule/dedupe/rate-limit/CAS
    decision under a Mutex. Telemetry.refreshConfig previously blocked
    every log() caller (incl. main-thread lifecycle logging) on a
    runBlocking config read; it now kicks an in-flight-guarded async
    refresh and log() uses the cached config. Needle the import + call
    forms, not the bare word (prose mentions are safe).
    """
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""

    rel = "app/src/main/java/com/sutliff/pocket/triggers/NotificationTriggerService.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (no-runBlocking notification/telemetry guard)")
    else:
        rpt.check("import kotlinx.coroutines.runBlocking" not in text
                  and "runBlocking {" not in text and "runBlocking{" not in text,
                  f"{rel}: no runBlocking import/call on the listener callback (no-runBlocking guard)",
                  f"{rel}: still blocks the notification callback with runBlocking -- async handleNotification required")
        rpt.check("import kotlinx.coroutines.sync.Mutex" in text,
                  f"{rel}: imports Mutex for the serialized decision (no-runBlocking guard)",
                  f"{rel}: missing Mutex import -- async decision would race dedupe/rate-limit/CAS")
        rpt.check("import kotlinx.coroutines.sync.withLock" in text,
                  f"{rel}: imports withLock for the serialized decision (no-runBlocking guard)",
                  f"{rel}: missing withLock import -- async decision would race dedupe/rate-limit/CAS")
        rpt.check("private val decisionMutex = Mutex()" in text,
                  f"{rel}: decisionMutex serializes opt-in/rule/dedupe decisions (no-runBlocking guard)",
                  f"{rel}: missing decisionMutex declaration -- async decision must be Mutex-serialized")
        rpt.check("decisionMutex.withLock {" in text,
                  f"{rel}: decision runs under decisionMutex.withLock (no-runBlocking guard)",
                  f"{rel}: missing decisionMutex.withLock -- async decision serialization unwired")
        rpt.check(text.count("scope.launch {") >= 2,
                  f"{rel}: callback + agent run both launched on scope (no-runBlocking guard)",
                  f"{rel}: expected >=2 scope.launch sites (async decision + agent run)")
        rpt.check(text.count("kotlinx.coroutines.CancellationException") >= 3,
                  f"{rel}: CancellationException rethrown before generic catches (no-runBlocking guard)",
                  f"{rel}: CancellationException rethrow missing -- cancellation would be swallowed as failure")
        chain = ["scope.launch {", "decisionMutex.withLock {",
                 "getPermissionOptIns(applicationContext)",
                 "TriggerStore.firstMatch(applicationContext, TriggerSource.NOTIFICATION, pkg, fullText)",
                 "sessionRunning.compareAndSet(false, true)",
                 "recent[dedupeKey] = now"]
        idxs = [text.find(s) for s in chain]
        rpt.check(all(i >= 0 for i in idxs) and idxs == sorted(idxs),
                  f"{rel}: launch < mutex < opt-in < rule < CAS < dedupe-record ordering (no-runBlocking guard)",
                  f"{rel}: decision ordering broken {list(zip(chain, idxs))} -- opt-in/rule/dedupe/rate-limit/CAS order must be preserved")
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (no-runBlocking guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- no-runBlocking guard would not run on relevant pushes")

    rel2 = "app/src/main/java/com/sutliff/pocket/telemetry/Telemetry.kt"
    text2 = read_text(root, rel2)
    if text2 is None:
        rpt.fail(f"{rel2} MISSING (no-runBlocking notification/telemetry guard)")
    else:
        rpt.check("import kotlinx.coroutines.runBlocking" not in text2
                  and "runBlocking {" not in text2 and "runBlocking{" not in text2,
                  f"{rel2}: no runBlocking import/call in telemetry config refresh (no-runBlocking guard)",
                  f"{rel2}: still blocks log() callers with runBlocking -- async cached-config refresh required")
        rpt.check("private val configRefreshInFlight = AtomicBoolean(false)" in text2,
                  f"{rel2}: configRefreshInFlight guards the async refresh (no-runBlocking guard)",
                  f"{rel2}: missing configRefreshInFlight -- refresh must be in-flight guarded")
        rpt.check("configRefreshInFlight.compareAndSet(false, true)" in text2,
                  f"{rel2}: refresh starts only via compareAndSet(false, true) (no-runBlocking guard)",
                  f"{rel2}: missing compareAndSet in-flight guard -- concurrent refreshes would pile up")
        rpt.check("configRefreshInFlight.set(false)" in text2,
                  f"{rel2}: in-flight flag reset after refresh completes (no-runBlocking guard)",
                  f"{rel2}: missing configRefreshInFlight.set(false) -- flag would stick and block all later refreshes")
        rpt.check("cachedConfig = getTelemetryConfig(appContext)" in text2,
                  f"{rel2}: async refresh loads config into the cache (no-runBlocking guard)",
                  f"{rel2}: missing cachedConfig = getTelemetryConfig(appContext) -- async refresh unwired")
        rpt.check("val cfg = cachedConfig" in text2,
                  f"{rel2}: log() sends with the cached config (no-runBlocking guard)",
                  f"{rel2}: log() no longer uses cachedConfig -- caller must not block on a fresh read")
        seg_start = text2.find("private fun refreshConfig(context: Context)")
        seg = text2[seg_start:seg_start + 1400] if seg_start >= 0 else ""
        chain2 = ["configRefreshInFlight.compareAndSet(false, true)", "scope.launch {",
                  "cachedConfig = getTelemetryConfig(appContext)",
                  "kotlinx.coroutines.CancellationException", "catch (e: Exception)",
                  "configRefreshInFlight.set(false)"]
        idxs2 = [seg.find(s) for s in chain2]
        rpt.check(bool(seg) and all(i >= 0 for i in idxs2) and idxs2 == sorted(idxs2),
                  f"{rel2}: refreshConfig CAS < launch < load < cancel-rethrow < generic < reset ordering (no-runBlocking guard)",
                  f"{rel2}: refreshConfig segment ordering broken {list(zip(chain2, idxs2))} -- async refresh structure changed")
        rpt.check(rel2 in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel2} (no-runBlocking guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel2} watch -- no-runBlocking guard would not run on relevant pushes")
    for needle, label in [
        ("Async notification-trigger + telemetry reads", "names the async-reads standard"),
        ("decisionMutex.withLock {", "names the mutex-serialized decision"),
        ("configRefreshInFlight.compareAndSet(false, true)", "names the in-flight-guarded telemetry refresh"),
        ("check_no_runblocking_notification_telemetry", "names this guard"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: async-reads bullet {label}",
                  f"README.md: missing async-reads bullet {label} (task 66)")


def check_fs_read_raf_use(rpt, root):
    """fs_read must close RandomAccessFile via .use{} (no fd leak on seek/read exception).

    AndroidTools.fs_read and ToolRegistry.FsReadTool opened RandomAccessFile
    manually and closed only on the happy path; a seek/read exception leaked the
    fd (task 95). ProcessLogPolicy.readTail already uses .use{} (correct
    precedent). Forbid the bare manual-open pattern in the two fs_read files and
    require the .use{} form. Structural needles only.
    """
    pkg = "app/src/main/java/com/sutliff/pocket"
    cases = [
        (f"{pkg}/tools/AndroidTools.kt", "AndroidTools.fs_read"),
        (f"{pkg}/tools/ToolRegistry.kt", "ToolRegistry.FsReadTool"),
    ]
    bad = 'val raf = java.io.RandomAccessFile('
    good = 'RandomAccessFile(file, "r").use { raf ->'
    for rel, label in cases:
        text = read_text(root, rel)
        if text is None:
            rpt.fail(f"{rel} MISSING ({label} RAF-use guard)")
            continue
        rpt.check(bad not in text,
                  f"{rel}: no bare RandomAccessFile manual open ({label} uses .use{{}})",
                  f"{rel}: bare `val raf = RandomAccessFile(...)` present -- fd leaks on seek/read exception; use .use{{}}")
        rpt.check(good in text,
                  f"{rel}: {label} closes RandomAccessFile via .use{{}}",
                  f"{rel}: missing RandomAccessFile(...).use{{ raf -> }} -- {label} must close fd on all paths")
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    for rel in [c[0] for c in cases]:
        rpt.check(rel in wf,
                  f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (RAF-use guard)",
                  f".gitea/workflows/static-checks.yaml: missing {rel} watch -- RAF-use guard would not run on relevant pushes")
    readme = read_text(root, "README.md") or ""
    rpt.check("closes its `RandomAccessFile` via `.use{}`" in readme,
              "README.md: documents fs_read RandomAccessFile .use{} (no fd leak)",
              "README.md: missing fs_read RandomAccessFile .use{} note (task 95)")


def check_no_double_bang(rpt, root):
    """Forbid Kotlin non-null assertion operator (!!) in app/src/main/java.

    `!!` masks real failures as NPEs (task 100: InferenceClient AgentApp.instance!!
    hid an HTTP error; WebTools html!!/activity!! were safe-cast cleanups that
    the compiler could not prove but should be expressed without !!).
    Structural scan: any '!!' token in any .kt source under app/src/main/java fails.
    """
    src = root / "app/src/main/java"
    if not src.is_dir():
        rpt.fail(f"{src} MISSING (double-bang guard)")
        return
    offenders = []
    for path in sorted(src.rglob("*.kt")):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception as exc:
            rpt.fail(f"{path.relative_to(root)}: unreadable in double-bang guard: {exc}")
            continue
        for i, line in enumerate(lines, 1):
            if "!!" in line:
                offenders.append(f"{path.relative_to(root)}:{i}: {line.strip()}")
    rpt.check(not offenders,
              "app/src/main/java: no Kotlin `!!` non-null assertions",
              "app/src/main/java: forbidden `!!` found (use safe call/let/explicit null handling):\n    "
              + "\n    ".join(offenders[:20]) + ("" if len(offenders) <= 20 else f"\n    ... (+{len(offenders)-20} more)"))
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    rpt.check("app/src/main/java/**" in wf,
              ".gitea/workflows/static-checks.yaml: push trigger watches app/src/main/java/** (double-bang guard)",
              ".gitea/workflows/static-checks.yaml: missing app/src/main/java/** watch -- double-bang guard would not run on Kotlin source pushes")


def check_boot_receiver_bridge_start_guard(rpt, root):
    """Task 125: BootReceiver start of AgentBridgeService must be guarded.

    AgentApp.onCreate and MainActivity.onResume both try/catch a rejected
    background bridge start (Android 12+ BackgroundServiceStartNotAllowedException
    class), log via Telemetry.logError, and set AgentApp.bridgeStartPending
    for a MainActivity foreground retry. BootReceiver.onReceive was the only
    unguarded start site: a rejected boot-time start threw out of onReceive
    and crashed the process at boot with no retry. Pin the guarded shape so
    any refactor back to a bare startService fails CI.
    """
    rel = "app/src/main/java/com/sutliff/pocket/triggers/BootReceiver.kt"
    text = read_text(root, rel)
    if text is None:
        rpt.fail(f"{rel} MISSING (boot receiver bridge start guard)")
        return
    wf = read_text(root, ".gitea/workflows/static-checks.yaml") or ""
    readme = read_text(root, "README.md") or ""

    rpt.check("import com.sutliff.pocket.AgentApp" in text,
              f"{rel}: imports AgentApp (boot bridge start guard)",
              f"{rel}: missing AgentApp import -- cannot set bridgeStartPending on a rejected boot start")
    rpt.check("AgentApp.bridgeStartPending" in text,
              f"{rel}: references AgentApp.bridgeStartPending (boot bridge start guard)",
              f"{rel}: no AgentApp.bridgeStartPending reference -- a rejected boot start would never be retried from foreground")

    seg_start = text.find("override fun onReceive")
    seg = text[seg_start:] if seg_start >= 0 else ""
    i_try = seg.find("try {")
    i_start = seg.find("startService(Intent(context, AgentBridgeService::class.java))")
    i_catch = seg.find("} catch (e: Exception) {")
    i_log = seg.find("Telemetry.logError(context,")
    i_pend = seg.find("AgentApp.bridgeStartPending = true")
    has_all = seg_start >= 0 and i_start >= 0 and text.count("startService(Intent(context, AgentBridgeService::class.java))") == 1
    rpt.check(has_all,
              f"{rel}: onReceive segment present with exactly one bridge startService (boot bridge start guard)",
              f"{rel}: onReceive bridge start missing or duplicated -- boot bridge start guard cannot verify the guarded shape")
    rpt.check(0 <= i_try < i_start,
              f"{rel}: try {{ appears before startService (boot bridge start guard)",
              f"{rel}: startService not inside a try block -- a rejected boot start throws out of onReceive and crashes the process at boot")
    rpt.check(0 <= i_start < i_catch,
              f"{rel}: catch (e: Exception) follows the guarded startService (boot bridge start guard)",
              f"{rel}: no catch (e: Exception) after the guarded startService -- a rejected boot start still crashes the process")
    rpt.check(0 <= i_catch < i_log,
              f"{rel}: catch block logs via Telemetry.logError(context, ...) (boot bridge start guard)",
              f"{rel}: catch block does not log via Telemetry.logError -- a rejected boot start leaves no evidence")
    rpt.check(0 <= i_log < i_pend,
              f"{rel}: bridgeStartPending = true set after the logError in the catch (boot bridge start guard)",
              f"{rel}: AgentApp.bridgeStartPending = true missing from the catch ordering -- a rejected boot start would never be retried from foreground")
    rpt.check(rel in wf,
              f".gitea/workflows/static-checks.yaml: push trigger watches {rel} (boot bridge start guard)",
              f".gitea/workflows/static-checks.yaml: missing {rel} watch -- boot bridge start guard would not run on relevant pushes")

    for needle, label in [
        ("BootReceiver guarded bridge start (125)", "names the task-125 bullet"),
        ("bridge_start_blocked", "names the bridge_start_blocked rejection"),
        ("AgentApp.bridgeStartPending = true", "documents the retry flag being set"),
        ("MainActivity.onResume", "names the foreground retry site"),
        ("threw out of `onReceive`", "documents the crash-out-of-onReceive failure mode"),
    ]:
        rpt.check(needle in readme,
                  f"README.md: boot receiver bridge start note {label}",
                  f"README.md: missing boot receiver bridge start note {label} (task 125)")



def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root", default=str(Path(__file__).resolve().parent.parent),
        help="repo root to check (default: parent of scripts/)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    rpt = Reporter()
    print(f"static-checks: root={root}")
    if yaml is None:
        rpt.warn("pyyaml not available -- using stdlib text checks "
                 "(same invariants; CI installs python3-yaml for full parsing)")
    print(f"static-checks: pyyaml={'available' if yaml is not None else 'absent (fallback mode)'}")

    if not rpt.check((root / "README.md").is_file(),
                     "repo root looks like the pocket checkout (README.md)",
                     f"{root} does not look like the pocket repo root"):
        print(f"\nstatic-checks: {rpt.passed} passed, {len(rpt.failed)} failed, "
              f"{len(rpt.warnings)} warning(s) -- RESULT: FAIL")
        return 1

    texts = check_workflows(rpt, root)
    for name in BUILD_WORKFLOWS:
        if name not in texts:
            rpt.fail(f".gitea/workflows/{name} MISSING")
            continue
        check_build_workflow_common(rpt, root, name, texts[name])
    if "build-apk.yaml" in texts:
        check_build_apk_specific(rpt, root, texts["build-apk.yaml"])
    if "build-pocket-reed.yaml" in texts:
        check_reed_specific(rpt, root, texts["build-pocket-reed.yaml"])
    check_static_workflow(rpt, root, texts)

    check_manifests(rpt, root)
    check_gradle_and_manifest_xml(rpt, root)
    check_exported_component_inventory(rpt, root)
    check_scripts(rpt, root)
    check_web_render_error_precedence(rpt, root)
    check_readme_next_steps(rpt, root)
    check_proot_tar_fallback(rpt, root)
    check_proot_ensure_ready_mutex(rpt, root)
    check_proot_marker_atomic_writes(rpt, root)
    check_sandbox_path_confinement(rpt, root)
    check_disk_path_confinement(rpt, root)
    check_readme_bridge_protocol(rpt, root)
    check_readme_inventory(rpt, root)
    check_tool_dispatch_crashproof(rpt, root)
    check_bounded_subprocess_io(rpt, root)
    check_bounded_web_body_read(rpt, root)
    check_bounded_web_render_live_cap(rpt, root)
    check_redirect_error_stream(rpt, root)
    check_build_critical_files(rpt, root)
    check_ci_build_disk_prune(rpt, root)
    check_ci_build_gradle_fallback(rpt, root)
    check_ci_build_workspace_fail_fast(rpt, root)
    check_ci_build_wrapper_retry(rpt, root)
    check_process_supervisor_log_cap(rpt, root)
    check_process_supervisor_name_confinement(rpt, root)
    check_process_supervisor_name_resolution(rpt, root)
    check_process_supervisor_reaper_race(rpt, root)
    check_jvm_unit_tests(rpt, root)
    check_changelog_bounded_and_wired(rpt, root)
    check_bounded_file_reads(rpt, root)
    check_no_readtext_calls(rpt, root)
    check_fs_read_raf_use(rpt, root)
    check_no_double_bang(rpt, root)
    check_atomic_store_writes(rpt, root)
    check_corrupt_quarantine_logging_retention(rpt, root)
    check_stale_temp_prune(rpt, root)
    check_outbox_write_cap(rpt, root)
    check_session_write_cap(rpt, root)
    check_session_list_bound(rpt, root)
    check_bounded_stream_content_accumulation(rpt, root)
    check_headless_stream_collect_guard(rpt, root)
    check_agent_session_stream_collect_guard(rpt, root)
    check_max_rounds_limit_fallthrough(rpt, root)
    check_agent_session_main_idle_finally(rpt, root)
    check_session_io_dispatch(rpt, root)
    check_outbox_trigger_store_io_dispatch(rpt, root)
    check_tool_execute_io_dispatch(rpt, root)
    check_streaming_sse_cancellation_rethrow(rpt, root)
    check_trigger_receiver_go_async(rpt, root)
    check_headless_run_gate(rpt, root)
    check_notification_decision_gate(rpt, root)
    check_bridge_session_admission(rpt, root)
    check_trigger_store_fail_closed(rpt, root)
    check_trigger_save_visible_feedback(rpt, root)
    check_settings_save_visible_feedback(rpt, root)
    check_app_scoped_persistence(rpt, root)
    check_datastore_inference_config_fail_soft(rpt, root)
    check_debug_receiver_go_async_finally(rpt, root)
    check_service_scope_lifecycle(rpt, root)
    check_cancellation_contract_call_sites(rpt, root)
    check_no_runblocking_in_settings_screens(rpt, root)
    check_runblocking_allowlist(rpt, root)
    check_no_runblocking_notification_telemetry(rpt, root)
    check_bounded_tool_call_fragments(rpt, root)
    check_bounded_fs_list(rpt, root)
    check_bounded_contacts(rpt, root)
    check_bounded_directory_size_walk(rpt, root)
    check_bounded_clipboard_sms(rpt, root)
    check_bounded_disk_serve_list(rpt, root)
    check_bounded_wifi_invocations(rpt, root)
    check_web_render_mode_caps(rpt, root)
    check_web_render_find_hoisted(rpt, root)
    check_bounded_web_search(rpt, root)
    check_web_fetch_explicit_truncation(rpt, root)
    check_trigger_log_invocation_quarantine(rpt, root)
    check_trigger_log_field_caps(rpt, root)
    check_bounded_network_bodies(rpt, root)
    check_network_execute_use_and_cancel(rpt, root)
    check_sse_call_cancellation(rpt, root)
    check_bounded_download_copy(rpt, root)
    check_okhttp_call_timeouts(rpt, root)
    check_sandbox_path_unit_tests(rpt, root)
    check_boot_receiver_bridge_start_guard(rpt, root)
    check_secrets_and_readme(rpt, root)

    print(f"\nstatic-checks: {rpt.passed} passed, {len(rpt.failed)} failed, "
          f"{len(rpt.warnings)} warning(s)")
    if rpt.failed:
        print("static-checks: RESULT: FAIL")
        for msg in rpt.failed:
            print(f"  FAIL  {msg}")
        return 1
    print("static-checks: RESULT: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
