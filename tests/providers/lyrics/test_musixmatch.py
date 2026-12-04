import json

import pytest

from spotdl.providers.lyrics import musixmatch as musixmatch_module
from spotdl.providers.lyrics.musixmatch import MusixMatch
from spotdl.utils.config import DEFAULT_CONFIG

BASE = "https://www.musixmatch.com/lyrics"
LYRICS = "First line of the song\nIt′s the second line\n\nLast line of the song"


def make_page(name, artist="Some Artist", lyrics=LYRICS):
    """
    Build the html of a lyrics page the way musixmatch.com serves it.
    """

    track_info = {"track": {"name": name, "artistName": artist}}
    if lyrics is not None:
        track_info["lyrics"] = {"body": lyrics}

    data = {"props": {"pageProps": {"data": {"trackInfo": {"data": track_info}}}}}

    return (
        "<html><body><p>Lyrics</p>"
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}'
        "</script></body></html>"
    )


class FakeResponse:
    def __init__(self, url, status_code=200, text=""):
        self.url = url
        self.status_code = status_code
        self.text = text

    @property
    def ok(self):
        return self.status_code < 400


@pytest.fixture()
def site(monkeypatch):
    """
    Replace requests.get with a fake musixmatch.com.
    `pages` maps a url to (status, html) or to (status, html, final url).
    """

    pages = {}
    requested = []

    def fake_get(url, **_):
        requested.append(url)
        status, text, *final_url = pages.get(url, (404, "<html>Not found</html>"))

        return FakeResponse(final_url[0] if final_url else url, status, text)

    monkeypatch.setattr(musixmatch_module.requests, "get", fake_get)

    return pages, requested


def test_lyrics_from_guessed_url(site):
    pages, requested = site
    pages[f"{BASE}/Rick-Astley/Never-Gonna-Give-You-Up"] = (
        200,
        make_page("Never Gonna Give You Up", "Rick Astley"),
    )

    result = MusixMatch().get_lyrics("Never Gonna Give You Up", ["Rick Astley"])

    # The prime character is replaced with an apostrophe
    assert result == LYRICS.replace("′", "'")

    # The page is downloaded once, and the blocked search page is never used
    assert requested == [f"{BASE}/Rick-Astley/Never-Gonna-Give-You-Up"]


def test_collaboration_tries_feat_first(site):
    pages, requested = site
    pages[f"{BASE}/The-Weeknd-feat-Daft-Punk/Starboy"] = (
        200,
        make_page("Starboy", "The Weeknd feat. Daft Punk"),
    )

    assert MusixMatch().get_lyrics("Starboy", ["The Weeknd", "Daft Punk"]) is not None
    assert requested == [f"{BASE}/The-Weeknd-feat-Daft-Punk/Starboy"]


def test_collaboration_falls_back_to_other_urls(site):
    pages, requested = site
    pages[f"{BASE}/The-Kid-LAROI-Justin-Bieber/STAY"] = (
        200,
        make_page("STAY", "The Kid LAROI feat. Justin Bieber"),
    )

    result = MusixMatch().get_lyrics("STAY", ["The Kid LAROI", "Justin Bieber"])

    assert result is not None
    assert requested == [
        f"{BASE}/The-Kid-LAROI-feat-Justin-Bieber/STAY",
        f"{BASE}/The-Kid-LAROI/STAY",
        f"{BASE}/The-Kid-LAROI-Justin-Bieber/STAY",
    ]


def test_version_suffix_is_dropped(site):
    pages, requested = site
    pages[f"{BASE}/Queen/Don-t-Stop-Me-Now"] = (
        200,
        make_page("Don't Stop Me Now - Remastered", "Queen"),
    )

    result = MusixMatch().get_lyrics("Don't Stop Me Now - Remastered 2011", ["Queen"])

    assert result is not None
    assert requested == [f"{BASE}/Queen/Don-t-Stop-Me-Now"]


def test_redirect_to_another_song_is_rejected(site):
    pages, _ = site
    pages[f"{BASE}/Queen/Bohemian-Rhapsody"] = (
        200,
        make_page("Don't Stop Me Now - Remastered", "Queen"),
        f"{BASE}/Queen/Don-t-Stop-Me-Now",
    )

    assert MusixMatch().get_lyrics("Bohemian Rhapsody", ["Queen"]) is None


def test_redirect_to_same_song_is_followed(site):
    pages, _ = site
    final_url = f"{BASE}/Olivia-Rodrigo/deja-vu"
    pages[f"{BASE}/Olivia-Rodrigo/Déjà-Vu"] = (
        200,
        make_page("deja vu", "Olivia Rodrigo"),
        final_url,
    )

    provider = MusixMatch()

    assert provider.get_results("Déjà Vu", ["Olivia Rodrigo"]) == {
        "Déjà Vu - Olivia Rodrigo": final_url
    }
    assert provider.get_lyrics("Déjà Vu", ["Olivia Rodrigo"]) is not None


