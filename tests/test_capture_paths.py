import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from capture import AudioCapture, VideoCapture


class CapturePathsTests(unittest.TestCase):
    def test_default_capture_output_is_in_app_cache(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            cache_directory = Path(temporary_directory) / "botyaraREC"
            with patch("capture.get_cache_dir", return_value=cache_directory):
                video = VideoCapture()
                audio = AudioCapture()

            expected = cache_directory / "temp_recording"
            self.assertEqual(video.output_dir, expected)
            self.assertEqual(audio.output_dir, expected)
            self.assertEqual(video.video_file.parent, expected)
            self.assertEqual(audio.mic_file.parent, expected)


if __name__ == "__main__":
    unittest.main()
