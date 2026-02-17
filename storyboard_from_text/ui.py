# SPDX-License-Identifier: GPL-3.0-or-later
"""UI panel and operators for Storyboard from Text addon."""

import os
import sys
import tempfile
import bpy
from bpy.types import AddonPreferences, Menu, Panel, Operator, PropertyGroup
from bpy.props import StringProperty, BoolProperty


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


class StoryboardAddonPreferences(AddonPreferences):
    bl_idname = ADDON_ID

    external_python_path: StringProperty(
        name="Python for AI images",
        description="Path to Python with torch/diffusers. Set automatically by 'Install AI dependencies', or use a venv path",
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

    def draw(self, context):
        layout = self.layout
        # One-click: install into Blender's Python and set path
        box = layout.box()
        box.label(text="AI storyboard images (optional)", icon="IMAGE_DATA")
        op = box.operator("storyboard.install_ai_deps", text="Install AI dependencies (into Blender's Python)")
        if _get_blender_python_path():
            box.label(text="Runs once; then Generate will use AI. First run downloads ~4 GB model.", icon="INFO")
        else:
            box.label(text="Use a venv and set 'Python for AI images' below (see README).", icon="INFO")
        layout.separator()
        layout.prop(self, "external_python_path")
        layout.prop(self, "ai_model_id")
        layout.label(text="Leave Python path empty for gray placeholder images only.", icon="INFO")


class STORYBOARD_OT_install_ai_deps(Operator):
    """Install torch, diffusers, etc. into Blender's Python and set the addon to use it. Run once."""
    bl_idname = "storyboard.install_ai_deps"
    bl_label = "Install AI dependencies"
    bl_options = {"REGISTER"}

    def execute(self, context):
        import subprocess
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
        try:
            result = subprocess.run(
                [py_exec, "-m", "pip", "install", "-r", req_path],
                capture_output=True,
                text=True,
                timeout=600,
            )
        except subprocess.TimeoutExpired:
            self.report({"ERROR"}, "Install timed out. Try running pip manually in a terminal.")
            return {"CANCELLED"}
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if result.returncode != 0:
            err = (result.stderr or result.stdout or "").strip()
            self.report(
                {"ERROR"},
                "pip install failed. Blender's Python may be incompatible with PyTorch. Use a venv instead (see README). " + err[:200],
            )
            return {"CANCELLED"}
        prefs = context.preferences.addons[ADDON_ID].preferences
        prefs.external_python_path = py_exec
        self.report({"INFO"}, "AI dependencies installed. Path set. Restart Blender, then use Generate.")
        return {"FINISHED"}


class StoryboardProps(PropertyGroup):
    """Addon properties stored in scene or window manager."""

    scene_description: StringProperty(
        name="Scene Description",
        description="Enter scene/shot descriptions (one per line, or separated by ---)",
        default="Wide shot of a forest clearing.\nCharacter walks into frame from the left.\nClose-up of character's face, worried expression.\nCamera pans to show the empty cabin behind them.",
        maxlen=16384,
    )
    use_vse: BoolProperty(
        name="Use VSE Timeline",
        description="Create one scene per shot and add to Video Sequence Editor (when available)",
        default=True,
    )


class STORYBOARD_OT_generate(Operator):
    """Generate storyboard from text description."""
    bl_idname = "storyboard.generate"
    bl_label = "Generate Storyboard"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        from .parser import parse_scene_description
        from .image_gen import generate_images, run_external_ai_generation
        from .layout import build_storyboard

        props = context.window_manager.storyboard_props
        text = props.scene_description.strip()
        if not text:
            self.report({"WARNING"}, "Enter a scene description first.")
            return {"CANCELLED"}

        shots = parse_scene_description(text)
        if not shots:
            self.report({"WARNING"}, "No shots found. Use one line per shot or separate with ---")
            return {"CANCELLED"}

        output_dir = tempfile.mkdtemp(prefix="blender_storyboard_")
        prefs = context.preferences.addons[ADDON_ID].preferences
        python_path = (prefs.external_python_path or "").strip()
        script_path = os.path.join(os.path.dirname(__file__), "standalone_image_gen.py")

        try:
            if python_path and os.path.isfile(python_path) and os.path.isfile(script_path):
                image_paths = run_external_ai_generation(
                    shots,
                    output_dir,
                    python_exe=python_path,
                    script_path=script_path,
                    model_id=(prefs.ai_model_id or "runwayml/stable-diffusion-v1-5").strip(),
                )
            else:
                image_paths = generate_images(shots, output_dir)
            msg = build_storyboard(shots, image_paths, use_vse=props.use_vse)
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


def _draw_storyboard_panel(layout, context):
    """Shared panel content (sidebar Item/View tabs)."""
    wm = context.window_manager
    props = wm.storyboard_props
    layout.prop(props, "scene_description", text="")
    layout.separator()
    layout.prop(props, "use_vse")
    layout.separator()
    box = layout.box()
    box.label(text="AI images (optional)", icon="IMAGE_DATA")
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
    bpy.utils.register_class(STORYBOARD_PT_panel)
    bpy.utils.register_class(STORYBOARD_PT_panel_view)
    bpy.types.WindowManager.storyboard_props = bpy.props.PointerProperty(type=StoryboardProps)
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
    bpy.utils.unregister_class(STORYBOARD_OT_clear)
    bpy.utils.unregister_class(STORYBOARD_OT_generate)
    bpy.utils.unregister_class(StoryboardProps)
    bpy.utils.unregister_class(StoryboardAddonPreferences)
    bpy.utils.unregister_class(STORYBOARD_OT_install_ai_deps)
    bpy.utils.unregister_class(STORYBOARD_MT_main)
    del bpy.types.WindowManager.storyboard_props
