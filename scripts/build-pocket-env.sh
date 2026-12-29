#!/usr/bin/env bash
set -euo pipefail

# Builds the bundled Pocket Linux environment (aarch64 Alpine rootfs + proot).
# Output: app/src/main/assets/env/alpine-rootfs.tar.gz and .../env/proot
#
# Runs on x86_64 CI runners. Uses qemu-aarch64-static to execute aarch64
# apk triggers inside the rootfs (no binfmt_misc required).

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="$ROOT_DIR/app/src/main/assets/env"
WORK="${WORK:-$ROOT_DIR/.pocket-env-build}"
ALPINE_VER="${ALPINE_VER:-3.20}"
ALPINE_REL="${ALPINE_REL:-3.20.0}"
PROOT_VER="${PROOT_VER:-5.3.0}"
MIRROR="${ALPINE_MIRROR:-https://dl-cdn.alpinelinux.org/alpine}"
MINIROOTFS_URL="$MIRROR/v${ALPINE_VER}/releases/aarch64/alpine-minirootfs-${ALPINE_REL}-aarch64.tar.gz"
PROOT_URL="https://github.com/proot-me/proot/releases/download/v${PROOT_VER}/proot-v${PROOT_VER}-aarch64-static"

PACKAGES="bash coreutils python3 py3-pip openssh-client curl wget ripgrep grep jq git tar gzip ca-certificates iproute2 busybox-extras"

mkdir -p "$WORK" "$OUT_DIR"
cd "$WORK"

# Fetch flags are load-bearing (guarded in scripts/static-checks.py):
# bare --retry does not retry recv failures (curl 35: connection reset
# mid-transfer), so --retry-all-errors is required, plus connect/total
# timeouts so a hung zero-byte transfer fails in seconds-minutes instead
# of stalling the CI build until the job timeout. (Goal 11, task 29:
# c58d936 build died on the proot fetch after 2m31s at 0 bytes; task 94:
# rerun still hit curl 28 SSL-connection-timeout to github.com twice before
# recovering, so retries/connect-timeout bumped for flaky runner->github SSL.)
CURL_FETCH_OPTS="--retry 8 --retry-all-errors --retry-delay 10 --connect-timeout 60"

echo "=== [env] fetch minirootfs ==="
if [ ! -f minirootfs.tar.gz ]; then
  curl -fL $CURL_FETCH_OPTS --max-time 900 -o minirootfs.tar.gz "$MINIROOTFS_URL"
fi

echo "=== [env] fetch proot (aarch64, bundled into APK) ==="
curl -fL $CURL_FETCH_OPTS --max-time 300 -o "$OUT_DIR/proot" "$PROOT_URL"
chmod +x "$OUT_DIR/proot"

echo "=== [env] extract rootfs ==="
rm -rf rootfs
mkdir -p rootfs
tar -xzf minirootfs.tar.gz -C rootfs

echo "=== [env] configure DNS ==="
cp /etc/resolv.conf rootfs/etc/resolv.conf || echo "nameserver 1.1.1.1" > rootfs/etc/resolv.conf

# Ensure qemu-aarch64-static is available for running aarch64 binaries on x86_64.
QEMU=""
if command -v qemu-aarch64-static >/dev/null 2>&1; then
  QEMU="$(command -v qemu-aarch64-static)"
elif [ -x /usr/bin/qemu-aarch64-static ]; then
  QEMU=/usr/bin/qemu-aarch64-static
else
  echo "=== [env] installing qemu-user-static ==="
  if command -v apt-get >/dev/null 2>&1; then
    apt-get update -qq && apt-get install -y -qq qemu-user-static
  elif command -v apk >/dev/null 2>&1; then
    apk add --no-cache qemu-aarch64
  else
    echo "ERROR: qemu-aarch64-static not found and no supported package manager" >&2
    exit 1
  fi
  QEMU="$(command -v qemu-aarch64-static)"
