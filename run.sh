#!/bin/sh
# Starts CV Screening by Shreshta on macOS or Linux:  sh run.sh
# The first run creates a private Python environment in .venv and installs
# what the app needs.
cd "$(dirname "$0")" || exit 1
PORT="${CV_PORT:-8000}"
PY=python3
command -v python3 >/dev/null 2>&1 || PY=python

if [ ! -f .venv/.installed ]; then
  echo "First run: setting up. This needs an internet connection and takes a few minutes."
  if ! "$PY" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null; then
    echo "Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/ and run this again."
    exit 1
  fi
  "$PY" -m venv .venv || exit 1
  .venv/bin/python -m pip install --upgrade pip
  if ! .venv/bin/python -m pip install -r requirements.txt; then
    echo "The install did not finish. Check the internet connection and run this again."
    exit 1
  fi
  touch .venv/.installed
fi

echo
echo "CV Screening by Shreshta is starting at http://localhost:$PORT"
echo "The very first start also downloads a small language model (about 70 MB)."
echo "Keep this window open while you use the app. Press Ctrl+C to stop."
echo
if [ -z "$CV_NO_BROWSER" ]; then
  ( sleep 5
    if command -v open >/dev/null 2>&1; then open "http://localhost:$PORT"
    elif command -v xdg-open >/dev/null 2>&1; then xdg-open "http://localhost:$PORT"
    fi ) >/dev/null 2>&1 &
fi
exec .venv/bin/python -m uvicorn app.main:app --port "$PORT"
