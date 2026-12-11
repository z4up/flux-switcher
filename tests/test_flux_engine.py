"""Tests for the account logic. They use temporary folders and never touch your real launchers.

Run from the FluxPy folder:  python -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import engine  # noqa: E402
import updater  # noqa: E402

STEAM_VDF = (
    '"users"\n{\n'
    '\t"111"\n\t{\n\t\t"AccountName"\t\t"alice"\n\t\t"PersonaName"\t\t"Alice"\n'
    '\t\t"RememberPassword"\t\t"1"\n\t\t"MostRecent"\t\t"1"\n\t}\n'
    '\t"222"\n\t{\n\t\t"AccountName"\t\t"bob"\n\t\t"RememberPassword"\t\t"0"\n\t}\n}\n'
)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.patched = {}
        self.launched, self.regs = [], []
        self._set("DATA", self.root)
        self._set("PROFILES", self.root / "profiles")
        self._set("PLATFORMS_FILE", self.root / "platforms.json")
        self._set("SETTINGS_FILE", self.root / "settings.json")
        self._set("winreg", types.SimpleNamespace(REG_SZ=1, REG_DWORD=4))
        self._set("expand", lambda p: p.replace("%R%", str(self.root)))
        self._set("launch", lambda plat, cfg: self.launched.append(plat["name"]))
        self._set("close_apps", lambda names, timeout=10: None)
        self._set("is_running", lambda names, procs=None: False)
        self._set("reg_set", lambda path, name, data: self.regs.append((name, data)))

    def tearDown(self):
        for name, value in self.patched.items():
            setattr(engine, name, value)

    def _set(self, name, value):
        self.patched.setdefault(name, getattr(engine, name))
        setattr(engine, name, value)

    def make_steam(self):
        """A Steam install in an unusual folder, with two accounts in loginusers.vdf."""
        steam = self.root / "Games" / "Steam"
        (steam / "config").mkdir(parents=True)
        (steam / "steam.exe").write_text("exe")
        (steam / "config" / "loginusers.vdf").write_text(STEAM_VDF)
        cfg = engine.load_settings()
        cfg["paths"]["Steam"] = str(steam / "steam.exe")
        plat = {"name": "Steam", "mode": "steam", "exe": [], "kill": ["steam.exe"], "files": []}
        return plat, cfg, steam

    # ---- helpers ----
    def test_vdf_round_trip(self):
        data = engine.parse_vdf(STEAM_VDF)
        self.assertEqual(engine.parse_vdf(engine.dump_vdf(data)), data)

    def test_version_compare(self):
        self.assertGreater(updater._version_tuple("v1.10.0"), updater._version_tuple("1.9.9"))
        self.assertEqual(updater._version_tuple("1.1"), (1, 1, 0))

    # ---- Steam ----
    def test_steam_found_in_custom_folder_and_accounts_listed(self):
        plat, cfg, _ = self.make_steam()
        accounts = engine.steam_accounts(plat, cfg)
        self.assertEqual([a["name"] for a in accounts], ["alice", "bob"])
        self.assertFalse(accounts[1]["remember"])

    def test_steam_switch_makes_account_recent_and_relaunches(self):
        plat, cfg, _ = self.make_steam()
        engine.steam_switch(plat, cfg, "222")
        recent = [a["name"] for a in engine.steam_accounts(plat, cfg) if a["recent"]]
        self.assertEqual(recent, ["bob"])
        self.assertIn(("AutoLoginUser", {"v": "bob", "t": 1}), self.regs)
        self.assertEqual(self.launched, ["Steam"])

    def test_steam_add_new_clears_recent_account(self):
        plat, cfg, _ = self.make_steam()
        engine.steam_add_new(plat, cfg)
        self.assertFalse(any(a["recent"] for a in engine.steam_accounts(plat, cfg)))
        self.assertIn(("AutoLoginUser", {"v": "", "t": 1}), self.regs)

    def test_steam_unknown_account_is_reported(self):
        plat, cfg, _ = self.make_steam()
        with self.assertRaises(LookupError):
            engine.steam_switch(plat, cfg, "999")

    # ---- other launchers ----
    def make_launcher(self):
        (self.root / "cfg").mkdir()
        (self.root / "cfg" / "login.ini").write_text("ALICE")
        (self.root / "sess").mkdir()
        (self.root / "sess" / "a.txt").write_text("alice-session")
        (self.root / "app.json").write_text(json.dumps({"Client": {"Name": "alice@x.com"}}))
        return {
            "name": "Test", "kill": ["x.exe"], "exe": [],
            "files": ["%R%/cfg/login.ini", "%R%/sess", "JSON:%R%/app.json:Client.Name"],
        }

    def test_save_then_switch_restores_each_account(self):
        plat = self.make_launcher()
        engine.save_profile(plat, "Alice")
        (self.root / "cfg" / "login.ini").write_text("BOB")
        (self.root / "sess" / "a.txt").write_text("bob-session")
        (self.root / "app.json").write_text(json.dumps({"Client": {"Name": "bob@x.com"}}))
        engine.save_profile(plat, "Bob")

        engine.generic_switch(plat, engine.load_settings(), "Alice")
        self.assertEqual((self.root / "cfg" / "login.ini").read_text(), "ALICE")
        self.assertEqual((self.root / "sess" / "a.txt").read_text(), "alice-session")
        self.assertEqual(json.loads((self.root / "app.json").read_text())["Client"]["Name"], "alice@x.com")
        self.assertEqual(self.launched, ["Test"])

    def test_saving_with_nothing_signed_in_raises(self):
        with self.assertRaises(RuntimeError):
            engine.save_profile({"name": "Empty", "files": ["%R%/missing"]}, "X")
        self.assertFalse((self.root / "profiles" / "Empty" / "X").exists())

    def test_saved_accounts_show_the_current_one(self):
        plat = self.make_launcher()
        engine.save_profile(plat, "Alice")
        engine.save_profile(plat, "Bob")
        cfg = engine.load_settings()
        cfg["current"]["Test"] = "Alice"
        listed = {a["key"]: a["current"] for a in engine.accounts_for(plat, cfg)}
        self.assertEqual(listed, {"Alice": True, "Bob": False})


if __name__ == "__main__":
    unittest.main()
