import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app_settings


class AppSettingsTests(unittest.TestCase):
    def test_settings_are_saved_and_loaded_from_config_directory(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_directory = Path(temporary_directory) / "os-config" / "botyaraREC"
            settings = {
                "microphone_source": "alsa_input.test",
                "record_mic": False,
                "record_system": True,
                "output_directory": str(Path(temporary_directory) / "Videos"),
                "fps": 60,
                "resolution": "1280x720",
            }
            with patch("app_settings.get_config_dir", return_value=config_directory):
                app_settings.save_settings(settings)
                self.assertEqual(app_settings.load_settings(), settings)

            self.assertTrue((config_directory / "settings.json").is_file())
            self.assertFalse((Path.cwd() / "settings.json").exists())

    def test_missing_or_invalid_settings_return_defaults(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_directory = Path(temporary_directory) / "config"
            settings_file = config_directory / "settings.json"
            with patch("app_settings.get_config_dir", return_value=config_directory):
                self.assertEqual(app_settings.load_settings(), app_settings.DEFAULT_SETTINGS)

                config_directory.mkdir(parents=True)
                settings_file.write_text("{invalid json", encoding="utf-8")
                self.assertEqual(app_settings.load_settings(), app_settings.DEFAULT_SETTINGS)

    def test_unknown_fields_and_invalid_types_are_not_persisted(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_directory = Path(temporary_directory) / "config"
            with patch("app_settings.get_config_dir", return_value=config_directory):
                app_settings.save_settings(
                    {
                        "microphone_source": 42,
                        "record_mic": "false",
                        "record_system": False,
                        "output_directory": None,
                        "machine_specific_secret": "ignored",
                    }
                )
                saved = json.loads(
                    (config_directory / "settings.json").read_text(encoding="utf-8")
                )

            expected = dict(app_settings.DEFAULT_SETTINGS)
            expected["record_system"] = False
            self.assertEqual(saved, expected)

    def test_quality_settings_are_validated(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_directory = Path(temporary_directory) / "config"
            with patch("app_settings.get_config_dir", return_value=config_directory):
                app_settings.save_settings({"fps": 60, "resolution": "1920x1080"})
                self.assertEqual(app_settings.load_settings()["fps"], 60)
                self.assertEqual(app_settings.load_settings()["resolution"], "1920x1080")

                app_settings.save_settings({"fps": 999, "resolution": "8000x4000"})
                loaded = app_settings.load_settings()
                self.assertEqual(loaded["fps"], app_settings.DEFAULT_FPS)
                self.assertEqual(loaded["resolution"], "native")

                app_settings.save_settings({"fps": True, "resolution": 1080})
                loaded = app_settings.load_settings()
                self.assertEqual(loaded["fps"], app_settings.DEFAULT_FPS)
                self.assertEqual(loaded["resolution"], "native")


if __name__ == "__main__":
    unittest.main()
