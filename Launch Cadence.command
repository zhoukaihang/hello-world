#!/bin/bash
# Finder opens this script in Terminal, often with the home folder as its cwd.
cd "$(dirname "$0")" || exit 1
if [[ ! -f server.py ]]; then
    echo "Keep Launch Cadence.command in the extracted Cadence folder beside server.py."
    exit 1
fi

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
url=http://127.0.0.1:8000
entry="$url"
if [[ "$1" =~ ^[A-Za-z0-9_-]{2,128}$ ]]; then
    entry="$url/#playlist=$1"
fi
cadence_ready() {
    [[ "$(curl --noproxy '*' -fs --max-time 1 "$url/api/status")" == '{"cadence": true}' ]]
}

if cadence_ready; then
    echo "Cadence is already running at $url"
    open "$entry"
    exit $?
fi

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    echo "Install Python 3.11 or newer from https://www.python.org/downloads/macos/"
    echo "Then open Launch Cadence.command again."
    exit 1
fi
if ! command -v ffmpeg >/dev/null; then
    echo "For audio conversion from links, install FFmpeg 7 or newer."
    echo "If you have Homebrew, run brew install ffmpeg in a separate Terminal window."
fi

echo "Keep this Terminal window open while listening. Press Control-C here to stop Cadence."
(
    for attempt in {1..50}; do
        if cadence_ready; then
            open "$entry" || echo "Open $entry in your browser."
            exit
        fi
        sleep 0.2
    done
    echo "Cadence did not start. Check the messages above and make sure port 8000 is free."
) &
exec python3 server.py
