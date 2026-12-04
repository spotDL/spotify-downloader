"""
Genius Lyrics module.
"""

import hashlib
import logging
import time
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from spotdl.providers.lyrics.base import LyricsProvider
from spotdl.utils.config import GlobalConfig

__all__ = ["Genius"]

logger = logging.getLogger(__name__)

# Search used by the genius.com website, needs no access token.
PUBLIC_SEARCH_URL = "https://genius.com/api/search/song"
# Official API, needs the user's own access token and is rate limited per token.
API_SEARCH_URL = "https://api.genius.com/search"
SONG_PAGE_PREFIX = "https://genius.com/"
# Statuses of a song page request that are worth another attempt.
RETRY_STATUS_CODES = {429, 500, 502, 503, 504}

# SHA-256 of the access token spotDL used to ship with. It is shared and
# permanently rate limited, but is still present in config files generated
# by older versions, so it's treated as if no token was set.
RETIRED_TOKEN_SHA256 = (
    "270806d6e095b13031ca218eac72fdd62b0ff9cd13dc59ec0f4566af1f66c525"
)


class Genius(LyricsProvider):
    """
    Genius lyrics provider class.
    """

    def __init__(self, access_token: Optional[str] = None):
        """
        Init the lyrics provider search and set headers.

        ### Arguments
        - access_token: Genius API access token of the user. Optional, it's
          only used to search the official API if the website search fails.
        """

        super().__init__()

        if access_token is not None and not isinstance(access_token, str):
            logger.warning("Genius: ignoring access token, it must be a string")
            access_token = None

        if (
            access_token
            and hashlib.sha256(access_token.encode("utf-8")).hexdigest()
            == RETIRED_TOKEN_SHA256
        ):
            access_token = None

        self.access_token = access_token

        # The access token is deliberately kept out of the session headers,
        # genius.com counts any request carrying it against the token's quota.
        self.session = requests.Session()
        self.session.headers.update(self.headers)

    def get_results(self, name: str, artists: List[str], **_) -> Dict[str, str]:
        """
        Returns the results for the given song.

        ### Arguments
        - name: The name of the song.
        - artists: The artists of the song.
        - kwargs: Additional arguments.

        ### Returns
        - A dictionary with the results. (The key is the title and the value is the url.)

        ### Notes
        - The website search is used first, it needs no access token.
          The official API is only used if the website search fails and
          the user has set their own access token.
        """

        artists_str = ", ".join(artists)
        title = f"{name} - {artists_str}"

        try:
            return self._search(PUBLIC_SEARCH_URL, title)
        except (requests.RequestException, RuntimeError) as exc:
            if not self.access_token:
                raise

            website_error = exc
            logger.debug(
                "Genius: website search failed (%s), trying the official API", exc
            )

        try:
            return self._search(
                API_SEARCH_URL,
                title,
                headers={"Authorization": f"Bearer {self.access_token}"},
            )
        except (requests.RequestException, RuntimeError) as exc:
            raise RuntimeError(
                f"Website search failed: {website_error}. "
                f"Official API search failed: {exc}"
            ) from exc

    def _search(
        self, url: str, title: str, headers: Optional[Dict[str, str]] = None
    ) -> Dict[str, str]:
        """
        Search for a song using the given Genius search endpoint.

        ### Arguments
        - url: The search endpoint.
        - title: The search query.
        - headers: Additional headers for this request.

        ### Returns
        - A dictionary with the results. (The key is the title and the value is the url.)

        ### Errors
        - RuntimeError: The endpoint didn't return search results.
        """

        search_resp = self.session.get(
            url,
            params={"q": title},
            headers=headers,
            timeout=10,
            proxies=GlobalConfig.get_parameter("proxies"),
        )

        if not search_resp.ok:
            raise RuntimeError(
                f"Received HTTP {search_resp.status_code} from {search_resp.url}"
            )

        try:
            search_response = search_resp.json()
        except ValueError as exc:
            raise RuntimeError(f"Received invalid JSON from {search_resp.url}") from exc

        if not isinstance(search_response, dict) or not isinstance(
            search_response.get("response"), dict
        ):
            meta = (
                search_response.get("meta")
                if isinstance(search_response, dict)
                else None
            )
            message = meta.get("message") if isinstance(meta, dict) else None
            raise RuntimeError(message or "Unknown API error")

        return self._parse_results(search_response["response"])

    @staticmethod
    def _parse_results(response: Dict[str, Any]) -> Dict[str, str]:
        """
        Get the song results out of a Genius search response.

        ### Arguments
        - response: The `response` object of the search. The official API
          returns `hits`, the website search returns `sections[].hits`.

        ### Returns
        - A dictionary with the results. (The key is the title and the value is the url.)

        ### Errors
        - RuntimeError: The response has neither `hits` nor `sections`.
        """

        hits = response.get("hits")
        if not isinstance(hits, list):
            sections = response.get("sections")
            if not isinstance(sections, list):
                # Not "nothing found", the response isn't what we expect
                raise RuntimeError("Unexpected Genius search response")

            hits = []
            for section in sections:
                # Skip malformed sections, the other ones may still have songs
                section_hits = (
                    section.get("hits") if isinstance(section, dict) else None
                )
                if isinstance(section_hits, list):
                    hits.extend(section_hits)

        results: Dict[str, str] = {}
        for hit in hits:
            # Skip artists, albums, etc.
            if not isinstance(hit, dict) or hit.get("type", "song") != "song":
                continue

            result = hit.get("result")
            if not isinstance(result, dict):
                continue

            title = result.get("full_title")
            url = result.get("url")
            if not isinstance(title, str) or not isinstance(url, str) or not title:
                continue

            # The url is fetched later on, only accept Genius song pages
            if url.startswith(SONG_PAGE_PREFIX):
                results[title] = url

        return results

    def extract_lyrics(self, url: str, **_) -> Optional[str]:
        """
        Extracts the lyrics from the given url.

        ### Arguments
        - url: The url to extract the lyrics from.
        - kwargs: Additional arguments.

        ### Returns
        - The lyrics of the song or None if no lyrics were found.
        """

        soup = None
        for attempt in range(4):
            if attempt > 0:
                time.sleep(0.5 * attempt)

            try:
                genius_page_response = self.session.get(
                    url,
                    timeout=10,
                    proxies=GlobalConfig.get_parameter("proxies"),
                )
            except requests.RequestException as exc:
                logger.debug("Genius: failed to fetch %s: %s", url, exc)
                continue

            status_code = genius_page_response.status_code
            if status_code in RETRY_STATUS_CODES:
                continue

            # A 403 can be a passing bot check, give it a single retry
            if status_code == 403 and attempt == 0:
                continue

            if not genius_page_response.ok:
                # Not found, blocked, etc. Retrying won't change the answer
                return None

            soup = BeautifulSoup(
                genius_page_response.text.replace("<br/>", "\n"), "html.parser"
            )

            break

        if soup is None:
            return None

        lyrics_div = soup.select_one("div.lyrics")
        lyrics_container = soup.select("div[class^=Lyrics__Container]")

        # As of Aug 2025, Genius has added a lyrics header div. Remove it if present.
        # <div data-exclude-from-selection="true"
        # class="LyricsHeader__Container-sc-5e4b7146-1 hFsUgC">
        lyrics_header = soup.select_one("div[class^=LyricsHeader__Container]")

        if lyrics_header:
            lyrics_header.decompose()

        # Get lyrics
        if lyrics_div:
            lyrics = lyrics_div.get_text()
        elif lyrics_container:
            lyrics = "\n".join(con.get_text() for con in lyrics_container)
        else:
            return None

        if not lyrics:
            return None

        return lyrics.strip()
