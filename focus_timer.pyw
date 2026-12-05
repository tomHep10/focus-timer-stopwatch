"""Focus Timer - a tiny always-on-top timer overlay for Windows.

Standard library only (tkinter, ctypes, json, winsound, threading, queue, os, time).
Global hotkeys use Win32 RegisterHotKey: no keyboard hooks, the app only ever sees
the exact combos it registers. No network access. The only file written is
%APPDATA%\\FocusTimer\\settings.json.

Two states:
  Locked   - only the digits are visible and mouse clicks pass straight through.
  Unlocked - a dark panel with buttons appears; drag it, click buttons, right-click menu.
Ctrl+Alt+C switches between them (or click "Lock" while unlocked).
"""
import ctypes
import json
import os
import queue
import threading
import time
import tkinter as tk
import winsound
from ctypes import wintypes
from tkinter import font as tkfont, messagebox, simpledialog

# ---------------------------------------------------------------- settings
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "FocusTimer")
SETTINGS_PATH = os.path.join(SETTINGS_DIR, "settings.json")
DEFAULTS = {"x": None, "y": None, "alpha": 0.8, "mode": "countdown",
            "minutes": 25.0, "click_through": True,
            # seconds already counted in each mode, so both pick up where they left off
            "countdown_elapsed": 0.0, "stopwatch_elapsed": 0.0}
MODES = ("countdown", "stopwatch")


