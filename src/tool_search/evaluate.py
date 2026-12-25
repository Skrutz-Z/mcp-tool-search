"""Benchmarks: does search find the right tool, and does a real model then pick it?"""

from __future__ import annotations

import json
import time
import urllib.request
from importlib.resources import files
from pathlib import Path
from typing import Any

import yaml

from .index import Tool, ToolIndex

TYPES = {"int": "integer", "bool": "boolean"}


def _read(name: str) -> Any:
    return yaml.safe_load(files(__package__).joinpath(name).read_text(encoding="utf-8"))


def load_catalog() -> list[Tool]:
    tools = []
    for server, entries in _read("catalog.yaml").items():
        for name, line in entries.items():
            description, _, parameters = line.partition(" | ")
            tools.append(Tool(server, name, description, _schema(parameters)))
    return tools


def _schema(parameters: str) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    required = []
    for item in filter(None, parameters.split(", ")):
        name, _, kind = item.partition(":")
        if not name.endswith("?"):
            required.append(name)
        name = name.rstrip("?")
        properties[name] = {"type": TYPES.get(kind, "string")}
    return {"type": "object", "properties": properties, "required": required}


def load_requests() -> list[tuple[str, str, str]]:
    """(kind, request, expected tool id)"""
    return [(kind, *pair) for kind, pairs in _read("requests.yaml").items() for pair in pairs]


def recall(
    index: ToolIndex, limits: tuple[int, ...] = (1, 3, 5, 10)
) -> dict[str, dict[int, float]]:
    """How often the right tool is in the first k results, using the raw request as the query."""
    out: dict[str, dict[int, float]] = {}
    requests = load_requests()
    for kind in dict.fromkeys(k for k, _, _ in requests):
        subset = [(text, want) for k, text, want in requests if k == kind]
        out[kind] = {
            k: sum(want in [t.id for t, _ in index.search(text, k)] for text, want in subset)
            / len(subset)
            for k in limits
        }
    return out


def offline_report() -> str:
    tools = load_catalog()
    index = ToolIndex(tools)
    table = recall(index)
    started = time.perf_counter()
    for _, text, _ in load_requests():
        index.search(text)
    each = (time.perf_counter() - started) / len(load_requests()) * 1000
    lines = [
        "# Search quality",
        "",
        f"{len(load_requests())} requests, {len(tools)} tools. The raw request is the query.",
        "",
        "| Right tool is in the first | " + " | ".join(str(k) for k in table["direct"]) + " |",
        "|---" * (len(table["direct"]) + 1) + "|",
    ]
    for kind, row in table.items():
        lines.append(f"| {kind} requests | " + " | ".join(f"{v:.0%}" for v in row.values()) + " |")
    missed = [
        (text, want)
        for _, text, want in load_requests()
        if want not in [t.id for t, _ in index.search(text, 5)]
    ]
    lines += ["", f"Not in the first 5 ({len(missed)}):", ""]
    lines += [f"- {text} (`{want}`)" for text, want in missed]
    lines += ["", f"Time per search: {each:.2f} ms."]
    return "\n".join(lines)


# Live part. It needs Ollama. Answers are constrained to a JSON schema in every setup, so the
# numbers show which tool a model chooses, not how well it formats a tool call.

PICK = "Choose the one tool that does what the user asks. Available tools, one per line:\n"
FIND = (
    "You work through tools that you find with a keyword search. Write a short search query for "
    "the tool you need. Name the action and the object the way an API would, for example "
    "'refund payment' or 'create calendar event'. Leave out names, ids and other details."
)


def chat(model: str, system: str, user: str, key: str, value: dict[str, Any]) -> tuple[str, int]:
    """Ask for one JSON field. Returns its value and the number of prompt tokens."""
    body = {
        "model": model,
        "stream": False,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "format": {"type": "object", "properties": {key: value}, "required": [key]},
        "options": {"temperature": 0, "seed": 1, "num_ctx": 16384, "num_predict": 100},
    }
    request = urllib.request.Request(
        "http://localhost:11434/api/chat",
        json.dumps(body).encode(),
        {"content-type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=1800) as response:
        reply = json.load(response)
    try:
        answer = str(json.loads(reply["message"]["content"])[key])
    except (ValueError, KeyError):
        answer = ""
    return answer, reply["prompt_eval_count"]


def pick(model: str, text: str, offered: list[Tool]) -> tuple[str, int]:
    listing = "\n".join(json.dumps(tool.definition()) for tool in offered)
    names = {"type": "string", "enum": [tool.id for tool in offered]}
    return chat(model, PICK + listing, text, "tool", names)


def live(model: str, log: Path) -> None:
    """Append one JSON line per request and setup. A rerun continues where it stopped."""
    tools = load_catalog()
    index = ToolIndex(tools)
    done = set()
    if log.exists():
        rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        done = {(row["model"], row["setup"], row["request"]) for row in rows}
    for setup in ("all tools", "search on request", "model writes query"):
        for kind, text, want in load_requests():
            if (model, setup, text) in done:
                continue
            started = time.perf_counter()
            tokens, query, offered = 0, text, tools
            if setup == "model writes query":
                query, tokens = chat(model, FIND, text, "query", {"type": "string"})
            if setup != "all tools":
                offered = [tool for tool, _ in index.search(query, 5)]
            picked = ""
            if offered:
                picked, used = pick(model, text, offered)
                tokens += used
            row = {
                "model": model,
                "setup": setup,
                "kind": kind,
                "request": text,
                "want": want,
                "query": query,
                "found": want in [tool.id for tool in offered],
                "picked": picked,
                "tokens": tokens,
                "seconds": round(time.perf_counter() - started, 1),
            }
            with log.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(row) + "\n")
            print(model, setup, want, "->", picked or "(nothing found)", tokens, flush=True)


def live_report(log: Path) -> str:
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    lines = [
        "# Live tool choice",
        "",
        "| Model | Setup | Right tool offered | Right tool called | Prompt tokens |",
        "|---|---|---|---|---|",
    ]
    for model, setup in dict.fromkeys((row["model"], row["setup"]) for row in rows):
        group = [r for r in rows if (r["model"], r["setup"]) == (model, setup)]
        n = len(group)
        found = sum(r["found"] for r in group)
        right = sum(r["picked"] == r["want"] for r in group)
        tokens = sum(r["tokens"] for r in group) / n
        cells = [model, setup, f"{found}/{n}", f"{right}/{n}", f"{tokens:,.0f}"]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
