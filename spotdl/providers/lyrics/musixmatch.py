"""
MusixMatch lyrics provider.
"""

import json
import re
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from spotdl.providers.lyrics.base import LyricsProvider
from spotdl.utils.config import GlobalConfig
from spotdl.utils.formatter import ratio, slugify

__all__ = ["MusixMatch"]

LYRICS_URL = "https://www.musixmatch.com/lyrics"

# The most lyrics pages requested for a single song
MAX_CANDIDATES = 6

# The lowest title similarity (0-100) for a page to count as the requested song
MIN_TITLE_RATIO = 85


class MusixMatch(LyricsProvider):
    """
    MusixMatch lyrics provider class.

    The search page of musixmatch.com rejects every automated request,
    so this provider does not search. It builds the address of the lyrics page
    from the artists and the title, and keeps the page only when it is the same song.
    """

    def __init__(self):
        """
        Init the lyrics provider and the store of lyrics found by get_results.
        """

        super().__init__()

        # url -> lyrics of the pages that get_results has already downloaded
        self._lyrics_by_url: Dict[str, Optional[str]] = {}

    @staticmethod
    def to_vanity(text: str) -> str:
        """
        Converts text to the form musixmatch.com uses in the address of a lyrics page.

        ### Arguments
        - text: The artist or the title.

        ### Returns
        - The text with every run of punctuation and spaces replaced by a hyphen.
          (e.g. "Don't Stop Me Now" -> "Don-t-Stop-Me-Now")
        """

        return re.sub(r"[\W_]+", "-", text).strip("-")

    @staticmethod
    def shorten_name(name: str) -> str:
        """
        Removes the version and the featured artists from the name of a song.

        ### Arguments
        - name: The name of the song.

        ### Returns
        - The name without its suffix.
          (e.g. "Song - Remastered 2011" and "Song (feat. Artist)" -> "Song")
        """

        return re.sub(r"\s+-\s.*$|\s*[(\[].*$", "", name)

    @staticmethod
    def get_candidate_paths(name: str, artists: List[str]) -> List[str]:
        """
        Returns the lyrics page paths that the song is likely to have.

        ### Arguments
        - name: The name of the song.
        - artists: The artists of the song.

        ### Returns
        - A list of "artist/title" paths, the most likely first.
        """

        artist_vanities = [
            vanity for vanity in map(MusixMatch.to_vanity, artists) if vanity
        ]
        if not artist_vanities:
            return []

        main_artist = artist_vanities[0]
        artist_parts = [main_artist]
        if len(artist_vanities) > 1:
            # Collaborations are stored as "A feat. B" or as "A & B"
            artist_parts.insert(0, f"{main_artist}-feat-{artist_vanities[1]}")
            artist_parts.append(f"{main_artist}-{artist_vanities[1]}")

        title_parts = []
        for title in (MusixMatch.shorten_name(name), name):
            vanity = MusixMatch.to_vanity(title)
            if vanity and vanity not in title_parts:
                title_parts.append(vanity)

        paths = [
            f"{artist_part}/{title_part}"
            for title_part in title_parts
            for artist_part in artist_parts
        ]

        return paths[:MAX_CANDIDATES]

    @staticmethod
    def parse_page(html: str) -> Optional[Dict[str, Any]]:
        """
        Reads the song and its lyrics out of a lyrics page.

        ### Arguments
        - html: The html of the lyrics page.

        ### Returns
        - A dictionary with the keys `name`, `artist` and `lyrics`,
          or None if the page does not describe a song.
        """

        data_tag = BeautifulSoup(html, "html.parser").select_one("script#__NEXT_DATA__")
        if data_tag is None:
            return None

        try:
            data = json.loads(data_tag.get_text())
            track_info = data["props"]["pageProps"]["data"]["trackInfo"]["data"]
            track = track_info["track"]
            name = track["name"]
        except (ValueError, KeyError, TypeError):
            return None

        if not isinstance(name, str) or not name:
            return None

        artist = track.get("artistName")
        lyrics_data = track_info.get("lyrics")
        lyrics = lyrics_data.get("body") if isinstance(lyrics_data, dict) else None
        if not isinstance(lyrics, str) or not lyrics.strip():
            lyrics = None
        else:
            # The site writes apostrophes as the prime character (U+2032)
            lyrics = lyrics.replace("′", "'").strip()

        return {
            "name": name,
            "artist": artist if isinstance(artist, str) else "",
            "lyrics": lyrics,
        }

    @staticmethod
    def is_same_song(name: str, page_name: str) -> bool:
        """
        Checks if a lyrics page is for the requested song.
        A guessed address can redirect to a different song of the same artist.

        ### Arguments
        - name: The name of the requested song.
        - page_name: The name of the song on the lyrics page.

        ### Returns
        - True if the two names are the same song.
        """

        found = slugify(MusixMatch.shorten_name(page_name)) or slugify(page_name)
        if not found:
            return False

        for wanted_name in (name, MusixMatch.shorten_name(name)):
            wanted = slugify(wanted_name)
            if wanted and ratio(wanted, found) >= MIN_TITLE_RATIO:
                return True

        return False

    def extract_lyrics(self, url: str, **_) -> Optional[str]:
        """
        Extracts the lyrics from the given url.

        ### Arguments
        - url: The url to extract the lyrics from.
        - kwargs: Additional arguments.

        ### Returns
        - The lyrics of the song or None if no lyrics were found.
        """

        # get_results has already downloaded the page
        if url in self._lyrics_by_url:
            return self._lyrics_by_url.pop(url)

        lyrics_resp = requests.get(
            url,
            headers=self.headers,
            timeout=10,
            proxies=GlobalConfig.get_parameter("proxies"),
        )

        if not lyrics_resp.ok:
            raise RuntimeError(f"Received HTTP {lyrics_resp.status_code} from {url}")

        page = self.parse_page(lyrics_resp.text)
        if page is None:
            return None

        return page["lyrics"]

    def get_results(self, name: str, artists: List[str], **_) -> Dict[str, str]:
        """
        Returns the results for the given song.

        ### Arguments
        - name: The name of the song.
        - artists: The artists of the song.
        - kwargs: Additional arguments.

        ### Returns
        - A dictionary with the results. (The key is the title and the value is the url.)
        """

        paths = self.get_candidate_paths(name, artists)
        tried_duplicate = False

        while paths:
            path = paths.pop(0)
            page_url = f"{LYRICS_URL}/{path}"
            page_resp = requests.get(
                page_url,
                headers=self.headers,
                timeout=10,
                proxies=GlobalConfig.get_parameter("proxies"),
            )

            # There is no song at this address, try the next one
            if page_resp.status_code == 404:
                continue

            if not page_resp.ok:
                raise RuntimeError(
                    f"Received HTTP {page_resp.status_code} from {page_url}"
                )

            page = self.parse_page(page_resp.text)
            if page is None or not self.is_same_song(name, page["name"]):
                continue

            if page["lyrics"] is None:
                # The site can hold the same song twice, with the lyrics only on
                # the second page. That page has the same address ending in "-1".
                paths = [] if tried_duplicate else [f"{path}-1"]
                tried_duplicate = True
                continue

            # Keep the lyrics, so that extract_lyrics doesn't download the page again
            self._lyrics_by_url[page_resp.url] = page["lyrics"]

            # The base class scores this key against "{name} - {artists}".
            # The page has been checked above, so use the requested names.
            return {f"{name} - {', '.join(artists)}": page_resp.url}

        return {}
