"""
Module which contains the web UI pages.
"""

import json
import logging
import os
import string
import subprocess
import sys
import tempfile
import uuid
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

from flask import Blueprint, abort, g, jsonify, render_template, request, send_file

from spotdl.types.song import Song
from spotdl.utils.console import is_frozen
from spotdl.utils.web import (
    SEARCH_TIMEOUT,
    Client,
    app_state,
    get_client,
    run_with_timeout,
    validate_search_term,
)
from spotdl.web.options import job_settings, option_sections
from spotdl.web.playlist import check_playlist, update_playlist

__all__ = ["router"]

router = Blueprint("routes", __name__)
logger = logging.getLogger(__name__)

# Every text of the web UI, one JSON file per language, English is the default
# and fills the texts another language leaves empty
LOCALES = Path(__file__).parent / "locales"
LANGUAGES = ("en", "es")


@lru_cache(maxsize=None)
def locale_texts(code: str) -> Dict[str, str]:
    """
    Get the texts of a language.

    ### Arguments
    - code: One of LANGUAGES.

    ### Returns
    - returns the texts by key, with English for the ones left empty.
    """

    english = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))
    texts = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
    return {**english, **{key: text for key, text in texts.items() if text}}


def language() -> str:
    """
    Get the language the client chose with the `lang` cookie, English by default.
    """

    chosen = request.cookies.get("lang")
    return chosen if chosen in LANGUAGES else "en"


def translate(key: str, default: str = "", **values: Any) -> str:
    """
    Get a text in the client's language.

    ### Arguments
    - key: The text's key.
    - default: Shown when the text is empty or missing, the key if this is empty.
    - values: Values for the text's {placeholders}.

    ### Returns
    - returns the text.
    """

    found = locale_texts(language()).get(key) or default or key
    return found.format(**values) if values else found


def failure(error: Any, status: int = 400):
    """
    Answer with an error in the client's language.

    ### Arguments
    - error: A text key, or a ValueError with a key and its values.
    - status: The HTTP status.
    """

    key, values = (*error.args, {})[:2] if isinstance(error, Exception) else (error, {})
    return jsonify(detail=translate(str(key), **values)), status


@router.app_context_processor
def add_texts() -> Dict[str, Any]:
    """
    Give the templates the texts in the client's language.
    """

    texts = locale_texts(language())
    return {
        "t": translate,
        "lang": language(),
        "languages": LANGUAGES,
        "js_texts": {
            key: value for key, value in texts.items() if key.startswith("js.")
        },
    }


def current_client() -> Client:
    """
    Get the client named in the request's cookie, create it if needed.

    ### Returns
    - returns the client's state.
    """

    if "client" not in g:
        client_id = request.cookies.get("client_id")
        try:
            g.client = get_client(uuid.uuid4().hex if client_id is None else client_id)
        except ValueError as exception:
            abort(400, str(exception))

    return g.client


@router.after_request
def save_client(response):
    """
    Keep the client ID in a cookie, so the web UI uses the same client.
    """

    if "client" in g and request.cookies.get("client_id") != g.client.client_id:
        response.set_cookie(
            "client_id", g.client.client_id, httponly=True, samesite="Lax"
        )

    return response


def from_this_site() -> bool:
    """
    Whether the request comes from the web UI's own pages or an address the
    user typed, not from another website. Browsers say it in Sec-Fetch-Site,
    scripts that don't send it are allowed.
    """

    return request.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none")


@router.before_request
def block_other_sites():
    """
    Ignore downloads and changes that another website asks the browser for.
    """

    if request.method == "POST" and not from_this_site():
        abort(403)


@router.errorhandler(400)
@router.errorhandler(500)
def handle_error(error):
    """
    Send errors as JSON.
    """

    return jsonify(detail=error.description), error.code


def search_songs(search_term: str) -> List[Dict[str, Any]]:
    """
    Search Spotify for songs.

    ### Arguments
    - search_term: The search term.

    ### Returns
    - returns the details the search results show for each song. Getting the
    full metadata of every result would take a few requests per song.
    """

    if not search_term.strip():
        return []

    songs = []
    for track in Song.search(search_term).get("tracks", {}).get("items", []):
        images = track["album"]["images"]
        songs.append(
            {
                "name": track["name"],
                "artists": [artist["name"] for artist in track["artists"]],
                "album_name": track["album"]["name"],
                "cover_url": (
                    max(images, key=lambda image: image["width"])["url"]
                    if images
                    else None
                ),
                "explicit": track["explicit"],
                "url": f"https://open.spotify.com/track/{track['id']}",
            }
        )

    return songs


# PAGES


