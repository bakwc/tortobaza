package ge.sweetchill.courier.sync

import android.content.Context
import ge.sweetchill.courier.CourierApp
import ge.sweetchill.courier.data.api.DeliveryTask
import ge.sweetchill.courier.data.db.TaskEntity
import ge.sweetchill.courier.reminder.ReminderScheduler
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.time.OffsetDateTime

object CourierSync {
    private val json = Json { ignoreUnknownKeys = true }
    private const val PREFS_NAME = "courier_sync"
    private const val KEY_LAST_SYNCED_DATE = "last_synced_date"

    fun syncNow(context: Context) {
        val app = context.applicationContext as CourierApp
        if (app.tokenStore.token() == null) {
            return
        }
        val response = app.api.tasks()
        val previous = app.database.tasks().all().associateBy { it.id }
        val entities = response.tasks.map { task -> toEntity(task) }
        app.database.tasks().clear()
        app.database.tasks().upsertAll(entities)
        for (entity in entities) {
            val old = previous[entity.id]
            if (old != null && old.pickupAtEpochMs != entity.pickupAtEpochMs) {
                app.database.acceptedReminders().deleteForTask(entity.id)
            }
        }
        val liveIds = entities.map { it.id }.toSet()
        for (old in previous.values) {
            if (old.id !in liveIds) {
                app.database.acceptedReminders().deleteForTask(old.id)
            }
        }
        val lastSyncedDate = lastSyncedDate(app)
        if (lastSyncedDate != null && lastSyncedDate == response.date) {
            for (entity in entities) {
                if (entity.id !in previous) {
                    NewOrderNotifier.show(app, entity)
                }
            }
        }
        saveLastSyncedDate(app, response.date)
        ReminderScheduler(context).reschedule()
    }

    fun clearLastSyncedDate(context: Context) {
        prefs(context).edit().remove(KEY_LAST_SYNCED_DATE).apply()
    }

    private fun lastSyncedDate(context: Context): String? {
        return prefs(context).getString(KEY_LAST_SYNCED_DATE, null)
    }

    private fun saveLastSyncedDate(context: Context, date: String) {
        prefs(context).edit().putString(KEY_LAST_SYNCED_DATE, date).apply()
    }

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun toEntity(task: DeliveryTask): TaskEntity {
        return TaskEntity(
            id = task.id,
            orderId = task.orderId,
            courierStatus = task.courierStatus,
            pickupAt = task.pickupAt,
            pickupAtEpochMs = task.pickupAt?.let { OffsetDateTime.parse(it).toInstant().toEpochMilli() },
            timeStart = task.timeStart,
            timeEnd = task.timeEnd,
            deliveryDurationSeconds = task.deliveryDurationSeconds,
            address = task.address,
            mapUrl = task.mapUrl,
            yandexMapUrl = task.yandexMapUrl,
            contact = task.contact,
            nickname = task.nickname,
            isGift = task.isGift,
            phonesJson = json.encodeToString(task.phones),
            description = task.description,
            itemsJson = json.encodeToString(task.items),
            totalPrice = task.totalPrice,
            amountDue = task.amountDue,
            isPaid = task.isPaid,
            paymentType = task.paymentType,
            imagesJson = json.encodeToString(task.images),
        )
    }
}
