"""
MusixMatch lyrics provider.
"""

import json
import re
import threading
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from spotdl.providers.lyrics.base import LyricsProvider
from spotdl.utils.config import GlobalConfig
from spotdl.utils.formatter import ratio, slugify

__all__ = ["MusixMatch"]

LYRICS_URL = "https://www.musixmatch.com/lyrics"

# The most lyrics pages guessed for a single song
MAX_CANDIDATES = 6

# The lowest similarity (0-100) for a page to count as the requested song
MIN_TITLE_RATIO = 85
MIN_ARTIST_RATIO = 85

# The most lyrics kept for extract_lyrics at one time
MAX_STORED_LYRICS = 32

# The last " - suffix", "(suffix)" or "[suffix]" of a name.
# A name is never only a suffix, so a name that starts with a bracket keeps it.
SUFFIX_REGEX = re.compile(
    r"^(?P<head>.*\S)"
    r"(?:\s+-\s+(?P<dash>[^()\[\]]+)|\s*[(\[](?P<bracket>[^()\[\]]*)[)\]])\s*$"
)

# A suffix that names a version of the song or its featured artists.
# Other suffixes, like "(Reprise)" or "(Interlude)", name a different song.
VERSION_REGEX = re.compile(
    r"^(?:feat|ft|featuring|with|from)\b"
    r"|^live(?:\s+(?:at|in|from|on)\b|$)|\blive$"
    r"|\b(?:remaster(?:ed)?|version|edit|mix|mono|stereo|acoustic|demo|deluxe"
    r"|bonus\s+track|edition|anniversary|soundtrack)\b",
    re.IGNORECASE,
)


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

        # url -> lyrics of the pages that get_results has already downloaded.
        # The provider is shared by the download threads, hence the lock.
        self._lyrics_by_url: Dict[str, str] = {}
        self._lyrics_lock = threading.Lock()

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
        A suffix that makes it a different song is kept.

        ### Arguments
        - name: The name of the song.

        ### Returns
        - The name without its version suffixes.
          (e.g. "Song - Remastered 2011" and "Song (feat. Artist)" -> "Song",
          but "Song (Reprise)" -> "Song (Reprise)")
        """

        short_name = name
        while True:
            match = SUFFIX_REGEX.match(short_name)
            if match is None:
                return short_name

            suffix = match.group("dash") or match.group("bracket") or ""
            if not VERSION_REGEX.search(suffix.strip()):
                return short_name

            short_name = match.group("head")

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
            if not wanted:
                continue

            if wanted == found:
                return True

            # One name is the other with more words ("Song" and "Song Reprise").
            # A long shared start gives a high ratio, but it is another song.
            if wanted.startswith(f"{found}-") or found.startswith(f"{wanted}-"):
                continue

            if ratio(wanted, found) >= MIN_TITLE_RATIO:
                return True

        return False

    @staticmethod
    def is_same_artist(artists: List[str], page_artist: str) -> bool:
        """
        Checks if a lyrics page is by one of the requested artists.
        Two artists with the same name share the start of their address.

        ### Arguments
        - artists: The artists of the requested song.
        - page_artist: The artist on the lyrics page. (e.g. "A feat. B")

        ### Returns
        - True if the page names one of the artists, or names no artist at all.
        """

        found = slugify(page_artist)
        if not found:
            return True

        wanted_artists = [wanted for wanted in map(slugify, artists) if wanted]
        if not wanted_artists:
            return True

        for wanted in wanted_artists:
            # Compare whole words, "a" is not in "some-artist"
            if f"-{wanted}-" in f"-{found}-" or f"-{found}-" in f"-{wanted}-":
                return True

            if ratio(wanted, found) >= MIN_ARTIST_RATIO:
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
        with self._lyrics_lock:
            stored_lyrics = self._lyrics_by_url.pop(url, None)

        if stored_lyrics is not None:
            return stored_lyrics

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

        urls = [
            f"{LYRICS_URL}/{path}" for path in self.get_candidate_paths(name, artists)
        ]
        requested = set()
        duplicate_urls = set()

        while urls:
            page_url = urls.pop(0)
            if page_url in requested:
                continue

            requested.add(page_url)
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

            # Every page of the site has this data. A page without it is
            # a block or a challenge page, so the other addresses are blocked too.
            if "__NEXT_DATA__" not in page_resp.text:
                raise RuntimeError(f"Received an unexpected page from {page_url}")

            requested.add(page_resp.url)
            page = self.parse_page(page_resp.text)
            if (
                page is None
                or not self.is_same_song(name, page["name"])
                or not self.is_same_artist(artists, page["artist"])
            ):
                continue

            if page["lyrics"] is None:
                # The site can hold the same song twice, with the lyrics only on
                # the second page. That page has the address of the first one
                # (the address after any redirect) ending in "-1".
                if page_url not in duplicate_urls:
                    final_url = re.split(r"[?#]", page_resp.url)[0].rstrip("/")
                    duplicate_url = f"{final_url}-1"
                    duplicate_urls.add(duplicate_url)
                    urls.insert(0, duplicate_url)

                continue

            # Keep the lyrics, so that extract_lyrics doesn't download the page again
            with self._lyrics_lock:
                self._lyrics_by_url.pop(page_resp.url, None)
                self._lyrics_by_url[page_resp.url] = page["lyrics"]

                # Lyrics that extract_lyrics never asked for are dropped, oldest first
                while len(self._lyrics_by_url) > MAX_STORED_LYRICS:
                    del self._lyrics_by_url[next(iter(self._lyrics_by_url))]

            # The base class scores this key against "{name} - {artists}".
            # The page has been checked above, so use the requested names.
            return {f"{name} - {', '.join(artists)}": page_resp.url}

        return {}
