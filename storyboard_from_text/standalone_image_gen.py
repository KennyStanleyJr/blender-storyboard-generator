# SPDX-License-Identifier: GPL-3.0-or-later
"""
Standalone script for AI-based B&W storyboard image generation.

Run with an external Python that has: torch, diffusers, transformers, accelerate, Pillow.
Usage: python standalone_image_gen.py <path_to_json>

JSON format:
  {
    "output_dir": "/path/to/output",
    "shots": [ {"index": 1, "label": "1", "description": "Wide shot of a forest" }, ... ],
    "full_text": "Optional full story text for character/env consistency",
    "width": 512,
    "height": 288,
    "model_id": "runwayml/stable-diffusion-v1-5",
    "bw_levels": 4
  }
  model_id: default v1-5; can use stabilityai/stable-diffusion-2-1 for more detail (more VRAM).
  bw_levels: 2 = pure B&W, 4 = black + grays + white (more detail, default).

Writes storyboard_shot_001.png, storyboard_shot_002.png, ... into output_dir.
Exits 0 on success, 1 on error (writes error to stderr).
"""

import json
import os
import sys
import traceback
from pathlib import Path

# Style suffix: B&W storyboard with more detail (less "minimal" for richer panels)
STYLE_SUFFIX = ", black and white line art, detailed storyboard sketch, clear composition, good shading, high contrast, no color"

CONTEXT_MAX_CHARS = 500


def _build_context_prefix(full_text: str) -> str:
    """Build condensed context from full story text for character/env consistency."""
    text = (full_text or "").strip().replace("\n", " ").replace("  ", " ")
    if not text:
        return ""
    if len(text) > CONTEXT_MAX_CHARS:
        text = text[:CONTEXT_MAX_CHARS].rsplit(" ", 1)[0] + " ..."
    return text


def post_process_bw(pil_image, threshold: int = 128, levels: int = 4):
    """Convert to B&W: grayscale then optional gray levels for more detail.
    levels=2: pure black/white (threshold). levels=4: black, 2 grays, white (preserves shading).
    """
    gray = pil_image.convert("L")
    if levels <= 2:
        bw = gray.point(lambda x: 255 if x > threshold else 0, mode="L")
        return bw
    # Multiple levels: preserve shading (e.g. 4 levels = black, 2 grays, white)
    step = 256 // levels
    def quantize(v):
        band = min(v // step, levels - 1)
        return int(band * 255 / (levels - 1)) if levels > 1 else 0
    return gray.point(quantize, mode="L")


def main():
    if len(sys.argv) != 2:
        print("Usage: python standalone_image_gen.py <path_to_json>", file=sys.stderr)
        sys.exit(1)

    json_path = Path(sys.argv[1])
    if not json_path.is_file():
        print(f"Not a file: {json_path}", file=sys.stderr)
        sys.exit(1)

    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"Failed to load JSON: {e}", file=sys.stderr)
        sys.exit(1)

    output_dir = data.get("output_dir")
    shots = data.get("shots", [])
    full_text = data.get("full_text", "") or ""
    width = int(data.get("width", 512))
    height = int(data.get("height", 288))
    model_id = data.get("model_id", "runwayml/stable-diffusion-v1-5")
    bw_levels = int(data.get("bw_levels", 4))  # 2 = pure B&W, 4 = black + grays + white (more detail)

    if not output_dir or not shots:
        print("JSON must contain 'output_dir' and non-empty 'shots'.", file=sys.stderr)
        sys.exit(1)

    os.makedirs(output_dir, exist_ok=True)

    try:
        from diffusers import DiffusionPipeline
        import torch
        from PIL import Image
    except ImportError as e:
        print(
            "Missing dependencies. Install: pip install torch diffusers transformers accelerate Pillow",
            file=sys.stderr,
        )
        print(str(e), file=sys.stderr)
        sys.exit(1)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        print("Running on CPU (slower). GPU recommended for faster generation.", file=sys.stderr)

    try:
        pipe = DiffusionPipeline.from_pretrained(model_id)
        pipe = pipe.to(device)
    except Exception as e:
        print(f"Failed to load model '{model_id}': {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        print(
            "\nTroubleshooting: Check internet connection and free disk space (~5 GB for first download). "
            "If the error persists, try a different model in Blender addon preferences, e.g. runwayml/stable-diffusion-v1-5",
            file=sys.stderr,
        )
        sys.exit(1)

    context = _build_context_prefix(full_text)
    for shot in shots:
        idx = shot.get("index", 0)
        desc = (shot.get("description") or "").strip()
        if context:
            base = f"Storyboard context: {context}. Shot: {desc}" if desc else f"Storyboard context: {context}. Shot"
        else:
            base = desc if desc else "Storyboard panel"
        prompt = f"{base}{STYLE_SUFFIX}"

        try:
            result = pipe(
                prompt=prompt,
                height=height,
                width=width,
                num_inference_steps=30,
                guidance_scale=7.5,
            )
            image = result.images[0]
        except Exception as e:
            print(f"Generation failed for shot {idx}: {e}", file=sys.stderr)
            sys.exit(1)

        bw_image = post_process_bw(image, threshold=128, levels=bw_levels)
        out_name = f"storyboard_shot_{idx:03d}.png"
        out_path = os.path.join(output_dir, out_name)
        bw_image.save(out_path, "PNG")

    sys.exit(0)


if __name__ == "__main__":
    main()
