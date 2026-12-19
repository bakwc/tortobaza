package ge.sweetchill.courier.reminder

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ReminderPlannerTest {
    private val pickup = 1_700_000_000_000L
    private val lead = REMINDER_LEAD_MS

    @Test
    fun schedulesThirtyMinutesBeforePickup() {
        val plan = planReminders(
            nowEpochMs = pickup - lead - 1,
            tasks = listOf(ReminderTask(1, pickup, "to_deliver")),
            accepted = emptySet(),
            knownTaskIds = emptySet(),
        )
        assertEquals(listOf(ScheduledReminder(1, pickup - lead)), plan.schedule)
        assertTrue(plan.ringNowTaskIds.isEmpty())
    }

    @Test
    fun ringsImmediatelyWhenLeadAlreadyPassed() {
        val plan = planReminders(
            nowEpochMs = pickup - lead,
            tasks = listOf(ReminderTask(1, pickup, "waiting")),
            accepted = emptySet(),
            knownTaskIds = emptySet(),
        )
        assertEquals(listOf(1L), plan.ringNowTaskIds)
        assertTrue(plan.schedule.isEmpty())
    }

    @Test
    fun acceptStopsReminderForSamePickup() {
        val accepted = setOf(AcceptedReminder(1, pickup))
        val plan = planReminders(
            nowEpochMs = pickup - lead,
            tasks = listOf(ReminderTask(1, pickup, "to_deliver")),
            accepted = accepted,
            knownTaskIds = setOf(1),
        )
        assertTrue(plan.schedule.isEmpty())
        assertTrue(plan.ringNowTaskIds.isEmpty())
        assertEquals(listOf(1L), plan.cancelTaskIds)
        assertFalse(needsReminder(ReminderTask(1, pickup, "to_deliver"), accepted))
    }

    @Test
    fun pickupChangeRequiresAcceptAgain() {
        val accepted = setOf(AcceptedReminder(1, pickup))
        val newPickup = pickup + 3_600_000L
        val plan = planReminders(
            nowEpochMs = newPickup - lead - 1,
            tasks = listOf(ReminderTask(1, newPickup, "to_deliver")),
            accepted = accepted,
            knownTaskIds = setOf(1),
        )
        assertEquals(listOf(ScheduledReminder(1, newPickup - lead)), plan.schedule)
        assertTrue(needsReminder(ReminderTask(1, newPickup, "to_deliver"), accepted))
    }

    @Test
    fun deliveredCancelsReminder() {
        val plan = planReminders(
            nowEpochMs = pickup - lead,
            tasks = listOf(ReminderTask(1, pickup, "delivered")),
            accepted = emptySet(),
            knownTaskIds = setOf(1),
        )
        assertTrue(plan.ringNowTaskIds.isEmpty())
        assertEquals(listOf(1L), plan.cancelTaskIds)
    }

    @Test
    fun missingTaskCancelsReminder() {
        val plan = planReminders(
            nowEpochMs = pickup - lead,
            tasks = emptyList(),
            accepted = emptySet(),
            knownTaskIds = setOf(1),
        )
        assertEquals(listOf(1L), plan.cancelTaskIds)
    }
}