def load_settings():
    """Read settings.json, falling back to defaults for anything missing/invalid."""
    s = dict(DEFAULTS)
    first_run = not os.path.exists(SETTINGS_PATH)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            s.update({k: v for k, v in data.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    try:
        s["alpha"] = min(1.0, max(0.2, float(s["alpha"])))
        s["minutes"] = min(24 * 60.0, max(0.1, float(s["minutes"])))
    except (TypeError, ValueError):
        s["alpha"], s["minutes"] = DEFAULTS["alpha"], DEFAULTS["minutes"]
    for m in MODES:
        try:
            s[m + "_elapsed"] = max(0.0, float(s[m + "_elapsed"]))
        except (TypeError, ValueError):
            s[m + "_elapsed"] = 0.0
    if s["mode"] not in MODES:
        s["mode"] = "countdown"
    s["click_through"] = bool(s["click_through"])
    if first_run:
        s["click_through"] = False  # start unlocked once so the buttons are discoverable
    return s


def save_settings(s):
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
    except OSError:
        pass  # never crash just because settings couldn't be saved


# ---------------------------------------------------------------- Win32 bits
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongW.restype = ctypes.c_long
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.MonitorFromPoint.restype = wintypes.HANDLE
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]

GWL_EXSTYLE, GA_ROOT = -20, 2
WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x20, 0x80000
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
ERROR_ALREADY_EXISTS = 183

# (id, virtual-key, hotkey label, method name, menu text)
HOTKEYS = [
    (1, 0x53, "Ctrl+Alt+S", "toggle_run", "Start / Pause"),
    (2, 0x52, "Ctrl+Alt+R", "reset", "Reset"),
    (3, 0x48, "Ctrl+Alt+H", "toggle_hide", "Hide (Ctrl+Alt+H to show)"),
    (4, 0x43, "Ctrl+Alt+C", "toggle_click_through", "Lock / Unlock"),
    (5, 0x4D, "Ctrl+Alt+M", "switch_mode", "Switch countdown / stopwatch"),
    (6, 0x44, "Ctrl+Alt+D", "set_duration", "Set countdown length..."),
    (7, 0x26, "Ctrl+Alt+Up", "opacity_up", "Opacity +"),
    (8, 0x28, "Ctrl+Alt+Down", "opacity_down", "Opacity -"),
    (9, 0x51, "Ctrl+Alt+Q", "quit", "Quit"),
]


class HotkeyThread(threading.Thread):
    """Registers the hotkeys and runs a GetMessage loop. Never touches tkinter:
    it only puts hotkey ids on a queue that the Tk thread polls."""

    def __init__(self, events):
        super().__init__(daemon=True)
        self.events, self.failed, self.thread_id = events, [], None
        self.ready = threading.Event()

    def run(self):
        self.thread_id = kernel32.GetCurrentThreadId()
        for hk_id, vk, label, *_ in HOTKEYS:
            if not user32.RegisterHotKey(None, hk_id, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, vk):
                self.failed.append(label)
        self.ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:  # 0 = WM_QUIT, -1 = error
            if msg.message == WM_HOTKEY:
                self.events.put(int(msg.wParam))
        for hk_id, *_ in HOTKEYS:  # must unregister from the thread that registered
            user32.UnregisterHotKey(None, hk_id)

    def stop(self):
        if self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
            self.join(1.0)


def fmt(sec, round_up):
    """MM:SS, or H:MM:SS at >= 1 hour. Negative values (overtime) get a minus sign."""
    neg = sec < 0
    total = int(-(-sec // 1)) if (round_up and not neg) else int(abs(sec))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    text = f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
    return ("-" if neg and total else "") + text


def beep():
    """Three short beeps on a background thread so the UI never blocks."""
    def run():
        for _ in range(3):
            try:
                winsound.Beep(1000, 180)
            except RuntimeError:
                winsound.MessageBeep()
            time.sleep(0.12)
    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- the app
KEY = "#010203"  # background colour that -transparentcolor makes invisible
FG, PAUSED, ALARM, SHADOW, PANEL = "#ffffff", "#8c8c8c", "#ff4545", "#000000", "#202020"
BTN = dict(bg="#333333", fg="#ffffff", activebackground="#4a4a4a", activeforeground="#ffffff",
           relief="flat", bd=0, padx=4, pady=3, cursor="hand2")
SHADOW_OFFSETS = [(dx, dy) for dx in (-2, 0, 2) for dy in (-2, 0, 2) if dx or dy]  # 2px outline


class FocusTimer:
    def __init__(self):
        self.s = load_settings()
        # One independent timer per mode (time.monotonic()-based). Switching modes just
        # changes which one is displayed; a running timer keeps running in the background.
        # Saved time is restored paused on the next launch.
        self.timers = {m: {"elapsed": self.s[m + "_elapsed"], "running": False, "started": 0.0}
                       for m in MODES}
        self.alarmed = self.current("countdown") >= self.s["minutes"] * 60  # no re-beep on launch
        self.hidden = self.dialog_open = False

        self.root = root = tk.Tk()
        root.title("Focus Timer")
        root.overrideredirect(True)  # borderless, and no taskbar button
        root.configure(bg=KEY)
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", KEY)
        root.attributes("-alpha", self.s["alpha"])

        # Digits: white text over 8 offset black copies = readable outline anywhere.
        self.font = tkfont.Font(family="Segoe UI", size=48, weight="bold")
        w = self.font.measure("-0:00:00") + 24
        h = self.font.metrics("linespace") + 8
        self.canvas = tk.Canvas(root, width=w, height=h, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="x")
        self.panel_bg = self.canvas.create_rectangle(0, 0, w, h, fill=KEY, outline="")
        self.shadows = [self.canvas.create_text(0, 0, font=self.font, fill=SHADOW) for _ in SHADOW_OFFSETS]
        self.digits = self.canvas.create_text(0, 0, font=self.font, fill=FG)
        # The canvas widens when the button panel is shown: keep background + digits centred.
        self.canvas.bind("<Configure>", self._on_resize)

        # Button panel, shown only while unlocked.
        self.controls = tk.Frame(root, bg=PANEL, padx=6, pady=6)
        small = tkfont.Font(family="Segoe UI", size=9)
        rows = [[("Start", self.toggle_run), ("Reset", self.reset), ("Mode", self.switch_mode),
                 ("Set time", self.set_duration)],  # Start/Mode text is updated in render()
                [("Opacity -", self.opacity_down), ("Opacity +", self.opacity_up),
                 ("Hide", self.toggle_hide), ("Lock", self.toggle_click_through), ("Quit", self.quit)]]
        for r, row in enumerate(rows):
            frame = tk.Frame(self.controls, bg=PANEL)
            frame.pack(fill="x", pady=2)
            for c, (text, cmd) in enumerate(row):
                b = tk.Button(frame, text=text, command=cmd, font=small, **BTN)
                b.grid(row=0, column=c, sticky="ew", padx=2)
                frame.columnconfigure(c, weight=1, uniform="b")
                if text == "Start":
                    self.start_btn = b
                elif text == "Mode":
                    self.mode_btn = b
        self.mode_label = tk.Label(self.controls, bg=PANEL, fg="#bbbbbb", font=small)
        self.mode_label.pack(pady=(2, 0))

        # Global hotkeys (started before the menu so we know which ones failed).
        self.events = queue.Queue()
        self.hotkeys = HotkeyThread(self.events)
        self.hotkeys.start()
        self.hotkeys.ready.wait(2.0)

        # Right-click menu: same actions, labelled with their hotkeys.
        self.menu = tk.Menu(root, tearoff=0)
        for _, _, label, action, text in HOTKEYS:
            if action == "toggle_hide" and label in self.hotkeys.failed:
                continue  # hiding with no way to un-hide would strand the window
            self.menu.add_command(label=text, accelerator=label, command=getattr(self, action))

        for widget in (self.canvas, self.controls, self.mode_label):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", lambda e: self.save())
            widget.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))

        # Position: saved spot if it's on a monitor, else the top-right corner.
        self.apply_lock_ui()
        root.update_idletasks()
        x, y = self.s["x"], self.s["y"]
        if not (isinstance(x, int) and isinstance(y, int) and self._on_screen(x + 20, y + 20)):
            x, y = root.winfo_screenwidth() - root.winfo_reqwidth() - 30, 30
        self.s["x"], self.s["y"] = x, y
        root.geometry(f"+{x}+{y}")
        root.update()
        self.apply_window_style()

        if self.hotkeys.failed:
            root.after(300, lambda: messagebox.showwarning(
                "Focus Timer", "These hotkeys are taken by another app and won't work:\n\n"
                + "\n".join(self.hotkeys.failed) + "\n\nUse the buttons / right-click menu instead.",
                parent=root))
        self.tick()
        self.poll()

    # ------------------------------------------------------------ window helpers
    @staticmethod
    def _on_screen(x, y):
        return bool(user32.MonitorFromPoint(wintypes.POINT(x, y), 0))  # 0 = DEFAULTTONULL

    def hwnd(self):
        # winfo_id() is Tk's inner child window; GA_ROOT gives the real top-level hwnd.
        return user32.GetAncestor(self.root.winfo_id(), GA_ROOT)

    def apply_window_style(self):
        """Add/remove WS_EX_TRANSPARENT (click-through). WS_EX_LAYERED always stays on:
        Tk needs it for -alpha and -transparentcolor."""
        hwnd = self.hwnd()
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX_LAYERED
        if self.s["click_through"]:
            style |= WS_EX_TRANSPARENT
        else:
            style &= ~WS_EX_TRANSPARENT
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)

    def apply_lock_ui(self):
        locked = self.s["click_through"]
        self.canvas.itemconfigure(self.panel_bg, fill=KEY if locked else PANEL)
        if locked:
            self.controls.pack_forget()
        else:
            self.controls.pack(fill="x")

    def _on_resize(self, e):
        self.canvas.coords(self.panel_bg, 0, 0, e.width, e.height)
        cx, cy = e.width // 2, e.height // 2
        for item, (dx, dy) in zip(self.shadows, SHADOW_OFFSETS):
            self.canvas.coords(item, cx + dx, cy + dy)
        self.canvas.coords(self.digits, cx, cy)

    def _drag_start(self, e):
        self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def _drag_move(self, e):
        self.s["x"], self.s["y"] = e.x_root - self._drag[0], e.y_root - self._drag[1]
        self.root.geometry(f"+{self.s['x']}+{self.s['y']}")

    # ------------------------------------------------------------ loops
    def poll(self):
        """Run actions for hotkeys the background thread queued."""
        try:
            while True:
                hk_id = self.events.get_nowait()
                for i, _, _, action, _ in HOTKEYS:
                    if i == hk_id:
                        getattr(self, action)()
                        if action == "quit":
                            return
        except queue.Empty:
            pass
        self.root.after(50, self.poll)

    def current(self, mode=None):
        """Seconds counted so far by the given mode's timer (default: the shown mode)."""
        t = self.timers[mode or self.s["mode"]]
        return t["elapsed"] + (time.monotonic() - t["started"] if t["running"] else 0.0)

    def save(self):
        for m in MODES:
            self.s[m + "_elapsed"] = round(self.current(m), 2)
        save_settings(self.s)

    def tick(self):
        self.render()
        self.root.after(250, self.tick)

    def render(self):
        mode = self.s["mode"]
        running = self.timers[mode]["running"]
        color = FG if running else PAUSED
        remaining = self.s["minutes"] * 60 - self.current("countdown")
        if remaining <= 0 and not self.alarmed:  # checked even while the stopwatch is shown
            self.alarmed = True
            beep()
        if mode == "countdown":
            if remaining <= 0:
                color = ALARM  # done: red, counting overtime as -MM:SS
            text = fmt(remaining, round_up=True)
        else:
            text = fmt(self.current("stopwatch"), round_up=False)
        for item in self.shadows + [self.digits]:
            self.canvas.itemconfigure(item, text=text)
        self.canvas.itemconfigure(self.digits, fill=color)
        self.start_btn.configure(text="Pause" if running else "Start")
        self.mode_btn.configure(text="Stopwatch" if mode == "countdown" else "Countdown")
        self.mode_label.configure(text=f"{mode.capitalize()} mode  |  drag digits to move  |  "
                                       "Ctrl+Alt+C: lock / unlock")

    # ------------------------------------------------------------ actions
    def toggle_run(self):
        t = self.timers[self.s["mode"]]
        if t["running"]:
            t["elapsed"], t["running"] = self.current(), False
        else:
            t["started"], t["running"] = time.monotonic(), True
        self.render()

    def reset(self):
        """Reset only the timer of the mode currently shown."""
        self.timers[self.s["mode"]].update(elapsed=0.0, running=False)
        if self.s["mode"] == "countdown":
            self.alarmed = False
        self.render()
        self.save()

    def toggle_hide(self):
        self.hidden = not self.hidden
        if self.hidden:
            self.root.withdraw()
        else:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            self.apply_window_style()

    def toggle_click_through(self):
        self.s["click_through"] = not self.s["click_through"]
        self.apply_lock_ui()
        self.apply_window_style()
        self.save()

    def switch_mode(self):
        """Show the other timer. Neither timer is reset or paused by switching."""
        self.s["mode"] = "stopwatch" if self.s["mode"] == "countdown" else "countdown"
        self.render()
        self.save()

    def set_duration(self):
        if self.dialog_open:
            return
        self.dialog_open = True
        self.root.attributes("-topmost", False)  # let the dialog sit above the overlay
        self.root.after(100, self._raise_dialog)
        try:
            minutes = simpledialog.askfloat("Focus Timer", "Countdown length (minutes):",
                                            initialvalue=round(self.s["minutes"], 2),
                                            minvalue=0.1, maxvalue=24 * 60, parent=self.root)
        finally:
            self.dialog_open = False
            self.root.attributes("-topmost", True)
            self.apply_window_style()
        if minutes:
            self.s["minutes"] = float(minutes)
            self.s["mode"] = "countdown"  # show the countdown that was just set
            self.reset()

    def _raise_dialog(self):
        for w in self.root.winfo_children():
            if isinstance(w, tk.Toplevel):
                w.attributes("-topmost", True)
                w.lift()
                getattr(w, "initial_focus", w).focus_force()

    def change_opacity(self, delta):
        self.s["alpha"] = round(min(1.0, max(0.2, self.s["alpha"] + delta)), 2)
        self.root.attributes("-alpha", self.s["alpha"])
        self.apply_window_style()
        self.save()

    def opacity_up(self):
        self.change_opacity(0.1)

    def opacity_down(self):
        self.change_opacity(-0.1)

    def quit(self):
        self.save()
        self.hotkeys.stop()
        self.root.destroy()


def main():
    # Single instance: if the named mutex already exists, another copy is running.
    kernel32.CreateMutexW(None, False, "Local\\FocusTimer_SingleInstance")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on high-DPI screens
    except (AttributeError, OSError):
        pass
    FocusTimer().root.mainloop()


if __name__ == "__main__":
    main()
