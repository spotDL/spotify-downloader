# Void Spotify Downloader

Open `dist\Void Spotify Downloader.exe` directly. The Windows build includes Python, Tk, spotDL and FFmpeg. Internet access is required for downloads.

Paste full Spotify track, album or playlist links, one per line. Pick an audio format and press Ctrl+Enter. Double-click a row for its details. By default, files and history are stored in `%USERPROFILE%\Music\THE VOID`.

## Settings

Choose Settings in the header or tray menu. Select a download folder or type a full path. Save settings applies the folder and audio options to new jobs and retries. Existing queue entries retain their destination and bitrate. Earlier files stay in place.

Source selects bitrate automatically. Standard, High, Very high and Maximum target 128, 192, 256 and 320 kbps. Selecting a bitrate directly updates the preset. FLAC and WAV use lossless encoding regardless of bitrate. Higher targets cannot recover detail missing from the source.

Use Provider priority to rank all four sources from left to right. Selecting a provider swaps its position with the previous choice. Save settings to apply the order to new jobs and retries. Existing queued jobs retain their order. The default is YouTube Music, YouTube, Bandcamp, then SoundCloud.

The red source label shows the provider being searched or used for the active track. Expand a collection for each track's provider. History shows the source of finished single tracks.

Automatic retries controls how many additional passes to make if audio lookup or transfer fails. The default is two. Choose Off for one pass or select one to five extra passes. Each pass tries the configured provider order. Fallback matches are checked against the song metadata and duration. The same video ID is only attempted once per pass. Retry delays increase from two seconds up to thirty seconds. This setting applies to new jobs and retries.

Start with Windows launches the app in the tray at sign-in through a shortcut in your Windows Startup folder. Close to system tray keeps downloads running after you click X. Both are off by default. If you move the executable, save once with startup disabled and again with it enabled to update the shortcut.

## Background downloads

Minimize the window to keep downloading in the Windows notification area. Click the VOID tray icon to return, or right-click for the music folder and quit options. Launching the app again restores the same window. Save queue and quit always exits.

Windows receives one notification per completed or failed queue item. Click it to view History. Banner visibility depends on Windows notification settings and Do Not Disturb.

## Download controls

The top bar follows the current stage, including bytes transferred during download and FFmpeg progress during conversion. The lower bar combines progress across all tracks. Expand a collection in the queue to view individual tracks.

Pause and Resume affect the active job, including its converters. Quitting saves your queue and stops the worker. Opening the app resumes an interrupted job automatically, then continues in the original queue order. A manually paused job stays paused until you choose Resume. Cancel removes a job from the queue, discards its partial files and keeps finished songs.

Settings, history and the queue stay in the original THE VOID folder. Each destination has its own `.tracks.sqlite3` records. It checks Spotify track IDs separately for each format and uses embedded Spotify tags to recognize earlier downloads. Clearing History leaves these records intact. Keep the hidden partial download folders in place if you want transfers to continue where the provider supports it. An unfinished song may restart if the source changes or the transfer cannot continue.

Select a failed or cancelled job in History and choose Retry selected to download missing files with current settings. Retry All Failed queues unresolved failures using their saved folders, formats and bitrates and the current automatic retry count. It skips active jobs, duplicates, cancellations and previously resolved failures. Double-click a failed entry for the provider error details.

## Rebuilding on Windows x64

```powershell
uv sync --frozen --no-dev --python 3.12
uv pip install --python .venv/Scripts/python.exe pyinstaller==6.22.3 imageio-ffmpeg psutil pillow pywin32
.venv/Scripts/python.exe build_void.py
```

To run from source, open `desktop.py` with the environment's pythonw.exe. Source runs use FFmpeg from PATH.


