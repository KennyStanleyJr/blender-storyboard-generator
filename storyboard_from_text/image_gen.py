# SPDX-License-Identifier: GPL-3.0-or-later
"""
Generate B&W storyboard images from shot descriptions.

Phase 1: Placeholder images (solid gray with "Shot N" text).
Future: Local Stable Diffusion + post-processing.
"""

import os
from typing import List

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
            font = ImageFont.load_default()

        # Approximate text size
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x = (width - tw) // 2
        y = (height - th) // 2
        draw.text((x, y), text, fill=(0, 0, 0), font=font)

        # Convert to grayscale for B&W placeholder
        img_gray = img.convert("L")
        img_gray.save(path, "PNG")

    except ImportError:
        # No Pillow: create a gray rectangle PNG (pure Python)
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


def generate_images(
    shots: List[ShotDescriptor],
    output_dir: str,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
) -> List[str]:
    """
    Generate one image per shot. Returns list of file paths.

    Phase 1: Placeholder images only.
    """
    os.makedirs(output_dir, exist_ok=True)
    paths: List[str] = []

    for shot in shots:
        filename = f"storyboard_shot_{shot.index:03d}.png"
        path = os.path.join(output_dir, filename)
        _create_placeholder_image(path, shot, width, height)
        paths.append(path)

    return paths
