"""
Genius Lyrics module.
"""

import logging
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

            logger.debug(
                "Genius: website search failed (%s), trying the official API", exc
            )

        return self._search(
            API_SEARCH_URL,
            title,
            headers={"Authorization": f"Bearer {self.access_token}"},
        )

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
        """

        hits = response.get("hits")
        if not isinstance(hits, list):
            hits = []
            for section in response.get("sections") or []:
                if isinstance(section, dict):
                    hits.extend(section.get("hits") or [])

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
            if isinstance(title, str) and isinstance(url, str) and title and url:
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
        counter = 0
        while counter < 4:
            genius_page_response = self.session.get(
                url,
                timeout=10,
                proxies=GlobalConfig.get_parameter("proxies"),
            )

            if not genius_page_response.ok:
                counter += 1
                continue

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

        # Clean lyrics
        lyrics = lyrics.strip()

        # Remove desc at the beginning if it exists
        for to_remove in ["desc", "Desc"]:
            lyrics.replace(to_remove, "", 1)

        return lyrics
