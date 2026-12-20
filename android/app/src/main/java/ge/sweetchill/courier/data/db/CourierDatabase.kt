package ge.sweetchill.courier.data.db

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase

@Database(
    entities = [TaskEntity::class, AcceptedReminderEntity::class, PendingLocationEntity::class],
    version = 2,
    exportSchema = false,
)
abstract class CourierDatabase : RoomDatabase() {
    abstract fun tasks(): TaskDao
    abstract fun acceptedReminders(): AcceptedReminderDao
    abstract fun pendingLocations(): PendingLocationDao

    companion object {
        fun create(context: Context): CourierDatabase {
            return Room.databaseBuilder(context, CourierDatabase::class.java, "courier.db")
                .allowMainThreadQueries()
                .fallbackToDestructiveMigration()
                .build()
        }
    }
}
