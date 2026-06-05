"""In-memory vocabulary state (spec §2).

The broker holds the set of emotion/motion ids the *renderer* (YUI) can currently
produce. This is the single source of truth that the Hermes agent validates its
``generate_express`` firing against. State lives in a single module-level instance
that persists for the lifetime of the broker process; it is seeded with the spec
defaults on boot and replaced wholesale whenever YUI publishes via ``update_*_ids``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# VRM blendshape (face) ids — contract.md §1 enum, 10 base emotions. Not used by TTS.
DEFAULT_EMOTION_IDS: list[str] = [
    "neutral",
    "happy",
    "angry",
    "sad",
    "relaxed",
    "surprised",
    "thinking",
    "curious",
    "sleepy",
    "embarrassed",
]

# VRMA (body) registry keys — contract.md §2 model-selectable motions.
# ``drag`` is a client-internal reactive motion (not model-selectable) and is excluded.
DEFAULT_MOTION_IDS: list[str] = ["idle", "happy", "laughing", "shy_point"]


@dataclass
class VocabularyState:
    """The live emotion/motion vocabulary plus a monotonic version counter."""

    emotion_ids: list[str] = field(default_factory=lambda: DEFAULT_EMOTION_IDS[:])
    motion_ids: list[str] = field(default_factory=lambda: DEFAULT_MOTION_IDS[:])
    version: int = 0

    def snapshot(self) -> dict:
        """Return the wire representation shared by ``get_ids`` and the resource."""
        return {
            "emotion_ids": list(self.emotion_ids),
            "motion_ids": list(self.motion_ids),
            "version": self.version,
        }

    def set_emotion_ids(self, ids: list[str]) -> int:
        """Replace the emotion vocabulary and bump the version. Returns new version."""
        self.emotion_ids = list(ids)
        self.version += 1
        return self.version

    def set_motion_ids(self, ids: list[str]) -> int:
        """Replace the motion vocabulary and bump the version. Returns new version."""
        self.motion_ids = list(ids)
        self.version += 1
        return self.version


# Single process-wide instance, seeded with spec defaults so the broker is usable
# before YUI publishes (degrade path in spec §6).
STATE = VocabularyState()
