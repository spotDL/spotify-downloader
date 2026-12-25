import pytest

from spotdl.providers.lyrics import lrclib
from spotdl.providers.lyrics.lrclib import INSTRUMENTAL_MARKER, Lrclib


def record(lyrics, duration, title="Song", **kwargs):
    return {
        "trackName": title,
        "artistName": "Artist",
        "duration": duration,
        "instrumental": False,
        "plainLyrics": lyrics,
        "syncedLyrics": None,
        **kwargs,
    }


@pytest.fixture()
def search(mocker):
    """Runs get_results against the given records"""

    def _search(*records, duration=None):
        response = mocker.Mock(status_code=200)
        response.json.return_value = list(records)
        mocker.patch.object(lrclib.requests, "get", return_value=response)

        return Lrclib().get_results("Song", ["Artist"], duration=duration)

    return _search


@pytest.fixture()
def clock(mocker):
    """Replaces the time module and the jitter, returns the list of waits"""

    waits = []
    mocker.patch.object(lrclib.random, "uniform", return_value=1)
    mocker.patch.object(lrclib.time, "monotonic", side_effect=lambda: 100 + sum(waits))
    mocker.patch.object(lrclib.time, "sleep", side_effect=waits.append)

    return waits


@pytest.mark.vcr()
def test_get_lrclib_lyrics():
    result = Lrclib().get_lyrics("Zertarako amestu", ["Berri Txarrak"], duration=93)

    assert result is not None
    # A distinctive line from the actual Basque lyrics.
    assert "zertarako amestu" in result.lower()


@pytest.mark.parametrize(
    "duration, expected", [(200, "b"), (305, "c"), (None, "a"), (0, "a")]
)
def test_closest_duration_is_used(search, duration, expected):
    results = search(
        record("a", 250.4), record("b", 201.7), record("c", 300), duration=duration
    )

    assert list(results.values()) == [expected]


def test_titles_differing_in_case_are_the_same_song(search):
    results = search(record("a", 200, "Song"), record("b", 300, "SONG"), duration=200)

    assert list(results.values()) == ["a"]


def test_other_titles_are_kept(search):
    results = search(record("a", 200, "Song (Live)"), record("b", 300), duration=200)

    assert sorted(results.values()) == ["a", "b"]


def test_records_without_lyrics_are_skipped(search):
    results = search(record(None, 200), record("\n", 200), record("c", None))

    assert list(results.values()) == ["c"]


def test_synced_lyrics_are_used_without_plain_lyrics(search):
    results = search(record(None, 200, syncedLyrics="[00:01.00] a"))

    assert list(results.values()) == ["[00:01.00] a"]


def test_instrumental(search):
    results = search(record(None, 200, instrumental=True))

    assert list(results.values()) == [INSTRUMENTAL_MARKER]


def test_waits_when_rate_limited(mocker, clock):
    limited = mocker.Mock(status_code=429, headers={"Retry-After": "7"})
    found = mocker.Mock(status_code=200)
    found.json.return_value = [record("a", 200)]
    get = mocker.patch.object(lrclib.requests, "get", side_effect=[limited, found])

    assert Lrclib().get_lyrics("Song", ["Artist"]) == "a"
    assert clock == [7]
    assert get.call_args.kwargs["headers"]["User-Agent"].startswith("spotDL v")


def test_long_rate_limit_is_not_waited_for(mocker, clock):
    limited = mocker.Mock(status_code=429, headers={"Retry-After": "600"})
    get = mocker.patch.object(lrclib.requests, "get", return_value=limited)
    provider = Lrclib()

    assert provider.get_lyrics("Song", ["Artist"]) is None
    assert provider.get_lyrics("Other song", ["Artist"]) is None
    assert clock == []
    assert get.call_count == 1
