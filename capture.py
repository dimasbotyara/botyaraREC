"""
Модуль захвата видео и аудио
"""

import collections
import subprocess
from pathlib import Path
import signal
import os
import threading

from app_paths import get_cache_dir

# ffmpeg пишет прогресс и ошибки в stderr. Если stderr — пайп, который никто
# не читает, он заполняется (64 КБ) и ffmpeg залипает на записи в пайп,
# запись прекращается, а файл RAW продолжает расти. Читаем stderr в фоне и
# храним его хвост, чтобы в случае сбоя можно было показать диагностику.
_STDERR_TAIL_LINES = 20


class CaptureError(RuntimeError):
    """Ошибка запуска или работы захвата."""


def _spawn_ffmpeg(cmd):
    """Запустить ffmpeg со своим session-группой и собрать stderr в хвост.

    Raises CaptureError, если ffmpeg не установлен или не удалось запустить.
    """
    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            # Новый session-лидер вместо preexec_fn=os.setsid: preexec_fn
            # опасен в многопоточной программе (fork с заблокированными
            # локами), start_new_session делает то же самое безопасно.
            start_new_session=True,
        )
    except OSError as error:
        raise CaptureError(f"Не удалось запустить ffmpeg: {error}") from error

    tail = collections.deque(maxlen=_STDERR_TAIL_LINES)

    def _drain_stderr():
        try:
            for line in process.stderr:
                tail.append(line.rstrip("\n"))
        except (ValueError, OSError):
            # Пайп разорван (процесс убит) — нормально.
            pass
        finally:
            try:
                process.stderr.close()
            except Exception:
                pass

    threading.Thread(
        target=_drain_stderr,
        name=f"ffmpeg-stderr-{process.pid}",
        daemon=True,
    ).start()

    process._stderr_tail = tail
    return process


def _tail_text(process):
    """Последние строки stderr процесса для диагностики."""
    tail = getattr(process, "_stderr_tail", None)
    if not tail:
        return ""
    return "\n".join(tail)


def _stop_process(process):
    """Остановить ffmpeg: SIGINT, потом SIGKILL, если не выходит."""
    if process is None:
        return
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGINT)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            process.wait()
    except Exception:
        try:
            process.kill()
            process.wait()
        except Exception:
            pass


class VideoCapture:
    """Захват видео с экрана"""

    def __init__(self, resolution=(1440, 900), fps=30, output_dir=None):
        self.resolution = resolution
        self.fps = fps
        self.output_dir = (
            Path(output_dir)
            if output_dir is not None
            else get_cache_dir() / "temp_recording"
        )
        self.video_file = self.output_dir / "video.yuv"
        self.process = None
        self.paused = False
        self.frame_count = 0
        self.running = False

    def start(self):
        """Запуск захвата"""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        # Формат: RAW YUV (несжатый)
        cmd = [
            'ffmpeg',
            '-f', 'x11grab',
            '-video_size', f'{self.resolution[0]}x{self.resolution[1]}',
            '-framerate', str(self.fps),
            '-i', ':0.0',  # Display 0
            '-f', 'rawvideo',
            '-pix_fmt', 'yuv420p',
            '-y',  # Перезаписать
            str(self.video_file)
        ]

        self.process = _spawn_ffmpeg(cmd)

        # Если ffmpeg мгновенно вылетел (нет DISPLAY, плохой экран и т.п.),
        # немедленно поднимаем ошибку, а не «записываем» пустую сессию.
        if self.process.poll() is not None:
            raise CaptureError(
                f"ffmpeg не смог начать захват экрана "
                f"(код {self.process.returncode}):\n{_tail_text(self.process)}"
            )

        self.running = True

    def pause(self):
        """Пауза (посылаем SIGSTOP)"""
        if self.process and self.running:
            try:
                os.killpg(os.getpgid(self.process.pid), signal.SIGSTOP)
                self.paused = True
            except Exception:
                pass

    def resume(self):
        """Продолжить (посылаем SIGCONT)"""
        if self.process and self.running:
            try:
                os.killpg(os.getpgid(self.process.pid), signal.SIGCONT)
                self.paused = False
            except Exception:
                pass

    def stop(self):
        """Остановка захвата"""
        if self.process and self.running:
            self.running = False
            _stop_process(self.process)

    def error_tail(self):
        """Последние строки stderr ffmpeg для диагностики."""
        return _tail_text(self.process)


