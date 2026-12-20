"""Windows notification area integration on Tk's GUI thread."""
import os
import sys
from collections import deque

import win32api
import win32con as con
import win32gui as gui

NAME = "Void Spotify Downloader"
CLASS = "VoidSpotifyDownloader.Tray"
CALLBACK = con.WM_APP + 41
RESTORE = con.WM_APP + 42
BALLOON_SHOW = con.WM_USER + 2
BALLOON_CLICK = con.WM_USER + 5


def activate_existing():
    receiver = gui.FindWindow(CLASS, NAME)
    if receiver:
        gui.PostMessage(receiver, RESTORE, 0, 0)
    else:
        window = gui.FindWindow(None, NAME)
        if window:
            gui.ShowWindow(window, con.SW_RESTORE)
            gui.SetForegroundWindow(window)


class Tray:
    def __init__(self, app, icon):
        self.app = app
        self.root = app.window
        self.actions = deque()
        self.ready = False
        self.tip = NAME
        self.trace = app.music / "tray-test.log" if sys.argv[1:2] == ["--smoke"] else None
        self.instance = win32api.GetModuleHandle(None)
        self.icon = gui.LoadImage(0, str(icon), con.IMAGE_ICON, 0, 0,
                                  con.LR_LOADFROMFILE | con.LR_DEFAULTSIZE)
        self.restart = gui.RegisterWindowMessage("TaskbarCreated")
        wc = gui.WNDCLASS()
        wc.hInstance = self.instance
        wc.lpszClassName = CLASS
        wc.lpfnWndProc = self.message
        gui.RegisterClass(wc)
        # A non-visible native message receiver, without a taskbar entry.
        self.hwnd = gui.CreateWindowEx(con.WS_EX_TOOLWINDOW, CLASS, NAME, 0,
                                       0, 0, 0, 0, 0, 0, self.instance, None)
        self.add()
        self.root.bind("<Unmap>", self.unmap, add="+")
        self.root.after(100, self.dispatch)

    def record(self, event):
        if self.trace:
            with self.trace.open("a", encoding="utf8") as output:
                print(event, file=output)

    def add(self):
        flags = gui.NIF_MESSAGE | gui.NIF_ICON | gui.NIF_TIP
        try:
            gui.Shell_NotifyIcon(gui.NIM_ADD, (self.hwnd, 1, flags, CALLBACK, self.icon, self.tip))
            self.ready = True
            self.record("registered")
        except gui.error:
            self.ready = False

    def message(self, hwnd, msg, wp, lp):
        if msg == CALLBACK:
            if lp == con.WM_LBUTTONUP:
                self.actions.append("show")
            elif lp == con.WM_RBUTTONUP:
                self.actions.append("menu")
            elif lp == BALLOON_CLICK:
                self.actions.append("history")
            elif lp == BALLOON_SHOW:
                self.actions.append("displayed")
        elif msg == RESTORE:
            self.actions.append("show")
        elif msg == self.restart:
            self.actions.append("restart")
        else:
            return gui.DefWindowProc(hwnd, msg, wp, lp)
        return 0

    def unmap(self, event):
        if event.widget is self.root and self.ready and not self.app.closing:
            self.root.after_idle(self.minimize)

    def minimize(self):
        if self.ready and not self.app.closing and self.root.state() == "iconic":
            self.root.withdraw()
            self.record("minimized")

    def restore(self):
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()
        self.record("restored")

    def menu(self):
        menu = gui.CreatePopupMenu()
        try:
            gui.AppendMenu(menu, con.MF_STRING, 1, "Show Void Spotify Downloader")
            gui.AppendMenu(menu, con.MF_STRING, 2, "Open music folder")
            gui.AppendMenu(menu, con.MF_STRING, 4, "Settings")
            gui.AppendMenu(menu, con.MF_SEPARATOR, 0, "")
            gui.AppendMenu(menu, con.MF_STRING, 3, "Save queue and quit")
            gui.SetForegroundWindow(self.hwnd)
            x, y = gui.GetCursorPos()
            choice = gui.TrackPopupMenu(menu, con.TPM_RETURNCMD | con.TPM_RIGHTBUTTON,
                                        x, y, 0, self.hwnd, None)
            gui.PostMessage(self.hwnd, con.WM_NULL, 0, 0)
            if choice:
                self.actions.append({1:"show", 2:"folder", 3:"quit", 4:"settings"}[choice])
        finally:
            gui.DestroyMenu(menu)

    def dispatch(self):
        if self.app.closing:
            return
        self.root.after(100, self.dispatch)
        while self.actions and not self.app.closing:
            action = self.actions.popleft()
            if action == "menu":
                self.menu()
            elif action in ("show", "history"):
                self.restore()
                if action == "history":
                    self.app.preferences.hide()
                    self.app.show(True)
            elif action == "settings":
                self.restore()
                self.app.preferences.open()
            elif action == "folder":
                self.app.open_folder()
            elif action == "quit":
                self.app.close()
            elif action == "restart":
                self.add()
                if not self.ready:
                    self.restore()
            elif action == "displayed":
                self.record("displayed")

    def update(self):
        if not self.ready:
            return
        task = self.app.active
        tip = NAME
        if task:
            job = task.job
            tip = f"{job['state']} {task.progress}%  |  {job.get('title') or NAME}"
        tip = tip[:60]
        if tip != self.tip:
            try:
                gui.Shell_NotifyIcon(gui.NIM_MODIFY, (self.hwnd, 1, gui.NIF_TIP, 0, 0, tip))
                self.tip = tip
            except gui.error:
                self.add()
                if not self.ready and self.root.state() == "withdrawn":
                    self.restore()

    def notify(self, job):
        if job["state"] not in ("Finished", "Failed") or not self.ready:
            return
        failed = job["state"] == "Failed"
        title = "Download failed" if failed else "Download complete"
        name = job.get("title") or job["link"].split("/")[-2].title()
        if job.get("artist"):
            name = job["artist"] + " - " + name
        info = "Open History for error details." if failed else job["detail"]
        body = f"{name[:80]}  /  {job['format'].upper()}\n{info[:125]}"
        flags = gui.NIIF_ERROR if failed else gui.NIIF_INFO
        try:
            gui.Shell_NotifyIcon(gui.NIM_MODIFY, (self.hwnd, 1, gui.NIF_INFO, 0, 0,
                                "", body, 10000, title, flags))
            self.record(title)
        except (gui.error, ValueError, TypeError) as exc:
            self.record(str(exc))
            self.app.notice.configure(text="Windows notification unavailable.")

    def dispose(self):
        try:
            gui.Shell_NotifyIcon(gui.NIM_DELETE, (self.hwnd, 1))
        except gui.error:
            pass
        gui.DestroyWindow(self.hwnd)
        gui.DestroyIcon(self.icon)
        gui.UnregisterClass(CLASS, self.instance)
        self.record("removed")
