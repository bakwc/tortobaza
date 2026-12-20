package ge.sweetchill.courier.data.db

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

@Dao
interface TaskDao {
    @Query("SELECT * FROM tasks ORDER BY pickupAtEpochMs IS NULL, pickupAtEpochMs, id")
    fun all(): List<TaskEntity>

    @Query("SELECT * FROM tasks ORDER BY pickupAtEpochMs IS NULL, pickupAtEpochMs, id")
    fun observeAll(): Flow<List<TaskEntity>>

    @Query("SELECT * FROM tasks WHERE id = :id")
    fun get(id: Long): TaskEntity?

    @Query("DELETE FROM tasks")
    fun clear()

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    fun upsertAll(tasks: List<TaskEntity>)
}

@Dao
interface AcceptedReminderDao {
    @Query("SELECT * FROM accepted_reminders")
    fun all(): List<AcceptedReminderEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    fun insert(row: AcceptedReminderEntity)

    @Query("DELETE FROM accepted_reminders WHERE taskId = :taskId")
    fun deleteForTask(taskId: Long)

    @Query("DELETE FROM accepted_reminders")
    fun clear()
}

@Dao
interface PendingLocationDao {
    @Query("SELECT * FROM pending_locations ORDER BY id")
    fun all(): List<PendingLocationEntity>

    @Insert
    fun insert(row: PendingLocationEntity)

    @Query("DELETE FROM pending_locations WHERE id IN (:ids)")
    fun deleteIds(ids: List<Long>)
}
