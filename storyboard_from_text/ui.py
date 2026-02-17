# SPDX-License-Identifier: GPL-3.0-or-later
"""UI panel and operators for Storyboard from Text addon."""

import os
import sys
import tempfile
import threading
import bpy
from bpy.types import AddonPreferences, Menu, Panel, Operator, PropertyGroup
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty


ADDON_ID = "storyboard_from_text"
_storyboard_menu_owner = None  # set when we append to a menu, for clean unregister


def _get_blender_python_path():
    """Return path to Blender's bundled Python executable, or None."""
    # 1. Blender 2.92 and older
    path = getattr(bpy.app, "binary_path_python", None)
    if path:
        return os.path.normpath(str(path))
    # 2. sys.executable (Blender 2.93+): use only if it looks like Python, not Blender.exe
    path = getattr(sys, "executable", None)
    if path:
        path = os.path.normpath(str(path))
        name = os.path.basename(path).lower()
        if "python" in name and os.path.isfile(path):
            return path
        # else it might be blender.exe; fall through to step 3
    # 3. Derive from Blender executable path; e.g. .../Blender/5.0/blender.exe -> .../Blender/5.0/python/bin/python.exe
    blob = getattr(bpy.app, "binary_path", None) or getattr(sys, "executable", None)
    if not blob:
        return None
    blob = str(blob).strip()
    if not blob:
        return None
    base = os.path.dirname(os.path.normpath(blob))
    ext = ".exe" if sys.platform == "win32" else ""
    # Try python/bin/python first (when exe is in .../5.0/), then versioned subfolders
    for rel in ("python/bin/python", "5.0/python/bin/python", "4.2/python/bin/python", "4.0/python/bin/python"):
        candidate = os.path.join(base, rel) + ext
        if os.path.isfile(candidate):
            return candidate
    return None


def _draw_storyboard_menu(self, context):
    """Add Storyboard from Text submenu to Window menu."""
    self.layout.menu("STORYBOARD_MT_main")


class STORYBOARD_MT_main(Menu):
    """Storyboard from Text menu – Install AI deps and open preferences."""
    bl_label = "Storyboard from Text"
    bl_idname = "STORYBOARD_MT_main"

    def draw(self, context):
        layout = self.layout
        layout.operator("storyboard.install_ai_deps", text="Install AI dependencies", icon="IMPORT")
        layout.operator("storyboard.generate", text="Generate storyboard", icon="SEQ_STRIP_DUPLICATE")
        layout.operator("storyboard.clear", text="Clear storyboard", icon="TRASH")
        layout.separator()
        layout.label(text="Python path & model: Edit → Preferences → Add-ons", icon="INFO")


# Image source choices for storyboard generation
IMAGE_SOURCE_PLACEHOLDER = "PLACEHOLDER"
IMAGE_SOURCE_LOCAL_SD = "LOCAL_SD"
IMAGE_SOURCE_REPLICATE = "REPLICATE"

# Replicate model preset -> owner/name for API
REPLICATE_MODEL_PRESETS = {
    "playground_v25": "jyoung105/playground-v2.5",
    "sdxl": "stability-ai/sdxl",
    "flux_schnell": "black-forest-labs/flux-schnell",
    "custom": None,  # use prefs.replicate_model
}


def _get_replicate_model_string(prefs) -> str:
    """Resolve Replicate model owner/name from preset or custom field."""
    preset = getattr(prefs, "replicate_model_preset", None) or "playground_v25"
    if preset == "custom":
        return (prefs.replicate_model or "black-forest-labs/flux-schnell").strip()
    return (REPLICATE_MODEL_PRESETS.get(preset) or "jyoung105/playground-v2.5").strip()


