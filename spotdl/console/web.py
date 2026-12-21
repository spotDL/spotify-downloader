"""
Web module for the console.
"""

import asyncio
import logging
import shutil
import ssl
import sys
import threading
import webbrowser
from pathlib import Path

from flask import Flask, request

from spotdl._version import __version__
from spotdl.types.options import DownloaderOptions, WebOptions
from spotdl.utils.config import get_spotdl_path, get_web_ui_path
from spotdl.utils.spotify import fetch_query_hashes
from spotdl.utils.web import app_state, fix_mime_types
from spotdl.web import routes

__all__ = ["web"]

logger = logging.getLogger(__name__)


def create_app(web_settings: WebOptions) -> Flask:
    """
    Create the Flask app with the web UI pages and the API.

    ### Arguments
    - web_settings: Web server settings.

    ### Returns
    - returns the Flask app.
    """

    app = Flask(
        __name__,
        static_folder=get_web_ui_path() / "assets",
        static_url_path="/assets",
        template_folder=Path(__file__).parent.parent / "web" / "components",
    )
    # Templates end in .j2, which Flask doesn't escape by default
    app.jinja_env.autoescape = True
    app.jinja_env.globals["__version__"] = __version__
    app.register_blueprint(routes.router)

    # The web UI's own address, on the port the server runs on, and the extra
    # origins the user allowed
    allowed_origins = [
        f"{scheme}://{host}:{web_settings.get('port', 8800)}"
        for scheme in ("http", "https")
        for host in ("localhost", "127.0.0.1")
    ] + (web_settings["allowed_origins"] or [])

    @app.after_request
    def add_cors_headers(response):
        origin = request.headers.get("Origin")
        if origin in allowed_origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Access-Control-Allow-Methods"] = "*"
            response.headers["Access-Control-Allow-Headers"] = request.headers.get(
                "Access-Control-Request-Headers", "*"
            )

        return response

    return app


def web(web_settings: WebOptions, downloader_settings: DownloaderOptions):
    """
    Run the web server.

    ### Arguments
    - web_settings: Web server settings.
    - downloader_settings: Downloader settings.
    """

    # Apply the fix for mime types
    fix_mime_types()

    # Set up the app loggers
    spotipy_logger = logging.getLogger("spotipy")
    spotipy_logger.setLevel(logging.NOTSET)

    # Initialize the web server settings
    app_state.web_settings = web_settings
    app_state.logger = logging.getLogger("werkzeug")
    app_state.downloader_settings = downloader_settings

    # Downloads run on this event loop, in its own thread
    app_state.loop = (
        asyncio.new_event_loop()
        if sys.platform != "win32"
        else asyncio.ProactorEventLoop()  # type: ignore
    )
    threading.Thread(target=app_state.loop.run_forever, daemon=True).start()

    downloader_settings["simple_tui"] = True

    app = create_app(web_settings)

    # Searches and links need Spotify's query hashes, get them before anyone asks
    threading.Thread(target=fetch_query_hashes, daemon=True).start()

    protocol = "http"
    ssl_context = None
    if web_settings["enable_tls"]:
        logger.info("Enabeling TLS")
        protocol = "https"
        ssl_context = ssl.create_default_context(
            ssl.Purpose.CLIENT_AUTH, cafile=web_settings["ca_file"]
        )
        ssl_context.load_cert_chain(
            web_settings["cert_file"], web_settings["key_file"]  # type: ignore
        )

    # Open the web browser
    webbrowser.open(f"{protocol}://{web_settings['host']}:{web_settings['port']}/")

    if not web_settings["web_use_output_dir"]:
        logger.info(
            "Files are stored in temporary directory "
            "and will be deleted after the program exits "
            "to save them to current directory permanently "
            "enable the `web_use_output_dir` option "
        )
    else:
        logger.info(
            "Files are stored in current directory "
            "to save them to temporary directory "
            "disable the `web_use_output_dir` option "
        )

    logger.info("Starting web server \n")

    # Start the web server
    try:
        app.run(
            host=web_settings["host"],
            port=web_settings["port"],
            threaded=True,
            ssl_context=ssl_context,
        )
    finally:
        app_state.loop.call_soon_threadsafe(app_state.loop.stop)
        if not web_settings["keep_sessions"] and not web_settings["web_use_output_dir"]:
            sessions_dir = Path(get_spotdl_path() / "web/sessions")
            logger.info("Removing sessions directories")
            if sessions_dir.exists():
                shutil.rmtree(sessions_dir)
