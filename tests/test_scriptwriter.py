import json
import os
import unittest
from unittest.mock import patch

from noorstream.scriptwriter import BengaliScriptWriter, ScriptGenerationError, ScriptDraft
from noorstream.research import Source, SourceKind, ResearchError
from noorstream.verification import QuranReference, VerifiedQuranPassage


class FakeCompleter:
    def __init__(self, payload):
        self.payload = payload
        self.prompt = None
    def complete(self, prompt, **kwargs):
        self.prompt = prompt
        return type("Result", (), {"text": json.dumps(self.payload, ensure_ascii=False)})()


def evidence():
    src = Source("qf-1-1-t1", SourceKind.QURAN, "যাচাইকৃত বাংলা অনুবাদ", "https://quran.com/1/1", "1:1", True)
    return [VerifiedQuranPassage(QuranReference(1, 1), "Arabic", "যাচাইকৃত অনুবাদ", 1,
                                 "যাচাইকৃত বাংলা অনুবাদ", src)]


def payload(source_id="qf-1-1-t1"):
    qa = {"question":"কেন এই প্রশ্ন?", "answer":"এটি একটি বাংলা উত্তর।",
          "claims":[{"text":"দাবিটি সরবরাহ করা প্রমাণের সারাংশ।", "source_ids":[source_id]}]}
    return {"title":"ইসলামি জ্ঞান", "hook":"একটি প্রশ্ন ভাবুন।", "intro":"আজকের আলোচনা।",
            "questions":[qa for _ in range(5)], "conclusion":"আল্লাহই সর্বাধিক জ্ঞাত।",
            "disagreement_note":None}


class ScriptWriterTests(unittest.TestCase):
    def test_generated_script_is_citation_limited_and_review_required(self):
        provider = FakeCompleter(payload())
        draft = BengaliScriptWriter(provider).draft("কুরআনের বার্তা", evidence(), script_id="episode-1")
        self.assertEqual(len(draft.script.questions), 5)
        self.assertEqual(draft.status, "review_required")
        self.assertIn("source_text", provider.prompt)
        with self.assertRaisesRegex(ResearchError, "reviewer"):
            draft.require_approved()
        with patch.dict(os.environ, {"APPROVED_SCHOLAR_IDS": "scholar-reviewer-1"}):
            approved = draft.approve("scholar-reviewer-1")
            self.assertEqual(approved.require_approved().id, "episode-1")

    def test_approval_requires_configured_trusted_scholar(self):
        draft = BengaliScriptWriter(FakeCompleter(payload())).draft("বিষয়", evidence(), script_id="e1")
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ResearchError, "allowlist"):
                draft.approve("arbitrary-reviewer")
        forged = ScriptDraft(draft.script, "approved", "arbitrary-reviewer", "2026-12-08T00:00:00Z")
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ResearchError, "currently configured"):
                forged.require_approved()

    def test_unretrieved_source_ids_are_rejected(self):
        with self.assertRaisesRegex(ScriptGenerationError, "outside the retrieved evidence"):
            BengaliScriptWriter(FakeCompleter(payload("invented-id"))).draft("বিষয়", evidence(), script_id="e2")

    def test_insufficient_evidence_does_not_call_provider(self):
        provider = FakeCompleter(payload())
        with self.assertRaisesRegex(ScriptGenerationError, "No retrieved"):
            BengaliScriptWriter(provider).draft("বিষয়", [], script_id="e3")
        self.assertIsNone(provider.prompt)

    def test_invalid_count_is_rejected(self):
        data = payload()
        data["questions"] = data["questions"][:4]
        with self.assertRaisesRegex(ScriptGenerationError, "schema validation"):
            BengaliScriptWriter(FakeCompleter(data)).draft("বিষয়", evidence(), script_id="e4")


if __name__ == "__main__":
    unittest.main()
