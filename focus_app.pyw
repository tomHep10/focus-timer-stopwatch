"""Focus App - Focus Timer + a countdowns window, one app. Run this file.

It loads focus_timer.pyw from the same folder, adds a few hotkeys / menu items, and runs
both windows in one process. focus_timer.pyw also still runs on its own (timer only).

Each window can be closed on its own (right-click menu or hotkey) and reopened from the
other. Closing the last open window exits the app.

Getting both windows back is always easy:
  - Every launch opens both windows, whatever was closed or hidden last time.
  - Launching the app again while it's already running brings both windows back.
  - Ctrl+Alt+A shows both windows (and moves them back on screen if they're off it).
  - Right-click either window -> "Hotkey list..." shows every hotkey.
Countdowns live in %APPDATA%\\FocusTimer\\countdowns.json; add/edit/remove them by right-click.
"""
import importlib.machinery
import importlib.util
import json
import os
import queue
import re
import tkinter as tk
from ctypes import wintypes
from datetime import datetime, timedelta
from tkinter import font as tkfont, messagebox, simpledialog

# Load focus_timer.pyw from this folder as a module (its main() does not run).
HERE = os.path.dirname(os.path.abspath(__file__))
_loader = importlib.machinery.SourceFileLoader("focus_timer", os.path.join(HERE, "focus_timer.pyw"))
ft = importlib.util.module_from_spec(importlib.util.spec_from_loader("focus_timer", _loader))
_loader.exec_module(ft)

COUNTDOWN_PATH = os.path.join(ft.SETTINGS_DIR, "countdowns.json")
OLD_PATH = os.path.join(ft.SETTINGS_DIR, "exam_countdown.json")  # first version's file
DEFAULT_EVENTS = []  # add your own with Ctrl+Alt+N
SHOW_AFTER_START = 2 * 3600  # keep showing "NOW" for 2 h after something starts
PALETTE = ["#ffcc4d", "#ffffff", "#7fd4ff", "#9ad99a", "#e7a6ff", "#ffa07a"]  # 1st, 2nd, 3rd...
NOW_COLOR, EMPTY_COLOR = "#ff4545", "#9a9a9a"

# Extra hotkeys, registered by Focus Timer's own hotkey thread. Ctrl+Alt+Q and the panel's
# Quit button now close only the timer window.
ft.HOTKEYS[8] = (9, 0x51, "Ctrl+Alt+Q", "quit", "Close timer window")
ft.HOTKEYS.extend([
    (10, 0x54, "Ctrl+Alt+T", "toggle_timer_window", "Show / close timer window"),
    (11, 0x58, "Ctrl+Alt+X", "toggle_countdown_window", "Show / close countdowns"),
    (12, 0x45, "Ctrl+Alt+E", "toggle_countdown_lock", "Lock / unlock countdowns"),
    (13, 0x4E, "Ctrl+Alt+N", "add_countdown", "Add countdown..."),
    (14, 0x41, "Ctrl+Alt+A", "show_all", "Show both windows"),
])

