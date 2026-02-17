# SPDX-License-Identifier: GPL-3.0-or-later
"""
Create storyboard layout in Blender: planes, cameras, VSE strips.

Uses Blender's built-in storyboard workflow when possible (VSE + one scene per shot),
with fallback to single-scene grid.
"""

import bmesh
import os
import bpy
from dataclasses import replace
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


def _parse_shot_index_from_name(name: str, prefix: str) -> Optional[int]:
    """Extract numeric shot index from a name like 'Shot_003' or 'Storyboard_Image_003.001'. Returns None if not parseable."""
    try:
        if name.startswith(prefix):
            suffix = name[len(prefix):].split(".")[0].strip()
            if suffix.isdigit():
                return int(suffix)
    except (ValueError, IndexError):
        pass
    return None


def _unique_data_name(collection, base_name: str) -> str:
    """Return base_name or base_name.001, .002, ... so it does not exist in collection (bpy.data.scenes, .cameras, .materials, .meshes)."""
    name = base_name
    if name not in collection:
        return name
    i = 1
    while f"{base_name}.{i:03d}" in collection:
        i += 1
    return f"{base_name}.{i:03d}"


def _get_max_existing_shot_index() -> int:
    """Return the highest shot index among existing storyboard content (Shot_ scenes or Storyboard collection)."""
    max_idx = -1
    # Check Shot_XXX scenes (include any Shot_ scene so we don't overwrite)
    for s in bpy.data.scenes:
        if s.name.startswith("Shot_"):
            idx = _parse_shot_index_from_name(s.name, "Shot_")
            if idx is not None:
                max_idx = max(max_idx, idx)
    # Check Storyboard collection (grid layout)
    coll_name = "Storyboard"
    if coll_name in bpy.data.collections:
        coll = bpy.data.collections[coll_name]
        for obj in coll.objects:
            for prefix in ("Storyboard_Image_", "Storyboard_Cam_"):
                idx = _parse_shot_index_from_name(obj.name, prefix)
                if idx is not None:
                    max_idx = max(max_idx, idx)
                    break
    return max_idx


def _get_vse_last_frame_end(edit_scene: bpy.types.Scene, strip_length: int = 48) -> int:
    """Return the frame after the last strip in the VSE, or 1 if empty."""
    seq = getattr(edit_scene, "sequence_editor", None)
    if not seq:
        return 1
    strips = seq.strips if hasattr(seq, "strips") else getattr(seq, "sequences", None)
    if not strips:
        return 1
    end = 1
    try:
        for s in strips:
            start = getattr(s, "frame_start", None) or getattr(s, "frame_final_start", None) or 1
            duration = getattr(s, "frame_final_duration", None) or getattr(s, "frame_duration", None) or strip_length
            if isinstance(start, (int, float)) and isinstance(duration, (int, float)):
                end = max(end, int(start) + int(duration))
    except (TypeError, AttributeError):
        pass
    return end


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
    use_unique_names: bool = False,
) -> bpy.types.Scene:
    """Create one scene for a shot: plane with image, camera. use_unique_names=True avoids duplicate datablock names when appending."""
    base_scene_name = f"Shot_{shot.index:03d}"
    scene_name = _unique_data_name(bpy.data.scenes, base_scene_name) if use_unique_names else base_scene_name
    scene = bpy.data.scenes.new(scene_name)
    scene["storyboard_generated"] = True

    scene.render.resolution_x = base_scene.render.resolution_x
    scene.render.resolution_y = base_scene.render.resolution_y

    # Create plane with image texture (no bpy.ops - pure data API)
    mesh = _make_plane_mesh(PANEL_WIDTH, PANEL_HEIGHT)
    plane = bpy.data.objects.new(f"Storyboard_Image_{shot.index:03d}", mesh)
    scene.collection.objects.link(plane)
    plane.location = (0, 0, 0)

    mat_base = f"Storyboard_Mat_{shot.index:03d}"
    mat_name = _unique_data_name(bpy.data.materials, mat_base) if use_unique_names else mat_base
    mat = _make_material_with_image(image_path, mat_name)
    plane.data.materials.append(mat)

    # Add camera
    cam_base = f"Storyboard_Cam_{shot.index:03d}"
    cam_name = _unique_data_name(bpy.data.cameras, cam_base) if use_unique_names else cam_base
    cam_data = bpy.data.cameras.new(cam_name)
    cam_obj = bpy.data.objects.new(cam_name, cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = (0, 0, CAMERA_DISTANCE)
    cam_obj.rotation_euler = (0, 0, 0)
    scene.camera = cam_obj

    return scene


def _add_vse_strips(
    edit_scene: bpy.types.Scene,
    shot_scenes: List[bpy.types.Scene],
    strip_length: int = 48,
    frame_start: Optional[int] = None,
):
    """Add Scene strips to the VSE in order. If frame_start is None, use 1 (or after last strip when appending)."""
    if not edit_scene.sequence_editor:
        edit_scene.sequence_editor_create()
    seq = edit_scene.sequence_editor
    strips = seq.strips if hasattr(seq, "strips") else seq.sequences  # Blender 4.x uses strips
    channel = 1
    if frame_start is None:
        frame_start = _get_vse_last_frame_end(edit_scene, strip_length)
    start_frame = frame_start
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
    index_offset: int = 0,
    use_unique_names: bool = False,
) -> None:
    """Fallback: single scene with grid of planes and cameras. index_offset > 0 when appending."""
    coll = _ensure_storyboard_collection()
    if coll.name not in [c.name for c in scene.collection.children]:
        scene.collection.children.link(coll)

    n = len(shots)
    total = index_offset + n
    cols = max(1, int(total ** 0.5))
    rows = (total + cols - 1) // cols

    for i, (shot, path) in enumerate(zip(shots, image_paths)):
        grid_idx = index_offset + i
        row = grid_idx // cols
        col = grid_idx % cols
        ox = col * GRID_SPACING
        oy = row * GRID_SPACING

        mesh = _make_plane_mesh(PANEL_WIDTH, PANEL_HEIGHT)
        plane = bpy.data.objects.new(f"Storyboard_Image_{shot.index:03d}", mesh)
        coll.objects.link(plane)
        plane.location = (ox, oy, 0)

        mat_base = f"Storyboard_Mat_{shot.index:03d}"
        mat_name = _unique_data_name(bpy.data.materials, mat_base) if use_unique_names else mat_base
        mat = _make_material_with_image(path, mat_name)
        plane.data.materials.append(mat)

        cam_base = f"Storyboard_Cam_{shot.index:03d}"
        cam_name = _unique_data_name(bpy.data.cameras, cam_base) if use_unique_names else cam_base
        cam_data = bpy.data.cameras.new(cam_name)
        cam_obj = bpy.data.objects.new(cam_name, cam_data)
        coll.objects.link(cam_obj)
        cam_obj.location = (ox, oy, CAMERA_DISTANCE)