class StoryboardAddonPreferences(AddonPreferences):
    bl_idname = ADDON_ID

    image_source: EnumProperty(
        name="Image source",
        description="How to generate storyboard images",
        items=(
            (IMAGE_SOURCE_REPLICATE, "Replicate API (cloud)", "Use Replicate API (Flux/SDXL). Good quality, pay per image. No local GPU needed."),
            (IMAGE_SOURCE_LOCAL_SD, "Local Stable Diffusion", "Run Stable Diffusion locally via external Python (free, needs GPU/CPU)."),
            (IMAGE_SOURCE_PLACEHOLDER, "Placeholder only", "Gray placeholder images (no AI)."),
        ),
        default=IMAGE_SOURCE_REPLICATE,
    )
    replicate_api_token: StringProperty(
        name="Replicate API token",
        description="Get a token at replicate.com/account/api-tokens (required when using Replicate API)",
        default="",
        maxlen=512,
        subtype="PASSWORD",
    )
    replicate_model_preset: EnumProperty(
        name="Replicate model",
        description="Playground v2.5 recommended for best quality. SDXL/Flux cheaper; Custom for other models.",
        items=(
            ("playground_v25", "Playground v2.5 (recommended)", "Best quality, aesthetic detail ~$0.015/image."),
            ("sdxl", "SDXL", "Older model ~$0.004/image."),
            ("flux_schnell", "Flux Schnell (cheapest)", "~$0.003/image. Faster, lower quality."),
            ("custom", "Custom…", "Enter owner/name in the field below."),
        ),
        default="playground_v25",
    )
    replicate_model: StringProperty(
        name="Custom model",
        description="Only used when Replicate model is Custom. Format: owner/name e.g. black-forest-labs/flux-schnell",
        default="black-forest-labs/flux-schnell",
        maxlen=128,
    )
    external_python_path: StringProperty(
        name="Python for AI images",
        description="Path to Python with torch/diffusers (only for Local Stable Diffusion)",
        default="",
        subtype="FILE_PATH",
        maxlen=1024,
    )
    ai_model_id: StringProperty(
        name="Stable Diffusion model",
        description="Hugging Face model ID (e.g. runwayml/stable-diffusion-v1-5)",
        default="runwayml/stable-diffusion-v1-5",
        maxlen=256,
    )
    consistency_method: EnumProperty(
        name="Consistency method",
        description="Prompt only = best image quality. Img2img chain = more style consistency but can degrade quality.",
        items=(
            ("prompt", "Prompt only (recommended)", "Each image generated independently with shared story context. Best quality."),
            ("img2img_chain", "Img2img chain", "Each panel uses the previous as base. Can cause quality drift; try only if you need strict style lock."),
        ),
        default="prompt",
    )
    img2img_strength: FloatProperty(
        name="Img2img strength",
        description="How much each panel changes from the previous. Lower (0.4–0.5) = more consistent; higher (0.6+) = more change but can drift into chaos.",
        default=0.45,
        min=0.35,
        max=0.85,
        step=0.05,
        precision=2,
    )

    def draw(self, context):
        layout = self.layout
        box = layout.box()
        box.label(text="AI storyboard images", icon="IMAGE_DATA")
        layout.prop(self, "image_source")
        if self.image_source == IMAGE_SOURCE_REPLICATE:
            layout.prop(self, "replicate_api_token")
            layout.prop(self, "replicate_model_preset", text="Cloud model")
            if self.replicate_model_preset == "custom":
                layout.prop(self, "replicate_model", text="Owner/name")
            layout.prop(self, "consistency_method")
            if self.consistency_method == "img2img_chain":
                layout.prop(self, "img2img_strength")
            layout.label(text="Token from replicate.com/account/api-tokens. Billing per image.", icon="INFO")
        elif self.image_source == IMAGE_SOURCE_LOCAL_SD:
            layout.prop(self, "consistency_method")
            if self.consistency_method == "img2img_chain":
                layout.prop(self, "img2img_strength")
            op = layout.operator("storyboard.install_ai_deps", text="Install AI dependencies (into Blender's Python)")
            if _get_blender_python_path():
                layout.label(text="Runs once; first Generate downloads ~4 GB model.", icon="INFO")
            else:
                layout.label(text="Use a venv and set 'Python for AI images' below (see README).", icon="INFO")
            layout.prop(self, "external_python_path")
            layout.prop(self, "ai_model_id")
        else:
            layout.label(text="Gray placeholder images only.", icon="INFO")


