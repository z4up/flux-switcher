"""flux engine: launchers, Steam, saved accounts, registry and processes. No GUI in here."""
import copy
import ctypes
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

try:
    import winreg
except ImportError:  # not Windows: the window still opens, switching is disabled
    winreg = None

DATA = Path(os.environ.get("APPDATA", str(Path.home()))) / "FluxSwitcher"
PROFILES, PLATFORMS_FILE, SETTINGS_FILE = DATA / "profiles", DATA / "platforms.json", DATA / "settings.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STEAM_KEY = "HKCU\\Software\\Valve\\Steam"
STREAM_APPS = ("obs64.exe", "obs32.exe", "streamlabs obs.exe", "xsplit.core.exe")

# "files" entries are: a file, a folder, "REG:<key>:<value>" or "JSON:<file>:<dotted.key>"
DEFAULT_PLATFORMS = {
    "Steam": {
        "mode": "steam", "color": "#66C0F4",
        "exe": ["%ProgramFiles(x86)%\\Steam\\steam.exe", "%ProgramFiles%\\Steam\\steam.exe"],
        "kill": ["steam.exe", "steamwebhelper.exe"],
    },
    "Epic Games": {
        "color": "#E8EFED",
        "exe": ["%ProgramFiles(x86)%\\Epic Games\\Launcher\\Portal\\Binaries\\Win32\\EpicGamesLauncher.exe",
                "%ProgramFiles(x86)%\\Epic Games\\Launcher\\Portal\\Binaries\\Win64\\EpicGamesLauncher.exe"],
        "kill": ["EpicGamesLauncher.exe"],
        "files": ["%LocalAppData%\\EpicGamesLauncher\\Saved\\Config\\WindowsEditor\\GameUserSettings.ini",
                  "REG:HKCU\\Software\\Epic Games\\Unreal Engine\\Identifiers:AccountId"],
    },
    "Riot Games": {
        "color": "#FF4655",
        "exe": ["C:\\Riot Games\\Riot Client\\RiotClientServices.exe"],
        "kill": ["LeagueClient.exe", "VALORANT.exe", "LoR.exe", "RiotClientServices.exe", "RiotClientUx.exe",
                 "RiotClientUxRender.exe"],
        "files": ["%LocalAppData%\\Riot Games\\Riot Client\\Data\\Cookies",
                  "%LocalAppData%\\Riot Games\\Riot Client\\Data\\Sessions",
                  "%LocalAppData%\\Riot Games\\Riot Client\\Data\\RiotGamesPrivateSettings.yaml",
                  "%LocalAppData%\\Riot Games\\Riot Client\\Data\\RiotClientPrivateSettings.yaml",
                  "%LocalAppData%\\Riot Games\\Riot Client\\Config\\RiotClientSettings.yaml"],
    },
    "Battle.net": {
        "color": "#00AEFF",
        "exe": ["%ProgramFiles(x86)%\\Battle.net\\Battle.net.exe"],
        "kill": ["Battle.net.exe"],
        "files": ["JSON:%AppData%\\Battle.net\\Battle.net.config:Client.SavedAccountNames"],
    },
    "Ubisoft Connect": {
        "color": "#0070FF",
        "exe": ["%ProgramFiles(x86)%\\Ubisoft\\Ubisoft Game Launcher\\upc.exe"],
        "kill": ["upc.exe", "UplayService.exe", "UplayWebCore.exe"],
        "files": ["%LocalAppData%\\Ubisoft Game Launcher\\ConnectSecureStorage.dat",
                  "%LocalAppData%\\Ubisoft Game Launcher\\settings.yaml",
                  "%LocalAppData%\\Ubisoft Game Launcher\\user.dat"],
    },
}


# ───────────────────────── files and settings ─────────────────────────
LOG_FILE = DATA / "flux.log"


def setup_logging():
    """Errors and key actions go to flux.log in the data folder."""
    DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=str(LOG_FILE), level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")


def expand(p):
    return os.path.expandvars(p)


def safe(s):
    return re.sub(r'[\\/:*?"<>|]', "", s).strip()[:40]


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text("utf-8-sig"))
    except Exception:
        return default


def write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")


def load_platforms():
    if not PLATFORMS_FILE.exists():
        write_json(PLATFORMS_FILE, DEFAULT_PLATFORMS)
    plats = read_json(PLATFORMS_FILE, None) or copy.deepcopy(DEFAULT_PLATFORMS)
    for name, p in plats.items():
        p["name"] = name
        p.setdefault("kill", [])
        p.setdefault("files", [])
    return plats


def load_settings():
    cfg = {"streamer": False, "offline": False, "current": {}, "paths": {}, "auto_update": True,
           "close_to_tray": True, "confirm_close": True, "notify": True}
    cfg.update(read_json(SETTINGS_FILE, {}))
    return cfg