@router.get("/")
def home():
    """
    Show the home page.
    """

    # Make the client now, so the page's requests all use the same cookie
    current_client()

    return render_template("home.html.j2")


@router.get("/search")
def search():
    """
    Show the search page, the results are loaded by `/client/search`.
    """

    current_client()

    return render_template(
        "search.html.j2", search_term=request.args.get("q", "").strip()
    )


@router.get("/history")
def history():
    """
    Show the download history, the browser keeps it and fills the page.
    """

    return render_template("history.html.j2")


@router.get("/downloads")
def downloads():
    """
    Show the downloads page, the queue is loaded by `/client/downloads`.
    """

    current_client()

    return render_template("downloads.html.j2")


# WEB UI ACTIONS


def is_local() -> bool:
    """
    Whether the browser runs on the same computer as the server, the only
    case where it can choose folders on it. The page's address must be local
    too, so a website whose name points to 127.0.0.1 (DNS rebinding) or a
    request passed on by a proxy doesn't count.
    """

    return (
        request.remote_addr in ("127.0.0.1", "::1")
        and request.host.rsplit(":", 1)[0] in ("localhost", "127.0.0.1", "[::1]")
        and "X-Forwarded-For" not in request.headers
        and "Forwarded" not in request.headers
    )


@router.get("/client/status")
def client_status():
    """
    Show the client's downloads in the menu of the top bar.
    """

    return render_template(
        "jobs-menu.html.j2", jobs=list(current_client().jobs.values())[::-1]
    )


@router.post("/client/jobs/remove")
def remove_jobs():
    """
    Remove a finished download from the menu and the queue (JSON body with `id`),
    or all of them when `id` is null. Running downloads can't be stopped, they stay.
    """

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return failure("error.invalid")

    client = current_client()
    for job in list(client.jobs.values()):
        if data.get("id") in (None, job.id) and job.status not in (
            "Preparing",
            "Downloading",
        ):
            del client.jobs[job.id]

    return client_status()


@router.get("/client/search")
def client_search():
    """
    Find the songs of the searched links, or search Spotify for the text.
    Nothing is downloaded yet.
    """

    search_term = request.args.get("q", "").strip()
    client = current_client()
    if validate_search_term(search_term):
        links = list(dict.fromkeys(search_term.split()))
        client.resolve(links, retry="poll" not in request.args)
        groups = [
            {"link": link, "selected": True, **client.results[link]}
            for link in links
            if link in client.results
        ]

        return render_template(
            "search-list.html.j2",
            groups=groups,
            active=any(group["status"] == "Resolving" for group in groups),
        )

    try:
        songs = run_with_timeout(search_songs, search_term, timeout=SEARCH_TIMEOUT)
    except Exception as exception:  # pylint: disable=broad-exception-caught
        app_state.logger.error("Search failed: %s", exception)
        return render_template(
            "search-list.html.j2", groups=[], error=exception, active=False
        )

    group = {"title": "Results", "status": "Ready", "songs": songs, "selected": False}

    return render_template(
        "search-list.html.j2", groups=[group] if songs else [], active=False
    )


@router.get("/client/options")
def client_options():
    """
    Show the options of a download, with the server's settings as defaults.
    """

    return render_template(
        "download-options.html.j2",
        sections=option_sections(),
        local=is_local(),
        folder_window=not is_frozen(),
    )


@router.post("/client/jobs")
def client_jobs():
    """
    Start a download (JSON body with `links`, `urls`, `settings` and `destination`).
    """

    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get("destination"), dict):
        return failure("error.invalid")

    if data["destination"].get("mode") == "folder" and not is_local():
        return failure("error.local_only", 403)

    try:
        job = current_client().start_job(
            list(data.get("links") or []),
            list(data.get("urls") or []),
            job_settings(data.get("settings") or {}),
            data["destination"],
            data.get("cookies"),
        )
    except ValueError as exception:
        return failure(exception)

    return jsonify(job.id)


@router.get("/playlist")
def playlist():
    """
    Update a playlist downloaded in a folder of this computer.
    """

    return render_template("playlist.html.j2", local=is_local())


@router.post("/client/playlist/check")
def client_playlist_check():
    """
    Compare a downloaded playlist with Spotify (JSON body with `path`, `link`
    and `settings`) and show what an update would do.
    """

    data = request.get_json()
    if not is_local():
        return failure("error.local_only", 403)

    if not isinstance(data, dict):
        return failure("error.invalid")

    try:
        check = check_playlist(
            current_client(),
            Path(str(data.get("path") or "")),
            str(data.get("link") or "").strip(),
            job_settings(data.get("settings") or {}),
        )
    except ValueError as exception:
        return failure(exception)
    except Exception:  # pylint: disable=broad-exception-caught
        logger.exception("Could not check the playlist")
        return failure("error.playlist")

    return render_template("playlist-check.html.j2", check=check)


