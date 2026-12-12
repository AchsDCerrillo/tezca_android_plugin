package fixture.invalid

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class OrdersLocalDataSource {
    suspend fun load() = withContext(Dispatchers.IO) { 42 }
}
