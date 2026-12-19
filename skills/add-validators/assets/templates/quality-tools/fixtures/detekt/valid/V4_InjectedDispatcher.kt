package fixture.valid

import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.withContext

class OrdersLocalDataSource(private val io: CoroutineDispatcher) {
    suspend fun load() = withContext(io) { 42 }
}
