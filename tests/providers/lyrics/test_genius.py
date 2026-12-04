import hashlib

import pytest
import requests
from rapidfuzz import fuzz

from spotdl.providers.lyrics import genius as genius_module
from spotdl.providers.lyrics.genius import Genius

lyrics = "[Verse 1]\nMore than lovers\nDestined to find one another\nLike lightning and thunder\nCan't have one without the other (woah)\n\n[Chorus]\nIt was written in the stars\nOh, we can't be torn apart\nWe are linked together\nForged in fire forever\nWe are linked together, together\n\n[Drop]\n\n[Verse 2]\nPast the rings of Saturn\nAcross the Milky Way\nWhere it's raining diamonds\nWe'll return someday\nSpeaking life of words\nIn perfect harmony\nI'll run away with you to another galaxy\n[Chorus]\nIt was written in the stars\nOh, we can't be torn apart\nWe are linked together\nForged in fire forever\nWe are linked together, together\n\n[Drop]\n\n[Outro]\nWe are linked, together\nWe are linked, together\nWe are linked, together\nWe are linked, together\n(Oh, woah)"


@pytest.mark.vcr()
def test_get_genius_lyrics():
    genius = Genius()

    result = genius.get_lyrics("Linked", ["Jim Yosef"])

    assert result is not None

    assert fuzz.ratio(result, lyrics) > 80


SONG_URL = "https://genius.com/Jim-yosef-and-anna-yvette-linked-lyrics"
SONG_HIT = {
    "type": "song",
    "result": {
        "id": 3374613,
        "full_title": "Linked by Jim Yosef & Anna Yvette",
        "url": SONG_URL,
    },
}
ARTIST_HIT = {
    "type": "artist",
    "result": {"name": "Jim Yosef", "url": "https://genius.com/artists/Jim-yosef"},
}
# Shape returned by https://genius.com/api/search/song
WEBSITE_SEARCH = {
    "meta": {"status": 200},
    "response": {"sections": [{"type": "song", "hits": [SONG_HIT, ARTIST_HIT]}]},
}
# Shape returned by https://api.genius.com/search
API_SEARCH = {"meta": {"status": 200}, "response": {"hits": [SONG_HIT]}}
RATE_LIMITED = {
    "meta": {
        "status": 429,
        "message": "You have reached the docs API limit of 100 requests per an hour.",
    }
}
EXPECTED_RESULTS = {"Linked by Jim Yosef & Anna Yvette": SONG_URL}


def _response(mocker, status_code=200, payload=None, text=""):
    response = mocker.Mock()
    response.ok = status_code < 400
    response.status_code = status_code
    response.url = "https://genius.test/"
    response.text = text
    if payload is None:
        response.json.side_effect = ValueError("not json")
    else:
        response.json.return_value = payload
    return response


def _sent_headers(session):
    """
    Headers of every request, the way requests merges them (session + call).
    """

    sent = []
    for call in session.get.call_args_list:
        headers = dict(session.headers)
        headers.update(call.kwargs.get("headers") or {})
        sent.append({key.lower() for key in headers})
    return sent


def test_get_results_uses_website_search_without_token(mocker):
    genius = Genius("test-token")
    mocker.patch.object(
        genius.session, "get", return_value=_response(mocker, payload=WEBSITE_SEARCH)
    )

    assert genius.get_results("Linked", ["Jim Yosef"]) == EXPECTED_RESULTS

    genius.session.get.assert_called_once()
    assert genius.session.get.call_args.args[0] == "https://genius.com/api/search/song"
    assert "authorization" not in _sent_headers(genius.session)[0]


@pytest.mark.parametrize(
    "failure",
    [
        {"status_code": 403, "text": "<html>Just a moment...</html>"},
        {"status_code": 429, "payload": RATE_LIMITED},
        {"status_code": 200, "text": "<html></html>"},
        {"status_code": 200, "payload": {"meta": {"status": 200}}},
    ],
)
def test_get_results_falls_back_to_api_with_token(mocker, failure):
    genius = Genius("test-token")
    mocker.patch.object(
        genius.session,
        "get",
        side_effect=[
            _response(mocker, **failure),
            _response(mocker, payload=API_SEARCH),
        ],
    )

    assert genius.get_results("Linked", ["Jim Yosef"]) == EXPECTED_RESULTS

    assert [call.args[0] for call in genius.session.get.call_args_list] == [
        "https://genius.com/api/search/song",
        "https://api.genius.com/search",
    ]
    website_headers, api_headers = _sent_headers(genius.session)
    assert "authorization" not in website_headers
    assert "authorization" in api_headers


