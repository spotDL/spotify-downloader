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


def test_get_simple_songs_skips_missing_video_details(monkeypatch):
    class FakeYTMClient:
        def get_song(self, video_id):
            return {"playabilityStatus": {"status": "ERROR"}}

    monkeypatch.setattr("spotdl.utils.search.get_ytm_client", lambda: FakeYTMClient())

    songs = get_simple_songs(["https://music.youtube.com/watch?v=dQw4w9WgXcQ"])

    assert songs == []


def test_get_simple_songs_ytm_olak5uy_playlist(monkeypatch):
    """OLAK5uy_ ids can point to auto-generated playlists, not just albums."""

    playlist_id = "OLAK5uy_fakeTopSongs"
    album_tracks = [
        {
            "title": "Unrelated Single",
            "artists": [{"name": "Unrelated Artist"}],
            "duration_seconds": 180,
            "videoId": "album_video",
        }
    ]
    playlist_tracks = [
        {
            "videoId": f"video_{index}",
            "isAvailable": True,
            "title": f"Playlist Song {index}",
            "artists": [{"name": "Playlist Artist"}],
            "album": {"name": "Playlist Album"},
            "duration_seconds": 200,
            "isExplicit": False,
        }
        for index in range(3)
    ]

    class FakeYTMClient:
        def get_album_browse_id(self, query):
            return "MPREb_unrelatedAlbum"

        def get_album(self, browse_id):
            return {
                "title": "Unrelated Single",
                "artists": [{"name": "Unrelated Artist"}],
                # The resolved album is not the requested playlist.
                "audioPlaylistId": "OLAK5uy_someOtherAlbum",
                "tracks": album_tracks,
            }

        def get_playlist(self, query, limit=None):
            return {
                "title": "Top songs",
                "description": None,
                "author": {"id": "UC_author", "name": "Playlist Artist"},
                "thumbnails": [{"url": "https://example.com/cover.jpg"}],
                "tracks": playlist_tracks,
            }

    monkeypatch.setattr("spotdl.utils.search.get_ytm_client", lambda: FakeYTMClient())

    songs = get_simple_songs([f"https://music.youtube.com/playlist?list={playlist_id}"])

    assert [song.name for song in songs] == [
        "Playlist Song 0",
        "Playlist Song 1",
        "Playlist Song 2",
    ]
    assert all(song.download_url for song in songs)


def test_get_simple_songs_ytm_olak5uy_album(monkeypatch):
    """A real album must still be parsed as an album."""

    playlist_id = "OLAK5uy_fakeAlbum"

    class FakeYTMClient:
        def get_album_browse_id(self, query):
            return "MPREb_fakeAlbum"

        def get_album(self, browse_id):
            return {
                "title": "Fake Album",
                "artists": [{"name": "Fake Artist"}],
                "audioPlaylistId": playlist_id,
                "tracks": [
                    {
                        "title": f"Album Song {index}",
                        "artists": [{"name": "Fake Artist"}],
                        "duration_seconds": 200,
                        "videoId": f"album_video_{index}",
                    }
                    for index in range(2)
                ],
            }

        def get_playlist(self, query, limit=None):
            raise AssertionError("albums must not be fetched as playlists")

    monkeypatch.setattr("spotdl.utils.search.get_ytm_client", lambda: FakeYTMClient())

    songs = get_simple_songs([f"https://music.youtube.com/playlist?list={playlist_id}"])

    assert [song.name for song in songs] == ["Album Song 0", "Album Song 1"]
    assert all(song.download_url for song in songs)
