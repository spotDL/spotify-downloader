import logging
import shutil

from spotdl.download.downloader import Downloader


def test_debug_log_hides_genius_token(caplog, monkeypatch):
    # The downloader only looks ffmpeg up, it isn't run. CI has no ffmpeg
    monkeypatch.setattr(shutil, "which", lambda *_args, **_kwargs: "ffmpeg")

    with caplog.at_level(logging.DEBUG):
        downloader = Downloader({"genius_token": "secret-token", "format": "flac"})

    downloader.loop.close()

    assert "Downloader settings" in caplog.text
    assert "flac" in caplog.text
    assert "secret-token" not in caplog.text
    # Only the log is changed, the downloader still has the token
    assert downloader.settings["genius_token"] == "secret-token"
