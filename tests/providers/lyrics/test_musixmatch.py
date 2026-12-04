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
    pages[f"{BASE}/Nirvana/Song"] = (200, make_page("Song", "Nirvana", None))
    pages[f"{BASE}/Nirvana/Song-1"] = (200, make_page("Song", "Nirvana"))

    assert MusixMatch().get_lyrics("Song", ["Nirvana"]) is not None
    assert requested == [f"{BASE}/Nirvana/Song", f"{BASE}/Nirvana/Song-1"]


def test_duplicate_page_is_tried_only_once(site):
    pages, requested = site
    pages[f"{BASE}/Nirvana/Song"] = (200, make_page("Song", "Nirvana", None))
    pages[f"{BASE}/Nirvana/Song-1"] = (200, make_page("Song", "Nirvana", None))
    pages[f"{BASE}/Nirvana/Song-1-1"] = (200, make_page("Song", "Nirvana"))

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
        # A suffix that is not a version makes it a different song
        ("Song (Reprise)", "Song", False),
        ("Song", "Song (Interlude)", False),
        ("Song - Pt. 2", "Song", False),
        (
            "Sgt. Pepper's Lonely Hearts Club Band (Reprise)",
            "Sgt. Pepper's Lonely Hearts Club Band",
            False,
        ),
        ("Song (Reprise) - Remastered 2009", "Song (Reprise)", True),
    ],
)
def test_is_same_song(name, page_name, expected):
    assert MusixMatch.is_same_song(name, page_name) is expected


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Song - Remastered 2011", "Song"),
        ("Song (feat. Artist)", "Song"),
        ("Song (feat. Artist) - Live at Wembley", "Song"),
        ("Song [Taylor's Version]", "Song"),
        ("Song (Reprise)", "Song (Reprise)"),
        ("Song (Reprise) - Mono", "Song (Reprise)"),
        ("Song - Pt. 2", "Song - Pt. 2"),
        ("Song (Live Your Life)", "Song (Live Your Life)"),
        # A name that starts with a bracket is not emptied
        ("(I Can't Get No) Satisfaction", "(I Can't Get No) Satisfaction"),
        (
            "(I Can't Get No) Satisfaction - Mono Version",
            "(I Can't Get No) Satisfaction",
        ),
        ("(Remastered)", "(Remastered)"),
    ],
)
def test_shorten_name(name, expected):
    assert MusixMatch.shorten_name(name) == expected


@pytest.mark.parametrize(
    "artists, page_artist, expected",
    [
        (["Queen"], "Queen", True),
        (["The Weeknd", "Daft Punk"], "The Weeknd feat. Daft Punk", True),
        (["Daft Punk", "The Weeknd"], "The Weeknd", True),
        (["The Beatles"], "Beatles", True),
        (["Beyoncé"], "Beyonce", True),
        (["Queen"], "", True),
        (["A"], "Some Artist", False),
        (["Nirvana"], "Nirvana UK", True),
        (["Nirvana"], "Some Artist", False),
    ],
)
def test_is_same_artist(artists, page_artist, expected):
    assert MusixMatch.is_same_artist(artists, page_artist) is expected


def test_reprise_does_not_get_the_lyrics_of_the_original(site):
    pages, requested = site
    pages[f"{BASE}/The-Band/Song"] = (200, make_page("Song", "The Band"))

    assert MusixMatch().get_lyrics("Song (Reprise)", ["The Band"]) is None
    assert requested == [f"{BASE}/The-Band/Song-Reprise"]


def test_song_of_another_artist_is_rejected(site):
    pages, _ = site
    pages[f"{BASE}/Nirvana/Home"] = (200, make_page("Home", "Some Artist"))

    assert MusixMatch().get_lyrics("Home", ["Nirvana"]) is None


def test_other_urls_are_tried_after_a_page_without_lyrics(site):
    pages, requested = site
    pages[f"{BASE}/A-feat-B/Song"] = (200, make_page("Song", "A feat. B", None))
    pages[f"{BASE}/A/Song"] = (200, make_page("Song", "A"))

    assert MusixMatch().get_lyrics("Song", ["A", "B"]) is not None
    assert requested == [
        f"{BASE}/A-feat-B/Song",
        f"{BASE}/A-feat-B/Song-1",
        f"{BASE}/A/Song",
    ]


def test_duplicate_page_follows_the_redirect(site):
    pages, requested = site
    pages[f"{BASE}/Olivia-Rodrigo/Déjà-Vu"] = (
        200,
        make_page("deja vu", "Olivia Rodrigo", None),
        f"{BASE}/Olivia-Rodrigo/deja-vu?utm=1",
    )
    pages[f"{BASE}/Olivia-Rodrigo/deja-vu-1"] = (
        200,
        make_page("deja vu", "Olivia Rodrigo"),
    )

    assert MusixMatch().get_lyrics("Déjà Vu", ["Olivia Rodrigo"]) is not None
    assert requested == [
        f"{BASE}/Olivia-Rodrigo/Déjà-Vu",
        f"{BASE}/Olivia-Rodrigo/deja-vu-1",
    ]


def test_block_page_stops_the_search(site):
    pages, requested = site
    pages[f"{BASE}/Nobody-feat-No-One/Song"] = (200, "<html>Are you human?</html>")

    provider = MusixMatch()

    with pytest.raises(RuntimeError, match="unexpected page"):
        provider.get_results("Song", ["Nobody", "No One"])

    assert len(requested) == 1


def test_page_that_is_not_a_song_is_skipped(site):
    pages, requested = site
    pages[f"{BASE}/A-feat-B/Song"] = (
        200,
        '<script id="__NEXT_DATA__">{"props": {"pageProps": {}}}</script>',
    )
    pages[f"{BASE}/A/Song"] = (200, make_page("Song", "A"))

    assert MusixMatch().get_lyrics("Song", ["A", "B"]) is not None
    assert requested == [f"{BASE}/A-feat-B/Song", f"{BASE}/A/Song"]


def test_stored_lyrics_are_used_once_and_limited(site, monkeypatch):
    pages, requested = site
    monkeypatch.setattr(musixmatch_module, "MAX_STORED_LYRICS", 2)

    provider = MusixMatch()
    for number in ("One", "Two", "Three"):
        pages[f"{BASE}/Some-Artist/{number}"] = (200, make_page(number))
        assert provider.get_results(number, ["Some Artist"])

    # The oldest lyrics were dropped, extract_lyrics downloads that page again
    assert list(provider._lyrics_by_url) == [
        f"{BASE}/Some-Artist/Two",
        f"{BASE}/Some-Artist/Three",
    ]

    assert provider.extract_lyrics(f"{BASE}/Some-Artist/Three") is not None
    assert len(requested) == 3
    assert f"{BASE}/Some-Artist/Three" not in provider._lyrics_by_url

    assert provider.extract_lyrics(f"{BASE}/Some-Artist/Three") is not None
    assert len(requested) == 4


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
