import time

import pytest

from spotdl.types.saved import SavedError
from spotdl.types.song import Song, SongListError
from spotdl.utils.search import get_search_results, get_simple_songs, parse_query

SONG = ["https://open.spotify.com/track/2Ikdgh3J5vCRmnCL3Xcrtv"]
PLAYLIST = ["https://open.spotify.com/playlist/78Lg6HmUqlTnmipvNxc536"]
ALBUM = ["https://open.spotify.com/album/4MQnUDGXmHOvnsWCpzeqWT"]
YT = [
    "https://www.youtube.com/watch?v=BZKwsPIhVO8|https://open.spotify.com/track/4B2kkxg3wKSTZw5JPaUtzQ"
]
ARTIST = ["https://open.spotify.com/artist/1FPC2zwfMHhrP3frOfaai6"]
ALBUM_SEARCH = ["album: yeezus"]

QUERY = SONG + PLAYLIST + ALBUM + YT + ARTIST

SAVED = ["saved"]


@pytest.mark.vcr()
def test_parse_song():
    songs = parse_query(SONG)

    song = songs[0]
    assert len(songs) == 1
    assert song.download_url == None


@pytest.mark.vcr()
def test_parse_album():
    songs = parse_query(ALBUM)

    assert len(songs) > 1
    assert songs[0].url == "https://open.spotify.com/track/2Ikdgh3J5vCRmnCL3Xcrtv"


@pytest.mark.vcr()
def test_parse_yt_link():
    songs = parse_query(YT)

    assert len(songs) == 1
    assert songs[0].url == "https://open.spotify.com/track/4B2kkxg3wKSTZw5JPaUtzQ"
    assert songs[0].download_url == "https://www.youtube.com/watch?v=BZKwsPIhVO8"


@pytest.mark.vcr()
def test_parse_artist():
    songs = parse_query(ARTIST)

    assert len(songs) > 1


@pytest.mark.xfail(
    raises=SongListError,
    strict=True,
    reason="SpotipyFree's search() ignores type= and only returns tracks",
)
@pytest.mark.vcr()
def test_parse_album_search():
    songs = parse_query(ALBUM_SEARCH)

    assert len(songs) > 0


@pytest.mark.vcr()
def test_parse_saved():
    with pytest.raises(SavedError):
        parse_query(SAVED)


@pytest.mark.vcr()
def test_parse_query():
    songs = parse_query(QUERY)

    assert len(songs) > 1


@pytest.mark.vcr()
def test_get_search_results():
    results = get_search_results("test")
    assert len(results) > 1


def test_create_empty_song():
    song = Song.from_missing_data(name="test")
    assert song.name == "test"
    assert song.url == None
    assert song.download_url == None
    assert song.duration == None
    assert song.artists == None


@pytest.mark.vcr()
def test_get_simple_songs():
    songs = get_simple_songs(QUERY)
    assert len(songs) > 1


def test_parse_query_preserves_input_order(monkeypatch):
    """Songs must be returned in playlist order, not in thread completion order.

    Regression test for the non-deterministic order of the sync file and the
    generated m3u playlist (re-initialization used to be appended as the
    thread pool finished).
    """

    songs = [
        Song.from_missing_data(
            name=f"song-{index}", url=f"https://open.spotify.com/track/{index}"
        )
        for index in range(8)
    ]

    monkeypatch.setattr(
        "spotdl.utils.search.get_simple_songs", lambda *args, **kwargs: songs
    )

    def fake_reinit_song(song):
        # Finish in reverse order, so completion order != input order
        time.sleep((len(songs) - int(song.name.split("-")[1])) * 0.01)
        return song

    monkeypatch.setattr("spotdl.utils.search.reinit_song", fake_reinit_song)

    result = parse_query(["https://open.spotify.com/playlist/1"], threads=len(songs))

    assert [song.url for song in result] == [song.url for song in songs]


def test_parse_query_skips_failed_songs_and_keeps_order(monkeypatch):
    """A failed song is dropped without shifting the remaining songs.

    A song whose re-initialization raises is skipped, while a song that the
    API resolves to `None` keeps its slot in the result.
    """

    songs = [
        Song.from_missing_data(
            name=f"song-{index}", url=f"https://open.spotify.com/track/{index}"
        )
        for index in range(8)
    ]

    monkeypatch.setattr(
        "spotdl.utils.search.get_simple_songs", lambda *args, **kwargs: songs
    )

    def fake_reinit_song(song):
        index = int(song.name.split("-")[1])
        if index == 3:
            raise RuntimeError("spotify request failed")
        if index == 5:
            return None
        return song

    monkeypatch.setattr("spotdl.utils.search.reinit_song", fake_reinit_song)

    result = parse_query(["https://open.spotify.com/playlist/1"], threads=4)

    expected = [
        song.url if index not in (3, 5) else None
        for index, song in enumerate(songs)
        if index != 3
    ]
    assert [song.url if song is not None else None for song in result] == expected


def test_get_simple_songs_skips_missing_video_details(monkeypatch):
    class FakeYTMClient:
        def get_song(self, video_id):
            return {"playabilityStatus": {"status": "ERROR"}}

    monkeypatch.setattr("spotdl.utils.search.get_ytm_client", lambda: FakeYTMClient())

    songs = get_simple_songs(["https://music.youtube.com/watch?v=dQw4w9WgXcQ"])

    assert songs == []
