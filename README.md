# Focus Timer

A small countdown / stopwatch that floats over everything on Windows. You can make it click-through so it never gets in the way.

> **Note:** This is a vibe-coded project, written with an AI assistant. I built it to help me stay focused while studying for my exams. It does what I need, but it isn't polished software. Use it as-is.

![Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-blue) ![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![deps](https://img.shields.io/badge/dependencies-none-brightgreen)

| Unlocked (buttons, draggable) | Locked (click-through, digits only) |
|---|---|
| ![Unlocked timer with button panel](docs/unlocked.png) | ![Locked timer showing only the digits](docs/locked.png) |

*Shown over a half-light, half-dark background: the outline keeps the digits readable on both.*

## Features
- Always-on-top overlay. Only the digits are visible, with an outline so they're readable on any background.
- **Countdown** (default 25:00) and **Stopwatch** modes. Each keeps its own time when you switch between them, and both are remembered after you close the app.
- Click-through "locked" mode, so the timer never blocks your clicks.
- Button panel and right-click menu, so you don't have to learn hotkeys. Global hotkeys are also available.
- Remembers position, opacity, mode and countdown length.
- Beeps and turns red when the countdown finishes, then counts overtime.

## Privacy and safety
- Pure Python standard library: nothing to `pip install`.
- No network access, no telemetry, no admin rights, no registry changes.
- Hotkeys use the Win32 `RegisterHotKey` API, not a keyboard hook. The app only ever sees the exact key combos it registers.
- The only file it writes is `%APPDATA%\FocusTimer\settings.json`.

## Setup
1. Install Python 3.10+ if you don't have it: `winget install Python.Python.3.13`
2. Download `focus_timer.pyw` (or clone this repo).
3. Double-click `focus_timer.pyw`, or run `pythonw focus_timer.pyw`. Either way it opens without a console window.

Optional desktop shortcut (PowerShell, run from the folder containing the file):
```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\Focus Timer.lnk")
$s.TargetPath = (Get-Command pythonw).Source; $s.Arguments = "`"$PWD\focus_timer.pyw`""; $s.WorkingDirectory = "$PWD"; $s.Save()
```

## How to use it
**Ctrl+Alt+C** switches the timer between locked and unlocked:
- **Unlocked:** a dark panel with buttons appears. Use Start/Pause, Reset, Stopwatch/Countdown, Set time, Opacity −/+, Hide, Lock and Quit. Drag the digits to move the timer, or right-click for a menu.
- **Locked:** only the digits show, and clicks pass straight through to whatever is underneath.

The first launch starts unlocked. After that it remembers whether you left it locked or unlocked.

Grey digits = paused. Red = countdown finished. Reset only clears the mode you're looking at.

### All hotkeys (optional)
| Keys | Action |
|---|---|
| Ctrl+Alt+S | Start / pause |
| Ctrl+Alt+R | Reset |
| Ctrl+Alt+H | Hide / show |
| Ctrl+Alt+C | Lock / unlock |
| Ctrl+Alt+M | Switch countdown ⇄ stopwatch |
| Ctrl+Alt+D | Set countdown length (minutes) |
| Ctrl+Alt+Up / Down | Opacity + / − |
| Ctrl+Alt+Q | Quit |

If another app already uses one of these combos, the app tells you once at startup. The buttons and menu still work for that action.

## Uninstall
Delete:
- the folder containing `focus_timer.pyw`
- any shortcuts you made
- `%APPDATA%\FocusTimer`
