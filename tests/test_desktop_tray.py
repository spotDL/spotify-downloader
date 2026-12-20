import sys
import unittest
from unittest.mock import Mock, patch


@unittest.skipUnless(sys.platform == "win32", "Windows notification area")
class TrayTests(unittest.TestCase):
    def setUp(self):
        from desktop_tray import Tray
        self.tray = Tray.__new__(Tray)
        self.tray.hwnd = 1
        self.tray.ready = True
        self.tray.trace = None
        self.tray.root = Mock()
        self.tray.app = Mock(closing=False)

    @patch("win32gui.Shell_NotifyIcon")
    def test_terminal_states(self, notify):
        job = dict(link="https://open.spotify.com/track/id", title="Example",
                   format="mp3", detail="example.mp3")
        for state in ("Paused", "Running", "Queued", "Cancelled"):
            self.tray.notify(dict(job, state=state))
        notify.assert_not_called()
        for state, title in [("Finished", "Download complete"), ("Failed", "Download failed")]:
            self.tray.notify(dict(job, state=state))
            data = notify.call_args.args[1]
            self.assertEqual(data[8], title)
            self.assertIn("Example", data[6])
        self.assertEqual(notify.call_count, 2)

    def test_no_hidden_app_when_tray_unavailable(self):
        self.tray.root.state.return_value = "iconic"
        self.tray.ready = False
        self.tray.minimize()
        self.tray.root.withdraw.assert_not_called()
        self.tray.ready = True
        self.tray.minimize()
        self.tray.root.withdraw.assert_called_once()