def _run_image_generation_thread(
    shots,
    output_dir: str,
    full_text: str,
    image_source: str,
    replicate_token: str,
    replicate_model: str,
    python_path: str,
    script_path: str,
    model_id: str,
    consistency_method: str,
    img2img_strength: float,
    use_vse: bool,
    append_shots: bool,
    result_holder: list,
) -> None:
    """Run image generation in a thread. Called only after full text is parsed; all images
    are generated using the same story context for consistency. Appends (True, (image_paths, output_dir, shots, use_vse, append_shots)) or (False, error_str)."""
    try:
        from .image_gen import generate_images, run_external_ai_generation, run_replicate_api
        if image_source == IMAGE_SOURCE_REPLICATE and (replicate_token or "").strip():
            image_paths = run_replicate_api(
                shots, output_dir,
                api_token=replicate_token,
                model=replicate_model or "black-forest-labs/flux-schnell",
                full_text=full_text,
                consistency_method=consistency_method or "prompt",
                img2img_strength=img2img_strength,
            )
        elif image_source == IMAGE_SOURCE_LOCAL_SD and python_path and os.path.isfile(python_path) and os.path.isfile(script_path):
            image_paths = run_external_ai_generation(
                shots, output_dir,
                python_exe=python_path,
                script_path=script_path,
                full_text=full_text,
                model_id=model_id or "runwayml/stable-diffusion-v1-5",
                consistency_method=consistency_method or "prompt",
                img2img_strength=img2img_strength,
            )
        else:
            image_paths = generate_images(shots, output_dir)
        result_holder.append((True, (image_paths, output_dir, shots, use_vse, append_shots)))
    except Exception as e:
        result_holder.append((False, str(e)))


