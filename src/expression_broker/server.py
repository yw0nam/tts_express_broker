"""MCP surface for the Expression Broker (spec §3).

Four tools + one resource:

- ``generate_express`` — firing/validation gate, called by the Hermes agent. Its
  *arguments* are the transport payload YUI consumes from the ``/v1/responses`` stream;
  the return value is only a lightweight ack for the agent loop.
- ``get_ids`` — read the live emotion/motion vocabulary.
- ``update_emotion_ids`` / ``update_motion_ids`` — YUI publishes the vocabulary it can
  currently render; mutating either notifies resource subscribers.
- ``expression://vocabulary`` — resource carrying the same snapshot, push-updated on change.

Instantiated in FastMCP's default *stateful* streamable-http mode: resource subscriptions
(``send_resource_updated``) require a persistent session, so stateless/json mode is not used.
"""

from __future__ import annotations

import json

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import AnyUrl, ToolAnnotations

from .state import STATE

VOCABULARY_URI = "expression://vocabulary"

mcp = FastMCP("expression-broker")


def _validate_ids(ids: object) -> str | None:
    """Return an error string if ``ids`` is not a non-empty list of non-empty strings."""
    if not isinstance(ids, list) or not ids:
        return "ids must be a non-empty list of strings"
    for item in ids:
        if not isinstance(item, str) or not item.strip():
            return "ids must contain only non-empty strings"
    return None


@mcp.tool(
    annotations=ToolAnnotations(
        title="Fire an expression",
        readOnlyHint=False,
        destructiveHint=False,
        openWorldHint=False,
    )
)
def generate_express(
    emotion_id: str | None = None,
    motion_id: str | None = None,
    emotion_text: str | None = None,
) -> dict:
    """Fire a per-turn expression switch (face / body / voice).

    Called by the agent mid-utterance to change expression. The *arguments* of this
    call (emotion_id, motion_id, emotion_text) are the payload YUI reads from the
    /v1/responses function_call stream — NOT this return value.

    The broker acts as a validation gate: emotion_id/motion_id are checked against the
    live vocabulary and dropped (with a warning) if unknown, but the call never fails —
    `ok` stays true so speech is never blocked. emotion_text is free-form TTS control
    text and is passed through unvalidated.

    Args:
        emotion_id: VRM blendshape (face) id. Omit to hold the previous expression.
        motion_id: VRMA (body) registry key. Omit to let the client derive from emotion.
        emotion_text: Free-text TTS control tag(s), e.g. "[whisper in small voice]".

    Returns:
        {"ok": true, "applied": {emotion_id, motion_id, emotion_text}, "warnings": [...]}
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

    return {
        "ok": True,
        "applied": {
            "emotion_id": applied_emotion,
            "motion_id": applied_motion,
            "emotion_text": emotion_text,  # free text, never validated
        },
        "warnings": warnings,
    }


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
        {"emotion_ids": [...], "motion_ids": [...], "version": int}
    """
    return STATE.snapshot()


@mcp.resource(VOCABULARY_URI)
def vocabulary() -> str:
    """The live emotion/motion vocabulary as a JSON string (push-updated on change)."""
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
async def update_emotion_ids(ids: list[str], ctx: Context) -> dict:
    """Publish the emotion (face) ids the client can currently render.

    Called by YUI at boot and on VRM model hot-swap. Replaces the live emotion
    vocabulary, bumps the version, and notifies resource subscribers.

    Args:
        ids: Non-empty list of emotion ids the renderer supports.

    Returns:
        {"ok": true, "version": int} on success, or {"ok": false, "error": str}.
    """
    err = _validate_ids(ids)
    if err is not None:
        return {"ok": False, "error": err}

    version = STATE.set_emotion_ids(ids)
    await ctx.session.send_resource_updated(AnyUrl(VOCABULARY_URI))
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
async def update_motion_ids(ids: list[str], ctx: Context) -> dict:
    """Publish the motion (body) ids the client can currently render.

    Called by YUI at boot and on VRM model hot-swap. Replaces the live motion
    vocabulary, bumps the version, and notifies resource subscribers.

    Args:
        ids: Non-empty list of motion registry keys the renderer supports.

    Returns:
        {"ok": true, "version": int} on success, or {"ok": false, "error": str}.
    """
    err = _validate_ids(ids)
    if err is not None:
        return {"ok": False, "error": err}

    version = STATE.set_motion_ids(ids)
    await ctx.session.send_resource_updated(AnyUrl(VOCABULARY_URI))
    return {"ok": True, "version": version}
