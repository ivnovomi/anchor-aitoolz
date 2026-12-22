# Contributing to ANCHOR

Thanks for your interest! ANCHOR is early (alpha), and it is built in public.

## Before you start

- For anything larger than a small fix, open an issue or a discussion first, so we can agree on the approach.
- The design lives in [`docs/spec/`](docs/spec/0001-product-specification.md). Architectural changes are discussed there before code.
- This repository uses ANCHOR itself: its decisions are in [`.anchor/`](.anchor/). Run `uv run anchor list` to see them.

## Development

```bash
git clone https://github.com/ivnovomi/anchor-aitoolz
cd anchor-aitoolz
uv sync
uv run pytest
uv run anchor doctor
```

## Guidelines

- Small, focused pull requests with tests.
- No new runtime dependency without a short evaluation: maintenance, license and known vulnerabilities (see [`docs/research/`](docs/research/)).
- Local-first: no network calls in the core.
- By contributing, you agree that your contribution is licensed under the [Apache License 2.0](LICENSE).
