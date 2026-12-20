import asyncio
import json
import os
import re
import sys
import tempfile
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

root = Path(__file__).resolve().parent
frozen = getattr(sys, "frozen", False)
if frozen:
    os.environ["PATH"] = str(root) + os.pathsep + os.environ.get("PATH", "")
    if sys.argv[1:2] == ["--engine"]:
        sys.argv.pop(1)
        from spotdl.console import console_entry_point
        console_entry_point()
        sys.exit(0)

music = Path.home() / "Music" / "THE VOID" if frozen else root / "Music"
music.mkdir(parents=True, exist_ok=True)
history = music / ".history.json"
jobs = json.loads(history.read_text()) if history.exists() else []
queue = asyncio.Queue()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
port = 8766 if frozen else 8765
url = f"http://127.0.0.1:{port}"


def save():
    temp = history.with_suffix(".tmp")
    temp.write_text(json.dumps([j for j in jobs if j["state"] in ("Finished", "Failed")][:100]))
    temp.replace(history)


async def worker():
    while True:
        job = await queue.get()
        if job["state"] != "Queued":
            continue
        job["state"] = "Running"
        try:
            with tempfile.TemporaryDirectory() as folder:
                errors = Path(folder) / "errors.txt"
                proc = await asyncio.create_subprocess_exec(
                    sys.executable, *(["--engine"] if frozen else ["-m", "spotdl"]), "download", job["link"],
                    "--format", job["format"], "--overwrite", "skip",
                    "--simple-tui", "--print-errors", "--save-errors", str(errors),
                    cwd=music, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                    env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1"))
                try:
                    async for line in proc.stdout:
                        message = line.decode(errors="replace").strip()
                        if message and "Saved errors to" not in message:
                            job["detail"] = message[-220:]
                    code = await proc.wait()
                finally:
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()
                failures = errors.read_text(encoding="utf8").strip() if errors.exists() else ""
                if failures:
                    job["detail"] = failures.splitlines()[-1][-220:]
                job["state"] = "Failed" if code or failures else "Finished"
        except Exception as exc:
            job.update(state="Failed", detail=str(exc))
        save()


@app.on_event("startup")
async def start():
    app.state.worker = asyncio.create_task(worker())
    if "--open" in sys.argv or (frozen and "--test" not in sys.argv):
        asyncio.get_running_loop().call_later(0.7, webbrowser.open, url)


@app.get("/favicon.ico")
async def icon():
    return FileResponse(root / "void.ico")

@app.get("/")
async def page():
    return FileResponse(root / "void.html", headers={"X-Frame-Options": "DENY"})


@app.get("/jobs")
async def listing():
    return jobs


@app.post("/{action}")
async def change(action: str, request: Request, data: dict):
    if request.headers.get("origin") != url or request.headers.get("X-Void") != "1":
        raise HTTPException(403)
    if action == "folder":
        os.startfile(music)
    elif action == "clear":
        jobs[:] = [j for j in jobs if j["state"] in ("Running", "Queued")]
        save()
    elif action == "remove":
        for j in jobs[:]:
            if j["id"] == data.get("id") and j["state"] == "Queued":
                j["state"] = "Removed"
                jobs.remove(j)
    elif action == "add":
        fmt = data.get("format")
        links = str(data.get("links", "")).split()
        if fmt not in ("mp3", "m4a", "flac", "ogg", "opus", "wav") or not 1 <= len(links) <= 50:
            raise HTTPException(400, "Choose a format and enter 1–50 Spotify links.")
        clean = []
        for link in links:
            match = re.fullmatch(r"https://open\.spotify\.com/(?:intl-[a-z]+/)?((?:track|album|playlist)/[A-Za-z0-9]{22})/?(?:[?#].*)?", link)
            if not match:
                raise HTTPException(400, "Use full Spotify track, album or playlist links.")
            clean.append("https://open.spotify.com/" + match[1])
        added = 0
        for link in clean:
            if any(j["link"] == link and j["format"] == fmt and j["state"] in ("Running", "Queued") for j in jobs):
                continue
            job = dict(id=os.urandom(8).hex(), link=link, format=fmt, state="Queued", detail="")
            jobs.insert(0, job)
            queue.put_nowait(job)
            added += 1
        return added
    else:
        raise HTTPException(404)


if __name__ == "__main__":
    import socket
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            webbrowser.open(url)
            sys.exit(0)
    print("THE VOID  |  Close this window to stop the app.")
    uvicorn.run(app, host="127.0.0.1", port=port, loop="asyncio")
