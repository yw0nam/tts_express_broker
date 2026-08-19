"""MCP surface for the Expression Broker (spec §3).

Five tools + one resource:

- ``generate_express`` — firing/validation gate, called by the Hermes agent. Its
  *arguments* are the transport payload YUI consumes from the ``/v1/responses`` stream;
  the return value is only a lightweight ack for the agent loop.
- ``get_ids`` — read the live emotion/motion vocabulary.
- ``update_emotion_ids`` / ``update_motion_ids`` — YUI publishes the vocabulary it can
  currently render.
- ``update_emotion_text`` — YUI publishes the emotion_text gate: ``free`` (pass-through)
  or ``enum`` (only the submitted emoji→meaning table's keys are allowed).
- ``expression://vocabulary`` — resource carrying the same snapshot as ``get_ids`` (pull read).
"""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from core.mcp_validators import NullableStr

from .state import STATE

VOCABULARY_URI = "expression://vocabulary"
CAPTION_MAX_LEN = 200

mcp = FastMCP("expression-broker")


def _validate_ids(ids: object) -> str | None:
    """Return an error string if ``ids`` is not a non-empty list of non-empty strings."""
    if not isinstance(ids, list) or not ids:
        return "ids must be a non-empty list of strings"
    for item in ids:
        if not isinstance(item, str) or not item.strip():
            return "ids must contain only non-empty strings"
    return None


def _validate_emotion_text_input(mode: object, table: object) -> str | None:
    """Return an error string if the ``update_emotion_text`` input is malformed.

    ``mode`` must be ``"free"`` or ``"enum"``. In ``enum`` mode ``table`` must be a
    non-empty dict whose keys and values are all non-empty strings. In ``free`` mode
    ``table`` is ignored.
    """
    if mode not in ("free", "enum"):
        return "mode must be 'free' or 'enum'"
    if mode == "enum":
        if not isinstance(table, dict) or not table:
            return "table must be a non-empty dict (emoji -> meaning) in enum mode"
        for key, value in table.items():
            if not isinstance(key, str) or not key.strip():
                return "table keys must be non-empty strings"
            if not isinstance(value, str) or not value.strip():
                return "table values must be non-empty strings"
    return None


def _tokenize_emotion_text(text: str, table: dict[str, str]) -> tuple[list[str], str]:
    """Split ``text`` into known table tokens vs unknown leftover.

    Greedily matches the longest table key at each position (so multi-codepoint emoji
    like ``😮‍💨`` / ``⏸️`` are matched as single tokens), skipping whitespace. Anything
    that matches no key is accumulated, character by character, into the leftover string.

    Returns ``(known_tokens, unknown_leftover)`` — ``known_tokens`` preserves input order.
    """
    keys = sorted(table, key=len, reverse=True)
    known: list[str] = []
    unknown: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i].isspace():
            i += 1
            continue
        for key in keys:
            if key and text.startswith(key, i):
                known.append(key)
                i += len(key)
                break
        else:
            unknown.append(text[i])
            i += 1
    return known, "".join(unknown)


@mcp.tool(
    annotations=ToolAnnotations(
        title="Fire an expression",
        readOnlyHint=False,
        destructiveHint=False,
        openWorldHint=False,
    )
)
def generate_express(
    emotion_id: NullableStr = None,
    motion_id: NullableStr = None,
    emotion_text: NullableStr = None,
    caption: NullableStr = None,
) -> dict:
    """Fire a per-turn expression switch (face / body / voice).

    Called by the agent mid-utterance to change expression. The *arguments* of this
    call (emotion_id, motion_id, emotion_text, caption) are the payload YUI reads from
    the /v1/responses function_call stream — NOT this return value.

    The broker acts as a validation gate: emotion_id/motion_id are checked against the
    live vocabulary and dropped (with a warning) if unknown, but the call never fails —
    `ok` stays true so speech is never blocked. emotion_text is governed by the live
    emotion_text mode: in `free` mode it passes through unvalidated; in `enum` mode only
    tokens in the published table survive (unknown tokens are dropped with a warning that
    carries the usable table). caption is passed through as hygiene only (stripped,
    truncated past CAPTION_MAX_LEN with a warning) — no vocabulary gate.

    Args:
        emotion_id: VRM blendshape (face) id. Omit to hold the previous expression.
        motion_id: VRMA (body) registry key. Omit to let the client derive from emotion.
        emotion_text: TTS control tag(s). In `free` mode any text, e.g.
            "[whisper in small voice]"; in `enum` mode emoji from the live table,
            optionally combined, e.g. "👂🥺".
        caption: Voice/style direction for the TTS in natural language (Japanese
            recommended for the model), e.g. "落ち着いた低めの女性の声。丁寧で穏やかな話し方。".
            Applied to the sentence(s) this cue lands on, independent of emotion_text.
            Omit when no direction is needed.

    Returns:
        {"ok": true, "applied": {emotion_id, motion_id, emotion_text, caption},
        "warnings": [...]} plus "emotion_text_table" when enum-mode tokens were dropped.
    """
    warnings: list[str] = []

    applied_emotion = emotion_id
    if emotion_id is not None and emotion_id not in STATE.emotion_ids:
        warnings.append(f"emotion_id '{emotion_id}' not in live vocabulary (dropped)")
        applied_emotion = None

    applied_motion = motion_id
    if motion_id is not None and motion_id not in STATE.motion_ids:
        warnings.append(f"motion_id '{motion_id}' not in live vocabulary (dropped)")
        applied_motion = None

    applied_text = emotion_text
    dropped_table: dict[str, str] | None = None
    if emotion_text is not None and STATE.emotion_text_mode == "enum":
        known, unknown = _tokenize_emotion_text(emotion_text, STATE.emotion_text_map)
        applied_text = "".join(known) or None
        if unknown:
            warnings.append(
                f"emotion_text contains tokens not in live table (dropped): {unknown!r}"
            )
            dropped_table = dict(STATE.emotion_text_map)

    applied_caption = caption.strip() if caption is not None else None
    if applied_caption == "":
        applied_caption = None
    elif applied_caption is not None and len(applied_caption) > CAPTION_MAX_LEN:
        warnings.append(f"caption longer than {CAPTION_MAX_LEN} chars (truncated)")
        applied_caption = applied_caption[:CAPTION_MAX_LEN]

    result = {
        "ok": True,
        "applied": {
            "emotion_id": applied_emotion,
            "motion_id": applied_motion,
            "emotion_text": applied_text,
            "caption": applied_caption,
        },
        "warnings": warnings,
    }
    if dropped_table is not None:
        result["emotion_text_table"] = dropped_table
    return result


