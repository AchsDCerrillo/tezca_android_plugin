package fixture.invalid

import kotlinx.coroutines.runBlocking

class TokenCache(private val store: Store) {
    fun token(): String = runBlocking { store.read() }
}
