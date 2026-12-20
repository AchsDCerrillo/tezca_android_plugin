package dev.tezca.quality.detekt

import io.gitlab.arturbosch.detekt.api.Config
import io.gitlab.arturbosch.detekt.api.RuleSet
import io.gitlab.arturbosch.detekt.api.RuleSetProvider

/**
 * Rule set `tezca`. Each rule maps to an ID of the architecture quality checklist
 * (`config/quality/rules.json`), so reports and agents talk about the same rule.
 */
class TezcaRuleSetProvider : RuleSetProvider {
    override val ruleSetId: String = "tezca"

    override fun instance(config: Config): RuleSet = RuleSet(
        ruleSetId,
        listOf(
            HardcodedDispatcher(config),
            CollectAsStateWithoutLifecycle(config),
            SwallowedCancellation(config),
            RunBlockingUsage(config),
            HardcodedComposeText(config),
            HardcodedColor(config),
        ),
    )
}
