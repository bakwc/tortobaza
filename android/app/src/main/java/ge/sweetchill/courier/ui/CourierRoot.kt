package ge.sweetchill.courier.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import coil.compose.AsyncImage
import com.google.firebase.messaging.FirebaseMessaging
import ge.sweetchill.courier.BuildConfig
import ge.sweetchill.courier.CourierApp
import ge.sweetchill.courier.R
import ge.sweetchill.courier.data.api.TaskImage
import ge.sweetchill.courier.data.api.TaskItem
import ge.sweetchill.courier.data.db.TaskEntity
import ge.sweetchill.courier.location.LocationService
import ge.sweetchill.courier.reminder.ReminderScheduler
import ge.sweetchill.courier.sync.CourierSync
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json

private val json = Json { ignoreUnknownKeys = true }

@Composable
fun CourierRoot() {
    val context = LocalContext.current
    val app = context.applicationContext as CourierApp
    var token by remember { mutableStateOf(app.tokenStore.token()) }
    var selectedId by remember { mutableStateOf<Long?>(null) }
    val tasks by remember { app.database.tasks().observeAll() }.collectAsState(
        initial = remember { app.database.tasks().all() },
    )
    val scope = rememberCoroutineScope()
    val lifecycleOwner = LocalLifecycleOwner.current

    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { }

    fun syncNow() {
        scope.launch {
            withContext(Dispatchers.IO) {
                CourierSync.syncNow(context)
            }
        }
    }

    LaunchedEffect(token) {
        if (token == null) {
            return@LaunchedEffect
        }
        val needed = mutableListOf(
            Manifest.permission.ACCESS_FINE_LOCATION,
            Manifest.permission.ACCESS_COARSE_LOCATION,
        )
        if (Build.VERSION.SDK_INT >= 33) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        if (Build.VERSION.SDK_INT >= 29) {
            needed.add(Manifest.permission.ACCESS_BACKGROUND_LOCATION)
        }
        val missing = needed.filter {
            ContextCompat.checkSelfPermission(context, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            permissionLauncher.launch(missing.toTypedArray())
        }
        val power = context.getSystemService(PowerManager::class.java)
        if (!power.isIgnoringBatteryOptimizations(context.packageName)) {
            context.startActivity(
                Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS)
                    .setData(Uri.parse("package:${context.packageName}"))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
        }
        LocationService.start(context)
        withContext(Dispatchers.IO) {
            val fcm = FirebaseMessaging.getInstance().token.await()
            app.api.updateDevice(fcm, BuildConfig.VERSION_NAME)
            CourierSync.syncNow(context)
        }
    }

    DisposableEffect(lifecycleOwner, token) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME && token != null) {
                syncNow()
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    LaunchedEffect(token) {
        if (token == null) {
            return@LaunchedEffect
        }
        while (true) {
            delay(30_000)
            withContext(Dispatchers.IO) {
                CourierSync.syncNow(context)
            }
        }
    }

    CourierTheme {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(CreamSoft),
        ) {
            if (token == null) {
                LoginScreen(
                    onLoggedIn = { newToken ->
                        app.tokenStore.save(newToken)
                        token = newToken
                    },
                )
            } else if (selectedId == null) {
                TaskListScreen(
                    tasks = tasks,
                    onOpen = { selectedId = it },
                    onLogout = {
                        LocationService.stop(context)
                        app.tokenStore.clear()
                        app.database.tasks().clear()
                        app.database.acceptedReminders().clear()
                        CourierSync.clearLastSyncedDate(context)
                        ReminderScheduler(context).reschedule()
                        token = null
                        selectedId = null
                    },
                )
            } else {
                val task = tasks.first { it.id == selectedId }
                TaskDetailScreen(
                    task = task,
                    onBack = { selectedId = null },
                    onInDelivery = {
                        scope.launch {
                            withContext(Dispatchers.IO) {
                                app.api.inDelivery(task.id)
                                CourierSync.syncNow(context)
                            }
                        }
                    },
                    onDelivered = {
                        scope.launch {
                            withContext(Dispatchers.IO) {
                                app.api.delivered(task.id)
                                CourierSync.syncNow(context)
                            }
                        }
                    },
                    onPay = { paymentType ->
                        scope.launch {
                            withContext(Dispatchers.IO) {
                                app.api.payment(task.id, paymentType)
                                CourierSync.syncNow(context)
                            }
                        }
                    },
                )
            }
        }
    }
}

