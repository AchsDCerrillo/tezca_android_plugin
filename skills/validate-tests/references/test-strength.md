# Killing surviving mutants

MutKt names the operator that changed the code (`mutatorName`) and where. The missing test usually falls
into one of these:

| Survivor | What it means | Assertion that kills it |
|---|---|---|
| Negated / changed condition (`if (x)` → `if (!x)`, `>` → `>=`) | Only one side of the branch is tested, or not the boundary | Test both branches and the boundary value (`count == limit`) |
| Removed call (`repository.refresh()` removed) | Nothing checks the side effect | Assert the effect: fake's `refreshCalls == 1`, stored data, emitted event |
| Return value replaced (`return result` → `return null`/`0`/`emptyList()`) | Caller output isn't asserted | Assert the exact returned value / state field |
| Math operator swapped (`+` → `-`) | Calculation result unchecked | Assert computed values with non-trivial inputs (not 0 or 1) |
| Boolean literal / constant replaced | Flag effect unverified | Assert UI state for both flag values |
| `NoCoverage` | No test reaches it | Add a test for that path (often the error or empty branch) |
| `Timeout` | Mutant caused an infinite loop/wait | Not a pass and not a kill: reported separately; check test timeouts/dispatchers |

ViewModel pattern: collect `state` with Turbine, send each `Action`, assert every field that action should
change and the `Event` it emits. Repository pattern: fake remote + local, assert cache hit skips the network,
stale/force refresh calls it once, failures return the right `AppError` and keep cached data.

Equivalent mutants (the change can't alter behaviour, e.g. a redundant bound) are rare. Explain why with the
code, and let the user approve an exclusion; never exclude to reach the threshold.
