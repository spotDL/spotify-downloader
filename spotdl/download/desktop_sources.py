"""Bounded audio search and transfer fallback for desktop jobs."""
import asyncio
import logging
import os
import re
from urllib.parse import parse_qs, urlsplit

from spotdl.providers.audio.base import AudioProviderError
from spotdl.utils.config import get_temp_path
from spotdl.utils.matching import order_results

logger = logging.getLogger(__name__)
SOURCES = ("youtube-music", "youtube", "bandcamp", "soundcloud")
NAMES = dict(zip(SOURCES, ("YouTube Music", "YouTube", "Bandcamp", "SoundCloud")))


def source_order():
    order = os.getenv("VOID_AUDIO_ORDER", "").split(",")
    if len(order) == len(SOURCES) and set(order) == set(SOURCES):
        return tuple(order)
    return SOURCES


def identity(url):
    parsed = urlsplit(url)
    if parsed.hostname in {"www.youtube.com", "music.youtube.com", "youtube.com"}:
        return parse_qs(parsed.query).get("v", [url])[0]
    return url.split("?")[0].rstrip("/")


def reason(exc):
    cause = exc.__cause__ or exc
    text = " ".join(str(cause).split())
    text = re.sub(r"https?://\S+", "[source]", text)
    status = re.search(r"HTTP Error \d{3}[^:]*", text)
    return (status[0] if status else text or type(cause).__name__)[:80]


def candidate(provider, key, song, seen, verified):
    if key == "youtube-music":
        return provider.search(song, verified)
    results = provider.get_results(f"{song.artist} - {song.name}")
    eligible = [r for r in results if r.url and identity(r.url) not in seen
                and (not verified or r.verified) and r.duration
                and abs(r.duration - song.duration) <= max(3, min(8, song.duration * .02))]
    scores = order_results(eligible, song, None)
    ranked = sorted(scores, key=lambda r: (scores[r], r.verified), reverse=True)
    return next((r.url for r in ranked if scores[r] >= 80), None)


async def fetch_audio(song, tracker, provider_classes, options, make_transfer, verified=False):
    """One initial pass, then up to five extra passes with backoff."""
    retries = min(5, max(0, int(os.getenv("VOID_AUDIO_RETRIES", "2"))))
    sources = ("manual",) if song.download_url else source_order()
    failures = {}
    for attempt in range(retries + 1):
        if attempt:
            tracker.source = ""
            delay = min(2 ** attempt, 30)
            tracker.update(f"Retry {attempt}/{retries} in {delay}s")
            await asyncio.sleep(delay)
        seen = set()
        for key in sources:
            name = NAMES.get(key, "Provided link")
            tracker.source = name
            tracker.phase_percent = None
            try:
                url = song.download_url
                if not url:
                    tracker.progress = 25
                    tracker.update(f"Searching {name}")
                    provider = await asyncio.to_thread(provider_classes[key], **options)
                    url = await asyncio.to_thread(candidate, provider, key, song, seen, verified)
                if not url or identity(url) in seen:
                    failures[name] = "no distinct close match"
                    continue
                seen.add(identity(url))
                tracker.progress = 40
                tracker.update(f"Connecting to {name}")
                transfer = make_transfer(**options)
                transfer.audio_handler.add_progress_hook(tracker.yt_dlp_progress_hook)
                data = await asyncio.to_thread(transfer.get_download_metadata, url, True)
                if not data or not data.get("id") or not data.get("ext"):
                    raise AudioProviderError("Incomplete audio result")
                audio = get_temp_path() / f"{data['id']}.{data['ext']}"
                if not audio.is_file() or not audio.stat().st_size:
                    raise AudioProviderError("No audio file received")
                if data.get("duration") and song.duration and abs(data["duration"] - song.duration) > max(4, song.duration * .03):
                    raise AudioProviderError("Recording duration does not match")
                logger.info("Audio from %s for %s", name, song.display_name)
                return transfer, url, data
            except (PermissionError, FileNotFoundError):
                raise
            except Exception as exc:
                failures[name] = reason(exc)
                logger.warning("%s failed for %s: %s", name, song.display_name, failures[name])
    details = "; ".join(f"{key}: {value}" for key, value in failures.items())
    raise AudioProviderError(f"Audio sources exhausted ({retries} retries). {details}")
