package ge.sweetchill.courier.data.api

import ge.sweetchill.courier.BuildConfig
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

class CourierApi(
    private val tokenProvider: () -> String?,
) {
    private val client = OkHttpClient()
    private val json = Json { ignoreUnknownKeys = true }
    private val mediaType = "application/json; charset=utf-8".toMediaType()

    fun login(username: String, password: String): LoginResponse? {
        val body = json.encodeToString(LoginRequest(username, password))
        val request = Request.Builder()
            .url("${BuildConfig.API_BASE_URL}/api/delivery/courier/login/")
            .post(body.toRequestBody(mediaType))
            .build()
        client.newCall(request).execute().use { response ->
            if (response.code == 403) {
                return null
            }
            val payload = response.body!!.string()
            return json.decodeFromString(payload)
        }
    }

    fun updateDevice(fcmToken: String, appVersion: String): DeviceResponse {
        val body = json.encodeToString(DeviceRequest(fcmToken, appVersion))
        val request = authorized("/api/delivery/courier/device/")
            .put(body.toRequestBody(mediaType))
            .build()
        client.newCall(request).execute().use { response ->
            return json.decodeFromString(response.body!!.string())
        }
    }

    fun tasks(): TasksResponse {
        val request = authorized("/api/delivery/courier/tasks/")
            .get()
            .build()
        client.newCall(request).execute().use { response ->
            return json.decodeFromString(response.body!!.string())
        }
    }

    fun inDelivery(taskId: Long): DeliveryTask {
        return postTask(taskId, "in_delivery", null)
    }

    fun delivered(taskId: Long): DeliveryTask {
        return postTask(taskId, "delivered", null)
    }

    fun payment(taskId: Long, paymentType: String): DeliveryTask {
        val body = json.encodeToString(PaymentRequest(paymentType))
        return postTask(taskId, "payment", body)
    }

    fun resolveYandexAddress(address: String): String {
        val body = json.encodeToString(ResolveYandexAddressRequest(address))
        val request = authorized("/api/delivery/courier/resolve-yandex-address/")
            .post(body.toRequestBody(mediaType))
            .build()
        client.newCall(request).execute().use { response ->
            return json.decodeFromString<ResolveYandexAddressResponse>(response.body!!.string()).url
        }
    }

    fun locations(points: List<LocationPoint>) {
        val body = json.encodeToString(LocationsRequest(points))
        val request = authorized("/api/delivery/courier/locations/")
            .post(body.toRequestBody(mediaType))
            .build()
        client.newCall(request).execute().use { }
    }

    private fun postTask(taskId: Long, action: String, body: String?): DeliveryTask {
        val requestBody = (body ?: "{}").toRequestBody(mediaType)
        val request = authorized("/api/delivery/courier/tasks/$taskId/$action/")
            .post(requestBody)
            .build()
        client.newCall(request).execute().use { response ->
            return json.decodeFromString(response.body!!.string())
        }
    }

    private fun authorized(path: String): Request.Builder {
        return Request.Builder()
            .url("${BuildConfig.API_BASE_URL}$path")
            .header("Authorization", "Courier ${tokenProvider()!!}")
    }
}