@Composable
private fun LoginScreen(onLoggedIn: (String) -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as CourierApp
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var failed by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(text = stringResource(R.string.login_title), style = MaterialTheme.typography.headlineMedium)
        OutlinedTextField(
            value = username,
            onValueChange = { username = it },
            label = { Text(stringResource(R.string.username)) },
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = password,
            onValueChange = { password = it },
            label = { Text(stringResource(R.string.password)) },
            visualTransformation = PasswordVisualTransformation(),
            modifier = Modifier.fillMaxWidth(),
        )
        if (failed) {
            Text(text = stringResource(R.string.login_failed), color = MaterialTheme.colorScheme.error)
        }
        Button(
            onClick = {
                scope.launch {
                    val response = withContext(Dispatchers.IO) {
                        app.api.login(username, password)
                    }
                    if (response == null) {
                        failed = true
                    } else {
                        failed = false
                        onLoggedIn(response.token)
                    }
                }
            },
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text(text = stringResource(R.string.login_action))
        }
    }
}

@Composable
private fun TaskListScreen(
    tasks: List<TaskEntity>,
    onOpen: (Long) -> Unit,
    onLogout: () -> Unit,
) {
    var menuOpen by remember { mutableStateOf(false) }
    var nowEpochMs by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(15_000)
            nowEpochMs = System.currentTimeMillis()
        }
    }
    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 12.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = stringResource(R.string.orders_today),
                color = Ink,
                style = MaterialTheme.typography.headlineSmall,
            )
            Box {
                IconButton(onClick = { menuOpen = true }) {
                    Icon(
                        imageVector = Icons.Filled.MoreVert,
                        contentDescription = stringResource(R.string.menu),
                        tint = Ink,
                    )
                }
                DropdownMenu(
                    expanded = menuOpen,
                    onDismissRequest = { menuOpen = false },
                ) {
                    DropdownMenuItem(
                        text = { Text(text = stringResource(R.string.logout), color = Ink) },
                        onClick = {
                            menuOpen = false
                            onLogout()
                        },
                    )
                }
            }
        }
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            contentPadding = PaddingValues(
                start = 16.dp,
                end = 16.dp,
                bottom = 24.dp,
            ),
        ) {
            items(tasks, key = { it.id }) { task ->
                OrderListCard(
                    task = task,
                    nowEpochMs = nowEpochMs,
                    onOpen = { onOpen(task.id) },
                )
            }
        }
    }
}

