package ge.sweetchill.courier.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val Brand = Color(0xFFCC767F)
val BrandForeground = Color(0xFFF9EFE2)
val Cream = Color(0xFFF4ECE3)
val CreamSoft = Color(0xFFFAF5EE)
val Ink = Color(0xFF666666)
val Muted = Color(0xFFB6A89C)
val Line = Color(0xFFE8DDCD)
val Danger = Color(0xFFB34A3A)
val PaidGreen = Color(0xFF047857)
val GiftRed = Color(0xFFFEE2E2)

data class StatusTone(
    val card: Color,
    val border: Color,
    val panel: Color,
    val chip: Color,
    val chipText: Color,
)

fun statusTone(status: String): StatusTone {
    return when (status) {
        "to_deliver" -> StatusTone(
            card = Color(0xFFD1FAE5),
            border = Color(0xFF6EE7B7),
            panel = Color(0xCCFFFFFF),
            chip = Color(0xFF059669),
            chipText = Color.White,
        )
        "in_delivery" -> StatusTone(
            card = Color(0xFFEDE9FE),
            border = Color(0xFFC4B5FD),
            panel = Color(0xCCFFFFFF),
            chip = Color(0xFF7C3AED),
            chipText = Color.White,
        )
        "delivered" -> StatusTone(
            card = Color(0xFFE0F2FE),
            border = Color(0xFF7DD3FC),
            panel = Color(0xCCFFFFFF),
            chip = Color(0xFF0284C7),
            chipText = Color.White,
        )
        else -> StatusTone(
            card = Color.White,
            border = Line,
            panel = CreamSoft,
            chip = Cream,
            chipText = Ink,
        )
    }
}

private val CourierColors = lightColorScheme(
    primary = Brand,
    onPrimary = BrandForeground,
    background = CreamSoft,
    onBackground = Ink,
    surface = Color.White,
    onSurface = Ink,
    error = Danger,
    outline = Line,
)

@Composable
fun CourierTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = CourierColors,
        content = content,
    )
}
