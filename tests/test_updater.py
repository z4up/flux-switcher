"""Tests for the update logic. No network access: GitHub's answer is faked."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import updater  # noqa: E402


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_release(tag):
    body = {
        "tag_name": tag,
        "html_url": "https://example.com/release",
        "zipball_url": "https://example.com/source.zip",
        "assets": [{"name": "flux.exe", "browser_download_url": "https://example.com/flux.exe"},
                   {"name": "flux-windows.zip", "browser_download_url": "https://example.com/flux-windows.zip"}],
    }
    return FakeResponse(json.dumps(body).encode("utf-8"))


class UpdaterTests(unittest.TestCase):
    def test_version_compare(self):
        self.assertGreater(updater._version_tuple("v1.10.0"), updater._version_tuple("1.9.9"))
        self.assertEqual(updater._version_tuple("1.1"), (1, 1, 0))

    def test_newer_release_is_found_with_its_exe(self):
        with mock.patch.object(updater, "_get", return_value=fake_release("v9.0.0")):
            rel = updater.latest_release()
        self.assertEqual(rel["version"], "9.0.0")
        self.assertEqual(rel["exe_url"], "https://example.com/flux.exe")
        self.assertEqual(rel["folder_url"], "https://example.com/flux-windows.zip")

    def test_same_version_means_no_update(self):
        with mock.patch.object(updater, "_get", return_value=fake_release("v" + updater.VERSION)):
            self.assertIsNone(updater.latest_release())

    def test_exe_script_swaps_and_restarts(self):
        script = updater._exe_script(Path(r"C:\Apps\flux.exe"), Path(r"C:\Temp\flux_new.exe"))
        self.assertIn(r'set "TARGET=C:\Apps\flux.exe"', script)
        self.assertIn(r'set "NEW=C:\Temp\flux_new.exe"', script)
        self.assertIn('start "" "%TARGET%"', script)
        self.assertNotIn("timeout /t", script)   # timeout needs a console, so ping is used instead

    def test_source_script_copies_then_starts(self):
        script = updater._source_script(Path(r"C:\Temp\src"), Path(r"C:\Apps\flux"), Path(r"C:\Apps\flux\flux.py"), "pythonw.exe")
        self.assertIn("robocopy", script)
        self.assertLess(script.index("robocopy"), script.index("start"))

    def test_folder_script_retries_then_starts_new_flux(self):
        script = updater._folder_script(Path(r"C:\Temp\new\flux"), Path(r"C:\Apps\flux"))
        self.assertIn("robocopy", script)
        self.assertIn("goto retry", script)
        self.assertIn(r'start "" "%DST%\flux.exe"', script)

    def test_bad_exe_is_rejected(self):
        bad = Path(tempfile.mkdtemp()) / "flux_new.exe"
        bad.write_bytes(b"not an exe")
        with self.assertRaises(ValueError):
            updater._check_exe(bad)


if __name__ == "__main__":
    unittest.main()
