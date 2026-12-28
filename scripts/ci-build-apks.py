#!/usr/bin/env python3
"""Build Pocket and publish to the Sutliff Apps store.

Single-module app: gradle :app:assembleRelease, then publish.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from collections import deque
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_MANIFEST = os.path.join(ROOT, os.environ.get("APP_MANIFEST", "app-manifest.yaml"))

# Below this much free space on the Gradle-home filesystem the light
# prune (partial downloads / incomplete dists) is not enough: rebuildable
# caches and stale wrapper versions are pruned too (goal 11, task 29).
LOW_DISK_FREE_BYTES = 2 * 1024 * 1024 * 1024

# Gradle wrapper-download network failure markers (goal 51, task 77).
# The wrapper download has flaked twice on this runner (job 12157: Read
# timed out at the old 10s networkTimeout; job 12234: SSL read timeout at
# 120s, API rerun green) -- before any Kotlin compiles. A timeout marker
# alone proves a wrapper-download network failure. Download-context
# markers (the benign "Downloading https://..." line every download
# prints) require a network-failure marker too, so a real compile/test
# failure later in the same output is never blind-retried.
_WRAPPER_TIMEOUT_MARKERS = (
    "Read timed out",
    "Connect timed out",
    "SocketTimeoutException",
)
_WRAPPER_DOWNLOAD_CONTEXT_MARKERS = (
    "Downloading https://services.gradle.org/distributions/",
    "Could not download gradle-",
)
_WRAPPER_NETWORK_FAILURE_MARKERS = (
    "SSLException",
    "SSLHandshakeException",
    "PKIX path building failed",
    "Connection reset",
    "Unexpected end of file from server",
    "Failed to download",
)
# Bounded retained output tail used only for the retry predicate: live
# output is streamed through untouched, but we remember at most this
# many trailing chars so a chatty build cannot grow memory without bound.
GRADLE_OUTPUT_TAIL_CHARS = 200_000


def _is_wrapper_download_failure(output: str) -> bool:
    """True iff `output` shows a Gradle wrapper-download NETWORK failure.

    Timeout markers are conclusive on their own. Otherwise the output
    must show wrapper-download context AND a network-failure marker.
    Compile errors, unit-test failures and disk errors return False --
    retrying those would be blind: they fail identically on rerun.
    """
    if not output:
        return False
    if any(marker in output for marker in _WRAPPER_TIMEOUT_MARKERS):
        return True
    has_context = any(marker in output for marker in _WRAPPER_DOWNLOAD_CONTEXT_MARKERS)
    has_failure = any(marker in output for marker in _WRAPPER_NETWORK_FAILURE_MARKERS)
    return has_context and has_failure


def find_apk() -> str | None:
    base = os.path.join(ROOT, "app", "build", "outputs", "apk")
    cands = [
        p for p in glob.glob(os.path.join(base, "**", "*.apk"), recursive=True)
        if "release" in p and "unsigned" not in os.path.basename(p)
    ]
    return cands[0] if cands else None


def apk_version(apk: str) -> str:
    sdk = os.environ.get("ANDROID_HOME", "")
    aapt = None
    found = sorted(glob.glob(os.path.join(sdk, "build-tools", "*", "aapt2")))
    if found:
        aapt = found[-1]
    if not aapt or not os.path.exists(aapt):
        return "unknown"
    try:
        out = subprocess.run(
            [aapt, "dump", "badging", apk],
            capture_output=True, text=True, timeout=120, check=True,
        ).stdout
        m = re.search(r"versionName='([^']*)'", out)
        return m.group(1) if m else "unknown"
    except Exception as e:
        print(f"warn: version readback failed: {e}")
        return "unknown"


def apk_version_code(apk: str) -> int | None:
    sdk = os.environ.get("ANDROID_HOME", "")
    for cand in sorted(glob.glob(f"{sdk}/build-tools/*/aapt2"), reverse=True):
        if not os.path.exists(cand):
            continue
        try:
            out = subprocess.run([cand, "dump", "badging", apk],
                                 capture_output=True, text=True, timeout=120, check=True).stdout
        except Exception:
            continue
        m = re.search(r"versionCode='(\d+)'", out)
        if m:
            return int(m.group(1))
    return None


def _dir_size(path: str) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for name in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total


def _human(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB"):
        if abs(n) < 1024:
            return f"{n:.1f}{unit}"
        n = n / 1024
    return f"{n:.1f}TiB"


def _free_bytes(path: str) -> int | None:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


def _log_disk_usage(label: str, gradle_home: str) -> None:
    probe = gradle_home if os.path.isdir(gradle_home) else ROOT
    try:
        usage = shutil.disk_usage(probe)
        print(f"disk[{label}]: {probe} free={_human(usage.free)} "
              f"used={_human(usage.used)} total={_human(usage.total)}", flush=True)
    except OSError as e:
        print(f"disk[{label}]: disk_usage({probe}) failed: {e}", flush=True)
    try:
        df = subprocess.run(["df", "-h", probe], capture_output=True,
                            text=True, timeout=30)
        if df.returncode == 0 and df.stdout.strip():
            print(df.stdout.strip(), flush=True)
    except Exception as e:
        print(f"disk[{label}]: df -h best-effort failed: {e}", flush=True)
    if os.path.isdir(gradle_home):
        for name in sorted(os.listdir(gradle_home)):
            child = os.path.join(gradle_home, name)
            size = _dir_size(child) if os.path.isdir(child) else (
                os.path.getsize(child) if os.path.exists(child) else 0)
            print(f"disk[{label}]: {_human(size)} {child}", flush=True)


def _desired_wrapper_dir() -> str | None:
    props = os.path.join(ROOT, "gradle", "wrapper", "gradle-wrapper.properties")
    try:
        with open(props, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    m = re.search(r"gradle-([0-9][\w.]*)-bin", text)
    return f"gradle-{m.group(1)}-bin" if m else None


# Container-local fallback when the default Gradle home sits on a
# critically-full volume (goal 11 task 29: workspace PVC 100% full,
# wrapper unzip "No space left on device"; /tmp is often a separate
# mount). Selected only when it has meaningfully more free space.
FALLBACK_GRADLE_HOME = "/tmp/pocket-gradle-home"


def _pick_gradle_home() -> tuple[str, bool]:
    """Resolve GRADLE_USER_HOME, falling back to a container-local path
    when the default volume is critically low on free space.

    Returns (gradle_home, used_fallback). Sets os.environ["GRADLE_USER_HOME"]
    so the subsequent ./gradlew invocation uses the selected home.
    """
    default_home = os.path.abspath(os.environ.get(
        "GRADLE_USER_HOME") or os.path.expanduser("~/.gradle"))
    free_default = _free_bytes(default_home) if os.path.exists(default_home) else _free_bytes(os.path.dirname(default_home))
    fallback = os.path.abspath(FALLBACK_GRADLE_HOME)
    free_fallback = _free_bytes(os.path.dirname(fallback))
    print(f"gradle-home: default={default_home} free={_human(free_default) if free_default is not None else 'unknown'}", flush=True)
    print(f"gradle-home: fallback={fallback} free={_human(free_fallback) if free_fallback is not None else 'unknown'}", flush=True)
    use_fallback = False
    if free_default is not None and free_default < LOW_DISK_FREE_BYTES:
        if free_fallback is not None and free_fallback > free_default:
            use_fallback = True
    chosen = fallback if use_fallback else default_home
    if use_fallback:
        os.makedirs(chosen, exist_ok=True)
        os.environ["GRADLE_USER_HOME"] = chosen
        print(f"gradle-home: FALLBACK selected {chosen} "
              f"(default free {_human(free_default)} < {_human(LOW_DISK_FREE_BYTES)}; "
              f"fallback free {_human(free_fallback)})", flush=True)
    else:
        # Keep env consistent with the resolved default (explicit) so
        # ./gradlew and any child process see the same path we probed.
        os.environ.setdefault("GRADLE_USER_HOME", chosen)
        print(f"gradle-home: using default {chosen}", flush=True)
    return chosen, use_fallback


def _emit_infra_blocked_if_low(gradle_home: str, context: str) -> None:
    """Emit a loud, grep-able INFRA-BLOCKED banner when disk is still too
    low for a Gradle wrapper/build to plausibly succeed. This does NOT
    abort the build by itself -- the build will fail with its real error
    -- but makes the infra cause unmistakable in CI logs (goal 11 task 30).
    """
    free = _free_bytes(gradle_home)
    probe = gradle_home if os.path.exists(gradle_home) else os.path.dirname(gradle_home)
    free_probe = _free_bytes(probe)
    worst = free_probe if free_probe is not None else free
    if worst is not None and worst < LOW_DISK_FREE_BYTES:
        print("", flush=True)
        print("============================================================", flush=True)
        print("INFRA-BLOCKED: insufficient disk for Gradle build", flush=True)
        print(f"  context: {context}", flush=True)
        print(f"  gradle_home: {gradle_home}", flush=True)
        print(f"  free: {_human(worst)} < threshold {_human(LOW_DISK_FREE_BYTES)}", flush=True)
        print("  Runner workspace/PVC is likely full (host-side infra).", flush=True)
        print("  Free the runner PVC / act workspaces on the runner host, then rerun.", flush=True)
        print("  This is NOT a code/build-logic failure in Pocket.", flush=True)
        print("============================================================", flush=True)
        print("", flush=True)


def fail_fast_if_workspace_low_disk() -> None:
    """Exit early when the workspace volume (ROOT) is critically low.

    Build outputs land under ROOT (app/build/...). On a 100%-full runner
    PVC Gradle fails minutes into wrapper unzip/build with a generic
    "No space left on device" (goal 11). Detect it BEFORE the first
    gradlew invocation so the job fails in seconds with an unambiguous
    INFRA-BLOCKED cause (goal 13, task 32).
    """
    free = _free_bytes(ROOT)
    if free is not None and free < LOW_DISK_FREE_BYTES:
        print("", flush=True)
        print("============================================================", flush=True)
        print("INFRA-BLOCKED: insufficient disk for Gradle build", flush=True)
        print("  context: workspace ROOT critically low before Gradle", flush=True)
        print(f"  root: {ROOT}", flush=True)
        print(f"  free: {_human(free)} < threshold {_human(LOW_DISK_FREE_BYTES)}", flush=True)
        print("  Runner workspace/PVC is likely full (host-side infra).", flush=True)
        print("  Free the runner PVC / act workspaces on the runner host, then rerun.", flush=True)
        print("  This is NOT a code/build-logic failure in Pocket.", flush=True)
        print("============================================================", flush=True)
        print("", flush=True)
        sys.exit(2)


def prune_gradle_home() -> None:
    """Best-effort disk diagnostics + safe prune of the Gradle user home.

    The [android] runner's ~/.gradle accumulates wrapper dists/caches
    across jobs; three build attempts died unpacking the wrapper with
    "No space left on device" before Gradle even started (goal 11).
    Always: log df/sizes, drop partial downloads (*.part) and incomplete
    wrapper dists (no bin/gradle under the unpacked tree). Only when
    free space is low: also drop non-desired wrapper versions and the
    whole rebuildable caches/ tree. Paths are confined to the resolved
    GRADLE_USER_HOME (default ~/.gradle) via a commonpath check; never
    the workspace. Every removal is best-effort: a prune failure logs
    and continues -- it must never fail the build by itself.
    """
    gradle_home, used_fallback = _pick_gradle_home()
    print(f"=== gradle disk diagnostics: GRADLE_USER_HOME={gradle_home} (fallback={used_fallback}) ===", flush=True)
    _log_disk_usage("before prune", gradle_home)
    _emit_infra_blocked_if_low(gradle_home, "before prune")
    if not os.path.isdir(gradle_home):
        print("prune: gradle home does not exist yet -- nothing to prune", flush=True)
        _emit_infra_blocked_if_low(gradle_home, "gradle home missing (no prune possible)")
        return
    freed = 0

    def safe_remove(path: str, why: str) -> None:
        nonlocal freed
        ap = os.path.abspath(path)
        if os.path.commonpath([ap, gradle_home]) != gradle_home:
            print(f"prune: SKIP {ap} ({why}): outside GRADLE_USER_HOME", flush=True)
            return
        try:
            size = _dir_size(ap) if os.path.isdir(ap) else os.path.getsize(ap)
        except OSError:
            size = 0
        try:
            if os.path.isdir(ap) and not os.path.islink(ap):
                shutil.rmtree(ap)
            else:
                os.unlink(ap)
            freed += size
            print(f"prune: removed {_human(size)} {ap} ({why})", flush=True)
        except OSError as e:
            print(f"prune: WARN could not remove {ap} ({why}): {e}", flush=True)

    wrapper_dists = os.path.join(gradle_home, "wrapper", "dists")
    # Light prune (always): partial downloads anywhere under wrapper/.
    wrapper_root = os.path.join(gradle_home, "wrapper")
    if os.path.isdir(wrapper_root):
        for part in glob.glob(os.path.join(wrapper_root, "**", "*.part"), recursive=True):
            safe_remove(part, "partial wrapper download (*.part)")
    # Incomplete wrapper dists: a hash dir with no bin/gradle anywhere
    # under it never finished unpacking (e.g. died on a full disk).
    if os.path.isdir(wrapper_dists):
        for ver_dir in sorted(glob.glob(os.path.join(wrapper_dists, "*"))):
            if not os.path.isdir(ver_dir):
                continue
            for hash_dir in sorted(glob.glob(os.path.join(ver_dir, "*"))):
                if not os.path.isdir(hash_dir):
                    continue
                if not glob.glob(os.path.join(hash_dir, "*", "bin", "gradle")):
                    safe_remove(hash_dir, "incomplete wrapper dist (no bin/gradle)")
    # Stale daemon logs: rebuildable, can grow large on a reused home.
    daemon_root = os.path.join(gradle_home, "daemon")
    if os.path.isdir(daemon_root):
        for log in glob.glob(os.path.join(daemon_root, "**", "daemon-*.out.log"), recursive=True):
            safe_remove(log, "stale Gradle daemon log")
    print(f"prune(light): freed {_human(freed)} so far", flush=True)
    _log_disk_usage("after light prune", gradle_home)

    free = _free_bytes(gradle_home)
    if free is not None and free < LOW_DISK_FREE_BYTES:
        print(f"prune: free space {_human(free)} < {_human(LOW_DISK_FREE_BYTES)} "
              f"-- aggressive prune of rebuildable Gradle state", flush=True)
        desired = _desired_wrapper_dir()
        if os.path.isdir(wrapper_dists):
            for ver_dir in sorted(glob.glob(os.path.join(wrapper_dists, "*"))):
                if desired and os.path.basename(ver_dir) != desired:
                    safe_remove(ver_dir, f"stale wrapper version (want {desired})")
        caches = os.path.join(gradle_home, "caches")
        if os.path.isdir(caches):
            for child in sorted(glob.glob(os.path.join(caches, "*"))):
                safe_remove(child, "rebuildable Gradle cache (low-disk prune)")
        print(f"prune(aggressive): freed {_human(freed)} in total", flush=True)
    else:
        print(f"prune: free space {(_human(free) if free is not None else 'unknown')} "
              f"is sufficient -- keeping caches", flush=True)
    _log_disk_usage("after prune", gradle_home)
    _emit_infra_blocked_if_low(gradle_home, "after prune")
    # Also flag when the workspace volume itself is critically low: Gradle
    # writes build outputs under the workspace (app/build/...) so a full
    # PVC blocks the build even if GRADLE_USER_HOME was moved to /tmp.
    ws_free = _free_bytes(ROOT)
    if ws_free is not None and ws_free < LOW_DISK_FREE_BYTES:
        print("INFRA-BLOCKED: workspace volume low on disk "
              f"(free={_human(ws_free)} < {_human(LOW_DISK_FREE_BYTES)} root={ROOT}) "
              "-- build outputs may fail with No space left on device", flush=True)


def _run_gradlew(cmd: list[str]) -> int:
    """Run a gradlew command, streaming its output live to stdout.

    stderr is merged into stdout (single pipe, drained line by line, so
    no stderr-pipe deadlock and output ordering/liveness is preserved
    exactly as the old bare subprocess.run inherited the terminal).
    Only the bounded trailing tail is retained for the retry predicate.
    Retries ONCE, only when the first attempt failed AND the retained
    tail proves a wrapper-download network failure (see
    _is_wrapper_download_failure); real compile/test failures return
    their exit code immediately, unretried.
    """
    attempts = 0
    while True:
        attempts += 1
        parts: deque[str] = deque()
        stored = 0
        proc = subprocess.Popen(
            cmd, cwd=ROOT, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="", flush=True)
            parts.append(line)
            stored += len(line)
            while stored > GRADLE_OUTPUT_TAIL_CHARS and parts:
                overflow = stored - GRADLE_OUTPUT_TAIL_CHARS
                first = parts[0]
                if len(first) <= overflow:
                    parts.popleft()
                    stored -= len(first)
                else:
                    parts[0] = first[overflow:]
                    stored -= overflow
        returncode = proc.wait()
        if returncode == 0:
            return 0
        tail = "".join(parts)
        if attempts >= 2 or not _is_wrapper_download_failure(tail):
            return returncode
        print("", flush=True)
        print("=== gradlew wrapper download failure detected; retrying once ===", flush=True)
        print(f"=== wrapper-download retry: attempt {attempts + 1} of 2 for: {' '.join(cmd)} ===", flush=True)


def main() -> int:
    # Load app-manifest.yaml
    import yaml
    with open(APP_MANIFEST) as f:
        manifest = yaml.safe_load(f)
    app_cfg = manifest["apk"]
    pkg = app_cfg["package"]
    store_dir = app_cfg["storeDir"]
    task = app_cfg.get("task", "assembleRelease")

    # Disk diagnostics + safe Gradle-home prune BEFORE the first gradlew
    # invocation: the runner's ~/.gradle can fill across jobs and the
    # wrapper dies unpacking with "No space left on device" (task 29).
    prune_gradle_home()
    # Fail fast on a full workspace PVC before spending minutes in Gradle
    # only to hit "No space left on device" (goal 13, task 32).
    fail_fast_if_workspace_low_disk()

    # JVM unit tests first (app/src/test, pure logic only): a failing
    # test must stop the build before any release APK is assembled.
    print("=== unit tests (app:testDebugUnitTest) ===", flush=True)
    r = _run_gradlew(["./gradlew", ":app:testDebugUnitTest", "--no-daemon"])
    if r != 0:
        print(f"!! unit tests FAILED (exit {r})")
        return r

    print(f"=== build Pocket (app:{task}) ===", flush=True)
    cmd = ["./gradlew", f":app:{task}", "--no-daemon"]
    r = _run_gradlew(cmd)
    if r != 0:
        print(f"!! build FAILED (exit {r})")
        return r

    apk = find_apk()
    if not apk:
        print("!! gradle succeeded but no signed release APK found")
        return 1
    print(f"   built {apk}")

    # Publish
    version = apk_version(apk)
    version_code = apk_version_code(apk)
    meta = {
        "app": pkg,
        "name": app_cfg.get("name", "Pocket"),
        "version": version,
        "apk": f"{store_dir}/{os.path.basename(apk)}",
        "size": os.path.getsize(apk),
        "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "versionCode": version_code,
    }
    print(f"=== publish {pkg} v{version} -> {store_dir} ===", flush=True)
    env = dict(os.environ, PUBLISH_MANIFEST=json.dumps(meta))
    r = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "ci-publish-apk.py"), apk],
        env=env,
    )
    if r.returncode != 0:
        return r.returncode
    return 0


def _self_check() -> int:
    """Lightweight self-check (no Gradle): fail-fast exits on low workspace disk."""
    import io
    import contextlib

    orig = _free_bytes
    # Simulate critically-low workspace: fail_fast must exit(2) with banner.
    buf = io.StringIO()
    try:
        globals()["_free_bytes"] = lambda path: 0  # critically low
        got_exit = None
        with contextlib.redirect_stdout(buf):
            try:
                fail_fast_if_workspace_low_disk()
            except SystemExit as e:
                got_exit = e
        out = buf.getvalue()
        if got_exit is None:
            print("SELF-CHECK FAIL: fail_fast_if_workspace_low_disk() did not exit on low disk")
            return 1
        ok = (got_exit.code == 2
              and "INFRA-BLOCKED: insufficient disk for Gradle build" in out
              and "workspace ROOT critically low before Gradle" in out
              and "NOT a code/build-logic failure in Pocket" in out)
        if not ok:
            print(f"SELF-CHECK FAIL: exit={got_exit.code} banner missing/wrong\n{out}")
            return 1
        print("self-check: low-disk fail-fast -> exit 2 with INFRA-BLOCKED banner: OK")
    finally:
        globals()["_free_bytes"] = orig

    # Simulate ample workspace: must NOT exit.
    buf2 = io.StringIO()
    try:
        globals()["_free_bytes"] = lambda path: LOW_DISK_FREE_BYTES + 1
        with contextlib.redirect_stdout(buf2):
            fail_fast_if_workspace_low_disk()
        print("self-check: ample-disk no-exit: OK")
    finally:
        globals()["_free_bytes"] = orig

    # Wrapper-download retry predicate (goal 51, task 77): timeout and
    # download-context+network-failure outputs retry; real compile/test
    # failures, context-only output, disk errors and empty output do not.
    wrapper_cases = [
        ("java.net.SocketTimeoutException: Read timed out", True),
        ("Connect timed out", True),
        ("Downloading https://services.gradle.org/distributions/gradle-8.11.1-bin.zip\nSSLHandshakeException: PKIX path building failed", True),
        ("e: unresolved reference: compile error", False),
        ("AssertionError: expected <1> but was <2> (unit test failure)", False),
        ("Downloading https://services.gradle.org/distributions/gradle-8.11.1-bin.zip\nBUILD FAILED compile error", False),
        ("No space left on device", False),
        ("", False),
    ]
    for output, expected in wrapper_cases:
        got = _is_wrapper_download_failure(output)
        if got != expected:
            print(f"SELF-CHECK FAIL: _is_wrapper_download_failure({output!r}) = {got}, want {expected}")
            return 1
    print("self-check: wrapper-download-failure predicate cases (3 retry / 5 no-retry): OK")

    print("self-check: PASS")
    return 0


if __name__ == "__main__":
    if "--self-check" in sys.argv:
        sys.exit(_self_check())
    sys.exit(main())
