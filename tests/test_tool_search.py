import asyncio
import json
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from mcp.server import MCPServer

from tool_search.cli import main
from tool_search.evaluate import load_catalog, load_requests, recall
from tool_search.gateway import ConfigError, build_server, connect, load_config
from tool_search.index import Tool, ToolIndex, words

DEMO = Path(__file__).parents[1] / "examples" / "demo_server.py"


@pytest.fixture(scope="module")
def index():
    return ToolIndex(load_catalog())


def ids(results):
    return [tool.id for tool, _ in results]


def test_catalog_and_requests_agree(index):
    assert len(index.tools) == 120
    assert all(want in index.tools for _, _, want in load_requests())


def test_names_are_split_and_word_forms_match():
    assert words("createIssue") == words("create_issues") == words("creating issue")
    assert words("the of and") == []


def test_search_ranks_the_obvious_tool_first(index):
    assert ids(index.search("refund payment"))[0] == "billing.refund_payment"
    assert ids(index.search("create calendar event"))[0] == "calendar.create_event"


def test_search_never_pads_with_unrelated_tools(index):
    assert index.search("xylophone") == []
    assert index.search("") == []
    assert len(index.search("create", 3)) == 3


def test_search_quality_does_not_drop(index):
    table = recall(index)
    assert table["direct"][5] >= 0.95
    assert table["paraphrase"][5] >= 0.25


def test_an_empty_index_is_fine():
    assert ToolIndex([]).search("anything") == []


def upstream(name, broken=False):
    server = MCPServer(name, log_level="ERROR")

    @server.tool()
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    @server.tool()
    async def wait(seconds: float) -> str:
        """Wait for a while."""
        await asyncio.sleep(seconds)
        return "done"

    return server


def ask(steps, servers=None, timeout=60):
    async def go():
        async with connect(servers or {"math": upstream("math")}, timeout) as gateway:
            async with Client(build_server(gateway)) as client:
                return await steps(client)

    return asyncio.run(asyncio.wait_for(go(), 60))


def payload(result):
    return json.loads(result.content[0].text)


def test_the_model_sees_two_tools_and_the_server_list():
    async def steps(client):
        return [t.name for t in (await client.list_tools()).tools], client.instructions

    names, instructions = ask(steps)
    assert names == ["search_tools", "call_tool"]
    assert "math (2)" in instructions


def test_search_then_call():
    async def steps(client):
        found = await client.call_tool("search_tools", {"query": "add numbers"})
        tool = payload(found)["tools"][0]
        call = {"name": tool["name"], "arguments": {"a": 2, "b": 3}}
        return tool, await client.call_tool("call_tool", call)

    tool, result = ask(steps)
    assert tool["name"] == "math.add" and "a" in tool["inputSchema"]["properties"]
    assert result.content[0].text == "5" and not result.is_error


@pytest.mark.parametrize(
    ("name", "arguments", "key"),
    [
        ("math.add", {"a": "two"}, "inputSchema"),
        ("math.ad", {}, "did_you_mean"),
        ("nothing.here", {}, "did_you_mean"),
    ],
)
def test_bad_calls_explain_how_to_recover(name, arguments, key):
    async def steps(client):
        return await client.call_tool("call_tool", {"name": name, "arguments": arguments})

    result = ask(steps)
    assert result.is_error and key in payload(result)


def test_a_slow_tool_times_out():
    async def steps(client):
        call = {"name": "math.wait", "arguments": {"seconds": 30}}
        return await client.call_tool("call_tool", call)

    result = ask(steps, timeout=0.2)
    assert result.is_error and "may still have run" in payload(result)["error"]


def test_same_tool_name_on_two_servers_stays_separate():
    async def steps(client):
        found = payload(await client.call_tool("search_tools", {"query": "add numbers"}))
        return {tool["name"] for tool in found["tools"]}

    assert ask(steps, {"one": upstream("one"), "two": upstream("two")}) >= {"one.add", "two.add"}


def test_a_server_that_does_not_start_is_skipped(capsys):
    async def steps(client):
        return client.instructions

    missing = StdioServerParameters(command="no-such-program-here")
    assert "math (2)" in ask(steps, {"gone": missing, "math": upstream("math")})
    assert "skipped gone" in capsys.readouterr().err


def test_all_servers_failing_is_an_error():
    async def go():
        async with connect({"gone": StdioServerParameters(command="no-such-program-here")}):
            pass

    with pytest.raises(ConfigError):
        asyncio.run(go())


def test_the_real_process_works_over_stdio(tmp_path):
    config = tmp_path / "servers.json"
    entry = {"command": sys.executable, "args": [str(DEMO)]}
    config.write_text(json.dumps({"mcpServers": {"shop": entry}}))

    async def go():
        args = ["-m", "tool_search.cli", "serve", "--config", str(config)]
        async with Client(StdioServerParameters(command=sys.executable, args=args)) as client:
            call = {"name": "shop.order_status", "arguments": {"order_id": "A1"}}
            return await client.call_tool("call_tool", call)

    result = asyncio.run(asyncio.wait_for(go(), 60))
    assert "shipped" in result.content[0].text


@pytest.mark.parametrize("text", ["{", "{}", '{"mcpServers": {"x": {"url": "https://x.test"}}}'])
def test_bad_config_is_a_clear_error(tmp_path, text):
    path = tmp_path / "c.json"
    path.write_text(text)
    with pytest.raises(ConfigError):
        load_config(path)
    assert main(["stats", "--config", str(path)]) == 2


def test_a_broken_upstream_schema_does_not_block_calls():
    from tool_search.gateway import _problems

    assert _problems({"type": "nonsense"}, {}) == []
    assert Tool("s", "t").definition()["name"] == "s.t"
