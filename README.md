<p align="center"><img src="docs/assets/icon.png" width="120" alt="flux logo"></p>

<h1 align="center">flux</h1>

<p align="center">
  A fast account switcher for game launchers on Windows.<br>
  Save your accounts once, then switch between them in one click.
</p>

<p align="center">
  <a href="https://github.com/z4up/flux-switcher/releases/latest"><img src="https://img.shields.io/github/v/release/z4up/flux-switcher" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/z4up/flux-switcher" alt="License"></a>
  <img src="https://img.shields.io/badge/platform-Windows-0078D6" alt="Windows">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB" alt="Python 3.10+">
  <a href="https://github.com/z4up/flux-switcher/stargazers"><img src="https://img.shields.io/github/stars/z4up/flux-switcher?style=social" alt="Stars"></a>
</p>

<p align="center">
  <a href="https://z4up.github.io/flux-switcher/"><b>Website</b></a> &nbsp;·&nbsp;
  <a href="https://github.com/z4up/flux-switcher/releases/latest"><b>Download</b></a> &nbsp;·&nbsp;
  <a href="https://github.com/z4up/flux-switcher/issues"><b>Report a problem</b></a>
</p>

<!-- Add a screenshot at docs/screenshot.png, then remove the comment marks below:
<p align="center"><img src="docs/screenshot.png" alt="flux screenshot" width="800"></p>
-->

---

## Why flux?

Logging out and back in to every game account wastes time. flux remembers who is signed in to each launcher and puts the right account back in seconds.

- **One-click switching.** flux closes the launcher, restores the saved login, and opens it again.
- **No passwords stored.** flux only copies the login files and registry values a launcher uses to remember who is signed in.
- **Steam, done properly.** Finds Steam wherever it's installed, lists every account you've signed in to, and adds new ones from inside the app.
- **Desktop shortcuts** that switch straight to one account with a double-click.
- **Streamer mode** hides usernames and IDs, and turns on by itself while OBS or XSplit is open.
- **Runs in the tray.** Start flux with Windows, keep it in the tray when you close the window, and switch from the tray menu.
- **Self-updating.** flux checks GitHub when it starts. When a newer version is out, press **Update** and flux downloads it, restarts, and opens the new version. You can turn the check off in Settings.

## Supported launchers

| Launcher | Saving accounts | Notes |
|---|---|---|
| Steam | Add new account (inside flux) | Finds Steam automatically. Tick **Remember me** when you sign in. |
| Epic Games | Save current account | |
| Riot Games | Save current account | |
| Battle.net | Save current account | |
| Ubisoft Connect | Save current account | |

Adding another launcher takes a few lines in `platforms.json`. See [Adding a launcher](#adding-a-launcher).

## Install

**Option 1: download the app.** Go to [Releases](https://github.com/z4up/flux-switcher/releases/latest), download `flux-windows.zip`, extract it, and run `flux.exe` inside the `flux` folder. Nothing to install.

**Option 2: run from source.** You need Python 3.10 or newer on Windows.

```bat
git clone https://github.com/z4up/flux-switcher.git
cd flux-switcher
pip install -r requirements.txt
python flux.py
```

Or double-click `run.bat`, which installs what flux needs and starts it.

## How to use it

1. Pick a launcher on the left.
2. **Other launchers:** sign in the normal way, press **Save current account**, and give it a name.
3. **Steam:** press **Add new account**. Steam reopens on the sign-in screen. Sign in and tick **Remember me**. flux picks the account up by itself.
4. Press **Switch** on any saved account.

If a launcher is installed somewhere unusual, open **Settings** and press **Browse** next to it to point flux at the program.

## Your data

Everything lives in `%APPDATA%\FluxSwitcher`:

| File or folder | What it holds |
|---|---|
| `platforms.json` | The launcher list. Edit it to add or change launchers. |
| `settings.json` | Your preferences and program paths. |
| `profiles\` | The saved login files of your accounts. |

> **Keep `profiles\` private.** The saved login files give access to those accounts. Don't share that folder or upload it anywhere.

Errors and key actions are written to `flux.log` in the same folder. Attach it when you report a problem.

## Adding a launcher

Add an entry to `platforms.json`:

```json
"My Launcher": {
  "color": "#FF8800",
  "exe": ["%ProgramFiles%\\My Launcher\\launcher.exe"],
  "kill": ["launcher.exe"],
  "files": [
    "%LocalAppData%\\MyLauncher\\session.dat",
    "REG:HKCU\\Software\\MyLauncher:UserId",
    "JSON:%AppData%\\MyLauncher\\config.json:account.name"
  ]
}
```

- `exe`: where to find the program. The first path that exists is used.
- `kill`: programs to close before switching.
- `files`: a file, a folder, a registry value (`REG:`), or a value inside a JSON file (`JSON:`).

## Building an .exe

Run `build.bat`. It creates `dist\flux-windows.zip`, the file you upload to a release.

Releases are built automatically when you push a version tag, such as `v1.2.1`. The tag must match `VERSION` in `updater.py`.

## Running the tests

```bat
python -m unittest discover -s tests -v
```

The tests cover the account logic (Steam files, saving and switching) without touching your real launchers.

## Contributing

Bug reports, ideas, and pull requests are welcome. For a new launcher, a `platforms.json` entry that works on your PC is a great contribution. Open an [issue](https://github.com/z4up/flux-switcher/issues) first if you plan a big change.

## Disclaimer

flux isn't made by or affiliated with Valve, Epic Games, Riot Games, Blizzard, or Ubisoft. Check the terms of service of the launchers you use. Use flux at your own risk.

## License

Released under the [MIT License](LICENSE).
