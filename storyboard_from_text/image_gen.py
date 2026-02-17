# SPDX-License-Identifier: GPL-3.0-or-later
"""
Generate B&W storyboard images from shot descriptions.

- Replicate API: cloud text-to-image (Replicate) + B&W post-process; requires API token.
- If external Python path is set: run standalone_image_gen.py (Stable Diffusion + B&W post-process).
- Else: placeholder images (gray with "Shot N" or plain gray PNG).
"""

import base64
import hashlib
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from typing import List, Optional

from .parser import ShotDescriptor


# Default dimensions (16:9)
DEFAULT_WIDTH = 512
DEFAULT_HEIGHT = 288

# Style: cinematic B&W so results look like film storyboards, not illustrated/sketchy
STYLE_SUFFIX = ", black and white, cinematic, film storyboard, dramatic lighting, high contrast, monochrome"
# Light prefix so the shot description drives the image; avoids generic "AI" look
CONSISTENCY_PREFIX = "Cinematic. "

# Max chars for full-context prefix (keeps prompts within token limits)
CONTEXT_MAX_CHARS = 500


def _build_context_prefix(full_text: str) -> str:
    """Build a condensed context string from full story text for character/env consistency."""
    text = (full_text or "").strip().replace("\n", " ").replace("  ", " ")
    if not text:
        return ""
    if len(text) > CONTEXT_MAX_CHARS:
        text = text[:CONTEXT_MAX_CHARS].rsplit(" ", 1)[0] + " ..."
    return text

# Replicate API
REPLICATE_API_BASE = "https://api.replicate.com/v1"
REPLICATE_SYNC_WAIT = 60  # max Replicate allows for Prefer: wait (1-60)
# User-Agent that looks like a normal client (avoids Cloudflare 403 error 1010)
REPLICATE_USER_AGENT = "Blender-StoryboardFromText/1.0 (API client)"
# When using img2img chain with Replicate, use this model for shots 2+ (accepts image + prompt)
REPLICATE_IMG2IMG_MODEL = "stability-ai/stable-diffusion-img2img"

# Cache resolved version IDs so we don't GET the model on every shot (key: "owner/name")
_replicate_version_cache: dict = {}


def _file_to_data_uri(path: str, mime: str = "image/png") -> str:
    """Read a file and return as data URI (for Replicate image input)."""
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{b64}"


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


