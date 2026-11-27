"""lunitiAI for Windows: starts lunitiAI on this computer and opens it in your browser.

lunitiAI only listens on 127.0.0.1 (this computer). Close this window to stop it.
"""
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

BANNER = r"""
  lunitiAI is running.

  Open it here:  {url}
  Your data:     {data}

  Keep this window open while you use lunitiAI.
  Close it to stop lunitiAI (schedules and folder watchers stop too).
"""


def _in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _is_lunitiai(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            return json.loads(r.read()).get("status") == "ok"
    except Exception:
        return False


def _open_when_ready(url: str) -> None:
    for _ in range(150):
        try:
            urllib.request.urlopen(f"{url}/api/health", timeout=1)
            if os.environ.get("LUNITI_NO_BROWSER") != "1":
                webbrowser.open(url)
            return
        except Exception:
            time.sleep(0.2)


def main() -> None:
    port = None
    for candidate in range(8100, 8111):
        if _in_use(candidate):
            if _is_lunitiai(candidate):                      # already running: just open it
                print(f"lunitiAI is already running at http://127.0.0.1:{candidate}")
                if os.environ.get("LUNITI_NO_BROWSER") != "1":
                    webbrowser.open(f"http://127.0.0.1:{candidate}")
                return
            continue
        port = candidate
        break
    if port is None:
        print("lunitiAI couldn't find a free port between 8100 and 8110. Close some programs and try again.")
        input("Press Enter to close.")
        return

    import uvicorn
    from agent import config
    from agent.main import app

    url = f"http://127.0.0.1:{port}"
    print(BANNER.format(url=url, data=config.data_dir()))
    threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                                    # show the problem instead of a vanishing window
        print(f"\nlunitiAI stopped because of an error: {e}")
        input("Press Enter to close.")
        sys.exit(1)
