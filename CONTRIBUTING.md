# Contributing

Bug reports, fixes, documentation improvements, and new features are welcome. Please open an [issue](https://github.com/crug80/luxpower-ha/issues/new/choose) first to discuss anything larger than a small fix.

## Repository Scope & Architecture

- The integration lives in `custom_components/lxp_inverters/` and its tests in `tests/`.
- Protocol/device communication lives in [`pyluxpower`](https://github.com/crug80/pyluxpower).

## Development Setup

```bash
uv sync --locked
```

## Tests, Linting & Type Checking

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy custom_components tests
```

## Translations & Manifest Rules

- Keep `strings.json` and `translations/*.json` synchronized; always expand `[%key:...%]` references in `translations/*.json`.
- Keep `manifest.json` keys sorted alphabetically after `domain` and `name`, and do not add `quality_scale`.

## Pull Requests

- Work on a feature branch with one logical change per PR (put dependency updates in their own PR).
- Do not bump `version` in `manifest.json` or `pyproject.toml`; versioning and releases are handled by the maintainers.
- All CI checks (`CI` and `Validate`) must pass before merging to `main`.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
