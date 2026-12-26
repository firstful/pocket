package com.sutliff.pocket.tools

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ContactsPolicyTest {

    @Test
    fun resolveLimitDefaultsAndClamps() {
        assertEquals(50, ContactsPolicy.resolveLimit(null))
        assertEquals(1, ContactsPolicy.resolveLimit(0))
        assertEquals(1, ContactsPolicy.resolveLimit(-5))
        assertEquals(1, ContactsPolicy.resolveLimit(1))
        assertEquals(51, ContactsPolicy.resolveLimit(51))
        assertEquals(100, ContactsPolicy.resolveLimit(100))
        assertEquals(100, ContactsPolicy.resolveLimit(101))
        assertEquals(100, ContactsPolicy.resolveLimit(10_000))
    }

    @Test
    fun formatUnderLimitHasNoMarker() {
        val out = ContactsPolicy.format(listOf("Ada: 111", "Bob: 222"))
        assertEquals("Ada: 111\nBob: 222", out)
        assertFalse(out.contains("truncated"))
    }

    @Test
    fun formatExactlyAtLimitWithoutPeekHasNoMarker() {
        // Caller peeked no further row: size == limit, truncated == false.
        val out = ContactsPolicy.format(listOf("Ada: 111", "Bob: 222"), truncated = false)
        assertEquals("Ada: 111\nBob: 222", out)
        assertFalse(out.contains("truncated"))
    }

    @Test
    fun formatTruncatedFlagAppendsMarkerWithShownCount() {
        val out = ContactsPolicy.format(listOf("Ada: 111", "Bob: 222"), truncated = true)
        val lines = out.lines()
        assertEquals(3, lines.size)
        assertEquals("Ada: 111", lines[0])
        assertEquals("Bob: 222", lines[1])
        assertTrue(lines[2].contains("truncated"))
        assertTrue(lines[2].contains("first 2 contacts"))
    }

    @Test
    fun formatCharCapTruncatesWithMarker() {
        val entries = listOf("AveryLongContactName: 555-0100", "AnotherLongName: 555-0101")
        val out = ContactsPolicy.format(entries, truncated = false, maxChars = 20)
        assertTrue(out.contains("truncated"))
        assertTrue(out.contains("first 0 contacts"))
        assertFalse(out.contains("AnotherLongName"))
    }

    @Test
    fun formatCharCapKeepsFittingEntriesAndExcludesRest() {
        val entries = listOf("Ada: 111", "Bob: 222", "Carol: 333")
        val out = ContactsPolicy.format(entries, truncated = false, maxChars = 18)
        assertTrue(out.startsWith("Ada: 111\nBob: 222"))
        assertTrue(out.contains("truncated"))
        assertTrue(out.contains("first 2 contacts"))
        assertFalse(out.contains("Carol: 333"))
    }

    @Test
    fun formatEmptyIsEmpty() {
        assertEquals("", ContactsPolicy.format(emptyList()))
        assertEquals("", ContactsPolicy.format(emptyList(), truncated = true))
    }

    @Test
    fun zeroCharCapShowsOnlyMarker() {
        val out = ContactsPolicy.format(listOf("Ada: 111"), maxChars = 0)
        assertTrue(out.startsWith("...[contacts truncated"))
        assertTrue(out.contains("first 0 contacts"))
    }

    @Test
    fun negativeCharCapIsClampedLikeZero() {
        val out = ContactsPolicy.format(listOf("Ada: 111"), maxChars = -1)
        assertTrue(out.contains("first 0 contacts"))
    }

    @Test
    fun capConstantsPinned() {
        assertEquals(100, ContactsPolicy.MAX_CONTACTS)
        assertEquals(50, ContactsPolicy.DEFAULT_CONTACTS)
        assertEquals(12_000, ContactsPolicy.MAX_CONTACTS_CHARS)
    }
}
