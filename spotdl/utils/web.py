"""
Module which contains the web server related function
Flask routes/classes etc.
"""

import argparse
import asyncio
import logging
import mimetypes
import os
import re
import tempfile
import threading
import time
import uuid
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from spotdl.download.downloader import Downloader
from spotdl.download.progress_handler import ClientSongDownload, ProgressHandler
from spotdl.types.options import DownloaderOptions, WebOptions
from spotdl.types.song import Song
from spotdl.utils.arguments import create_parser
from spotdl.utils.config import (
    DOWNLOADER_OPTIONS,
    create_settings_type,
    get_spotdl_path,
)
from spotdl.utils.formatter import create_file_name, sanitize_string
from spotdl.utils.m3u import gen_m3u_files
from spotdl.utils.search import get_simple_songs

__all__ = [
    "WEB_EDITABLE_SETTINGS",
    "Client",
    "Job",
    "get_client",
    "run_with_timeout",
    "ApplicationState",
    "app_state",
    "fix_mime_types",
    "hide_secret_settings",
    "validate_setting",
    "get_settings_changes",
]

logger = logging.getLogger(__name__)

# Settings that clients are allowed to view and change through the web UI.
# Anything else (executable paths, extra yt-dlp/ffmpeg arguments, file paths,
# proxies, ...) can only be set by whoever started the server, because a
# client able to change them could run commands or touch arbitrary files.
WEB_EDITABLE_SETTINGS = {
    "audio_providers",
    "lyrics_providers",
    "genius_token",
    "search_query",
    "filter_results",
    "album_type",
    "only_verified_results",
    "threads",
    "bitrate",
    "format",
    "preload",
    "overwrite",
    "restrict",
    "print_errors",
    "sponsor_block",
    "playlist_numbering",
    "playlist_retain_track_cover",
    "scan_for_songs",
    "fetch_albums",
    "id3_separator",
    "ytm_data",
    "add_unavailable",
    "generate_lrc",
    "force_update_metadata",
    "sync_without_deleting",
    "max_filename_length",
    "detect_formats",
    "redownload",
    "skip_album_art",
    "ignore_albums",
    "skip_explicit",
    "create_skip_file",
    "respect_skip_file",
    "sync_remove_lrc",
}

# Files written next to the songs, their names are paths inside the folder
FOLDER_FILE_SETTINGS = ("m3u", "archive", "save_file", "save_errors")

# Never shown to clients, an empty value keeps the server's
SECRET_SETTINGS = {"genius_token"}


def hide_secret_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    """
    Blank out the settings clients may set but must not read back.

    ### Arguments
    - settings: The settings to send to a client, or to log.

    ### Returns
    - returns a copy of the settings without the secret values.
    """

    return {
        key: None if key in SECRET_SETTINGS else value
        for key, value in settings.items()
    }


# Largest cookies file a client can send
MAX_COOKIES_SIZE = 1024 * 1024

# Options used when a link is turned into songs, not by the downloader
RESOLVE_SETTINGS = (
    "ytm_data",
    "playlist_numbering",
    "ignore_albums",
    "album_type",
    "playlist_retain_track_cover",
)

CLIENT_ID_REGEX = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# Seconds a client can be idle before it is forgotten
CLIENT_TIMEOUT = 60 * 60

# Spotify can hang, give up after this many seconds and show an error
SEARCH_TIMEOUT = 60
RESOLVE_TIMEOUT = 600

# Runs Spotify calls that might hang, so the caller can stop waiting
spotify_calls = ThreadPoolExecutor()

# Inclusive (min, max) bounds for integer settings, None means unbounded
INT_SETTING_BOUNDS = {
    "threads": (1, 64),
    "max_filename_length": (1, None),
}


