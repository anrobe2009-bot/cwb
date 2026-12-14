#!/bin/bash
# Startet CWB unter Linux (Python-Umgebung .venv im Projektordner).
cd "$(dirname "$(readlink -f "$0")")" || exit 1
exec .venv/bin/python -m core.fenster "$@"
