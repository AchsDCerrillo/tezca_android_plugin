package fixture.valid

import kotlin.coroutines.cancellation.CancellationException

suspend fun refresh(api: Api): Result {
    return try {
        Result.Ok(api.fetch())
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        Result.Error(e.message)
    }
}

suspend fun refreshChecked(api: Api): Result = try {
    Result.Ok(api.fetch())
} catch (t: Throwable) {
    if (t is CancellationException) throw t
    Result.Error(t.message)
}