class AudioCapture:
    """Захват аудио (микрофон и системные звуки)"""

    def __init__(self, output_dir=None,
                 record_mic=True, record_system=True, mic_source=None):
        self.output_dir = (
            Path(output_dir)
            if output_dir is not None
            else get_cache_dir() / "temp_recording"
        )
        self.record_mic = record_mic
        self.record_system = record_system
        self.mic_source = mic_source  # Пользовательский источник

        self.mic_file = self.output_dir / "mic.wav"
        self.system_file = self.output_dir / "system.wav"

        self.mic_process = None
        self.system_process = None

        self.mic_enabled = record_mic
        self.system_enabled = record_system
        self.running = False

    def get_default_source(self):
        """Получить источник микрофона по умолчанию"""
        # Если указан пользовательский источник, используем его
        if self.mic_source:
            return self.mic_source

        try:
            result = subprocess.run(
                ['pactl', 'get-default-source'],
                capture_output=True, text=True, check=True, timeout=2
            )
            return result.stdout.strip()
        except Exception:
            return 'default'

    def get_default_sink_monitor(self):
        """Получить монитор sink'а (для системных звуков)"""
        try:
            # Получаем default sink
            result = subprocess.run(
                ['pactl', 'get-default-sink'],
                capture_output=True, text=True, check=True, timeout=2
            )
            sink = result.stdout.strip()
            return f"{sink}.monitor"
        except Exception:
            return 'default'

    def _start_mic_capture(self):
        mic_source = self.get_default_source()
        print(f"Используется микрофон: {mic_source}")
        self.mic_process = _spawn_ffmpeg(
            [
                'ffmpeg',
                '-f', 'pulse',
                '-i', mic_source,
                '-acodec', 'pcm_s16le',
                '-ar', '48000',
                '-ac', '2',
                '-y',
                str(self.mic_file)
            ]
        )

    def _start_system_capture(self):
        system_source = self.get_default_sink_monitor()
        print(f"Используется системный звук: {system_source}")
        self.system_process = _spawn_ffmpeg(
            [
                'ffmpeg',
                '-f', 'pulse',
                '-i', system_source,
                '-acodec', 'pcm_s16le',
                '-ar', '48000',
                '-ac', '2',
                '-y',
                str(self.system_file)
            ]
        )

    def start(self):
        """Запуск захвата аудио"""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.running = True

        if self.record_mic:
            self._start_mic_capture()
        if self.record_system:
            self._start_system_capture()

    def pause(self):
        """Пауза"""
        if self.mic_process and self.running:
            try:
                os.killpg(os.getpgid(self.mic_process.pid), signal.SIGSTOP)
            except Exception:
                pass
        if self.system_process and self.running:
            try:
                os.killpg(os.getpgid(self.system_process.pid), signal.SIGSTOP)
            except Exception:
                pass

    def resume(self):
        """Продолжить"""
        if self.mic_process and self.running:
            try:
                os.killpg(os.getpgid(self.mic_process.pid), signal.SIGCONT)
            except Exception:
                pass
        if self.system_process and self.running:
            try:
                os.killpg(os.getpgid(self.system_process.pid), signal.SIGCONT)
            except Exception:
                pass

    def toggle_mic(self, enabled):
        """Включить/выключить микрофон"""
        self.mic_enabled = enabled
        if not self.running:
            return

        if enabled and self.mic_process is None:
            try:
                self._start_mic_capture()
            except CaptureError as error:
                print(f"Не удалось запустить захват микрофона: {error}")
        elif self.mic_process:
            try:
                signal_to_send = signal.SIGCONT if enabled else signal.SIGSTOP
                os.killpg(os.getpgid(self.mic_process.pid), signal_to_send)
            except Exception:
                pass

    def toggle_system(self, enabled):
        """Включить/выключить системный звук"""
        self.system_enabled = enabled
        if not self.running:
            return

        if enabled and self.system_process is None:
            try:
                self._start_system_capture()
            except CaptureError as error:
                print(f"Не удалось запустить захват системного звука: {error}")
        elif self.system_process:
            try:
                signal_to_send = signal.SIGCONT if enabled else signal.SIGSTOP
                os.killpg(os.getpgid(self.system_process.pid), signal_to_send)
            except Exception:
                pass

    def stop(self):
        """Остановка захвата"""
        self.running = False

        _stop_process(self.mic_process)
        _stop_process(self.system_process)

    def error_tail(self):
        """Последние строки stderr ffmpeg для диагностики."""
        return "\n".join(
            filter(None, (_tail_text(self.mic_process), _tail_text(self.system_process)))
        )
