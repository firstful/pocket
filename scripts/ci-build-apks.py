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
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_MANIFEST = os.path.join(ROOT, os.environ.get("APP_MANIFEST", "app-manifest.yaml"))

# Below this much free space on the Gradle-home filesystem the light
# prune (partial downloads / incomplete dists) is not enough: rebuildable
# caches and stale wrapper versions are pruned too (goal 11, task 29).
LOW_DISK_FREE_BYTES = 2 * 1024 * 1024 * 1024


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
    gradle_home = os.path.abspath(os.environ.get(
        "GRADLE_USER_HOME") or os.path.join(os.path.expanduser("~/.gradle")))
    print(f"=== gradle disk diagnostics: GRADLE_USER_HOME={gradle_home} ===", flush=True)
    _log_disk_usage("before prune", gradle_home)
    if not os.path.isdir(gradle_home):
        print("prune: gradle home does not exist yet -- nothing to prune", flush=True)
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

    # JVM unit tests first (app/src/test, pure logic only): a failing
    # test must stop the build before any release APK is assembled.
    print("=== unit tests (app:testDebugUnitTest) ===", flush=True)
    r = subprocess.run(["./gradlew", ":app:testDebugUnitTest", "--no-daemon"], cwd=ROOT)
    if r.returncode != 0:
        print(f"!! unit tests FAILED (exit {r.returncode})")
        return r.returncode

    print(f"=== build Pocket (app:{task}) ===", flush=True)
    cmd = ["./gradlew", f":app:{task}", "--no-daemon"]
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print(f"!! build FAILED (exit {r.returncode})")
        return r.returncode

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


if __name__ == "__main__":
    sys.exit(main())
