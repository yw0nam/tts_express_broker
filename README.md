# Expression Broker (MCP)

Standalone MCP server that is the **single source of truth (SOT)** for emotion/motion
*vocabulary* and a **validation gate** for per-turn expression "firing".

It sits between three processes:

- **YUI** (renderer) — *writes* the vocabulary it can currently render (`update_*_ids`)
  and consumes firing from the `/v1/responses` stream (not from this broker's return values).
- **Hermes agent** (brain) — *reads* the live vocabulary (`get_ids` / resource subscription)
  and *fires* expressions by calling `generate_express`.
- **Broker** (this repo) — stores vocabulary, notifies subscribers on change, and validates
  firing against the live set (drops unknown ids with a warning, never blocks speech).

See [`docs/spec.md`](docs/spec.md) for the full design.

## MCP surface

| Name | Kind | Caller | Purpose |
|---|---|---|---|
| `generate_express(emotion_id?, motion_id?, emotion_text?)` | tool | Hermes agent | Fire a face/body/voice switch. Arguments are the stream payload YUI consumes; the return is a validation ack. Unknown `emotion_id`/`motion_id` are dropped with a warning, `ok` stays `true`. `emotion_text` is free text (unvalidated). |
| `get_ids()` | tool (read-only) | Hermes agent | Returns `{emotion_ids, motion_ids, version}`. |
| `update_emotion_ids(ids)` | tool | YUI | Replace renderable emotion ids, bump `version`, notify subscribers. |
| `update_motion_ids(ids)` | tool | YUI | Replace renderable motion ids, bump `version`, notify subscribers. |
| `expression://vocabulary` | resource | YUI, Hermes | Same snapshot as `get_ids`, push-updated on change. |

State is **in-memory**, seeded with the spec default enums on boot. After a broker restart,
YUI re-publishes its vocabulary via `update_*_ids`.

## Run

Requires [uv](https://docs.astral.sh/uv/) and Python ≥ 3.10.

```bash
uv sync                          # install deps
uv run python -m expression_broker
# or, via the console script:
uv run expression-broker
```

The server listens over **streamable-http** (stateful — resource subscriptions require a
persistent session). Defaults to `127.0.0.1:8000`; override with `FASTMCP_HOST` /
`FASTMCP_PORT`. The MCP endpoint is served at `/mcp`.

```bash
FASTMCP_HOST=0.0.0.0 FASTMCP_PORT=9000 uv run expression-broker
```

## Connect a client

Point Hermes / YUI MCP clients at the streamable-http endpoint, e.g. `http://127.0.0.1:8000/mcp`.

- **Hermes** binds the broker as a tool source so `generate_express` surfaces in the
  `/v1/responses` stream; it can subscribe to `expression://vocabulary` to keep its tool-schema
  enum in sync instead of polling `get_ids` every turn.
- **YUI** calls `update_emotion_ids` / `update_motion_ids` at boot and on VRM hot-swap.

## Develop / test

```bash
uv run pytest                    # unit tests for the validation gate + publishing
```

Manual smoke test with the MCP Inspector:

```bash
npx @modelcontextprotocol/inspector
# connect via streamable-http to http://127.0.0.1:8000/mcp, then:
#  - list tools/resources (4 tools + expression://vocabulary)
#  - call get_ids -> default enums, version 0
#  - call update_emotion_ids(["neutral","happy"]) -> version bumps, subscribers notified
```
