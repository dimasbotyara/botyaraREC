import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from capture import (
    AudioCapture,
    CaptureError,
    VideoCapture,
    _spawn_ffmpeg,
)


class FakeStderr:
    """Минимальная замена потока stderr для мокированного Popen."""

    def __init__(self, lines=()):
        self._lines = list(lines)

    def __iter__(self):
        return iter(self._lines)

    def close(self):
        pass


class FakeProcess:
    def __init__(self, returncode=None, stderr_lines=()):
        self.returncode = returncode
        self.pid = 4242
        self.stderr = FakeStderr(stderr_lines)

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        pass


class SpawnTests(unittest.TestCase):
    def test_missing_ffmpeg_raises_capture_error(self):
        with patch("capture.subprocess.Popen", side_effect=OSError("no ffmpeg")):
            with self.assertRaises(CaptureError) as context:
                _spawn_ffmpeg(["ffmpeg", "-version"])
        self.assertIn("ffmpeg", str(context.exception))

    def test_start_new_session_used_instead_of_preexec_fn(self):
        # preexec_fn опасен в многопоточной программе (fork с локами).
        with patch("capture.subprocess.Popen", return_value=FakeProcess()) as popen:
            _spawn_ffmpeg(["ffmpeg", "-version"])
        self.assertEqual(popen.call_args.kwargs["start_new_session"], True)
        self.assertNotIn("preexec_fn", popen.call_args.kwargs)

    def test_stderr_is_piped_and_drained(self):
        fake = FakeProcess(stderr_lines=["line1\n", "line2\n"])
        with patch("capture.subprocess.Popen", return_value=fake):
            process = _spawn_ffmpeg(["ffmpeg", "-version"])
        # Дренажный поток может ещё не завершиться; tail должен работать.
        self.assertTrue(process._stderr_tail is not None)


class VideoCaptureTests(unittest.TestCase):
    def make_capture(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return VideoCapture(output_dir=Path(temporary.name) / "rec")

    def test_start_raises_when_ffmpeg_exits_immediately(self):
        capture = self.make_capture()
        fake = FakeProcess(returncode=1, stderr_lines=["boom\n"])
        with patch("capture.subprocess.Popen", return_value=fake):
            with self.assertRaises(CaptureError) as context:
                capture.start()
        self.assertIn("boom", str(context.exception))
        self.assertFalse(capture.running)

    def test_start_sets_running_on_success(self):
        capture = self.make_capture()
        with patch("capture.subprocess.Popen", return_value=FakeProcess(returncode=None)):
            capture.start()
        self.assertTrue(capture.running)

    def test_missing_ffmpeg_propagates_capture_error(self):
        capture = self.make_capture()
        with patch("capture.subprocess.Popen", side_effect=OSError("no ffmpeg")):
            with self.assertRaises(CaptureError):
                capture.start()


class AudioCaptureTests(unittest.TestCase):
    def make_capture(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        capture = AudioCapture(
            output_dir=Path(temporary.name) / "rec",
            record_mic=True,
            record_system=False,
            mic_source="mic-source",
        )
        capture.running = True
        return capture

    def test_toggle_mic_enable_starts_capture(self):
        capture = self.make_capture()
        capture.mic_process = None
        fake = FakeProcess(returncode=None)
        with patch("capture.subprocess.Popen", return_value=fake):
            capture.toggle_mic(True)
        self.assertIs(capture.mic_process, fake)
        self.assertTrue(capture.mic_enabled)

    def test_toggle_mic_enable_reports_failure_instead_of_raising(self):
        capture = self.make_capture()
        capture.mic_process = None
        with patch("capture.subprocess.Popen", side_effect=OSError("no ffmpeg")):
            # Inside a running session a failed restart must not kill the app.
            capture.toggle_mic(True)
        self.assertTrue(capture.mic_enabled)


if __name__ == "__main__":
    unittest.main()
