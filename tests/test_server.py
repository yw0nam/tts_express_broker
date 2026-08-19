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
        "caption": None,
    }
    assert result["warnings"] == []


# --- generate_express: caption ---------------------------------------------------

def test_generate_express_caption_passes_through():
    result = server.generate_express(caption="落ち着いた低めの女性の声。丁寧で穏やかな話し方。")
    assert result["ok"] is True
    assert result["applied"]["caption"] == "落ち着いた低めの女性の声。丁寧で穏やかな話し方。"
    assert result["warnings"] == []


def test_generate_express_caption_defaults_to_none():
    result = server.generate_express(emotion_id="happy")
    assert result["applied"]["caption"] is None
    assert result["warnings"] == []


def test_generate_express_caption_whitespace_only_becomes_none():
    result = server.generate_express(caption="   ")
    assert result["ok"] is True
    assert result["applied"]["caption"] is None
    assert result["warnings"] == []


def test_generate_express_caption_over_max_len_is_truncated_with_warning():
    caption = "あ" * 250
    result = server.generate_express(caption=caption)
    assert result["ok"] is True
    assert result["applied"]["caption"] == "あ" * 200
    assert len(result["applied"]["caption"]) == 200
    assert len(result["warnings"]) == 1
    assert "200" in result["warnings"][0]


def test_generate_express_caption_independent_of_emotion_text_enum_mode():
    _set_enum_mode()
    result = server.generate_express(
        emotion_text="👂[whisper]", caption="優しく囁くような声。"
    )
    assert result["ok"] is True
    assert result["applied"]["emotion_text"] == "👂"  # enum gate applies independently
    assert result["applied"]["caption"] == "優しく囁くような声。"  # caption untouched by enum gate
    assert len(result["warnings"]) == 1  # only the emotion_text drop warning
    assert "[whisper]" in result["warnings"][0]


# --- get_ids -------------------------------------------------------------------

def test_get_ids_returns_defaults():
    snap = server.get_ids()
    assert snap["emotion_ids"] == DEFAULT_EMOTION_IDS
    assert snap["motion_ids"] == DEFAULT_MOTION_IDS
    assert snap["emotion_text_mode"] == "free"
    assert snap["emotion_text_map"] == {}
    assert snap["version"] == 0


# --- update_emotion_ids / update_motion_ids ------------------------------------

def test_update_emotion_ids_replaces_and_bumps_version():
    result = server.update_emotion_ids(["neutral", "happy"])
    assert result == {"ok": True, "version": 1}
    assert server.get_ids()["emotion_ids"] == ["neutral", "happy"]


def test_update_motion_ids_replaces_and_bumps_version():
    result = server.update_motion_ids(["idle"])
    assert result == {"ok": True, "version": 1}
    assert server.get_ids()["motion_ids"] == ["idle"]


def test_successive_updates_increment_version():
    server.update_emotion_ids(["happy"])
    server.update_motion_ids(["idle"])
    assert server.get_ids()["version"] == 2


@pytest.mark.parametrize("bad", [[], "happy", [""], ["ok", 3], None])
def test_update_emotion_ids_rejects_invalid_input(bad):
    result = server.update_emotion_ids(bad)
    assert result["ok"] is False
    assert "error" in result
    # state unchanged: still defaults, version still 0
    assert server.get_ids()["emotion_ids"] == DEFAULT_EMOTION_IDS
    assert server.get_ids()["version"] == 0


# --- update_emotion_text -------------------------------------------------------

def test_update_emotion_text_enum_replaces():
    table = {"👂": "whisper", "😆": "joyfully"}
    result = server.update_emotion_text("enum", table)
    assert result == {"ok": True, "version": 1}
    snap = server.get_ids()
    assert snap["emotion_text_mode"] == "enum"
    assert snap["emotion_text_map"] == table


def test_update_emotion_text_free_clears_table():
    server.update_emotion_text("enum", {"👂": "whisper"})
    result = server.update_emotion_text("free", None)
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
def test_update_emotion_text_rejects_invalid_input(mode, table):
    result = server.update_emotion_text(mode, table)
    assert result["ok"] is False
    assert "error" in result
    # state unchanged: still free/empty, version still 0
    snap = server.get_ids()
    assert snap["emotion_text_mode"] == "free"
    assert snap["emotion_text_map"] == {}
    assert snap["version"] == 0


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


# --- NullableStr coercion (applied to generate_express params) -----------------

@pytest.mark.parametrize(
    "raw,expected",
    [("null", None), ("None", None), ("NULL", None), ("", None), ("  ", None),
     ("happy", "happy"), (None, None)],
)
def test_coerce_none_string(raw, expected):
    from core.mcp_validators import _coerce_none_string

    assert _coerce_none_string(raw) == expected
