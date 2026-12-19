package ge.sweetchill.courier.location

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.IBinder
import android.os.Looper
import androidx.core.app.NotificationCompat
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import ge.sweetchill.courier.CourierApp
import ge.sweetchill.courier.R
import ge.sweetchill.courier.data.api.LocationPoint
import ge.sweetchill.courier.data.db.PendingLocationEntity
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

class LocationService : Service() {
    private val callback = object : LocationCallback() {
        override fun onLocationResult(result: LocationResult) {
            val location = result.lastLocation ?: return
            val app = application as CourierApp
            val recordedAt = Instant.ofEpochMilli(location.time)
                .atOffset(ZoneOffset.UTC)
                .format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)
            app.database.pendingLocations().insert(
                PendingLocationEntity(
                    lat = "%.6f".format(location.latitude),
                    lng = "%.6f".format(location.longitude),
                    accuracyMeters = location.accuracy.toDouble(),
                    recordedAt = recordedAt,
                ),
            )
            flush(app)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        LocationServices.getFusedLocationProviderClient(this).removeLocationUpdates(callback)
        super.onDestroy()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            LocationServices.getFusedLocationProviderClient(this).removeLocationUpdates(callback)
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return START_NOT_STICKY
        }
        startForeground(NOTIFICATION_ID, notification())
        val request = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 20_000L)
            .setMinUpdateIntervalMillis(20_000L)
            .build()
        LocationServices.getFusedLocationProviderClient(this)
            .requestLocationUpdates(request, callback, Looper.getMainLooper())
        return START_STICKY
    }

    private fun flush(app: CourierApp) {
        val pending = app.database.pendingLocations().all()
        if (pending.isEmpty()) {
            return
        }
        app.api.locations(
            pending.map {
                LocationPoint(
                    lat = it.lat,
                    lng = it.lng,
                    accuracyMeters = it.accuracyMeters,
                    recordedAt = it.recordedAt,
                )
            },
        )
        app.database.pendingLocations().deleteIds(pending.map { it.id })
    }

    private fun notification(): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_ID,
                getString(R.string.channel_location),
                NotificationManager.IMPORTANCE_LOW,
            ),
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_launcher)
            .setContentTitle(getString(R.string.location_running))
            .setOngoing(true)
            .build()
    }

    companion object {
        const val ACTION_STOP = "stop"
        const val CHANNEL_ID = "courier_location"
        const val NOTIFICATION_ID = 42

        fun start(context: Context) {
            context.startForegroundService(Intent(context, LocationService::class.java))
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, LocationService::class.java))
        }
    }
}
