import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from noorstream.footage import CommonsAsset, FootageError, WikimediaCommonsClient, approve_commons_asset


class Response:
    def __init__(self, data, url="https://upload.wikimedia.org/wikipedia/commons/a/a1/test.jpg"):
        self.data = data
        self.offset = 0
        self.headers = type("Headers", (), {"get_content_type": lambda self: "image/jpeg"})()
        self.url = url
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def geturl(self): return self.url
    def read(self, size=-1):
        if self.offset >= len(self.data): return b""
        chunk = self.data[self.offset:self.offset+size]
        self.offset += len(chunk)
        return chunk


def page(title, license_name):
    return {"title": title, "imageinfo": [{"url":"https://upload.wikimedia.org/wikipedia/commons/a/a1/test.jpg",
            "mime":"image/jpeg", "size": 123, "extmetadata": {
                "LicenseShortName":{"value":license_name}, "LicenseUrl":{"value":"https://creativecommons.org/licenses/by-sa/4.0/"},
                "Artist":{"value":"<a>Creator A</a>"}, "AttributionRequired":{"value":"true"}}}]}


class FootageTests(unittest.TestCase):
    def test_search_keeps_allowed_license_and_excludes_nc_unknown(self):
        def request(url, headers, timeout):
            return json.dumps({"query":{"pages":[page("File:ok.jpg","CC BY-SA 4.0"),
                page("File:nc.jpg","CC BY-NC 4.0"), page("File:unknown.jpg", "Unknown")]} }).encode()
        assets = WikimediaCommonsClient(request_fn=request).search("mosque", limit=3)
        self.assertEqual(len(assets), 1)
        self.assertEqual(assets[0].artist, "Creator A")
        self.assertIn("CC BY-SA 4.0", assets[0].attribution)

    def test_download_creates_license_manifest_and_is_idempotent(self):
        asset = CommonsAsset("File:test.jpg", "https://commons.wikimedia.org/wiki/File:test.jpg",
            "https://upload.wikimedia.org/wikipedia/commons/a/a1/test.jpg", "CC BY-SA 4.0",
            "https://creativecommons.org/licenses/by-sa/4.0/", "Creator", "Creator; CC BY-SA 4.0", "image/jpeg", 4)
        client = WikimediaCommonsClient()
        with tempfile.TemporaryDirectory() as directory, patch("noorstream.footage.urlopen", return_value=Response(b"JPEG")) as open_fn:
            first = client.download(asset, directory)
            second = client.download(asset, directory)
            self.assertEqual(first.path, second.path)
            self.assertTrue(first.manifest_path.is_file())
            record = json.loads(first.manifest_path.read_text())
            self.assertEqual(record["review_state"], "license_metadata_captured_review_pending")
            self.assertFalse(record["may_use_in_video"])
            self.assertEqual(open_fn.call_count, 1)

    def test_rejects_nc_download_even_if_constructed_by_caller(self):
        asset = CommonsAsset("File:x.jpg", "https://commons.wikimedia.org/wiki/File:x.jpg",
            "https://upload.wikimedia.org/wikipedia/commons/x.jpg", "CC BY-NC 4.0",
            "https://creativecommons.org/licenses/by-nc/4.0/", "", "", "image/jpeg", None)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FootageError, "license"):
                WikimediaCommonsClient().download(asset, directory)

    def test_rejects_untrusted_download_host(self):
        asset = CommonsAsset("File:x.jpg", "https://commons.wikimedia.org/wiki/File:x.jpg",
            "https://example.net/x.jpg", "Public domain", "https://example.net/license", "", "", "image/jpeg", None)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FootageError, "allowed Wikimedia"):
                WikimediaCommonsClient().download(asset, directory)

    def test_asset_approval_requires_allowlisted_reviewer_and_intact_checksum(self):
        asset = CommonsAsset("File:test.jpg", "https://commons.wikimedia.org/wiki/File:test.jpg",
            "https://upload.wikimedia.org/wikipedia/commons/a/a1/test.jpg", "CC BY-SA 4.0",
            "https://creativecommons.org/licenses/by-sa/4.0/", "Creator", "Creator; CC BY-SA 4.0", "image/jpeg", 4)
        with tempfile.TemporaryDirectory() as directory, patch("noorstream.footage.urlopen", return_value=Response(b"JPEG")):
            downloaded = WikimediaCommonsClient().download(asset, directory)
            with patch.dict("os.environ", {}, clear=True):
                with self.assertRaisesRegex(FootageError, "allowlist"):
                    approve_commons_asset(downloaded.manifest_path, reviewer_id="reviewer", review_note="illustrative")
            with patch.dict("os.environ", {"FOOTAGE_APPROVER_IDS": "reviewer"}):
                approve_commons_asset(downloaded.manifest_path, reviewer_id="reviewer", review_note="CC BY-SA checked; used illustratively")
                record = json.loads(downloaded.manifest_path.read_text())
                self.assertTrue(record["may_use_in_video"])
                self.assertEqual(record["review_state"], "approved_for_video")
                downloaded.path.write_bytes(b"changed")
                with self.assertRaisesRegex(FootageError, "checksum"):
                    approve_commons_asset(downloaded.manifest_path, reviewer_id="reviewer", review_note="recheck")


if __name__ == "__main__":
    unittest.main()
