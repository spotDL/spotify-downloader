"""Durable track checkpoints shared by desktop downloads in one folder."""

import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path


def index_existing(db, root, fmt):
    """Import embedded Spotify IDs from files saved by earlier releases."""
    db.execute("CREATE TABLE IF NOT EXISTS indexed (format TEXT PRIMARY KEY)")
    if db.execute("SELECT 1 FROM indexed WHERE format=?", (fmt,)).fetchone():
        return
    import mutagen

    with db:
        for path in root.glob("*." + fmt):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                audio = mutagen.File(path)
                if not audio or not audio.tags or audio.info.length <= 0:
                    continue
                tag = audio.tags.get("WOAS") or audio.tags.get("woas") or audio.tags.get("----:spotdl:WOAS")
                if isinstance(tag, list):
                    tag = tag[0] if tag else ""
                url = tag.decode("utf8") if isinstance(tag, bytes) else str(tag)
                match = re.fullmatch(r"https://open\.spotify\.com/track/([a-zA-Z0-9]{22})", url)
                if match:
                    stat = path.stat()
                    db.execute("INSERT OR IGNORE INTO tracks VALUES (?,?,?,?,?)",
                               (match[1], fmt, path.name, stat.st_size, stat.st_mtime_ns))
            except (mutagen.MutagenError, ValueError, OSError, AttributeError):
                continue
        db.execute("INSERT OR IGNORE INTO indexed VALUES (?)", (fmt,))


def checkpoint(song_id, fmt, completed=None):
    library = os.environ.get("SPOTDL_DESKTOP_LIBRARY")
    if not library or not song_id:
        return None
    root = Path(library).resolve()
    with closing(sqlite3.connect(root / ".tracks.sqlite3", timeout=10)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS tracks (
            id TEXT, format TEXT, filename TEXT, size INTEGER, modified INTEGER,
            PRIMARY KEY(id, format))""")
        index_existing(db, root, fmt)
        if completed is not None:
            path = Path(completed).resolve()
            if path.parent == root and path.suffix.lower() == "." + fmt and path.is_file():
                stat = path.stat()
                if stat.st_size:
                    db.execute("INSERT OR REPLACE INTO tracks VALUES (?,?,?,?,?)",
                               (song_id, fmt, path.name, stat.st_size, stat.st_mtime_ns))
                    db.commit()
            return None
        row = db.execute("SELECT filename,size,modified FROM tracks WHERE id=? AND format=?",
                         (song_id, fmt)).fetchone()
        if row:
            path = (root / row[0]).resolve()
            if path.parent == root and path.suffix.lower() == "." + fmt and path.is_file():
                stat = path.stat()
                if stat.st_size and (stat.st_size, stat.st_mtime_ns) == row[1:]:
                    return path
    return None
