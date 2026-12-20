import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
from desktop import Download, load_jobs, parse_links, save_jobs


class DesktopTest(unittest.TestCase):
    def test_restart_order_pause_and_history(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            jobs = [dict(id=str(i), state=state, format=fmt) for i,(state,fmt) in enumerate([
                ("Queued","wav"),("Running","flac"),("Cancelling","mp3"),("Finished","opus")])]
            save_jobs(path,jobs)
            restored = load_jobs(path)
            self.assertEqual([(j["id"],j["state"],j["format"]) for j in restored],
                             [("0","Queued","wav"),("1","Queued","flac"),("3","Finished","opus")])
            restored[1]["state"] = "Paused"
            save_jobs(path,restored)
            self.assertEqual(load_jobs(path)[1]["state"],"Paused")
            save_jobs(path,restored[2:])
            self.assertEqual([j["id"] for j in load_jobs(path)],["3"])

    def test_checkpoints_require_matching_format_and_file(self):
        from spotdl.utils.desktop_library import checkpoint
        with TemporaryDirectory() as folder, patch.dict("os.environ",SPOTDL_DESKTOP_LIBRARY=folder):
            audio = Path(folder).resolve() / "test.mp3"
            audio.write_bytes(b"complete")
            checkpoint("track","mp3",audio)
            self.assertEqual(checkpoint("track","mp3"),audio)
            self.assertIsNone(checkpoint("track","wav"))
            self.assertIsNone(checkpoint("other","mp3"))
            audio.write_bytes(b"")
            self.assertIsNone(checkpoint("track","mp3"))
            audio.unlink()
            self.assertIsNone(checkpoint("track","mp3"))

    @patch("desktop.subprocess.Popen")
    def test_interleaved_tracks_and_incomplete_event(self, popen):
        popen.return_value.poll.return_value = None
        with TemporaryDirectory() as folder:
            task = Download(dict(link="test", format="mp3"), Path(folder))
            events = task.log.with_name("events.jsonl")
            first = dict(key="one", percent=50, total=2)
            second = dict(key="two", percent=80, total=2)
            events.write_text(json.dumps(first)+"\n"+json.dumps(second))
            self.assertFalse(task.poll())
            self.assertEqual(task.progress,25)
            with events.open("a") as output:
                output.write("\n"+json.dumps(dict(first,percent=100))+"\n")
            task.poll()
            self.assertEqual(task.progress,90)
            self.assertEqual(len(task.tracks),2)
            task.temp.cleanup()

    def test_duplicates(self):
        link = "https://open.spotify.com/playlist/" + "a" * 22
        self.assertEqual(parse_links(f"{link}?si=1 {link}"), [link])

    @patch("desktop.subprocess.Popen")
    def test_outputs(self, popen):
        popen.return_value.poll.return_value = 0
        with TemporaryDirectory() as folder:
            path = Path(folder)
            first = path / "a.mp3"
            second = path / "b.mp3"
            first.write_bytes(b"existing")
            def start():
                return Download(dict(link="test", format="mp3"), path)
            def complete(task, paths):
                task.log.with_name("results.json").write_text(json.dumps(paths))
                self.assertTrue(task.poll())
                return task.job["state"]
            a, b = start(), start()
            self.assertNotEqual(a.temp.name,b.temp.name)
            self.assertEqual(complete(a,[str(first),None]),"Failed")
            second.write_bytes(b"new")
            self.assertEqual(complete(b,[str(first),str(second)]),"Finished")
            self.assertIn("2/2",b.job["detail"])
            self.assertEqual(complete(start(),[str(first)]),"Finished")
            self.assertEqual(complete(start(),[str(first),str(first)]),"Failed")
            self.assertEqual(complete(start(),[]),"Failed")
            second.write_bytes(b"")
            self.assertEqual(complete(start(),[str(second)]),"Failed")


if __name__ == "__main__":
    unittest.main()
