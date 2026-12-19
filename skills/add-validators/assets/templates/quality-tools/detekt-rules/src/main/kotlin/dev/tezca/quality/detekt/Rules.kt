package dev.tezca.quality.detekt

import io.gitlab.arturbosch.detekt.api.CodeSmell
import io.gitlab.arturbosch.detekt.api.Config
import io.gitlab.arturbosch.detekt.api.Debt
import io.gitlab.arturbosch.detekt.api.Entity
import io.gitlab.arturbosch.detekt.api.Issue
import io.gitlab.arturbosch.detekt.api.Rule
import io.gitlab.arturbosch.detekt.api.Severity
import org.jetbrains.kotlin.psi.KtBinaryExpressionWithTypeRHS
import org.jetbrains.kotlin.psi.KtCallExpression
import org.jetbrains.kotlin.psi.KtCatchClause
import org.jetbrains.kotlin.psi.KtDotQualifiedExpression
import org.jetbrains.kotlin.psi.KtIsExpression
import org.jetbrains.kotlin.psi.KtLiteralStringTemplateEntry
import org.jetbrains.kotlin.psi.KtNamedFunction
import org.jetbrains.kotlin.psi.KtStringTemplateExpression
import org.jetbrains.kotlin.psi.KtThrowExpression
import org.jetbrains.kotlin.psi.KtValueArgument
import org.jetbrains.kotlin.psi.psiUtil.collectDescendantsOfType
import org.jetbrains.kotlin.psi.psiUtil.getStrictParentOfType

/** Messages start with the checklist ID so `./quality` can group findings per rule. */
private fun Rule.issue(checklistId: String, description: String, severity: Severity = Severity.Defect) =
    Issue(javaClass.simpleName, severity, "[$checklistId] $description", Debt.FIVE_MINS)

/** V4: `Dispatchers.IO/Main/Default/Unconfined` outside the dispatcher module. Inject `@Dispatcher(AppDispatcher.X)`. */
class HardcodedDispatcher(config: Config = Config.empty) : Rule(config) {
    override val issue = issue("V4", "Hardcoded coroutine dispatcher: inject @Dispatcher(AppDispatcher.X) instead.")

    override fun visitDotQualifiedExpression(expression: KtDotQualifiedExpression) {
        super.visitDotQualifiedExpression(expression)
        val receiver = expression.receiverExpression.text
        val selector = expression.selectorExpression?.text ?: return
        if ((receiver == "Dispatchers" || receiver == "kotlinx.coroutines.Dispatchers") &&
            selector in setOf("IO", "Main", "Default", "Unconfined")
        ) {
            report(CodeSmell(issue, Entity.from(expression), "${issue.description} Found: ${expression.text}"))
        }
    }
}

/** V2: `collectAsState()` in Compose; use `collectAsStateWithLifecycle()`. */
class CollectAsStateWithoutLifecycle(config: Config = Config.empty) : Rule(config) {
    override val issue = issue("V2", "collectAsState() keeps collecting in the background: use collectAsStateWithLifecycle().")

    override fun visitCallExpression(expression: KtCallExpression) {
        super.visitCallExpression(expression)
        if (expression.calleeExpression?.text == "collectAsState") {
            report(CodeSmell(issue, Entity.from(expression), issue.description))
        }
    }
}

/**
 * D5: `catch (e: Exception|Throwable)` that can swallow `CancellationException`.
 * Accepted when an earlier catch clause of the same `try` handles `CancellationException`, or the
 * clause body rethrows (`throw`) or checks `is CancellationException`.
 */
class SwallowedCancellation(config: Config = Config.empty) : Rule(config) {
    override val issue = issue("D5", "Generic catch can swallow CancellationException: rethrow it or catch it first.")

    private val generic = setOf("Exception", "Throwable", "kotlin.Exception", "kotlin.Throwable", "java.lang.Exception")

