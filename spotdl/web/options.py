"""
The options each download of the web UI can set, and their checks.
"""

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

from spotdl.types.options import DownloaderOptions
from spotdl.utils.arguments import create_parser
from spotdl.utils.web import (
    FOLDER_FILE_SETTINGS,
    SECRET_SETTINGS,
    app_state,
    setting_kind,
    validate_setting,
)

__all__ = ["WEB_OPTION_SECTIONS", "option_sections", "job_settings", "inside_folder"]

# The options each download can set in the web UI, grouped like on the page.
# Nothing that runs commands or reads files on the server, the files these
# options write always go inside the download's folder.
WEB_OPTION_SECTIONS = {
    "sources": [
        "audio_providers",
        "lyrics_providers",
        "genius_token",
        "search_query",
        "filter_results",
        "only_verified_results",
        "ytm_data",
    ],
    "audio": ["format", "bitrate", "threads", "sponsor_block"],
    "file_names": [
        "output",
        "overwrite",
        "restrict",
        "max_filename_length",
        "playlist_numbering",
        "playlist_retain_track_cover",
        "id3_separator",
    ],
    "lyrics_metadata": ["generate_lrc", "skip_album_art", "fetch_albums"],
    "filters": ["skip_explicit", "album_type", "ignore_albums"],
    "existing_files": [
        "detect_formats",
        "scan_for_songs",
        "create_skip_file",
        "respect_skip_file",
    ],
    "extra_files": ["m3u", "archive", "save_file", "save_errors", "add_unavailable"],
}

WEB_OPTION_KEYS = [key for keys in WEB_OPTION_SECTIONS.values() for key in keys]


def relative_output(template: str) -> str:
    """
    Drop the folder part of an absolute output template, downloads from the
    web UI choose their own folder.

    ### Arguments
    - template: The output template.

    ### Returns
    - returns the template, relative to the download folder.
    """

    if not Path(template).is_absolute():
        return template

    prefix = template.split("{", 1)[0]
    folder = prefix if prefix.endswith(("/", os.sep)) else os.path.dirname(prefix)

    return template[len(folder) :].lstrip("/" + os.sep)


def option_sections() -> List[Tuple[str, List[Dict[str, Any]]]]:
    """
    Get the options a download can set, grouped in sections, with their
    defaults from the server's settings.

    ### Returns
    - returns a list of (section id, fields), ids are keys in the language files.
    """

    actions = {
        action.dest: action
        for action in create_parser()._actions  # pylint: disable=protected-access
    }
    defaults: Dict[str, Any] = dict(app_state.downloader_settings)
    defaults["output"] = relative_output(defaults["output"])
    for key in SECRET_SETTINGS:
        defaults[key] = None

    return [
        (
            section,
            [
                {
                    "key": key,
                    "kind": setting_kind(actions[key]),
                    "choices": list(actions[key].choices or []),
                    "default": defaults.get(key),
                    "flag": actions[key].option_strings[-1],
                    "const": actions[key].const,
                    "help": " ".join(str(actions[key].help).split()),
                    "secret": key in SECRET_SETTINGS,
                }
                for key in keys
            ],
        )
        for section, keys in WEB_OPTION_SECTIONS.items()
    ]


def job_settings(sent: Any) -> DownloaderOptions:
    """
    Get the settings of a download, the server's settings with the changes
    sent by the client.

    ### Arguments
    - sent: The settings sent by the client.

    ### Returns
    - returns the download's settings.

    ### Errors
    - ValueError: if a setting can't be changed or has an invalid value.
    """

    if not isinstance(sent, dict):
        raise ValueError("Settings must be an object")

    actions = {
        action.dest: action
        for action in create_parser()._actions  # pylint: disable=protected-access
    }

    settings: Dict[str, Any] = dict(app_state.downloader_settings)
    settings["output"] = relative_output(settings["output"])
    for key, value in sent.items():
        if key not in WEB_OPTION_KEYS:
            raise ValueError("error.not_allowed", {"option": key})

        if key in SECRET_SETTINGS and not value:
            continue

        error = validate_setting(key, value, actions[key])
        if error is not None:
            raise ValueError(error)

        if (
            key in FOLDER_FILE_SETTINGS
            and value
            and not (inside_folder(value) and plain_file_name(key, value))
        ):
            raise ValueError("error.inside_folder", {"option": key})

        settings[key] = value

    if not inside_folder(settings["output"] or ""):
        raise ValueError("error.inside_folder", {"option": "output"})

    return DownloaderOptions(**settings)  # type: ignore


def inside_folder(name: str) -> bool:
    """
    Check that a file name stays inside the folder it is joined to.

    ### Arguments
    - name: The file name, it can have folders.

    ### Returns
    - returns True if the name is relative and has no ".." parts.
    """

    path = Path(name)

    return bool(path.name) and not (
        path.is_absolute() or path.drive or ".." in path.parts
    )


def plain_file_name(key: str, name: str) -> bool:
    """
    Check that a file setting has no placeholders, besides `{list}` or
    `{list[N]}` in the m3u file name, so a client can't use format specs.

    ### Arguments
    - key: The setting.
    - name: Its value.
    """

    if key == "m3u":
        name = str(Path(name).parent) + re.sub(
            r"\{list(\[\d+\])?\}", "", Path(name).name
        )

    return "{" not in name and "}" not in name
