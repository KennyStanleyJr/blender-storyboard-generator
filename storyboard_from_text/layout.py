# SPDX-License-Identifier: GPL-3.0-or-later
"""
Create storyboard layout in Blender: planes, cameras, VSE strips.

Uses Blender's built-in storyboard workflow when possible (VSE + one scene per shot),
with fallback to single-scene grid.
"""

import bmesh
import os
import bpy
from typing import List, Optional

from .parser import ShotDescriptor


# Layout constants (Blender units)
PANEL_ASPECT = 16 / 9
PANEL_WIDTH = 3.0  # meters
PANEL_HEIGHT = PANEL_WIDTH / PANEL_ASPECT
GRID_SPACING = 6.0  # spacing between panel centers
CAMERA_DISTANCE = 4.2


def _make_plane_mesh(width: float, height: float) -> bpy.types.Mesh:
    """Create a plane mesh with given width/height (centered at origin) and UV map for image texture."""
    hw, hh = width / 2, height / 2
    verts = [(-hw, -hh, 0), (hw, -hh, 0), (hw, hh, 0), (-hw, hh, 0)]
    faces = [(0, 1, 2, 3)]
    mesh = bpy.data.meshes.new("Storyboard_Plane")
    mesh.from_pydata(verts, [], faces)

    # Add UV map so image textures display correctly (required for Image Texture node)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    # UVs: bottom-left (0,0), bottom-right (1,0), top-right (1,1), top-left (0,1)
    uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for face in bm.faces:
        for i, loop in enumerate(face.loops):
            loop[uv_layer].uv = uvs[i]
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def _make_material_with_image(image_path: str, mat_name: str) -> bpy.types.Material:
    """Create a material with image texture."""
    mat = bpy.data.materials.new(name=mat_name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (300, 0)
    princ = nodes.new("ShaderNodeBsdfPrincipled")
    princ.location = (0, 0)
    tex = nodes.new("ShaderNodeTexImage")
    tex.location = (-300, 0)
    # Normalize path: absolute and forward slashes (Blender prefers these on Windows)
    path_abs = os.path.abspath(os.path.normpath(image_path))
    path_for_blender = path_abs.replace("\\", "/")
    img = None
    if os.path.isfile(path_abs):
        try:
            # check_existing=False so we load from this path; reusing existing can point at old temp paths
            img = bpy.data.images.load(path_for_blender, check_existing=False)
            if hasattr(img, "reload"):
                img.reload()
        except RuntimeError as e:
            print(f"[Storyboard] Could not load image {path_for_blender}: {e}")
    else:
        print(f"[Storyboard] Image file not found: {path_abs}")
    if img is None:
        img = bpy.data.images.new("placeholder", 1, 1)
    tex.image = img
    links.new(tex.outputs["Color"], princ.inputs["Base Color"])
    links.new(princ.outputs["BSDF"], output.inputs["Surface"])
    return mat


def _ensure_storyboard_collection() -> bpy.types.Collection:
    """Get or create the main Storyboard collection."""
    coll_name = "Storyboard"
    if coll_name in bpy.data.collections:
        return bpy.data.collections[coll_name]
    coll = bpy.data.collections.new(coll_name)
    bpy.context.scene.collection.children.link(coll)
    return coll


def _clear_storyboard():
    """Remove existing storyboard scenes and collection contents."""
    # Remove shot scenes we created (custom property may not exist in older Blender)
    to_remove = []
    for s in bpy.data.scenes:
        if s.name.startswith("Shot_"):
            if s.get("storyboard_generated", False):
                to_remove.append(s)
    for s in to_remove:
        bpy.data.scenes.remove(s, do_unlink=True)

    # Clear Storyboard collection
    coll_name = "Storyboard"
    if coll_name in bpy.data.collections:
        coll = bpy.data.collections[coll_name]
        for obj in list(coll.objects):
            bpy.data.objects.remove(obj, do_unlink=True)


def _find_edit_scene_with_vse() -> Optional[bpy.types.Scene]:
    """Find a scene with a Sequencer, or None (we'll use grid layout)."""
    for scene in bpy.data.scenes:
        if scene.sequence_editor:
            return scene
    return None


def _create_shot_scene(
    shot: ShotDescriptor,
    image_path: str,
    base_scene: bpy.types.Scene,
) -> bpy.types.Scene:
    """Create one scene for a shot: plane with image, camera."""
    scene_name = f"Shot_{shot.index:03d}"
    scene = bpy.data.scenes.new(scene_name)
    scene["storyboard_generated"] = True

    scene.render.resolution_x = base_scene.render.resolution_x
    scene.render.resolution_y = base_scene.render.resolution_y

    # Create plane with image texture (no bpy.ops - pure data API)
    mesh = _make_plane_mesh(PANEL_WIDTH, PANEL_HEIGHT)
    plane = bpy.data.objects.new(f"Storyboard_Image_{shot.index:03d}", mesh)
    scene.collection.objects.link(plane)
    plane.location = (0, 0, 0)

    mat = _make_material_with_image(image_path, f"Storyboard_Mat_{shot.index:03d}")
    plane.data.materials.append(mat)

    # Add camera
    cam_data = bpy.data.cameras.new(f"Storyboard_Cam_{shot.index:03d}")
    cam_obj = bpy.data.objects.new(f"Storyboard_Cam_{shot.index:03d}", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = (0, 0, CAMERA_DISTANCE)
    cam_obj.rotation_euler = (0, 0, 0)
    scene.camera = cam_obj

    return scene


def _add_vse_strips(edit_scene: bpy.types.Scene, shot_scenes: List[bpy.types.Scene], strip_length: int = 48):
    """Add Scene strips to the VSE in order."""
    if not edit_scene.sequence_editor:
        edit_scene.sequence_editor_create()
    seq = edit_scene.sequence_editor
    strips = seq.strips if hasattr(seq, "strips") else seq.sequences  # Blender 4.x uses strips
    channel = 1
    start_frame = 1
    for scene in shot_scenes:
        strip = strips.new_scene(
            name=scene.name,
            scene=scene,
            channel=channel,
            frame_start=start_frame,
        )
        strip.frame_final_duration = strip_length
        start_frame += strip_length


def _create_grid_layout(
    shots: List[ShotDescriptor],
    image_paths: List[str],
    scene: bpy.types.Scene,
) -> None:
    """Fallback: single scene with grid of planes and cameras."""
    coll = _ensure_storyboard_collection()
    if coll.name not in [c.name for c in scene.collection.children]:
        scene.collection.children.link(coll)

    n = len(shots)
    cols = max(1, int(n ** 0.5))
    rows = (n + cols - 1) // cols

    for i, (shot, path) in enumerate(zip(shots, image_paths)):
        row = i // cols
        col = i % cols
        ox = col * GRID_SPACING
        oy = row * GRID_SPACING

        mesh = _make_plane_mesh(PANEL_WIDTH, PANEL_HEIGHT)
        plane = bpy.data.objects.new(f"Storyboard_Image_{shot.index:03d}", mesh)
        coll.objects.link(plane)
        plane.location = (ox, oy, 0)

        mat = _make_material_with_image(path, f"Storyboard_Mat_{shot.index:03d}")
        plane.data.materials.append(mat)

        cam_data = bpy.data.cameras.new(f"Storyboard_Cam_{shot.index:03d}")
        cam_obj = bpy.data.objects.new(f"Storyboard_Cam_{shot.index:03d}", cam_data)
        coll.objects.link(cam_obj)
        cam_obj.location = (ox, oy, CAMERA_DISTANCE)


def _create_vse_layout(
    shots: List[ShotDescriptor],
    image_paths: List[str],
    base_scene: bpy.types.Scene,
    edit_scene: bpy.types.Scene,
) -> None:
    """Create one scene per shot and add Scene strips to VSE."""
    shot_scenes: List[bpy.types.Scene] = []
    for shot, path in zip(shots, image_paths):
        sc = _create_shot_scene(shot, path, base_scene)
        shot_scenes.append(sc)
    _add_vse_strips(edit_scene, shot_scenes)
    # Switch to edit scene so user sees the VSE
    bpy.context.window.scene = edit_scene


def build_storyboard(
    shots: List[ShotDescriptor],
    image_paths: List[str],
    use_vse: bool = True,
) -> str:
    """
    Build the storyboard in Blender.

    If use_vse and Edit scene with VSE exists: one scene per shot + VSE strips.
    Else: single-scene grid layout.

    Returns a status message.
    """
    _clear_storyboard()

    if not shots or not image_paths:
        return "No shots to create."

    base_scene = bpy.context.scene
    edit_scene = _find_edit_scene_with_vse()
    if use_vse and not edit_scene:
        base_scene.sequence_editor_create()
        edit_scene = base_scene

    if edit_scene and use_vse:
        _create_vse_layout(shots, image_paths, base_scene, edit_scene)
        return f"Created {len(shots)} shot scenes and VSE strips. View in Sequencer."
    else:
        _create_grid_layout(shots, image_paths, base_scene)
        return f"Created grid layout with {len(shots)} panels. (Tip: Use File → New → Storyboarding for VSE timeline.)"


def clear_storyboard() -> str:
    """Remove generated storyboard content."""
    _clear_storyboard()
    return "Storyboard cleared."
