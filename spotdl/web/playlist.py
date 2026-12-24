"""
Update a playlist downloaded in a folder, from the web UI.
"""

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from spotdl.types.options import DownloaderOptions
from spotdl.utils.formatter import sanitize_string
from spotdl.utils.search import gather_known_songs, get_simple_songs
from spotdl.utils.web import (
    RESOLVE_SETTINGS,
    RESOLVE_TIMEOUT,
    Client,
    Job,
    job_title,
    run_with_timeout,
    validate_search_term,
    write_m3u,
)

__all__ = ["check_playlist", "update_playlist", "sync_query", "in_folder"]


def check_playlist(
    client: Client, folder: Path, link: str, settings: DownloaderOptions
) -> Dict[str, Any]:
    """
    Compare a playlist downloaded in a folder with the playlist on Spotify,
    like the `sync` command does. The link of a sync file (.spotdl) in the
    folder is used when there's no link.

    ### Arguments
    - client: The client that checks it.
    - folder: The folder with the songs.
    - link: The playlist's link, can be empty.
    - settings: The download's settings, the output template and format
    find the files.

    ### Returns
    - returns the check: `id`, `songs` of the playlist, `missing` songs,
    `found` files of the others, `extra` files no longer in the playlist, the
    `m3u` file, `sync_file` and `up_to_date` when there's nothing to change.

    ### Errors
    - ValueError: if the folder or the link isn't valid.
    """

    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError("error.folder")

    sync_files = [path for path in sorted(folder.glob("*.spotdl")) if sync_query(path)]
    links = [link] if link else sync_query(sync_files[0]) if sync_files else []
    links = [link for link in links if validate_search_term(link)]
    if not links:
        raise ValueError("error.no_link")

    songs = run_with_timeout(
        get_simple_songs,
        links,
        *(settings[key] for key in RESOLVE_SETTINGS),  # type: ignore
        timeout=RESOLVE_TIMEOUT,
    )
    if not songs:
        raise ValueError("error.playlist")

    songs_folder = folder / os.path.dirname(settings["output"].split("{", 1)[0])
    known = gather_known_songs(str(songs_folder / "{title}"), settings["format"])
    urls = {song.url for song in songs}
    # A name with braces would be filled like a template, use the default then
    m3u_files = [
        path
        for path in sorted([*folder.glob("*.m3u8"), *folder.glob("*.m3u")])
        if "{" not in path.name and "}" not in path.name
    ]

    # The m3u file keeps its name, a new one is named after the playlist
    list_name = sanitize_string(songs[0].list_name or job_title(songs) or "playlist")
    m3u = m3u_files[0].name if m3u_files else settings["m3u"] or "{list[0]}.m3u8"
    m3u = re.sub(r"\{list(\[\d+\])?\}", lambda _: list_name, m3u)

    check = {
        "id": uuid.uuid4().hex[:12],
        "folder": folder,
        "links": links,
        "title": job_title(songs),
        "songs": songs,
        "missing": [song for song in songs if song.url not in known],
        "found": {
            url: str(paths[0])
            for url, paths in known.items()
            if url in urls and in_folder(paths[0], folder)
        },
        "extra": sorted(
            path
            for url, paths in known.items()
            if url not in urls
            for path in paths
            if in_folder(path, folder)
        ),
        "m3u": m3u,
        "sync_file": sync_files[0] if sync_files else None,
    }
    check["up_to_date"] = (
        not (check["missing"] or check["extra"]) and (folder / m3u).is_file()
    )
    client.checks = {check["id"]: check}
    return check


def update_playlist(
    client: Client,
    check_id: str,
    delete: bool,
    settings: DownloaderOptions,
    cookies: Optional[str] = None,
) -> Optional[Job]:
    """
    Download the songs a checked playlist is missing and write its m3u file
    again. The songs already in the folder aren't searched again.

    ### Arguments
    - client: The client that checked it.
    - check_id: The check from `check_playlist`.
    - delete: Delete the files no longer in the playlist, and their lyrics.
    - settings: The download's settings.
    - cookies: The text of a cookies.txt file for yt-dlp, sent by the client.

    ### Returns
    - returns the job, None when nothing was missing and the m3u file was
    written right away.

    ### Errors
    - ValueError: if the check doesn't exist.
    """

    check = client.checks.pop(check_id, None)
    if check is None:
        raise ValueError("error.check")

    if delete:
        for path in check["extra"]:
            if not in_folder(path, check["folder"]):
                continue
            path.unlink(missing_ok=True)
            path.with_suffix(".lrc").unlink(missing_ok=True)

    if check["sync_file"]:
        check["sync_file"].write_text(
            json.dumps(
                {
                    "type": "sync",
                    "query": check["links"],
                    "songs": [song.json for song in check["songs"]],
                }
            ),
            encoding="utf-8",
        )

    playlist = [(song, check["found"].get(song.url)) for song in check["songs"]]
    if not check["missing"]:
        m3u_file = check["folder"] / check["m3u"]
        write_m3u(m3u_file, playlist, m3u_file.parent)
        return None

    changes = {"m3u": check["m3u"], "overwrite": "skip"}
    return client.start_job(
        check["links"],
        [song.url for song in check["missing"]],
        DownloaderOptions(**{**settings, **changes}),  # type: ignore
        {"mode": "folder", "path": str(check["folder"])},
        cookies,
        playlist,
    )


def sync_query(path: Path) -> List[str]:
    """
    Read the links of a sync file made by the `sync` command.

    ### Arguments
    - path: The .spotdl file.

    ### Returns
    - returns the links, empty if it isn't a sync file.
    """

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []

    if not isinstance(data, dict) or data.get("type") != "sync":
        return []

    return [link for link in data.get("query") or [] if isinstance(link, str)]


def in_folder(path: Path, folder: Path) -> bool:
    """
    Check that a file can be deleted: it is in the folder, and isn't a link
    to a file somewhere else.

    ### Arguments
    - path: The file.
    - folder: The playlist's folder.
    """

    return not path.is_symlink() and path.resolve().is_relative_to(folder.resolve())
