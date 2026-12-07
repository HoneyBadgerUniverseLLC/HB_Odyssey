#!/bin/sh
# Thin wrapper around `hb620lx.py setup` so the pinned upstream can be fetched
# and built with one command on macOS, Linux and MSYS2.  The work is done in
# Python, which is already required by the ROM validator and the tests.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if ! command -v python3 >/dev/null 2>&1; then
    echo "setup.sh: python3 is required" >&2
    exit 1
fi
exec python3 "$here/hb620lx.py" setup "$@"
