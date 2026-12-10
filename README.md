# flux

A fast account switcher for game launchers on Windows. Sign in to each account once, save it, then switch between them with one click.

Works with **Steam, Epic Games, Riot Games, Battle.net and Ubisoft Connect**. Each launcher is defined in a small JSON file, so you can add your own.

## Features

- **One-click switching.** flux closes the launcher, puts the saved login back and opens it again.
- **No passwords are stored.** flux only copies the login files and registry values a launcher uses to remember who is signed in.
- **Steam, done properly.** Finds Steam wherever it's installed, lists every account you've signed in to, and adds new ones from inside the app.
- **Desktop shortcuts** that switch to one account with a double-click.
- **Streamer mode** hides usernames and IDs, and turns on by itself while OBS or XSplit is open.
- **Update checks.** flux checks GitHub when it starts and shows a button when a newer version is out. You can turn this off in Settings.

## Install

**Option 1: download.** Go to [Releases](../../releases), download `flux.exe` and run it.

**Option 2: run from source.** You need Python 3.10 or newer on Windows.

```bat
git clone https://github.com/YOUR_USERNAME/flux.git
cd flux
pip install -r requirements.txt
python flux.py
```

Or double-click `run.bat`.

## How to use it

1. Pick a launcher on the left.
2. **Other launchers:** sign in to the account in the launcher the normal way, then press **Save current account** and give it a name.
3. **Steam:** press **Add new account**. Steam reopens on the sign-in screen. Sign in and tick **Remember me**. flux picks the account up by itself.
4. Press **Switch** on any saved account.

If a launcher is installed somewhere unusual, open **Settings** and press **Browse** next to it to point flux at the program.

## Your data

Everything lives in `%APPDATA%\FluxSwitcher`:

- `platforms.json`: the launcher list. Edit it to add or change launchers.
- `settings.json`: your preferences and program paths.
- `profiles\`: the saved login files of your accounts.

The saved login files give access to those accounts. **Don't share this folder**, and don't upload it anywhere.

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
- `files`: a file, a folder, a registry value (`REG:`) or a value inside a JSON file (`JSON:`).

## Building an .exe

Run `build.bat`. The program is written to `dist\flux.exe`.

Releases are built automatically when you push a tag such as `v1.1.0`. The tag must match the `VERSION` in `updater.py`.

## Disclaimer

flux isn't made by or affiliated with Valve, Epic Games, Riot Games, Blizzard or Ubisoft. Check the terms of service of the launchers you use. Use flux at your own risk.

## License

[MIT](LICENSE)