def type_error(key: str, value: Any, kind: str) -> Optional[str]:
    """
    Check that a setting value has the type its form field sends.

    ### Arguments
    - key: The setting name.
    - value: The new value.
    - kind: The setting's kind, from `setting_kind`.

    ### Returns
    - returns an error message, or None if the type is right.
    """

    if value is None:
        return f"{key} can't be empty" if kind in ("bool", "list") else None

    expected: type = {"bool": bool, "int": int, "list": list, "csv": list}.get(
        kind, str
    )
    if not isinstance(value, expected) or (kind == "int" and isinstance(value, bool)):
        return f"{key} must be a {expected.__name__}"

    if isinstance(value, list) and not all(isinstance(item, str) for item in value):
        return f"{key} must be a list of strings"

    return None


def validate_setting(key: str, value: Any, action: argparse.Action) -> Optional[str]:
    """
    Validate a setting value against its command line argument definition.

    ### Arguments
    - key: The setting name.
    - value: The new value.
    - action: The argparse action that defines the setting.

    ### Returns
    - returns an error message, or None if the value is valid.
    """

    error = type_error(key, value, setting_kind(action))
    if error is not None or value is None:
        return error

    if action.choices is not None:
        values = value if action.nargs == "*" else [value]
        invalid = [item for item in values if str(item) not in action.choices]
        if invalid:
            return f"Invalid value for {key}: {invalid}"

    if key in INT_SETTING_BOUNDS:
        minimum, maximum = INT_SETTING_BOUNDS[key]
        if value < minimum:
            return f"{key} must be at least {minimum}"

        if maximum is not None and value > maximum:
            return f"{key} must be at most {maximum}"

    return None


def get_settings_changes(current: DownloaderOptions, settings: Any) -> Dict[str, Any]:
    """
    Get the setting changes a client is allowed to make.

    ### Arguments
    - current: The client's current settings.
    - settings: The settings sent by the client.

    ### Returns
    - returns the changed settings that are allowed and valid.

    ### Errors
    - ValueError: if the settings aren't a dictionary, or a changed setting
    has an invalid value.
    """

    if not isinstance(settings, dict):
        raise ValueError("Settings must be an object")

    actions = {
        action.dest: action
        for action in create_parser()._actions  # pylint: disable=protected-access
    }

    changes = {}
    for key, value in settings.items():
        # The web UI sends back every setting it received, so unchanged values
        # (including ones it isn't allowed to change) are expected and skipped
        if value is None or value == current.get(key):
            continue

        if key not in WEB_EDITABLE_SETTINGS:
            logger.warning(
                "Ignoring setting that can't be changed from the web UI: %s", key
            )
            continue

        error = validate_setting(key, value, actions[key])
        if error is not None:
            raise ValueError(error)

        changes[key] = value

    return changes


def setting_kind(action: argparse.Action) -> str:
    """
    Get the kind of form field a setting needs.

    ### Arguments
    - action: The argparse action that defines the setting.

    ### Returns
    - returns "bool", "list" (choices), "csv" (free list), "choice", "int" or "text".
    """

    if isinstance(action, argparse._StoreConstAction):  # pylint: disable=W0212
        return "bool"

    if action.nargs == "*":
        return "list" if action.choices else "csv"

    if action.choices:
        return "choice"

    return "int" if action.type is int else "text"


