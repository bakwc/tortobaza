package ge.sweetchill.courier.reminder

import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import ge.sweetchill.courier.CourierApp
import ge.sweetchill.courier.R

class IncomingCallActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 27) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        }
        val taskIds = intent.getLongArrayExtra(RingingService.EXTRA_TASK_IDS)?.toList().orEmpty()
        val app = application as CourierApp
        val tasks = taskIds.mapNotNull { app.database.tasks().get(it) }
        setContent {
            MaterialTheme {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(24.dp),
                    verticalArrangement = Arrangement.spacedBy(16.dp),
                ) {
                    Text(
                        text = stringResource(R.string.incoming_call),
                        style = MaterialTheme.typography.headlineMedium,
                    )
                    for (task in tasks) {
                        Text(
                            text = stringResource(R.string.order_number, task.orderId),
                            style = MaterialTheme.typography.titleLarge,
                        )
                        Text(text = task.address)
                        if (task.pickupAt != null) {
                            Text(text = task.pickupAt)
                        }
                    }
                    Button(
                        onClick = {
                            ReminderScheduler(this@IncomingCallActivity).accept(taskIds)
                            finish()
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(text = stringResource(R.string.accept))
                    }
                }
            }
        }
    }
}
