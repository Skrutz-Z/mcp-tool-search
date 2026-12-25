# mcp-tool-search

[![CI](https://github.com/Skrutz-Z/mcp-tool-search/actions/workflows/ci.yml/badge.svg)](https://github.com/Skrutz-Z/mcp-tool-search/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Connect many MCP servers without filling the model's context with tool definitions.

Every tool definition is sent with every request. With 120 tools that came to about 7,800 tokens before the user had said a word. This gateway sits between the model and your MCP servers and shows it only two tools: one to search, one to call.

```text
$ tool-search search "refund a customer payment" --limit 2
 12.92  billing.refund_payment  Return money for a payment, in full or in part.
  6.69  billing.update_payment_method  Replace the card or bank account on file.
```

## Results

A small local model picks the right tool for 60 requests out of 120 tools. It either sees all definitions, or only the five that the search returns.

| Model | What it sees | Right tool called | Prompt tokens |
|---|---|---|---|
| qwen2.5 1.5B | All 120 tools | 35/60 | 7,784 |
| qwen2.5 1.5B | Search with the raw request | 38/60 | 312 |
| qwen2.5 1.5B | **Search with a query it writes itself** | **41/60** | **364** |
| phi4-mini | All 120 tools | 44/60 | 7,792 |
| phi4-mini | Search with the raw request | 38/60 | 304 |
| phi4-mini | **Search with a query it writes itself** | **45/60** | **365** |

- **About 20 times fewer tokens, with no measurable loss in accuracy.** The count includes the extra call for writing the query. The small gains in accuracy are within chance.
- **Letting the model write the query is worth it.** It finds the right tool more often than the raw request does, 45 to 47 times instead of 38.
- **Indirect requests stay hard in every setup.** When a request does not use the tool's words, the models get 8 to 16 of 30 right, with or without search.

The search itself, without a model:

| Right tool is in the first | 1 | 5 | 10 |
|---|---|---|---|
| Requests that use the tool's words | 100% | 100% | 100% |
| Requests phrased another way | 13% | 27% | 53% |

**Keyword search is the weak spot.** "Give them back the money" shares no word with `refund_payment`. Whether the gateway helps depends on how well the model turns a request into a search.

**Read the numbers with care.** I wrote the tools and the requests myself, and 60 requests are few: a gap of three or four answers means nothing. The models are very small and run on a laptop. Answers were limited to valid tool names, so the benchmark covers choosing a tool, not filling in its arguments.

## Quick start

```bash
git clone https://github.com/Skrutz-Z/mcp-tool-search.git
cd mcp-tool-search
pip install -e ".[dev]"

tool-search stats                                  # size of the 120 demo tools
tool-search search "restart service"
tool-search serve --config examples/servers.json   # the gateway, over stdio
```

To use it, move your servers into a file in the usual `mcpServers` format, and point your MCP client at the gateway:

```json
{
  "mcpServers": {
    "tools": { "command": "tool-search", "args": ["serve", "--config", "/path/to/servers.json"] }
  }
}
```

## What the model sees

| Tool | What it does |
|---|---|
| `search_tools(query)` | Returns a few full definitions, named `server.tool` |
| `call_tool(name, arguments)` | Checks the arguments, then forwards the call |

- **Wrong calls can be fixed in one step.** The error names the closest tool, or says which argument is wrong and shows the schema.
- **Timeouts are honest.** The model is told that the call may still have run, so it does not blindly repeat a payment.
- **One broken server does not stop the rest.** It is skipped with a warning.

## When not to use it

- **With a handful of tools**, send them all. Searching costs an extra round trip.
- **If your model provider has tool search built in**, try that first.

## Limitations

- **Only English keywords.** There is no embedding index yet.
- **Tested with the bundled demo server**, not with third-party servers.
- **Local stdio servers only.** No remote servers, resources or prompts.
- **Client approval rules see `call_tool`**, not the real tool behind it. Rules like "always ask before refunds" have to live in the upstream server.

The design is described in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## License

[MIT](LICENSE)