@Composable
private fun TaskDetailScreen(
    task: TaskEntity,
    onBack: () -> Unit,
    onInDelivery: () -> Unit,
    onDelivered: () -> Unit,
    onPay: (String) -> Unit,
) {
    val items = json.decodeFromString<List<TaskItem>>(task.itemsJson)
    val images = json.decodeFromString<List<TaskImage>>(task.imagesJson)
    val phones = parsePhones(task.phonesJson)
    val tone = statusTone(task.courierStatus)
    var paymentOpen by remember { mutableStateOf(false) }
    BackHandler {
        if (paymentOpen) {
            paymentOpen = false
        } else {
            onBack()
        }
    }
    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 4.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack) {
                Icon(
                    imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = stringResource(R.string.back),
                    tint = Ink,
                )
            }
            Text(
                text = stringResource(R.string.order_number, task.orderId),
                color = Ink,
                style = MaterialTheme.typography.headlineSmall,
            )
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(start = 16.dp, end = 16.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            OrderCard(
                task = task,
                phones = phones,
                onOpen = null,
                thumbnail = null,
            )
            for (image in images) {
                AsyncImage(
                    model = image.src,
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(220.dp)
                        .clip(RoundedCornerShape(20.dp)),
                )
            }
            if (items.isNotEmpty()) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(16.dp))
                        .background(tone.panel)
                        .padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text(
                        text = stringResource(R.string.items).uppercase(),
                        color = Ink.copy(alpha = 0.6f),
                        fontSize = 10.sp,
                        fontWeight = FontWeight.SemiBold,
                        letterSpacing = 0.8.sp,
                    )
                    for (item in items) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(text = item.name, color = Ink, modifier = Modifier.weight(1f))
                            Text(text = item.price ?: "", color = Ink, fontWeight = FontWeight.Medium)
                        }
                    }
                }
            }
            if (task.description.isNotBlank()) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(16.dp))
                        .background(tone.panel)
                        .padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Text(
                        text = stringResource(R.string.comment).uppercase(),
                        color = Ink.copy(alpha = 0.6f),
                        fontSize = 10.sp,
                        fontWeight = FontWeight.SemiBold,
                        letterSpacing = 0.8.sp,
                    )
                    Text(text = task.description, color = Ink)
                }
            }
            PaymentGrid(task = task, tone = tone)
            if (task.courierStatus == "to_deliver") {
                Button(
                    onClick = onInDelivery,
                    modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(containerColor = Brand, contentColor = BrandForeground),
                ) {
                    Text(text = stringResource(R.string.in_delivery))
                }
            }
            if (task.courierStatus == "in_delivery") {
                Button(
                    onClick = onDelivered,
                    modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(containerColor = Brand, contentColor = BrandForeground),
                ) {
                    Text(text = stringResource(R.string.delivered))
                }
            }
            if (!task.isPaid) {
                OutlinedButton(
                    onClick = { paymentOpen = true },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(text = stringResource(R.string.pay), color = Brand)
                }
            }
        }
    }
    if (paymentOpen) {
        PaymentDialog(
            paymentType = task.paymentType,
            onDismiss = { paymentOpen = false },
            onConfirm = { paymentType ->
                paymentOpen = false
                onPay(paymentType)
            },
        )
    }
}

@Composable
private fun PaymentGrid(task: TaskEntity, tone: StatusTone) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(tone.panel)
            .padding(12.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(text = stringResource(R.string.total), color = Muted, fontSize = 12.sp)
            Text(text = task.totalPrice, color = Ink, fontWeight = FontWeight.Bold, fontSize = 16.sp)
        }
        Column(modifier = Modifier.weight(1f)) {
            Text(text = stringResource(R.string.remaining), color = Muted, fontSize = 12.sp)
            Text(
                text = task.amountDue,
                color = if (task.amountDue.toDouble() > 0) Danger else PaidGreen,
                fontWeight = FontWeight.Bold,
                fontSize = 16.sp,
            )
        }
        Column(modifier = Modifier.weight(1f)) {
            Text(text = stringResource(R.string.payment_method), color = Muted, fontSize = 12.sp)
            Text(
                text = stringResource(paymentTypeLabel(task.paymentType)),
                color = Ink,
                fontWeight = FontWeight.SemiBold,
            )
        }
    }
}

@Composable
private fun PaymentDialog(
    paymentType: String,
    onDismiss: () -> Unit,
    onConfirm: (String) -> Unit,
) {
    var selected by remember {
        mutableStateOf(
            if (paymentTypes.any { it.first == paymentType }) paymentType else paymentTypes[0].first,
        )
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(text = stringResource(R.string.payment_method), color = Ink) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                paymentTypes.chunked(2).forEach { row ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        row.forEach { (code, label) ->
                            val active = selected == code
                            Row(
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(16.dp))
                                    .border(
                                        width = 1.dp,
                                        color = if (active) Brand else Line,
                                        shape = RoundedCornerShape(16.dp),
                                    )
                                    .background(if (active) Cream else CreamSoft)
                                    .clickable { selected = code }
                                    .padding(horizontal = 8.dp, vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                RadioButton(selected = active, onClick = { selected = code })
                                Text(
                                    text = stringResource(label),
                                    color = Ink,
                                    fontWeight = FontWeight.Medium,
                                    fontSize = 13.sp,
                                )
                            }
                        }
                        if (row.size == 1) {
                            Column(modifier = Modifier.weight(1f)) {}
                        }
                    }
                }
            }
        },
        confirmButton = {
            Button(
                onClick = { onConfirm(selected) },
                colors = ButtonDefaults.buttonColors(containerColor = Brand, contentColor = BrandForeground),
            ) {
                Text(text = stringResource(R.string.mark_paid))
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text(text = stringResource(R.string.cancel), color = Ink)
            }
        },
        containerColor = CreamSoft,
    )
}