@dataclass
class Job:
    """
    One download started from the web UI, with its own settings and folder.
    """

    id: str
    mode: str
    title: str = "Preparing"
    status: str = "Preparing"
    folder: Optional[Path] = None
    subfolder: bool = False
    songs: Dict[str, ClientSongDownload] = field(default_factory=dict)
    cookies: Optional[str] = None
    # A playlist being updated: its songs in order, with the file they already have
    playlist: Optional[List[Tuple[Song, Optional[str]]]] = None

    @property
    def dirname(self) -> str:
        """
        The folder name for the job's songs, made from its title.
        """

        return sanitize_string(self.title).strip(" .") or "spotDL"

    @property
    def finished(self) -> int:
        """
        The number of songs that are done or failed.
        """

        return sum(
            1
            for download in self.songs.values()
            if download.path or download.progress == 100 or download.message == "Error"
        )

    def files(self) -> List[str]:
        """
        The job's files: its songs, and when the folder is the job's own, the
        other files written there (m3u, archive, ...).
        """

        songs = [download.path for download in self.songs.values() if download.path]
        if self.folder is None or self.mode == "folder" or self.folder.name != self.id:
            return songs

        return songs + sorted(
            str(path)
            for path in self.folder.rglob("*")
            if path.is_file() and str(path) not in songs
        )

    def relative(self, path: str) -> str:
        """
        Get a file's path inside the job's folder, with "/" separators.
        """

        if self.folder is None or not Path(path).is_relative_to(self.folder):
            return Path(path).name

        return Path(path).relative_to(self.folder).as_posix()


