package ge.sweetchill.courier.reminder

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import ge.sweetchill.courier.CourierApp
import ge.sweetchill.courier.data.db.AcceptedReminderEntity

class ReminderScheduler(private val context: Context) {
    private val alarmManager = context.getSystemService(AlarmManager::class.java)

    fun reschedule() {
        val app = context.applicationContext as CourierApp
        val tasks = app.database.tasks().all()
        val accepted = app.database.acceptedReminders().all()
            .map { AcceptedReminder(it.taskId, it.pickupAtEpochMs) }
            .toSet()
        val reminderTasks = tasks.map {
            ReminderTask(it.id, it.pickupAtEpochMs, it.courierStatus)
        }
        val knownIds = (reminderTasks.map { it.taskId } + accepted.map { it.taskId }).toSet()
        val plan = planReminders(System.currentTimeMillis(), reminderTasks, accepted, knownIds)
        for (taskId in plan.cancelTaskIds) {
            cancel(taskId)
        }
        for (row in plan.schedule) {
            schedule(row.taskId, row.triggerAtEpochMs)
        }
        if (plan.ringNowTaskIds.isNotEmpty()) {
            RingingService.start(context, plan.ringNowTaskIds)
        } else if (!RingingService.isRingingUnaccepted(context)) {
            RingingService.stop(context)
        }
    }

    fun accept(taskIds: List<Long>) {
        val app = context.applicationContext as CourierApp
        for (taskId in taskIds) {
            val task = app.database.tasks().get(taskId) ?: continue
            val pickupAt = task.pickupAtEpochMs ?: continue
            app.database.acceptedReminders().insert(AcceptedReminderEntity(taskId, pickupAt))
            cancel(taskId)
        }
        RingingService.stop(context)
        reschedule()
    }

    fun schedule(taskId: Long, triggerAtEpochMs: Long) {
        alarmManager.setExactAndAllowWhileIdle(
            AlarmManager.RTC_WAKEUP,
            triggerAtEpochMs,
            pendingIntent(taskId),
        )
    }

    fun cancel(taskId: Long) {
        alarmManager.cancel(pendingIntent(taskId))
    }

    private fun pendingIntent(taskId: Long): PendingIntent {
        val intent = Intent(context, ReminderAlarmReceiver::class.java)
            .putExtra(ReminderAlarmReceiver.EXTRA_TASK_ID, taskId)
        return PendingIntent.getBroadcast(
            context,
            taskId.toInt(),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }
}
