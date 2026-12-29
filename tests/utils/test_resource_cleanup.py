import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from spotdl.download.downloader import Downloader
from spotdl.providers.audio.base import AudioProvider
from spotdl.providers.audio.piped import Piped
from spotdl.utils.ffmpeg import async_convert


def test_audio_provider_close_closes_ytdlp_handler(mocker):
    fake_ydl = MagicMock()
    mocker.patch("spotdl.providers.audio.base.YoutubeDL", return_value=fake_ydl)

    with AudioProvider() as provider:
        assert provider.audio_handler is fake_ydl

    fake_ydl.close.assert_called_once()


def test_piped_close_closes_session_and_ytdlp_handler(mocker):
    fake_ydl = MagicMock()
    fake_session = MagicMock()
    mocker.patch("spotdl.providers.audio.base.YoutubeDL", return_value=fake_ydl)
    mocker.patch(
        "spotdl.providers.audio.piped.requests.Session", return_value=fake_session
    )

    provider = Piped()
    provider.close()

    fake_session.close.assert_called_once()
    fake_ydl.close.assert_called_once()


def test_search_and_download_closes_audio_downloader_on_error(mocker, tmp_path):
    fake_provider = MagicMock()
    fake_provider.audio_handler = MagicMock()
    fake_provider.get_download_metadata.side_effect = RuntimeError("boom")
    mocker.patch("spotdl.download.downloader.AudioProvider", return_value=fake_provider)
    mocker.patch(
        "spotdl.download.downloader.create_file_name",
        return_value=tmp_path / "song.flac",
    )
    mocker.patch("spotdl.download.downloader.get_temp_path", return_value=tmp_path)

    downloader = object.__new__(Downloader)
    downloader.settings = {
        "fetch_albums": False,
        "output": str(tmp_path),
        "format": "flac",
        "restrict": None,
        "max_filename_length": None,
        "skip_explicit": False,
        "scan_for_songs": False,
        "respect_skip_file": False,
        "overwrite": "skip",
        "audio_providers": ["youtube-music"],
        "cookie_file": None,
        "search_query": None,
        "filter_results": True,
        "yt_dlp_args": None,
        "lyrics_providers": [],
    }
    downloader.scan_formats = ["flac"]
    downloader.known_songs = {}
    downloader.lyrics_providers = []
    downloader.errors = []
    downloader.progress_handler = MagicMock()
    downloader.search_lyrics = MagicMock(return_value=None)

    song = MagicMock()
    song.url = "https://open.spotify.com/track/123"
    song.name = "Track"
    song.artist = "Artist"
    song.display_name = "Artist - Track"
    song.explicit = False
    song.download_url = "https://youtube.com/watch?v=123"
    song.genres = ["pop"]
    song.disc_count = 1
    song.tracks_count = 1
    song.track_number = 1
    song.album_id = "alb1"
    song.album_artist = "Artist"

    async def _run():
        downloader.loop = asyncio.get_running_loop()
        return await downloader.async_search_and_download(song)

    result_song, result_path = asyncio.run(_run())

    assert result_song is song
    assert result_path is None
    fake_provider.close.assert_called_once()


def test_async_convert_uses_devnull_stdin_and_cleans_up_on_error(mocker, tmp_path):
    fake_proc = MagicMock()
    fake_proc.returncode = None
    fake_proc.stdout = MagicMock()
    fake_proc.stdout.readline = AsyncMock(side_effect=RuntimeError("read error"))
    fake_proc.kill = MagicMock()
    fake_proc.wait = AsyncMock(return_value=-9)

    create_subproc = mocker.patch(
        "spotdl.utils.ffmpeg.asyncio.create_subprocess_exec",
        new=AsyncMock(return_value=fake_proc),
    )

    with pytest.raises(RuntimeError, match="read error"):
        asyncio.run(
            async_convert(
                input_file=Path(tmp_path / "in.webm"),
                output_file=Path(tmp_path / "out.flac"),
                ffmpeg="ffmpeg",
                output_format="flac",
                progress_handler=lambda _: None,
            )
        )

    assert create_subproc.call_args.kwargs["stdin"] == asyncio.subprocess.DEVNULL
    fake_proc.kill.assert_called_once()
    fake_proc.wait.assert_awaited_once()
