"""One MCP server in front of many: the model sees two tools instead of hundreds."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent

from .index import Tool, ToolIndex

MAX_RESULTS = 10
MAX_PAGES = 100


class ConfigError(Exception):
    """The config file cannot be used."""


def load_config(path: Path) -> dict[str, StdioServerParameters]:
    """Read the `mcpServers` format shared by most MCP clients."""
    try:
        servers = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]
        out = {}
        for name, entry in servers.items():
            extra = {key: _expand(str(value)) for key, value in entry.get("env", {}).items()}
            out[name] = StdioServerParameters(
                command=entry["command"], args=entry.get("args", []), env={**os.environ, **extra}
            )
        return out
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ConfigError(f"{path}: {exc!r}. Only stdio servers are supported.") from None


def _expand(value: str) -> str:
    return re.sub(r"\$\{(\w+)\}", lambda match: os.environ.get(match[1], ""), value)


class Gateway:
    """Finds tools by keyword and forwards calls to the server that owns them."""

    def __init__(self, index: ToolIndex, clients: dict[str, Client], timeout: float = 60) -> None:
        self.index = index
        self.clients = clients
        self.timeout = timeout

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        found = self.index.search(query, min(max(limit, 1), MAX_RESULTS))
        if found:
            return {"tools": [tool.definition() for tool, _ in found]}
        servers = sorted({tool.server for tool in self.index.tools.values()})
        hint = "No match. Try the action and the object in other words."
        return {"tools": [], "hint": hint, "servers": servers}

    async def call(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        tool = self.index.tools.get(name)
        if tool is None:
            near = [match.id for match, _ in self.index.search(name.replace(".", " "), 3)]
            return _failure(f"There is no tool {name!r}.", {"did_you_mean": near})
        if problems := _problems(tool.schema, arguments):
            # Sending the schema back lets the model fix the call in one step.
            detail = {"problems": problems, "inputSchema": tool.schema}
            return _failure(f"The arguments for {name} are not valid.", detail)
        try:
            async with asyncio.timeout(self.timeout):
                return await self.clients[tool.server].call_tool(tool.name, arguments)
        except TimeoutError:
            text = f"{name} did not answer within {self.timeout:g}s. It may still have run."
            return _failure(text)
        except Exception as exc:  # one broken server must not take the gateway down
            return _failure(f"{name} failed: {type(exc).__name__}: {exc}")


def _problems(schema: dict[str, Any], arguments: dict[str, Any]) -> list[str]:
    try:
        Draft202012Validator.check_schema(schema)
        errors = sorted(Draft202012Validator(schema).iter_errors(arguments), key=str)
    except SchemaError:
        return []  # a broken schema is the upstream server's to judge
    return [f"{'.'.join(map(str, e.path)) or 'arguments'}: {e.message}"[:300] for e in errors[:5]]


def _failure(message: str, detail: dict[str, Any] | None = None) -> CallToolResult:
    text = json.dumps({"error": message, **(detail or {})})
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


async def fetch_tools(server: str, client: Client) -> list[Tool]:
    tools: list[Tool] = []
    cursor = None
    for _ in range(MAX_PAGES):
        page = await client.list_tools(cursor=cursor)
        for tool in page.tools:
            tools.append(Tool(server, tool.name, tool.description or "", tool.input_schema))
        cursor = page.next_cursor
        if not cursor:
            return tools
    raise ConfigError(f"{server} did not finish listing its tools within {MAX_PAGES} pages")


@contextlib.asynccontextmanager
async def connect(servers: dict[str, Any], timeout: float = 60) -> AsyncIterator[Gateway]:
    """Open every upstream server. One that does not start is skipped with a warning."""
    async with contextlib.AsyncExitStack() as stack:
        clients: dict[str, Client] = {}
        tools: list[Tool] = []
        for name, target in servers.items():
            try:
                client = await stack.enter_async_context(Client(target))
                tools += await fetch_tools(name, client)
                clients[name] = client
            except Exception as exc:
                print(f"tool-search: skipped {name}: {exc}", file=sys.stderr)
        if not clients:
            raise ConfigError("none of the configured servers could be started")
        yield Gateway(ToolIndex(tools), clients, timeout)


def build_server(gateway: Gateway) -> MCPServer:
    counts: dict[str, int] = {}
    for tool in gateway.index.tools.values():
        counts[tool.server] = counts.get(tool.server, 0) + 1
    listing = ", ".join(f"{name} ({count})" for name, count in sorted(counts.items()))
    server = MCPServer(
        "tool-search",
        instructions=(
            f"Gives access to {len(gateway.index.tools)} tools on these servers: {listing}. "
            "First call search_tools to find the right tool, then run it with call_tool."
        ),
        log_level="WARNING",
    )

    @server.tool()
    def search_tools(query: str, limit: int = 5) -> dict[str, Any]:
        """Find tools by what they do. Returns each match with its input schema.

        Name the action and the object, for example "refund payment" or "create calendar event".
        """
        return gateway.search(query, limit)

    @server.tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> CallToolResult:
        """Run a tool returned by search_tools. Use its exact name and follow its inputSchema."""
        return await gateway.call(name, arguments)

    return server


async def serve(config: Path, timeout: float) -> None:
    async with connect(load_config(config), timeout) as gateway:
        await build_server(gateway).run_stdio_async()
