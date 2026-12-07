package com.sutliff.pocket.runtime

import android.content.Context
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.FileOutputStream
import java.util.zip.GZIPInputStream

class ProotManager(private val context: Context) {

    private val TAG = "ProotManager"
    private val rootDir = File(context.filesDir, "proot_env")
    private val prootBin = File(rootDir, "bin/proot")
    private val alpineRoot = File(rootDir, "alpine")
    private val workspace = File(context.filesDir, "workspace") // persistent user workspace
    private val disksDir = File(context.filesDir, "disks")       // virtual disk images/exports
    private val client = OkHttpClient()

    fun isReady(): Boolean = prootBin.exists() && alpineRoot.exists() && File(alpineRoot, "bin/sh").exists()
    fun workspacePath(): String = workspace.absolutePath
    fun disksPath(): String = disksDir.absolutePath
    fun alpineRootPath(): String = alpineRoot.absolutePath
    fun envRootPath(): String = rootDir.absolutePath

    private val provisionMarker = File(rootDir, ".provisioned_v2")

    suspend fun ensureReady(): Boolean = withContext(Dispatchers.IO) {
        // Always ensure persistent dirs exist (host-backed, mounted into proot).
        workspace.mkdirs()
        disksDir.mkdirs()
        if (isReady()) {
            File(alpineRoot, "workspace").mkdirs()
            File(alpineRoot, "disks").mkdirs()
            File(alpineRoot, "android-cache").mkdirs()
            if (!provisionMarker.exists()) provisionPackages()
            return@withContext true
        }
        rootDir.mkdirs()
        try {
            if (!prootBin.exists()) downloadProot()
            if (!alpineRoot.exists()) downloadAlpine()
            if (isReady()) {
                File(alpineRoot, "workspace").mkdirs()
                File(alpineRoot, "disks").mkdirs()
                File(alpineRoot, "android-cache").mkdirs()
                if (!provisionMarker.exists()) provisionPackages()
            }
            isReady()
        } catch (e: Exception) {
            Log.e(TAG, "Failed to set up proot environment", e)
            false
        }
    }

    private fun downloadProot() {
        val binDir = File(rootDir, "bin")
        binDir.mkdirs()
        // Prefer pre-seeded binary (adb-pushed for validation) then download.
        val seeds = listOf(
            File("/data/local/tmp/pocket-proot"),
            File("/data/local/tmp/proot-v5.3.0-aarch64-static"),
            File("/sdcard/Download/pocket-proot"),
            File("/sdcard/Download/proot-v5.3.0-aarch64-static"),
            File(context.cacheDir, "pocket-proot")
        )
        val seed = seeds.firstOrNull { it.exists() && it.length() > 100000 }
        if (seed != null) {
            seed.copyTo(prootBin, overwrite = true)
            prootBin.setExecutable(true)
            Log.d(TAG, "proot seeded from ${seed.absolutePath}")
            return
        }
        val urls = listOf(
            "https://github.com/proot-me/proot/releases/download/v5.3.0/proot-v5.3.0-aarch64-static",
            "https://proot.gitlab.io/proot/bin/proot"
        )
        var lastErr: Exception? = null
        for (url in urls) {
            try {
                downloadFile(url, prootBin)
                prootBin.setExecutable(true)
                Log.d(TAG, "proot downloaded from $url")
                return
            } catch (e: Exception) {
                lastErr = e
                Log.w(TAG, "proot download failed $url: ${e.message}")
            }
        }
        throw lastErr ?: Exception("proot download failed")
    }

    private fun downloadAlpine() {
        alpineRoot.mkdirs()
        val url = "https://dl-cdn.alpinelinux.org/alpine/v3.20/releases/aarch64/alpine-minirootfs-3.20.0-aarch64.tar.gz"
        val tarFile = File(rootDir, "alpine.tar.gz")
        downloadFile(url, tarFile)
        // Extract
        extractTarGz(tarFile, alpineRoot)
        tarFile.delete()
        Log.d(TAG, "Alpine extracted")
    }

    private fun downloadFile(url: String, dest: File) {
        val request = Request.Builder().url(url).build()
        val response = client.newCall(request).execute()
        if (!response.isSuccessful) throw Exception("Download failed: $url (${response.code})")
        response.body?.byteStream()?.use { input ->
            FileOutputStream(dest).use { output ->
                input.copyTo(output)
            }
        }
    }