# A second launch signals the running one through this event to show both windows.
SHOW_ALL_EVENT = "Local\\FocusTimer_ShowAll"
ft.kernel32.CreateEventW.restype = wintypes.HANDLE
ft.kernel32.CreateEventW.argtypes = [ft.ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
ft.kernel32.SetEvent.argtypes = [wintypes.HANDLE]
ft.kernel32.WaitForSingleObject.restype = wintypes.DWORD
ft.kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
show_all_event = None  # handle, set in main()


def load_cd():
    s = {"events": None, "x": None, "y": None, "click_through": False,
         "timer_open": True, "countdown_open": True}
    for path in (OLD_PATH, COUNTDOWN_PATH):  # old file only supplies the window position
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            s.update({k: v for k, v in data.items() if k in s})
        except (OSError, ValueError, AttributeError):
            pass
    events = s["events"] if isinstance(s["events"], list) else DEFAULT_EVENTS
    s["events"] = []
    for ev in events:
        try:
            datetime.fromisoformat(ev["when"])
            s["events"].append({"name": str(ev["name"]), "when": ev["when"]})
        except (KeyError, TypeError, ValueError):
            pass
    s["timer_open"] = s["countdown_open"] = True  # every launch starts with both windows open
    return s


def parse_when(text, now=None):
    """Accepts e.g. '12/15 2:30pm', 'Dec 15 9am', 'tomorrow 3pm', '2026-12-15 14:30'."""
    now = now or datetime.now()
    t = " ".join(text.upper().replace(".", "").replace(",", " ").replace(" AT ", " ").split())
    t = re.sub(r"(\d)\s*(AM|PM)\b", r"\1 \2", t)
    times = ["%I:%M %p", "%I %p", "%H:%M"]
    for word, days in (("TODAY", 0), ("TOMORROW", 1)):
        if t.startswith(word):
            day, rest = now + timedelta(days=days), t[len(word):].strip()
            for tf in times:
                try:
                    tm = datetime.strptime(rest, tf)
                    return day.replace(hour=tm.hour, minute=tm.minute, second=0, microsecond=0)
                except ValueError:
                    pass
            return None
    for tf in times:
        for df in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d %Y", "%B %d %Y"):
            try:
                return datetime.strptime(t, f"{df} {tf}")
            except ValueError:
                pass
        for df in ("%m/%d", "%b %d", "%B %d"):  # no year given: this year, or next if passed
            try:
                d = datetime.strptime(f"{t} {now.year}", f"{df} {tf} %Y")
            except ValueError:
                continue
            return d.replace(year=now.year + 1) if d < now - timedelta(days=1) else d
    return None


def time_left(seconds):
    """'1d 05h' when a day or more is left, otherwise '5h 42m'."""
    s = int(seconds)
    d, rem = divmod(s, 86400)
    h, m = rem // 3600, (rem % 3600) // 60
    return f"{d}d {h:02d}h" if d else f"{h}h {m:02d}m"


def pretty(when):
    return when.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")


class MyFocusTimer(ft.FocusTimer):
    """Focus Timer whose Quit closes just its window, plus the countdown window."""

    def __init__(self):
        self.alive = True
        self.cd = load_cd()
        super().__init__()
        self.countdown = CountdownWindow(self)
        add_shared_menu_items(self.menu, self)  # Edit/Remove/Quit both on the timer's menu
        for i in range(self.menu.index("end") + 1):  # "Close timer window" (Ctrl+Alt+Q) covers
            if self.menu.type(i) == "command" and self.menu.entrycget(i, "accelerator") == "Ctrl+Alt+T":
                self.menu.delete(i)  # Ctrl+Alt+T here; the T entry lives on the countdown menu
                break
        self.save_cd()
        try:
            os.remove(OLD_PATH)  # migrated into countdowns.json
        except OSError:
            pass

    def save_cd(self):
        try:
            os.makedirs(ft.SETTINGS_DIR, exist_ok=True)
            with open(COUNTDOWN_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cd, f, indent=2)
        except OSError:
            pass

    def poll(self):  # same as Focus Timer's, but keeps polling after the timer window closes
        try:
            while True:
                hk_id = self.events.get_nowait()
                for i, _, _, action, _ in ft.HOTKEYS:
                    if i == hk_id and self.alive:
                        getattr(self, action)()
        except queue.Empty:
            pass
        # Another launch of the app asked us to show both windows (WAIT_OBJECT_0 == 0).
        if self.alive and show_all_event and ft.kernel32.WaitForSingleObject(show_all_event, 0) == 0:
            self.show_all()
        if self.alive:
            self.root.after(50, self.poll)

    # ---------------------------------------------------------------- window open/close
    def quit(self):
        """Close the timer window; exit only if the countdown window is closed too."""
        self.save()
        if not self.cd["countdown_open"]:
            return self.quit_all()
        self.root.withdraw()
        self.hidden, self.cd["timer_open"] = False, False
        self.save_cd()

    def toggle_timer_window(self):
        if self.cd["timer_open"]:
            return self.quit()
        self.cd["timer_open"], self.hidden = True, False
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.apply_window_style()
        self.save_cd()

    def toggle_hide(self):
        if not self.cd["timer_open"]:
            return self.toggle_timer_window()
        super().toggle_hide()

    def toggle_countdown_window(self):
        self.countdown.toggle_open()

    def toggle_countdown_lock(self):
        self.countdown.toggle_lock()

    def add_countdown(self):
        self.countdown.edit()

    def show_all(self):
        """Bring back both windows, whether closed or hidden, and put them on screen."""
        self.hidden, self.cd["timer_open"] = False, True
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.lift()
        if not self._on_screen(self.root.winfo_x() + 20, self.root.winfo_y() + 20):
            self.s["x"] = self.root.winfo_screenwidth() - self.root.winfo_reqwidth() - 30
            self.s["y"] = 30
            self.root.geometry(f"+{self.s['x']}+{self.s['y']}")
            self.save()
        self.apply_window_style()

        cd = self.countdown
        self.cd["countdown_open"] = True
        cd.win.deiconify()
        cd.win.attributes("-topmost", True)
        cd.win.lift()
        if not self._on_screen(cd.win.winfo_x() + 20, cd.win.winfo_y() + 20):
            self.cd["x"], self.cd["y"] = 30, 30
            cd.win.geometry("+30+30")
        cd.apply_window_style()
        self.save_cd()

    def show_hotkeys(self):
        lines = [f"{label}\t{text}" for _, _, label, _, text in ft.HOTKEYS]
        messagebox.showinfo("Focus Timer hotkeys", "\n".join(lines) +
                            "\n\nLost both windows? Press Ctrl+Alt+A,\nor just launch the app again.",
                            parent=self.root)

    def quit_all(self):
        self.save()
        self.save_cd()
        self.alive = False
        self.hotkeys.stop()
        self.root.destroy()


def add_shared_menu_items(menu, app):
    """Edit / Remove submenus (refilled every time the menu opens) and Quit both."""
    edit_menu, remove_menu = tk.Menu(menu, tearoff=0), tk.Menu(menu, tearoff=0)
    menu.add_separator()
    menu.add_cascade(label="Edit countdown", menu=edit_menu)
    menu.add_cascade(label="Remove countdown", menu=remove_menu)
    menu.add_separator()
    menu.add_command(label="Hotkey list...", command=app.show_hotkeys)
    menu.add_command(label="Quit both", command=app.quit_all)

    def refill():
        # Open/close entries say what they will do right now.
        for i in range(menu.index("end") + 1):
            if menu.type(i) != "command":
                continue
            acc = menu.entrycget(i, "accelerator")
            if acc == "Ctrl+Alt+T":
                menu.entryconfigure(i, label=("Close" if app.cd["timer_open"] else "Open") + " timer window")
            elif acc == "Ctrl+Alt+X":
                menu.entryconfigure(i, label=("Close" if app.cd["countdown_open"] else "Open") + " countdowns")
        for sub, action in ((edit_menu, app.countdown.edit), (remove_menu, app.countdown.remove)):
            sub.delete(0, "end")
            events = app.countdown.sorted_events()
            if not events:
                sub.add_command(label="(none)", state="disabled")
            for ev, when in events:
                sub.add_command(label=f"{ev['name']}  -  {pretty(when)}",
                                command=lambda ev=ev, a=action: a(ev))
    menu.configure(postcommand=refill)


class CountdownWindow:
    """Click-through overlay listing countdowns, styled like the Focus Timer digits."""

    def __init__(self, app):
        self.app, self.s = app, app.cd
        self.dialog_open = False
        self.win = win = tk.Toplevel(app.root)
        win.title("Countdowns")
        win.overrideredirect(True)
        win.configure(bg=ft.KEY)
        win.attributes("-topmost", True)
        win.attributes("-transparentcolor", ft.KEY)
        win.attributes("-alpha", 0.85)

        self.font = tkfont.Font(family="Segoe UI", size=20, weight="bold")
        self.line_h = self.font.metrics("linespace") + 4
        self.canvas = tk.Canvas(win, width=200, bg=ft.KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="x")
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.hint = tk.Label(win, bg=ft.PANEL, fg="#bbbbbb", font=("Segoe UI", 9),
                             text="Drag to move  |  right-click: menu  |  Ctrl+Alt+E: lock / unlock")

        self.menu = tk.Menu(win, tearoff=0)
        self.menu.add_command(label="Add countdown...", accelerator="Ctrl+Alt+N", command=self.edit)
        add_shared_menu_items(self.menu, app)
        # Menu so far: Add, ---, Edit, Remove, ---, Hotkey list, Quit both.
        # Slot window controls in after the second separator.
        self.menu.insert_command(5, label="Lock / unlock countdowns", accelerator="Ctrl+Alt+E",
                                 command=self.toggle_lock)
        self.menu.insert_command(6, label="Open timer window", accelerator="Ctrl+Alt+T",
                                 command=app.toggle_timer_window)
        self.menu.insert_command(7, label="Close countdowns", accelerator="Ctrl+Alt+X",
                                 command=self.toggle_open)
        self.menu.insert_command(8, label="Show both windows", accelerator="Ctrl+Alt+A",
                                 command=app.show_all)
        self.menu.insert_separator(9)
        for w in (self.canvas, self.hint):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", lambda e: app.save_cd())
            w.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))

        self.apply_lock()
        win.update_idletasks()
        x, y = self.s["x"], self.s["y"]
        if not (isinstance(x, int) and isinstance(y, int)
                and ft.user32.MonitorFromPoint(wintypes.POINT(x + 20, y + 20), 0)):
            x, y = 30, 30  # default: top-left corner
        self.s["x"], self.s["y"] = x, y
        win.geometry(f"+{x}+{y}")
        win.update()
        self.apply_window_style()
        self.tick()

    # ---------------------------------------------------------------- data
    def sorted_events(self):
        return sorted(((ev, datetime.fromisoformat(ev["when"])) for ev in self.s["events"]),
                      key=lambda p: p[1])

    def rows(self):
        """(name, time-left text, colour) per countdown; finished ones are dropped."""
        now, out, keep = datetime.now(), [], []
        for ev, when in self.sorted_events():
            secs = (when - now).total_seconds()
            if secs > 0:
                out.append((ev["name"], time_left(secs), PALETTE[len(out) % len(PALETTE)]))
            elif secs > -SHOW_AFTER_START:
                out.append((ev["name"], "NOW", NOW_COLOR))
            else:
                continue
            keep.append(ev)
        if len(keep) != len(self.s["events"]):
            self.s["events"] = keep
            self.app.save_cd()
        return out or [("No countdowns", "", EMPTY_COLOR)]

    def edit(self, ev=None):
        """Add a countdown (ev=None) or change an existing one, via two small prompts."""
        if self.dialog_open:
            return
        self.dialog_open = True
        try:
            title = "Edit countdown" if ev else "Add countdown"
            self.app.root.after(100, self._raise_dialog)
            name = simpledialog.askstring(title, "Name (e.g. Physics exam):", parent=self.app.root,
                                          initialvalue=ev["name"] if ev else "")
            if not name or not name.strip():
                return
            text = pretty(datetime.fromisoformat(ev["when"])) if ev else ""
            while True:
                self.app.root.after(100, self._raise_dialog)
                text = simpledialog.askstring(
                    title, f"When is {name.strip()}?\n\nExamples:  12/15 2:30pm   Dec 15 9am   "
                           "tomorrow 3pm   2026-12-15 14:30", parent=self.app.root, initialvalue=text)
                if text is None:
                    return
                when = parse_when(text)
                if when and when > datetime.now():
                    break
                messagebox.showerror(title, "That time has already passed." if when else
                                     "Couldn't read that. Try something like 12/15 2:30pm.",
                                     parent=self.app.root)
            if ev in self.s["events"]:
                self.s["events"].remove(ev)
            self.s["events"].append({"name": name.strip(), "when": when.isoformat(timespec="minutes")})
            self.app.save_cd()
            if not self.s["countdown_open"]:
                self.toggle_open()
            self.draw()
        finally:
            self.dialog_open = False

    def remove(self, ev):
        when = pretty(datetime.fromisoformat(ev["when"]))
        if messagebox.askyesno("Remove countdown", f"Remove \"{ev['name']}\" ({when})?",
                               parent=self.app.root) and ev in self.s["events"]:
            self.s["events"].remove(ev)
            self.app.save_cd()
            self.draw()

    def _raise_dialog(self):
        for w in self.app.root.winfo_children():
            if isinstance(w, simpledialog.Dialog):
                w.attributes("-topmost", True)
                w.lift()
                getattr(w, "initial_focus", w).focus_force()

    # ---------------------------------------------------------------- drawing
    def text(self, x, y, s, anchor, color):
        for dx, dy in ft.SHADOW_OFFSETS:  # dark outline so it's readable on any background
            self.canvas.create_text(x + dx, y + dy, text=s, font=self.font, fill=ft.SHADOW, anchor=anchor)
        self.canvas.create_text(x, y, text=s, font=self.font, fill=color, anchor=anchor)

    def draw(self):
        rows = self.rows()
        need_w = max(self.font.measure(n) for n, _, _ in rows) + self.font.measure("  00d 00h") + 32
        need_h = len(rows) * self.line_h + 8
        if (int(self.canvas.cget("width")), int(self.canvas.cget("height"))) != (need_w, need_h):
            self.canvas.configure(width=need_w, height=need_h)
        w = max(self.canvas.winfo_width(), need_w)
        self.canvas.delete("all")
        self.canvas.create_rectangle(0, 0, w, need_h, outline="",
                                     fill=ft.KEY if self.s["click_through"] else ft.PANEL)
        for i, (name, left, color) in enumerate(rows):
            y = 4 + i * self.line_h + self.line_h // 2
            self.text(14, y, name, "w", color)
            self.text(w - 14, y, left, "e", color)

    def tick(self):
        self.draw()
        self.win.after(15000, self.tick)  # minute resolution is plenty

    # ---------------------------------------------------------------- lock / open / drag
    def apply_window_style(self):
        hwnd = ft.user32.GetAncestor(self.win.winfo_id(), ft.GA_ROOT)
        style = ft.user32.GetWindowLongW(hwnd, ft.GWL_EXSTYLE) | ft.WS_EX_LAYERED
        if self.s["click_through"]:
            style |= ft.WS_EX_TRANSPARENT
        else:
            style &= ~ft.WS_EX_TRANSPARENT
        ft.user32.SetWindowLongW(hwnd, ft.GWL_EXSTYLE, style)

    def apply_lock(self):
        if self.s["click_through"]:
            self.hint.pack_forget()
        else:
            self.hint.pack(fill="x")
        self.draw()

    def toggle_lock(self):
        self.s["click_through"] = not self.s["click_through"]
        self.apply_lock()
        self.apply_window_style()
        self.app.save_cd()

    def toggle_open(self):
        """Close the countdown window (exits if the timer window is closed too) or reopen it."""
        if self.s["countdown_open"]:
            if not self.app.cd["timer_open"]:
                return self.app.quit_all()
            self.win.withdraw()
            self.s["countdown_open"] = False
        else:
            self.win.deiconify()
            self.win.attributes("-topmost", True)
            self.apply_window_style()
            self.s["countdown_open"] = True
        self.app.save_cd()

    def _drag_start(self, e):
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _drag_move(self, e):
        self.s["x"], self.s["y"] = e.x_root - self._drag[0], e.y_root - self._drag[1]
        self.win.geometry(f"+{self.s['x']}+{self.s['y']}")


def main():
    # Same mutex name as focus_timer.pyw, so the plain timer and this can't run together.
    global show_all_event
    ft.kernel32.CreateMutexW(None, False, "Local\\FocusTimer_SingleInstance")
    already_running = ft.ctypes.get_last_error() == ft.ERROR_ALREADY_EXISTS
    show_all_event = ft.kernel32.CreateEventW(None, False, False, SHOW_ALL_EVENT)  # auto-reset
    if already_running:
        if show_all_event:
            ft.kernel32.SetEvent(show_all_event)  # running copy shows both windows
        return
    try:
        ft.ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    MyFocusTimer().root.mainloop()


if __name__ == "__main__":
    main()
