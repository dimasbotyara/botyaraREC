import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


class EncoderRobustnessTests(unittest.TestCase):
    def make_encoder(self, output_name="out.mp4"):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return VideoEncoder(
            temp_dir=Path(temporary.name),
            output_path=Path(temporary.name) / output_name,
            fps=30,
            resolution=(320, 240),
            apply_denoise_mic=False,
        )

    def write_video(self, encoder, size=4096):
        encoder.video_file.write_bytes(b"0" * size)

    def test_output_without_extension_forces_mp4_muxer(self):
        encoder = self.make_encoder(output_name="out")
        cmd = encoder.build_command(has_mic=False, has_system=False)
        # -f rawvideo есть для входа; последний -f должен задавать мп4-муксер.
        last_f = max(index for index, value in enumerate(cmd) if value == "-f")
        self.assertEqual(cmd[last_f + 1], "mp4")
        self.assertEqual(cmd[-1], str(encoder.output_path))

    def test_empty_video_raises(self):
        encoder = self.make_encoder()
        encoder.video_file.write_bytes(b"")
        with self.assertRaises(Exception):
            encoder.encode()

    def test_header_only_wav_is_treated_as_absent(self):
        encoder = self.make_encoder()
        self.write_video(encoder)
        # 44-байтный заголовок WAV без данных — ffmpeg "успешно" пропустил бы
        # такое аудио, оставив видео без звука.
        encoder.mic_file.write_bytes(b"\x00" * 44)
        cmd = encoder.build_command(
            has_mic=encoder._audio_present(encoder.mic_file),
            has_system=False,
        )
        self.assertNotIn("-c:a", cmd)

    def test_encode_success_requires_nonempty_output(self):
        from encoder import EncodingError

        encoder = self.make_encoder()
        self.write_video(encoder)

        def fake_popen(cmd, **kwargs):
            # ffmpeg "успешно" завершился, но не написал ни байта.
            encoder.output_path.write_bytes(b"")
            return FakeEncodeProcess(0)

        with patch("encoder.subprocess.Popen", side_effect=fake_popen):
            with self.assertRaises(EncodingError):
                encoder.encode()

    def test_encode_failure_raises_encoding_error(self):
        from encoder import EncodingError

        encoder = self.make_encoder()
        self.write_video(encoder)
        with patch("encoder.subprocess.Popen", return_value=FakeEncodeProcess(1)):
            with self.assertRaises(EncodingError):
                encoder.encode()

    def test_encode_success_path(self):
        encoder = self.make_encoder()
        self.write_video(encoder)

        def fake_popen(cmd, **kwargs):
            encoder.output_path.write_bytes(b"not empty")
            return FakeEncodeProcess(0)

        with patch("encoder.subprocess.Popen", side_effect=fake_popen):
            encoder.encode()  # не должно подняться исключение
        self.assertTrue(encoder.output_path.exists())


class FakeEncodeProcess:
    def __init__(self, returncode):
        self.returncode = returncode
        self.stdout = iter([])

    def wait(self, timeout=None):
        return self.returncode


if __name__ == "__main__":
    unittest.main()