def test_song_not_found(site):
    _, requested = site

    assert MusixMatch().get_lyrics("No Such Song", ["Nobody", "No One"]) is None
    assert len(requested) == 3


def test_blocked_request_stops_the_search(site):
    pages, requested = site
    pages[f"{BASE}/Nobody-feat-No-One/Song"] = (403, "<html>403 Forbidden</html>")

    provider = MusixMatch()

    with pytest.raises(RuntimeError, match="HTTP 403"):
        provider.get_results("Song", ["Nobody", "No One"])

    assert len(requested) == 1
    assert provider.get_lyrics("Song", ["Nobody", "No One"]) is None


@pytest.mark.parametrize(
    "html",
    [
        make_page("Song", lyrics=None),
        make_page("Song", lyrics="  \n "),
    ],
)
def test_page_without_lyrics(site, html):
    pages, _ = site
    pages[f"{BASE}/Some-Artist/Song"] = (200, html)

    assert MusixMatch().get_lyrics("Song", ["Some Artist"]) is None


def test_duplicate_page_is_tried_when_the_first_has_no_lyrics(site):
    pages, requested = site
    pages[f"{BASE}/Nirvana/Song"] = (200, make_page("Song", lyrics=None))
    pages[f"{BASE}/Nirvana/Song-1"] = (200, make_page("Song"))

    assert MusixMatch().get_lyrics("Song", ["Nirvana"]) is not None
    assert requested == [f"{BASE}/Nirvana/Song", f"{BASE}/Nirvana/Song-1"]


def test_duplicate_page_is_tried_only_once(site):
    pages, requested = site
    pages[f"{BASE}/Nirvana/Song"] = (200, make_page("Song", lyrics=None))
    pages[f"{BASE}/Nirvana/Song-1"] = (200, make_page("Song", lyrics=None))
    pages[f"{BASE}/Nirvana/Song-1-1"] = (200, make_page("Song"))

    assert MusixMatch().get_lyrics("Song", ["Nirvana"]) is None
    assert requested == [f"{BASE}/Nirvana/Song", f"{BASE}/Nirvana/Song-1"]


@pytest.mark.parametrize(
    "html",
    [
        "<html><body>No data</body></html>",
        '<script id="__NEXT_DATA__">not json</script>',
        '<script id="__NEXT_DATA__">{"props": {"pageProps": {"data": null}}}</script>',
        '<script id="__NEXT_DATA__">[]</script>',
    ],
)
def test_unexpected_page_is_skipped(site, html):
    pages, _ = site
    pages[f"{BASE}/Some-Artist/Song"] = (200, html)

    assert MusixMatch.parse_page(html) is None
    assert MusixMatch().get_lyrics("Song", ["Some Artist"]) is None


def test_extract_lyrics_downloads_an_unknown_url(site):
    pages, requested = site
    url = f"{BASE}/Some-Artist/Song"
    pages[url] = (200, make_page("Song"))

    assert MusixMatch().extract_lyrics(url) == LYRICS.replace("′", "'")
    assert requested == [url]


def test_extract_lyrics_raises_on_http_error(site):
    with pytest.raises(RuntimeError, match="HTTP 404"):
        MusixMatch().extract_lyrics(f"{BASE}/Some-Artist/Song")


def test_no_artists(site):
    _, requested = site

    assert MusixMatch().get_lyrics("Song", []) is None
    assert not requested


@pytest.mark.parametrize(
    "name, page_name, expected",
    [
        ("Starboy", "Starboy", True),
        ("bad guy", "bad guy (with Justin Bieber)", True),
        ("Song - Radio Edit", "Song", True),
        ("Stay", "Stay With Me", False),
        ("Hello", "Hallo", False),
        ("Bohemian Rhapsody", "Don't Stop Me Now - Remastered", False),
    ],
)
def test_is_same_song(name, page_name, expected):
    assert MusixMatch.is_same_song(name, page_name) is expected


def test_candidate_paths_are_limited():
    paths = MusixMatch.get_candidate_paths("Song (feat. B)", ["A", "B", "C"])

    assert paths == [
        "A-feat-B/Song",
        "A/Song",
        "A-B/Song",
        "A-feat-B/Song-feat-B",
        "A/Song-feat-B",
        "A-B/Song-feat-B",
    ]


def test_musixmatch_is_not_a_default_provider():
    assert "musixmatch" not in DEFAULT_CONFIG["lyrics_providers"]
