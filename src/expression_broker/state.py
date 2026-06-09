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

# Emoji -> meaning table for ``emotion_text`` in ``enum`` mode. NOT seeded on boot
# (boot mode is ``free``); YUI publishes this via ``update_emotion_text`` and it is
# also reused by tests / smoke runs. The meaning strings are advisory hints surfaced
# to the agent — only the keys (emoji) are validated against.
DEFAULT_EMOTION_TEXT_MAP: dict[str, str] = {
    "👂": "whisper / close to ear",
    "😮‍💨": "breath / sigh / sleeping breath",
    "⏸️": "pause / silence",
    "🤭": "chuckle / giggle",
    "🥵": "panting / moan / groan",
    "📢": "echo / reverb",
    "😏": "teasing / coaxing",
    "🥺": "trembling / timid",
    "🌬️": "heavy breathing",
    "😮": "gasp",
    "👅": "licking / chewing / wet sound",
    "💋": "lip noise",
    "🫶": "gently / tenderly",
    "😭": "sobbing / crying / sad",
    "😱": "scream / shriek",
    "😪": "sleepily / languid",
    "⏩": "fast-speaking / rapid-fire",
    "📞": "phone / speaker filter",
    "🐢": "slowly",
    "😰": "panicked / nervous / stutter",
    "😆": "joyfully",
    "😠": "angry / displeased / sulking",
    "😲": "surprise / exclamation",
    "🥱": "yawn",
    "😖": "painfully",
    "😟": "worriedly",
    "🫣": "shyly / bashful",
    "🙄": "exasperated",
    "😊": "cheerfully / glad",
    "👌": "backchannel / agreement",
    "🙏": "pleading / begging",
    "🥴": "drunkenly",
    "🎵": "humming",
    "🤐": "muffled",
    "😌": "relieved / content",
    "🤔": "questioning",
    "🥤": "gulp / swallow",
    "🤧": "cough / sniffle / sneeze",
    "😒": "tutting / tongue click",
}


@dataclass
class VocabularyState:
    """The live emotion/motion vocabulary plus a monotonic version counter."""

    emotion_ids: list[str] = field(default_factory=lambda: DEFAULT_EMOTION_IDS[:])
    motion_ids: list[str] = field(default_factory=lambda: DEFAULT_MOTION_IDS[:])
    # emotion_text gate: ``free`` = pass-through (boot default), ``enum`` = only keys
    # of ``emotion_text_map`` are allowed (unknown tokens dropped with a warning).
    emotion_text_mode: str = "free"
    emotion_text_map: dict[str, str] = field(default_factory=dict)
    version: int = 0

    def snapshot(self) -> dict:
        """Return the wire representation shared by ``get_ids`` and the resource."""
        return {
            "emotion_ids": list(self.emotion_ids),
            "motion_ids": list(self.motion_ids),
            "emotion_text_mode": self.emotion_text_mode,
            "emotion_text_map": dict(self.emotion_text_map),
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

    def set_emotion_text(self, mode: str, table: dict[str, str] | None) -> int:
        """Replace the emotion_text mode/table and bump the version. Returns new version.

        In ``free`` mode the table is cleared (emotion_text passes through unvalidated);
        in ``enum`` mode the table's keys become the allowed emotion_text tokens.
        """
        self.emotion_text_mode = mode
        self.emotion_text_map = dict(table) if mode == "enum" and table else {}
        self.version += 1
        return self.version


# Single process-wide instance, seeded with spec defaults so the broker is usable
# before YUI publishes (degrade path in spec §6).
STATE = VocabularyState()
