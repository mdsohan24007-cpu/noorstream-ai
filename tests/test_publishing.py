import unittest
from unittest.mock import Mock

from noorstream.publishing import (PublishResult, PublishingBlocked,
                                   attempt_independently, require_publishing)


class PublishingTests(unittest.TestCase):
    def test_default_guard_blocks_and_both_booleans_are_required(self):
        for enabled, authorized in ((False, False), (True, False), (False, True)):
            with self.subTest(enabled=enabled, authorized=authorized), self.assertRaises(PublishingBlocked):
                require_publishing(enabled, authorized)
        require_publishing(True, True)

    def test_attempts_both_providers_independently_and_redacts_exception(self):
        youtube = Mock(side_effect=RuntimeError("sensitive token response"))
        facebook = Mock(return_value=PublishResult("facebook", "ok"))
        results = attempt_independently({"youtube": youtube, "facebook": facebook})
        youtube.assert_called_once(); facebook.assert_called_once()
        self.assertIsNone(results["youtube"].result)
        self.assertNotIn("sensitive token", results["youtube"].error)
        self.assertEqual(results["facebook"].result.remote_id, "ok")


if __name__ == "__main__": unittest.main()
