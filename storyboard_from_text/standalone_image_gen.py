# SPDX-License-Identifier: GPL-3.0-or-later
"""
Standalone script for AI-based B&W storyboard image generation.

All images are created only after the whole input is read: the script loads the JSON
(including full_text), builds one shared story context, then generates every image
using that same context so style and characters stay consistent.

Run with an external Python that has: torch, diffusers, transformers, accelerate, Pillow.
Usage: python standalone_image_gen.py <path_to_json>

JSON format:
  {
    "output_dir": "/path/to/output",
    "shots": [ {"index": 1, "label": "1", "description": "Wide shot of a forest" }, ... ],
    "full_text": "Full story text; used as shared context for every shot (consistency)",
    "width": 512,
    "height": 288,
    "model_id": "runwayml/stable-diffusion-v1-5",
    "bw_levels": 4,
    "seed": 42,
    "consistency_method": "img2img_chain",
    "img2img_strength": 0.45
  }
  full_text: required for consistency; one context is built from it and reused for all shots.
  seed: optional; if set, same seed is used for every image for more consistent look.
  consistency_method: "prompt" = text-to-image only (shared prompt). "img2img_chain" = first image
    txt2img, then each next image uses the previous as init (much more consistent style/composition).
  img2img_strength: when using img2img_chain, how much to change (0.4-0.5 = consistent; 0.6+ = more change, can drift).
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

# Cinematic B&W so results look like film storyboards, not illustrated/sketchy
STYLE_SUFFIX = ", black and white, cinematic, film storyboard, dramatic lighting, high contrast, monochrome"
# Light prefix so the shot description drives the image
CONSISTENCY_PREFIX = "Cinematic. "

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
    seed = data.get("seed")  # Optional: same seed for every image for consistency
    consistency_method = (data.get("consistency_method") or "prompt").strip().lower()
    if consistency_method not in ("prompt", "img2img_chain"):
        consistency_method = "prompt"
    img2img_strength = float(data.get("img2img_strength", 0.45))
    img2img_strength = max(0.35, min(0.85, img2img_strength))

    if not output_dir or not shots:
        print("JSON must contain 'output_dir' and non-empty 'shots'.", file=sys.stderr)
        sys.exit(1)

    os.makedirs(output_dir, exist_ok=True)

    # --- Phase 1: Read whole input and build shared context. No image generation yet. ---
    context = _build_context_prefix(full_text)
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

    use_img2img_chain = consistency_method == "img2img_chain"

    if use_img2img_chain:
        from diffusers import StableDiffusionImg2ImgPipeline
        try:
            pipe = StableDiffusionImg2ImgPipeline.from_pretrained(model_id, safety_checker=None)
            pipe = pipe.to(device)
            if hasattr(pipe, "safety_checker") and pipe.safety_checker is not None:
                pipe.safety_checker = None
        except Exception as e:
            print(f"Failed to load model '{model_id}': {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            print(
                "\nTroubleshooting: Check internet connection and free disk space (~5 GB for first download).",
                file=sys.stderr,
            )
            sys.exit(1)
    else:
        try:
            pipe = DiffusionPipeline.from_pretrained(model_id, safety_checker=None)
            pipe = pipe.to(device)
            if hasattr(pipe, "safety_checker") and pipe.safety_checker is not None:
                pipe.safety_checker = None
        except Exception as e:
            print(f"Failed to load model '{model_id}': {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            print(
                "\nTroubleshooting: Check internet connection and free disk space (~5 GB for first download). "
                "If the error persists, try a different model in Blender addon preferences, e.g. runwayml/stable-diffusion-v1-5",
                file=sys.stderr,
            )
            sys.exit(1)

    # --- Phase 2: Generate all images using the same context (and optional seed) for consistency. ---
    generator = None
    if seed is not None:
        generator = torch.Generator(device=device).manual_seed(int(seed))

    # For img2img chain: each panel uses the previous B&W as init so style stays anchored and doesn't devolve.
    prev_init_image = None  # None = first shot; else B&W from previous (as RGB)

    for shot in shots:
        idx = shot.get("index", 0)
        desc = (shot.get("description") or "").strip()
        # Shot first so the model prioritizes content; context adds setting without dominating
        if context:
            base = f"{CONSISTENCY_PREFIX}{desc}. {context}." if desc else f"{CONSISTENCY_PREFIX}{context}."
        else:
            base = f"{CONSISTENCY_PREFIX}{desc}" if desc else f"{CONSISTENCY_PREFIX}Storyboard panel"
        prompt = f"{base}{STYLE_SUFFIX}"

        try:
            if use_img2img_chain:
                if prev_init_image is None:
                    # First image: start from neutral gray, strength=1.0 => full generation (like txt2img)
                    init_image = Image.new("RGB", (width, height), (128, 128, 128))
                    strength = 1.0
                else:
                    # Shots 2+: use previous B&W as init (as RGB) so style stays consistent
                    init_image = prev_init_image
                    strength = img2img_strength
                result = pipe(
                    prompt=prompt,
                    image=init_image,
                    strength=strength,
                    num_inference_steps=30,
                    guidance_scale=7.5,
                    generator=generator,
                )
                image = result.images[0]
            else:
                result = pipe(
                    prompt=prompt,
                    height=height,
                    width=width,
                    num_inference_steps=30,
                    guidance_scale=7.5,
                    generator=generator,
                )
                image = result.images[0]
        except Exception as e:
            print(f"Generation failed for shot {idx}: {e}", file=sys.stderr)
            sys.exit(1)

        bw_image = post_process_bw(image, threshold=128, levels=bw_levels)
        out_name = f"storyboard_shot_{idx:03d}.png"
        out_path = os.path.join(output_dir, out_name)
        bw_image.save(out_path, "PNG")
        if use_img2img_chain:
            # Next shot uses this B&W as init (as RGB) so style doesn't drift
            prev_init_image = bw_image.convert("RGB")

    sys.exit(0)


if __name__ == "__main__":
    main()