class Client:
    """
    Holds the client's state.
    """

    def __init__(self, client_id: str):
        """
        Initialize the client.

        ### Arguments
        - client_id: The client's ID.
        """

        self.client_id = client_id
        self.downloader_settings = DownloaderOptions(
            **create_settings_type(
                Namespace(config=False),
                dict(app_state.downloader_settings),
                DOWNLOADER_OPTIONS,
            )  # type: ignore
        )

        # Songs downloaded through the API, kept when the downloader is re-created
        self.songs: Dict[str, ClientSongDownload] = {}

        # Searched links with their status ("Resolving", "Ready" or "Error"),
        # title and songs, and the downloads started from the web UI
        self.results: Dict[str, Dict[str, Any]] = {}
        self.jobs: Dict[str, Job] = {}

        self.checks: Dict[str, Dict[str, Any]] = {}  # playlists to update
        self.lock = threading.Lock()
        self.last_seen = time.monotonic()

        self.downloader = self.create_downloader()

    def create_downloader(
        self,
        settings: Optional[DownloaderOptions] = None,
        songs: Optional[Dict[str, ClientSongDownload]] = None,
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ) -> Downloader:
        """
        Create a downloader, with the client's settings unless others are given.

        ### Arguments
        - settings: The download's settings, with their own output.
        - songs: The queue the downloader reports progress to.
        - loop: The event loop the downloader runs on.

        ### Returns
        - returns the downloader.
        """

        downloader = Downloader(
            settings=settings or self.downloader_settings,
            loop=loop or app_state.loop,
        )

        # Use the server's output setting, clients can't choose where files go
        if settings is None:
            if not app_state.web_settings.get("web_use_output_dir", False):
                downloader.settings["output"] = str(self.output_dir.absolute())
            else:
                downloader.settings["output"] = app_state.downloader_settings["output"]

        downloader.progress_handler = ProgressHandler(simple_tui=True, web_ui=True)
        downloader.progress_handler.progress_tracker.songs = (
            self.songs if songs is None else songs
        )

        return downloader

    def resolve(self, links: List[str]):
        """
        Find the songs of the given links in the background, without
        downloading them. Links found before are not searched again.

        ### Arguments
        - links: Song, album, playlist or artist links.
        """

        # Only Spotify links, the resolver also reads local files and searches
        links = [link for link in links if validate_search_term(link)]
        with self.lock:
            links = [
                link
                for link in dict.fromkeys(links)
                if self.results.get(link, {}).get("status") in (None, "Error")
            ]
            for link in links:
                self.results[link] = {"status": "Resolving", "title": link, "songs": []}

        if links:
            threading.Thread(target=self.find_songs, args=(links,), daemon=True).start()

    def find_songs(self, links: List[str]):
        """
        Turn links into songs, one by one, so a bad link doesn't stop the others.

        ### Arguments
        - links: Song, album, playlist or artist links.
        """

        for link in links:
            try:
                songs = run_with_timeout(
                    get_simple_songs, [link], timeout=RESOLVE_TIMEOUT
                )
            except Exception as exception:  # pylint: disable=broad-exception-caught
                logger.error("Could not resolve %s: %s", link, exception)
                self.results[link] = {"status": "Error", "title": link, "songs": []}
                continue

            self.results[link] = {
                "status": "Ready",
                "title": job_title(songs) if songs else link,
                "songs": songs,
            }

    def start_job(
        self,
        links: List[str],
        urls: List[str],
        settings: DownloaderOptions,
        destination: Dict[str, Any],
        cookies: Optional[str] = None,
        playlist: Optional[List[Tuple[Song, Optional[str]]]] = None,
    ) -> Job:
        """
        Start downloading the chosen songs of the given links.

        ### Arguments
        - links: The links the songs come from.
        - urls: The songs to download.
        - settings: The download's settings.
        - destination: Where the files go, `mode` is "folder" (a folder on the
        server's computer, `path`), "picker" (a folder the browser chose) or
        "browser" (the browser downloads them). `subfolder` adds a folder named
        after the playlist or album.
        - cookies: The text of a cookies.txt file for yt-dlp, sent by the client.
        - playlist: The songs of a playlist being updated, the m3u file lists
        them all.

        ### Returns
        - returns the job.

        ### Errors
        - ValueError: if there's nothing to download or the destination is invalid.
        """

        links = [link for link in links if validate_search_term(link)]
        urls = [url for url in urls if isinstance(url, str)]
        if not links or not urls:
            raise ValueError("js.no_songs")

        mode = destination.get("mode")
        if mode not in ("folder", "picker", "browser"):
            raise ValueError("js.no_mode")

        if cookies is not None and (
            not isinstance(cookies, str) or len(cookies) > MAX_COOKIES_SIZE
        ):
            raise ValueError("error.cookies")

        job = Job(
            uuid.uuid4().hex[:12],
            mode,
            subfolder=bool(destination.get("subfolder")),
            cookies=cookies or None,
            playlist=playlist,
        )
        if mode == "folder":
            job.folder = Path(str(destination.get("path", "")))
            if not job.folder.is_absolute() or not job.folder.is_dir():
                raise ValueError("error.folder")

        self.jobs[job.id] = job
        threading.Thread(
            target=self.run_job, args=(job, links, set(urls), settings), daemon=True
        ).start()

        return job

    def run_job(
        self, job: Job, links: List[str], urls: Set[str], settings: DownloaderOptions
    ):
        """
        Find a job's songs and download them, like the `download` command does.

        ### Arguments
        - job: The job.
        - links: The links the songs come from.
        - urls: The songs to download.
        - settings: The download's settings.
        """

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        cookie_file = None
        try:
            songs = run_with_timeout(
                get_simple_songs,
                links,
                *(settings[key] for key in RESOLVE_SETTINGS),  # type: ignore
                timeout=RESOLVE_TIMEOUT,
            )
            songs = [song for song in songs if song.url in urls]
            if not songs:
                job.status = "Error: no songs found"
                return

            job.title = job_title(songs)
            if job.folder is None:
                job.folder = (
                    self.output_dir
                    if app_state.web_settings.get("web_use_output_dir", False)
                    else self.output_dir / job.id
                )
            elif job.subfolder:
                job.folder = job.folder / job.dirname

            # Files go inside the job's folder, the m3u file is written here
            # after the downloads so its paths are relative to it
            template = settings["output"]
            m3u_file = settings["m3u"]
            changes: Dict[str, Any] = {
                "output": str(job.folder / template),
                "m3u": None,
            }
            for key in FOLDER_FILE_SETTINGS:
                name = str(settings.get(key) or "")
                if name and not Path(name).is_absolute():
                    changes[key] = str(job.folder / name)

            if job.cookies:
                cookie_file = write_temp_file(job.cookies)
                changes["cookie_file"] = cookie_file
                job.cookies = None

            settings = DownloaderOptions(**{**settings, **changes})  # type: ignore
            for song in songs:
                job.songs[song.url] = ClientSongDownload(song, 0, "Queued")

            job.status = "Downloading"
            downloader = self.create_downloader(settings, job.songs, loop)
            results = downloader.download_multiple_songs(songs)
            for song, path in results:
                if song.url in job.songs:
                    # Songs from albums and playlists start without all their
                    # metadata, the downloader returns the complete song
                    job.songs[song.url].song = song
                    if path is not None:
                        job.songs[song.url].path = str(path)

            if m3u_file and job.playlist is not None:
                downloaded = {song.url: path for song, path in results if path}
                write_m3u(
                    job.folder / m3u_file,
                    [
                        (song, path or downloaded.get(song.url))
                        for song, path in job.playlist
                    ],
                    job.folder,
                )
            elif m3u_file:
                gen_m3u_files(
                    [
                        song
                        for song, path in results
                        if path or settings["add_unavailable"]
                    ],
                    str(job.folder / m3u_file),
                    template,
                    settings["format"],
                    settings["restrict"],
                    False,
                )

            job.status = "Done"
        except Exception as exception:  # pylint: disable=broad-exception-caught
            logger.exception("Download %s failed", job.id)
            job.status = f"Error: {exception}"
            for download in job.songs.values():
                if not download.path and download.progress < 100:
                    download.message = "Error"
        finally:
            loop.close()
            if cookie_file:
                os.remove(cookie_file)

    @property
    def active(self) -> bool:
        """
        Whether links are being resolved or songs are being downloaded.
        """

        return any(
            result["status"] == "Resolving" for result in self.results.values()
        ) or any(
            job.status in ("Preparing", "Downloading") for job in self.jobs.values()
        )

    @property
    def output_dir(self) -> Path:
        """
        The directory the client's downloads are saved in.

        ### Returns
        - returns the directory.
        """

        if not app_state.web_settings.get("web_use_output_dir", False):
            return get_spotdl_path() / f"web/sessions/{self.client_id}"

        # Use the static part of the server's output template, if it ends
        # partway through a file name, use the directory that file would be in
        output_prefix = app_state.downloader_settings["output"].split("{", 1)[0]
        if output_prefix.endswith(("/", os.sep)):
            return Path(output_prefix)

        return Path(output_prefix).parent

    def update_settings(self, settings: Any) -> DownloaderOptions:
        """
        Apply the settings sent by the client and re-initialize the downloader.
        Only settings in WEB_EDITABLE_SETTINGS can be changed, changes to other
        settings are ignored.

        ### Arguments
        - settings: The settings sent by the client.

        ### Returns
        - returns the new settings.

        ### Errors
        - ValueError: if a changed setting has an invalid value.
        """

        changes = get_settings_changes(self.downloader_settings, settings)

        new_settings = DownloaderOptions(
            **{**self.downloader_settings, **changes}  # type: ignore
        )

        logger.info(
            "Applying settings for client %s: %s",
            self.client_id,
            hide_secret_settings(changes),
        )

        old_settings = self.downloader_settings
        self.downloader_settings = new_settings
        try:
            self.downloader = self.create_downloader()
        except Exception:
            # Don't keep settings the downloader can't be created with
            self.downloader_settings = old_settings
            raise

        return new_settings


