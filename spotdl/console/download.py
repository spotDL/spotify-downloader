"""
Download module for the console.
"""

import json
import os
import threading
from pathlib import Path
from typing import List

from spotdl.download.downloader import Downloader
from spotdl.utils.search import get_simple_songs

__all__ = ["download"]


def download(
    query: List[str],
    downloader: Downloader,
) -> None:
    """
    Find songs with the provided audio provider and save them to the disk.

    ### Arguments
    - query: list of strings to search for.
    """

    # Parse the query
    songs = get_simple_songs(
        query,
        use_ytm_data=downloader.settings["ytm_data"],
        playlist_numbering=downloader.settings["playlist_numbering"],
        albums_to_ignore=downloader.settings["ignore_albums"],
        album_type=downloader.settings["album_type"],
        playlist_retain_track_cover=downloader.settings["playlist_retain_track_cover"],
    )

    if folder := os.environ.get("SPOTDL_DESKTOP_TEMP"):
        lock = threading.Lock()
        last = {}

        def publish(tracker, message):
            song = tracker.song
            percent = min(100, max(0, int(tracker.progress)))
            with lock:
                stage = tracker.phase_percent if message in ("Downloading", "Converting") else None
                if last.get(song.url) == (message, percent, stage, tracker.source):
                    return
                last[song.url] = (message, percent, stage, tracker.source)
                event = dict(key=song.url, title=song.name, artist=song.artist,
                             cover=song.cover_url, phase=message, percent=percent,
                             source=tracker.source, stage=stage, total=tracker.parent.song_count)
                with Path(folder, "events.jsonl").open("a", encoding="utf8") as stream:
                    stream.write(json.dumps(event) + "\n")

        downloader.progress_handler.update_callback = publish

    # Download the songs
    results = downloader.download_multiple_songs(songs)
    if folder := os.environ.get("SPOTDL_DESKTOP_TEMP"):
        paths = [str(path.resolve()) if path else None for _, path in results]
        Path(folder, "results.json").write_text(json.dumps(paths), encoding="utf8")
