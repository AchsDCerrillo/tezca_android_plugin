package dev.tezca.quality.architecture

import org.junit.AfterClass
import org.junit.Assert.fail
import org.junit.Assume.assumeFalse
import org.junit.Test
import java.io.File

/**
 * Runs every architecture rule against the app. Violations listed in
 * config/quality/architecture-baseline.txt (existing projects only) are reported but don't fail.
 * Only rules marked `enforce: true` in config/quality/rules.json fail the test; the rest are
 * reported so the team can see them before turning them on.
 */
class ArchitectureTest {

    @Test
    fun `architecture rules hold for the app`() {
        assumeFalse(System.getProperty("tezca.fixturesOnly") == "true")
        val root = File(System.getProperty("tezca.projectRoot") ?: "..").absoluteFile
        val project = Project(root)
        val baseline = File(root, "config/quality/architecture-baseline.txt").takeIf { it.exists() }
            ?.readLines()?.map { it.trim() }?.filter { it.isNotEmpty() && !it.startsWith("#") }?.toSet().orEmpty()
        val enforced = (System.getProperty("tezca.enforced") ?: "*").split(',').map { it.trim() }.toSet()

        val violations = ArchitectureRules.all.values.flatMap { it(project) }
        results += violations.map { it to (it.key in baseline) }
        val blocking = violations.filter { it.key !in baseline && ("*" in enforced || it.ruleId in enforced) }
        if (blocking.isNotEmpty()) {
            fail(blocking.joinToString("\n", "${blocking.size} architecture violation(s):\n") { "[${it.ruleId}] ${it.path}:${it.line} ${it.message}" })
        }
    }

    companion object {
        private val results = mutableListOf<Pair<Violation, Boolean>>()

        /** quality-reports/architecture/konsist.json, read by `quality-tools/scripts/qt.py`. */
        @JvmStatic
        @AfterClass
        fun writeReport() {
            val target = System.getProperty("tezca.report")?.let(::File) ?: return
            if (System.getProperty("tezca.fixturesOnly") == "true") return
            target.parentFile.mkdirs()
            val items = results.joinToString(",\n") { (v, baselined) ->
                """  {"rule": ${json(v.ruleId)}, "path": ${json(v.path)}, "line": ${v.line}, "symbol": ${json(v.symbol)}, "message": ${json(v.message)}, "baselined": $baselined}"""
            }
            target.writeText("{\"tool\": \"konsist\", \"violations\": [\n$items\n]}\n")
        }

        private fun json(s: String) = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\t", "\\t") + "\""
    }
}
