# Blender Storyboard-from-Text — Specification

**Version:** 0.5  
**Last updated:** 2025-02-17  
**Status:** Implemented — addon delivered (Blender 4.0+); Replicate API, local Stable Diffusion, and placeholder modes

---

## 1. Overview

### 1.1 Purpose

A **Blender addon** that lets users **type a text description of one or more scenes** and have Blender **generate a storyboard** inside the same file, using **Blender’s built-in storyboard workflow** where possible. Each scene’s text is **interpreted as a black-and-white drawing**: the tool generates a B&W image per shot and places it in the storyboard. The result is a visual storyboard with **one B&W drawing per shot** so the user can review and refine the sequence before full production.

### 1.2 Goals

- **Delivered as a Blender addon (extension):** Install via Edit → Preferences → Add-ons; enable the addon; use from a panel in the UI (e.g. in the Storyboarding workspace or 3D view sidebar).
- **Input:** Free-form or semi-structured text describing shots/scenes (e.g. "Wide shot of a forest. Cut to close-up of a character's face. Camera pans left.").
- **Drawing interpretation:** Each shot’s text is turned into a **black-and-white drawing** (e.g. line art, ink sketch, storyboard style) that becomes the visible content of that storyboard panel.
- **Output:** A storyboard inside Blender that **integrates with Blender’s built-in storyboard mode** (Video Sequence Editor + one scene per shot when available); one B&W drawing per shot, cameras, and optional labels. See **§4.7**.
- **Workflow:** Iterative — user edits the description or the generated storyboard and can re-run generation for selected parts.
- **Blender-native:** Uses Blender’s Python API for layout and display; image generation runs locally (see §4.6).

### 1.3 Non-goals (for initial version)

- Full 3D scene generation (characters, props, materials) from text — focus is **storyboard panels as B&W drawings** plus layout and cameras, not full 3D scene content.
- Full-color or photorealistic imagery — storyboard content is **black and white** by design.
- Replacing professional storyboard software — this is a Blender-centric tool for pre-viz and layout.

---

## 2. User Workflow (Target)

1. User opens Blender and enables/runs the storyboard-from-text tool.
2. User enters or pastes a **scene/shot description** (one block of text, or one paragraph per shot).
3. User triggers **“Generate storyboard”** (or similar).
4. The tool:
   - Parses the description into a list of **shots** (with optional: shot type, angle, movement, brief note).
   - For each shot, **generates a black-and-white drawing** from the shot’s text (via local text-to-image + B&W post-process).
   - Creates the storyboard **using Blender’s built-in storyboard workflow** when possible (see §4.7):
     - **One scene per shot** (or duplicates from a shot template), each containing the **B&W drawing** (e.g. on a plane with image texture or as background) and a camera.
     - **Scene strips** added to the **Video Sequence Editor (VSE)** in an “Edit” (master) scene, in shot order, so the storyboard appears in the sequencer timeline.
     - With **Sync Scene** (Storyboarding template), selecting a strip switches to that shot for editing.
   - Optionally creates **text/labels** (e.g. shot number, short description) per shot.
5. User reviews the result in the **Storyboarding workspace**: each shot appears as a strip in the VSE; clicking a strip shows that shot’s B&W drawing and camera in the viewport.
6. User can:
   - Edit the text and re-run generation (replace or append).
   - Manually adjust cameras and re-use the same structure.
   - Export storyboard as images (optional future feature).

---

## 3. Core Features

### 3.1 Input: Scene description

- **Format options to support (in order of priority):**
  1. **Simple list:** One line or one paragraph per shot (e.g. numbered list or newline-separated).
  2. **Structured lines (optional):** e.g. `SHOT 1: Wide, forest. SHOT 2: Close-up, character.` or keyword-based (WIDE, CLOSE-UP, PAN LEFT, etc.).
  3. **Free-form paragraph:** Single block of text; tool splits into sentences or segments and treats each as a shot (heuristic or later with optional AI).
- **UI:** Text area (possibly in a sidebar panel or a popup) with:
  - Placeholder/help text showing example format.
  - Buttons: “Generate”, “Clear”, maybe “Load from file” / “Save description”.

### 3.2 Parsing

- **Minimum:** Split input by newlines or by a delimiter (e.g. `---`, `SHOT n:`) into N “shot” strings. Each string is the description for one storyboard panel.
- **Optional enhancements:**
  - Detect keywords (WIDE, MEDIUM, CLOSE-UP, EXTREME CLOSE-UP, PAN, TILT, etc.) to set default camera framing or animation.
  - Extract shot number or label from the line (e.g. “1. Interior – Kitchen” → label “1”, description “Interior – Kitchen”).
