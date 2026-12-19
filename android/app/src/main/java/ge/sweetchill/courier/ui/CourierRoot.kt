package ge.sweetchill.courier.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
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
import kotlinx.serialization.json.Json

private val json = Json { ignoreUnknownKeys = true }

private val paymentTypes = listOf(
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

@Composable
fun CourierRoot() {
    val context = LocalContext.current
    val app = context.applicationContext as CourierApp
    var token by remember { mutableStateOf(app.tokenStore.token()) }
    var selectedId by remember { mutableStateOf<Long?>(null) }
    var tasks by remember { mutableStateOf(app.database.tasks().all()) }
    val scope = rememberCoroutineScope()
    val lifecycleOwner = LocalLifecycleOwner.current

    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { }

    fun reload() {
        tasks = app.database.tasks().all()
    }

    fun syncAndReload() {
        scope.launch {
            withContext(Dispatchers.IO) {
                CourierSync.syncNow(context)
            }
            reload()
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
        reload()
    }

    DisposableEffect(lifecycleOwner, token) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME && token != null) {
                syncAndReload()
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
            reload()
        }
    }

    MaterialTheme {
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
                    ReminderScheduler(context).reschedule()
                    token = null
                    selectedId = null
                    tasks = emptyList()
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
                        reload()
                    }
                },
                onDelivered = {
                    scope.launch {
                        withContext(Dispatchers.IO) {
                            app.api.delivered(task.id)
                            CourierSync.syncNow(context)
                        }
                        reload()
                    }
                },
                onPay = { paymentType ->
                    scope.launch {
                        withContext(Dispatchers.IO) {
                            app.api.payment(task.id, paymentType)
                            CourierSync.syncNow(context)
                        }
                        reload()
                    }
                },
            )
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
    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(text = stringResource(R.string.orders_today), style = MaterialTheme.typography.headlineSmall)
            TextButton(onClick = onLogout) {
                Text(text = stringResource(R.string.logout))
            }
        }
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            items(tasks, key = { it.id }) { task ->
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { onOpen(task.id) }
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                ) {
                    Text(
                        text = stringResource(R.string.order_number, task.orderId),
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(text = stringResource(statusLabel(task.courierStatus)))
                    if (task.pickupAt != null) {
                        Text(text = stringResource(R.string.pickup_at, formatPickup(task.pickupAt)))
                    }
                    if (task.deliverBy != null) {
                        Text(text = stringResource(R.string.deliver_by, formatDeliverBy(task.deliverBy)))
                    }
                    Text(text = task.address)
                    Text(text = stringResource(R.string.amount_due, task.amountDue))
                    Text(text = stringResource(if (task.isPaid) R.string.paid else R.string.unpaid))
                }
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
    val context = LocalContext.current
    val items = json.decodeFromString<List<TaskItem>>(task.itemsJson)
    val images = json.decodeFromString<List<TaskImage>>(task.imagesJson)
    val phones = phoneNumbers(task.phonesJson)
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        TextButton(onClick = onBack) {
            Text(text = stringResource(R.string.orders_today))
        }
        Text(
            text = stringResource(R.string.order_number, task.orderId),
            style = MaterialTheme.typography.headlineSmall,
        )
        Text(text = stringResource(statusLabel(task.courierStatus)))
        if (task.pickupAt != null) {
            Text(text = stringResource(R.string.pickup_at, formatPickup(task.pickupAt)))
        }
        if (task.deliverBy != null) {
            Text(text = stringResource(R.string.deliver_by, formatDeliverBy(task.deliverBy)))
        }
        for (image in images) {
            AsyncImage(
                model = image.src,
                contentDescription = null,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(180.dp),
            )
        }
        for (item in items) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(text = item.name)
                Text(text = item.price ?: "")
            }
        }
        Text(text = stringResource(R.string.total_price, task.totalPrice))
        if (task.description.isNotBlank()) {
            Text(text = task.description)
        }
        Text(text = task.contact)
        for (phone in phones) {
            Text(
                text = phone,
                modifier = Modifier.clickable {
                    context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$phone")))
                },
            )
        }
        Text(text = task.address)
        if (task.mapUrl != null) {
            Button(
                onClick = {
                    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(task.mapUrl)))
                },
            ) {
                Text(text = stringResource(R.string.open_map))
            }
        }
        Text(text = stringResource(R.string.amount_due, task.amountDue))
        Text(text = stringResource(if (task.isPaid) R.string.paid else R.string.unpaid))
        if (task.courierStatus == "to_deliver") {
            Button(onClick = onInDelivery, modifier = Modifier.fillMaxWidth()) {
                Text(text = stringResource(R.string.in_delivery))
            }
        }
        if (task.courierStatus == "in_delivery") {
            Button(onClick = onDelivered, modifier = Modifier.fillMaxWidth()) {
                Text(text = stringResource(R.string.delivered))
            }
        }
        if (!task.isPaid) {
            Text(text = stringResource(R.string.pay))
            for ((code, label) in paymentTypes) {
                Button(
                    onClick = { onPay(code) },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(text = stringResource(label))
                }
            }
        }
    }
}
