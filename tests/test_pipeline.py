import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from noorstream.pipeline import ProductionError, ProductionPipeline
from noorstream.research import Claim, QuestionAnswer, Script, Source, SourceKind
from noorstream.scriptwriter import ScriptDraft
from noorstream.state import StateStore


def approved_script():
    source = Source("q1", SourceKind.QURAN, "কুরআন", "https://quran.com/1/1", "1:1", True)
    qa = QuestionAnswer("কেন প্রশ্ন?", "এটি একটি বাংলা উত্তর।", (Claim("একটি দাবি", ("q1",)),))
    return Script("episode-guard-test", "বাংলা ইসলামি প্রশ্নোত্তর", (qa,) * 5, (source,),
                  hook="একটি ভাবনার প্রশ্ন।", intro="আজকের আলোচনা।", conclusion="শেষে একটি কথা।")


class PipelineTests(unittest.TestCase):
    def test_unreviewed_or_untrusted_asset_blocks_before_job_creation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); image = root / "image.jpg"; image.write_bytes(b"image")
            manifest = root / "image.license.json"
            manifest.write_text(json.dumps({"local_file": image.name, "sha256": "unused",
                "source_provider": "Wikimedia Commons", "review_state": "license_metadata_captured_review_pending",
                "may_use_in_video": False}), encoding="utf-8")
            draft = ScriptDraft(approved_script(), "approved", "scholar-1", "2026-12-08T00:00:00Z")
            store = StateStore(root / "state.sqlite3")
            with patch.dict(os.environ, {"APPROVED_SCHOLAR_IDS": "scholar-1", "FOOTAGE_APPROVER_IDS": "reviewer-1"}):
                with self.assertRaisesRegex(ProductionError, "not approved"):
                    ProductionPipeline(store).produce_approved_episode(draft, asset_manifests=[manifest],
                        output_dir=root / "out", subtitle_aligner=object())
            self.assertEqual(store.list_jobs(), [])


if __name__ == "__main__": unittest.main()
