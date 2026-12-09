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

    def test_stale_jobs_are_quarantined_until_manual_review_and_retry_is_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            store = StateStore(Path(folder) / "state.db")
            store.create_job("stale-slot", "slot:stale", "scheduled_long_video", {})
            store.claim_job("stale-slot", max_attempts=2)
            store.create_job("other-kind", "other:key", "local_episode", {})
            store.claim_job("other-kind", max_attempts=2)

            before = datetime(2100, 1, 1, tzinfo=timezone.utc)
            self.assertEqual(store.recover_stale_jobs(before, kind="scheduled_long_video"), ["stale-slot"])
            self.assertEqual(store.get_job("stale-slot")["status"], "blocked")
            self.assertEqual(store.get_job("other-kind")["status"], "running")
            with self.assertRaisesRegex(ValueError, "Manual artifact review"):
                store.requeue_blocked_job("stale-slot", operator_confirmed=False, max_attempts=2)
            self.assertTrue(store.requeue_blocked_job("stale-slot", operator_confirmed=True, max_attempts=2))
            self.assertEqual(store.get_job("stale-slot")["status"], "failed")
            self.assertTrue(store.claim_job("stale-slot", max_attempts=2))
            self.assertEqual(store.recover_stale_jobs(before, kind="scheduled_long_video"), ["stale-slot"])
            self.assertFalse(store.requeue_blocked_job("stale-slot", operator_confirmed=True, max_attempts=2))
            self.assertEqual(store.get_job("stale-slot")["status"], "blocked")

    def test_stale_recovery_requires_a_timezone_aware_cutoff(self):
        with tempfile.TemporaryDirectory() as folder:
            store = StateStore(Path(folder) / "state.db")
            with self.assertRaisesRegex(ValueError, "timezone-aware"):
                store.recover_stale_jobs(datetime(2100, 1, 1), kind="scheduled_long_video")


if __name__ == "__main__":
    unittest.main()