- **Output of parsing:** List of shot records, e.g. `{ index, label, description, optional: shot_type, angle, movement }`.

### 3.3 Black-and-white drawing generation (text → image)

- **Intent:** Each shot’s text description is interpreted visually as a **black-and-white drawing** (not a photo or full-color render).
- **Style:** **Black and white, very simplified** — suitable for storyboards:
  - Line art / ink outline (minimal detail)
  - Simple shapes, high contrast, no fine texture
  - Pure black on white preferred; optional 2–3 gray levels for shading.
- **Process:**
  - Input: one string per shot (the description for that panel).
  - Output: one image file per shot (e.g. PNG), **black and white and simplified**, matching the chosen aspect ratio (e.g. 16:9).
- **Implementation (chosen):** **Free, local** — see **§4.6 Local free image generation** for the full approach (Stable Diffusion via diffusers + post-processing). No API keys or paid services.
- **Fallback / Phase 1:** Placeholder image (e.g. solid gray or “Shot N” text) so layout and pipeline work before the local image pipeline is set up.
- **Integration:** Generated images are saved to a temp or project folder, then **applied to the storyboard panels** in Blender (see §3.4). Option to cache/reuse so re-running doesn’t regenerate unchanged shots (future).

### 3.4 Storyboard layout in Blender

- **Primary: Blender’s built-in storyboard workflow (VSE + one scene per shot).** See **§4.7**.
  - **One scene per shot.** In each shot scene: a **panel** (plane with the **generated B&W drawing** as image texture), one **camera** framing it, optional labels. Panel aspect ratio matches output (e.g. 16:9).
  - **Video Sequence Editor (VSE):** In the Edit (master) scene, add **Scene strips** in shot order. The storyboard appears as a timeline; with Sync Scene, selecting a strip switches to that shot for viewing/editing.
- **Fallback: Single-scene grid.** If not using the Storyboarding template (no VSE or no Edit scene), the addon can create one scene with a **grid** of panels (planes with B&W textures) and one camera per panel, so the storyboard is still viewable at a glance.
- **Naming:** Scenes, cameras, planes, and textures named consistently (e.g. `Shot_01`, `Storyboard_Cam_01`, `Storyboard_Image_01`) and organized in collections where applicable.

### 3.5 Annotations / labels

- Per shot: optional **Text object** or **annotation** (Blender’s annotation or a text object) with:
  - Shot number.
  - Short description (from parsed text).
- Placed so they don’t obscure the “frame” (e.g. below or to the side in layout, or in 3D space near the camera).

### 3.6 UI integration

- **Panel:** Blender addon panel (e.g. in the 3D view sidebar or a dedicated tab) containing:
  - Multi-line text box for scene description.
  - Buttons: Generate storyboard, Clear storyboard, (optional) Load/Save description.
  - Optional: Dropdown or toggles for “Layout type” (grid vs timeline vs strips), “One camera per shot” vs “Keyframed single camera”.
- **Preferences (optional):** Default aspect ratio, default grid size, default camera distance; **drawing style** (e.g. “line art”, “pencil sketch”); image-generation source (API vs local) and API key path if applicable.

---

## 4. Technical Considerations

### 4.1 Blender version

- Target: **Blender 3.x / 4.x** (current LTS and recent). Use bpy and, if needed, bmesh; avoid deprecated APIs.

### 4.2 Delivery: Blender addon (extension)

- **This project is delivered as a Blender addon.** Users install it via **Edit → Preferences → Add-ons → Install…** (or copy into the addons folder), enable it, then use it from a dedicated panel (e.g. in the **Storyboarding** workspace or 3D view sidebar).
- **Addon surface:** One or more panels with a text area for scene descriptions, “Generate storyboard” and “Clear” (and optional preferences for external Python path, layout mode). No separate app to run — everything is inside Blender except the external Python process used for image generation (§4.6).
- **Script mode (development):** Core logic can be run as a script from the Scripting workspace for testing; the addon wraps that logic and registers the UI.

### 4.3 Data flow

```
User text
    → Parser (split + optional keyword extraction)
    → List of shot descriptors
    → Image generator (per-shot description → B&W drawing image file)
    → Layout engine (create/update: panel planes + image textures, cameras, labels, collections)
    → Blender scene updated
```

- Parser, **image generator**, and layout engine should be **separate** so we can change how drawings are produced (e.g. different API or style) without rewriting layout.

### 4.4 Scene hygiene