def save_settings(cfg):
    write_json(SETTINGS_FILE, cfg)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup_command():
    """What Windows runs at sign-in: flux in the tray, without opening the window."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --tray'
    script = Path(__file__).resolve().with_name("flux.py")
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = pyw if pyw.exists() else Path(sys.executable)
    return f'"{exe}" "{script}" --tray'


def startup_enabled():
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "flux")
        return True
    except OSError:
        return False


def set_startup(on):
    if winreg is None:
        raise OSError("Start-up settings only work on Windows.")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "flux", 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(k, "flux")
            except FileNotFoundError:
                pass


# ───────────────────────── registry and json values ─────────────────────────
def _split(path):
    hive, sub = path.split("\\", 1)
    return {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[hive], sub


def reg_get(path, name):
    try:
        hive, sub = _split(path)
        with winreg.OpenKey(hive, sub) as k:
            v, t = winreg.QueryValueEx(k, name)
        return {"hex": v.hex(), "t": t} if isinstance(v, bytes) else {"v": v, "t": t}
    except Exception:
        return None


def reg_str(path, name):
    d = reg_get(path, name)
    return d["v"] if d and isinstance(d.get("v"), str) else None


def reg_set(path, name, data):
    hive, sub = _split(path)
    if data is None:  # the saved account had no such value, so remove it
        try:
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, name)
        except OSError:
            pass
        return
    v = bytes.fromhex(data["hex"]) if "hex" in data else data["v"]
    with winreg.CreateKeyEx(hive, sub, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, data["t"], v)


def json_get(path, dotted):
    try:
        d = json.loads(Path(expand(path)).read_text("utf-8-sig"))
        for part in dotted.split("."):
            d = d[part]
        return {"v": d}
    except Exception:
        return None


def json_set(path, dotted, data):
    p = Path(expand(path))
    d, parts = read_json(p, {}), dotted.split(".")
    node = d
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    if data is None:
        node.pop(parts[-1], None)
    else:
        node[parts[-1]] = data["v"]
    write_json(p, d)


# ───────────────────────── processes ─────────────────────────
class _Entry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


def process_names():
    """Lower-case names of every running program. Takes a few milliseconds and starts no subprocess."""
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        snap = k32.CreateToolhelp32Snapshot(2, 0)  # 2 = all processes
        entry = _Entry()
        entry.dwSize = ctypes.sizeof(entry)
        names = set()
        more = k32.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            names.add(entry.szExeFile.lower())
            more = k32.Process32NextW(snap, ctypes.byref(entry))
        k32.CloseHandle(snap)
        return names
    except Exception:
        return set()


def is_running(names, procs=None):
    procs = process_names() if procs is None else procs
    return any(n.lower() in procs for n in names)


def close_apps(names, timeout=10):
    procs = process_names()
    for n in names:
        if n.lower() in procs:
            subprocess.run(["taskkill", "/F", "/T", "/IM", n], capture_output=True, creationflags=NO_WINDOW)
    end = time.time() + timeout
    while is_running(names) and time.time() < end:
        time.sleep(0.3)


# ───────────────────────── finding and starting programs ─────────────────────────
def find_exe(plat, cfg):
    """The path you picked, then (for Steam) the registry, then the usual folders."""
    custom = cfg["paths"].get(plat["name"])
    if custom and Path(custom).is_file():
        return custom
    if plat.get("mode") == "steam":
        for value, tail in (("SteamExe", ""), ("SteamPath", "steam.exe")):
            raw = reg_str(STEAM_KEY, value)
            if raw:
                p = raw.replace("/", "\\")
                p = p.rstrip("\\") + "\\" + tail if tail else p
                if Path(p).is_file():
                    return p
    exes = plat.get("exe", [])
    for e in [exes] if isinstance(exes, str) else exes:
        if Path(expand(e)).is_file():
            return expand(e)
    return None


def launch(plat, cfg):
    exe = find_exe(plat, cfg)
    if not exe:
        raise FileNotFoundError(f"Couldn't find {plat['name']}. Set its program path in Settings.")
    subprocess.Popen([exe], cwd=str(Path(exe).parent))


# ───────────────────────── Steam ─────────────────────────
def parse_vdf(text):
    tokens = re.findall(r'"((?:[^"\\]|\\.)*)"|([{}])', text)
    pos = 0

    def block():
        nonlocal pos
        d = {}
        while pos < len(tokens):
            s, brace = tokens[pos]
            pos += 1
            if brace == "}":
                return d
            if pos >= len(tokens):
                break
            s2, b2 = tokens[pos]
            pos += 1
            d[s] = block() if b2 == "{" else s2
        return d

    return block()


def dump_vdf(d, depth=0):
    tab, out = "\t" * depth, ""
    for k, v in d.items():
        if isinstance(v, dict):
            out += f'{tab}"{k}"\n{tab}{{\n{dump_vdf(v, depth + 1)}{tab}}}\n'
        else:
            out += f'{tab}"{k}"\t\t"{v}"\n'
    return out


def steam_dir(plat, cfg):
    """Steam's folder, wherever it is installed."""
    custom = cfg["paths"].get(plat["name"])
    if custom and Path(custom).is_file():
        return Path(custom).parent
    raw = reg_str(STEAM_KEY, "SteamPath")
    if raw and Path(raw.replace("/", "\\")).is_dir():
        return Path(raw.replace("/", "\\"))
    exe = find_exe(plat, cfg)
    return Path(exe).parent if exe else None


