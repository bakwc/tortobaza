package ge.sweetchill.courier.reminder

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import ge.sweetchill.courier.CourierApp

class ReminderAlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val taskId = intent.getLongExtra(EXTRA_TASK_ID, -1L)
        val app = context.applicationContext as CourierApp
        val task = app.database.tasks().get(taskId) ?: return
        val pickupAt = task.pickupAtEpochMs ?: return
        val accepted = app.database.acceptedReminders().all()
            .any { it.taskId == taskId && it.pickupAtEpochMs == pickupAt }
        if (accepted || task.courierStatus == "delivered") {
            return
        }
        RingingService.start(context, listOf(taskId))
    }

    companion object {
        const val EXTRA_TASK_ID = "task_id"
    }
}
