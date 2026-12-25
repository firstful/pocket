package com.sutliff.pocket.tools

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Plain-JVM unit tests for the pure containment decision in
 * [isAtOrUnder] (PathContainment.kt) -- the separator-aware check both
 * the fs_* sandbox resolver (SandboxPath.kt) and the disk tool's
 * resolveDiskFile rely on to reject escapes. No Android classes, no
 * Context, no filesystem fixtures: every path is a plain java.io.File
 * whose canonical form is deterministic on the CI/Linux host.
 */
class SandboxPathTest {

    private val root = File("/foo/bar")

    @Test
    fun rootItselfIsAtOrUnderRoot() {
        assertTrue(File("/foo/bar").isAtOrUnder(root))
    }

    @Test
    fun directChildIsAtOrUnderRoot() {
        assertTrue(File("/foo/bar/baz").isAtOrUnder(root))
    }

    @Test
    fun deepDescendantIsAtOrUnderRoot() {
        assertTrue(File("/foo/bar/baz/qux/deep.txt").isAtOrUnder(root))
    }

    @Test
    fun siblingPrefixEscapeIsRejected() {
        // The headline escape: "/foo/bar2" starts with "/foo/bar" as a
        // string, but is NOT under it -- the separator-aware prefix
        // (root + File.separator) must reject it.
        assertFalse(File("/foo/bar2").isAtOrUnder(root))
    }

    @Test
    fun siblingPrefixChildIsRejected() {
        assertFalse(File("/foo/bar2/evil").isAtOrUnder(root))
    }

    @Test
    fun dashedSiblingPrefixIsRejected() {
        // Same trap with a dash suffix (the disks-evil analogue).
        assertFalse(File("/foo/bar-evil").isAtOrUnder(root))
    }

    @Test
    fun parentIsNotAtOrUnderChild() {
        assertFalse(File("/foo").isAtOrUnder(root))
    }

    @Test
    fun unrelatedAbsolutePathIsRejected() {
        assertFalse(File("/etc/passwd").isAtOrUnder(root))
    }

    @Test
    fun filesystemRootContainsEverything() {
        // Separator boundary: canonical "/" already ends with the
        // separator, so the prefix is "/" itself and every absolute
        // path is at or under it.
        assertTrue(File("/etc/passwd").isAtOrUnder(File("/")))
        assertTrue(File("/").isAtOrUnder(File("/")))
    }

    @Test
    fun dotDotEscapeIsCanonicalisedAway() {
        // Raw path contains ".." that climbs out of the root; the
        // canonical form (/foo/bar2) must not match the root.
        assertFalse(File("/foo/bar/../bar2").isAtOrUnder(root))
    }

    @Test
    fun dotDotThatStaysInsideIsAccepted() {
        assertTrue(File("/foo/bar/sub/../baz").isAtOrUnder(root))
    }

    @Test
    fun dotSegmentStaysInside() {
        assertTrue(File("/foo/bar/./baz").isAtOrUnder(root))
    }

    @Test
    fun trailingSeparatorOnRootStillMatchesChildren() {
        // File("/foo/bar/").canonicalPath drops the trailing separator
        // on Linux; children must still match and siblings still not.
        assertTrue(File("/foo/bar/baz").isAtOrUnder(File("/foo/bar/")))
        assertFalse(File("/foo/bar2").isAtOrUnder(File("/foo/bar/")))
    }
}
