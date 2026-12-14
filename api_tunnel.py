"""Start a Pinggy HTTPS tunnel pointing to the local Qwen API proxy."""

import os
from pathlib import Path
import pinggy

from qwen_api_proxy import API_KEY, DEFAULT_MODEL

BASE_DIR = Path(__file__).resolve().parent
PORT = int(os.environ.get("API_PORT", "8000"))
INFO_FILE = BASE_DIR / "api_info.txt"


def main() -> None:
    tunnel = pinggy.start_tunnel(
        forwardto=f"127.0.0.1:{PORT}",
        type="http",
        httpsonly=True,
        autoreconnect=True,
    )
    https_url = next((u for u in tunnel.urls if u.startswith("https://")), tunnel.urls[0])
    INFO_FILE.write_text(
        f"URL={https_url}\nAPI_KEY={API_KEY}\nMODEL={DEFAULT_MODEL}\n",
        encoding="utf-8",
    )
    tunnel.wait()


if __name__ == "__main__":
    main()
