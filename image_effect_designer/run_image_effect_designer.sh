#!/bin/sh
here=$(dirname "$(realpath "$0")")
python="$here/../venv/bin/python"
if [ ! -x "$python" ]; then
    python=python3
fi
exec "$python" "$here/image_effect_designer.py" "$@"
