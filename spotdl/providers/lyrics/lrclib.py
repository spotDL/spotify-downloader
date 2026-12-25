"""
LRCLib lyrics provider.

Free, keyless API with both plain and synced lyrics: https://lrclib.net/docs
"""

import random
import threading
import time
from typing import Any, Dict, List, Optional

import requests

from spotdl._version import __version__
from spotdl.providers.lyrics.base import LyricsProvider
from spotdl.utils.config import GlobalConfig
from spotdl.utils.formatter import slugify

__all__ = ["Lrclib"]

SEARCH_URL = "https://lrclib.net/api/search"

# LRCLib requires clients to identify themselves and gives them a higher rate limit.
HEADERS = {
    "User-Agent": f"spotDL v{__version__} (https://github.com/spotDL/spotify-downloader)"
}

INSTRUMENTAL_MARKER = "[Instrumental]"

MAX_ATTEMPTS = 3
MAX_WAIT = 30


class Lrclib(LyricsProvider):
    """
    LRCLib lyrics provider class.
    """

    def __init__(self):
        """
        Init the lyrics provider.
        """

        super().__init__()

        self._lock = threading.Lock()
        self._retry_at = 0.0

    def get_results(self, name: str, artists: List[str], **kwargs) -> Dict[str, str]:
        """
        Returns the results for the given song.

        ### Arguments
        - name: The name of the song.
        - artists: The artists of the song.
        - kwargs: Additional arguments. `duration` is the length of the song in seconds.

        ### Returns
        - A dictionary with the results. (The key is the title and the value is the lyrics.)

        ### Notes
        - The search response already includes the lyrics, so they are returned instead
            of a url. This way each song takes a single request.
        """

        artist = artists[0] if artists else ""
        items = self._search({"artist_name": artist, "track_name": name})

        duration = kwargs.get("duration")
        if duration:
            items.sort(key=lambda item: abs((item.get("duration") or 0) - duration))

        results: Dict[str, str] = {}
        for item in items:
            if item.get("instrumental"):
                lyrics = INSTRUMENTAL_MARKER
            else:
                lyrics = (item.get("plainLyrics") or "").strip()
                lyrics = lyrics or (item.get("syncedLyrics") or "").strip()

            if not lyrics:
                continue

            # Every release of a song is listed under the same title, sometimes with
            # different case. Those get the same score, so only keep the first one.
            title = f"{item.get('artistName', artist)} - {item.get('trackName', name)}"
            results.setdefault(slugify(title), lyrics)

        return results

    def extract_lyrics(self, url: str, **_) -> Optional[str]:
        """
        Returns the lyrics found by get_results.

        ### Arguments
        - url: The lyrics returned by get_results.
        - kwargs: Additional arguments.

        ### Returns
        - The lyrics of the song.
        """

        return url

    def _search(self, params: Dict[str, str]) -> List[Dict[str, Any]]:
        """
        Searches LRCLib, one request at a time, waiting when it asks to slow down.

        ### Arguments
        - params: The query parameters.

        ### Returns
        - The list of matching records.
        """

        # Songs are downloaded in parallel, the lock makes all of them wait together.
        with self._lock:
            for _ in range(MAX_ATTEMPTS):
                wait = self._retry_at - time.monotonic()
                if wait > MAX_WAIT:
                    raise requests.RequestException(
                        f"Rate limited for {wait:.0f} seconds"
                    )

                if wait > 0:
                    time.sleep(wait)

                response = requests.get(
                    SEARCH_URL,
                    params=params,
                    headers=HEADERS,
                    timeout=10,
                    proxies=GlobalConfig.get_parameter("proxies"),
                )

                if response.status_code not in (429, 503):
                    break

                retry_after = response.headers.get("Retry-After", "")
                delay = int(retry_after) if retry_after.isdigit() else 1
                self._retry_at = time.monotonic() + delay * random.uniform(1, 1.3)

        response.raise_for_status()

        return response.json()
