"""Put many MCP servers behind two tools: search_tools and call_tool."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .evaluate import live, live_report, load_catalog, offline_report
from .gateway import ConfigError, connect, load_config, serve
from .index import ToolIndex


async def _index(config: Path) -> ToolIndex:
    async with connect(load_config(config)) as gateway:
        return gateway.index


def cmd_search(args: argparse.Namespace) -> None:
    index = asyncio.run(_index(args.config)) if args.config else ToolIndex(load_catalog())
    matches = index.search(args.query, args.limit)
    if not matches:
        print("No tool shares a word with this query. Try the words a tool would use.")
    for tool, score in matches:
        print(f"{score:6.2f}  {tool.id}  {' '.join(tool.description.split())[:80]}")


def cmd_stats(args: argparse.Namespace) -> None:
    index = asyncio.run(_index(args.config)) if args.config else ToolIndex(load_catalog())
    size = len(json.dumps([tool.definition() for tool in index.tools.values()]))
    print(f"{len(index.tools)} tools, {size:,} characters of definitions on every request")
    print(f"roughly {size // 4:,} tokens (at 4 characters per token, an estimate)")


def cmd_serve(args: argparse.Namespace) -> None:
    asyncio.run(serve(args.config, args.timeout))


def cmd_eval(args: argparse.Namespace) -> None:
    if args.live:
        for model in args.live:
            live(model, args.log)
    text = live_report(args.log) if args.live or args.from_log else offline_report()
    print(text)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tool-search", description=__doc__)
    commands = parser.add_subparsers(required=True)

    sub = commands.add_parser("serve", help="run the gateway over stdio")
    sub.add_argument("--config", type=Path, required=True)
    sub.add_argument("--timeout", type=float, default=60, help="seconds allowed per tool call")
    sub.set_defaults(handler=cmd_serve)

    sub = commands.add_parser("search", help="try a query from the command line")
    sub.add_argument("query")
    sub.add_argument("--limit", type=int, default=5)
    sub.add_argument("--config", type=Path, help="default: the bundled demo catalog")
    sub.set_defaults(handler=cmd_search)

    sub = commands.add_parser("stats", help="show how much context your tools take")
    sub.add_argument("--config", type=Path, help="default: the bundled demo catalog")
    sub.set_defaults(handler=cmd_stats)

    sub = commands.add_parser("eval", help="run the benchmarks")
    sub.add_argument("--live", nargs="+", metavar="MODEL", help="also ask these Ollama models")
    sub.add_argument("--from-log", action="store_true", help="only rebuild the live table")
    sub.add_argument("--log", type=Path, default=Path("results/live.jsonl"))
    sub.add_argument("--out", type=Path)
    sub.set_defaults(handler=cmd_eval)

    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except ConfigError as exc:
        print(f"tool-search: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
