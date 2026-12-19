package ge.sweetchill.courier.reminder

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import ge.sweetchill.courier.CourierApp
import ge.sweetchill.courier.sync.CourierSync

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext as CourierApp
        if (app.tokenStore.token() == null) {
            return
        }
        ReminderScheduler(context).reschedule()
        CourierSync.syncNow(context)
    }
}
