import logging
from pathlib import Path

import pytest

from spotdl.console.web import create_app
from spotdl.types.options import DownloaderOptions
from spotdl.utils import web as web_utils
from spotdl.utils.config import DOWNLOADER_OPTIONS
from spotdl.utils.web import app_state, get_client


@pytest.fixture(autouse=True)
def fake_app_state(monkeypatch):
    """Set up the parts of the app state that clients use"""

    monkeypatch.setattr(
        app_state,
        "downloader_settings",
        DownloaderOptions(**DOWNLOADER_OPTIONS),  # type: ignore
        raising=False,
    )
    monkeypatch.setattr(
        app_state, "web_settings", {"web_use_output_dir": False}, raising=False
    )
    monkeypatch.setattr(
        app_state, "logger", logging.getLogger("spotdl-test"), raising=False
    )
    monkeypatch.setattr(app_state, "clients", {})


@pytest.fixture(autouse=True)
def downloaded(monkeypatch):
    """The songs downloaded, as a.mp3 in the output's folder without a real downloader"""

    songs = []

    class FakeDownloader:
        def __init__(self, settings, loop):
            self.file = Path(settings["output"]).with_name("a.mp3")

        def download_multiple_songs(self, found):
            songs.extend(found)
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_bytes(b"audio")
            return [(song, self.file) for song in found]

    monkeypatch.setattr(web_utils, "Downloader", FakeDownloader)

    return songs


@pytest.fixture()
def http():
    return create_app({"allowed_origins": None}).test_client()  # type: ignore


@pytest.fixture()
def client(http):
    """The client of the requests made with `http`"""

    http.set_cookie("client_id", "test-client")

    return get_client("test-client")