def _login_file(plat, cfg):
    d = steam_dir(plat, cfg)
    if not d:
        raise FileNotFoundError("Couldn't find Steam. Set its program path in Settings.")
    return d / "config" / "loginusers.vdf"


def steam_accounts(plat, cfg):
    try:
        users = parse_vdf(_login_file(plat, cfg).read_text("utf-8", errors="ignore")).get("users", {})
    except OSError:
        return []
    out = [dict(id=sid, name=u.get("AccountName", "?"), persona=u.get("PersonaName") or u.get("AccountName", "?"),
                recent=u.get("MostRecent") == "1", remember=u.get("RememberPassword") == "1",
                ts=int(u.get("Timestamp", "0") or 0)) for sid, u in users.items()]
    return sorted(out, key=lambda a: (not a["recent"], -a["ts"]))


def steam_stop(plat, cfg):
    exe = find_exe(plat, cfg)
    if not exe:
        raise FileNotFoundError("Couldn't find steam.exe. Set its program path in Settings.")
    if is_running(plat["kill"]):  # ask Steam to quit politely first
        subprocess.run([exe, "-shutdown"], creationflags=NO_WINDOW)
        end = time.time() + 12
        while is_running(plat["kill"]) and time.time() < end:
            time.sleep(0.4)
        close_apps(plat["kill"])


def steam_switch(plat, cfg, sid):
    steam_stop(plat, cfg)
    f = _login_file(plat, cfg)
    data = parse_vdf(f.read_text("utf-8", errors="ignore"))
    users = data.get("users", {})
    if sid not in users:
        raise LookupError("That account isn't in Steam's list any more. Press refresh.")
    shutil.copy2(f, str(f) + ".bak")
    for k, u in users.items():
        u["MostRecent"] = "1" if k == sid else "0"
    me = users[sid]
    me.update(RememberPassword="1", AllowAutoLogin="1", WantsOfflineMode="1" if cfg["offline"] else "0")
    if cfg["offline"]:
        me["SkipOfflineModeWarning"] = "1"
    f.write_text(dump_vdf(data), "utf-8")
    reg_set(STEAM_KEY, "AutoLoginUser", {"v": me["AccountName"], "t": winreg.REG_SZ})
    reg_set(STEAM_KEY, "RememberPassword", {"v": 1, "t": winreg.REG_DWORD})
    launch(plat, cfg)


def steam_add_new(plat, cfg):
    """Open Steam on the sign-in screen so a new account can log in."""
    steam_stop(plat, cfg)
    f = _login_file(plat, cfg)
    if f.exists():
        data = parse_vdf(f.read_text("utf-8", errors="ignore"))
        if "users" in data:
            shutil.copy2(f, str(f) + ".bak")
            for u in data["users"].values():
                u["MostRecent"] = "0"
            f.write_text(dump_vdf(data), "utf-8")
    reg_set(STEAM_KEY, "AutoLoginUser", {"v": "", "t": winreg.REG_SZ})
    reg_set(STEAM_KEY, "RememberPassword", {"v": 0, "t": winreg.REG_DWORD})
    launch(plat, cfg)


# ───────────────────────── every other launcher ─────────────────────────
def _source(src):
    """('reg'|'json', first, second) for REG:/JSON: entries, otherwise ('path', src, None)."""
    for prefix, kind in (("REG:", "reg"), ("JSON:", "json")):
        if src.startswith(prefix):
            first, second = src[len(prefix):].rsplit(":", 1)
            return kind, first, second
    return "path", src, None


