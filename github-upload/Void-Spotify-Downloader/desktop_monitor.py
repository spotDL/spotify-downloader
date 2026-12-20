"""Desktop progress display. Network work stays off the Tk event loop."""
import io
import queue
import threading
import tkinter as tk
from tkinter import ttk
from urllib.parse import urlsplit

import requests
from PIL import Image, ImageOps, ImageTk

BG = "#080809"
SILVER = "#bdbdc6"


class Monitor:
    def __init__(self, app):
        self.app = app
        self.tasks = queue.Queue()
        self.results = queue.Queue()
        self.requested = set()
        self.images = {}
        self.focus = None
        self.frame = tk.Frame(app.top, bg=BG)
        self.art = tk.Label(self.frame, bg="#201619", fg="#ff4137", text="♫", font=("Segoe UI",32))
        self.art.place(x=0,y=12,width=118,height=118)
        controls = tk.Frame(self.frame,bg=BG)
        controls.place(relx=1,y=18,anchor="ne",width=108)
        self.pause = app.button(controls,"Pause",self.toggle,True)
        self.pause.pack(fill="x",pady=4)
        self.cancel = app.button(controls,"Cancel",self.stop)
        self.cancel.pack(fill="x",pady=4)
        info = tk.Frame(self.frame,bg=BG)
        info.place(x=138,y=7,relwidth=1,width=-264,height=130)
        self.title = app.label(info,"","#ffffff",14)
        self.title.configure(anchor="w",font=("Segoe UI",-19,"bold"))
        self.title.pack(fill="x")
        line = tk.Frame(info,bg=BG)
        line.pack(fill="x")
        self.source = app.label(line,"","#ff615b",10)
        self.source.configure(font=("Segoe UI",-13,"bold"))
        self.source.pack(side="right")
        self.byline = app.label(line,"",SILVER,10)
        self.byline.configure(anchor="w",font=("Segoe UI",-14))
        self.byline.pack(side="left",fill="x",expand=True)
        self.bars = []
        for key, color in (("Track","#ed241d"),("Collection","#ccccd3")):
            style = key+".Horizontal.TProgressbar"
            ttk.Style().configure(style,background=color,troughcolor="#303037",borderwidth=0,
                                  lightcolor=color,darkcolor=color,thickness=6)
            label = app.label(info,"",SILVER,9)
            label.configure(anchor="w",font=("Segoe UI",-13))
            label.pack(fill="x",pady=(3,0))
            bar = ttk.Progressbar(info,style=style,length=1,maximum=100)
            bar.pack(fill="x",pady=(2,0))
            self.bars.append((label,bar))
        for _ in range(2):
            threading.Thread(target=self.fetch,daemon=True).start()

    def request(self, kind, url):
        if url and (kind,url) not in self.requested:
            self.requested.add((kind,url))
            self.tasks.put((kind,url))

    def fetch(self):
        while True:
            kind,url = self.tasks.get()
            try:
                if kind=="info":
                    data=requests.get("https://open.spotify.com/oembed",params={"url":url},timeout=8).json()
                    self.results.put((kind,url,(data["title"],data.get("thumbnail_url"))))
                elif urlsplit(url).scheme=="https" and urlsplit(url).hostname.endswith((".scdn.co",".spotifycdn.com")):
                    response=requests.get(url,timeout=10)
                    response.raise_for_status()
                    with Image.open(io.BytesIO(response.content)) as image:
                        self.results.put((kind,url,ImageOps.fit(image.convert("RGB"),(118,118))))
            except (requests.RequestException,ValueError,KeyError,OSError,AttributeError):
                continue

    def drain(self):
        while not self.results.empty():
            kind,url,value=self.results.get_nowait()
            if kind=="info":
                for job in self.app.jobs:
                    if job["link"]==url and not job.get("artist"):
                        job.update(title=value[0],cover=value[1])
                self.request("art",value[1])
            else:
                self.images[url]=(ImageTk.PhotoImage(value),ImageTk.PhotoImage(value.resize((36,36))))
        while len(self.images)>120:
            key=next(iter(self.images))
            del self.images[key]
            self.requested.discard(("art",key))

    def control(self, command):
        active=self.app.active
        if not active or active.cancelled:
            return
        try:
            getattr(active,command)()
            self.app.save()
            self.app.notice.configure(text="")
        except Exception as exc:
            self.app.notice.configure(text=str(exc)[:46])
        self.refresh()

    def toggle(self):
        self.control("resume" if self.app.active.paused else "pause")

    def stop(self):
        self.control("cancel")

    def refresh(self):
        self.drain()
        active=self.app.active
        if not active:
            self.frame.place_forget()
            self.focus=None
            return
        self.frame.place(x=0,y=68,relwidth=1,height=148)
        job=active.job
        if not job.get("title"):
            self.request("info",job["link"])
        tracks=active.tracks
        done=sum(t["phase"] in ("Done","Skipped") for t in tracks.values())
        running=[t for t in tracks.values() if t["phase"] not in ("Done","Skipped","Error")]
        if not any(t["key"]==self.focus for t in running):
            self.focus=running[0]["key"] if running else next(reversed(tracks),None)
        track=tracks.get(self.focus,{})
        name=track.get("title") or job.get("title") or "Reading Spotify link…"
        artist=track.get("artist") or job.get("artist") or job["link"].split("/")[-2].title()
        cover=track.get("cover") or job.get("cover")
        self.request("art",cover)
        images=self.images.get(cover) or self.images.get(job.get("cover"))
        self.art.configure(image=images[0] if images else "",text="" if images else "♫")
        self.title.configure(text=name)
        self.byline.configure(text=artist+"   /   "+job["format"].upper())
        source = track.get("source")
        self.source.configure(text=f"●  {source}" if source else "")
        phase=track.get("phase") or "Looking up metadata"
        if active.paused:
            phase=job["state"]
        self.pause.configure(text="Resume" if active.paused else "Pause")
        pct=track.get("percent",0)
        if track.get("stage") is not None:
            pct=track["stage"]
            if active.paused:
                phase += " · " + track["phase"]
        labels=[f"{phase}   ·   {pct}%",f"{done} of {active.total or '…'} tracks ready   ·   {active.progress}% overall"]
        for (label,bar),caption,value in zip(self.bars,labels,[pct,active.progress]):
            label.configure(text=caption)
            bar.configure(value=value)
