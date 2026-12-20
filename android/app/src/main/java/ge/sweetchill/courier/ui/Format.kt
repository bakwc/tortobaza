package ge.sweetchill.courier.ui

import android.net.Uri
import ge.sweetchill.courier.R
import ge.sweetchill.courier.data.api.TaskPhone
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val tbilisi = ZoneId.of("Asia/Tbilisi")
private val timeFormat = DateTimeFormatter.ofPattern("HH:mm")
private val json = Json { ignoreUnknownKeys = true }
private val addressUrl = Regex("""https?://[^\s]+""", RegexOption.IGNORE_CASE)

val paymentTypes = listOf(
    "cash" to R.string.payment_cash,
    "terminal" to R.string.payment_terminal,
    "tbc" to R.string.payment_tbc,
    "bog" to R.string.payment_bog,
    "tbank" to R.string.payment_tbank,
    "flowwow" to R.string.payment_flowwow,
    "crypto" to R.string.payment_crypto,
    "paypal" to R.string.payment_paypal,
    "online" to R.string.payment_online,
)

fun formatPickup(pickupAt: String?): String {
    if (pickupAt == null) {
        return ""
    }
    return OffsetDateTime.parse(pickupAt).atZoneSameInstant(tbilisi).format(timeFormat)
}

fun formatDeliverBy(deliverBy: String?): String {
    if (deliverBy == null) {
        return ""
    }
    return deliverBy.take(5)
}

fun formatRouteMinutes(seconds: Int): Int {
    if (seconds < 30) {
        return 1
    }
    return (seconds + 30) / 60
}

fun statusLabel(status: String): Int {
    return when (status) {
        "waiting" -> R.string.status_waiting
        "to_deliver" -> R.string.status_to_deliver
        "in_delivery" -> R.string.status_in_delivery
        else -> R.string.status_delivered
    }
}

fun paymentTypeLabel(paymentType: String): Int {
    return when (paymentType) {
        "cash" -> R.string.payment_cash
        "terminal" -> R.string.payment_terminal
        "tbc" -> R.string.payment_tbc
        "bog" -> R.string.payment_bog
        "tbank" -> R.string.payment_tbank
        "flowwow" -> R.string.payment_flowwow
        "crypto" -> R.string.payment_crypto
        "paypal" -> R.string.payment_paypal
        "online" -> R.string.payment_online
        else -> R.string.payment_unknown
    }
}

fun parsePhones(phonesJson: String): List<TaskPhone> {
    return json.decodeFromString<List<TaskPhone>>(phonesJson)
}

fun extractAddressUrl(address: String): String? {
    val match = addressUrl.find(address) ?: return null
    return match.value.replace(Regex("[.,;:!?)]+$"), "")
}

fun googleMapsUrl(address: String, cachedUrl: String?): String {
    val embedded = extractAddressUrl(address)
    if (embedded != null) {
        return embedded
    }
    if (cachedUrl != null) {
        return cachedUrl
    }
    return "https://www.google.com/maps/search/?api=1&query=${Uri.encode(address)}"
}

fun yandexMapsUrl(address: String, cachedUrl: String?): String {
    val embedded = extractAddressUrl(address)
    if (embedded != null) {
        return embedded
    }
    if (cachedUrl != null) {
        return cachedUrl
    }
    return "https://yandex.ru/maps/?text=${Uri.encode(address)}"
}