def save_profile(plat, label):
    """Save whoever is signed in right now. Returns how many files were skipped (in use)."""
    dest = PROFILES / safe(plat["name"]) / label
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    values, captured, skipped = {}, 0, 0
    for i, src in enumerate(plat["files"]):
        kind, a, b = _source(src)
        try:
            if kind in ("reg", "json"):
                values[str(i)] = reg_get(a, b) if kind == "reg" else json_get(a, b)
                captured += values[str(i)] is not None
            else:
                s = Path(expand(a))
                if s.is_dir():
                    shutil.copytree(s, dest / f"p{i}")
                    captured += 1
                elif s.is_file():
                    shutil.copy2(s, dest / f"p{i}")
                    captured += 1
        except OSError:
            skipped += 1  # file locked by the launcher
    if not captured:
        shutil.rmtree(dest, ignore_errors=True)
        raise RuntimeError("Nothing to save yet. Sign in to this launcher first, then try again.")
    write_json(dest / "meta.json", {"values": values, "saved": datetime.now().strftime("%d %b %Y, %H:%M")})
    return skipped


def generic_switch(plat, cfg, label):
    prof = PROFILES / safe(plat["name"]) / label
    meta = read_json(prof / "meta.json", None)
    if meta is None:
        raise FileNotFoundError("That saved account is missing. Save it again.")
    close_apps(plat["kill"])
    for i, src in enumerate(plat["files"]):
        kind, a, b = _source(src)
        if kind == "reg":
            reg_set(a, b, meta["values"].get(str(i)))
        elif kind == "json":
            json_set(a, b, meta["values"].get(str(i)))
        else:
            target, saved = Path(expand(a)), prof / f"p{i}"
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            elif target.exists():
                target.unlink()
            if saved.is_dir():
                shutil.copytree(saved, target)
            elif saved.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(saved, target)
    launch(plat, cfg)


def run_switch(plat, cfg, key):
    if winreg is None:
        raise RuntimeError("Switching only works on Windows.")
    if plat.get("mode") == "steam":
        steam_switch(plat, cfg, key)
    else:
        generic_switch(plat, cfg, key)


def accounts_for(plat, cfg):
    """Every account of a launcher as plain dicts, ready for the window to show."""
    name = plat["name"]
    if plat.get("mode") == "steam":
        d = steam_dir(plat, cfg)
        return [dict(plat=name, key=a["id"], title=a["persona"], who="@" + a["name"], login=a["name"],
                     sub="@" + a["name"] + ("" if a["remember"] else "  needs password"), current=a["recent"],
                     steam=True, img=str(d / "config" / "avatarcache" / f"{a['id']}.png") if d else None)
                for a in steam_accounts(plat, cfg)]
    out, base = [], PROFILES / safe(name)
    folders = sorted(base.iterdir()) if base.exists() else []
    for d in folders:
        meta = read_json(d / "meta.json", None)
        if meta:
            out.append(dict(plat=name, key=d.name, title=d.name, who=d.name, login="", sub="Saved " + meta.get("saved", ""),
                            current=cfg["current"].get(name) == d.name, steam=False, img=None))
    return out


# ───────────────────────── shortcuts and command line ─────────────────────────
def make_shortcut(plat_name, key, label):
    """A desktop shortcut that switches to one account with a double-click."""
    frozen = getattr(sys, "frozen", False)
    exe = sys.executable if frozen else sys.executable.replace("python.exe", "pythonw.exe")
    script = "" if frozen else f'"{Path(sys.argv[0]).resolve()}" '
    args = f'{script}--switch "{plat_name}" "{key}"'
    desk = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
    desk = desk if desk.exists() else DATA
    name = f"{safe(plat_name)} - {safe(label)}"

    def quote(s):  # PowerShell single-quoted string
        return "'" + s.replace("'", "''") + "'"

    link = desk / f"{name}.lnk"
    command = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({quote(str(link))});"
               f"$s.TargetPath={quote(exe)};$s.Arguments={quote(args)};"
               f"$s.WorkingDirectory={quote(str(Path(exe).parent))};$s.Save()")
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", command], check=True, capture_output=True,
                       creationflags=NO_WINDOW)
        return link
    except (OSError, subprocess.CalledProcessError):
        bat = desk / f"{name}.bat"
        bat.write_text(f'@echo off\r\nstart "" "{exe}" {args}\r\n', "utf-8")
        return bat


def cli_switch(launcher, account):
    """Used by desktop shortcuts. Returns an error message, or None when it worked."""
    try:
        plats, cfg = load_platforms(), load_settings()
        plat = next((p for n, p in plats.items() if n.lower() == launcher.lower()), None)
        if not plat:
            return f"There is no launcher called {launcher}."
        key = account
        if plat.get("mode") == "steam":
            acc = next((a for a in steam_accounts(plat, cfg)
                        if account.lower() in (a["id"], a["name"].lower(), a["persona"].lower())), None)
            if not acc:
                return f"No Steam account called {account}."
            key = acc["id"]
        run_switch(plat, cfg, key)
    except Exception as e:
        return str(e)
    return None


def message_box(title, text):
    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
    except Exception:
        print(title + ": " + text)