- **Collections:** Put all generated objects in a collection (e.g. `Storyboard`); optional sub-collections (e.g. `Storyboard/Cameras`, `Storyboard/Labels`). Allows easy hide/delete when regenerating.
- **Regeneration:** On “Generate” again, either:
  - **Replace:** Delete existing `Storyboard` collection (or its contents) and recreate; or
  - **Append/Update:** Keep existing and add new shots (and optionally renumber). Spec to be decided.

### 4.5 Coordinate system and scale

- Use Blender units consistently (e.g. 1 unit = 1 m). Default camera positions and panel layout in a sensible scale (e.g. grid spacing 5–10 units) so the storyboard is visible without zooming to extremes.

### 4.6 Local free image generation (B&W, simplified)

Image generation is **free and runs locally** on the user’s machine. No API keys or paid services.

**1. Text-to-image (local)**

- **Stack:** [Hugging Face Diffusers](https://huggingface.co/docs/diffusers) + PyTorch. Standard Stable Diffusion or a **small model** for lower VRAM/CPU use.
- **Suggested models (free, local):**
  - **Standard:** `runwayml/stable-diffusion-v1-5` or `stabilityai/stable-diffusion-2-1` — good quality, needs ~4–6 GB VRAM (or CPU, slower).
  - **Lightweight:** `OFA-Sys/small-stable-diffusion-v0` — about half the size, can run on CPU in ~5 s with optimizations; suitable for simplified storyboard look.
- **Prompt:** For each shot, build a single prompt: **user description + fixed style suffix**, e.g.  
  `"<user shot description>, black and white line art, simple storyboard, minimal detail, high contrast, no color"`  
  so the model is steered toward B&W and simplified output.

**2. Post-processing (guarantee B&W and simplified)**

- **Always** run a post-process step on the generated image so the result is **strictly black and white and visually simplified**, even if the model outputs color or busy detail.
- **Pipeline:**  
  - Load image (e.g. PIL or NumPy).  
  - Convert to **grayscale**.  
  - **Simplify:** e.g. threshold to pure black/white (e.g. pixels above 128 → white, below → black), or reduce to 2–3 levels (black, white, one gray) for a slightly softer look.  
  - Save as PNG (or same format).
- **Libraries:** Pillow (PIL) is enough; no GPU required for this step. Example idea: `img.convert('L').point(lambda x: 255 if x > thresh else 0, mode='1')` with configurable `thresh` (e.g. 128–200).
- **Optional:** Edge detection (e.g. Canny) before thresholding to emphasize outlines and further simplify; can be a user preference later.

**3. Where it runs (Blender vs external Python)**

- Blender’s bundled Python typically **does not** include `torch`, `diffusers`, or large ML dependencies, and loading SD in-process would be heavy.
- **Recommended:** Run image generation in an **external Python environment** (user’s installed Python with `diffusers`, `torch`, `transformers`, `accelerate`, `Pillow`). The addon then:
  - **Option A:** Spawns a **subprocess** that runs a small helper script (e.g. `image_gen.py` or a CLI) with the list of shot descriptions; the script writes one image file per shot to a temp/project folder and exits; Blender reads those paths and applies them to the panels.  
  - **Option B:** User runs a **local helper** (e.g. “Generate images” button runs an external script; or a tiny local HTTP server that accepts prompts and returns image paths). Addon sends descriptions and gets back paths.
- **User setup:** Document a one-time setup: create a virtualenv (or conda env), `pip install diffusers transformers accelerate torch Pillow`, optionally download the chosen model. Addon preference: path to the **Python executable** (or script) to use for image generation.

**4. Dependencies (external environment)**

- `torch`  
- `diffusers`  
- `transformers`  
- `accelerate`  
- `Pillow` (for post-processing and I/O)
- First run can download the chosen model from Hugging Face (one-time, free).

**6. Consistency across panels**

- **Prompt only (recommended for quality):** Shared story context and style suffix in every prompt; same seed (local). Each image is generated independently. Best image quality; style can vary slightly between panels.
- **Img2img chain (optional):** First panel is text-to-image; each following panel uses the previous as the starting image. Can lock style but often degrades quality (bad first image propagates and gets worse). Use only if you need strict style lock and accept the trade-off.
  - **Local SD:** `StableDiffusionImg2ImgPipeline`.
  - **Replicate (cloud):** Shot 1 = chosen model; shots 2+ = `stability-ai/stable-diffusion-img2img` with previous image.

**7. Summary**

| Step              | Where        | Purpose                                      |
|-------------------|-------------|----------------------------------------------|
| Text → RGB image  | External Py | Stable Diffusion (txt2img or img2img chain), B&W prompt   |
| RGB → B&W simple  | External Py | Grayscale + threshold / few levels (PIL)     |
| Paths → Blender   | Addon       | Load images as textures on panel planes      |

Result: **free, local, black-and-white, and very simplified** storyboard images without paid APIs.

### 4.7 Integration with Blender’s built-in Storyboarding mode

**Yes — the addon creates a storyboard that uses Blender’s built-in storyboard workflow** (Video Sequence Editor + one scene per shot), so the result appears in the same timeline and workspace that Blender provides for storyboarding.

**Blender’s storyboard model (e.g. Blender 5.0 Storyboarding App Template):**

- **Edit scene (master):** Contains the **Video Sequence Editor (VSE)** with **Scene strips**. Each strip references another scene (one shot). The sequencer is the “master timeline” of the storyboard.
- **One scene per shot:** Each shot is its own scene (e.g. Shot.001, Shot.002). A scene can have a Shot template (e.g. “Shot.000”) that is duplicated to create new shots. In each shot scene: Grease Pencil for drawing, camera, and timing.
- **Sync Scene:** When the VSE has “Sync Scene” enabled (default in the Storyboarding template), selecting a strip in the sequencer switches the view to that shot’s scene — so the user can jump between shots and edit each one.

**How the addon integrates:**

1. **Ensure an Edit scene with VSE:** If the user started from **File → New → Storyboarding**, an “Edit” scene with a Sequencer already exists. Otherwise, the addon can create an Edit scene and a Sequencer (or prompt the user to use the Storyboarding template).
2. **One scene per generated shot:** For each shot from the text, create a **new scene** (or duplicate a “Shot.000”-style template if present). In that scene: add a **plane (or quad)** with the **generated B&W drawing** as image texture, a **camera** framing it, and optional **text/labels** (shot number, description). No requirement to use Grease Pencil for the generated image — the B&W image is a texture on a plane (or similar); the user can add Grease Pencil on top later if desired.
3. **Add Scene strips to the VSE:** In the Edit scene’s Sequencer, add **Scene strips** in order, one per shot scene, so the storyboard sequence appears in the timeline. Strip length can match a default (e.g. 2 seconds per shot) or be configurable.
4. **Result:** The user sees the full storyboard in the VSE; clicking a strip (with Sync Scene) switches to that shot’s scene to view or edit the B&W panel and camera.

**Fallback (optional):** If the addon is used in a file that has no VSE or no Storyboarding setup, it can operate in a **single-scene grid mode**: one scene with a grid of planes (B&W images) and cameras, as in the original spec. Preference or auto-detect can choose “use VSE + one scene per shot” vs “single-scene grid.”

**References:** [Blender Manual: Storyboarding](https://docs.blender.org/manual/en/latest/video_editing/storyboarding/index.html), [Storyboarding App Template](https://docs.blender.org/manual/en/latest/video_editing/storyboarding/app_template.html).

---

## 5. Scene Description Format (Reference)

### 5.1 Minimal example (one line per shot)

```
Wide shot of a forest clearing.
Character walks into frame from the left.
Close-up of character's face, worried expression.
Camera pans to show the empty cabin behind them.
```

### 5.2 With shot numbers

```
1. Wide – Forest clearing, morning.
2. Medium – Character enters from left.
3. Close-up – Character's face, worried.
4. Pan – Reveal empty cabin behind.
```

### 5.3 Keywords (optional to parse)

- **Framing:** WIDE, MEDIUM, CLOSE-UP, EXTREME CLOSE-UP, OVER-THE-SHOULDER.
- **Movement:** PAN LEFT/RIGHT, TILT UP/DOWN, DOLLY IN/OUT, STATIC.
- **Other:** INTERIOR, EXTERIOR, DAY, NIGHT (could be used later for lighting hints).

---

## 6. Storyboard Output (What We Create)

| Element            | Description |
|--------------------|-------------|
| **Shot scenes**    | One **scene** per shot (when using Blender’s storyboard workflow); each contains the panel + camera + optional labels. |
| **VSE Scene strips**| In the Edit scene’s Video Sequence Editor, one **Scene strip** per shot in order; forms the storyboard timeline. |
| **Panel images**   | One **black-and-white drawing** (image file) per shot; applied as texture to a plane in that shot’s scene. |
| Panel planes       | One plane (quad) per shot with the B&W image texture; aspect ratio matches output (e.g. 16:9). |
| Cameras            | One camera per shot scene, framing the panel; named consistently. |
| Optional text      | Shot number + short description per shot (labels). |
| Naming convention  | e.g. `Shot_01`, `Storyboard_Cam_01`, `Storyboard_Image_01`; scenes named for the shot (e.g. Shot_01). |

Rendering or “preview” (image sequence or video) can be a later phase.

---

## 7. Phases / Roadmap

| Phase | Scope | Notes |
|-------|--------|-------|
| **0** | Spec and format | Done. |
| **1** | Parser + minimal layout | Done. Placeholder images, grid + VSE one-scene-per-shot. |
| **2** | B&W drawing generation | Done. Replicate API (cloud), local Stable Diffusion, B&W post-process. |
| **3** | UI and addon shell | Done. Panel, Generate/Clear, preferences (image source, API token, Python path). |
| **4** | Labels and naming | Per-shot text objects or annotations; consistent naming and sub-collections. |
| **5** | Layout options | Grid vs VSE implemented; keyframed single camera optional. |
| **6** | Keyword parsing | Optional extraction of WIDE/CLOSE-UP/PAN etc. to adjust default framing and movement. |
| **7** | Polish | Preferences, drawing style choice, load/save description, export storyboard images. |
| **Future** | Optional AI | Use external API to split or enrich description (e.g. “forest scene with character” → suggested shot list). |

---

## 8. Open Questions

- **Layout default:** Prefer “grid of cameras” or “single camera with keyframes” as the first implementation?
- **Overwrite behavior:** Always replace entire storyboard on Generate, or support “append shots” / “update shot 3 only”?
- **Aspect ratio:** Fixed 16:9, or configurable (e.g. 16:9, 4:3, 2.39:1)?
- **Blender version:** Minimum supported version is **4.0** (see addon `bl_info`). LTS 4.2+ recommended.

---

## 9. File and Project Structure

```
blender-storyboard-generator/
  SPEC.md                 # This specification (living document)
  README.md               # Project overview, install, usage, AI options
  LICENSE                 # GPL-3.0-or-later
  .gitignore
  setup_ai_venv.bat       # Windows: create venv for local SD
  setup_ai_venv.sh        # Mac/Linux: create venv for local SD
  requirements-external.txt  # Python deps for local SD (torch, diffusers, etc.)
  storyboard_from_text/   # Addon package (install this folder or zip it)
    __init__.py           # Addon entry (bl_info, register, unregister)
    ui.py                 # Panel and operators
    parser.py             # Text → list of shot descriptors
    image_gen.py          # Placeholder + Replicate API + external SD bridge
    standalone_image_gen.py  # Run by external Python: SD + B&W post-process
    layout.py             # Blender layout: planes, cameras, VSE strips
    run_install_ai_deps.py   # Script to install AI deps into Blender's Python
    INSTALL.txt           # Detailed install & troubleshooting (Replicate, local SD, errors)
    requirements-external.txt  # Same as root; used by addon when installing deps
```

---

## 10. Changelog

- **0.1 (2025-02-16):** Initial draft: overview, workflow, features, technical notes, format examples, phases, open questions.
- **0.2 (2025-02-16):** Each scene text interpreted as a **black-and-white drawing**; added §3.3 (B&W drawing generation), updated workflow, layout, data flow, output table, phases, open questions, and project structure (`image_gen.py`).
- **0.3 (2025-02-16):** **Free, local** image generation: added **§4.6 Local free image generation** — Stable Diffusion via Hugging Face diffusers (with small-SD option), mandatory post-processing (grayscale + threshold) for guaranteed B&W and **very simplified** output; addon calls external Python for image gen; style set to black and white, very simplified.
- **0.4 (2025-02-16):** **Addon delivery** and **Blender built-in storyboard mode**: Delivered as a **Blender addon** (install via Preferences → Add-ons). Storyboard is created **using Blender’s built-in Storyboarding workflow** — one scene per shot, Scene strips in the VSE (Edit scene), Sync Scene for navigation; added **§4.7 Integration with Blender’s built-in Storyboarding mode**; §3.4 and workflow updated for VSE + one-scene-per-shot; optional single-scene grid fallback.
- **0.5 (2025-02-17):** Spec updated for GitHub: status set to **Implemented**; §9 reflects actual project structure (addon package `storyboard_from_text/`, INSTALL.txt, run_install_ai_deps.py, setup scripts, LICENSE). Addon supports Replicate API (cloud), local Stable Diffusion, and placeholder panels.

---

*This spec is the single source of truth for behavior and roadmap. It is updated as the project evolves.*
