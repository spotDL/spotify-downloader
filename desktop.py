"""Windowless Windows entry point and download subprocess."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import psutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROVIDERS = {"youtube-music":"YouTube Music", "youtube":"YouTube",
             "bandcamp":"Bandcamp", "soundcloud":"SoundCloud"}


def provider_order(order):
    if (isinstance(order, (tuple, list)) and len(order) == len(PROVIDERS)
            and all(key in order for key in PROVIDERS)):
        return list(order)
    return list(PROVIDERS)


FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    os.environ["PATH"] = str(ROOT) + os.pathsep + os.environ.get("PATH", "")


def engine():
    # A GUI subsystem executable has no standard handles. Keep child diagnostics
    # in the per-job directory, and keep FFmpeg and provider probes windowless.
    sys.stdout = sys.stderr = open(sys.argv[2], "w", encoding="utf8", buffering=1)
    sys.stdin = open(os.devnull)
    del sys.argv[1:3]
    original = subprocess.Popen.__init__

    def silent(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        original(self, *args, **kwargs)

    subprocess.Popen.__init__ = silent
    try:
        # spotapi initializes terminal colors via os.system("") at import.
        # Windows starts cmd.exe even for this empty command.
        system = os.system
        try:
            os.system = lambda command: 0 if command == "" else system(command)
            from spotdl.console import console_entry_point
        finally:
            os.system = system
        console_entry_point()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__" and sys.argv[1:2] == ["--engine"]:
    engine()
    sys.exit(0)


def parse_links(text):
    links = []
    for item in text.split():
        match = re.fullmatch(r"https://open\.spotify\.com/(?:intl-[a-z]+/)?((?:track|album|playlist)/[A-Za-z0-9]{22})/?(?:[?#].*)?", item)
        if not match:
            raise ValueError("Use full Spotify track, album or playlist links.")
        links.append("https://open.spotify.com/" + match[1])
    if not 1 <= len(links) <= 50:
        raise ValueError("Enter 1–50 Spotify links.")
    return list(dict.fromkeys(links))


PENDING = ("Queued", "Running", "Paused", "Cancelling")


def parts_dir(music, job):
    key = job.get("id", "")
    if re.fullmatch("[0-9a-f]{16}", key):
        return music / (".void-parts-" + key)
    return None


def discard_parts(music, job):
    path = parts_dir(music, job)
    if path and path.is_dir() and path.resolve() == music.resolve() / path.name:
        shutil.rmtree(path, ignore_errors=True)


def atomic_json(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8") as stream:
        json.dump(data, stream)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)


def save_jobs(folder, jobs):
    history = [j for j in jobs if j["state"] not in PENDING][:100]
    pending = [j for j in jobs if j["state"] in PENDING and j["state"] != "Cancelling"]
    atomic_json(folder / ".history.json", history)
    atomic_json(folder / ".queue.json", pending)


def load_jobs(folder):
    def read(name):
        path = folder / name
        return json.loads(path.read_text(encoding="utf8")) if path.exists() else []

    history = read(".history.json")
    seen = {j["id"] for j in history}
    pending = []
    for job in read(".queue.json"):
        if job["id"] in seen or job["state"] not in ("Queued", "Paused", "Running"):
            continue
        if job["state"] == "Running":
            job.update(state="Queued", detail="Resuming saved download")
        pending.append(job)
        seen.add(job["id"])
    return pending + history


class Download:
    def __init__(self, job, music):
        self.temp = tempfile.TemporaryDirectory(dir=music, prefix=".void-", ignore_cleanup_errors=True)
        self.log = Path(self.temp.name) / "output.log"
        self.errors = self.log.with_suffix(".txt")
        self.music = music
        self.job = job
        self.before = self.files()
        self.offset = 0
        self.tracks = {}
        self.total = 0
        self.paused = []
        self.cancelled = False
        self.interrupted = False
        parts = parts_dir(music, job)
        self.proc = subprocess.Popen([
            sys.executable, *([] if FROZEN else [str(Path(__file__).resolve())]),
            "--engine", str(self.log), "download", job["link"],
            "--format", job["format"], "--overwrite", "skip",
            "--bitrate", job.get("bitrate","128k"),
            "--simple-tui", "--print-errors", "--save-errors", str(self.errors),
            "--ffmpeg", str(ROOT / "ffmpeg.exe") if FROZEN else "ffmpeg",
        ], cwd=music, creationflags=subprocess.CREATE_NO_WINDOW,
            env=dict(os.environ, SPOTDL_DESKTOP_TEMP=self.temp.name,
                     VOID_AUDIO_RETRIES=str(job.get("retries",2)),
                     VOID_AUDIO_ORDER=",".join(provider_order(job.get("providers"))),
                     SPOTDL_DESKTOP_LIBRARY=str(music.resolve()),
                     SPOTDL_DESKTOP_PARTS=str(parts.resolve()) if parts else self.temp.name))
        job.update(state="Running", detail="Looking up Spotify metadata…")

    def files(self):
        return {p for p in self.music.glob("*." + self.job["format"]) if p.stat().st_size}

    def pause(self):
        if self.paused or self.proc.poll() is not None:
            return
        root = psutil.Process(self.proc.pid)
        try:
            root.suspend()
            self.paused.append(root)
            for child in root.children(recursive=True):
                try:
                    child.suspend()
                    self.paused.append(child)
                except psutil.NoSuchProcess:
                    pass
        except psutil.Error:
            self.resume()
            raise
        self.job["state"] = "Paused"

    def resume(self):
        while self.paused:
            try:
                self.paused[-1].resume()
            except psutil.NoSuchProcess:
                pass
            self.paused.pop()
        self.job["state"] = "Running"

    def cancel(self, *, interrupt=False):
        if self.proc.poll() is not None:
            return
        state = self.job["state"]
        self.pause()
        for process in reversed(self.paused):
            try:
                process.kill()
            except psutil.NoSuchProcess:
                pass
        self.cancelled = True
        self.interrupted = interrupt
        self.job["state"] = state if interrupt else "Cancelling"

    def read_events(self):
        path = self.log.with_name("events.jsonl")
        if not path.exists():
            return
        with path.open("rb") as stream:
            stream.seek(self.offset)
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                event = json.loads(line)
                self.offset += len(line)
                self.total = max(self.total, event["total"])
                self.tracks[event["key"]] = event
                if self.total == 1:
                    self.job.update(title=event["title"], artist=event["artist"], cover=event["cover"])
                    self.job["source"] = event.get("source", "")

    @property
    def progress(self):
        return int(sum(t["percent"] for t in self.tracks.values()) / max(1,self.total))

    def poll(self):
        code = self.proc.poll()
        self.read_events()
        if self.cancelled:
            if code is None or any(p.is_running() for p in self.paused):
                return False
            if not self.interrupted:
                self.job.update(state="Cancelled", detail="Completed files kept")
                discard_parts(self.music, self.job)
            self.temp.cleanup()
            return True
        if code is None:
            return False
        output = self.log.read_text(encoding="utf8", errors="replace") if self.log.exists() else ""
        lines = [s.strip() for s in output.splitlines() if s.strip() and not s.startswith("Saved errors")]
        errors = self.errors.read_text(encoding="utf8", errors="replace").strip() if self.errors.exists() else ""
        manifest = self.log.with_name("results.json")
        paths = json.loads(manifest.read_text(encoding="utf8")) if manifest.exists() else []
        valid = {Path(p) for p in paths if p and Path(p).suffix.lower() == "." + self.job["format"]
                 and Path(p).is_file() and Path(p).stat().st_size > 0}
        added = valid - self.before
        count = f"{len(valid)}/{len(paths)} files"
        if code or errors:
            detail = errors.splitlines()[-1] if errors else (lines or ["Download failed"])[-1]
            self.job.update(state="Failed", detail=(count + " · " if paths else "") + detail[-550:])
        elif not paths or len(valid) != len(paths):
            self.job.update(state="Failed", detail=count + " · Missing or duplicate output")
        elif added:
            detail = next(iter(added)).name if len(paths) == 1 else f"{count} · {len(added)} new"
            self.job.update(state="Finished", detail=detail)
        else:
            self.job.update(state="Finished", detail=count + " already in your music folder")
        discard_parts(self.music, self.job)
        self.temp.cleanup()
        return True


if __name__ == "__main__":
    from desktop_ui import run
    run()
