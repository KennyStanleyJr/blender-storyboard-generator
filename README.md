# Storyboard from Text — Blender Addon

A Blender addon that generates a storyboard from text descriptions. Type or paste scene/shot descriptions, and the addon creates B&W panels with cameras — integrating with Blender's built-in Storyboarding workflow when available.

## Features

- **Text input:** One line or paragraph per shot; supports `---` separator and formats like `1. Description` or `SHOT 1: Description`
- **Placeholder images (Phase 1):** Each shot gets a placeholder panel; future versions will use local B&W image generation
- **Layout:** One scene per shot with VSE strips (when using Storyboarding template), or a single-scene grid fallback
- **Clean naming:** Scenes, cameras, and planes follow `Shot_01`, `Storyboard_Cam_01`, etc.

## Installation

1. Download or clone this repository
2. In Blender: **Edit → Preferences → Add-ons**
3. Click **Install…** and select the `storyboard_from_text` folder (or a zip of it)
4. Enable **Storyboard from Text** in the list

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

## Optional: Pillow for Placeholders

The addon works without extra dependencies. For nicer placeholder images (gray with "Shot N" text), install Pillow in Blender's Python:

```bash
# Find Blender's Python (example for Windows)
& "C:\Program Files\Blender Foundation\Blender 4.2\4.2\python\bin\python.exe" -m pip install Pillow
```

(Adjust the path for your Blender version and OS.)

## Project Structure

```
blender-storyboard-script/
  storyboard_from_text/   # Addon package
    __init__.py           # Addon entry
    ui.py                 # Panel and operators
    parser.py             # Text → shot descriptors
    image_gen.py          # Placeholder (and future B&W) images
    layout.py             # Blender layout: planes, cameras, VSE
  SPEC.md                 # Full specification
  README.md               # This file
```

## Requirements

- Blender 4.0+
- No external dependencies required (Pillow optional for better placeholders)

## Roadmap

See [SPEC.md](SPEC.md) for the full specification and phases. Upcoming:

- Phase 2: Local B&W image generation (Stable Diffusion + post-processing)
- Phase 4: Shot labels
- Phase 7: Preferences, load/save description

## License

GPL-3.0-or-later
