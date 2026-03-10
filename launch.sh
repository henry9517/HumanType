#!/bin/bash
# HumanType launcher — installs deps if needed, then runs the app.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Ensure pynput is available for whichever python3 we'll use
if ! python3 -c "from pynput.keyboard import Key, Controller" 2>/dev/null; then
    echo "Installing pynput…"
    python3 -m pip install pynput --user --quiet 2>/dev/null \
        || pip3 install pynput --user --quiet \
        || echo "Warning: could not install pynput automatically. Run: pip3 install pynput"
fi

python3 "$SCRIPT_DIR/humantype.py"
