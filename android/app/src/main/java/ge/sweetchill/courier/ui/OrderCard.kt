package ge.sweetchill.courier.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Phone
import androidx.compose.material.icons.outlined.CardGiftcard
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.Place
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import ge.sweetchill.courier.CourierApp
import ge.sweetchill.courier.R
import ge.sweetchill.courier.data.api.TaskPhone
import ge.sweetchill.courier.data.db.TaskEntity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun StatusChip(status: String) {
    val tone = statusTone(status)
    Text(
        text = stringResource(statusLabel(status)),
        color = tone.chipText,
        fontSize = 12.sp,
        fontWeight = FontWeight.SemiBold,
        modifier = Modifier
            .clip(RoundedCornerShape(999.dp))
            .background(tone.chip)
            .padding(horizontal = 12.dp, vertical = 4.dp),
    )
}

@Composable
fun PaidChip(isPaid: Boolean) {
    val background = if (isPaid) Color(0xFFD1FAE5) else Color.White
    val color = if (isPaid) PaidGreen else Ink
    Text(
        text = stringResource(if (isPaid) R.string.paid else R.string.unpaid),
        color = color,
        fontSize = 12.sp,
        fontWeight = FontWeight.SemiBold,
        modifier = Modifier
            .clip(RoundedCornerShape(999.dp))
            .background(background)
            .padding(horizontal = 12.dp, vertical = 4.dp),
    )
}

@Composable
fun ContactBlock(
    label: String,
    name: String,
    phones: List<TaskPhone>,
    tone: StatusTone,
    gift: Boolean,
) {
    val background = if (gift) GiftRed else tone.panel
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(background)
            .padding(12.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Icon(
            imageVector = if (gift) Icons.Outlined.CardGiftcard else Icons.Outlined.Person,
            contentDescription = null,
            tint = Brand,
            modifier = Modifier.size(18.dp),
        )
        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                text = label.uppercase(),
                color = Ink.copy(alpha = 0.6f),
                fontSize = 10.sp,
                fontWeight = FontWeight.SemiBold,
                letterSpacing = 0.8.sp,
            )
            Text(text = name, color = Ink, fontWeight = FontWeight.Medium)
            PhoneList(phones)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PhoneList(phones: List<TaskPhone>) {
    if (phones.isEmpty()) {
        return
    }
    val context = LocalContext.current
    FlowRow(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        phones.forEachIndexed { index, phone ->
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                if (index > 0) {
                    Text(text = ",", color = Ink)
                }
                Text(text = phone.e164, color = Ink, fontWeight = FontWeight.Medium)
                if (phone.tel != null) {
                    Icon(
                        imageVector = Icons.Filled.Phone,
                        contentDescription = stringResource(R.string.call),
                        tint = Brand,
                        modifier = Modifier
                            .size(20.dp)
                            .clickable {
                                context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse(phone.tel)))
                            },
                    )
                }
                if (phone.whatsapp != null) {
                    Icon(
                        painter = painterResource(R.drawable.ic_whatsapp),
                        contentDescription = stringResource(R.string.whatsapp),
                        tint = Color.Unspecified,
                        modifier = Modifier
                            .size(20.dp)
                            .clickable {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(phone.whatsapp)))
                            },
                    )
                }
                if (phone.telegram != null) {
                    Icon(
                        painter = painterResource(R.drawable.ic_telegram),
                        contentDescription = stringResource(R.string.telegram),
                        tint = Color.Unspecified,
                        modifier = Modifier
                            .size(20.dp)
                            .clickable {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(phone.telegram)))
                            },
                    )
                }
            }
        }
    }
}