def _run_pip_install_thread(py_exec: str, req_path: str, result_holder: list) -> None:
    """Run pip install in a thread. Appends (success, message) to result_holder when done."""
    import subprocess
    try:
        result = subprocess.run(
            [py_exec, "-m", "pip", "install", "-r", req_path],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if result.returncode != 0:
            err = (result.stderr or result.stdout or "").strip()
            result_holder.append((False, "pip install failed. Blender's Python may be incompatible with PyTorch. Use a venv instead (see README). " + err[:200]))
        else:
            result_holder.append((True, py_exec))
    except subprocess.TimeoutExpired:
        result_holder.append((False, "Install timed out. Try running pip manually in a terminal."))
    except Exception as e:
        result_holder.append((False, str(e)))


class STORYBOARD_OT_install_ai_deps(Operator):
    """Install torch, diffusers, etc. into Blender's Python and set the addon to use it. Run once."""
    bl_idname = "storyboard.install_ai_deps"
    bl_label = "Install AI dependencies"
    bl_options = {"REGISTER"}

    _timer = None
    _result_holder = None  # list; thread appends (success, message) when done

    def execute(self, context):
        py_exec = _get_blender_python_path()
        if not py_exec:
            self.report(
                {"ERROR"},
                "Could not find Blender's Python. Use a venv: run setup_ai_venv.bat, then set 'Python for AI images' in addon preferences.",
            )
            return {"CANCELLED"}
        addon_dir = os.path.dirname(__file__)
        req_path = os.path.join(addon_dir, "requirements-external.txt")
        if not os.path.isfile(req_path):
            self.report({"ERROR"}, f"Requirements file not found: {req_path}")
            return {"CANCELLED"}
        self._result_holder = []
        thread = threading.Thread(target=_run_pip_install_thread, args=(py_exec, req_path, self._result_holder))
        thread.daemon = True
        thread.start()
        wm = context.window_manager
        wm.storyboard_progress = "Installing AI dependencies..."
        try:
            wm.progress_begin(0, 0)
        except Exception:
            pass
        self._timer = wm.event_timer_add(0.3, window=context.window)
        wm.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        if not self._result_holder:
            return {"RUNNING_MODAL"}
        wm = context.window_manager
        wm.event_timer_remove(self._timer)
        wm.storyboard_progress = ""
        try:
            wm.progress_end()
        except Exception:
            pass
        success, message = self._result_holder[0]
        if success:
            prefs = context.preferences.addons[ADDON_ID].preferences
            prefs.external_python_path = message
            self.report({"INFO"}, "AI dependencies installed. Path set. Restart Blender, then use Generate. Model downloads on first Generate.")
            return {"FINISHED"}
        self.report({"ERROR"}, message)
        return {"CANCELLED"}


class StoryboardProps(PropertyGroup):
    """Addon properties stored in scene or window manager."""

    story_context: StringProperty(
        name="Story context (every panel)",
        description="Optional. This text is added to every image prompt (style, setting, characters). Only this field is used as context—not the shot list.",
        default="",
        maxlen=2048,
    )
    scene_description: StringProperty(
        name="Shot list",
        description="One line per shot; use --- to separate. Used only for parsing shots, not as context.",
        default="Wide shot of a forest clearing.\nCharacter walks into frame from the left.\nClose-up of character's face, worried expression.\nCamera pans to show the empty cabin behind them.",
        maxlen=65536,
    )
    use_vse: BoolProperty(
        name="Use VSE Timeline",
        description="Create one scene per shot and add to Video Sequence Editor (when available)",
        default=True,
    )
    append_shots: BoolProperty(
        name="Append to existing",
        description="Add new shots/images to the storyboard instead of replacing existing content",
        default=True,
    )


class STORYBOARD_OT_generate(Operator):
    """Generate storyboard from text description."""
    bl_idname = "storyboard.generate"
    bl_label = "Generate Storyboard"
    bl_options = {"REGISTER", "UNDO"}

    _timer = None
    _result_holder = None

    def execute(self, context):
        from .parser import parse_scene_description

        props = context.window_manager.storyboard_props
        shot_text = props.scene_description.strip()
        if not shot_text:
            self.report({"WARNING"}, "Enter shot list (one per line or separated by ---).")
            return {"CANCELLED"}
        # Context for every image = only the Story context field. Shot list is for parsing only.
        full_text = (props.story_context or "").strip()

        # Parse shots from the shot list only (file or manual entry).
        shots = parse_scene_description(shot_text)
        if not shots:
            self.report({"WARNING"}, "No shots found. Use one line per shot or separate with ---")
            return {"CANCELLED"}

        output_dir = tempfile.mkdtemp(prefix="blender_storyboard_")
        prefs = context.preferences.addons[ADDON_ID].preferences
        image_source = (prefs.image_source or IMAGE_SOURCE_PLACEHOLDER)
        replicate_token = (prefs.replicate_api_token or "").strip()
        replicate_model = _get_replicate_model_string(prefs)
        python_path = (prefs.external_python_path or "").strip()
        script_path = os.path.join(os.path.dirname(__file__), "standalone_image_gen.py")
        model_id = (prefs.ai_model_id or "runwayml/stable-diffusion-v1-5").strip()
        consistency_method = (prefs.consistency_method or "prompt").strip()
        img2img_strength = getattr(prefs, "img2img_strength", 0.45)

        self._result_holder = []
        thread = threading.Thread(
            target=_run_image_generation_thread,
            args=(
                shots, output_dir, full_text,
                image_source, replicate_token, replicate_model,
                python_path, script_path, model_id,
                consistency_method, img2img_strength,
                props.use_vse, props.append_shots, self._result_holder,
            ),
        )
        thread.daemon = True
        thread.start()
        wm = context.window_manager
        wm.storyboard_progress = f"Parsed {len(shots)} shots. Generating images..."
        try:
            wm.progress_begin(0, 0)
        except Exception:
            pass
        self._timer = wm.event_timer_add(0.3, window=context.window)
        wm.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        if not self._result_holder:
            return {"RUNNING_MODAL"}
        from .layout import build_storyboard
        wm = context.window_manager
        wm.event_timer_remove(self._timer)
        wm.storyboard_progress = ""
        try:
            wm.progress_end()
        except Exception:
            pass
        success, payload = self._result_holder[0]
        if not success:
            self.report({"ERROR"}, payload)
            return {"CANCELLED"}
        image_paths, output_dir, shots, use_vse, append_shots = payload
        try:
            msg = build_storyboard(shots, image_paths, use_vse=use_vse, append=append_shots)
            self.report({"INFO"}, msg)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class STORYBOARD_OT_clear(Operator):
    """Clear generated storyboard."""
    bl_idname = "storyboard.clear"
    bl_label = "Clear Storyboard"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        from .layout import clear_storyboard

        msg = clear_storyboard()
        self.report({"INFO"}, msg)
        return {"FINISHED"}


# Max length for scene_description (must match StoryboardProps)
SCENE_DESCRIPTION_MAXLEN = 65536


class STORYBOARD_OT_load_text_file(Operator):
    """Load scene descriptions from a text file (preserves all lines; use when paste only gets first line)."""
    bl_idname = "storyboard.load_text_file"
    bl_label = "Load from file"
    bl_options = {"REGISTER"}

    filter_glob: StringProperty(default="*.txt;*.md", options={"HIDDEN"})
    filepath: StringProperty(subtype="FILE_PATH")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        try:
            with open(self.filepath, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError as e:
            self.report({"ERROR"}, f"Could not read file: {e}")
            return {"CANCELLED"}
        text = text.strip()
        if len(text) > SCENE_DESCRIPTION_MAXLEN:
            text = text[:SCENE_DESCRIPTION_MAXLEN]
            self.report({"WARNING"}, f"File truncated to {SCENE_DESCRIPTION_MAXLEN} characters.")
        context.window_manager.storyboard_props.scene_description = text
        self.report({"INFO"}, "Scene descriptions loaded from file.")
        return {"FINISHED"}


def _draw_storyboard_panel(layout, context):
    """Shared panel content (sidebar Item/View tabs)."""
    wm = context.window_manager
    props = wm.storyboard_props
    # Show progress when a background task is running
    progress = getattr(wm, "storyboard_progress", "") or ""
    if progress:
        box = layout.box()
        box.enabled = False
        row = box.row(align=True)
        row.label(text="", icon="TIME")
        row.label(text=progress)
    layout.label(text="Story context (used on every panel, optional):")
    layout.prop(props, "story_context", text="")
    layout.label(text="Shot list (one per line or ---):")
    layout.prop(props, "scene_description", text="")
    layout.operator("storyboard.load_text_file", text="Load from file", icon="FILEBROWSER")
    layout.separator()
    layout.prop(props, "use_vse")
    layout.prop(props, "append_shots")
    layout.separator()
    box = layout.box()
    box.label(text="AI images (optional)", icon="IMAGE_DATA")
    addon = context.preferences.addons.get(ADDON_ID)
    if addon:
        prefs = addon.preferences
        box.prop(prefs, "image_source", text="Source")
        if prefs.image_source == IMAGE_SOURCE_REPLICATE:
            box.prop(prefs, "replicate_model_preset", text="Cloud model")
            if prefs.replicate_model_preset == "custom":
                box.prop(prefs, "replicate_model", text="Owner/name")
            box.label(text="Token: Edit → Preferences → Add-ons", icon="PREFERENCES")
        else:
            box.operator("storyboard.install_ai_deps", text="Install AI dependencies", icon="IMPORT")
            box.label(text="Model & Python: Edit → Preferences → Add-ons", icon="PREFERENCES")
    else:
        box.operator("storyboard.install_ai_deps", text="Install AI dependencies", icon="IMPORT")
    layout.separator()
    row = layout.row(align=True)
    row.operator("storyboard.generate", text="Generate", icon="SEQ_STRIP_DUPLICATE")
    row.operator("storyboard.clear", text="Clear", icon="TRASH")


class STORYBOARD_PT_panel(Panel):
    """Storyboard from Text panel – Item tab."""
    bl_label = "Storyboard from Text"
    bl_idname = "STORYBOARD_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Item"

    def draw(self, context):
        _draw_storyboard_panel(self.layout, context)


class STORYBOARD_PT_panel_view(Panel):
    """Storyboard from Text panel – View tab (Blender 5 and others)."""
    bl_label = "Storyboard from Text"
    bl_idname = "STORYBOARD_PT_panel_view"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "View"

    def draw(self, context):
        _draw_storyboard_panel(self.layout, context)


def register():
    bpy.utils.register_class(STORYBOARD_MT_main)
    bpy.utils.register_class(STORYBOARD_OT_install_ai_deps)
    bpy.utils.register_class(StoryboardAddonPreferences)
    bpy.utils.register_class(StoryboardProps)
    bpy.utils.register_class(STORYBOARD_OT_generate)
    bpy.utils.register_class(STORYBOARD_OT_clear)
    bpy.utils.register_class(STORYBOARD_OT_load_text_file)
    bpy.utils.register_class(STORYBOARD_PT_panel)
    bpy.utils.register_class(STORYBOARD_PT_panel_view)
    bpy.types.WindowManager.storyboard_props = bpy.props.PointerProperty(type=StoryboardProps)
    bpy.types.WindowManager.storyboard_progress = bpy.props.StringProperty(default="")
    # Add "Storyboard from Text" submenu to top bar (Blender 5: TOPBAR_MT_window / TOPBAR_MT_help)
    global _storyboard_menu_owner
    for menu_name in (
        "TOPBAR_MT_window", "TOPBAR_MT_help",  # Blender 5.0
        "WM_MT_window", "HELP_MT_help", "INFO_MT_help",
    ):
        menu = getattr(bpy.types, menu_name, None)
        if menu is not None:
            try:
                menu.append(_draw_storyboard_menu)
                _storyboard_menu_owner = menu
                break
            except Exception:
                pass
    # Also add to 3D Viewport header (bar at top of 3D View – Object, Mesh, ... Storyboard from Text)
    view3d_header = getattr(bpy.types, "VIEW3D_HT_header", None)
    if view3d_header is not None:
        try:
            view3d_header.append(_draw_storyboard_menu)
        except Exception:
            pass


def unregister():
    global _storyboard_menu_owner
    if _storyboard_menu_owner is not None:
        try:
            _storyboard_menu_owner.remove(_draw_storyboard_menu)
        except Exception:
            pass
        _storyboard_menu_owner = None
    view3d_header = getattr(bpy.types, "VIEW3D_HT_header", None)
    if view3d_header is not None:
        try:
            view3d_header.remove(_draw_storyboard_menu)
        except Exception:
            pass
    bpy.utils.unregister_class(STORYBOARD_PT_panel)
    bpy.utils.unregister_class(STORYBOARD_PT_panel_view)
    bpy.utils.unregister_class(STORYBOARD_OT_load_text_file)
    bpy.utils.unregister_class(STORYBOARD_OT_clear)
    bpy.utils.unregister_class(STORYBOARD_OT_generate)
    bpy.utils.unregister_class(StoryboardProps)
    bpy.utils.unregister_class(StoryboardAddonPreferences)
    bpy.utils.unregister_class(STORYBOARD_OT_install_ai_deps)
    bpy.utils.unregister_class(STORYBOARD_MT_main)
    del bpy.types.WindowManager.storyboard_progress
    del bpy.types.WindowManager.storyboard_props
