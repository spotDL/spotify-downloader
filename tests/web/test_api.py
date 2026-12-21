import logging

import pytest

from spotdl._version import __version__
from spotdl.utils import web as web_utils
from spotdl.utils.arguments import create_parser
from spotdl.utils.config import DOWNLOADER_OPTIONS
from spotdl.utils.web import WEB_EDITABLE_SETTINGS, app_state


def update_settings(http, settings):
    return http.post("/api/settings/update?client_id=test-client", json=settings)


def download_file(http, path):
    return http.get(
        "/api/download/file",
        query_string={"file": str(path), "client_id": "test-client"},
    )


def test_editable_settings_are_valid_options():
    dests = {action.dest for action in create_parser()._actions}

    assert WEB_EDITABLE_SETTINGS <= dests
    assert WEB_EDITABLE_SETTINGS <= set(DOWNLOADER_OPTIONS)


@pytest.mark.parametrize(
    "key, value",
    [
        ("ffmpeg", "calc.exe"),
        ("yt_dlp_args", "--exec 'touch /tmp/pwned'"),
        ("ffmpeg_args", "-y /tmp/pwned"),
        ("output", "/etc/{title}.{output-ext}"),
        ("cookie_file", "/etc/passwd"),
        ("archive", "/tmp/archive.txt"),
        ("save_file", "/tmp/save.spotdl"),
        ("save_errors", "/tmp/errors.txt"),
        ("m3u", "/tmp/playlist.m3u"),
        ("proxy", "http://attacker:8080"),
        ("log_level", "DEBUG"),
    ],
)
def test_update_settings_ignores_restricted(http, client, key, value):
    original = client.downloader_settings[key]

    new_settings = update_settings(http, {key: value}).get_json()

    assert new_settings[key] == original
    assert client.downloader_settings[key] == original


def test_update_settings_applies_allowed(http, client):
    new_settings = update_settings(
        http, {"format": "flac", "threads": 2, "audio_providers": ["youtube"]}
    ).get_json()

    assert new_settings["format"] == "flac"
    assert new_settings["threads"] == 2
    assert new_settings["audio_providers"] == ["youtube"]
    # The downloader is re-initialized with the new settings
    assert client.downloader.settings["format"] == "flac"


def test_update_settings_accepts_full_settings_round_trip(http, client):
    """The web UI posts back every setting it got from /api/settings"""

    settings = dict(client.downloader_settings)
    settings["format"] = "opus"

    new_settings = update_settings(http, settings).get_json()

    assert new_settings["format"] == "opus"


@pytest.mark.parametrize(
    "key, value",
    [
        ("format", "exe"),
        ("bitrate", "999k"),
        ("audio_providers", ["youtube", "evil"]),
        ("lyrics_providers", "genius"),
        ("threads", 0),
        ("threads", 10000),
        ("max_filename_length", -1),
    ],
)
def test_update_settings_rejects_invalid_values(http, client, key, value):
    response = update_settings(http, {key: value})

    assert response.status_code == 400
    assert "detail" in response.get_json()


def test_get_options_only_returns_editable(http):
    options = http.get("/api/options_model").get_json()

    assert set(options) == WEB_EDITABLE_SETTINGS


@pytest.mark.parametrize("client_id", ["../../etc", "a/b", "a\\b", "", "x" * 65])
def test_connect_rejects_invalid_client_id(http, client_id):
    response = http.get("/api/connect", query_string={"client_id": client_id})

    assert response.status_code == 400


def test_connect_creates_client(http):
    assert http.get("/api/connect?client_id=new-client").status_code == 200
    assert "new-client" in app_state.clients


def test_version(http):
    assert http.get("/api/version").get_json() == __version__


@pytest.fixture()
def session_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(web_utils, "get_spotdl_path", lambda: tmp_path)

    path = tmp_path / "web" / "sessions" / "test-client"
    path.mkdir(parents=True)

    return path


def test_download_file_allows_session_file(http, client, session_dir):
    song = session_dir / "Artist - Title.mp3"
    song.write_bytes(b"audio")

    response = download_file(http, song)

    assert response.status_code == 200
    assert response.data == b"audio"
    assert "attachment" in response.headers["Content-Disposition"]


@pytest.mark.parametrize(
    "relative_path",
    [
        # Path traversal out of the session directory
        "../../../../secret.mp3",
        # Another client's session
        "../other-client/Artist - Title.mp3",
        # Not an audio file
        "Artist - Title.txt",
        "notes.mp3.txt",
    ],
)
def test_download_file_rejects_invalid_paths(http, client, session_dir, relative_path):
    response = download_file(http, session_dir / relative_path)

    assert response.status_code == 400


def test_download_file_with_output_dir(http, client, tmp_path):
    app_state.web_settings["web_use_output_dir"] = True
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    app_state.downloader_settings["output"] = str(music_dir / "{artists} - {title}")

    song = music_dir / "Artist - Title.mp3"
    song.write_bytes(b"audio")
    assert download_file(http, song).status_code == 200

    assert download_file(http, tmp_path / "outside.mp3").status_code == 400


def test_download_file_with_output_dir_ignores_client_output(http, client, tmp_path):
    """The allowed directory comes from the server's settings, not the client's"""

    app_state.web_settings["web_use_output_dir"] = True
    app_state.downloader_settings["output"] = str(tmp_path / "music" / "{title}")
    client.downloader_settings["output"] = str(tmp_path.anchor)

    assert download_file(http, tmp_path / "outside.mp3").status_code == 400


def test_settings_responses_hide_genius_token(http, client, monkeypatch):
    client.downloader_settings["genius_token"] = "secret-token"
    monkeypatch.setitem(app_state.downloader_settings, "genius_token", "secret-token")

    settings = http.get("/api/settings?client_id=test-client").json
    assert settings["genius_token"] is None
    assert http.get("/api/options_model").json["genius_token"]["default"] is None

    # The web UI posts back what it received, the stored token must survive
    settings["format"] = "opus"
    new_settings = update_settings(http, settings).json

    assert new_settings["format"] == "opus" and new_settings["genius_token"] is None
    assert client.downloader_settings["genius_token"] == "secret-token"


def test_update_settings_can_set_genius_token(http, client):
    new_settings = update_settings(http, {"genius_token": "new-token"}).json

    assert new_settings["genius_token"] is None
    assert client.downloader_settings["genius_token"] == "new-token"


@pytest.mark.parametrize("value", [12345, ["token"], {"a": 1}, True])
def test_update_settings_rejects_non_string_genius_token(http, client, value):
    old = client.downloader_settings["genius_token"]

    assert update_settings(http, {"genius_token": value}).status_code == 400
    assert client.downloader_settings["genius_token"] == old


def test_update_settings_does_not_log_genius_token(http, client, caplog):
    with caplog.at_level(logging.INFO):
        update_settings(http, {"genius_token": "secret-token", "format": "flac"})

    assert "flac" in caplog.text
    assert "secret-token" not in caplog.text


def test_update_settings_keeps_old_settings_if_downloader_fails(client, monkeypatch):
    def broken_downloader(settings, loop=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(web_utils, "Downloader", broken_downloader)

    with pytest.raises(RuntimeError):
        client.update_settings({"format": "flac"})

    assert client.downloader_settings["format"] == DOWNLOADER_OPTIONS["format"]
