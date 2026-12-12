#!/bin/sh
# delivery-gate launcher: system python3 if it is 3.8 or newer, otherwise the bundled one.
case "$0" in
  */*) HERE=${0%/*} ;;
  *)   HERE=. ;;
esac
HERE=$(cd -- "$HERE" && pwd)
if command -v python3 >/dev/null 2>&1 &&
   python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
  PY=python3
else
  PY="$HERE/python-linux/bin/python3"
fi
exec "$PY" "$HERE/cli/delivery_gate.py" "$@"
