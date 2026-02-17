# SPDX-License-Identifier: GPL-3.0-or-later
"""Parse scene description text into shot descriptors."""

import re
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class ShotDescriptor:
    """A single shot parsed from the description."""
    index: int
    label: str
    description: str
    shot_type: Optional[str] = None  # e.g. WIDE, CLOSE-UP
    angle: Optional[str] = None
    movement: Optional[str] = None  # e.g. PAN LEFT, TILT UP


# Optional keywords for shot type detection (case-insensitive)
SHOT_TYPE_KEYWORDS = [
    "extreme close-up", "extreme closeup", "extreme close up",
    "close-up", "closeup", "close up",
    "medium shot", "medium",
    "wide shot", "wide",
    "over-the-shoulder", "over the shoulder", "ots",
    "establishing shot", "establishing",
]
MOVEMENT_KEYWORDS = [
    "pan left", "pan right", "pan",
    "tilt up", "tilt down", "tilt",
    "dolly in", "dolly out", "dolly",
    "zoom in", "zoom out", "zoom",
    "static", "track",
]


def _detect_shot_type(text: str) -> Optional[str]:
    """Detect shot type keyword in text."""
    lower = text.lower()
    for kw in SHOT_TYPE_KEYWORDS:
        if kw in lower:
            return kw
    return None


def _detect_movement(text: str) -> Optional[str]:
    """Detect movement keyword in text."""
    lower = text.lower()
    for kw in MOVEMENT_KEYWORDS:
        if kw in lower:
            return kw
    return None


def _extract_label_and_description(line: str, index: int) -> tuple[str, str]:
    """
    Extract optional label (e.g. shot number) and description from a line.
    Handles formats like "1. Interior – Kitchen" or "SHOT 1: Wide shot of forest"
    """
    line = line.strip()
    if not line:
        return str(index + 1), ""

    # "SHOT n:" or "Shot n:"
    m = re.match(r"^shot\s*(\d+)\s*:\s*(.+)$", line, re.IGNORECASE)
    if m:
        return m.group(1), m.group(2).strip()

    # "n. Description" or "n) Description"
    m = re.match(r"^(\d+)[.)]\s*(.+)$", line)
    if m:
        return m.group(1), m.group(2).strip()

    return str(index + 1), line


def parse_scene_description(text: str) -> List[ShotDescriptor]:
    """
    Parse user text into a list of shot descriptors.

    Supports:
    - One line per shot (newline-separated)
    - Delimiter "---" between shots
    - Optional "SHOT n:" or "n. " prefix
    """
    if not text or not text.strip():
        return []

    # Split by delimiter or newlines
    parts: List[str] = []
    for block in text.split("---"):
        block = block.strip()
        if not block:
            continue
        # Each line in block can be a shot
        for line in block.split("\n"):
            line = line.strip()
            if line:
                parts.append(line)

    shots: List[ShotDescriptor] = []
    for i, line in enumerate(parts):
        label, desc = _extract_label_and_description(line, i)
        shot_type = _detect_shot_type(desc) if desc else None
        movement = _detect_movement(desc) if desc else None

        shots.append(ShotDescriptor(
            index=i,
            label=label,
            description=desc,
            shot_type=shot_type,
            angle=None,  # Could be extended later
            movement=movement,
        ))

    return shots
