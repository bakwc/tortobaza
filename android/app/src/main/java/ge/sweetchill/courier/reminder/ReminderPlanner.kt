package ge.sweetchill.courier.reminder

const val REMINDER_LEAD_MS = 30L * 60L * 1000L

data class ReminderTask(
    val taskId: Long,
    val pickupAtEpochMs: Long?,
    val status: String,
)

data class AcceptedReminder(
    val taskId: Long,
    val pickupAtEpochMs: Long,
)

data class ReminderPlan(
    val schedule: List<ScheduledReminder>,
    val ringNowTaskIds: List<Long>,
    val cancelTaskIds: List<Long>,
)

data class ScheduledReminder(
    val taskId: Long,
    val triggerAtEpochMs: Long,
)

fun needsReminder(
    task: ReminderTask,
    accepted: Set<AcceptedReminder>,
): Boolean {
    val pickupAt = task.pickupAtEpochMs ?: return false
    if (task.status == "delivered") {
        return false
    }
    return AcceptedReminder(task.taskId, pickupAt) !in accepted
}

fun planReminders(
    nowEpochMs: Long,
    tasks: List<ReminderTask>,
    accepted: Set<AcceptedReminder>,
    knownTaskIds: Set<Long>,
): ReminderPlan {
    val liveIds = tasks.map { it.taskId }.toSet()
    val cancel = knownTaskIds.filter { it !in liveIds }.toMutableList()
    val schedule = mutableListOf<ScheduledReminder>()
    val ringNow = mutableListOf<Long>()
    for (task in tasks) {
        if (!needsReminder(task, accepted)) {
            cancel.add(task.taskId)
            continue
        }
        val triggerAt = task.pickupAtEpochMs!! - REMINDER_LEAD_MS
        if (triggerAt > nowEpochMs) {
            schedule.add(ScheduledReminder(task.taskId, triggerAt))
        } else {
            ringNow.add(task.taskId)
        }
    }
    return ReminderPlan(
        schedule = schedule,
        ringNowTaskIds = ringNow,
        cancelTaskIds = cancel.distinct(),
    )
}
