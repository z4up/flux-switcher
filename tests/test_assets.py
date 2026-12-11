"""The logo files the app, the installer and the website rely on must exist."""
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class AssetTests(unittest.TestCase):
    def test_png_files_exist(self):
        for rel in ("assets/icon-256.png", "docs/assets/icon.png", "docs/assets/favicon.png"):
            data = (ROOT / rel).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", rel)

    def test_windows_icon_has_several_sizes(self):
        data = (ROOT / "assets/icon.ico").read_bytes()
        self.assertEqual(data[:4], b"\x00\x00\x01\x00")
        self.assertGreaterEqual(struct.unpack("<H", data[4:6])[0], 5)


if __name__ == "__main__":
    unittest.main()
