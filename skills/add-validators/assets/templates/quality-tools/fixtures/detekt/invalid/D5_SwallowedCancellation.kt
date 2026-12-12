package fixture.invalid

suspend fun refresh(api: Api): Result {
    return try {
        Result.Ok(api.fetch())
    } catch (e: Exception) {
        Result.Error(e.message)
    }
}
