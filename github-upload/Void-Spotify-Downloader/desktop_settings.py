"""Per-user download preferences and in-window settings view."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog

import pythoncom
from win32com.shell import shell, shellcon

from desktop import atomic_json, provider_order, PROVIDERS

DEFAULT = "128 kbps"
PRESETS = {"Source": "Auto", "Standard": DEFAULT, "High": "192 kbps",
           "Very high": "256 kbps", "Maximum": "320 kbps"}
RATES = ("Auto",) + tuple(f"{n} kbps" for n in (96,128,160,192,224,256,320))
BG, CARD, TEXT, SUB, RED = "#080809", "#151518", "#f7f7f8", "#acacb6", "#e10600"


def rate_for(fmt, rate):
    if fmt.lower() in ("flac", "wav"):
        return "disable"
    if rate == "Auto":
        return "auto"
    return rate.split()[0] + "k" if rate in RATES else "128k"


def startup_path():
    directory = shell.SHGetFolderPath(0, shellcon.CSIDL_STARTUP, 0, 0)
    return Path(directory) / "Void Spotify Downloader.lnk"


def set_startup(path, enabled):
    if not enabled:
        path.unlink(missing_ok=True)
        return
    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                      shell.IID_IShellLink)
    exe = Path(sys.executable)
    args = ["--startup"]
    if not getattr(sys, "frozen", False):
        exe = exe.with_name("pythonw.exe")
        args.insert(0, str(Path(__file__).with_name("desktop.py").resolve()))
    link.SetPath(str(exe))
    link.SetArguments(subprocess.list2cmdline(args))
    link.SetWorkingDirectory(str(exe.parent))
    link.SetDescription("Start Void Spotify Downloader in the notification area")
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), True)


def load_preferences(base):
    data = {"folder": str(base), "rate": DEFAULT, "close_tray": False, "retries": 2,
            "providers": list(PROVIDERS)}
    try:
        prefs = json.loads((base / ".settings.json").read_text(encoding="utf8"))
        if isinstance(prefs, dict):
            data["providers"] = provider_order(prefs.get("providers"))
            if isinstance(prefs.get("folder"), str) and Path(prefs["folder"]).is_absolute():
                data["folder"] = prefs["folder"]
            if prefs.get("rate") in RATES:
                data["rate"] = prefs["rate"]
            data["close_tray"] = prefs.get("close_tray") is True
            if type(prefs.get("retries")) is int and 0 <= prefs["retries"] <= 5:
                data["retries"] = prefs["retries"]
    except (ValueError, OSError):
        pass
    return data


def save_preferences(base, prefs, startup, enabled):
    dest = Path(prefs["folder"].strip()).expanduser()
    if not dest.is_absolute():
        raise ValueError("Choose a full folder path.")
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest):
        pass
    updated = dict(prefs, folder=str(dest))
    old = startup.is_file()
    if old != enabled:
        set_startup(startup, enabled)
    try:
        atomic_json(base / ".settings.json", updated)
    except OSError:
        if old != enabled:
            set_startup(startup, old)
        raise
    return updated


class SettingsPage:
    def __init__(self, app, startup):
        self.app = app
        self.startup = startup
        self.page = tk.Frame(app.window, bg=BG, padx=32, pady=10)
        self.folder = tk.StringVar()
        self.quality = tk.StringVar()
        self.rate = tk.StringVar()
        self.retries = tk.StringVar()
        self.priority = [tk.StringVar() for _ in PROVIDERS]
        self.login = tk.BooleanVar()
        self.close_tray = tk.BooleanVar()
        header = tk.Frame(self.page, bg=BG)
        header.pack(fill="x", pady=(0,12))
        app.button(header, "‹   Back", self.hide).pack(side="left")
        self.text(header, "V O I D    /    S E T T I N G S", -15, "#ff554e").pack(side="right")
        footer = tk.Frame(self.page, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(4,0))
        self.save_button = app.button(footer,"Save settings",self.save,True)
        self.save_button.pack(side="right")
        self.status = self.text(footer,"",-13,SUB)
        self.status.configure(wraplength=450, justify="left")
        self.status.pack(side="left")
        box = self.section("Downloads")
        self.text(box,"Download folder",-14).pack(anchor="w")
        line = tk.Frame(box,bg=CARD)
        line.pack(fill="x",pady=(4,14))
        app.button(line,"Browse…",self.browse).pack(side="right",padx=(10,0))
        entry = tk.Entry(line,bg=BG,fg=TEXT,insertbackground=TEXT,relief="flat",font=("Segoe UI",-14),
                         textvariable=self.folder,highlightthickness=1,highlightbackground="#393940",highlightcolor=RED)
        entry.pack(fill="x",expand=True,ipady=7)
        audio = tk.Frame(box,bg=CARD)
        audio.pack(fill="x")
        self.menu(audio,"Audio quality",self.quality,(*PRESETS,"Custom"),self.preset)
        self.menu(audio,"Target bitrate",self.rate,RATES,self.manual)
        self.menu(audio,"Automatic retries",self.retries,("Off","1","2","3","4","5"),lambda _: None)
        self.text(box,"MP3, M4A, OGG and Opus use the selected bitrate. FLAC and WAV use lossless encoding.",
                  -13,SUB).pack(anchor="w",pady=(10,0))
        self.text(box,"Each retry checks all audio sources again. Off still allows fallback sources.",
                  -13,SUB).pack(anchor="w")
        self.text(box,"Provider priority   /   First to last", -15, "#ff615b").pack(anchor="w",pady=(9,0))
        priority = tk.Frame(box,bg=CARD)
        priority.pack(fill="x")
        for index,variable in enumerate(self.priority):
            priority.columnconfigure(index,weight=1,uniform="sources")
            cell=tk.Frame(priority,bg=CARD)
            cell.grid(row=0,column=index,sticky="ew",padx=(0,4))
            self.text(cell,str(index+1),-13,SUB).pack(side="left",padx=(0,4))
            selector=tk.OptionMenu(cell,variable,*PROVIDERS.values(),
                                   command=lambda name,i=index:self.swap(i,name))
            selector.configure(bg="#29292e",fg=TEXT,activebackground="#414149",
                               activeforeground=TEXT,highlightthickness=0,relief="flat",
                               font=("Segoe UI",-13),anchor="w",width=1)
            selector["menu"].configure(bg=CARD,fg=TEXT,activebackground=RED,relief="flat")
            selector.pack(side="left",fill="x",expand=True,pady=3)
        options = self.section("Windows")
        for label,var,help_text in [
            ("Start with Windows",self.login,"Launch in the tray when you sign in."),
            ("Close to system tray",self.close_tray,"Keep downloading when you click X. Use the tray menu to quit.")]:
            tk.Checkbutton(options,text=label,variable=var,anchor="w",font=("Segoe UI",-15,"bold"),
                           fg=TEXT,bg=CARD,selectcolor=RED,activebackground=CARD,activeforeground=TEXT,
                           highlightthickness=0,cursor="hand2").pack(fill="x")
            self.text(options,help_text,-13,SUB).pack(anchor="w",padx=25,pady=(0,8))

    def text(self,parent,text,size,color=TEXT):
        return tk.Label(parent,text=text,font=("Segoe UI",size,"bold" if size<=-15 else "normal"),
                        bg=parent["bg"],fg=color,anchor="w",justify="left",wraplength=615)

    def section(self,title):
        box=tk.Frame(self.page,bg=CARD,padx=18,pady=9,highlightthickness=1,highlightbackground="#303035")
        box.pack(fill="x",pady=(0,12))
        self.text(box,title,-20).pack(anchor="w",pady=(0,9))
        return box

    def swap(self, index, name):
        other = self.order.index(name)
        self.order[index],self.order[other] = self.order[other],self.order[index]
        for variable,value in zip(self.priority,self.order):
            variable.set(value)

    def menu(self,parent,label,var,items,command):
        col=tk.Frame(parent,bg=CARD)
        col.pack(side="left",expand=True,fill="x",padx=(0,10))
        self.text(col,label,-14).pack(anchor="w")
        menu=tk.OptionMenu(col,var,*items,command=command)
        menu.configure(bg="#29292e",fg=TEXT,activebackground="#414149",activeforeground=TEXT,
                       relief="flat",highlightthickness=0,anchor="w",font=("Segoe UI",-14))
        menu["menu"].configure(bg=CARD,fg=TEXT,activebackground=RED,relief="flat")
        menu.pack(fill="x",pady=(4,0))

    def preset(self,value):
        if value in PRESETS:
            self.rate.set(PRESETS[value])
        elif self.rate.get() in PRESETS.values():
            self.rate.set("160 kbps")

    def manual(self,value):
        self.quality.set(next((k for k,v in PRESETS.items() if v==value),"Custom"))

    def browse(self):
        folder=filedialog.askdirectory(parent=self.app.window,initialdir=self.folder.get(),title="Choose download folder")
        if folder:
            self.folder.set(folder)

    def open(self):
        prefs=self.app.prefs
        self.folder.set(prefs["folder"])
        self.rate.set(prefs["rate"])
        self.retries.set(str(prefs["retries"] or "Off"))
        self.order = [PROVIDERS[key] for key in provider_order(prefs.get("providers"))]
        for variable,name in zip(self.priority,self.order):
            variable.set(name)
        self.manual(self.rate.get())
        self.login.set(self.startup.is_file())
        self.close_tray.set(prefs["close_tray"])
        self.status.configure(text="Changes apply to new jobs. Existing files stay where they are.",fg=SUB)
        self.page.place(x=0,y=0,relwidth=1,relheight=1)
        self.page.lift()

    def hide(self):
        self.page.place_forget()
        self.app.input.focus_set()

    def save(self):
        retries = 0 if self.retries.get()=="Off" else int(self.retries.get())
        keys = {name:key for key,name in PROVIDERS.items()}
        prefs=dict(folder=self.folder.get(),rate=self.rate.get(),close_tray=self.close_tray.get(),
                   retries=retries,providers=[keys[v.get()] for v in self.priority])
        try:
            self.app.prefs=save_preferences(self.app.base,prefs,self.startup,self.login.get())
        except (ValueError,OSError,RuntimeError,pythoncom.com_error) as exc:
            self.status.configure(text=str(exc)[:110],fg="#ff796f")
            return
        self.app.music=Path(self.app.prefs["folder"])
        self.folder.set(str(self.app.music))
        self.status.configure(text="Saved. New jobs will use these settings.",fg="#80d9ac")
