"""Tests for the new settings. Windows start-up is checked without touching the real registry."""
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import engine  # noqa: E402


class SettingsTests(unittest.TestCase):
    def test_new_settings_have_defaults(self):
        cfg = engine.load_settings()
        self.assertTrue(cfg["close_to_tray"])
        self.assertTrue(cfg["confirm_close"])
        self.assertTrue(cfg["notify"])

    def test_startup_command_starts_in_tray(self):
        self.assertIn("--tray", engine.startup_command())

    def test_startup_needs_windows(self):
        original = engine.winreg
        engine.winreg = None
        try:
            self.assertFalse(engine.startup_enabled())
            with self.assertRaises(OSError):
                engine.set_startup(True)
        finally:
            engine.winreg = original


if __name__ == "__main__":
    unittest.main()
