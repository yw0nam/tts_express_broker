"""Unit tests for the Expression Broker validation gate and vocabulary publishing.

The FastMCP ``@mcp.tool()`` decorator returns the underlying function, so we call
``server.generate_express`` etc. directly. Module-level ``STATE`` is reset before each
test to keep cases independent.
"""

from __future__ import annotations

import pytest

from expression_broker import server, state
from expression_broker.state import (
    DEFAULT_EMOTION_IDS,
    DEFAULT_EMOTION_TEXT_MAP,
    DEFAULT_MOTION_IDS,
)


class FakeSession:
    """Records resource-updated notifications instead of sending them over the wire."""

    def __init__(self) -> None:
        self.updated: list[str] = []

    async def send_resource_updated(self, uri) -> None:
        self.updated.append(str(uri))


class FakeContext:
    def __init__(self) -> None:
        self.session = FakeSession()


@pytest.fixture(autouse=True)
def reset_state():
    """Reset the module-level vocabulary to defaults before each test."""
    state.STATE.emotion_ids = DEFAULT_EMOTION_IDS[:]
    state.STATE.motion_ids = DEFAULT_MOTION_IDS[:]
    state.STATE.emotion_text_mode = "free"
    state.STATE.emotion_text_map = {}
    state.STATE.version = 0
    yield


# --- generate_express: the validation gate -------------------------------------

def test_generate_express_valid_emotion_is_echoed():
    result = server.generate_express(emotion_id="happy")
    assert result["ok"] is True
    assert result["applied"]["emotion_id"] == "happy"
    assert result["warnings"] == []


def test_generate_express_valid_motion_is_echoed():
    result = server.generate_express(motion_id="laughing")
    assert result["ok"] is True
    assert result["applied"]["motion_id"] == "laughing"
    assert result["warnings"] == []


def test_generate_express_unknown_emotion_dropped_with_warning():
    result = server.generate_express(emotion_id="ecstatic")
    assert result["ok"] is True  # never blocks speech
    assert result["applied"]["emotion_id"] is None
    assert len(result["warnings"]) == 1
    assert "ecstatic" in result["warnings"][0]


def test_generate_express_unknown_motion_dropped_with_warning():
    result = server.generate_express(motion_id="backflip")
    assert result["ok"] is True
    assert result["applied"]["motion_id"] is None
    assert any("backflip" in w for w in result["warnings"])


def test_generate_express_mixed_valid_and_invalid():
    result = server.generate_express(emotion_id="sad", motion_id="backflip")
    assert result["ok"] is True
    assert result["applied"]["emotion_id"] == "sad"
    assert result["applied"]["motion_id"] is None
    assert len(result["warnings"]) == 1


def test_generate_express_emotion_text_passes_through_unvalidated():
    result = server.generate_express(emotion_text="[whisper in small voice] [excited]")
    assert result["ok"] is True
    assert result["applied"]["emotion_text"] == "[whisper in small voice] [excited]"
    assert result["warnings"] == []


def test_generate_express_all_omitted():
    result = server.generate_express()
    assert result["ok"] is True
    assert result["applied"] == {
        "emotion_id": None,
        "motion_id": None,
        "emotion_text": None,
    }
    assert result["warnings"] == []


# --- get_ids -------------------------------------------------------------------

def test_get_ids_returns_defaults():
    snap = server.get_ids()
    assert snap["emotion_ids"] == DEFAULT_EMOTION_IDS
    assert snap["motion_ids"] == DEFAULT_MOTION_IDS
    assert snap["emotion_text_mode"] == "free"
    assert snap["emotion_text_map"] == {}
    assert snap["version"] == 0


# --- update_emotion_ids / update_motion_ids ------------------------------------

async def test_update_emotion_ids_replaces_and_bumps_version():
    ctx = FakeContext()
    result = await server.update_emotion_ids(["neutral", "happy"], ctx)
    assert result == {"ok": True, "version": 1}
    assert server.get_ids()["emotion_ids"] == ["neutral", "happy"]
    assert ctx.session.updated == [server.VOCABULARY_URI]


async def test_update_motion_ids_replaces_and_bumps_version():
    ctx = FakeContext()
    result = await server.update_motion_ids(["idle"], ctx)
    assert result == {"ok": True, "version": 1}
    assert server.get_ids()["motion_ids"] == ["idle"]
    assert ctx.session.updated == [server.VOCABULARY_URI]


async def test_successive_updates_increment_version():
    ctx = FakeContext()
    await server.update_emotion_ids(["happy"], ctx)
    await server.update_motion_ids(["idle"], ctx)
    assert server.get_ids()["version"] == 2


