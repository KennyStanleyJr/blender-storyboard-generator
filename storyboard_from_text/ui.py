# SPDX-License-Identifier: GPL-3.0-or-later
"""UI panel and operators for Storyboard from Text addon."""

import tempfile
import bpy
from bpy.types import Panel, Operator, PropertyGroup
from bpy.props import StringProperty, BoolProperty


ADDON_ID = "storyboard_from_text"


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
        from .image_gen import generate_images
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

        # Generate placeholder images to temp dir
        output_dir = tempfile.mkdtemp(prefix="blender_storyboard_")
        try:
            image_paths = generate_images(shots, output_dir)
            msg = build_storyboard(shots, image_paths, use_vse=props.use_vse)
            self.report({"INFO"}, msg)
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        # Note: temp dir is left on disk; could clean up after load, but images are
        # loaded into Blender so paths need to stay valid if Blender references them.
        # Blender embeds loaded images by default when packing. For temp files,
        # consider using bpy.data.images[].pack() to embed, then we could delete temp.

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


class STORYBOARD_PT_panel(Panel):
    """Storyboard from Text panel in the sidebar."""
    bl_label = "Storyboard from Text"
    bl_idname = "STORYBOARD_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Storyboard"

    def draw(self, context):
        layout = self.layout
        wm = context.window_manager
        props = wm.storyboard_props

        layout.prop(props, "scene_description", text="")
        layout.separator()

        layout.prop(props, "use_vse")
        layout.separator()

        row = layout.row(align=True)
        row.operator("storyboard.generate", text="Generate", icon="SEQ_STRIP_DUPLICATE")
        row.operator("storyboard.clear", text="Clear", icon="TRASH")


def register():
    bpy.utils.register_class(StoryboardProps)
    bpy.utils.register_class(STORYBOARD_OT_generate)
    bpy.utils.register_class(STORYBOARD_OT_clear)
    bpy.utils.register_class(STORYBOARD_PT_panel)
    bpy.types.WindowManager.storyboard_props = bpy.props.PointerProperty(type=StoryboardProps)


def unregister():
    bpy.utils.unregister_class(STORYBOARD_PT_panel)
    bpy.utils.unregister_class(STORYBOARD_OT_clear)
    bpy.utils.unregister_class(STORYBOARD_OT_generate)
    bpy.utils.unregister_class(StoryboardProps)
    del bpy.types.WindowManager.storyboard_props
