package com.sutliff.pocket.tools

import android.content.Context
import java.io.File

/**
 * Confine host-side fs_read/fs_list/fs_write/fs_exists paths to app-owned
 * directories.
 *
 * Two kinds of input are accepted:
 *  - proot-visible aliases mapped onto their Android-host backing dirs:
 *    /tmp -> cacheDir/tmp, /workspace -> filesDir/workspace,
 *    /disks -> filesDir/disks. The mapped target must stay at or under
 *    the mapped base (canonical-path check, so `..` segments and symlinks
 *    that escape the base are rejected).
 *  - any other path, but only when its canonical form is at or under one
 *    of the app-owned roots ([sandboxAllowedRoots]: filesDir, cacheDir,
 *    app-specific external files/cache). Arbitrary absolute paths (e.g.
 *    /etc, /data/data/<other package>, /) are rejected.
 *
 * Rejection throws IllegalArgumentException with a "path escapes sandbox"
 * / "path outside sandbox" message; the fs_* tools catch it and return
 * "Error: <message>" to the agent instead of touching the filesystem.
 * Note this is a canonical-path check at resolution time, not a guard
 * against a concurrent symlink-swap race after resolution.
 */
fun resolveSandboxPath(path: String, ctx: ToolContext): File =
    resolveSandboxPath(path, ctx.context)

fun resolveSandboxPath(path: String, context: Context): File {
    val trimmed = path.trim()
    require(trimmed.isNotEmpty()) { "path outside sandbox: empty path" }
    // Map persistent proot-visible paths to their Android-host backing dirs.
    if (trimmed == "/tmp" || trimmed.startsWith("/tmp/")) {
        val relative = trimmed.removePrefix("/tmp").trimStart('/')
        return mappedSandboxFile(File(context.cacheDir, "tmp"), relative, trimmed)
    }
    if (trimmed == "/workspace" || trimmed.startsWith("/workspace/")) {
        val relative = trimmed.removePrefix("/workspace").trimStart('/')
        return mappedSandboxFile(File(context.filesDir, "workspace"), relative, trimmed)
    }
    if (trimmed == "/disks" || trimmed.startsWith("/disks/")) {
        val relative = trimmed.removePrefix("/disks").trimStart('/')
        return mappedSandboxFile(File(context.filesDir, "disks"), relative, trimmed)
    }
    // Unmapped paths: only app-owned roots, compared canonically so that
    // `..` segments, `.` segments and symlinks cannot smuggle a path out.
    val candidate = File(trimmed).canonicalFile
    val roots = sandboxAllowedRoots(context)
    require(roots.any { candidate.isAtOrUnder(it) }) {
        "path outside sandbox: $path (allowed: filesDir/cacheDir/" +
            "app-specific external files, or the /tmp, /workspace, /disks mappings)"
    }
    return candidate
}

/** App-owned roots a host fs_* path may live under (canonical, de-duplicated). */
fun sandboxAllowedRoots(context: Context): List<File> =
    listOfNotNull(
        context.filesDir,
        context.cacheDir,
        context.getExternalFilesDir(null),
        context.externalCacheDir,
    ).map { it.canonicalFile }.distinctBy { it.path }

/** Join [relative] onto [base], rejecting anything that escapes [base]. */
private fun mappedSandboxFile(base: File, relative: String, original: String): File {
    base.mkdirs()
    val canonicalBase = base.canonicalFile
    val target = if (relative.isEmpty()) canonicalBase else File(canonicalBase, relative).canonicalFile
    require(target.isAtOrUnder(canonicalBase)) {
        "path escapes sandbox: $original (mapped paths must stay under their /tmp, " +
            "/workspace or /disks backing directory)"
    }
    return target
}

/**
 * True when this (canonical) file is [root] itself or lives beneath it.
 * Shared with the disk tool's host-path resolver (``resolveDiskFile`` in
 * AndroidTools.kt), which confines import/delete names to the canonical
 * /disks backing dir the same way.
 */
internal fun File.isAtOrUnder(root: File): Boolean {
    val rootPath = root.canonicalPath
    val prefix = if (rootPath.endsWith(File.separator)) rootPath else rootPath + File.separator
    return path == rootPath || canonicalPath.startsWith(prefix)
}
