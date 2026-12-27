"""python -m engine [open | serve | stop | url]"""

import sys
import webbrowser

from engine import client, server


def main() -> None:
    what = sys.argv[1] if len(sys.argv) > 1 else "open"
    if what == "serve":
        server.serve()
    elif what == "open":
        address = client.url()
        print(address)
        webbrowser.open(address)
    elif what == "url":
        print(client.url())
    elif what == "stop":
        print("stopped" if client.stop() else "the engine is not running")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
