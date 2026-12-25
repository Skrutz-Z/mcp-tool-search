# Architecture

```text
model --> search_tools("refund payment") --> index --> a few full definitions
model --> call_tool("billing.refund_payment", {...}) --> check arguments --> upstream MCP server
```

| Module | Job |
|---|---|
| `index.py` | Keyword search over tool definitions |
| `gateway.py` | Connects to the upstream servers, checks and forwards calls |
| `evaluate.py` | Both benchmarks |
| `catalog.yaml`, `requests.yaml` | 120 synthetic tools and 60 requests |

## Why keyword search

The index is BM25, the classic ranking formula from text search, with extra weight on the tool name. It has no model to download, answers in a fraction of a millisecond, and always gives the same result for the same query. When a search fails, you can see why.

The price is that it only matches words. "Give them back the money" does not find `refund_payment`. The gateway relies on the model to write a query in the language of tools, and the benchmark measures how well that works. An embedding index would be the next thing to try, behind the same `search` method.

## Empty results stay empty

Tools that share no word with the query are never returned. Filling up the list with weak matches would invite the model to pick one of them. Instead it gets a hint to rephrase and the list of servers.

## Errors are written for the model

A wrong tool name returns the closest names. Wrong arguments return what is wrong and the full schema, so the model can fix the call in one step. Arguments are checked before they are forwarded.

A timeout says that the call *may still have run*. Without that sentence, a model is likely to try again and do something twice.

## Names carry the server

Tools are called `server.tool`, so two servers with a `search` tool do not collide. A server that fails to start is skipped with a warning, and the rest keep working.

## How the live benchmark works

Each model chooses a tool in three setups: with all 120 definitions, with the five best matches for the raw request, and with the five best matches for a query it wrote itself. Answers are constrained to valid tool names through a JSON schema. Small models often get the tool call format wrong, and this keeps that out of the numbers.

Token counts come from the model server and not from an estimate. Every answer is stored in `results/live.jsonl`, so each number can be checked.
