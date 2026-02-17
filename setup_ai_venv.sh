#!/bin/sh
# Create a venv and install AI dependencies. Then set "Python for AI images"
# in Blender addon preferences to the path printed at the end.
set -e
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
fi

echo "Installing torch, diffusers, etc. (this may take several minutes)..."
. .venv/bin/activate
pip install -r requirements-external.txt

PY_PATH="$(pwd)/.venv/bin/python"
echo ""
echo "Done. In Blender:"
echo "  1. Edit → Preferences → Add-ons → Storyboard from Text"
echo "  2. Set 'Python for AI images' to:"
echo ""
echo "  $PY_PATH"
echo ""
