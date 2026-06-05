"""Entry point: run the Expression Broker over streamable-http.

Builds the FastMCP streamable-http Starlette app, attaches request-id logging
middleware, and serves it with uvicorn. Host/port come from FASTMCP_HOST /
FASTMCP_PORT (defaults: 127.0.0.1:8000); log level from LOG_LEVEL (default INFO).
The MCP endpoint is served at ``/mcp``. See README for client wiring.
"""

from __future__ import annotations

import os

import uvicorn

from core.logger import setup_logging
from core.middleware import RequestIDMiddleware

from .server import mcp


def main() -> None:
    setup_logging(level=os.getenv("LOG_LEVEL", "INFO"))

    host = os.getenv("FASTMCP_HOST", mcp.settings.host)
    port = int(os.getenv("FASTMCP_PORT", str(mcp.settings.port)))

    app = mcp.streamable_http_app()
    app.add_middleware(RequestIDMiddleware)

    # log_config=None: keep loguru as the single logging authority (uvicorn logs
    # are already intercepted by setup_logging()).
    uvicorn.run(app, host=host, port=port, log_config=None)


if __name__ == "__main__":
    main()
