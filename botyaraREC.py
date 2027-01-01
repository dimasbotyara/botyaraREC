#!/usr/bin/env python3
"""
botyaraREC - Screen Recorder для слабого железа
Записывает RAW видео/аудио, потом кодирует в MP4
"""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk, filedialog, messagebox
import queue
import threading
import sys
from pathlib import Path
from capture import VideoCapture, AudioCapture
from encoder import VideoEncoder
from hotkeys import HotkeyManager
from app_paths import get_cache_dir, resource_path
from app_settings import load_settings, save_settings
from quality import (
    DEFAULT_FPS,
    FPS_OPTIONS,
    NATIVE_RESOLUTION,
    available_resolution_choices,
    coerce_resolution_choice,
    describe_resolution,
    output_size,
    raw_megabytes_per_second,
    screen_capture_size,
)
from datetime import datetime
import time
import subprocess

class botyaraREC:
    def __init__(self, root):
        self.root = root
        self.root.title("botyaraREC")
        self.root.resizable(False, False)

        # Темная тема
        self.setup_dark_theme()
        self.font_family = tkfont.nametofont("TkDefaultFont").actual("family")
        self.fixed_font_family = tkfont.nametofont("TkFixedFont").actual("family")

        # Переменные состояния
        self.recording = False
        self.paused = False
        self.mic_enabled = True
        self.system_audio_enabled = True
        self.record_time = 0
        self.timer_running = False
        self.encoding = False

        # User data belongs in OS-managed locations, never in the source tree.
        # resource_dir resolves correctly both from source and from a bundled app.
        self.resource_dir = resource_path()
        self.settings = load_settings()
        self.mic_enabled = self.settings.get("record_mic", True)
        self.system_audio_enabled = self.settings.get("record_system", True)
        self.temp_dir = get_cache_dir() / "temp_recording"
        self.output_path = self.make_default_output_path()

        # Качество записи: захват идёт в нативном разрешении экрана,
        # выбранное разрешение применяется при кодировании.
        self.native_size = screen_capture_size(
            self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        self.fps = self.settings.get("fps", DEFAULT_FPS)
        self.resolution_choice = coerce_resolution_choice(
            self.settings.get("resolution", NATIVE_RESOLUTION), self.native_size)

        # Аудио источники
        self.audio_sources = []
        self.selected_mic_source = None

        # Захватчики
        self.video_capture = None
        self.audio_capture = None
        self.encoder = None
        self.hotkey_manager = None

        # Потоконы: _starting — идёт запуск записи, _closing — выход;
        # _hotkey_queue доставляет нажатия горячих клавиш в главный поток.
        self._starting = False
        self._closing = False
        self._hotkey_queue = queue.Queue()

        # Загружаем список микрофонов
        self.load_audio_sources()

        # Создаем GUI
        self.create_widgets()

        # Горячие клавиши
        self.setup_hotkeys()

        # Обработка закрытия
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    def make_default_output_path(self):
        """Build the next recording path from the saved output directory."""
        saved_directory = self.settings.get("output_directory")
        output_directory = (
            Path(saved_directory).expanduser()
            if saved_directory
            else Path.home() / "Videos"
        )
        if not output_directory.is_absolute():
            output_directory = output_directory.resolve()

        filename = f"recording_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
        return str(output_directory / filename)

    def persist_settings(self):
        """Persist current preferences in the OS-specific config directory."""
        values = {
            "microphone_source": self.selected_mic_source,
            "output_directory": str(Path(self.output_path).expanduser().parent.resolve()),
            "fps": self.fps,
            "resolution": self.resolution_choice,
        }
        if hasattr(self, "mic_var"):
            values["record_mic"] = bool(self.mic_var.get())
        if hasattr(self, "system_var"):
            values["record_system"] = bool(self.system_var.get())

        self.settings.update(values)
        try:
            save_settings(self.settings)
        except OSError as error:
            print(f"Не удалось сохранить настройки: {error}")

    def load_audio_sources(self):
        """Загрузка списка аудио источников"""
        try:
            result = subprocess.run(
                ['pactl', 'list', 'short', 'sources'],
                capture_output=True, text=True, check=True, timeout=3
            )

            lines = result.stdout.strip().split('\n')
            self.audio_sources = []

            for line in lines:
                if line.strip():
                    parts = line.split('\t')
                    if len(parts) >= 2:
                        source_name = parts[1].strip()
                        # Пропускаем мониторы (кроме easyeffects)
                        if '.monitor' in source_name and 'easyeffects' not in source_name:
                            continue
                        self.audio_sources.append(source_name)

            # Сначала восстанавливаем пользовательский выбор, затем EasyEffects.
            saved_source = self.settings.get("microphone_source")
            self.selected_mic_source = (
                saved_source if saved_source in self.audio_sources else None
            )
            if not self.selected_mic_source:
                for source in self.audio_sources:
                    if 'easyeffects_source' in source:
                        self.selected_mic_source = source
                        break

            # Если настройки и EasyEffects недоступны, берём системный источник.
            if not self.selected_mic_source:
                try:
                    result = subprocess.run(
                        ['pactl', 'get-default-source'],
                        capture_output=True, text=True, check=True, timeout=2
                    )
                    self.selected_mic_source = result.stdout.strip()
                except Exception:
                    self.selected_mic_source = 'default'

        except Exception as e:
            print(f"Ошибка загрузки источников: {e}")
            self.audio_sources = ['default']
            self.selected_mic_source = 'default'

    def setup_dark_theme(self):
        """Настройка темной темы"""
        bg_color = "#1e1f22"
        card_color = "#2b2d31"
        fg_color = "#f2f3f5"
        muted_color = "#9ca3af"
        field_color = "#313338"
        button_bg = "#3a3d44"
        button_active = "#4a4e57"
        accent_color = "#5b9dff"

        self.root.configure(bg=bg_color)

        style = ttk.Style()
        style.theme_use('clam')

        style.configure(".", background=bg_color, foreground=fg_color,
                        fieldbackground=field_color, borderwidth=0)
        style.configure("TFrame", background=bg_color)
        style.configure("TLabel", background=bg_color, foreground=fg_color)
        style.configure("Title.TLabel", background=bg_color, foreground=fg_color,
                        font=(self.font_family_for_style(), 22, "bold"))
        style.configure("Muted.TLabel", background=bg_color, foreground=muted_color,
                        font=(self.font_family_for_style(), 9))

        style.configure("TButton", background=button_bg, foreground=fg_color,
                        borderwidth=0, focuscolor='none', padding=(10, 6))
        style.map("TButton", background=[('active', button_active)])

        # Группы настроек (карточки)
        style.configure("TLabelframe", background=bg_color,
                        bordercolor=card_color, lightcolor=card_color,
                        darkcolor=card_color, relief=tk.FLAT)
        style.configure("TLabelframe.Label", background=bg_color,
                        foreground=accent_color,
                        font=(self.font_family_for_style(), 10, "bold"))

        style.configure("TCheckbutton", background=bg_color, foreground=fg_color,
                        indicatorbackground=field_color,
                        indicatorforeground=accent_color, focuscolor='none')
        style.map("TCheckbutton", background=[('active', bg_color)])

        style.configure("TEntry", fieldbackground=field_color, foreground=fg_color,
                        insertcolor=fg_color, bordercolor=button_bg, padding=4)

        style.configure("TCombobox", fieldbackground=field_color,
                        background=button_bg, foreground=fg_color,
                        arrowcolor=fg_color, bordercolor=button_bg,
                        padding=3, relief=tk.FLAT)
        style.map('TCombobox',
                  fieldbackground=[('readonly', field_color),
                                   ('disabled', card_color)],
                  foreground=[('disabled', muted_color)],
                  selectbackground=[('readonly', field_color)],
                  selectforeground=[('readonly', fg_color)])

        # Выпадающие списки комбобоксов
        self.root.option_add('*TCombobox*Listbox.background', field_color)
        self.root.option_add('*TCombobox*Listbox.foreground', fg_color)
        self.root.option_add('*TCombobox*Listbox.selectBackground', accent_color)
        self.root.option_add('*TCombobox*Listbox.selectForeground', "white")
        self.root.option_add('*TCombobox*Listbox.font',
                             (self.font_family_for_style(), 10))

        # Цвета кнопок и статусов
        self.colors = {
            'bg': bg_color,
            'card': card_color,
            'fg': fg_color,
            'muted': muted_color,
            'accent': accent_color,
            'ok': '#4ade80',
            'button': button_bg,
            'button_active': button_active,
            'rec': '#e5484d',
            'rec_active': '#c93c40',
            'pause': '#f5b400',
            'pause_active': '#d99e00',
            'stop': '#6b7280',
            'stop_active': '#555b66'
        }

    def font_family_for_style(self):
        """Семейство шрифта по умолчанию (нужно до создания виджетов)."""
        return tkfont.nametofont("TkDefaultFont").actual("family")

    def create_widgets(self):
        """Создание интерфейса"""
        main_frame = ttk.Frame(self.root, padding=(24, 18))
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Шапка
        header = ttk.Frame(main_frame)
        header.pack(fill=tk.X)
        ttk.Label(header, text="botyaraREC", style="Title.TLabel").pack(side=tk.LEFT)
        ttk.Label(header, text="RAW → MP4", style="Muted.TLabel").pack(
            side=tk.LEFT, padx=(10, 0), pady=(10, 0))

        # Карточка таймера и статуса
        display = tk.Frame(main_frame, bg=self.colors['card'], padx=20, pady=12)
        display.pack(fill=tk.X, pady=(14, 0))

        self.timer_label = tk.Label(display, text="00:00:00",
                                    font=(self.fixed_font_family, 34, "bold"),
                                    bg=self.colors['card'], fg=self.colors['fg'])
        self.timer_label.pack()

        self.status_label = tk.Label(display, text="●  Готов к записи",
                                     font=(self.font_family, 11),
                                     bg=self.colors['card'], fg=self.colors['ok'])
        self.status_label.pack(pady=(2, 0))

        # Кнопки записи
        controls_frame = ttk.Frame(main_frame)
        controls_frame.pack(pady=16)

        self.rec_button = tk.Button(controls_frame, text="●  REC",
                                    font=(self.font_family, 14, "bold"),
                                    bg=self.colors['rec'],
                                    fg="white",
                                    activebackground=self.colors['rec_active'],
                                    activeforeground="white",
                                    disabledforeground="#dddddd",
                                    relief=tk.FLAT, bd=0,
                                    padx=34, pady=12,
                                    cursor="hand2",
                                    command=self.toggle_recording_threaded)
        self.rec_button.pack(side=tk.LEFT, padx=6)

        self.pause_button = tk.Button(controls_frame, text="⏸  PAUSE",
                                      font=(self.font_family, 12, "bold"),
                                      bg=self.colors['pause'],
                                      fg="black",
                                      activebackground=self.colors['pause_active'],
                                      activeforeground="black",
                                      disabledforeground="#555555",
                                      relief=tk.FLAT, bd=0,
                                      padx=22, pady=12,
                                      cursor="hand2",
                                      state=tk.DISABLED,
                                      command=self.toggle_pause)
        self.pause_button.pack(side=tk.LEFT, padx=6)

        # Качество: FPS и разрешение
        quality_frame = ttk.LabelFrame(main_frame, text="🎬 Качество",
                                       padding=(14, 8))
        quality_frame.pack(fill=tk.X, pady=(4, 6))
        quality_frame.columnconfigure(1, weight=1)

        ttk.Label(quality_frame, text="Частота кадров (FPS):").grid(
            row=0, column=0, sticky=tk.W, pady=4)
        self.fps_var = tk.StringVar(value=f"{self.fps} FPS")
        self.fps_combo = ttk.Combobox(
            quality_frame, textvariable=self.fps_var, state='readonly',
            values=[f"{fps} FPS" for fps in FPS_OPTIONS], width=14)
        self.fps_combo.grid(row=0, column=1, sticky=tk.E, pady=4)
        self.fps_combo.bind('<<ComboboxSelected>>', self.on_quality_selected)

        ttk.Label(quality_frame, text="Разрешение:").grid(
            row=1, column=0, sticky=tk.W, pady=4)
        choices = available_resolution_choices(self.native_size)
        self.resolution_values = {}
        for choice in choices:
            self.resolution_values[describe_resolution(choice, self.native_size)] = choice
        self.resolution_var = tk.StringVar(
            value=describe_resolution(self.resolution_choice, self.native_size))
        self.resolution_combo = ttk.Combobox(
            quality_frame, textvariable=self.resolution_var, state='readonly',
            values=list(self.resolution_values.keys()), width=26)
        self.resolution_combo.grid(row=1, column=1, sticky=tk.E, pady=4)
        self.resolution_combo.bind('<<ComboboxSelected>>', self.on_quality_selected)

        self.quality_hint = ttk.Label(quality_frame, style="Muted.TLabel",
                                      wraplength=440, justify=tk.LEFT)
        self.quality_hint.grid(row=2, column=0, columnspan=2, sticky=tk.W, pady=(6, 0))
        self.update_quality_hint()

        # Аудио
        audio_frame = ttk.LabelFrame(main_frame, text="🎤 Аудио", padding=(14, 8))
        audio_frame.pack(fill=tk.X, pady=6)

        self.mic_var = tk.BooleanVar(value=self.settings.get("record_mic", True))
        self.system_var = tk.BooleanVar(value=self.settings.get("record_system", True))

        ttk.Checkbutton(audio_frame, text="Микрофон",
                        variable=self.mic_var,
                        command=self.toggle_mic).pack(anchor=tk.W, pady=2)

        mic_select_frame = ttk.Frame(audio_frame)
        mic_select_frame.pack(fill=tk.X, pady=(2, 6), padx=(26, 0))

        ttk.Label(mic_select_frame, text="Источник:").pack(side=tk.LEFT, padx=(0, 8))

        # Красивые имена для источников
        self.mic_display_names = {}
        self.mic_actual_names = {}

        for source in self.audio_sources:
            if 'easyeffects_source' in source:
                display = "EasyEffects (рекомендуется)"
            elif 'easyeffects' in source and 'monitor' in source:
                display = "EasyEffects Monitor"
            elif 'analog-stereo' in source and 'input' in source:
                display = "Встроенный микрофон"
            elif 'monitor' in source:
                display = f"Monitor: {source.split('.')[0]}"
            else:
                display = source

            self.mic_display_names[source] = display
            self.mic_actual_names[display] = source

        display_list = [self.mic_display_names[s] for s in self.audio_sources]
        selected_display = self.mic_display_names.get(self.selected_mic_source)
        if selected_display is None:
            selected_display = self.selected_mic_source or "default"
            self.mic_actual_names[selected_display] = selected_display
            if selected_display not in display_list:
                display_list.append(selected_display)

        self.mic_combo_var = tk.StringVar(value=selected_display)
        self.mic_combo = ttk.Combobox(mic_select_frame,
                                      textvariable=self.mic_combo_var,
                                      values=display_list,
                                      state='readonly',
                                      width=30)
        self.mic_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.mic_combo.bind('<<ComboboxSelected>>', self.on_mic_selected)

        ttk.Checkbutton(audio_frame, text="Звуки системы",
                        variable=self.system_var,
                        command=self.toggle_system_audio).pack(anchor=tk.W, pady=2)

        # Сохранение
        path_frame = ttk.LabelFrame(main_frame, text="💾 Сохранить в",
                                    padding=(14, 8))
        path_frame.pack(fill=tk.X, pady=6)

        path_entry_frame = ttk.Frame(path_frame)
        path_entry_frame.pack(fill=tk.X)

        self.path_var = tk.StringVar(value=self.output_path)
        path_entry = ttk.Entry(path_entry_frame, textvariable=self.path_var)
        path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        browse_btn = ttk.Button(path_entry_frame, text="Обзор...",
                                command=self.browse_output)
        browse_btn.pack(side=tk.LEFT)

        # Подсказка по горячим клавишам
        hotkeys_frame = tk.Frame(main_frame, bg=self.colors['bg'])
        hotkeys_frame.pack(pady=(12, 0))

        for key, action in (("F8", "старт / стоп"), ("F9", "пауза"),
                            ("F10", "микрофон")):
            chip = tk.Frame(hotkeys_frame, bg=self.colors['card'], padx=8, pady=3)
            chip.pack(side=tk.LEFT, padx=4)
            tk.Label(chip, text=key, font=(self.fixed_font_family, 9, "bold"),
                     bg=self.colors['card'], fg=self.colors['fg']).pack(side=tk.LEFT)
            tk.Label(chip, text=f"  {action}", font=(self.font_family, 9),
                     bg=self.colors['card'], fg=self.colors['muted']).pack(side=tk.LEFT)

        self.fit_window()

    def fit_window(self):
        """Подогнать размер окна под содержимое и разместить по центру."""
        self.root.update_idletasks()
        width = max(self.root.winfo_reqwidth(), 540)
        height = self.root.winfo_reqheight()
        x = max((self.root.winfo_screenwidth() - width) // 2, 0)
        y = max((self.root.winfo_screenheight() - height) // 3, 0)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def set_status(self, text, kind="busy"):
        """Обновить строку статуса с цветом, соответствующим состоянию."""
        color = {
            "ready": self.colors['ok'],
            "recording": self.colors['rec'],
            "paused": self.colors['pause'],
            "busy": self.colors['accent'],
        }.get(kind, self.colors['fg'])
        self.status_label.config(text=text, fg=color)

    def set_quality_controls(self, enabled):
        """FPS и разрешение нельзя менять во время записи и кодирования."""
        self.fps_combo.config(state='readonly' if enabled else 'disabled')
        self.resolution_combo.config(state='readonly' if enabled else 'disabled')

    def on_quality_selected(self, event=None):
        """Сохранить выбранные FPS и разрешение."""
        try:
            self.fps = int(self.fps_var.get().split()[0])
        except (ValueError, IndexError):
            self.fps = DEFAULT_FPS
        self.resolution_choice = self.resolution_values.get(
            self.resolution_var.get(), NATIVE_RESOLUTION)
        self.update_quality_hint()
        self.persist_settings()

    def update_quality_hint(self):
        """Показать, что будет записано и сколько места займёт RAW."""
        raw_mb = raw_megabytes_per_second(self.native_size, self.fps)
        text = (f"Захват: {self.native_size[0]}×{self.native_size[1]} @ {self.fps} FPS, "
                f"≈ {raw_mb:.0f} МБ/с на диск (RAW).")
        output = output_size(self.resolution_choice, self.native_size)
        if output != self.native_size:
            text += f" MP4 будет масштабирован до {output[0]}×{output[1]} после остановки."
        else:
            text += " MP4 сохранится в нативном разрешении."
        self.quality_hint.config(text=text)

    def on_mic_selected(self, event=None):
        """Обработка выбора микрофона"""
        display_name = self.mic_combo_var.get()
        self.selected_mic_source = self.mic_actual_names.get(display_name, 'default')
        print(f"Выбран микрофон: {self.selected_mic_source}")
        self.persist_settings()

    def _schedule(self, callback, *args):
        """Запланировать выполнение в Tk-ветке, безопасно из любого потока."""
        try:
            if self.root.winfo_exists():
                self.root.after(0, callback, *args)
        except Exception:
            pass

    def _drain_hotkey_queue(self):
        """Выполнять горячие клавиши, доставленные из слушателя pynput.

        pynput вызывает обработки в своём потоке, а Tkinter не потокобезопасен:
        обращения к виджетам из чужого потока могут крашнуть приложение.
        Поэтому обработки складываются в очередь и выполняются в Tk-ветке.
        """
        try:
            while True:
                callback = self._hotkey_queue.get_nowait()
                callback()
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(100, self._drain_hotkey_queue)

    def setup_hotkeys(self):
        """Настройка горячих клавиш"""
        self.hotkey_manager = HotkeyManager()
        self.hotkey_manager.register('f8', self._dispatch_hotkey(self.toggle_recording_threaded))
        self.hotkey_manager.register('f9', self._dispatch_hotkey(self.toggle_pause))
        self.hotkey_manager.register('f10', self._dispatch_hotkey(self.toggle_mic_hotkey))
        self.hotkey_manager.start()
        self.root.after(100, self._drain_hotkey_queue)

    def _dispatch_hotkey(self, callback):
        """Отложить выполнение callback в главный поток (thread-safe)."""
        def wrapper():
            self._hotkey_queue.put(callback)
        return wrapper

    def toggle_recording_threaded(self):
        """Старт/стоп записи в отдельном потоке"""
        if self.recording:
            threading.Thread(target=self.stop_recording, daemon=True).start()
            return
        if self.encoding or self._starting:
            return

        self._starting = True
        # Считываем Tk-переменные в основном потоке: worker-поток не должен
        # обращаться к виджетам напрямую.
        self.output_path = self.path_var.get()
        self.persist_settings()

        threading.Thread(
            target=self.start_recording,
            args=(self.output_path,
                  bool(self.mic_var.get()),
                  bool(self.system_var.get()),
                  self.fps,
                  self.resolution_choice,
                  self.native_size,
                  self.selected_mic_source),
            daemon=True,
        ).start()

    def start_recording(self, output_path, record_mic, record_system,
                        fps, resolution_choice, native_size, mic_source):
        """Начать запись (worker-поток; без обращения к виджетам)"""
        try:
            # RAW-файлы хранятся в пользовательском кеше, не в каталоге проекта.
            self.temp_dir.mkdir(parents=True, exist_ok=True)

            # Стераем временные файлы прошлой (незавершённой) сессии:
            # иначе encoder может "найти" старые mic.wav/system.wav и вмешать
            # чужую аудиозапись в новую.
            for stale in ("video.yuv", "mic.wav", "system.wav"):
                try:
                    (self.temp_dir / stale).unlink()
                except FileNotFoundError:
                    pass

            # Создаем захватчики
            self.video_capture = VideoCapture(
                resolution=native_size,
                fps=fps,
                output_dir=self.temp_dir
            )

            self.audio_capture = AudioCapture(
                output_dir=self.temp_dir,
                record_mic=record_mic,
                record_system=record_system,
                mic_source=mic_source  # Передаём выбранный источник
            )

            # Запускаем захват
            self.video_capture.start()
            self.audio_capture.start()

            # Обновляем состояние
            self.output_path = output_path
            self.recording = True
            self.paused = False
            self.record_time = 0

            # Обновляем GUI (через root.after для безопасности)
            self._schedule(self._update_gui_recording)

            # Запускаем таймер
            self.timer_running = True
            self._schedule(self.update_timer)

        except Exception as e:
            # Если запуск не удалось — не оставляем запущенные ffmpeg
            # процессы висеть без владельца.
            for capture in (self.video_capture, self.audio_capture):
                if capture is not None:
                    try:
                        capture.stop()
                    except Exception:
                        pass
            self._starting = False
            self._schedule(
                lambda err=e: messagebox.showerror(
                    "Ошибка", f"Не удалось начать запись:\n{str(err)}")
            )

    def _update_gui_recording(self):
        """Обновление GUI при старте записи"""
        self.rec_button.config(text="⬛ STOP", bg=self.colors['stop'],
                              activebackground=self.colors['stop_active'])
        self.pause_button.config(state=tk.NORMAL)
        self.set_status("●  Идет запись...", "recording")
        # Блокируем выбор микрофона во время записи
        self.mic_combo.config(state=tk.DISABLED)
        self.set_quality_controls(False)

    def stop_recording(self):
        """Остановить запись"""
        if not self.recording:
            return

        # Обновляем статус
        self._schedule(lambda: self.set_status("Останавливаем запись..."))

        # Останавливаем захват
        if self.video_capture:
            self.video_capture.stop()
        if self.audio_capture:
            self.audio_capture.stop()

        # Даём время на корректное закрытие файлов
        time.sleep(1)

        # Обновляем GUI
        self.recording = False
        self.timer_running = False
        self._schedule(lambda: self.rec_button.config(state=tk.DISABLED))
        self._schedule(lambda: self.pause_button.config(state=tk.DISABLED))

        # Запускаем кодирование
        self.encode_video()

    def encode_video(self):
        """Кодирование видео (уже в отдельном потоке)"""
        try:
            self.encoding = True
            self._schedule(
                lambda: self.set_status(
                    "⚙️ Кодирование видео (это займёт время, комп будет тормозить)..."))

            encoder = VideoEncoder(
                temp_dir=self.temp_dir,
                output_path=self.output_path,
                fps=self.fps,
                resolution=self.native_size,
                output_resolution=output_size(self.resolution_choice, self.native_size),
                apply_denoise_mic=False  # Шумодав отключён, т.к. используется EasyEffects
            )

            encoder.encode()

            # Очистка временных файлов
            self._schedule(lambda: self.set_status("🧹 Очистка временных файлов..."))
            encoder.cleanup()

            # Готово
            self.encoding = False
            self._schedule(self.encoding_complete)

        except Exception as e:
            self.encoding = False
            self._schedule(
                lambda err=e: messagebox.showerror("Ошибка кодирования", str(err)))
            self._schedule(self.reset_gui)

    def encoding_complete(self):
        """Кодирование завершено"""
        messagebox.showinfo("Готово!", f"Видео сохранено:\n{self.output_path}")
        self.reset_gui()

    def reset_gui(self):
        """Сброс GUI"""
        self.rec_button.config(text="● REC", bg=self.colors['rec'],
                              activebackground=self.colors['rec_active'],
                              state=tk.NORMAL)
        self.pause_button.config(state=tk.DISABLED)
        self.mic_combo.config(state='readonly')  # Разблокируем выбор микрофона
        self.set_quality_controls(True)
        self.set_status("●  Готов к записи", "ready")
        self.timer_label.config(text="00:00:00")

        # Генерируем новое имя файла, сохраняя выбранный каталог.
        self.output_path = self.make_default_output_path()
        self.path_var.set(self.output_path)

    def toggle_pause(self):
        """Пауза/продолжить"""
        if not self.recording:
            return

        self.paused = not self.paused

        if self.paused:
            if self.video_capture:
                self.video_capture.pause()
            if self.audio_capture:
                self.audio_capture.pause()
            self.pause_button.config(text="▶ RESUME")
            self.set_status("⏸  Пауза", "paused")
        else:
            if self.video_capture:
                self.video_capture.resume()
            if self.audio_capture:
                self.audio_capture.resume()
            self.pause_button.config(text="⏸ PAUSE")
            self.set_status("●  Идет запись...", "recording")

    def toggle_mic(self):
        """Переключить микрофон"""
        self.mic_enabled = self.mic_var.get()
        self.persist_settings()
        if self.audio_capture and self.recording:
            self.audio_capture.toggle_mic(self.mic_enabled)

    def toggle_mic_hotkey(self):
        """Переключить микрофон через горячую клавишу"""
        self.mic_var.set(not self.mic_var.get())
        self.toggle_mic()

    def toggle_system_audio(self):
        """Переключить системный звук"""
        self.system_audio_enabled = self.system_var.get()
        self.persist_settings()
        if self.audio_capture and self.recording:
            self.audio_capture.toggle_system(self.system_audio_enabled)

    def browse_output(self):
        """Выбрать путь сохранения"""
        filename = filedialog.asksaveasfilename(
            defaultextension=".mp4",
            filetypes=[("MP4 Video", "*.mp4"), ("All Files", "*.*")],
            initialfile=Path(self.output_path).name,
            initialdir=Path(self.output_path).parent
        )
        if filename:
            self.path_var.set(filename)
            self.output_path = filename
            self.persist_settings()

    def update_timer(self):
        """Обновление таймера"""
        if self.timer_running and not self.paused:
            self.record_time += 1

        hours = self.record_time // 3600
        minutes = (self.record_time % 3600) // 60
        seconds = self.record_time % 60

        self.timer_label.config(text=f"{hours:02d}:{minutes:02d}:{seconds:02d}")

        if self.timer_running and self.root.winfo_exists():
            self.root.after(1000, self.update_timer)

    def on_closing(self):
        """Обработка закрытия окна"""
        if self.recording or self.encoding:
            if messagebox.askokcancel("Выход", "Программа работает! Всё равно выйти?\n(Запись будет потеряна!)"):
                self.cleanup_and_exit()
        else:
            self.cleanup_and_exit()

    def cleanup_and_exit(self):
        """Очистка и выход"""
        if self._closing:
            return
        self._closing = True
        self._starting = False
        self.persist_settings()
        if self.hotkey_manager:
            self.hotkey_manager.stop()

        # Убиваем процессы если они ещё живы
        if self.video_capture:
            try:
                self.video_capture.stop()
            except Exception:
                pass
        if self.audio_capture:
            try:
                self.audio_capture.stop()
            except Exception:
                pass

        self.root.destroy()
        sys.exit(0)

def main():
    root = tk.Tk()
    botyaraREC(root)
    root.mainloop()

if __name__ == "__main__":
    main()
