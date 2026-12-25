import os
import unittest
from unittest.mock import patch, Mock

import twitch_official


class TwitchOfficialFallbackTests(unittest.TestCase):
    def test_requires_explicit_authorization(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "not connected"):
                twitch_official._config()

    def test_extracts_vod_id(self):
        self.assertEqual(twitch_official._vod_id("https://www.twitch.tv/videos/2967923651"), "2967923651")

    def test_rejects_non_vod_link(self):
        with self.assertRaisesRegex(RuntimeError, "supports"):
            twitch_official._vod_id("https://www.twitch.tv/somechannel")


if __name__ == "__main__":
    unittest.main()
