import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from noorstream.facebook import FacebookPublisher
from noorstream.publishing import PublishingBlocked
from noorstream.seo import BengaliMetadata


class Store:
    def __init__(self): self.values = {}
    def get(self, provider, key): return self.values.get((provider, key))
    def put(self, provider, key, result): self.values[(provider, key)] = result


class FacebookTests(unittest.TestCase):
    def test_guard_precedes_token_http_or_store_access(self):
        token, post, store = Mock(side_effect=AssertionError("token resolved")), Mock(), Mock()
        publisher = FacebookPublisher(graph_base_url="https://graph.example", graph_version="v-test",
            page_id="page", token_resolver=token, idempotency_store=store, http_post=post)
        with self.assertRaises(PublishingBlocked):
            publisher.publish_video(video_path="not-needed", metadata=None, dedupe_id="x")
        token.assert_not_called(); post.assert_not_called(); store.get.assert_not_called()

    def test_owner_authorization_alone_is_not_enough(self):
        token = Mock()
        with self.assertRaises(PublishingBlocked):
            FacebookPublisher(graph_base_url="https://graph.example", graph_version="v-test",
                page_id="page", token_resolver=token, idempotency_store=Store(),
                owner_authorized=True).publish_video(video_path="x", metadata=None, dedupe_id="x")
        token.assert_not_called()

    def test_multipart_upload_uses_configured_graph_version_and_scheduling(self):
        with tempfile.TemporaryDirectory() as temp:
            video = Path(temp)/"video.mp4"; video.write_bytes(b"clip")
            response = Mock(status_code=200); response.json.return_value = {"id": "fb-1"}
            post, token, store = Mock(return_value=response), Mock(return_value="secret-token"), Store()
            publisher = FacebookPublisher(graph_base_url="https://graph.example", graph_version="v99.1",
                page_id="page123", token_resolver=token, idempotency_store=store, http_post=post,
                enabled=True, owner_authorized=True)
            result = publisher.publish_video(video_path=video,
                metadata=BengaliMetadata("বাংলা শিরোনাম", "বর্ণনা", ("শিক্ষা",)), dedupe_id="d1",
                scheduled_at=datetime.now(timezone.utc)+timedelta(days=1))
            self.assertEqual(result.remote_id, "fb-1")
            args = post.call_args
            self.assertEqual(args.args[0], "https://graph.example/v99.1/page123/videos")
            self.assertEqual(args.kwargs["data"]["access_token"], "secret-token")
            self.assertEqual(args.kwargs["data"]["published"], "false")
            self.assertIn("scheduled_publish_time", args.kwargs["data"])
            self.assertEqual(args.kwargs["files"]["source"][0], "video.mp4")
            self.assertTrue(hasattr(args.kwargs["files"]["source"][1], "read"))
            self.assertTrue(args.kwargs["files"]["source"][1].closed)
            self.assertTrue(publisher.publish_video(video_path=video,
                metadata=BengaliMetadata("বাংলা শিরোনাম", "বর্ণনা", ("শিক্ষা",)), dedupe_id="d1").already_published)
            self.assertEqual(post.call_count, 1)

    def test_graph_version_has_no_default(self):
        publisher = FacebookPublisher(graph_base_url="https://graph.example", graph_version="",
            page_id="page", token_resolver=Mock(), idempotency_store=Store(), enabled=True,
            owner_authorized=True)
        with tempfile.TemporaryDirectory() as temp:
            video = Path(temp)/"x"; video.write_bytes(b"x")
            with self.assertRaisesRegex(ValueError, "graph_version"):
                publisher.publish_video(video_path=video,
                    metadata=BengaliMetadata("বাংলা", "বর্ণনা", ("ট্যাগ",)), dedupe_id="x")

    def test_reel_uses_three_phase_upload_and_idempotency(self):
        with tempfile.TemporaryDirectory() as temp:
            video = Path(temp)/"short.mp4"; video.write_bytes(b"vertical-clip")
            start, upload, finish = Mock(status_code=200), Mock(status_code=200), Mock(status_code=200)
            start.json.return_value = {"video_id": "reel-42", "upload_url": "https://rupload.facebook.com/video-upload/reel-42"}
            upload.json.return_value = {"success": True}; finish.json.return_value = {"success": True}
            post, token, store = Mock(side_effect=[start, upload, finish]), Mock(return_value="page-secret"), Store()
            publisher = FacebookPublisher(graph_base_url="https://graph.facebook.com", graph_version="v27.0",
                page_id="page1", token_resolver=token, idempotency_store=store, http_post=post,
                enabled=True, owner_authorized=True)
            metadata = BengaliMetadata("বাংলা শিরোনাম", "বাংলা বর্ণনা", ("ইসলাম",))
            result = publisher.publish_reel(video_path=video, metadata=metadata, dedupe_id="clip-1")
            self.assertEqual(result.remote_id, "reel-42")
            self.assertEqual(post.call_count, 3)
            self.assertEqual(post.call_args_list[0].kwargs["json"]["upload_phase"], "start")
            upload_call = post.call_args_list[1]
            self.assertEqual(upload_call.args[0], "https://rupload.facebook.com/video-upload/reel-42")
            self.assertEqual(upload_call.kwargs["headers"]["offset"], "0")
            self.assertEqual(upload_call.kwargs["headers"]["file_size"], str(video.stat().st_size))
            self.assertTrue(upload_call.kwargs["data"].closed)
            self.assertEqual(post.call_args_list[2].kwargs["data"]["video_state"], "PUBLISHED")
            again = publisher.publish_reel(video_path=video, metadata=metadata, dedupe_id="clip-1")
            self.assertTrue(again.already_published)
            self.assertEqual(post.call_count, 3)

    def test_reel_guard_and_upload_host_validation(self):
        with self.assertRaises(PublishingBlocked):
            FacebookPublisher(graph_base_url="https://graph.facebook.com", graph_version="v27.0",
                page_id="page", token_resolver=Mock(side_effect=AssertionError()), idempotency_store=Store()
            ).publish_reel(video_path="unused", metadata=None, dedupe_id="x")
        with tempfile.TemporaryDirectory() as temp:
            video = Path(temp)/"short.mp4"; video.write_bytes(b"clip")
            start = Mock(status_code=200); start.json.return_value = {"video_id":"bad", "upload_url":"https://evil.example/video"}
            post, token = Mock(return_value=start), Mock(return_value="secret")
            publisher = FacebookPublisher(graph_base_url="https://graph.facebook.com", graph_version="v27.0",
                page_id="page", token_resolver=token, idempotency_store=Store(), http_post=post,
                enabled=True, owner_authorized=True)
            with self.assertRaisesRegex(Exception, "untrusted Reels upload host"):
                publisher.publish_reel(video_path=video,
                    metadata=BengaliMetadata("বাংলা", "বর্ণনা", ("ট্যাগ",)), dedupe_id="x")
            self.assertEqual(post.call_count, 1)


if __name__ == "__main__": unittest.main()