@pytest.mark.parametrize("bad", [[], "happy", [""], ["ok", 3], None])
async def test_update_emotion_ids_rejects_invalid_input(bad):
    ctx = FakeContext()
    result = await server.update_emotion_ids(bad, ctx)
    assert result["ok"] is False
    assert "error" in result
    # state unchanged: still defaults, version still 0, no notification sent
    assert server.get_ids()["emotion_ids"] == DEFAULT_EMOTION_IDS
    assert server.get_ids()["version"] == 0
    assert ctx.session.updated == []


# --- update_emotion_text -------------------------------------------------------

async def test_update_emotion_text_enum_replaces_and_notifies():
    ctx = FakeContext()
    table = {"👂": "whisper", "😆": "joyfully"}
    result = await server.update_emotion_text("enum", table, ctx)
    assert result == {"ok": True, "version": 1}
    snap = server.get_ids()
    assert snap["emotion_text_mode"] == "enum"
    assert snap["emotion_text_map"] == table
    assert ctx.session.updated == [server.VOCABULARY_URI]


async def test_update_emotion_text_free_clears_table():
    ctx = FakeContext()
    await server.update_emotion_text("enum", {"👂": "whisper"}, ctx)
    result = await server.update_emotion_text("free", None, ctx)
    assert result == {"ok": True, "version": 2}
    snap = server.get_ids()
    assert snap["emotion_text_mode"] == "free"
    assert snap["emotion_text_map"] == {}


@pytest.mark.parametrize(
    "mode,table",
    [
        ("enum", {}),  # empty table
        ("enum", None),  # missing table
        ("enum", ["👂"]),  # not a dict
        ("enum", {"👂": ""}),  # empty value
        ("enum", {"": "x"}),  # empty key
        ("enum", {"👂": 3}),  # non-string value
        ("strict", {"👂": "whisper"}),  # bad mode
    ],
)
async def test_update_emotion_text_rejects_invalid_input(mode, table):
    ctx = FakeContext()
    result = await server.update_emotion_text(mode, table, ctx)
    assert result["ok"] is False
    assert "error" in result
    # state unchanged: still free/empty, version still 0, no notification sent
    snap = server.get_ids()
    assert snap["emotion_text_mode"] == "free"
    assert snap["emotion_text_map"] == {}
    assert snap["version"] == 0
    assert ctx.session.updated == []


# --- generate_express in enum mode ---------------------------------------------

def _set_enum_mode(table=None):
    state.STATE.emotion_text_mode = "enum"
    state.STATE.emotion_text_map = dict(table) if table else dict(DEFAULT_EMOTION_TEXT_MAP)


def test_enum_mode_known_emoji_passes():
    _set_enum_mode()
    result = server.generate_express(emotion_text="👂")
    assert result["ok"] is True
    assert result["applied"]["emotion_text"] == "👂"
    assert result["warnings"] == []
    assert "emotion_text_table" not in result


def test_enum_mode_combined_known_emoji_join():
    _set_enum_mode()
    result = server.generate_express(emotion_text="👂🥺")
    assert result["applied"]["emotion_text"] == "👂🥺"
    assert result["warnings"] == []


def test_enum_mode_combining_sequence_emoji_match():
    # ZWJ (😮‍💨) and variation-selector (⏸️) keys must match as single tokens.
    _set_enum_mode()
    result = server.generate_express(emotion_text="😮‍💨⏸️")
    assert result["applied"]["emotion_text"] == "😮‍💨⏸️"
    assert result["warnings"] == []


def test_enum_mode_partial_match_drops_unknown_and_returns_table():
    _set_enum_mode()
    result = server.generate_express(emotion_text="👂[whisper]")
    assert result["ok"] is True
    assert result["applied"]["emotion_text"] == "👂"  # known token kept
    assert len(result["warnings"]) == 1
    assert "[whisper]" in result["warnings"][0]
    assert result["emotion_text_table"] == DEFAULT_EMOTION_TEXT_MAP


def test_enum_mode_all_unknown_yields_none():
    _set_enum_mode()
    result = server.generate_express(emotion_text="[whisper] [excited]")
    assert result["ok"] is True
    assert result["applied"]["emotion_text"] is None
    assert len(result["warnings"]) == 1
    assert result["emotion_text_table"] == DEFAULT_EMOTION_TEXT_MAP


def test_enum_mode_omitted_emotion_text_no_warning():
    _set_enum_mode()
    result = server.generate_express(emotion_id="happy")
    assert result["applied"]["emotion_text"] is None
    assert result["warnings"] == []
    assert "emotion_text_table" not in result
