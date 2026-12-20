package ge.sweetchill.courier.data.api

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class LoginRequest(
    val username: String,
    val password: String,
)

@Serializable
data class LoginResponse(
    val token: String,
)

@Serializable
data class DeviceRequest(
    @SerialName("fcm_token") val fcmToken: String,
    @SerialName("app_version") val appVersion: String,
)

@Serializable
data class DeviceResponse(
    @SerialName("fcm_token") val fcmToken: String,
    @SerialName("app_version") val appVersion: String,
)

@Serializable
data class TaskImage(
    val src: String,
    val srcset: String,
)

@Serializable
data class TaskItem(
    val name: String,
    val price: String?,
)

@Serializable
data class TaskPhone(
    val e164: String,
    val tel: String?,
    val whatsapp: String?,
    val telegram: String?,
    val party: String,
)

@Serializable
data class DeliveryTask(
    val id: Long,
    @SerialName("order_id") val orderId: Long,
    @SerialName("courier_status") val courierStatus: String,
    @SerialName("pickup_at") val pickupAt: String?,
    @SerialName("time_start") val timeStart: String?,
    @SerialName("time_end") val timeEnd: String?,
    @SerialName("delivery_duration_seconds") val deliveryDurationSeconds: Int?,
    val address: String,
    @SerialName("map_url") val mapUrl: String?,
    @SerialName("yandex_map_url") val yandexMapUrl: String?,
    val contact: String,
    val nickname: String,
    @SerialName("is_gift") val isGift: Boolean,
    val phones: List<TaskPhone>,
    val description: String,
    val items: List<TaskItem>,
    @SerialName("total_price") val totalPrice: String,
    @SerialName("amount_due") val amountDue: String,
    @SerialName("is_paid") val isPaid: Boolean,
    @SerialName("payment_type") val paymentType: String,
    val images: List<TaskImage>,
    @SerialName("courier_id") val courierId: Long,
    @SerialName("courier_name") val courierName: String,
)

@Serializable
data class TasksResponse(
    val date: String,
    val tasks: List<DeliveryTask>,
)

@Serializable
data class PaymentRequest(
    @SerialName("payment_type") val paymentType: String,
)

@Serializable
data class ResolveYandexAddressRequest(
    val address: String,
)

@Serializable
data class ResolveYandexAddressResponse(
    val url: String,
)

@Serializable
data class LocationPoint(
    val lat: String,
    val lng: String,
    @SerialName("accuracy_meters") val accuracyMeters: Double?,
    @SerialName("recorded_at") val recordedAt: String,
)

@Serializable
data class LocationsRequest(
    val points: List<LocationPoint>,
)
