import tempfile
import unittest
from pathlib import Path

from encoder import VideoEncoder


class EncoderCommandTests(unittest.TestCase):
    def make_encoder(self, output_resolution=None):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return VideoEncoder(
            temp_dir=Path(temporary.name),
            output_path=Path(temporary.name) / "out.mp4",
            fps=60,
            resolution=(1920, 1080),
            output_resolution=output_resolution,
            apply_denoise_mic=False,
        )

    def test_raw_input_uses_capture_size_and_fps(self):
        cmd = self.make_encoder().build_command(has_mic=False, has_system=False)
        self.assertIn("1920x1080", cmd)
        self.assertEqual(cmd[cmd.index("-framerate") + 1], "60")
        self.assertNotIn("-vf", cmd)

    def test_scaling_is_added_when_output_differs(self):
        encoder = self.make_encoder(output_resolution=(1280, 720))
        cmd = encoder.build_command(has_mic=False, has_system=False)
        self.assertEqual(cmd[cmd.index("-vf") + 1], "scale=1280:720")

    def test_audio_mix_is_unchanged_with_both_sources(self):
        cmd = self.make_encoder().build_command(has_mic=True, has_system=True)
        self.assertIn("amix=inputs=2:duration=longest[aout]", " ".join(cmd))
        self.assertIn("-c:a", cmd)

    def test_video_only_has_no_audio_codec(self):
        cmd = self.make_encoder().build_command(has_mic=False, has_system=False)
        self.assertNotIn("-c:a", cmd)


if __name__ == "__main__":
    unittest.main()
