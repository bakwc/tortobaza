package ge.sweetchill.courier

import android.app.Application
import ge.sweetchill.courier.data.api.CourierApi
import ge.sweetchill.courier.data.auth.TokenStore
import ge.sweetchill.courier.data.db.CourierDatabase
import ge.sweetchill.courier.sync.NewOrderNotifier

class CourierApp : Application() {
    lateinit var tokenStore: TokenStore
    lateinit var database: CourierDatabase
    lateinit var api: CourierApi

    override fun onCreate() {
        super.onCreate()
        tokenStore = TokenStore(this)
        database = CourierDatabase.create(this)
        api = CourierApi { tokenStore.token() }
        NewOrderNotifier.ensureChannel(this)
    }
}
