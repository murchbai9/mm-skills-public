#!/bin/zsh
set -eu
umask 077
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
dir="${0:A:h}"
exec "$dir/.venv/bin/python" -B "$dir/transcribe.py" --out "$HOME/Documents/Transcripts" "$@"