def write_m3u(
    file: Path, entries: List[Tuple[Song, Optional[Any]]], folder: Path
) -> None:
    """
    Write an m3u file with the files of the given songs, in their order.
    Songs without a file are left out.

    ### Arguments
    - file: The m3u file.
    - entries: The songs with their files.
    - folder: The folder the paths in the file are relative to.
    """

    lines = ["#EXTM3U"]
    for song, path in entries:
        if path:
            extinf = "#EXTINF:{duration},{album-artist} - {title}"
            lines.append(str(create_file_name(song, extinf, "")))
            lines.append(os.path.relpath(path, folder))

    file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_temp_file(text: str) -> str:
    """
    Write text to a new temporary file that only this user can read.

    ### Arguments
    - text: The file's text.

    ### Returns
    - returns the file's path.
    """

    handle, path = tempfile.mkstemp(suffix=".txt")
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.write(text)

    return path


def job_title(songs: List[Song]) -> str:
    """
    Name a list of songs: the playlist or album they share, the song if
    there's only one, or the number of songs.

    ### Arguments
    - songs: The songs.

    ### Returns
    - returns the title, empty for songs from different lists.
    """

    list_names = {song.list_name for song in songs}
    if len(list_names) == 1 and None not in list_names:
        return str(list_names.pop())

    if len(songs) == 1:
        return songs[0].display_name

    return ""


