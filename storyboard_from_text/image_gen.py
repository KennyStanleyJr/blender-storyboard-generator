# SPDX-License-Identifier: GPL-3.0-or-later
"""
Generate B&W storyboard images from shot descriptions.

- If external Python path is set: run standalone_image_gen.py (Stable Diffusion + B&W post-process).
- Else: placeholder images (gray with "Shot N" or plain gray PNG).
"""

import json
import os
import subprocess
import tempfile
from typing import List, Optional

from .parser import ShotDescriptor


# Default dimensions (16:9)
DEFAULT_WIDTH = 512
DEFAULT_HEIGHT = 288


def _create_placeholder_image(path: str, shot: ShotDescriptor, width: int, height: int) -> None:
    """
    Create a simple placeholder image using Pillow if available,
    otherwise create a minimal PNG manually.
    """
    try:
        from PIL import Image
        from PIL import ImageDraw
        from PIL import ImageFont

        img = Image.new("RGB", (width, height), color=(180, 180, 180))
        draw = ImageDraw.Draw(img)

        # Draw "Shot N" text in center
        text = f"Shot {shot.label}"
        try:
            font = ImageFont.truetype("arial.ttf", 32)
        except OSError:
            try:
                # Windows: try common font path
                font = ImageFont.truetype("C:\\Windows\\Fonts\\arial.ttf", 32)
            except OSError:
                font = ImageFont.load_default()

        # Text size: Pillow 8+ has textbbox, older has textsize
        if hasattr(draw, "textbbox"):
            bbox = draw.textbbox((0, 0), text, font=font)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
        else:
            tw, th = draw.textsize(text, font=font)
        x = (width - tw) // 2
        y = (height - th) // 2
        draw.text((x, y), text, fill=(0, 0, 0), font=font)

        # Convert to grayscale for B&W placeholder
        img_gray = img.convert("L")
        img_gray.save(path, "PNG")

    except Exception:
        # No Pillow, old API, or any error: create a gray rectangle PNG (pure Python)
        _write_gray_png(path, width, height, 180)


def _write_gray_png(path: str, width: int, height: int, gray: int) -> None:
    """Write a simple grayscale PNG using stdlib only (no Pillow)."""
    import zlib
    import struct

    # Grayscale PNG: 8-bit, type 0
    raw = bytes([gray] * (width * height))

    def png_chunk(tag: bytes, data: bytes) -> bytes:
        chunk = tag + data
        return struct.pack("!I", len(data)) + chunk + struct.pack("!I", 0xFFFFFFFF & zlib.crc32(chunk))

    # Flip rows (PNG is top-down)
    raw_rows = b"".join(raw[i * width : (i + 1) * width] for i in range(height - 1, -1, -1))
    compressed = zlib.compress(raw_rows, 9)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(png_chunk(b"IHDR", struct.pack("!2I5B", width, height, 8, 0, 0, 0, 0)))
        f.write(png_chunk(b"IDAT", compressed))
        f.write(png_chunk(b"IEND", b""))


def run_external_ai_generation(
    shots: List[ShotDescriptor],
    output_dir: str,
    python_exe: str,
    script_path: str,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    model_id: str = "runwayml/stable-diffusion-v1-5",
) -> List[str]:
    """
    Run the standalone AI image generator (Stable Diffusion + B&W post-process).
    Returns list of image paths on success. Raises RuntimeError on failure.
    """
    os.makedirs(output_dir, exist_ok=True)
    payload = {
        "output_dir": os.path.abspath(output_dir),
        "shots": [
            {"index": s.index, "label": s.label, "description": s.description}
            for s in shots
        ],
        "width": width,
        "height": height,
        "model_id": model_id,
    }
    json_path = os.path.join(output_dir, "storyboard_gen_request.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=0)

    try:
        result = subprocess.run(
            [python_exe, script_path, json_path],
            capture_output=True,
            text=True,
            timeout=600,
            cwd=os.path.dirname(script_path) or None,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("AI image generation timed out (10 min). Try fewer shots or use placeholder.")
    except FileNotFoundError:
        raise RuntimeError(
            f"External Python not found: {python_exe}. Set the correct path in Edit → Preferences → Add-ons → Storyboard from Text."
        )
    except Exception as e:
        raise RuntimeError(f"Failed to run image generator: {e}")

    if result.returncode != 0:
        err = (result.stderr or result.stdout or "").strip() or "Unknown error"
        raise RuntimeError(f"AI image generation failed: {err}")

    paths = []
    for shot in shots:
        path = os.path.join(output_dir, f"storyboard_shot_{shot.index:03d}.png")
        if not os.path.isfile(path):
            raise RuntimeError(f"Generator did not produce expected file: {path}")
        paths.append(path)
    return paths


def generate_images(
    shots: List[ShotDescriptor],
    output_dir: str,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
) -> List[str]:
    """
    Generate one image per shot. Returns list of file paths.
    Uses placeholder images (no AI). Use run_external_ai_generation for AI.
    """
    os.makedirs(output_dir, exist_ok=True)
    paths: List[str] = []

    for shot in shots:
        filename = f"storyboard_shot_{shot.index:03d}.png"
        path = os.path.join(output_dir, filename)
        _create_placeholder_image(path, shot, width, height)
        paths.append(path)

    return paths