def _create_vse_layout(
    shots: List[ShotDescriptor],
    image_paths: List[str],
    base_scene: bpy.types.Scene,
    edit_scene: bpy.types.Scene,
    frame_start: Optional[int] = None,
    use_unique_names: bool = False,
) -> None:
    """Create one scene per shot and add Scene strips to VSE. frame_start=1 for replace, None for append."""
    shot_scenes: List[bpy.types.Scene] = []
    for shot, path in zip(shots, image_paths):
        sc = _create_shot_scene(shot, path, base_scene, use_unique_names=use_unique_names)
        shot_scenes.append(sc)
    _add_vse_strips(edit_scene, shot_scenes, frame_start=frame_start)
    # Switch to edit scene so user sees the VSE
    bpy.context.window.scene = edit_scene


def build_storyboard(
    shots: List[ShotDescriptor],
    image_paths: List[str],
    use_vse: bool = True,
    append: bool = False,
) -> str:
    """
    Build the storyboard in Blender.

    If use_vse and Edit scene with VSE exists: one scene per shot + VSE strips.
    Else: single-scene grid layout.

    If append=True, adds new shots/images to existing ones instead of replacing.
    Returns a status message.
    """
    if not append:
        _clear_storyboard()

    if not shots or not image_paths:
        return "No shots to create."

    # When appending, renumber shots to continue after existing content
    index_offset = 0
    if append:
        index_offset = _get_max_existing_shot_index() + 1
        shots = [replace(s, index=index_offset + i) for i, s in enumerate(shots)]

    base_scene = bpy.context.scene
    edit_scene = _find_edit_scene_with_vse()
    if use_vse and not edit_scene:
        base_scene.sequence_editor_create()
        edit_scene = base_scene

    frame_start = None if append else 1
    if edit_scene and use_vse:
        _create_vse_layout(shots, image_paths, base_scene, edit_scene, frame_start=frame_start, use_unique_names=append)
        action = "Appended" if append else "Created"
        return f"{action} {len(shots)} shot scenes and VSE strips. View in Sequencer."
    else:
        _create_grid_layout(shots, image_paths, base_scene, index_offset=index_offset, use_unique_names=append)
        action = "Appended" if append else "Created"
        return f"{action} grid layout with {len(shots)} panels. (Tip: Use File → New → Storyboarding for VSE timeline.)"


def clear_storyboard() -> str:
    """Remove generated storyboard content."""
    _clear_storyboard()
    return "Storyboard cleared."
