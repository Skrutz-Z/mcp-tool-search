"""Keyword search over tool definitions: BM25 with field weights, no model, no network."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

WORD = re.compile(r"[a-z]+|\d+")
CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
STOPWORDS = frozenset(
    "a an and any are as at be by can do for from get give has have i in is it its me my of on or"
    " our so some that the their them there they this to up us was we what when which who will with"
    " you your".split()
)
K1, B = 1.2, 0.6
WEIGHTS = {"name": 3.0, "description": 1.0, "parameters": 0.5, "server": 1.0}


@dataclass(frozen=True)
class Tool:
    server: str
    name: str
    description: str = ""
    schema: dict[str, Any] = field(default_factory=dict, hash=False)

    @property
    def id(self) -> str:
        return f"{self.server}.{self.name}"

    def definition(self) -> dict[str, Any]:
        return {"name": self.id, "description": self.description, "inputSchema": self.schema}


def words(text: str) -> list[str]:
    tokens = WORD.findall(CAMEL.sub(" ", text).lower())
    return [stem(token) for token in tokens if token not in STOPWORDS]


def stem(word: str) -> str:
    """Enough to join plurals and verb forms. Over-stemming is harmless in a small index."""
    for ending, replacement in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if word.endswith(ending) and len(word) - len(ending) >= 3 and not word.endswith("ss"):
            word = word[: -len(ending)] + replacement
            break
    if len(word) > 3 and word[-1] == "e":
        word = word[:-1]
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "ls":
        word = word[:-1]
    return word


class ToolIndex:
    def __init__(self, tools: Iterable[Tool]) -> None:
        self.tools = {tool.id: tool for tool in tools}
        self._terms: dict[str, Counter[str]] = {}
        frequency: Counter[str] = Counter()
        for tool in self.tools.values():
            terms: Counter[str] = Counter()
            properties = tool.schema.get("properties") or {}
            fields = {
                "name": tool.name,
                "description": tool.description,
                "parameters": " ".join(properties),
                "server": tool.server,
            }
            for key, text in fields.items():
                for word in words(text):
                    terms[word] += WEIGHTS[key]
            self._terms[tool.id] = terms
            frequency.update(terms.keys())
        count = len(self.tools)
        self._idf = {w: math.log(1 + (count - n + 0.5) / (n + 0.5)) for w, n in frequency.items()}
        self._length = {key: sum(terms.values()) for key, terms in self._terms.items()}
        self._mean = sum(self._length.values()) / max(count, 1)

    def search(self, query: str, limit: int = 5) -> list[tuple[Tool, float]]:
        """Best matches first. Tools that share no word with the query are never returned."""
        scores: dict[str, float] = {}
        wanted = set(words(query))
        for key, terms in self._terms.items():
            norm = K1 * (1 - B + B * self._length[key] / self._mean)
            hits = wanted & terms.keys()
            if hits:
                scores[key] = sum(
                    self._idf[w] * terms[w] * (K1 + 1) / (terms[w] + norm) for w in hits
                )
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return [(self.tools[key], score) for key, score in ranked[: max(limit, 0)]]
