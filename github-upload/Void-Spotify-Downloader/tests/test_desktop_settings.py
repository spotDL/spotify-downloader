import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(sys.platform == 'win32', 'Windows preferences')
class PreferenceTests(unittest.TestCase):
    def test_persistence_and_startup(self):
        from desktop_settings import load_preferences, save_preferences, shell, pythoncom
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / 'Audio Folder'
            shortcut = base / 'isolated.lnk'
            prefs = load_preferences(base)
            self.assertFalse(prefs['close_tray'])
            self.assertEqual(prefs['rate'], '128 kbps')
            prefs.update(folder=str(target), rate='192 kbps', close_tray=True)
            with patch.object(sys,'frozen',True,create=True):
                save_preferences(base,prefs,shortcut,True)
            self.assertEqual(load_preferences(base),prefs)
            self.assertTrue(target.is_dir())
            link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink,None,pythoncom.CLSCTX_INPROC_SERVER,shell.IID_IShellLink)
            link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(shortcut))
            self.assertEqual(Path(link.GetPath(0)[0]),Path(sys.executable))
            self.assertEqual(link.GetArguments(),'--startup')
            save_preferences(base,prefs,shortcut,False)
            self.assertFalse(shortcut.exists())
            with self.assertRaises(ValueError):
                save_preferences(base,dict(prefs,folder='relative'),shortcut,True)
            self.assertFalse(shortcut.exists())
            self.assertEqual(load_preferences(base),prefs)

    def test_rates(self):
        from desktop_settings import rate_for
        for fmt in ('mp3','ogg','opus','m4a'):
            self.assertEqual(rate_for(fmt,'192 kbps'),'192k')
            self.assertEqual(rate_for(fmt,'Auto'),'auto')
        for fmt in ('flac','wav'):
            self.assertEqual(rate_for(fmt,'320 kbps'),'disable')