    override fun visitCatchSection(catchClause: KtCatchClause) {
        super.visitCatchSection(catchClause)
        val type = catchClause.catchParameter?.typeReference?.text ?: return
        if (type !in generic) return
        val tryExpression = catchClause.getStrictParentOfType<org.jetbrains.kotlin.psi.KtTryExpression>() ?: return
        val earlier = tryExpression.catchClauses.takeWhile { it != catchClause }
        if (earlier.any { it.catchParameter?.typeReference?.text?.endsWith("CancellationException") == true }) return
        val body = catchClause.catchBody ?: return
        val rethrows = body.collectDescendantsOfType<KtThrowExpression>().isNotEmpty()
        val checksCancellation = body.collectDescendantsOfType<KtIsExpression>()
            .any { it.typeReference?.text?.endsWith("CancellationException") == true } ||
            body.collectDescendantsOfType<KtBinaryExpressionWithTypeRHS>()
                .any { it.right?.text?.endsWith("CancellationException") == true } ||
            body.text.contains("ensureActive()")
        if (!rethrows && !checksCancellation) {
            report(CodeSmell(issue, Entity.from(catchClause), issue.description))
        }
    }
}

/** D2: `runBlocking` blocks a thread; allowed only inside an OkHttp `Authenticator.authenticate`. */
class RunBlockingUsage(config: Config = Config.empty) : Rule(config) {
    override val issue = issue("D2", "runBlocking outside an OkHttp Authenticator blocks the caller's thread.")

    override fun visitCallExpression(expression: KtCallExpression) {
        super.visitCallExpression(expression)
        if (expression.calleeExpression?.text != "runBlocking") return
        val function = expression.getStrictParentOfType<KtNamedFunction>()
        if (function?.name == "authenticate") return
        report(CodeSmell(issue, Entity.from(expression), issue.description))
    }
}

/** Q4: user-facing literals in Compose: `Text("…")`, `contentDescription = "…"`, `label = { Text("…") }`. */
class HardcodedComposeText(config: Config = Config.empty) : Rule(config) {
    override val issue = issue("Q4", "Hardcoded user-facing text: use stringResource(R.string.…) and translate it.")

    override fun visitCallExpression(expression: KtCallExpression) {
        super.visitCallExpression(expression)
        if (isPreview(expression)) return
        val callee = expression.calleeExpression?.text ?: return
        if (callee == "Text") {
            val first = expression.valueArguments.firstOrNull() ?: return
            if (first.getArgumentName() == null || first.getArgumentName()?.asName?.asString() == "text") {
                if (first.isNonEmptyLiteral()) report(CodeSmell(issue, Entity.from(expression), issue.description))
            }
        }
        expression.valueArguments
            .filter { it.getArgumentName()?.asName?.asString() == "contentDescription" && it.isNonEmptyLiteral() }
            .forEach { report(CodeSmell(issue, Entity.from(it), issue.description)) }
    }

    private fun KtValueArgument.isNonEmptyLiteral(): Boolean {
        val template = getArgumentExpression() as? KtStringTemplateExpression ?: return false
        // Only literal words count: "$count" or "${price}" are data, not text to translate.
        return template.entries.any { entry -> entry is KtLiteralStringTemplateEntry && entry.text.any(Char::isLetter) }
    }

    private fun isPreview(expression: KtCallExpression): Boolean =
        expression.getStrictParentOfType<KtNamedFunction>()?.annotationEntries
            ?.any { it.shortName?.asString()?.endsWith("Preview") == true } == true
}

/** Q5: hardcoded colors in screens. Theme packages are excluded in detekt.yml. */
class HardcodedColor(config: Config = Config.empty) : Rule(config) {
    override val issue = issue("Q5", "Hardcoded color: use MaterialTheme.colorScheme roles so dark theme works.", Severity.Style)

    private val namedColors = setOf("White", "Black", "Red", "Green", "Blue", "Yellow", "Gray", "Cyan", "Magenta", "DarkGray", "LightGray")

    override fun visitCallExpression(expression: KtCallExpression) {
        super.visitCallExpression(expression)
        if (expression.calleeExpression?.text == "Color" && expression.valueArguments.isNotEmpty()) {
            report(CodeSmell(issue, Entity.from(expression), issue.description))
        }
    }

    override fun visitDotQualifiedExpression(expression: KtDotQualifiedExpression) {
        super.visitDotQualifiedExpression(expression)
        if (expression.receiverExpression.text == "Color" && expression.selectorExpression?.text in namedColors) {
            report(CodeSmell(issue, Entity.from(expression), issue.description))
        }
    }
}
