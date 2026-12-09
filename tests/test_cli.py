import contextlib
import io
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from noorstream.cli import main
from noorstream.state import StateStore


class StaleJobCliTests(unittest.TestCase):
    def test_cli_quarantines_then_manually_requeues_a_stale_job(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "state.sqlite3"
            store = StateStore(db_path)
            store.create_job("slot-1", "slot:key", "scheduled_long_video", {})
            store.claim_job("slot-1")
            with sqlite3.connect(db_path) as db:
                db.execute("UPDATE jobs SET updated_at=? WHERE job_id=?",
                           ("2000-01-01T00:00:00+00:00", "slot-1"))

            with patch.dict(os.environ, {"STATE_DB": str(db_path)}, clear=True):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.assertEqual(main(["recover-stale", "--kind", "scheduled_long_video",
                                           "--older-than-minutes", "1"]), 0)
                self.assertIn("slot-1", output.getvalue())
                self.assertEqual(store.get_job("slot-1")["status"], "blocked")

                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(["requeue-job", "slot-1", "--confirm-manual-review"]), 0)
                self.assertEqual(store.get_job("slot-1")["status"], "failed")

    def test_cli_requires_manual_review_flag_before_requeue(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                main(["requeue-job", "slot-1"])


if __name__ == "__main__":
    unittest.main()
