package dev.tezca.quality.architecture

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Self-test of the gate: the invalid fixture project must trip every rule, the valid one none.
 * If a rule stops catching its fixture, the gate is broken even when the app looks green.
 */
class FixtureTest {
    private val fixtures = File(System.getProperty("tezca.fixtures") ?: "../fixtures", "architecture")

    @Test
    fun `invalid fixture trips every rule`() {
        val found = ArchitectureRules.all.values.flatMap { it(Project(File(fixtures, "invalid"))) }.map { it.ruleId }.toSet()
        val expected = setOf("S1", "V5", "V1", "D4", "U3", "S4", "U1", "S2", "V8", "D8", "D9", "Q7", "D10", "Q1", "Q11")
        assertTrue("Rules that missed their violation: ${expected - found}", found.containsAll(expected))
    }

    @Test
    fun `kmp-sdk fixture trips the SDK rule`() {
        val found = ArchitectureRules.S3(Project(File(fixtures, "invalid-sdk"))).map { it.symbol }
        assertTrue("S3 should flag the app-side DTO and the locator call, found $found", "OrderDto" in found && found.any { it.startsWith("SdkLocator") })
    }

    @Test
    fun `valid fixture passes every rule`() {
        val violations = ArchitectureRules.all.values.flatMap { it(Project(File(fixtures, "valid"))) }
        assertEquals(violations.joinToString("\n") { "[${it.ruleId}] ${it.path}:${it.line} ${it.message}" }, 0, violations.size)
    }
}
