# Storyboard from Text — Blender Addon

A Blender addon that generates a storyboard from text descriptions. Type or paste scene/shot descriptions, and the addon creates B&W panels with cameras — integrating with Blender's built-in Storyboarding workflow when available.

**Requirements:** Blender 4.0+. For AI-generated images: Replicate API (cloud) or local Stable Diffusion; otherwise gray placeholder panels.

## Features

- **Text input:** One line or paragraph per shot; supports `---` separator and formats like `1. Description` or `SHOT 1: Description`
- **Images:** AI-generated B&W storyboard images via **Replicate API** (cloud, recommended), **local Stable Diffusion**, or gray placeholder panels
- **Layout:** One scene per shot with VSE strips (when using Storyboarding template), or a single-scene grid fallback
- **Clean naming:** Scenes, cameras, and planes follow `Shot_01`, `Storyboard_Cam_01`, etc.

## Installation

1. **Clone or download** this repository (e.g. `git clone <repo-url>` or Download ZIP from GitHub).
2. In Blender: **Edit → Preferences → Add-ons**.
3. Click **Install…** and select the **`storyboard_from_text`** folder (or a zip of that folder — the zip must contain the folder, not just the files inside it).
4. Enable **Storyboard from Text** in the list.

For **detailed install steps, Replicate vs local SD, and troubleshooting** (API errors, “Failed to load model”, where the UI appears), see **[storyboard_from_text/INSTALL.txt](storyboard_from_text/INSTALL.txt)**.

## Usage

1. Open the **3D View** sidebar (press `N` if hidden)
2. Switch to the **Storyboard** tab
3. Enter or paste your scene description (one shot per line)
4. Click **Generate**
5. If you started from **File → New → Storyboarding**, the addon creates scenes and adds them to the Video Sequence Editor. Otherwise, it creates a grid layout in the current scene.

### Example Input

```
Wide shot of a forest clearing.
Character walks into frame from the left.
Close-up of character's face, worried expression.
Camera pans to show the empty cabin behind them.
```

Or:

```
1. Wide – Forest clearing, morning.
2. Medium – Character enters from left.
3. Close-up – Character's face, worried.
4. Pan – Reveal empty cabin behind.
```

## AI image generation (B&W storyboard panels)

Three options: **Replicate API** (cloud, no install), **local Stable Diffusion** (one-click or venv), or **placeholder** (gray panels).

### Option 0 — Replicate API (cloud, recommended)

No local GPU or large downloads. Pay per image (typically a few cents per shot with Flux Schnell).

1. Get an API token at **https://replicate.com/account/api-tokens**
2. In Blender: **Edit → Preferences → Add-ons** → **Storyboard from Text** → set **Image source** to **Replicate API (cloud)**
3. Paste your token into **Replicate API token**. Leave **Replicate model** as `black-forest-labs/flux-schnell` (or use `stability-ai/sdxl` for more detail).
4. Click **Generate** as usual. Images are created in the cloud and converted to B&W storyboard style.

### Option A — Local Stable Diffusion (one-click inside Blender)

1. In Blender: **Edit → Preferences → Add-ons**
2. Find **Storyboard from Text** and expand it (click the arrow).
3. Under **AI storyboard images**, click **Install AI dependencies (into Blender's Python)**.
4. Wait for the install to finish (several minutes; it installs PyTorch and diffusers).
5. **Restart Blender**, then use **Generate** as usual. The first time you generate, the Stable Diffusion model (~4 GB) will download; after that you get B&W storyboard images.

The addon sets the **Python for AI images** path for you. If the install fails (e.g. Blender’s Python is incompatible with PyTorch on your system), use Option B.

### Option B — Run a setup script outside Blender (venv)

If Option A fails or you prefer a separate Python:

1. **Outside Blender**, in a terminal, go to the project folder and run:
   - **Windows:** double‑click `setup_ai_venv.bat` or run it from Command Prompt.
   - **Mac/Linux:** `chmod +x setup_ai_venv.sh && ./setup_ai_venv.sh`
2. The script creates a `.venv` folder and installs dependencies, then **prints a path**.
3. In Blender: **Edit → Preferences → Add-ons** → **Storyboard from Text** → set **Python for AI images** to that path (e.g. `C:\...\blender-storyboard-generator\.venv\Scripts\python.exe`).
4. Use **Generate** in Blender. The addon will call that Python to create the images (no need to run anything else yourself).

### Summary

| Option | You do | Addon does |
|--------|--------|------------|
| **Replicate API** | Set Image source to Replicate, add API token in prefs | Cloud API per shot, then B&W post-process |
| Option A (local) | Click “Install AI dependencies” in prefs, restart Blender | Uses Blender’s Python to generate images when you click Generate |
| Option B (venv) | Run `setup_ai_venv.bat` / `.sh` once, paste path in prefs | When you click Generate, runs that Python in the background and loads the images |
| Placeholder | Leave Replicate token empty and don't set Python path | Gray "Shot N" panels only |

**Replicate API** needs only a token (no local install). If **Image source** is Local SD but **Python for AI images** is empty or invalid, the addon uses **gray placeholder** panels.  
**Local SD requirements:** ~4–6 GB VRAM (or CPU, slower). See `requirements-external.txt`.

## Optional: Pillow for placeholders (no AI)

When not using AI, the addon can still draw “Shot N” on gray placeholders if Pillow is available in Blender’s Python:

```bash
# Example: Blender’s Python on Windows
& "C:\Program Files\Blender Foundation\Blender 4.2\4.2\python\bin\python.exe" -m pip install Pillow
```

## Project Structure

```
blender-storyboard-generator/
  storyboard_from_text/      # Addon package (install this folder or zip it)
    __init__.py              # Addon entry
    ui.py                    # Panel and operators
    parser.py                # Text → shot descriptors
    image_gen.py             # Placeholder + Replicate + external SD bridge
    standalone_image_gen.py  # Run by external Python: SD + B&W post-process
    layout.py                # Blender layout: planes, cameras, VSE
    run_install_ai_deps.py   # Install AI deps into Blender's Python (Scripting workspace)
    INSTALL.txt              # Detailed install & troubleshooting
    requirements-external.txt
  SPEC.md                    # Full specification
  README.md                  # This file
  LICENSE                    # GPL-3.0-or-later
  setup_ai_venv.bat / .sh    # Create venv for local Stable Diffusion
  requirements-external.txt # Python deps for local SD
```

## Requirements

- **Blender 4.0+** (4.2 LTS or 5.x recommended).
- For AI images: **Replicate API** (token only) or **local Python** with `torch`, `diffusers`, `transformers`, `accelerate`, `Pillow` (see [storyboard_from_text/INSTALL.txt](storyboard_from_text/INSTALL.txt) and [requirements-external.txt](requirements-external.txt)). Otherwise the addon uses gray placeholder panels.

## Documentation

- **[SPEC.md](SPEC.md)** — Full specification, workflow, technical notes, roadmap.
- **[storyboard_from_text/INSTALL.txt](storyboard_from_text/INSTALL.txt)** — Install options (Replicate, local SD, venv), troubleshooting, Replicate errors, “Failed to load model”.

## Roadmap

See [SPEC.md](SPEC.md). Phases 0–3 done (parser, layout, B&W generation, UI). Upcoming: shot labels, more preferences, export.

## License

[GPL-3.0-or-later](LICENSE)
