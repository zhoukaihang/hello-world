"""Entry point for the self-contained Mac application."""

import os
from pathlib import Path
import subprocess
import sys
import threading

PLAYER = Path(__file__).resolve().parent
RESOURCES = PLAYER.parent
sys.path[:0] = [str(PLAYER), str(RESOURCES / "bridge")]
os.environ["SSL_CERT_FILE"] = str(RESOURCES / "runtime" / "cacert.pem")
os.environ["PATH"] = str(RESOURCES.parent / "Helpers") + ":/usr/bin:/bin"

from server import Cadence, ThreadingHTTPServer  # noqa: E402


def alert(message):
    subprocess.run(
        ["/usr/bin/osascript", "-e", 'display alert "Cadence" message "' + message + '"'],
        check=False,
    )


def main():
    # The port is part of the origin WebKit uses for the library and offline audio.
    try:
        server = ThreadingHTTPServer(("127.0.0.1", 47821), Cadence)
    except OSError:
        alert("Cadence needs local port 47821. Close any other copy and try again.")
        return
    with server:
        origin = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            from mac_window import show_window

            show_window(origin)
        except Exception:
            # Keep playback available if the system WebKit or Cocoa bridge fails.
            import traceback

            traceback.print_exc()
            subprocess.run(["/usr/bin/open", origin], check=False)
            alert("Cadence opened in your browser. Keep this dialog open while listening. Click OK to quit.")
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
