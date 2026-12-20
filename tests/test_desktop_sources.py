import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from spotdl.download.desktop_sources import SOURCES, AudioProviderError, fetch_audio, source_order


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.enterContext(patch.dict(os.environ, SPOTDL_DESKTOP_TEMP=self.temp.name,
                                    SPOTDL_DESKTOP_PARTS=self.temp.name, VOID_AUDIO_RETRIES="0"))
        self.song = SimpleNamespace(download_url=None, duration=180, display_name="Song")
        self.tracker = Mock()
        self.providers = {key:Mock() for key in SOURCES}
        self.handler = Mock()
        self.info = {"id":"one","ext":"m4a","duration":180}
        (Path(self.temp.name)/"one.m4a").write_bytes(b"audio")
        self.handler.return_value.get_download_metadata.return_value = self.info
        self.lookup = self.enterContext(patch("spotdl.download.desktop_sources.candidate"))
        self.sleep = self.enterContext(patch("spotdl.download.desktop_sources.asyncio.sleep",new_callable=AsyncMock))

    async def run_fetch(self):
        return await fetch_audio(self.song,self.tracker,self.providers,{},self.handler)

    async def test_priority_and_active_source(self):
        os.environ["VOID_AUDIO_ORDER"] = "soundcloud,bandcamp,youtube,youtube-music"
        self.lookup.side_effect = [None, "https://artist.bandcamp.com/track/song"]
        result = await self.run_fetch()
        self.assertEqual(result[1], "https://artist.bandcamp.com/track/song")
        self.assertEqual([c.args[1] for c in self.lookup.call_args_list], ["soundcloud","bandcamp"])
        self.assertEqual(self.tracker.source, "Bandcamp")
        self.providers["youtube"].assert_not_called()

    def test_invalid_order_preserves_all_sources(self):
        from desktop import PROVIDERS, provider_order
        self.assertEqual(tuple(PROVIDERS), SOURCES)
        for order in [[], ["bad"], ["youtube"] * 4]:
            os.environ["VOID_AUDIO_ORDER"] = ",".join(order)
            self.assertEqual(source_order(), SOURCES)
            self.assertEqual(tuple(provider_order(order)), SOURCES)

    async def test_duplicate_source_after_403(self):
        self.lookup.side_effect = ["https://music.youtube.com/watch?v=x","https://www.youtube.com/watch?v=x","https://artist.bandcamp.com/track/y"]
        self.handler.return_value.get_download_metadata.side_effect = [AudioProviderError("HTTP Error 403"),self.info]
        _,url,_ = await self.run_fetch()
        self.assertIn("bandcamp",url)
        self.assertEqual(self.handler.call_count,2)
        self.sleep.assert_not_awaited()

    async def test_initialization_and_lookup_failures(self):
        self.providers["youtube-music"].side_effect = ConnectionError("offline")
        self.lookup.side_effect = [TimeoutError(),None,"https://soundcloud.com/artist/track"]
        self.assertIn("soundcloud",(await self.run_fetch())[1])

    async def test_configured_retries(self):
        os.environ["VOID_AUDIO_RETRIES"] = "2"
        self.lookup.return_value = None
        with self.assertRaisesRegex(AudioProviderError,"2 retries"):
            await self.run_fetch()
        self.assertEqual(self.lookup.call_count,len(SOURCES)*3)
        self.assertEqual([c.args[0] for c in self.sleep.await_args_list],[2,4])

    async def test_missing_file_and_wrong_duration(self):
        self.lookup.side_effect=["one","two","three","four"]
        self.handler.return_value.get_download_metadata.side_effect=[
            dict(self.info,id="absent"),dict(self.info,duration=90),self.info]
        self.assertEqual((await self.run_fetch())[1],"three")
        self.sleep.assert_not_awaited()


@unittest.skipUnless(os.name=="nt","Windows desktop")
class HistoryTests(unittest.TestCase):
    def test_retry_all(self):
        from desktop_ui import Studio
        app=Studio.__new__(Studio)
        app.prefs={"retries":4}
        app.notice=Mock()
        app.show=Mock()
        app.save=Mock()
        def job(link,state):
            return dict(link=link,state=state,folder="music",format="mp3",bitrate="192k")
        app.jobs = [job("a","Failed"),job("a","Failed"),job("b","Finished"),job("b","Failed"),
                    job("c","Running"),job("c","Failed"),job("d","Cancelled"),job("e","Failed")]
        app.retry_failed()
        jobs=[j for j in app.jobs if j["state"]=="Queued"]
        self.assertEqual([j["link"] for j in jobs],["a","e"])
        self.assertTrue(all(j["bitrate"]=="192k" and j["retries"]==4 for j in jobs))
        app.retry_failed()
        app.save.assert_called_once()
