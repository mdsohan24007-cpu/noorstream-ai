import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from noorstream.config import Settings
from noorstream.pipeline import DuplicateContentError, ProductionPipeline
from noorstream.providers import Provider, ProviderError, ProviderManager
from noorstream.research import Claim, QuestionAnswer, Script, Source, SourceKind
from noorstream.state import StateStore
from noorstream.publishing import PublishResult


def script():
    source = Source("s1", SourceKind.QURAN, "কুরআন", "https://example.org/q", "সূরা ১:১", True)
    qa = QuestionAnswer("প্রশ্ন?", "উত্তর।", (Claim("দাবি", ("s1",)),))
    return Script("episode-1", "ইসলামি প্রশ্নোত্তর", (qa,) * 5, (source,))


class CoreTests(unittest.TestCase):
    def test_settings_default_to_no_publishing(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(Settings.from_env().publishing_enabled)

    def test_publishing_requires_explicit_authorization(self):
        with patch.dict(os.environ, {"PUBLISHING_ENABLED": "true"}, clear=True):
            with self.assertRaisesRegex(ValueError, "authorization"):
                Settings.from_env()

    def test_daily_target_is_bounded(self):
        with patch.dict(os.environ, {"DAILY_LONG_VIDEO_TARGET": "8"}, clear=True):
            with self.assertRaisesRegex(ValueError, "between 3 and 5"):
                Settings.from_env()

    def test_checkpoint_persists_and_duplicate_is_prevented(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StateStore(Path(temp) / "state.sqlite3")
            pipeline = ProductionPipeline(store)
            self.assertEqual(pipeline.accept_script(script()), "episode-1")
            with self.assertRaises(DuplicateContentError):
                pipeline.accept_script(script())
            item = store.get_job("episode-1")
            self.assertEqual(item["stage"], "research_verified")
            self.assertEqual(item["output"]["research_gate"], "passed")

    def test_published_idempotency_record_persists_and_rejects_conflict(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "state.sqlite3"
            StateStore(path).put("youtube", "episode-1", PublishResult("youtube", "remote-1", "https://youtube.example/v"))
            fresh = StateStore(path)
            self.assertEqual(fresh.get("youtube", "episode-1").remote_id, "remote-1")
            with self.assertRaisesRegex(ValueError, "Conflicting publication"):
                fresh.put("youtube", "episode-1", PublishResult("youtube", "remote-2"))

    def test_provider_falls_back_to_next_key_and_redacts_secret(self):
        calls = []
        secret = "do-not-print-this"
        def request(base, model, key, prompt, timeout):
            calls.append(key)
            if key == secret:
                raise RuntimeError("temporary connection fault")
            return "বাংলা উত্তর"
        providers = (Provider("p", "https://provider.example/v1", "model", ("KEY1", "KEY2")),)
        with patch.dict(os.environ, {"KEY1": secret, "KEY2": "second-key"}, clear=True):
            manager = ProviderManager(providers, request_fn=request, sleep_fn=lambda _: None)
            result = manager.complete("prompt", max_retries=0)
        self.assertEqual(result.text, "বাংলা উত্তর")
        self.assertEqual(calls, [secret, "second-key"])

    def test_provider_errors_do_not_include_secrets(self):
        secret = "not-for-logs"
        def fail(*args):
            raise RuntimeError(secret)
        provider = Provider("p", "https://provider.example/v1", "model", ("KEY1",))
        with patch.dict(os.environ, {"KEY1": secret}, clear=True):
            with self.assertRaises(ProviderError) as caught:
                ProviderManager((provider,), request_fn=fail, sleep_fn=lambda _: None).complete("prompt", max_retries=0)
        self.assertNotIn(secret, str(caught.exception))

    def test_no_configured_keys_fails_closed(self):
        provider = Provider("p", "https://provider.example/v1", "model", ("MISSING",))
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ProviderError, "No configured"):
                ProviderManager((provider,)).complete("prompt")


if __name__ == "__main__":
    unittest.main()
