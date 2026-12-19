package ge.sweetchill.courier.sync

import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import ge.sweetchill.courier.BuildConfig
import ge.sweetchill.courier.CourierApp

class CourierFirebaseMessagingService : FirebaseMessagingService() {
    override fun onMessageReceived(message: RemoteMessage) {
        CourierSync.syncNow(this)
    }

    override fun onNewToken(token: String) {
        val app = application as CourierApp
        if (app.tokenStore.token() == null) {
            return
        }
        app.api.updateDevice(token, BuildConfig.VERSION_NAME)
    }
}
