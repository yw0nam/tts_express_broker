"""Entry point: run the Expression Broker over streamable-http.

Host/port follow FastMCP settings, overridable via the FASTMCP_HOST / FASTMCP_PORT
environment variables (defaults: 127.0.0.1:8000). See README for client wiring.
"""

from __future__ import annotations

from .server import mcp


def main() -> None:
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