def _post_process_bw(image_path: str, output_path: str, levels: int = 4) -> None:
    """Convert image to B&W (grayscale + optional levels). Uses PIL if available."""
    try:
        from PIL import Image
        img = Image.open(image_path)
        if img.mode != "L":
            img = img.convert("L")
        if levels <= 2:
            img = img.point(lambda x: 255 if x > 128 else 0, mode="L")
        else:
            step = 256 // levels
            def quantize(v):
                band = min(v // step, levels - 1)
                return int(band * 255 / (levels - 1)) if levels > 1 else 0
            img = img.point(quantize, mode="L")
        img.save(output_path, "PNG")
    except Exception:
        # No PIL or error: copy file as-is (user gets color image)
        import shutil
        shutil.copy2(image_path, output_path)


def _replicate_get_latest_version(api_token: str, model_owner: str, model_name: str) -> str:
    """GET model and return latest version ID (required for POST /predictions to avoid 422). Cached per model."""
    cache_key = f"{model_owner}/{model_name}"
    if cache_key in _replicate_version_cache:
        return _replicate_version_cache[cache_key]
    url = f"{REPLICATE_API_BASE}/models/{model_owner}/{model_name}"
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {api_token}", "User-Agent": REPLICATE_USER_AGENT},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise RuntimeError(f"Replicate model {model_owner}/{model_name} not found. Check the model name or use Custom with owner/name from replicate.com.")
        _raise_replicate_http_error(e, model_owner, model_name)
    latest = data.get("latest_version")
    if not latest:
        raise RuntimeError(f"Replicate model {model_owner}/{model_name} has no latest_version.")
    version_id = latest.get("id") if isinstance(latest, dict) else getattr(latest, "id", None)
    if not version_id:
        raise RuntimeError(f"Replicate model {model_owner}/{model_name} latest_version has no id.")
    _replicate_version_cache[cache_key] = version_id
    return version_id


def _replicate_create_prediction(api_token: str, model_owner: str, model_name: str, input_json: dict) -> dict:
    """Create a prediction. Resolves latest version via API then POST /v1/predictions (avoids 422)."""
    version_id = _replicate_get_latest_version(api_token, model_owner, model_name)
    url = f"{REPLICATE_API_BASE}/predictions"
    payload = {"version": version_id, "input": input_json}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
            "Prefer": f"wait={REPLICATE_SYNC_WAIT}",
            "User-Agent": REPLICATE_USER_AGENT,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=REPLICATE_SYNC_WAIT + 30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _raise_replicate_http_error(e: "urllib.error.HTTPError", model_owner: str, model_name: str) -> None:
    """Turn HTTPError into a helpful RuntimeError."""
    body = ""
    try:
        body = e.read().decode("utf-8", errors="replace")
    except Exception:
        pass
    msg = body or str(e)
    if e.code == 401:
        raise RuntimeError("Replicate API token is invalid or expired. Check Edit → Preferences → Add-ons.")
    if e.code == 422:
        hint = " Add a payment method at https://replicate.com/account/billing if you haven't. For Custom models use the full version from the model's page (e.g. owner/name:version_hash)."
        raise RuntimeError(f"Replicate rejected the model or request (422): {msg[:300]}.{hint}")
    if e.code == 403 and "1010" in msg:
        hint = " Cloudflare is blocking the request. Ensure you use the latest addon (it sends a User-Agent). If it persists, try from a different network or contact Replicate support."
        raise RuntimeError(f"Replicate API blocked (403): {msg[:300]}.{hint}")
    raise RuntimeError(f"Replicate API error ({e.code}): {msg[:300]}")


def _replicate_get_prediction(api_token: str, get_url: str) -> dict:
    """GET prediction status and output."""
    req = urllib.request.Request(
        get_url,
        headers={"Authorization": f"Bearer {api_token}", "User-Agent": REPLICATE_USER_AGENT},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _replicate_poll_until_done(api_token: str, prediction: dict) -> dict:
    """If prediction not terminal, poll until succeeded or failed. Returns final prediction."""
    status = prediction.get("status") or ""
    if status in ("succeeded", "failed", "canceled"):
        return prediction
    get_url = (prediction.get("urls") or {}).get("get")
    if not get_url:
        return prediction
    for _ in range(120):
        time.sleep(2)
        prediction = _replicate_get_prediction(api_token, get_url)
        status = prediction.get("status") or ""
        if status in ("succeeded", "failed", "canceled"):
            return prediction
    return prediction


def _download_url_to_file(url: str, path: str) -> None:
    """Download URL to file (no auth; Replicate output URLs are public)."""
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=60) as resp:
        with open(path, "wb") as f:
            f.write(resp.read())


def run_replicate_api(
    shots: List[ShotDescriptor],
    output_dir: str,
    api_token: str,
    model: str,
    full_text: str = "",
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    consistency_method: str = "prompt",
    img2img_strength: float = 0.45,
) -> List[str]:
    """
    Generate images via Replicate API (e.g. Flux Schnell or SDXL), then B&W post-process.
    Call only after full text has been read and parsed; uses full_text to build one shared
    context for all shots so images stay consistent.
    When consistency_method is "img2img_chain": first shot uses the chosen model (txt2img);
    shots 2+ use stability-ai/stable-diffusion-img2img with the previous image as input for
    much more consistent panels.
    model: "owner/name" e.g. "black-forest-labs/flux-schnell" or "stability-ai/sdxl".
    Returns list of image paths. Raises RuntimeError on failure.
    """
    api_token = (api_token or "").strip()
    if not api_token:
        raise RuntimeError("Replicate API token is empty. Set it in Edit → Preferences → Add-ons → Storyboard from Text.")
    model = (model or "jyoung105/playground-v2.5").strip()
    parts = model.split("/", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise RuntimeError(f"Replicate model must be owner/name (e.g. stability-ai/sdxl), got: {model!r}")
    model_owner, model_name = parts[0], parts[1]
    output_abs = os.path.abspath(output_dir)
    os.makedirs(output_abs, exist_ok=True)
    use_img2img_chain = (consistency_method or "").strip().lower() == "img2img_chain"
    img2img_strength = max(0.35, min(0.85, float(img2img_strength)))
    # SDXL and Playground use width/height; Flux Schnell uses aspect_ratio
    use_width_height = "sdxl" in model or "playground" in model
    if width and height:
        r = width / height
        if r > 1.5:
            aspect_ratio = "16:9"
        elif r < 0.7:
            aspect_ratio = "9:16"
        elif abs(r - 1.0) < 0.1:
            aspect_ratio = "1:1"
        else:
            aspect_ratio = "4:3"
    else:
        aspect_ratio = "16:9"
        width, height = DEFAULT_WIDTH, DEFAULT_HEIGHT
    # One shared context from full story — used for every shot for consistency.
    context = _build_context_prefix(full_text)
    paths = []
    prev_raw_path: Optional[str] = None  # for img2img chain: previous shot's RGB image path

    for shot in shots:
        desc = (shot.description or "").strip()
        # Shot first so the model prioritizes content; context adds setting/style without dominating
        if context:
            base = f"{CONSISTENCY_PREFIX}{desc}. {context}." if desc else f"{CONSISTENCY_PREFIX}{context}."
        else:
            base = f"{CONSISTENCY_PREFIX}{desc}" if desc else f"{CONSISTENCY_PREFIX}Storyboard panel"
        prompt = f"{base}{STYLE_SUFFIX}"

        if use_img2img_chain and prev_raw_path is not None:
            # Shots 2+: use img2img model with previous image for consistency
            img2img_parts = REPLICATE_IMG2IMG_MODEL.split("/", 1)
            i2i_owner, i2i_name = img2img_parts[0], img2img_parts[1]
            image_uri = _file_to_data_uri(prev_raw_path)
            input_json = {
                "prompt": prompt,
                "image": image_uri,
                "prompt_strength": img2img_strength,
                "num_inference_steps": 25,
                "disable_safety_checker": True,
            }
            try:
                prediction = _replicate_create_prediction(api_token, i2i_owner, i2i_name, input_json)
            except urllib.error.HTTPError as e:
                _raise_replicate_http_error(e, i2i_owner, i2i_name)
            except urllib.error.URLError as e:
                raise RuntimeError(f"Replicate request failed (network): {e.reason}")
            except OSError as e:
                raise RuntimeError(f"Replicate request failed: {e}")
        else:
            # First shot (or prompt-only): use user's txt2img model
            if use_width_height:
                input_json = {"prompt": prompt, "width": width, "height": height, "disable_safety_checker": True}
            else:
                input_json = {"prompt": prompt, "aspect_ratio": aspect_ratio, "disable_safety_checker": True}
            try:
                prediction = _replicate_create_prediction(api_token, model_owner, model_name, input_json)
            except urllib.error.HTTPError as e:
                _raise_replicate_http_error(e, model_owner, model_name)
            except urllib.error.URLError as e:
                raise RuntimeError(f"Replicate request failed (network): {e.reason}")
            except OSError as e:
                raise RuntimeError(f"Replicate request failed: {e}")

        prediction = _replicate_poll_until_done(api_token, prediction)
        status = prediction.get("status") or ""
        if status != "succeeded":
            err = prediction.get("error") or prediction.get("logs") or status
            raise RuntimeError(f"Replicate generation failed for shot {shot.index}: {err}")
        output = prediction.get("output")
        if isinstance(output, str):
            output = [output]
        if not output or not isinstance(output[0], str):
            raise RuntimeError(f"Replicate returned no image for shot {shot.index}")
        image_url = output[0]
        raw_path = os.path.join(output_abs, f"storyboard_shot_{shot.index:03d}_raw.png")
        out_path = os.path.join(output_abs, f"storyboard_shot_{shot.index:03d}.png")
        try:
            _download_url_to_file(image_url, raw_path)
        except Exception as e:
            raise RuntimeError(f"Failed to download image for shot {shot.index}: {e}")
        _post_process_bw(raw_path, out_path, levels=4)
        if use_img2img_chain:
            # Next shot uses this B&W as init so style stays anchored
            prev_raw_path = out_path
        try:
            os.remove(raw_path)
        except OSError:
            pass
        paths.append(os.path.normpath(out_path))
    return paths


def run_external_ai_generation(
    shots: List[ShotDescriptor],
    output_dir: str,
    python_exe: str,
    script_path: str,
    full_text: str = "",
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    model_id: str = "runwayml/stable-diffusion-v1-5",
    consistency_method: str = "img2img_chain",
    img2img_strength: float = 0.45,
) -> List[str]:
    """
    Run the standalone AI image generator (Stable Diffusion + B&W post-process).
    Call only after full text has been read and parsed. Passes full_text so the
    script can build one shared context and generate all images after reading
    the whole input (consistent style/characters). Returns list of image paths.
    Raises RuntimeError on failure.
    """
    output_abs = os.path.abspath(output_dir)
    os.makedirs(output_abs, exist_ok=True)
    # Deterministic seed from full text so same story => same seed => more consistent images
    seed = int(hashlib.sha256((full_text or "").strip().encode("utf-8")).hexdigest()[:8], 16) % (2**32)
    payload = {
        "output_dir": output_abs,
        "shots": [
            {"index": s.index, "label": s.label, "description": s.description}
            for s in shots
        ],
        "full_text": full_text or "",
        "width": width,
        "height": height,
        "model_id": model_id,
        "seed": seed,
        "consistency_method": (consistency_method or "img2img_chain").strip().lower(),
        "img2img_strength": max(0.35, min(0.85, float(img2img_strength))),
    }
    json_path = os.path.join(output_abs, "storyboard_gen_request.json")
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
        path = os.path.join(output_abs, f"storyboard_shot_{shot.index:03d}.png")
        if not os.path.isfile(path):
            raise RuntimeError(f"Generator did not produce expected file: {path}")
        paths.append(os.path.normpath(path))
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
    output_abs = os.path.abspath(output_dir)
    os.makedirs(output_abs, exist_ok=True)
    paths: List[str] = []

    for shot in shots:
        filename = f"storyboard_shot_{shot.index:03d}.png"
        path = os.path.join(output_abs, filename)
        _create_placeholder_image(path, shot, width, height)
        paths.append(os.path.normpath(path))

    return paths
