"""Checks GitHub for a newer flux release and installs it.

A downloaded flux.exe replaces the running one. A source install gets the new files copied over it.
In both cases a small script waits until flux has closed, then starts the new version.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "1.2.1"  # bump this for every release, and tag the release with the same number (v1.2.1)
REPO = "z4up/flux-switcher"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
ROOT = Path(__file__).resolve().parent
UPDATE_DIR = Path(tempfile.gettempdir()) / "flux-update"
MIN_EXE_BYTES = 1_000_000
NO_WINDOW = 0x08000000        # CREATE_NO_WINDOW
NEW_GROUP = 0x00000200        # CREATE_NEW_PROCESS_GROUP


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def _is_onedir():
    """True for the folder build (flux\\flux.exe + flux\\_internal). It starts without unpacking anything to Temp."""
    return is_frozen() and (Path(sys.executable).parent / "_internal").is_dir()


def _version_tuple(text):
    nums = []
    for piece in text.lstrip("vV").split(".")[:3]:
        digits = "".join(ch for ch in piece if ch.isdigit())
        nums.append(int(digits or 0))
    return tuple(nums + [0] * (3 - len(nums)))


def _get(url, timeout=20, accept=None):
    headers = {"User-Agent": f"flux/{VERSION}"}
    if accept:
        headers["Accept"] = accept
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def latest_release():
    """The newest release if it's newer than this version, otherwise None.
    Raises an error when GitHub can't be reached."""
    with _get(API, accept="application/vnd.github+json") as r:
        data = json.loads(r.read().decode("utf-8"))
    tag = data.get("tag_name") or ""
    if not tag or _version_tuple(tag) <= _version_tuple(VERSION):
        return None
    urls = {a.get("name", "").lower(): a.get("browser_download_url") for a in data.get("assets", [])}
    return {"version": tag.lstrip("vV"), "page": data.get("html_url") or PAGE,
            "folder_url": urls.get("flux-windows.zip"), "exe_url": urls.get("flux.exe"),
            "zip_url": data.get("zipball_url")}


def _download(url, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with _get(url, timeout=60) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f, 256 * 1024)
    return dest


def _check_exe(path):
    with open(path, "rb") as f:
        head = f.read(2)
    if path.stat().st_size < MIN_EXE_BYTES or head != b"MZ":
        raise ValueError("The downloaded file isn't a valid flux.exe. Try again later.")


def _header():
    return "@echo off\r\nchcp 65001 >nul\r\n"


def _exe_script(target, new):
    """Waits for flux to close, swaps the exe, starts it. Falls back to the old exe if anything fails."""
    return _header() + f'''set "TARGET={target}"
set "NEW={new}"
ping -n 3 127.0.0.1 >nul
set /a TRIES=0
:retry
set /a TRIES+=1
move /Y "%TARGET%" "%TARGET%.old" >nul 2>&1
if errorlevel 1 (
  if %TRIES% GEQ 30 goto failed
  ping -n 2 127.0.0.1 >nul
  goto retry
)
move /Y "%NEW%" "%TARGET%" >nul 2>&1
if errorlevel 1 (
  move /Y "%TARGET%.old" "%TARGET%" >nul 2>&1
  goto failed
)
start "" "%TARGET%"
exit /b 0
:failed
if not exist "%TARGET%" move /Y "%TARGET%.old" "%TARGET%" >nul 2>&1
if exist "%TARGET%" start "" "%TARGET%"
exit /b 1
'''.replace("\n", "\r\n")


def _source_script(src, dst, main_py, python_exe):
    """Copies the new source files over this folder, then starts flux again."""
    return _header() + f'''ping -n 3 127.0.0.1 >nul
robocopy "{src}" "{dst}" /E /R:5 /W:1 /NFL /NDL /NJH /NJS /NP >nul
start "" "{python_exe}" "{main_py}"
exit /b 0
'''.replace("\n", "\r\n")


def _folder_script(src, dst):
    """Waits for flux to close, copies the new folder over the installed one, starts it again.
    Retries while files are still locked."""
    return _header() + f'''ping -n 3 127.0.0.1 >nul
set "SRC={src}"
set "DST={dst}"
set /a TRIES=0
:retry
set /a TRIES+=1
robocopy "%SRC%" "%DST%" /E /R:0 /W:0 /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (
  if %TRIES% GEQ 30 goto failed
  ping -n 2 127.0.0.1 >nul
  goto retry
)
start "" "%DST%\\flux.exe"
exit /b 0
:failed
exit /b 1
'''.replace("\n", "\r\n")


def _pythonw():
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.exists() else exe)


def prepare(release):
    """Downloads the new version and writes the script that installs it. Returns the script's path."""
    shutil.rmtree(UPDATE_DIR, ignore_errors=True)
    UPDATE_DIR.mkdir(parents=True)
    script = UPDATE_DIR / "apply.bat"
    if _is_onedir():
        if not release.get("folder_url"):
            raise RuntimeError("This release has no flux-windows.zip attached yet.")
        archive = _download(release["folder_url"], UPDATE_DIR / "flux-windows.zip")
        if not zipfile.is_zipfile(archive):
            raise ValueError("The downloaded update isn't a valid zip file. Try again later.")
        unpacked = UPDATE_DIR / "unpacked"
        with zipfile.ZipFile(archive) as z:
            z.extractall(unpacked)
        folder = unpacked / "flux"
        if not (folder / "flux.exe").is_file():
            raise ValueError("The downloaded update has no flux.exe inside it.")
        script.write_text(_folder_script(folder, Path(sys.executable).parent), "utf-8")
    elif is_frozen():
        if not release.get("exe_url"):
            raise RuntimeError("This release has no flux.exe attached yet.")
        new = _download(release["exe_url"], UPDATE_DIR / "flux_new.exe")
        _check_exe(new)
        script.write_text(_exe_script(Path(sys.executable), new), "utf-8")
    else:
        if not release.get("zip_url"):
            raise RuntimeError("This release has no source code attached.")
        archive = _download(release["zip_url"], UPDATE_DIR / "source.zip")
        if not zipfile.is_zipfile(archive):
            raise ValueError("The downloaded source isn't a valid zip file. Try again later.")
        src = UPDATE_DIR / "source"
        with zipfile.ZipFile(archive) as z:
            z.extractall(src)
        folders = [p for p in src.iterdir() if p.is_dir()]   # GitHub wraps the code in one folder
        if not folders:
            raise ValueError("The downloaded source is empty.")
        script.write_text(_source_script(folders[0], ROOT, ROOT / "flux.py", _pythonw()), "utf-8")
    return script


def start_update(script):
    """Runs the script in a hidden process. flux should quit right after this."""
    subprocess.Popen(["cmd", "/c", str(script)], creationflags=NO_WINDOW | NEW_GROUP,
                     close_fds=True, cwd=str(UPDATE_DIR))


def cleanup_old():
    """Removes the old exe left behind by the last update (it can't be deleted while it ran)."""
    if is_frozen():
        try:
            Path(sys.executable + ".old").unlink()
        except OSError:
            pass