@mcp.tool(
    annotations=ToolAnnotations(
        title="Get renderable ids",
        readOnlyHint=True,
        openWorldHint=False,
    )
)
def get_ids() -> dict:
    """Return the emotion/motion ids the client can currently render.

    Returns:
        {"emotion_ids": [...], "motion_ids": [...], "emotion_text_mode": "free"|"enum",
         "emotion_text_map": {emoji: meaning}, "version": int}
    """
    return STATE.snapshot()


@mcp.resource(VOCABULARY_URI)
def vocabulary() -> str:
    """The live emotion/motion vocabulary as a JSON string (pull read; mirrors get_ids)."""
    return json.dumps(STATE.snapshot())


@mcp.tool(
    annotations=ToolAnnotations(
        title="Publish renderable emotion ids",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def update_emotion_ids(ids: list[str]) -> dict:
    """Publish the emotion (face) ids the client can currently render.

    Called by YUI at boot and on VRM model hot-swap. Replaces the live emotion
    vocabulary and bumps the version.

    Args:
        ids: Non-empty list of emotion ids the renderer supports.

    Returns:
        {"ok": true, "version": int} on success, or {"ok": false, "error": str}.
    """
    err = _validate_ids(ids)
    if err is not None:
        return {"ok": False, "error": err}

    version = STATE.set_emotion_ids(ids)
    return {"ok": True, "version": version}


@mcp.tool(
    annotations=ToolAnnotations(
        title="Publish renderable motion ids",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def update_motion_ids(ids: list[str]) -> dict:
    """Publish the motion (body) ids the client can currently render.

    Called by YUI at boot and on VRM model hot-swap. Replaces the live motion
    vocabulary and bumps the version.

    Args:
        ids: Non-empty list of motion registry keys the renderer supports.

    Returns:
        {"ok": true, "version": int} on success, or {"ok": false, "error": str}.
    """
    err = _validate_ids(ids)
    if err is not None:
        return {"ok": False, "error": err}

    version = STATE.set_motion_ids(ids)
    return {"ok": True, "version": version}


@mcp.tool(
    annotations=ToolAnnotations(
        title="Publish emotion_text mode/table",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def update_emotion_text(mode: str, table: dict[str, str] | None) -> dict:
    """Publish the emotion_text gate the broker enforces on generate_express.

    Called by YUI to switch how emotion_text is validated. Bumps the version on success.

    Args:
        mode: "free" — pass emotion_text through unvalidated; "enum" — only keys of
            `table` are allowed (unknown tokens dropped with a warning, never blocks speech).
        table: In enum mode, a non-empty dict mapping emoji token -> meaning (the meaning
            is an advisory hint surfaced to the agent; only keys are validated against).
            Ignored in free mode (pass null).

    Returns:
        {"ok": true, "version": int} on success, or {"ok": false, "error": str}.
    """
    err = _validate_emotion_text_input(mode, table)
    if err is not None:
        return {"ok": False, "error": err}

    version = STATE.set_emotion_text(mode, table)
    return {"ok": True, "version": version}
