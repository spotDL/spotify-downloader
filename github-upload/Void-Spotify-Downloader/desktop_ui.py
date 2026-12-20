import ctypes
import msvcrt
import math
import os
import sys
import time
import tkinter as tk
from tkinter import messagebox, ttk
from pathlib import Path

from desktop_monitor import Monitor
from desktop_settings import SettingsPage, load_preferences, rate_for, startup_path
from desktop_tray import Tray, activate_existing
from desktop import Download, ROOT, PENDING, discard_parts, load_jobs, parse_links, save_jobs

BG, PANEL, RED, WHITE, GRAY = "#080809", "#151518", "#e10600", "#f7f7f8", "#acacb6"
FORMATS = ("MP3", "M4A", "FLAC", "OPUS", "OGG", "WAV")
FONT = "Segoe UI"


class Studio:
    def __init__(self, window, music):
        self.window = window
        self.base = music
        self.prefs = load_preferences(music)
        self.music = Path(self.prefs["folder"])
        music.mkdir(parents=True, exist_ok=True)
        self.settings = music / ".format"
        self.jobs = load_jobs(music)
        for job in self.jobs:
            job.setdefault("folder",str(music))
        self.closing = False
        self.active = None
        self.past = False
        window.title("Void Spotify Downloader")
        window.iconbitmap(str(ROOT / "void.ico"))
        window.configure(bg=BG)
        window.geometry("980x760")
        window.minsize(740, 630)
        window.protocol("WM_DELETE_WINDOW", self.request_close)
        window.update_idletasks()
        dark = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.windll.user32.GetParent(window.winfo_id()), 20, ctypes.byref(dark), 4)
        effects = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(effects), 0)
        self.animate = bool(effects.value)
        self.start = time.monotonic()
        self.angle = 0
        self.top = tk.Canvas(window, bg=BG, height=218, highlightthickness=0)
        self.top.pack(fill="x", padx=32)
        self.top.bind("<Configure>", self.draw)
        tools = tk.Frame(self.top,bg=BG)
        tools.place(relx=1,y=14,anchor="ne")
        self.button(tools, "Settings", lambda: self.preferences.open()).pack(side="left",padx=8)
        self.button(tools, "↗   Open folder", self.open_folder).pack(side="left")
        panel = tk.Frame(window, bg=PANEL, padx=18, pady=14, highlightthickness=1, highlightbackground="#303035")
        panel.pack(fill="x", padx=32)
        line = tk.Frame(panel, bg=PANEL)
        line.pack(fill="x")
        self.label(line, "Spotify links", WHITE, 11).pack(side="left")
        self.label(line, "   /   One per line", GRAY, 10).pack(side="left")
        self.button(line, "Paste", self.paste).pack(side="right")
        self.input = tk.Text(panel, height=3, bg=BG, fg=WHITE, insertbackground=WHITE,
                             font=(FONT, 11), relief="flat", padx=12, pady=9,
                             highlightthickness=1, highlightbackground="#333338", highlightcolor=RED)
        self.input.pack(fill="x", pady=10)
        self.input.bind("<Control-Return>", lambda e: (self.add(), "break")[1])
        row = tk.Frame(panel, bg=PANEL)
        row.pack(fill="x")
        self.label(row, "Audio format   ", GRAY, 10).pack(side="left")
        fmt = self.settings.read_text().strip() if self.settings.exists() else "MP3"
        self.format = tk.StringVar(value=fmt if fmt in FORMATS else "MP3")
        menu = tk.OptionMenu(row, self.format, *FORMATS, command=lambda value: self.settings.write_text(value))
        menu.configure(bg="#29292e", fg=WHITE, activebackground="#414149", activeforeground=WHITE,
                       relief="flat", highlightthickness=0, font=(FONT, 10, "bold"), width=6)
        menu["menu"].configure(bg=PANEL, fg=WHITE, activebackground=RED, relief="flat")
        menu.pack(side="left")
        self.button(row, "↓    Add to queue", self.add, True).pack(side="right")
        self.notice = self.label(row, "", "#ff796f", 9)
        self.notice.pack(side="left", padx=8)
        tabs = tk.Frame(window, bg=BG)
        tabs.pack(fill="x", padx=32, pady=(16, 10))
        self.queue = self.button(tabs, "Queue", lambda: self.show(False))
        self.queue.pack(side="left")
        self.history_tab = self.button(tabs, "History", lambda: self.show(True))
        self.history_tab.pack(side="left", padx=6)
        self.clear = self.button(tabs, "Clear history", self.clear_history)
        self.retry_all = self.button(tabs, "Retry All Failed", self.retry_failed, True)
        self.action = self.button(tabs, "Remove selected", self.selected)
        self.action.pack(side="right")
        self.restore = self.button(tabs, "Resume", self.resume_saved, True)
        style = ttk.Style()
        style.theme_use("clam")
        self.monitor = Monitor(self)
        style.configure("Treeview", background=PANEL, fieldbackground=BG, foreground=WHITE,
                        borderwidth=0, rowheight=44, font=(FONT, 10))
        style.map("Treeview", background=[("selected", "#512120")])
        table = tk.Frame(window, bg=BG)
        table.pack(fill="both", expand=True, padx=32, pady=(0, 16))
        self.list = ttk.Treeview(table, columns=("format","name","state"), show="tree", selectmode="browse")
        self.list.column("#0", width=58, stretch=False)
        for key, width in (("format",80),("name",460),("state",110)):
            self.list.column(key, width=width, stretch=key=="name", anchor="center" if key!="name" else "w")
        scroll = ttk.Scrollbar(table, command=self.list.yview)
        self.list.configure(yscrollcommand=scroll.set)
        self.scroll = scroll
        self.empty = tk.Canvas(table, bg=BG, highlightthickness=0, height=100)
        self.list.bind("<Double-1>", self.details)
        startup = music / "startup-test.lnk" if sys.argv[1:2] == ["--smoke"] else startup_path()
        self.preferences = SettingsPage(self,startup)
        self.tray = Tray(self, ROOT / "void.ico")
        self.show(False)
        self.tick()
        self.poll()

    def label(self, parent, text, color, size):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=(FONT, size))

    def button(self, parent, text, command, accent=False):
        normal, hover = (RED, "#ff3028") if accent else ("#232327", "#393940")
        btn = tk.Button(parent, text=text, command=command, bg=normal, fg=WHITE, relief="flat",
                        font=(FONT, 10, "bold"), cursor="hand2", padx=15, pady=6, bd=0,
                        activebackground=hover, activeforeground=WHITE)
        btn.bind("<Enter>", lambda e: btn.configure(bg=hover))
        btn.bind("<Leave>", lambda e: btn.configure(bg=normal))
        return btn

    def draw(self, event):
        c = self.top
        c.delete("all")
        w = event.width
        c.create_polygon(1,19,10,19,21,38,32,19,41,19,21,52,fill=RED)
        c.create_polygon(15,19,27,19,21,29,fill=WHITE)
        for y, text, size, color in [(34,"Void Spotify Downloader",14,WHITE),(94,"T H E   V O I D    /    M U S I C",9,"#ff4b43"),
                                      (142,"Download music",31,WHITE),(189,"Add tracks, albums or playlists from Spotify.",11,GRAY)]:
            c.create_text(54 if y==34 else 0, y, text=text, anchor="w", fill=color,
                          font=(FONT,size,"bold" if y!=189 else "normal"))
        c.create_line(0,67,w,67,fill="#29292d")
        x,y = w-146,211
        self.center = x,y
        for r in range(140,113,-1):
            c.create_oval(x-r,y-r,x+r,y+r,outline=f"#{8+(140-r)*3:02x}0809")
        for r,color in [(114,"#525258"),(112,"#0f0f11"),(46,RED),(9,BG)]:
            c.create_oval(x-r,y-r,x+r,y+r,fill=color,outline="")
        for r in range(51,111,4):
            c.create_oval(x-r,y-r,x+r,y+r,outline="#29292d")
            for a in (20,158):
                c.create_arc(x-r,y-r,x+r,y+r,start=a,extent=24,style="arc",outline="#63636a",width=2)

    def tick(self):
        if self.window.state() in ("withdrawn","iconic"):
            self.window.after(350,self.tick)
            return
        t = time.monotonic()-self.start if self.animate else 0
        if hasattr(self, "center"):
            c = self.top
            x,y = self.center
            c.delete("motion")
            self.angle += (.075 if self.active else .014) if self.animate else 0
            for a in (self.angle,self.angle+math.pi):
                c.create_line(*[n for r in (20,36) for n in (x+r*math.cos(a),y+r*math.sin(a))],
                              width=4,fill=WHITE,tags="motion")
            if self.active:
                p = (t*.42)%1*c.winfo_width()
                c.create_line(p-70,217,p,217,fill=RED,width=3,tags="motion")
        if self.empty.winfo_ismapped():
            c = self.empty
            c.delete("all")
            x,y = c.winfo_width()/2, max(24,c.winfo_height()/2-25)
            for k in range(-6,7):
                h = (22-abs(k)*2)*(.64+.35*math.sin(t*5+k*1.9))
                c.create_line(x+8*k,y-h,x+8*k,y+h,fill="#ff382f",width=4,capstyle="round")
            c.create_text(x,y+40,text="No download history" if self.past else "Your queue is empty",
                          fill=WHITE,font=(FONT,12,"bold"))
        self.window.after(40 if self.animate else 500,self.tick)

    def paste(self):
        try:
            self.input.insert("end", ("\n" if self.input.get("1.0","end").strip() else "")+self.window.clipboard_get().strip())
        except tk.TclError:
            self.notice.configure(text="Clipboard has no text.")

    def open_folder(self):
        try:
            self.music.mkdir(parents=True,exist_ok=True)
            os.startfile(self.music)
        except OSError:
            self.tray.restore()
            self.notice.configure(text="Folder unavailable. Check Settings.")

    def add(self, retry=None):
        try:
            links = parse_links(retry["link"] if retry else self.input.get("1.0","end"))
        except ValueError as exc:
            self.notice.configure(text=str(exc))
            return
        fmt = retry["format"] if retry else self.format.get().lower()
        added = 0
        for link in links:
            if any(j["link"]==link and j["format"]==fmt and Path(j["folder"])==self.music for j in self.pending()):
                continue
            previous = next((j for j in self.jobs if j["link"] == link and j.get("title")), {})
            cached = {k: previous[k] for k in ("title","artist","cover") if k in previous}
            self.jobs.insert(0,dict(id=os.urandom(8).hex(),link=link,format=fmt,state="Queued",detail="",
                                    folder=str(self.music),bitrate=rate_for(fmt,self.prefs["rate"]),
                                    providers=self.prefs["providers"],retries=self.prefs["retries"],**cached))
            added += 1
        self.notice.configure(text="" if added else "Already queued.")
        if added and not retry:
            self.input.delete("1.0","end")
        self.save()
        self.show(False)

    def pending(self):
        return [j for j in self.jobs if j["state"] in PENDING]

    def retryable(self):
        def key(j):
            return (j["link"],j["format"],Path(j["folder"]))
        seen = {key(j) for j in self.pending()}
        failed = []
        for job in self.jobs:
            identity = key(job)
            if identity in seen:
                continue
            seen.add(identity)
            if job["state"] == "Failed":
                failed.append(job)
        return failed

    def retry_failed(self):
        failed = self.retryable()
        if not failed:
            return
        for job in reversed(failed):
            self.jobs.insert(0,dict(job,id=os.urandom(8).hex(),state="Queued",detail="",source="",
                                    providers=self.prefs.get("providers"),retries=self.prefs["retries"]))
        self.save()
        self.notice.configure(text=f"Queued {len(failed)} for retry.")
        self.show(False)

    def save(self):
        save_jobs(self.base,self.jobs)

    def resume_saved(self):
        pending = self.pending()
        if not self.active and pending and pending[-1]["state"] == "Paused":
            pending[-1]["state"] = "Queued"
            self.save()
            self.show(False)

    def show(self, past):
        self.past = past
        self.queue.configure(text=f"Queue   {len(self.pending())}",fg=GRAY if past else "#ff554e")
        self.history_tab.configure(fg="#ff554e" if past else GRAY)
        self.action.configure(text="Retry selected" if past else "Cancel queued")
        pending = self.pending()
        if not past and not self.active and pending and pending[-1]["state"] == "Paused":
            self.restore.pack(side="right", padx=6)
        else:
            self.restore.pack_forget()
        if past:
            self.clear.pack(side="right",padx=6)
            self.retry_all.configure(state="normal" if self.retryable() else "disabled")
            self.retry_all.pack(side="right",padx=3)
        else:
            self.clear.pack_forget()
            self.retry_all.pack_forget()
        rows = [j for j in self.jobs if j["state"] in ("Finished","Failed","Cancelled")] if past else self.pending()[::-1]
        for key in set(self.list.get_children()) - {j["id"] for j in rows}:
            self.list.delete(key)
        for index,j in enumerate(rows):
            title = "  /  ".join(part for part in [j.get("artist"),j.get("title")] if part)
            if j.get("source") and j["state"]=="Finished":
                title += "   ·   " + j["source"]
            if not title and j["state"]=="Queued":
                self.monitor.request("info",j["link"])
            if j.get("cover") and index < 100:
                self.monitor.request("art",j["cover"])
            images = self.monitor.images.get(j.get("cover"))
            thumb = images[1] if images else ""
            status = j["state"]
            if self.active and j is self.active.job and status=="Running":
                status = f"{self.active.progress}%"
            values = (j["format"].upper(),title or j["detail"] or j["link"],status)
            if self.list.exists(j["id"]):
                self.list.item(j["id"],values=values,image=thumb)
            else:
                self.list.insert("",index,iid=j["id"],values=values,image=thumb)
            if self.active and j is self.active.job and self.active.total > 1:
                parent = j["id"]
                if not self.list.get_children(parent):
                    self.list.item(parent,open=True)
                for k,t in enumerate(self.active.tracks.values()):
                    child = parent + ":" + str(k)
                    cover = t.get("cover")
                    if k < 100:
                        self.monitor.request("art",cover)
                    art = self.monitor.images.get(cover)
                    label = f"{t['artist']} / {t['title']}"
                    if t.get("source"):
                        label = f"{t['source']}   ·   {label}"
                    state = t["phase"] if t["phase"] in ("Done","Error","Skipped") else f"{t['percent']}%"
                    fields = dict(values=(str(k+1),label,state),image=art[1] if art else "")
                    if self.list.exists(child):
                        self.list.item(child,**fields)
                    else:
                        self.list.insert(parent,"end",iid=child,**fields)
        if rows:
            self.empty.pack_forget()
            self.scroll.pack(side="right",fill="y")
            self.list.pack(fill="both",expand=True)
        else:
            self.scroll.pack_forget()
            self.list.pack_forget()
            self.empty.pack(fill="both",expand=True)

    def current(self):
        selected = {item.split(":")[0] for item in self.list.selection()}
        return next((j for j in self.jobs if j["id"] in selected),None)

    def details(self,event):
        j = self.current()
        if j:
            source = "\nAudio source: "+j["source"] if j.get("source") else ""
            messagebox.showinfo(j["state"],j["link"]+source+"\n\n"+j["detail"]+"\n\n"+j["folder"])

    def selected(self):
        j = self.current()
        if not j:
            self.notice.configure(text="Select a row first.")
        elif self.past:
            self.add(j)
        elif j["state"]=="Queued" or (j["state"]=="Paused" and not self.active):
            discard_parts(Path(j["folder"]),j)
            self.jobs.remove(j)
            self.save()
            self.show(False)
        else:
            self.notice.configure(text="Only waiting jobs can be removed.")

    def clear_history(self):
        if messagebox.askyesno("Clear history","Clear history and keep music files?"):
            self.jobs = self.pending()
            self.save()
            self.show(True)

    def poll(self):
        try:
            if self.active and self.active.poll():
                finished = self.active.job
                self.active = None
                self.save()
                if not self.closing:
                    self.tray.notify(finished)
                self.show(self.past or not self.pending())
            if self.closing:
                if not self.active:
                    self.window.destroy()
                return
            if not self.active and self.pending() and self.pending()[-1]["state"]=="Queued":
                job = self.pending()[-1]
                try:
                    destination = Path(job["folder"])
                    destination.mkdir(parents=True,exist_ok=True)
                    self.active = Download(job,destination)
                    self.save()
                except OSError as exc:
                    job.update(state="Failed",detail=str(exc))
                    self.save()
                    self.tray.notify(job)
                    self.show(True)
            self.tray.update()
            changed = not self.monitor.results.empty()
            self.monitor.refresh()
            if self.active or changed:
                self.show(self.past)
        finally:
            if not self.closing or self.active:
                self.window.after(150 if self.active else 350,self.poll)

    def request_close(self):
        if self.prefs["close_tray"] and self.tray.ready:
            self.window.withdraw()
        else:
            self.close()

    def close(self):
        if self.closing:
            return
        self.save()
        if self.active and not self.active.cancelled:
            self.active.cancel(interrupt=True)
        self.closing = True
        if not self.active:
            self.window.destroy()
        else:
            self.window.withdraw()


def run():
    ctypes.windll.user32.SetProcessDPIAware()
    test = sys.argv[1:2] == ["--smoke"]
    folder = Path.cwd() if test else Path.home() / "Music" / "THE VOID"
    folder.mkdir(parents=True, exist_ok=True)
    lock = (folder / ".queue.lock").open("a+b")
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        activate_existing()
        return
    window = tk.Tk()
    if test:
        window.withdraw()
    app = Studio(window,folder)
    if "--startup" in sys.argv and app.tray.ready:
        window.withdraw()
    if test:
        if len(sys.argv) > 3:
            fmt = sys.argv[3].upper()
            if fmt not in FORMATS:
                raise ValueError("Unknown audio format")
            app.format.set(fmt)
        app.input.insert("1.0",sys.argv[2])
        app.add()
        def finished():
            if app.pending():
                window.after(500,finished)
            else:
                window.destroy()
        finished()
    try:
        window.mainloop()
    finally:
        app.tray.dispose()
        lock.close()

