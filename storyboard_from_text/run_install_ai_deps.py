# SPDX-License-Identifier: GPL-3.0-or-later
"""
Run this script from Blender to install AI dependencies when you can't find the
"Install AI dependencies" button in the UI.

In Blender:
  1. Switch to the "Scripting" workspace (top tab).
  2. Click "Open" and open this file (run_install_ai_deps.py from the addon folder),
     OR paste this entire script into a new text buffer.
  3. Click "Run Script" (or press Alt+P).
  4. Check the Info area at the top for success or error messages.

No menus or panels required.
"""

import os
import subprocess
import sys

# Run inside Blender
import bpy

ADDON_ID = "storyboard_from_text"


def _get_blender_python_path():
    """Same logic as addon: find Blender's bundled Python."""
    path = getattr(bpy.app, "binary_path_python", None)
    if path:
        return os.path.normpath(str(path))
    path = getattr(sys, "executable", None)
    if path:
        path = os.path.normpath(str(path))
        if "python" in os.path.basename(path).lower() and os.path.isfile(path):
            return path
    blob = getattr(bpy.app, "binary_path", None) or getattr(sys, "executable", None)
    if not blob:
        return None
    blob = str(blob).strip()
    if not blob:
        return None
    base = os.path.dirname(os.path.normpath(blob))
    ext = ".exe" if sys.platform == "win32" else ""
    for rel in ("python/bin/python", "5.0/python/bin/python", "4.2/python/bin/python", "4.0/python/bin/python"):
        candidate = os.path.join(base, rel) + ext
        if os.path.isfile(candidate):
            return candidate
    return None


def main():
    # 1. Check addon is enabled
    if ADDON_ID not in bpy.context.preferences.addons:
        print("ERROR: Storyboard from Text addon is not enabled. Enable it in Edit → Preferences → Add-ons first.")
        return

    # 2. Get Blender's Python executable
    py_exec = _get_blender_python_path()
    if not py_exec:
        print("ERROR: Could not find Blender's Python. Run setup_ai_venv.bat and set 'Python for AI images' in addon preferences.")
        return

    # 3. Get addon path (where requirements-external.txt lives)
    addon_module = bpy.context.preferences.addons[ADDON_ID].module
    if hasattr(addon_module, "__file__"):
        addon_dir = os.path.dirname(addon_module.__file__)
    else:
        print("ERROR: Could not find addon folder. Open this script from the addon folder.")
        return

    req_path = os.path.join(addon_dir, "requirements-external.txt")
    if not os.path.isfile(req_path):
        print("ERROR: Requirements file not found at", req_path)
        return

    print("Installing AI dependencies (this may take several minutes)...")
    print("Python:", py_exec)
    print("Requirements:", req_path)

    try:
        result = subprocess.run(
            [py_exec, "-m", "pip", "install", "-r", req_path],
            capture_output=True,
            text=True,
            timeout=600,
        )
    except subprocess.TimeoutExpired:
        print("ERROR: Install timed out.")
        return
    except Exception as e:
        print("ERROR:", e)
        return

    if result.returncode != 0:
        err = (result.stderr or result.stdout or "").strip()
        print("ERROR: pip install failed.")
        print(err[:500])
        return

    # 4. Set addon preference so Generate uses this Python
    prefs = bpy.context.preferences.addons[ADDON_ID].preferences
    prefs.external_python_path = py_exec
    print("SUCCESS: AI dependencies installed. Path set in addon preferences.")
    print("Restart Blender, then use Generate in the storyboard panel.")
    print("The Stable Diffusion model (default: v1-5) downloads automatically on first Generate.")


main()