def test_get_results_falls_back_to_api_on_connection_error(mocker):
    genius = Genius("test-token")
    mocker.patch.object(
        genius.session,
        "get",
        side_effect=[
            requests.ConnectionError("boom"),
            _response(mocker, payload=API_SEARCH),
        ],
    )

    assert genius.get_results("Linked", ["Jim Yosef"]) == EXPECTED_RESULTS


def test_get_results_does_not_fall_back_when_nothing_was_found(mocker):
    genius = Genius("test-token")
    mocker.patch.object(
        genius.session,
        "get",
        return_value=_response(
            mocker, payload={"meta": {"status": 200}, "response": {"sections": []}}
        ),
    )

    assert genius.get_results("Linked", ["Jim Yosef"]) == {}
    genius.session.get.assert_called_once()


def test_get_results_raises_api_error_when_both_searches_fail(mocker):
    genius = Genius("test-token")
    mocker.patch.object(
        genius.session,
        "get",
        side_effect=[
            _response(mocker, status_code=403),
            _response(mocker, status_code=200, payload=RATE_LIMITED),
        ],
    )

    with pytest.raises(RuntimeError) as error:
        genius.get_results("Linked", ["Jim Yosef"])

    # Both failures are reported, not just the fallback's
    assert "HTTP 403" in str(error.value)
    assert "docs API limit" in str(error.value)


def test_get_results_skips_malformed_hits(mocker):
    genius = Genius("test-token")
    payload = {
        "response": {
            "hits": [
                SONG_HIT,
                ARTIST_HIT,
                "junk",
                {"type": "song"},
                {"type": "song", "result": {"full_title": "No url"}},
                {"type": "song", "result": {"url": "https://genius.com/x"}},
                {"type": "song", "result": {"full_title": "Relative", "url": "/x"}},
                {
                    "type": "song",
                    "result": {"full_title": "Other host", "url": "https://x.test/"},
                },
            ]
        }
    }
    mocker.patch.object(
        genius.session, "get", return_value=_response(mocker, payload=payload)
    )

    assert genius.get_results("Linked", ["Jim Yosef"]) == EXPECTED_RESULTS


def test_extract_lyrics_scrapes_song_page_without_token(mocker):
    genius = Genius("test-token")
    mocker.patch.object(
        genius.session,
        "get",
        return_value=_response(
            mocker, text="<html><div class='lyrics'>We are linked together</div></html>"
        ),
    )

    assert genius.extract_lyrics(SONG_URL) == "We are linked together"

    genius.session.get.assert_called_once()
    assert genius.session.get.call_args.args[0] == SONG_URL
    assert "authorization" not in _sent_headers(genius.session)[0]


@pytest.mark.parametrize("access_token", [None, ""])
def test_get_results_raises_website_error_without_token(mocker, access_token):
    genius = Genius(access_token)
    mocker.patch.object(
        genius.session, "get", return_value=_response(mocker, status_code=403)
    )

    with pytest.raises(RuntimeError, match="HTTP 403"):
        genius.get_results("Linked", ["Jim Yosef"])

    genius.session.get.assert_called_once()


# A 200 response that isn't a search result, e.g. the endpoint changed
UNKNOWN_SHAPE = {"meta": {"status": 200}, "response": {}}


def test_get_results_falls_back_to_api_on_unknown_response_shape(mocker):
    genius = Genius("test-token")
    mocker.patch.object(
        genius.session,
        "get",
        side_effect=[
            _response(mocker, payload=UNKNOWN_SHAPE),
            _response(mocker, payload=API_SEARCH),
        ],
    )

    assert genius.get_results("Linked", ["Jim Yosef"]) == EXPECTED_RESULTS
    assert genius.session.get.call_count == 2