@Composable
fun AddressBlock(
    address: String,
    mapUrl: String?,
    yandexMapUrl: String?,
    tone: StatusTone,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var resolving by remember { mutableStateOf(false) }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(tone.panel)
            .padding(12.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Icon(
            imageVector = Icons.Outlined.Place,
            contentDescription = null,
            tint = Brand,
            modifier = Modifier.size(18.dp),
        )
        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                text = stringResource(R.string.delivery_address).uppercase(),
                color = Ink.copy(alpha = 0.6f),
                fontSize = 10.sp,
                fontWeight = FontWeight.SemiBold,
                letterSpacing = 0.8.sp,
            )
            if (resolving) {
                Text(
                    text = stringResource(R.string.resolving_address),
                    color = Ink,
                    fontWeight = FontWeight.Medium,
                )
            } else {
                Text(
                    text = address,
                    color = Ink,
                    fontWeight = FontWeight.Medium,
                    modifier = Modifier.clickable {
                        openAddressMap(
                            context = context,
                            address = address,
                            resolving = resolving,
                            setResolving = { resolving = it },
                            scope = scope,
                        )
                    },
                )
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(
                painter = painterResource(R.drawable.ic_yandex_maps),
                contentDescription = stringResource(R.string.open_yandex_maps),
                tint = Color.Unspecified,
                modifier = Modifier
                    .size(24.dp)
                    .clickable {
                        context.startActivity(
                            Intent(Intent.ACTION_VIEW, Uri.parse(yandexMapsUrl(address, yandexMapUrl))),
                        )
                    },
            )
            Icon(
                painter = painterResource(R.drawable.ic_google_maps),
                contentDescription = stringResource(R.string.open_google_maps),
                tint = Color.Unspecified,
                modifier = Modifier
                    .size(24.dp)
                    .clickable {
                        context.startActivity(
                            Intent(Intent.ACTION_VIEW, Uri.parse(googleMapsUrl(address, mapUrl))),
                        )
                    },
            )
        }
    }
}

@Composable
fun OrderListCard(
    task: TaskEntity,
    nowEpochMs: Long,
    onOpen: () -> Unit,
) {
    val tone = statusTone(task.courierStatus)
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var resolving by remember { mutableStateOf(false) }
    Card(
        modifier = Modifier.fillMaxWidth(),
        onClick = onOpen,
        shape = RoundedCornerShape(20.dp),
        colors = CardDefaults.cardColors(containerColor = tone.card),
        border = BorderStroke(1.dp, tone.border),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 14.dp, vertical = 12.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(
                    text = stringResource(R.string.order_number, task.orderId),
                    color = Ink,
                    fontWeight = FontWeight.Bold,
                    fontSize = 18.sp,
                )
                if (task.pickupAtEpochMs != null) {
                    val pickupClock = formatPickupClock(task.pickupAtEpochMs)
                    val remainingMinutes = remainingPickupMinutes(task.pickupAtEpochMs, nowEpochMs)
                    Text(
                        text = if (remainingMinutes > 0) {
                            stringResource(
                                R.string.pickup_in,
                                formatRemainingDuration(remainingMinutes),
                                pickupClock,
                            )
                        } else {
                            stringResource(R.string.pickup_at_clock, pickupClock)
                        },
                        color = Ink,
                        fontWeight = FontWeight.Medium,
                    )
                }
                if (task.deliveryDurationSeconds != null) {
                    Text(
                        text = stringResource(
                            R.string.route_to_client,
                            formatMinutesPhrase(formatRouteMinutes(task.deliveryDurationSeconds)),
                        ),
                        color = Muted,
                        fontSize = 13.sp,
                    )
                }
            }
            if (task.address.isNotBlank()) {
                if (resolving) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(24.dp),
                        color = Brand,
                        strokeWidth = 2.dp,
                    )
                } else {
                    Icon(
                        painter = painterResource(R.drawable.ic_yandex_maps),
                        contentDescription = stringResource(R.string.open_yandex_maps),
                        tint = Color.Unspecified,
                        modifier = Modifier
                            .size(28.dp)
                            .clickable {
                                openAddressMap(
                                    context = context,
                                    address = task.address,
                                    resolving = resolving,
                                    setResolving = { resolving = it },
                                    scope = scope,
                                )
                            },
                    )
                }
            }
        }
    }
}

