# Focus Timer

A small countdown / stopwatch that floats over everything on Windows, with a second window that counts down to your deadlines (exams, due dates). Both windows can be made click-through so they never get in the way.

> **Note:** This is a vibe-coded project, written with an AI assistant. I built it to help me stay focused while studying for my exams. It does what I need, but it isn't polished software. Use it as-is.

![Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-blue) ![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![deps](https://img.shields.io/badge/dependencies-none-brightgreen)

| Unlocked (buttons, draggable) | Locked (click-through, digits only) |
|---|---|
| ![Unlocked timer with button panel](docs/unlocked.png) | ![Locked timer showing only the digits](docs/locked.png) |

*Shown over a half-light, half-dark background: the outline keeps the digits readable on both.*

## Features
- Always-on-top overlay. Only the digits are visible, with an outline so they're readable on any background.
- **Countdown** (default 25:00) and **Stopwatch** modes, each keeping its own time.
- **Countdowns window**: time left until each deadline, soonest first. Finished ones drop off on their own.
- Click-through "locked" mode, so nothing blocks your clicks.
- Button panel, right-click menus and global hotkeys.
- Remembers positions, opacity, mode and countdown length.

## Privacy and safety
- Pure Python standard library: nothing to `pip install`.
- No network access, no telemetry, no admin rights, no registry changes.
- Hotkeys use the Win32 `RegisterHotKey` API, not a keyboard hook. The app only ever sees the exact key combos it registers.
- The only files it writes are in `%APPDATA%\FocusTimer\`.

## Setup
1. Install Python 3.10+ if you don't have it: `winget install Python.Python.3.13`
2. Clone this repo (keep `focus_app.pyw` and `focus_timer.pyw` in the same folder).
3. Double-click `focus_app.pyw`. It opens without a console window.

Want just the timer? Run `focus_timer.pyw` on its own.

Optional desktop shortcut (PowerShell, run from the repo folder):
```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\Focus Timer.lnk")
$s.TargetPath = (Get-Command pythonw).Source; $s.Arguments = "`"$PWD\focus_app.pyw`""; $s.WorkingDirectory = "$PWD"; $s.Save()
```

## How to use it
- **Unlocked:** a dark panel appears. Drag to move, use the buttons, or right-click for a menu.
- **Locked:** only the digits show, and clicks pass straight through.
- **Add a deadline:** Ctrl+Alt+N, then type a name and a time like `12/15 2:30pm` or `tomorrow 3pm`.

Grey digits = paused. Red = finished.

**Forgot a hotkey?** Right-click either window → **Hotkey list...**

### Lost a window?
- **Ctrl+Alt+A** brings both back, even if they're closed, hidden or off-screen.
- Or just launch the app again: both windows pop back up.
- Every fresh launch opens both windows.

### All hotkeys
| Keys | Action |
|---|---|
| Ctrl+Alt+A | Show both windows |
| Ctrl+Alt+S | Start / pause |
| Ctrl+Alt+R | Reset |
| Ctrl+Alt+M | Switch countdown ⇄ stopwatch |
| Ctrl+Alt+D | Set countdown length (minutes) |
| Ctrl+Alt+C | Lock / unlock timer |
| Ctrl+Alt+E | Lock / unlock countdowns |
| Ctrl+Alt+N | Add a countdown |
| Ctrl+Alt+T | Show / close timer window |
| Ctrl+Alt+X | Show / close countdowns window |
| Ctrl+Alt+H | Hide / show timer |
| Ctrl+Alt+Up / Down | Opacity + / − |
| Ctrl+Alt+Q | Close timer window |

To quit the whole app, right-click → **Quit both**. If another app already uses one of these combos, you'll get a warning at startup, and the menus still work.

## Uninstall
Delete:
- the repo folder
- any shortcuts you made
- `%APPDATA%\FocusTimer`
