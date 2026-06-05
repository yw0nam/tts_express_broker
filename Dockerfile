# Expression Broker MCP server — streamable-http
FROM python:3.12-slim

# uv for fast, lockfile-pinned installs
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# Install dependencies first (cached unless pyproject/lock change), without the project itself.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Then install the project source.
COPY src ./src
RUN uv sync --frozen --no-dev

# Bind to all interfaces inside the container; FastMCP reads FASTMCP_HOST/FASTMCP_PORT.
ENV FASTMCP_HOST=0.0.0.0 \
    FASTMCP_PORT=8000 \
    PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uv", "run", "--no-dev", "expression-broker"]
