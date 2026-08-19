# Expression Broker (MCP)

Standalone MCP server that is the **single source of truth (SOT)** for emotion/motion
*vocabulary* and a **validation gate** for per-turn expression "firing".

It sits between three processes:

- **YUI** (renderer) — *writes* the vocabulary it can currently render (`update_*_ids`)
  and consumes firing from the `/v1/responses` stream (not from this broker's return values).
- **Hermes agent** (brain) — *reads* the live vocabulary (`get_ids` / `expression://vocabulary`
  resource, pull) and *fires* expressions by calling `generate_express`.
- **Broker** (this repo) — stores vocabulary and validates firing against the live set
  (drops unknown ids with a warning, never blocks speech).

See [`docs/spec.md`](docs/spec.md) for the full design.

## MCP surface

| Name | Kind | Caller | Purpose |
|---|---|---|---|
| `generate_express(emotion_id?, motion_id?, emotion_text?, caption?)` | tool | Hermes agent | Fire a face/body/voice switch. Arguments are the stream payload YUI consumes; the return is a validation ack. Unknown `emotion_id`/`motion_id` are dropped with a warning, `ok` stays `true`. `emotion_text` is governed by the live mode: `free` = pass-through, `enum` = unknown tokens dropped with a warning that carries the usable table. `caption` is pass-through hygiene only (no vocabulary gate): stripped, truncated past `CAPTION_MAX_LEN` (200) with a warning. |
| `get_ids()` | tool (read-only) | Hermes agent | Returns `{emotion_ids, motion_ids, emotion_text_mode, emotion_text_map, version}`. |
| `update_emotion_ids(ids)` | tool | YUI | Replace renderable emotion ids, bump `version`. |
| `update_motion_ids(ids)` | tool | YUI | Replace renderable motion ids, bump `version`. |
| `update_emotion_text(mode, table)` | tool | YUI | Set the `emotion_text` gate: `free` (pass-through, `table=null`) or `enum` (only the emoji→meaning `table`'s keys allowed). Bumps `version`. |
| `expression://vocabulary` | resource | YUI, Hermes | Same snapshot as `get_ids` (pull read). |

In `enum` mode `emotion_text` accepts one or more table emoji combined (e.g. `"👂🥺"`);
the broker keeps the known tokens and drops the rest. The default emoji table lives in
`state.DEFAULT_EMOTION_TEXT_MAP` for YUI/tests to reuse.

`caption` is a separate channel from `emotion_text`: a natural-language voice/style
direction for Irodori-TTS's caption conditioning (Japanese recommended for the model,
e.g. `"落ち着いた低めの女性の声。丁寧で穏やかな話し方。"`), applied to the sentence(s) the cue
lands on. It is not vocabulary — there is no gate to publish or enum mode to switch —
just hygiene: whitespace is stripped, empty becomes `None`, and anything past
`CAPTION_MAX_LEN` (200 chars) is truncated with a warning.

State is **in-memory**, seeded with the spec default enums on boot (`emotion_text_mode`
starts `free`). After a broker restart, YUI re-publishes its vocabulary via `update_*`.

## Run

Requires [uv](https://docs.astral.sh/uv/) and Python ≥ 3.10.

```bash
uv sync                          # install deps
uv run python -m expression_broker
# or, via the console script:
uv run expression-broker
```

The server listens over **streamable-http** (FastMCP default). Defaults to `127.0.0.1:8000`;
override with `FASTMCP_HOST` / `FASTMCP_PORT`. The MCP endpoint is served at `/mcp`.

```bash
FASTMCP_HOST=0.0.0.0 FASTMCP_PORT=9000 uv run expression-broker
```

## Connect a client

Point Hermes / YUI MCP clients at the streamable-http endpoint, e.g. `http://127.0.0.1:8000/mcp`.

- **Hermes** binds the broker as a tool source so `generate_express` surfaces in the
  `/v1/responses` stream; it reads `get_ids` (or the `expression://vocabulary` resource) at
  session start to seed its tool-schema enum and re-reads on VRM hot-swap.
- **YUI** calls `update_emotion_ids` / `update_motion_ids` at boot and on VRM hot-swap.

## Develop / test

```bash
uv run pytest                    # unit tests for the validation gate + publishing
```

Manual smoke test with the MCP Inspector:

```bash
npx @modelcontextprotocol/inspector
# connect via streamable-http to http://127.0.0.1:8000/mcp, then:
#  - list tools/resources (5 tools + expression://vocabulary)
#  - call get_ids -> default enums, version 0
#  - call update_emotion_ids(["neutral","happy"]) -> version bumps
```
