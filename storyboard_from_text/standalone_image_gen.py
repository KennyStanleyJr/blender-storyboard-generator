# SPDX-License-Identifier: GPL-3.0-or-later
"""
Standalone script for AI-based B&W storyboard image generation.

Run with an external Python that has: torch, diffusers, transformers, accelerate, Pillow.
Usage: python standalone_image_gen.py <path_to_json>

JSON format:
  {
    "output_dir": "/path/to/output",
    "shots": [ {"index": 1, "label": "1", "description": "Wide shot of a forest" }, ... ],
    "width": 512,
    "height": 288,
    "model_id": "runwayml/stable-diffusion-v1-5"
  }

Writes storyboard_shot_001.png, storyboard_shot_002.png, ... into output_dir.
Exits 0 on success, 1 on error (writes error to stderr).
"""

import json
import os
import sys
from pathlib import Path

# Style suffix to steer output toward B&W storyboard look (per SPEC §4.6)
STYLE_SUFFIX = ", black and white line art, simple storyboard, minimal detail, high contrast, no color"


def post_process_bw(pil_image, threshold: int = 128):
    """Convert to strict B&W: grayscale then threshold (per SPEC §4.6)."""
    gray = pil_image.convert("L")
    # Threshold: above -> white (255), below -> black (0)
    bw = gray.point(lambda x: 255 if x > threshold else 0, mode="L")
    return bw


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
    width = int(data.get("width", 512))
    height = int(data.get("height", 288))
    model_id = data.get("model_id", "runwayml/stable-diffusion-v1-5")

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
        sys.exit(1)

    for shot in shots:
        idx = shot.get("index", 0)
        desc = (shot.get("description") or "").strip()
        prompt = f"{desc}{STYLE_SUFFIX}" if desc else f"Storyboard panel{STYLE_SUFFIX}"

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

        bw_image = post_process_bw(image, threshold=128)
        out_name = f"storyboard_shot_{idx:03d}.png"
        out_path = os.path.join(output_dir, out_name)
        bw_image.save(out_path, "PNG")

    sys.exit(0)


if __name__ == "__main__":
    main()