fi
echo "=== [env] using qemu: $QEMU ==="
cp "$QEMU" rootfs/usr/bin/qemu-aarch64-static

echo "=== [env] install packages (aarch64) ==="
# Use chroot+qemu to run aarch64 apk inside the rootfs. Works as root without
# binfmt_misc. Falls back to proot if chroot is unavailable.
run_in_rootfs() {
  local cmd="$1"
  if command -v chroot >/dev/null 2>&1; then
    if chroot rootfs /usr/bin/qemu-aarch64-static /bin/sh -lc "$cmd"; then
      return 0
    fi
    echo "=== [env] chroot failed, trying proot fallback ==="
  fi
  if ! command -v proot >/dev/null 2>&1; then
    echo "=== [env] installing proot for fallback ==="
    apt-get update -qq && apt-get install -y -qq proot || true
  fi
  if command -v proot >/dev/null 2>&1; then
    proot -q qemu-aarch64-static -S rootfs /bin/sh -lc "$cmd"
  else
    echo "ERROR: neither chroot nor proot worked" >&2
    return 1
  fi
}

run_in_rootfs "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin; \
  apk update && \
  apk add --no-cache $PACKAGES && \
  (python3 -m pip --version >/dev/null 2>&1 || python3 -m ensurepip --default-pip --break-system-packages || python3 -m ensurepip --default-pip || true) && \
  mkdir -p /workspace /disks /var/lib/pocket /tmp && \
  echo ENV_OK"

# Clean up
rm -f rootfs/usr/bin/qemu-aarch64-static
rm -f rootfs/etc/resolv.conf
# Recreate resolv.conf placeholder (runtime will overwrite with device DNS)
printf '# generated at runtime by Pocket\n' > rootfs/etc/resolv.conf
rm -rf rootfs/var/cache/apk/* rootfs/tmp/* rootfs/root/.cache || true


# Ensure /bin/sh exists (some layouts/installs leave busybox without the sh applet symlink).
if [ ! -e rootfs/bin/sh ] && [ ! -e rootfs/usr/bin/sh ]; then
  if [ -x rootfs/bin/busybox ]; then ln -sf busybox rootfs/bin/sh || true; fi
  if [ -x rootfs/usr/bin/busybox ]; then ln -sf busybox rootfs/usr/bin/sh || true; fi
fi
echo "=== [env] sanity check ==="
# Basic presence checks (no execution of aarch64 binaries on host). Be tolerant
# of Alpine usr-merged layouts (/bin -> usr/bin) and busybox-provided applets.
ls -la rootfs/bin 2>/dev/null | head -5 || true
ls -la rootfs/usr/bin/busybox rootfs/bin/busybox rootfs/bin/sh rootfs/usr/bin/sh 2>/dev/null || true
test -x rootfs/bin/busybox || test -x rootfs/usr/bin/busybox || { echo "missing busybox"; ls -la rootfs/bin rootfs/usr/bin 2>/dev/null | head -20; exit 1; }
test -e rootfs/bin/sh || test -e rootfs/usr/bin/sh || test -x rootfs/bin/busybox || test -x rootfs/usr/bin/busybox || { echo "missing /bin/sh"; exit 1; }
test -e rootfs/usr/bin/python3 || test -e rootfs/bin/python3 || { echo "missing python3"; exit 1; }
test -e rootfs/usr/bin/ssh || test -e rootfs/bin/ssh || { echo "missing ssh"; exit 1; }
test -e rootfs/usr/bin/curl || test -e rootfs/bin/curl || { echo "missing curl"; exit 1; }
test -e rootfs/usr/bin/rg || test -e rootfs/bin/rg || { echo "missing rg"; exit 1; }
echo "sanity ok"

echo "=== [env] pack rootfs ==="
tar -czf "$OUT_DIR/alpine-rootfs.tar.gz" -C rootfs .
ls -lh "$OUT_DIR/alpine-rootfs.tar.gz" "$OUT_DIR/proot"

echo "=== [env] done ==="
