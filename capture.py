"""
Модуль захвата видео и аудио
"""

import subprocess
from pathlib import Path
import signal
import os

from app_paths import get_cache_dir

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

        self.process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.PIPE,
            preexec_fn=os.setsid  # Создаём новую группу процессов
        )
        self.running = True

    def pause(self):
        """Пауза (посылаем SIGSTOP)"""
        if self.process and self.running:
            try:
                os.killpg(os.getpgid(self.process.pid), signal.SIGSTOP)
                self.paused = True
            except:
                pass

    def resume(self):
        """Продолжить (посылаем SIGCONT)"""
        if self.process and self.running:
            try:
                os.killpg(os.getpgid(self.process.pid), signal.SIGCONT)
                self.paused = False
            except:
                pass

    def stop(self):
        """Остановка захвата"""
        if self.process and self.running:
            self.running = False
            try:
                # Посылаем SIGINT (Ctrl+C) всей группе процессов
                os.killpg(os.getpgid(self.process.pid), signal.SIGINT)

                # Ждём завершения
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    # Если не остановился - убиваем
                    os.killpg(os.getpgid(self.process.pid), signal.SIGKILL)
                    self.process.wait()
            except Exception as e:
                print(f"Ошибка остановки видео: {e}")
                try:
                    self.process.kill()
                    self.process.wait()
                except:
                    pass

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
        except:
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
        except:
            return 'default'

    def _start_mic_capture(self):
        mic_source = self.get_default_source()
        print(f"Используется микрофон: {mic_source}")
        self.mic_process = subprocess.Popen(
            [
                'ffmpeg',
                '-f', 'pulse',
                '-i', mic_source,
                '-acodec', 'pcm_s16le',
                '-ar', '48000',
                '-ac', '2',
                '-y',
                str(self.mic_file)
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.PIPE,
            preexec_fn=os.setsid
        )

    def _start_system_capture(self):
        system_source = self.get_default_sink_monitor()
        print(f"Используется системный звук: {system_source}")
        self.system_process = subprocess.Popen(
            [
                'ffmpeg',
                '-f', 'pulse',
                '-i', system_source,
                '-acodec', 'pcm_s16le',
                '-ar', '48000',
                '-ac', '2',
                '-y',
                str(self.system_file)
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.PIPE,
            preexec_fn=os.setsid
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
            except:
                pass
        if self.system_process and self.running:
            try:
                os.killpg(os.getpgid(self.system_process.pid), signal.SIGSTOP)
            except:
                pass

    def resume(self):
        """Продолжить"""
        if self.mic_process and self.running:
            try:
                os.killpg(os.getpgid(self.mic_process.pid), signal.SIGCONT)
            except:
                pass
        if self.system_process and self.running:
            try:
                os.killpg(os.getpgid(self.system_process.pid), signal.SIGCONT)
            except:
                pass

    def toggle_mic(self, enabled):
        """Включить/выключить микрофон"""
        self.mic_enabled = enabled
        if not self.running:
            return

        if enabled and self.mic_process is None:
            try:
                self._start_mic_capture()
            except Exception as error:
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
            except Exception as error:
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

        if self.mic_process:
            try:
                os.killpg(os.getpgid(self.mic_process.pid), signal.SIGINT)
                try:
                    self.mic_process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(os.getpgid(self.mic_process.pid), signal.SIGKILL)
                    self.mic_process.wait()
            except Exception as e:
                print(f"Ошибка остановки микрофона: {e}")
                try:
                    self.mic_process.kill()
                    self.mic_process.wait()
                except:
                    pass

        if self.system_process:
            try:
                os.killpg(os.getpgid(self.system_process.pid), signal.SIGINT)
                try:
                    self.system_process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(os.getpgid(self.system_process.pid), signal.SIGKILL)
                    self.system_process.wait()
            except Exception as e:
                print(f"Ошибка остановки системного звука: {e}")
                try:
                    self.system_process.kill()
                    self.system_process.wait()
                except:
                    pass
