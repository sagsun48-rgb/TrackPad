<p align="center"><img src="docs/banner.png" alt="TrackPad"></p>

<p align="center">English · <a href="README.ru.md">Русский</a></p>

# TrackPad

A music overlay for Windows. Skip tracks and play/pause Spotify and YouTube Music with global hotkeys, even while you're in a full-screen game.

- Big glassmorphism window with a matte look
- Three overlay styles: Mini Bar, Glass Card, Neon Dot
- Custom hotkeys
- Interface languages: English, Русский, Deutsch, Українська
- Local profile (username and optional avatar) with time-of-day greetings
- No account, no cloud: everything stays on your PC

## Screenshots

<p align="center"><img src="docs/home.png" width="49%"> <img src="docs/hotkeys.png" width="49%"></p>
<p align="center"><img src="docs/design.png" width="49%"> <img src="docs/profile.png" width="49%"></p>
<p align="center"><img src="docs/overlays.png" width="98%"></p>

## Run

Requires Windows 10/11 and Python 3.10+.

```
start.bat
```

It installs the dependencies from `requirements.txt` and starts the app. If Python is missing, it installs Python 3.12 through winget, or opens the download page. Then just run `start.bat` again.

Default hotkeys: `F6` previous, `F7` play/pause, `F8` next, `F9` hide overlay, `F10` show overlay. Change them in **Hotkeys**.

## Data and logs

Stored in `%APPDATA%\TrackPad`: `config.json`, `log.txt`, `overlay.log`, `webview.log`. If something goes wrong, `log.txt` says why.

## Build the UI

`python build_ui.py` generates `ui.html` from `ui_src/`. It needs the Lucide icon set (`npm i lucide-static`).
