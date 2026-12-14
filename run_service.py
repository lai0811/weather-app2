"""Start the local service and open the browser only after it is ready."""
import argparse
import json
import threading
import time
import urllib.error
import urllib.request
import webbrowser

import uvicorn


def open_when_ready(port):
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as response:
                if response.status == 200 and json.load(response).get("service") == "WashWell":
                    webbrowser.open(f"http://localhost:{port}")
                    return
        except (OSError, urllib.error.URLError, ValueError):
            pass
        time.sleep(0.5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()
    threading.Thread(target=open_when_ready, args=(args.port,), daemon=True).start()
    uvicorn.run("service:app", host="127.0.0.1", port=args.port)
