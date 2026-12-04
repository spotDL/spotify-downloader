import json
import re
import sys

import pytest
import requests

import spotdl.console.entry_point
from spotdl.console.entry_point import console_entry_point
from spotdl.utils.ffmpeg import FFmpegError
from spotdl.utils.spotify import SpotifyClient
from tests.conftest import clean_ansi_sequence, new_initialize


@pytest.mark.parametrize("argument", ["-h", "--help"])
def test_show_help(capsys, monkeypatch, argument):
    """
    The --help, -h switches or no arguments should display help message
    """

    # `dummy` is an initial argument, which represents file path.
    # in real word sys.argv when no arguments are supplied contains just the script file path
    cli_args = ["dummy"]
    if argument:
        cli_args.append(argument)

    monkeypatch.setattr(sys, "argv", cli_args)

    with pytest.raises(SystemExit):
        console_entry_point()

    out, _ = capsys.readouterr()
    assert "usage: spotdl [-h]" in out


@pytest.mark.parametrize("argument", ["-v", "--version"])
def test_show_version(capsys, monkeypatch, argument):
    """
    The --version, -v switches or no arguments should display version message
    """

    # `dummy` is an initial argument, which represents file path.
    # in real word sys.argv when no arguments are supplied contains just the script file path
    cli_args = ["dummy"]
    if argument:
        cli_args.append(argument)

    monkeypatch.setattr(sys, "argv", cli_args)

    with pytest.raises(SystemExit):
        console_entry_point()

    out, _ = capsys.readouterr()

    assert re.match(r"\d{1,2}\.\d{1,2}\.\d{1,3}", out) is not None


@pytest.mark.parametrize(
    "exception",
    [
        FFmpegError("no ffmpeg url"),
        requests.ConnectionError("connection failed"),
        requests.Timeout("timed out"),
        PermissionError("cannot write ffmpeg"),
    ],
)
def test_ffmpeg_download_failure_falls_back(monkeypatch, exception):
    """
    A failed ffmpeg download in a frozen executable should not abort startup
    before the --ffmpeg path is checked.
    """

    def mock_download_ffmpeg():
        raise exception

    monkeypatch.setattr(sys, "argv", ["dummy", "download", "query"])
    monkeypatch.setattr(spotdl.console.entry_point, "is_executable", lambda: True)
    monkeypatch.setattr(
        spotdl.console.entry_point, "download_ffmpeg", mock_download_ffmpeg
    )
    monkeypatch.setattr(
        spotdl.console.entry_point, "is_ffmpeg_installed", lambda *_: False
    )

    # The download error is swallowed and startup reaches the ffmpeg check,
    # which raises the "not installed" error instead of the download error
    with pytest.raises(FFmpegError, match="FFmpeg is not installed"):
        console_entry_point()


@pytest.mark.live
def test_download_song(capsys, monkeypatch, tmp_path):
    """
    This test checks if the song is downloaded correctly
    """

    # `dummy` is an initial argument, which represents file path.
    # in real word sys.argv when no arguments are supplied contains just the script file path
    cli_args = [
        "dummy",
        "download",
        "https://open.spotify.com/track/2Ikdgh3J5vCRmnCL3Xcrtv",
        "--no-cache",
        "--log-level",
        "DEBUG",
        "--lyrics",
        "genius",
        "--print-errors",
    ]

    monkeypatch.setattr(sys, "argv", cli_args)
    monkeypatch.setattr(SpotifyClient, "init", new_initialize)
    monkeypatch.chdir(tmp_path)

    console_entry_point()

    out = "".join([clean_ansi_sequence(out) for out in capsys.readouterr()])

    assert "Downloaded" in out


@pytest.mark.live
def test_preload_song(capsys, monkeypatch, tmp_path):
    """
    This test checks if the song is preloaded correctly.
    """

    # `dummy` is an initial argument, which represents file path.
    # in real word sys.argv when no arguments are supplied contains just the script file path
    cli_args = [
        "dummy",
        "save",
        "https://open.spotify.com/track/2Ikdgh3J5vCRmnCL3Xcrtv",
        "--save-file",
        "test.spotdl",
        "--preload",
        "--no-cache",
        "--log-level",
        "DEBUG",
        "--lyrics",
        "genius",
        "--print-errors",
    ]

    monkeypatch.setattr(sys, "argv", cli_args)
    monkeypatch.setattr(SpotifyClient, "init", new_initialize)
    monkeypatch.chdir(tmp_path)

    console_entry_point()

    out = "".join([clean_ansi_sequence(out) for out in capsys.readouterr()])

    assert "Saved 1 song to test.spotdl" in out

    with open("test.spotdl", "r", encoding="utf-8") as f:
        data = json.load(f)

    assert data[0]["name"] == "Linked"
    assert data[0]["download_url"] is not None
