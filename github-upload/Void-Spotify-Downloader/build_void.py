from pathlib import Path
import shutil
import PyInstaller.__main__ as builder
import imageio_ffmpeg
import yt_dlp

ffmpeg = Path("build/ffmpeg.exe")
ffmpeg.parent.mkdir(exist_ok=True)
shutil.copyfile(next((Path(imageio_ffmpeg.__file__).parent / "binaries").glob("*.exe")), ffmpeg)
builder.run([
    "desktop.py", "--windowed", "--name=Void Spotify Downloader", "--onefile", "--noconfirm",
    "--icon=void.ico", "--add-data=void.ico;.",
    "--add-binary=build/ffmpeg.exe;.", "--copy-metadata=spotdl",
    "--collect-data=ytmusicapi", "--collect-data=pykakasi",
    "--collect-all=curl_cffi", "--collect-all=spotapi",
    "--collect-all=yt_dlp_ejs",
    "--additional-hooks-dir=" + str(Path(yt_dlp.__file__).parent / "__pyinstaller"),
])


