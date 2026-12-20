package dev.tezca.quality.detekt

import io.gitlab.arturbosch.detekt.api.Rule
import io.gitlab.arturbosch.detekt.test.lint
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Every rule must flag its negative fixture (fixtures/detekt/invalid/<ID>_*.kt) and stay silent on
 * its positive fixture (fixtures/detekt/valid/<ID>_*.kt). A rule that stops catching its fixture
 * is a broken gate, so this test runs in `./quality architecture`.
 */
class TezcaRulesFixtureTest {
    private val fixtures = File(System.getProperty("tezca.fixtures") ?: "../fixtures", "detekt")

    private val rules: Map<String, () -> Rule> = mapOf(
        "V4" to { HardcodedDispatcher() },
        "V2" to { CollectAsStateWithoutLifecycle() },
        "D5" to { SwallowedCancellation() },
        "D2" to { RunBlockingUsage() },
        "Q4" to { HardcodedComposeText() },
        "Q5" to { HardcodedColor() },
    )

    private fun fixture(kind: String, id: String): String =
        File(fixtures, kind).listFiles { f -> f.name.startsWith("${id}_") }!!.single().readText()

    @Test
    fun `each rule flags its invalid fixture`() {
        rules.forEach { (id, rule) ->
            val findings = rule().lint(fixture("invalid", id))
            assertTrue("$id should report the invalid fixture", findings.isNotEmpty())
            assertTrue("$id messages start with the checklist id", findings.all { it.issue.description.startsWith("[$id]") })
        }
    }

    @Test
    fun `each rule accepts its valid fixture`() {
        rules.forEach { (id, rule) ->
            val findings = rule().lint(fixture("valid", id))
            assertEquals("$id false positives: ${findings.map { it.message }}", 0, findings.size)
        }
    }

    @Test
    fun `rule set exposes every rule under the tezca id`() {
        val set = TezcaRuleSetProvider().instance(io.gitlab.arturbosch.detekt.api.Config.empty)
        assertEquals("tezca", set.id)
        assertEquals(rules.size, set.rules.size)
    }
}
