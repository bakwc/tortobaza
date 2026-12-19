package ge.sweetchill.courier.ui

import ge.sweetchill.courier.R
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val tbilisi = ZoneId.of("Asia/Tbilisi")
private val timeFormat = DateTimeFormatter.ofPattern("HH:mm")
private val json = Json { ignoreUnknownKeys = true }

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

fun statusLabel(status: String): Int {
    return when (status) {
        "waiting" -> R.string.status_waiting
        "to_deliver" -> R.string.status_to_deliver
        "in_delivery" -> R.string.status_in_delivery
        else -> R.string.status_delivered
    }
}

fun phoneNumbers(phonesJson: String): List<String> {
    val element = json.parseToJsonElement(phonesJson)
    if (element !is JsonArray) {
        return emptyList()
    }
    return element.mapNotNull { row ->
        val obj = row as JsonObject
        obj["value"]?.jsonPrimitive?.content
    }
}