private fun openAddressMap(
    context: Context,
    address: String,
    resolving: Boolean,
    setResolving: (Boolean) -> Unit,
    scope: CoroutineScope,
) {
    if (resolving) {
        return
    }
    val embedded = extractAddressUrl(address)
    if (embedded != null) {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(embedded)))
        return
    }
    setResolving(true)
    scope.launch {
        val app = context.applicationContext as CourierApp
        val url = withContext(Dispatchers.IO) {
            app.api.resolveYandexAddress(address)
        }
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        setResolving(false)
    }
}

@Composable
fun OrderCard(
    task: TaskEntity,
    phones: List<TaskPhone>,
    onOpen: (() -> Unit)?,
    thumbnail: (@Composable () -> Unit)?,
) {
    val tone = statusTone(task.courierStatus)
    val shape = RoundedCornerShape(24.dp)
    val colors = CardDefaults.cardColors(containerColor = tone.card)
    val border = BorderStroke(1.dp, tone.border)
    val elevation = CardDefaults.cardElevation(defaultElevation = 1.dp)
    if (onOpen != null) {
        Card(
            modifier = Modifier.fillMaxWidth(),
            onClick = onOpen,
            shape = shape,
            colors = colors,
            border = border,
            elevation = elevation,
        ) {
            OrderCardContent(task = task, phones = phones, thumbnail = thumbnail, tone = tone)
        }
    } else {
        Card(
            modifier = Modifier.fillMaxWidth(),
            shape = shape,
            colors = colors,
            border = border,
            elevation = elevation,
        ) {
            OrderCardContent(task = task, phones = phones, thumbnail = thumbnail, tone = tone)
        }
    }
}

@Composable
private fun OrderCardContent(
    task: TaskEntity,
    phones: List<TaskPhone>,
    thumbnail: (@Composable () -> Unit)?,
    tone: StatusTone,
) {
    val recipientPhones = phones.filter { it.party == "recipient" }
    val senderPhones = phones.filter { it.party == "sender" }
    Column(
        modifier = Modifier.padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                if (task.pickupAt != null) {
                    Text(
                        text = stringResource(R.string.pickup_at, formatPickup(task.pickupAt)),
                        color = Ink,
                        fontWeight = FontWeight.Bold,
                        fontSize = 18.sp,
                    )
                }
                if (task.timeStart != null) {
                    Text(
                        text = if (task.timeEnd != null) {
                            stringResource(
                                R.string.deliver_range,
                                formatDeliverySlot(task.timeStart, task.timeEnd),
                            )
                        } else {
                            stringResource(
                                R.string.deliver_by,
                                formatDeliverySlot(task.timeStart, task.timeEnd),
                            )
                        },
                        color = Muted,
                        fontSize = 13.sp,
                    )
                }
                Text(
                    text = stringResource(R.string.order_number, task.orderId),
                    color = Ink,
                    fontWeight = FontWeight.Medium,
                )
            }
            Column(
                horizontalAlignment = Alignment.End,
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                StatusChip(task.courierStatus)
                PaidChip(task.isPaid)
            }
        }
        if (thumbnail != null) {
            thumbnail()
        }
        ContactBlock(
            label = stringResource(R.string.recipient),
            name = task.contact,
            phones = recipientPhones,
            tone = tone,
            gift = task.isGift,
        )
        if (task.nickname.isNotBlank()) {
            ContactBlock(
                label = stringResource(R.string.sender),
                name = task.nickname,
                phones = senderPhones,
                tone = tone,
                gift = false,
            )
        }
        if (task.address.isNotBlank()) {
            AddressBlock(
                address = task.address,
                mapUrl = task.mapUrl,
                yandexMapUrl = task.yandexMapUrl,
                tone = tone,
            )
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column {
                Text(text = stringResource(R.string.total), color = Muted, fontSize = 12.sp)
                Text(text = task.totalPrice, color = Ink, fontWeight = FontWeight.Bold, fontSize = 16.sp)
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(text = stringResource(R.string.remaining), color = Muted, fontSize = 12.sp)
                Text(
                    text = task.amountDue,
                    color = if (task.amountDue.toDouble() > 0) Danger else PaidGreen,
                    fontWeight = FontWeight.Bold,
                    fontSize = 16.sp,
                )
            }
        }
    }
}