    private fun extractTarGz(tarFile: File, destDir: File) {
        // Use tar command if available on Android, otherwise use Java
        // Android doesn't have tar by default, so use a simple extraction
        // For now, use the system tar if available
        val tar = File("/system/bin/tar")
        if (tar.exists()) {
            val proc = ProcessBuilder(tar.absolutePath, "-xzf", tarFile.absolutePath, "-C", destDir.absolutePath)
                .redirectErrorStream(true)
                .start()
            proc.waitFor()
            if (proc.exitValue() != 0) throw Exception("tar extraction failed: ${proc.inputStream.bufferedReader().readText()}")
        } else {
            // Fallback: use GZIP + basic tar parsing (limited)
            throw Exception("tar not available on this device")
        }
    }

    private fun provisionPackages() {
        if (!isReady()) return
        try {
            // Package manager: apk (Alpine). Install core tools + python3 + pip.
            val cmd = listOf(
                "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "apk update >/tmp/apk-update.log 2>&1 || true",
                "apk add --no-cache bash coreutils python3 py3-pip curl wget ripgrep grep jq git tar gzip ca-certificates iproute2 busybox-extras >/tmp/apk-install.log 2>&1 || true",
                "python3 -m ensurepip --upgrade >/tmp/ensurepip.log 2>&1 || true",
                "python3 -m pip install --upgrade pip setuptools wheel >/tmp/pip-upgrade.log 2>&1 || true",
                "mkdir -p /workspace /disks /var/lib/pocket",
                "echo ok"
            ).joinToString(" && ")
            val pb = ProcessBuilder(buildCommand(cmd))
            val process = pb.redirectErrorStream(true).start()
            val output = process.inputStream.bufferedReader().readText()
            val rc = process.waitFor()
            Log.d(TAG, "provision rc=$rc output=$output")
            // Also ensure /tmp exists inside rootfs
            File(alpineRoot, "tmp").mkdirs()
            File(alpineRoot, "workspace").mkdirs()
            File(alpineRoot, "disks").mkdirs()
            // Mark provisioned even if some packages failed (network may be unavailable).
            // Package manager (apk) is present either way; user can install later.
            provisionMarker.writeText("1")
        } catch (e: Exception) {
            Log.e(TAG, "Provision failed", e)
        }
    }

    /**
     * Build a proot command. Binds:
     * - /dev,/proc,/sys for basic system access
     * - persistent workspace dir at /workspace (survives Alpine re-provision)
     * - persistent disks dir at /disks (virtual disk images/exports)
     * - Android app cache at /android-cache for sharing files
     * Network is shared with host (proot default) so services can bind/listen.
     */
    fun buildCommand(cmd: String, cwd: String = "/root"): List<String> {
        workspace.mkdirs()
        disksDir.mkdirs()
        File(alpineRoot, "workspace").mkdirs()
        File(alpineRoot, "disks").mkdirs()
        File(alpineRoot, "android-cache").mkdirs()
        val envPrefix = "export HOME=/root TMPDIR=/tmp PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin; " +
            "cd " + shellQuote(cwd) + " 2>/dev/null || cd /root; "
        return listOf(
            prootBin.absolutePath,
            "-r", alpineRoot.absolutePath,
            "-b", "/dev",
            "-b", "/proc",
            "-b", "/sys",
            "-b", "${workspace.absolutePath}:/workspace",
            "-b", "${disksDir.absolutePath}:/disks",
            "-b", "${context.cacheDir.absolutePath}:/android-cache",
            "-w", cwd,
            "/bin/sh", "-lc", envPrefix + cmd
        )
    }

    private fun shellQuote(s: String): String {
        return "'" + s.replace("'", "'\\''") + "'"
    }

    fun getPersistentPaths(): Map<String, String> = mapOf(
        "workspace" to workspace.absolutePath,
        "disks" to disksDir.absolutePath,
        "alpine_root" to alpineRoot.absolutePath,
        "proot_env" to rootDir.absolutePath
    )

    fun getRootPath(): String = alpineRoot.absolutePath
}
