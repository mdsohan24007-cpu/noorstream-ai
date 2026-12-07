from datetime import date, datetime, timezone
from pathlib import Path
import tempfile
import unittest

from noorstream.scheduling import DailyScheduler, ScheduleError
from noorstream.state import StateStore


class SchedulingTests(unittest.TestCase):
    def test_plans_three_daily_slots_in_dhaka_timezone(self):
        scheduler = DailyScheduler(target=3, timezone_name="Asia/Dhaka")
        slots = scheduler.plan_day(date(2026, 12, 9))
        self.assertEqual(len(slots), 3)
        self.assertEqual(slots[0].scheduled_at_utc, "2026-12-09T01:00:00+00:00")

    def test_slot_creation_is_idempotent_and_target_range_enforced(self):
        with tempfile.TemporaryDirectory() as folder:
            store = StateStore(Path(folder) / "state.db")
            scheduler = DailyScheduler(target=4, times=DailyScheduler(target=5).times)
            scheduler.enqueue_day(store, date(2026, 12, 9))
            scheduler.enqueue_day(store, date(2026, 12, 9))
            self.assertEqual(len(store.list_jobs(100)), 4)
        with self.assertRaises(ScheduleError):
            DailyScheduler(target=6)

    def test_one_failure_does_not_stop_other_slots_and_attempts_are_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            store = StateStore(Path(folder) / "state.db")
            scheduler = DailyScheduler(target=3)
            slots = scheduler.enqueue_day(store, date(2026, 12, 8))
            now = datetime(2026, 12, 9, tzinfo=timezone.utc)
            def execute(job):
                if job["job_id"] == slots[0].slot_id:
                    raise RuntimeError("private response text must not be logged")
                return {"ok": True}
            outcomes = scheduler.run_due(store, execute, now=now, max_attempts=1)
            self.assertEqual([o.status for o in outcomes], ["failed", "complete", "complete"])
            failed = store.get_job(slots[0].slot_id)
            self.assertNotIn("private response", failed["error"])
            retry = scheduler.run_due(store, execute, now=now, max_attempts=1)
            self.assertEqual(retry, [])
            self.assertEqual(store.get_job(slots[0].slot_id)["attempts"], 1)

    def test_custom_slots_must_be_distinct_and_sufficient(self):
        with self.assertRaises(ScheduleError):
            DailyScheduler(target=3, timezone_name="UTC", times=())
        with self.assertRaises(ScheduleError):
            DailyScheduler(target=3, timezone_name="UTC", times=(DailyScheduler(target=3).times[0],)*3)


if __name__ == "__main__":
    unittest.main()
