import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ingestion


class PlatformFastModeTests(unittest.TestCase):
    @patch("ingestion.subprocess.run")
    def test_reads_duration_without_downloading_video(self, mocked_run):
        mocked_run.return_value = type("Result", (), {"returncode": 0, "stdout": "3720\n", "stderr": ""})()
        duration = ingestion.platform_video_duration("https://www.youtube.com/watch?v=example")
        self.assertEqual(duration, 3720.0)
        command = mocked_run.call_args.args[0]
        self.assertIn("--skip-download", command)
        self.assertIn("%(duration)s", command)

    @patch("ingestion.subprocess.run")
    def test_audio_download_uses_audio_only_format(self, mocked_run):
        def fake_run(command, **kwargs):
            output_template = command[command.index("--output") + 1]
            output_path = Path(output_template.replace("%(ext)s", "webm"))
            output_path.write_bytes(b"audio")
            return type("Result", (), {"returncode": 0, "stdout": str(output_path) + "\n", "stderr": ""})()
        mocked_run.side_effect = fake_run
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "source-audio"
            result = ingestion.download_platform_audio(
                "https://www.youtube.com/watch?v=example", target, 1024
            )
            self.assertEqual(result.read_bytes(), b"audio")
            command = mocked_run.call_args.args[0]
            self.assertEqual(command[command.index("--format") + 1], "bestaudio")

    @patch("ingestion.subprocess.run")
    def test_video_download_is_limited_to_selected_time_range(self, mocked_run):
        def fake_run(command, **kwargs):
            output_template = command[command.index("--output") + 1]
            output_path = Path(output_template.replace("%(ext)s", "mp4"))
            output_path.write_bytes(b"video-section")
            return type("Result", (), {"returncode": 0, "stdout": str(output_path) + "\n", "stderr": ""})()
        mocked_run.side_effect = fake_run
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "selected-section.mp4"
            result = ingestion.download_platform_section(
                "https://www.youtube.com/watch?v=example", 120.5, 165.5, target, 1024
            )
            self.assertEqual(result.read_bytes(), b"video-section")
            command = mocked_run.call_args.args[0]
            self.assertIn("--download-sections", command)
            self.assertEqual(command[command.index("--download-sections") + 1], "*120.500-165.500")
            self.assertNotEqual(command[command.index("--format") + 1], "bestaudio")

    @patch("ingestion.subprocess.run")
    def test_youtube_player_client_fallback_runs_after_bot_challenge(self, mocked_run):
        mocked_run.side_effect = [
            type("Result", (), {"returncode": 1, "stdout": "", "stderr": "Sign in to confirm you are not a bot"})(),
            type("Result", (), {"returncode": 0, "stdout": "90\n", "stderr": ""})(),
        ]
        duration = ingestion.platform_video_duration("https://www.youtube.com/watch?v=example")
        self.assertEqual(duration, 90.0)
        self.assertEqual(mocked_run.call_count, 2)
        second_command = mocked_run.call_args_list[1].args[0]
        self.assertIn("--extractor-args", second_command)


if __name__ == "__main__":
    unittest.main()