def run_with_timeout(func: Callable, *args: Any, timeout: float) -> Any:
    """
    Run a function and wait for its result, at most `timeout` seconds.

    ### Arguments
    - func: The function to run.
    - args: The function's arguments.
    - timeout: The number of seconds to wait.

    ### Returns
    - returns the function's result.

    ### Errors
    - TimeoutError: if the function takes longer, it keeps running in the background.
    """

    try:
        return spotify_calls.submit(func, *args).result(timeout=timeout)
    except FuturesTimeoutError as exception:
        raise TimeoutError(
            f"no answer from Spotify in {timeout} seconds"
        ) from exception


def get_client(client_id: str) -> Client:
    """
    Get a client, create it if it doesn't exist yet.

    ### Arguments
    - client_id: The client's ID.

    ### Returns
    - returns the client's state.

    ### Errors
    - ValueError: if the client ID isn't valid.
    """

    # Client ids are used in session directory names, so keep them path-safe
    if not CLIENT_ID_REGEX.match(client_id):
        raise ValueError("Invalid client_id.")

    # Forget clients that have been idle for a long time, so they don't
    # keep their downloader in memory until the server stops
    now = time.monotonic()
    for other_id, other in list(app_state.clients.items()):
        if now - other.last_seen > CLIENT_TIMEOUT and not other.active:
            del app_state.clients[other_id]

    if client_id not in app_state.clients:
        app_state.clients[client_id] = Client(client_id)

    client = app_state.clients[client_id]
    client.last_seen = now

    return client


class ApplicationState:
    """
    Class that holds the application state.
    """

    loop: asyncio.AbstractEventLoop
    web_settings: WebOptions
    downloader_settings: DownloaderOptions
    clients: Dict[str, Client] = {}
    logger: logging.Logger


app_state: ApplicationState = ApplicationState()


def fix_mime_types():
    """Fix incorrect entries in the `mimetypes` registry.
    On Windows, the Python standard library's `mimetypes` reads in
    mappings from file extension to MIME type from the Windows
    registry. Other applications can and do write incorrect values
    to this registry, which causes `mimetypes.guess_type` to return
    incorrect values, which causes spotDL to fail to render on
    the frontend.
    This method hard-codes the correct mappings for certain MIME
    types that are known to be either used by TensorBoard or
    problematic in general.
    """

    # Known to be problematic when Visual Studio is installed:
    # https://github.com/tensorflow/tensorboard/issues/3120
    # https://github.com/spotDL/spotify-downloader/issues/1540
    mimetypes.add_type("application/javascript", ".js")

    # Not known to be problematic, but used by spotDL:
    mimetypes.add_type("text/css", ".css")
    mimetypes.add_type("image/svg+xml", ".svg")
    mimetypes.add_type("text/html", ".html")


def validate_search_term(search_term: str) -> bool:
    """
    Check if the search term is one or more Spotify links, separated by spaces.

    ### Arguments
    - search_term: The search term to validate.

    ### Returns
    - True if the search term is valid, False otherwise.
    """
    search_term = re.sub(r"\/intl-\w+\/", "/", search_term)

    return search_term != "" and all(
        re.match(r"https?://open\.spotify\.com/(track|album|playlist|artist)/", link)
        for link in search_term.split()
    )
