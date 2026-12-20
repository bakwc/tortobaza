package ge.sweetchill.courier.data.db

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "tasks")
data class TaskEntity(
    @PrimaryKey val id: Long,
    val orderId: Long,
    val courierStatus: String,
    val pickupAt: String?,
    val pickupAtEpochMs: Long?,
    val timeStart: String?,
    val timeEnd: String?,
    val deliveryDurationSeconds: Int?,
    val address: String,
    val mapUrl: String?,
    val yandexMapUrl: String?,
    val contact: String,
    val nickname: String,
    val isGift: Boolean,
    val phonesJson: String,
    val description: String,
    val itemsJson: String,
    val totalPrice: String,
    val amountDue: String,
    val isPaid: Boolean,
    val paymentType: String,
    val imagesJson: String,
)

@Entity(tableName = "accepted_reminders", primaryKeys = ["taskId", "pickupAtEpochMs"])
data class AcceptedReminderEntity(
    val taskId: Long,
    val pickupAtEpochMs: Long,
)

@Entity(tableName = "pending_locations")
data class PendingLocationEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val lat: String,
    val lng: String,
    val accuracyMeters: Double?,
    val recordedAt: String,
)
