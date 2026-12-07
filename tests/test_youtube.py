import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from noorstream.publishing import PublishingBlocked, PublishResult
from noorstream.seo import BengaliMetadata
from noorstream.youtube import YouTubePublisher


class Store:
    def __init__(self): self.values = {}
    def get(self, provider, key): return self.values.get((provider, key))
    def put(self, provider, key, result): self.values[(provider, key)] = result


class YouTubeTests(unittest.TestCase):
    def test_guard_precedes_secret_client_or_store_access(self):
        credential, factory, store = Mock(side_effect=AssertionError("secret resolved")), Mock(), Mock()
        publisher = YouTubePublisher(credential_resolver=credential, client_factory=factory,
                                    idempotency_store=store)
        with self.assertRaises(PublishingBlocked):
            publisher.publish(video_path="not-needed", metadata=None, dedupe_id="x")
        credential.assert_not_called(); factory.assert_not_called(); store.get.assert_not_called()

    def test_authorization_boolean_alone_is_not_enough(self):
        credential = Mock()
        with self.assertRaises(PublishingBlocked):
            YouTubePublisher(credential_resolver=credential, client_factory=Mock(),
                idempotency_store=Store(), enabled=False, owner_authorized=True).publish(
                    video_path="x", metadata=None, dedupe_id="x")
        credential.assert_not_called()

    def test_resumable_insert_metadata_schedule_thumbnail_and_dedupe(self):
        with tempfile.TemporaryDirectory() as temp:
            video, thumb = Path(temp)/"video.mp4", Path(temp)/"thumb.png"
            video.write_bytes(b"video"); thumb.write_bytes(b"thumb")
            request = Mock(); request.execute.return_value = {"id": "remote-1"}
            videos = Mock(); videos.insert.return_value = request
            thumb_req = Mock(); thumbnails = Mock(); thumbnails.set.return_value = thumb_req
            client = Mock(); client.videos.return_value = videos; client.thumbnails.return_value = thumbnails
            store, creds, factory = Store(), Mock(return_value="creds"), Mock(return_value=client)
            media_upload = Mock(side_effect=lambda filename, **kwargs: Mock(filename=filename, **kwargs))
            publisher = YouTubePublisher(credential_resolver=creds, client_factory=factory,
                media_upload_factory=media_upload, idempotency_store=store,
                enabled=True, owner_authorized=True)
            meta = BengaliMetadata("বাংলা শিরোনাম", "বর্ণনা", ("শিক্ষা",))
            scheduled = datetime.now(timezone.utc) + timedelta(days=2)
            result = publisher.publish(video_path=video, thumbnail_path=thumb, metadata=meta,
                                       dedupe_id="stable-1", category_id="22", scheduled_at=scheduled)
            self.assertEqual(result.remote_id, "remote-1")
            args = videos.insert.call_args.kwargs
            self.assertEqual(args["part"], "snippet,status")
            self.assertTrue(args["media_body"].resumable)
            self.assertEqual(args["body"]["snippet"]["tags"], ["শিক্ষা"])
            self.assertEqual(args["body"]["status"]["privacyStatus"], "private")
            self.assertTrue(args["body"]["status"]["publishAt"].endswith("Z"))
            thumbnails.set.assert_called_once()
            again = publisher.publish(video_path=video, metadata=meta, dedupe_id="stable-1")
            self.assertTrue(again.already_published)
            factory.assert_called_once()


if __name__ == "__main__": unittest.main()
