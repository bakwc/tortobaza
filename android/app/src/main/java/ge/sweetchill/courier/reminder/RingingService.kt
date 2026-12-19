package ge.sweetchill.courier.reminder

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.RingtoneManager
import android.os.IBinder
import androidx.core.app.NotificationCompat
import ge.sweetchill.courier.CourierApp
import ge.sweetchill.courier.R

class RingingService : Service() {
    private var player: MediaPlayer? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopRinging()
            return START_NOT_STICKY
        }
        val taskIds = intent?.getLongArrayExtra(EXTRA_TASK_IDS)?.toList().orEmpty()
        ringingTaskIds = taskIds
        startForeground(NOTIFICATION_ID, notification(taskIds))
        startPlayer()
        val activity = Intent(this, IncomingCallActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(EXTRA_TASK_IDS, taskIds.toLongArray())
        startActivity(activity)
        return START_STICKY
    }

    override fun onDestroy() {
        stopPlayer()
        ringingTaskIds = emptyList()
        super.onDestroy()
    }

    private fun startPlayer() {
        if (player != null) {
            return
        }
        val uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)
        player = MediaPlayer().apply {
            setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ALARM)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build(),
            )
            setDataSource(this@RingingService, uri)
            isLooping = true
            prepare()
            start()
        }
    }

    private fun stopPlayer() {
        player?.stop()
        player?.release()
        player = null
    }

    private fun stopRinging() {
        stopPlayer()
        ringingTaskIds = emptyList()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun notification(taskIds: List<Long>): Notification {
        ensureChannel()
        val fullScreen = PendingIntent.getActivity(
            this,
            1,
            Intent(this, IncomingCallActivity::class.java)
                .putExtra(EXTRA_TASK_IDS, taskIds.toLongArray()),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val app = applicationContext as CourierApp
        val numbers = taskIds.mapNotNull { app.database.tasks().get(it)?.orderId }
        val text = numbers.joinToString { "№$it" }
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_launcher)
            .setContentTitle(getString(R.string.incoming_call))
            .setContentText(text)
            .setPriority(NotificationCompat.PRIORITY_MAX)
            .setCategory(NotificationCompat.CATEGORY_ALARM)
            .setOngoing(true)
            .setFullScreenIntent(fullScreen, true)
            .build()
    }

    private fun ensureChannel() {
        val manager = getSystemService(NotificationManager::class.java)
        val channel = NotificationChannel(
            CHANNEL_ID,
            getString(R.string.channel_call),
            NotificationManager.IMPORTANCE_HIGH,
        )
        channel.setSound(
            RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM),
            AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build(),
        )
        manager.createNotificationChannel(channel)
    }

    companion object {
        const val EXTRA_TASK_IDS = "task_ids"
        const val ACTION_STOP = "stop"
        const val CHANNEL_ID = "courier_call"
        const val NOTIFICATION_ID = 41
        var ringingTaskIds: List<Long> = emptyList()

        fun start(context: Context, taskIds: List<Long>) {
            val merged = (ringingTaskIds + taskIds).distinct()
            ringingTaskIds = merged
            val intent = Intent(context, RingingService::class.java)
                .putExtra(EXTRA_TASK_IDS, merged.toLongArray())
            context.startForegroundService(intent)
        }

        fun stop(context: Context) {
            ringingTaskIds = emptyList()
            context.stopService(Intent(context, RingingService::class.java))
        }

        fun isRingingUnaccepted(context: Context): Boolean {
            if (ringingTaskIds.isEmpty()) {
                return false
            }
            val app = context.applicationContext as CourierApp
            return ringingTaskIds.any { taskId ->
                val task = app.database.tasks().get(taskId) ?: return@any false
                val pickupAt = task.pickupAtEpochMs ?: return@any false
                val accepted = app.database.acceptedReminders().all()
                    .any { it.taskId == taskId && it.pickupAtEpochMs == pickupAt }
                !accepted && task.courierStatus != "delivered"
            }
        }
    }
}