@router.post("/client/playlist/update")
def client_playlist_update():
    """
    Update a checked playlist (JSON body with the check's `id`, `delete`,
    `settings` and `cookies`).
    """

    data = request.get_json()
    if not is_local():
        return failure("error.local_only", 403)

    if not isinstance(data, dict):
        return failure("error.invalid")

    try:
        job = update_playlist(
            current_client(),
            str(data.get("id")),
            data.get("delete") is True,
            job_settings(data.get("settings") or {}),
            data.get("cookies"),
        )
    except ValueError as exception:
        return failure(exception)

    return jsonify(job.id if job else None)


@router.get("/client/jobs/<job_id>/zip")
def client_job_zip(job_id: str):
    """
    Send a download's files in a zip.
    """

    job = current_client().jobs.get(job_id)
    if job is None:
        abort(404)

    # Songs are already compressed, store them as they are
    archive = tempfile.TemporaryFile()  # pylint: disable=consider-using-with
    with zipfile.ZipFile(archive, "w") as zip_file:
        for path in job.files():
            if Path(path).is_file():
                zip_file.write(path, job.relative(path))

    archive.seek(0)

    return send_file(
        archive,
        as_attachment=True,
        download_name=f"{job.dirname}.zip",
        mimetype="application/zip",
    )


@router.get("/client/jobs/<job_id>/file")
def client_job_file(job_id: str):
    """
    Send one of a download's files (`name` query parameter, its path inside
    the download's folder).
    """

    job = current_client().jobs.get(job_id)
    name = request.args.get("name")
    files = {job.relative(path): path for path in job.files()} if job else {}
    if name not in files or not Path(files[name]).is_file():
        abort(404)

    return send_file(os.path.abspath(files[name]), as_attachment=True)


@router.route("/client/folders", methods=["GET", "POST"])
def client_folders():
    """
    List the folders inside a folder (`path` query parameter, the home folder
    by default), or create one (JSON body with `path` and `name`).
    Only for a browser on the server's computer.
    """

    if not is_local():
        return failure("error.local_only", 403)

    if request.method == "POST":
        data = request.get_json()
        name = str(data.get("name", "")).strip() if isinstance(data, dict) else ""
        parent = Path(str(data.get("path", ""))) if name else Path()
        if not parent.is_absolute() or name in (".", "..") or Path(name).name != name:
            return failure("error.folder_name")

        try:
            (parent / name).mkdir(exist_ok=True)
        except OSError as exception:
            return failure(str(exception))

        return jsonify(path=str(parent / name))

    folder = Path(request.args.get("path") or Path.home())
    if not folder.is_absolute() or not folder.is_dir():
        return failure("error.folder", 404)

    try:
        folders = sorted(
            entry.name
            for entry in folder.iterdir()
            if entry.is_dir() and not entry.name.startswith((".", "$"))
        )
    except OSError:
        folders = []

    return jsonify(
        path=str(folder),
        parent=str(folder.parent) if folder.parent != folder else None,
        folders=folders,
        drives=[
            f"{letter}:\\"
            for letter in string.ascii_uppercase
            if sys.platform == "win32" and os.path.exists(f"{letter}:\\")
        ],
    )


# Runs apart from the server, a folder window needs its own main thread
PICK_FOLDER = (
    "import sys, tkinter, tkinter.filedialog as d; r = tkinter.Tk(); r.withdraw();"
    "r.attributes('-topmost', True); print(d.askdirectory(initialdir=sys.argv[1]))"
)


@router.post("/client/folders/pick")
def pick_folder():
    """
    Open the computer's folder window and answer with the folder the user
    picked (`path`, empty if they closed it). JSON body with the `path` to
    start in. Only for a browser on the server's computer.
    """

    if not is_local():
        return failure("error.local_only", 403)

    if is_frozen():
        return failure("error.folder_window", 501)

    data = request.get_json(silent=True)
    start = str(data.get("path") or "") if isinstance(data, dict) else ""
    picked = subprocess.run(
        [sys.executable, "-c", PICK_FOLDER, start or str(Path.home())],
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        check=False,
    )
    if picked.returncode != 0:
        return failure("error.folder_window", 501)

    path = picked.stdout.strip()
    return jsonify(path=str(Path(path)) if path else "")


@router.get("/client/downloads")
def client_downloads():
    """
    Show the client's downloads.
    """

    client = current_client()

    return render_template(
        "download-list.html.j2",
        jobs=list(client.jobs.values())[::-1],
        active=client.active,
    )
