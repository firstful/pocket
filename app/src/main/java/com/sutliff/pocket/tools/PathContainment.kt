package com.sutliff.pocket.tools

import java.io.File

/**
 * True when this (canonical) file is [root] itself or lives beneath it.
 * Shared with the disk tool's host-path resolver (``resolveDiskFile`` in
 * AndroidTools.kt), which confines import/delete names to the canonical
 * /disks backing dir the same way.
 *
 * Kept in its own pure-JVM file (no Android imports) so host-side unit
 * tests can pin the separator-aware containment contract -- root itself,
 * children, and the sibling-prefix escape (`/foo/bar2` must not match
 * root `/foo/bar`) -- without loading Android classes.
 */
internal fun File.isAtOrUnder(root: File): Boolean {
    val rootPath = root.canonicalPath
    val prefix = if (rootPath.endsWith(File.separator)) rootPath else rootPath + File.separator
    return path == rootPath || canonicalPath.startsWith(prefix)
}
