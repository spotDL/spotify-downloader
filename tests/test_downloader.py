import logging

from spotdl.download.downloader import Downloader


def test_debug_log_hides_genius_token(caplog):
    with caplog.at_level(logging.DEBUG):
        downloader = Downloader({"genius_token": "secret-token", "format": "flac"})

    assert "Downloader settings" in caplog.text
    assert "flac" in caplog.text
    assert "secret-token" not in caplog.text
    # Only the log is changed, the downloader still has the token
    assert downloader.settings["genius_token"] == "secret-token"
