import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app_paths


class AppPathsTests(unittest.TestCase):
    def test_linux_paths_respect_xdg_directories(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            environment = {
                "HOME": str(root / "home"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "XDG_CACHE_HOME": str(root / "cache"),
            }
            with patch.dict(os.environ, environment, clear=True):
                with patch.object(sys, "platform", "linux"):
                    self.assertEqual(
                        app_paths.get_config_dir(), root / "config" / "botyaraREC"
                    )
                    self.assertEqual(
                        app_paths.get_cache_dir(), root / "cache" / "botyaraREC"
                    )

    def test_linux_paths_use_home_defaults(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            home = Path(temporary_directory) / "home"
            with patch.dict(os.environ, {"HOME": str(home)}, clear=True):
                with patch.object(sys, "platform", "linux"):
                    self.assertEqual(
                        app_paths.get_config_dir(), home / ".config" / "botyaraREC"
                    )
                    self.assertEqual(
                        app_paths.get_cache_dir(), home / ".cache" / "botyaraREC"
                    )

    def test_resource_path_uses_source_location_not_working_directory(self):
        expected_root = Path(app_paths.__file__).resolve().parent
        self.assertEqual(app_paths.resource_path(), expected_root)
        self.assertEqual(
            app_paths.resource_path("assets/icon.png"),
            expected_root / "assets" / "icon.png",
        )

    def test_resource_path_uses_pyinstaller_bundle_directory(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            bundle_root = Path(temporary_directory)
            with patch.object(sys, "_MEIPASS", str(bundle_root), create=True):
                self.assertEqual(
                    app_paths.resource_path("assets/icon.png"),
                    bundle_root / "assets" / "icon.png",
                )


if __name__ == "__main__":
    unittest.main()
