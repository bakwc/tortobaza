package ge.sweetchill.courier.ui

import android.net.Uri
import ge.sweetchill.courier.R
import ge.sweetchill.courier.data.api.TaskPhone
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json
import java.time.Instant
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

fun formatPickupClock(pickupAtEpochMs: Long): String {
    return Instant.ofEpochMilli(pickupAtEpochMs).atZone(tbilisi).format(timeFormat)
}

fun remainingPickupMinutes(pickupAtEpochMs: Long, nowEpochMs: Long): Int {
    val diffMs = pickupAtEpochMs - nowEpochMs
    if (diffMs <= 0) {
        return 0
    }
    return ((diffMs + 59_999) / 60_000).toInt()
}

fun russianPlural(n: Int, one: String, few: String, many: String): String {
    val mod100 = n % 100
    val mod10 = n % 10
    if (mod100 in 11..14) {
        return many
    }
    if (mod10 == 1) {
        return one
    }
    if (mod10 in 2..4) {
        return few
    }
    return many
}

fun formatMinutesPhrase(minutes: Int): String {
    return "$minutes ${russianPlural(minutes, "минута", "минуты", "минут")}"
}

fun formatRemainingDuration(totalMinutes: Int): String {
    val hours = totalMinutes / 60
    val minutes = totalMinutes % 60
    val parts = mutableListOf<String>()
    if (hours > 0) {
        parts.add("$hours ${russianPlural(hours, "час", "часа", "часов")}")
    }
    if (minutes > 0 || hours == 0) {
        parts.add(formatMinutesPhrase(minutes))
    }
    return parts.joinToString(" ")
}

fun formatDeliverySlot(timeStart: String?, timeEnd: String?): String {
    if (timeStart == null) {
        return ""
    }
    val start = timeStart.take(5)
    if (timeEnd == null) {
        return start
    }
    return "$start – ${timeEnd.take(5)}"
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
