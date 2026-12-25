import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from visual_analysis import _normalize, analyze_video


class VisualAnalysisTests(unittest.TestCase):
    def test_normalize_constant_signal_is_zero(self):
        result = _normalize([3.0, 3.0, 3.0])
        self.assertTrue(np.allclose(result, 0.0))

    def test_normalize_scales_signal_to_unit_interval(self):
        result = _normalize([0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
        self.assertGreaterEqual(float(np.min(result)), 0.0)
        self.assertLessEqual(float(np.max(result)), 1.0)
        self.assertGreater(float(np.max(result)), 0.0)

    def test_video_analysis_detects_motion_and_returns_safe_crop(self):
        with tempfile.TemporaryDirectory() as directory:
            video_path = Path(directory) / "moving.avi"
            writer = cv2.VideoWriter(
                str(video_path), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (320, 180)
            )
            self.assertTrue(writer.isOpened())
            try:
                for frame_number in range(40):
                    frame = np.zeros((180, 320, 3), dtype=np.uint8)
                    x = min(270, frame_number * 7)
                    cv2.rectangle(frame, (x, 60), (x + 35, 105), (255, 255, 255), -1)
                    writer.write(frame)
            finally:
                writer.release()

            result = analyze_video(video_path, duration=4.0, step_seconds=1.0)
            self.assertEqual(len(result["motion"]), 4)
            self.assertEqual(len(result["cuts"]), 4)
            self.assertTrue(0.18 <= result["crop_center"] <= 0.82)
            self.assertGreater(max(result["motion"]), 0.0)


if __name__ == "__main__":
    unittest.main()
