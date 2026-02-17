# SPDX-License-Identifier: GPL-3.0-or-later
# Blender Storyboard from Text — Addon

bl_info = {
    "name": "Storyboard from Text",
    "author": "blender-storyboard-generator",
    "version": (0, 2, 0),
    "blender": (4, 0, 0),
    "location": "3D Viewport header, or Window/Help menu, or press F3 and type 'Install AI'",
    "description": "Generate a storyboard from text descriptions. Creates B&W panels and cameras.",
    "warning": "",
    "doc_url": "",
    "category": "Sequencer",
}


def register():
    from . import ui
    ui.register()


def unregister():
    from . import ui
    ui.unregister()


if __name__ == "__main__":
    register()
