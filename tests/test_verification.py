import json
import os
import unittest
from unittest.mock import patch

from noorstream.verification import QuranFoundationClient, SunnahClient, VerificationError


class VerificationTests(unittest.TestCase):
    def test_quran_reference_parse_is_strict(self):
        self.assertEqual(QuranFoundationClient(env="prelive").env, "prelive")
        with self.assertRaises(ValueError):
            from noorstream.verification import QuranReference
            QuranReference.parse("2/255")

    def test_quran_ayah_is_matched_to_requested_translation_and_token_cached(self):
        calls = []
        def request(url, headers, body, timeout):
            calls.append((url, headers, body))
            if url.endswith("/oauth2/token"):
                return json.dumps({"access_token": "mock-token", "expires_in": 3600}).encode()
            return json.dumps({"verse": {"verse_key": "2:255", "text_uthmani": "نص عربي",
                "translations": [{"resource_id": 45, "language_name": "Bengali", "text": "বাংলা অনুবাদ"}]}}).encode()
        with patch.dict(os.environ, {"QF_CLIENT_ID": "client", "QF_CLIENT_SECRET": "secret"}, clear=True):
            client = QuranFoundationClient(request_fn=request)
            passage = client.fetch_ayah("2:255", translation_id=45, translation_name="Reviewed Bangla translation")
            again = client.fetch_ayah("2:255", translation_id=45, translation_name="Reviewed Bangla translation")
        self.assertEqual(passage.translation_text, "বাংলা অনুবাদ")
        self.assertEqual(again.source.id, passage.source.id)
        self.assertTrue(passage.source.verified)
        self.assertEqual(sum(url.endswith("/oauth2/token") for url, _, _ in calls), 1)
        verse_call = next(row for row in calls if "/verses/by_key/" in row[0])
        self.assertEqual(verse_call[1]["x-client-id"], "client")
        self.assertEqual(verse_call[1]["x-auth-token"], "mock-token")

    def test_quran_wrong_translation_language_is_held(self):
        def request(url, headers, body, timeout):
            if url.endswith("/oauth2/token"):
                return b'{"access_token":"x","expires_in":3600}'
            return b'{"verse":{"verse_key":"1:1","text_uthmani":"x","translations":[{"resource_id":7,"language_name":"English","text":"x"}]}}'
        with patch.dict(os.environ, {"QF_CLIENT_ID": "c", "QF_CLIENT_SECRET": "s"}, clear=True):
            with self.assertRaisesRegex(VerificationError, "not in the expected language"):
                QuranFoundationClient(request_fn=request).fetch_ayah("1:1", translation_id=7, translation_name="Wrong language")

    def test_sunnah_api_exact_ref_and_grades(self):
        captured = {}
        def request(url, headers, timeout):
            captured.update(url=url, headers=headers)
            return json.dumps({"collection":"bukhari","hadithNumber":"1","hadith":[
                {"lang":"en","body":"A hadith translation","grades":[{"graded_by":"Scholar A","grade":"Sahih"}]},
                {"lang":"ar","body":"نص","grades":[]}]}).encode()
        with patch.dict(os.environ, {"SUNNAH_API_KEY": "private-key"}, clear=True):
            item = SunnahClient(request_fn=request).fetch_hadith("bukhari", "1")
        self.assertTrue(item.source.verified)
        self.assertIn("Sahih", item.source.grading)
        self.assertEqual(item.source.locator, "bukhari 1")
        self.assertEqual(captured["headers"]["X-API-Key"], "private-key")
        self.assertTrue(captured["url"].endswith("/collections/bukhari/hadiths/1"))

    def test_sunnah_missing_grade_holds_record(self):
        def request(*args):
            return b'{"collection":"bukhari","hadithNumber":"1","hadith":[{"lang":"en","body":"text","grades":[]}]}'
        with patch.dict(os.environ, {"SUNNAH_API_KEY": "key"}, clear=True):
            with self.assertRaisesRegex(VerificationError, "no authenticity grading"):
                SunnahClient(request_fn=request).fetch_hadith("bukhari", "1")

    def test_no_key_fails_without_network(self):
        def request(*args):
            self.fail("network request must not occur without API key")
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "SUNNAH_API_KEY"):
                SunnahClient(request_fn=request).fetch_hadith("bukhari", "1")


if __name__ == "__main__":
    unittest.main()
