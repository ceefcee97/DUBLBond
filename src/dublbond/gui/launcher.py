"""Launch the installed offline application on a loopback-only socket."""

import multiprocessing
import os
import socket
import webbrowser
from pathlib import Path
from threading import Timer

import uvicorn

from .server import create_app


def serve(*, port: int = 0, open_browser: bool = True) -> None:
    """Start the packaged GUI using a loopback socket chosen before server setup."""
    multiprocessing.freeze_support()
    assets_override = os.environ.get("DUBLBOND_DEV_ASSETS")
    assets = Path(assets_override) if assets_override else Path(__file__).parent / "static"
    if not (assets / "index.html").is_file():
        raise ValueError(
            "GUI assets are missing from this install. Build the frontend bundle first."
        )
    data = os.environ.get("DUBLBOND_GUI_DATA")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", port))
        bound = listener.getsockname()[1]
        service = create_app(port=bound, assets=assets, data_directory=Path(data) if data else None)
        url = f"http://127.0.0.1:{bound}"
        print(url, flush=True)
        if open_browser:
            launch = Timer(0.6, webbrowser.open, args=(url,))
            launch.daemon = True
            launch.start()
        server = uvicorn.Server(uvicorn.Config(service, access_log=False, log_level="warning"))
        server.run(sockets=[listener])
