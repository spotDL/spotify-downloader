import pytest

from spotdl.types.album import Album
from spotdl.utils.spotify import SpotifyClient


def test_album_get_metadata_without_label(monkeypatch):
    """
    Regression test for #2767: album sync must not crash with
    KeyError: 'label' when the Spotify API album response omits
    the label field.
    """

    class FakeSpotifyClient:
        """Minimal stub of the Spotify client for Album.get_metadata."""

        def album(self, _url):
            return {
                "id": "test-album-id",
                "name": "Test Album",
                "artists": [{"name": "Test Artist"}],
                "album_type": "album",
                "release_date": "2024-01-01",
                "total_tracks": 1,
                "tracks": {"items": [{"disc_number": 1}]},
                "images": [],
                "copyrights": [],
            }

        def album_tracks(self, _url):
            return {
                "items": [
                    {
                        "name": "Test Track",
                        "artists": [{"name": "Test Artist"}],
                        "disc_number": 1,
                        "duration_ms": 180000,
                        "track_number": 1,
                        "id": "test-track-id",
                        "explicit": False,
                        "external_urls": {
                            "spotify": "https://open.spotify.com/track/test-track-id"
                        },
                    }
                ],
                "next": None,
            }

    monkeypatch.setattr(SpotifyClient, "_instance", FakeSpotifyClient())

    _, songs = Album.get_metadata("https://open.spotify.com/album/test-album-id")

    assert len(songs) == 1
    assert songs[0].publisher == ""


def test_album_init():
    """
    Test if Playlist class is initialized correctly.
    """

    Album(name="test", url="test", songs=[], artist={"name": "test"}, urls=[])


def test_album_wrong_init():
    """
    Test if Playlist class raises exception when initialized with wrong parameters.
    """

    with pytest.raises(TypeError):
        Album(
            name="test",
            url="test",
        )  # type: ignore


@pytest.mark.vcr()
def test_album_from_url():
    """
    Test if Album class can be initialized from url.
    """

    album = Album.from_url("https://open.spotify.com/album/4MQnUDGXmHOvnsWCpzeqWT")

    assert album.name == "NCS: The Best of 2017"
    assert album.url == "https://open.spotify.com/album/4MQnUDGXmHOvnsWCpzeqWT"
    assert album.artist["name"] == "Various Artists"
    assert len(album.songs) == 16


# @pytest.mark.vcr()
# def test_album_from_string():
#     """
#     Test if Album class can be initialized from string.
#     """

#     album = Album.from_search_term("album: demon days gorillaz")

#     assert album.name == "Demon Days"
#     assert album.url == "http://open.spotify.com/album/0bUTHlWbkSQysoM3VsWldT"
#     assert album.artist["name"] == "Gorillaz"
#     assert len(album.urls) == 15


@pytest.mark.vcr()
@pytest.mark.default_cassette("test_album_from_url")
def test_album_length():
    """
    Tests if Album.length works correctly.
    """

    album = Album.from_url("https://open.spotify.com/album/4MQnUDGXmHOvnsWCpzeqWT")

    assert album.length == 16