def test_get_results_raises_on_unknown_response_shape_without_token(mocker):
    genius = Genius()
    mocker.patch.object(
        genius.session, "get", return_value=_response(mocker, payload=UNKNOWN_SHAPE)
    )

    with pytest.raises(RuntimeError, match="Unexpected Genius search response"):
        genius.get_results("Linked", ["Jim Yosef"])


def test_retired_bundled_token_is_ignored(mocker, monkeypatch):
    monkeypatch.setattr(
        genius_module,
        "RETIRED_TOKEN_SHA256",
        hashlib.sha256(b"old-bundled-token").hexdigest(),
    )

    assert Genius("my-own-token").access_token == "my-own-token"

    genius = Genius("old-bundled-token")
    assert genius.access_token is None

    # No fallback to the official API with the retired token
    mocker.patch.object(
        genius.session, "get", return_value=_response(mocker, status_code=403)
    )
    with pytest.raises(RuntimeError, match="HTTP 403"):
        genius.get_results("Linked", ["Jim Yosef"])

    genius.session.get.assert_called_once()


def test_extract_lyrics_retries_failed_requests(mocker):
    genius = Genius()
    sleep = mocker.patch.object(genius_module.time, "sleep")
    mocker.patch.object(
        genius.session,
        "get",
        side_effect=[
            requests.ConnectionError("boom"),
            _response(mocker, status_code=429),
            _response(mocker, text="<div class='lyrics'>We are linked</div>"),
        ],
    )

    assert genius.extract_lyrics(SONG_URL) == "We are linked"
    assert genius.session.get.call_count == 3
    assert sleep.call_count == 2


def test_extract_lyrics_gives_up_after_four_attempts(mocker):
    genius = Genius()
    mocker.patch.object(genius_module.time, "sleep")
    mocker.patch.object(
        genius.session, "get", side_effect=requests.ConnectionError("boom")
    )

    assert genius.extract_lyrics(SONG_URL) is None
    assert genius.session.get.call_count == 4


def test_extract_lyrics_keeps_words_containing_desc(mocker):
    genius = Genius()
    mocker.patch.object(
        genius.session,
        "get",
        return_value=_response(
            mocker, text="<div class='lyrics'>I can't describe it</div>"
        ),
    )

    assert genius.extract_lyrics(SONG_URL) == "I can't describe it"


@pytest.mark.parametrize("access_token", [12345, ["token"], True])
def test_non_string_token_is_ignored(access_token):
    assert Genius(access_token).access_token is None


def test_extract_lyrics_does_not_retry_permanent_failures(mocker):
    genius = Genius()
    sleep = mocker.patch.object(genius_module.time, "sleep")
    mocker.patch.object(
        genius.session, "get", return_value=_response(mocker, status_code=404)
    )

    assert genius.extract_lyrics(SONG_URL) is None
    genius.session.get.assert_called_once()
    sleep.assert_not_called()


def test_extract_lyrics_retries_forbidden_once(mocker):
    genius = Genius()
    sleep = mocker.patch.object(genius_module.time, "sleep")
    mocker.patch.object(
        genius.session, "get", return_value=_response(mocker, status_code=403)
    )

    assert genius.extract_lyrics(SONG_URL) is None
    assert genius.session.get.call_count == 2
    sleep.assert_called_once()


def test_extract_lyrics_recovers_from_a_passing_forbidden(mocker):
    genius = Genius()
    mocker.patch.object(genius_module.time, "sleep")
    mocker.patch.object(
        genius.session,
        "get",
        side_effect=[
            _response(mocker, status_code=403),
            _response(mocker, text="<div class='lyrics'>We are linked</div>"),
        ],
    )

    assert genius.extract_lyrics(SONG_URL) == "We are linked"


def test_get_results_skips_malformed_sections(mocker):
    genius = Genius()
    payload = {
        "response": {
            "sections": [
                {"type": "song", "hits": 1},
                {"type": "song", "hits": "junk"},
                {"type": "song", "hits": {"result": {}}},
                {"type": "song"},
                "junk",
                None,
                {"type": "song", "hits": [SONG_HIT]},
            ]
        }
    }
    mocker.patch.object(
        genius.session, "get", return_value=_response(mocker, payload=payload)
    )

    assert genius.get_results("Linked", ["Jim Yosef"]) == EXPECTED_RESULTS
