#!/usr/bin/env python3
"""Capture the actual Tk application in documented states on an X11 display.

No video or audio is recorded; sample devices and state changes are simulated.
Run under Xvfb for reproducible, unattended screenshots; see README.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
SCENES = (
    '01-main-ready.png', '02-recording.png', '03-paused.png',
    '04-encoding.png', '05-quality-fps-dropdown.png',
    '06-quality-resolution-dropdown.png', '07-mic-dropdown.png',
    '08-done-dialog.png', '09-error-dialog.png',
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'docs/screenshots')
    args = parser.parse_args()
    if not os.environ.get('DISPLAY'):
        parser.error('X11 DISPLAY is required; run with xvfb-run (see README)')
    if not shutil.which('import'):
        parser.error('ImageMagick import is required')
    sys.path.insert(0, str(ROOT))
    import tkinter as tk
    from tkinter import messagebox
    import botyaraREC as module

    # Keep the user's configuration, hotkeys and audio/video devices untouched.
    with tempfile.TemporaryDirectory(prefix='botyararec-screenshots-') as tmp:
        os.environ['XDG_CONFIG_HOME'] = str(Path(tmp) / 'config')
        os.environ['XDG_CACHE_HOME'] = str(Path(tmp) / 'cache')
        module.botyaraREC.setup_hotkeys = lambda self: None
        def sources(self):
            self.audio_sources = ['easyeffects_source', 'alsa_input.analog-stereo',
                                  'usb_microphone']
            self.selected_mic_source = self.audio_sources[0]
        module.botyaraREC.load_audio_sources = sources
        root = tk.Tk()
        app = module.botyaraREC(root)
        app.path_var.set('/home/user/Videos/recording.mp4')
        args.output_dir.mkdir(parents=True, exist_ok=True)

        def settle():
            root.update_idletasks()
            root.update()
            time.sleep(0.25)
            root.update()

        def capture(filename):
            settle()
            x, y = root.winfo_rootx(), root.winfo_rooty()
            w, h = root.winfo_width(), root.winfo_height()
            subprocess.run(['import', '-window', 'root', '-crop', f'{w}x{h}+{x}+{y}',
                            '+repage', str(args.output_dir / filename)], check=True)
            print(filename, flush=True)

        def dialog_capture(filename):
            # Native Tk messageboxes run a nested event loop; capture then dismiss.
            def snapshot():
                capture(filename)
                dialog = str(root.tk.call('grab', 'current'))
                if not dialog:
                    raise RuntimeError('Message box did not appear')
                root.tk.call(dialog + '.ok', 'invoke')
            root.after(500, snapshot)

        try:
            capture(SCENES[0])
            app._update_gui_recording()
            app.timer_label.config(text='00:03:47')
            capture(SCENES[1])
            app.recording = True
            app.toggle_pause()
            capture(SCENES[2])
            app.pause_button.config(state=tk.DISABLED)
            app.rec_button.config(state=tk.DISABLED)
            app.set_status('⚙️ Кодирование видео (это займёт время, комп будет тормозить)...')
            capture(SCENES[3])
            app.reset_gui()
            app.path_var.set('/home/user/Videos/recording.mp4')
            for widget, filename in zip((app.fps_combo, app.resolution_combo, app.mic_combo), SCENES[4:7]):
                root.tk.call('ttk::combobox::Post', str(widget))
                capture(filename)
                root.tk.call('ttk::combobox::Unpost', str(widget))
            dialog_capture(SCENES[7])
            messagebox.showinfo('Готово!', 'Видео сохранено:\n/home/user/Videos/recording.mp4', parent=root)
            dialog_capture(SCENES[8])
            messagebox.showerror('Ошибка', 'Не удалось начать запись:\nПример ошибки', parent=root)
        finally:
            root.destroy()


if __name__ == '__main__':
    main()
