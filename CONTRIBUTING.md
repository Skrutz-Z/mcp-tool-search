# Contributing

Bug reports, new requests for the benchmark and better ranking ideas are welcome.

## Setup

```bash
pip install -e ".[dev]"
ruff check . && ruff format . && pytest -q
```

## Improving the ranking

Run `tool-search eval` before and after. Please do not add synonyms that only serve the bundled requests. If you need words from outside the catalog, show that they help on requests you did not look at.

## Commit messages

Use the imperative mood and keep the summary short, for example "Return the schema when arguments are invalid".
