"""Build TrackPad.exe (Windows) with PyInstaller.

    pip install -r requirements.txt pyinstaller
    python build_exe.py

Result: dist/TrackPad/TrackPad.exe  (zip the whole dist/TrackPad folder to share it).
"""
import os
import sys

import PyInstaller.__main__

if sys.platform != "win32":
    sys.exit("Build TrackPad.exe on Windows (the app uses Windows-only APIs).")

SEP = os.pathsep  # ";" on Windows
here = os.path.dirname(os.path.abspath(__file__))
os.chdir(here)

args = [
    "main.py",
    "--name", "TrackPad",
    "--noconfirm", "--clean",
    "--windowed",                      # no console window
    "--icon", "icon.ico",
    "--add-data", f"ui.html{SEP}.",
    "--add-data", f"greetings.json{SEP}.",
    "--add-data", f"icon.ico{SEP}.",
    "--hidden-import", "overlay",      # started by TrackPad.exe --overlay
    "--hidden-import", "keymap",
    "--collect-all", "webview",
    "--collect-all", "clr_loader",
    "--collect-all", "pythonnet",
]
for pkg in ("winrt.runtime", "winrt.windows.foundation", "winrt.windows.foundation.collections",
            "winrt.windows.media", "winrt.windows.media.control", "winrt.windows.storage.streams"):
    args += ["--collect-all", pkg]

PyInstaller.__main__.run(args)
print("\nDone: dist\\TrackPad\\TrackPad.exe")
