package fixture.valid

import kotlinx.coroutines.runBlocking

class TokenAuthenticator(private val refresher: Refresher) : Authenticator {
    override fun authenticate(route: Route?, response: Response): Request? =
        runBlocking { refresher.refresh() }?.let { response.request.withToken(it) }
}
