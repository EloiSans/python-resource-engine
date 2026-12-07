# Contributing

Thanks for helping. This guide covers the setup, the checks a pull request
must pass, and where things go.

## Setup

You need Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --all-packages --all-extras    # .venv with every workspace package
uv run pre-commit install              # run the quick checks on every commit
uv run pytest                          # tests; emulator tests skip when a service is down
```

Most adapters are tested against local services. Start them with Docker:

```bash
docker compose -f compose.emulators.yaml up -d --build
uv run python docker/garage/init.py    # once, for the S3 tests
RESOURCE_ENGINE_REQUIRE_EMULATORS=1 uv run pytest   # fail instead of skipping
```

[docs/adapters.md](docs/adapters.md#emulators) lists the services and their ports.

## What a pull request must pass

CI runs all of this on Python 3.12, 3.13 and 3.14; run it before pushing:

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy                             # types of every package, in strict mode
uv run resource-engine check examples packages adapters evals
uv run resource-engine docs validate --strict
uv run resource-engine i18n status --strict
uv run pytest --cov                     # coverage: 90% overall, 93% core
```

- **Tests for every change.** The suites that guard the core must stay green:
  the lifecycle tests, the authorization conformance suite
  (`tests/conformance`), the adapter contracts and failure injection
  (`tests/failures`). A new adapter runs the contracts that apply to it
  ([contract tests](docs/adapters.md#contract-tests)); a case it can't run is
  declared as a capability, never skipped by hand.
- **Property-based tests** ([Hypothesis](https://hypothesis.readthedocs.io))
  guard the code that reads what clients send and the stores that must agree
  on it: filter keys and values, search, the condition language, and SQL
  keeping exactly the rows the in-memory store keeps (`test_properties.py`
  in the core and in the SQLAlchemy adapter). A store that compiles
  conditions gets the same kind of test. A stateful test
  (`test_lifecycle_properties.py`) runs random sequences of writes,
  transitions, follow-ups, dry runs and failing calls against a model: the
  store, the allowed transitions, the outbox and the history must always
  match it.
- **The architecture.** Ports and neutral logic live in the core
  (`resource-engine`); vendor specifics live in adapters, which depend on the
  core and never the other way round. See [architecture](docs/architecture.md).
- **Documentation.** Public behaviour is documented in `docs/`. Every public
  module, class, method and function in a package's source has a docstring
  (ruff's `D100`-`D104`; tests, examples and tooling are exempt). The guides and
  the API reference build into the documentation site with
  `uv run --group docs sphinx-build -W --keep-going docs _build/docs`; CI
  fails on any warning, such as a broken link or a docstring Sphinx can't
  read. A class implementing a port subclasses it and marks those methods
  `@override`, so they keep the port's docstring ([ports](docs/architecture.md#ports)). Texts people read go
  through gettext and are translated into Catalan and Spanish
  ([translations](docs/i18n.md)).
- **Compatibility.** Follow the rules in [stability](docs/stability.md). A
  breaking change says how to migrate in the package's `CHANGELOG.md`. A
  public module lists its names in `__all__`; the docs and the other
  packages import only those ([public API](docs/stability.md#public-api)). A
  package that needs an engine internal gets it from
  `resource_engine.integration`, added there.
- **Changelog.** Add a line under "Unreleased" in the `CHANGELOG.md` of each
  package you changed.

## Commits and pull requests

Write commit messages that say what changed and why, in plain words. Keep a
pull request to one change; mention the issue it closes.

## Reporting bugs and asking for features

Open an issue with the templates. For security problems, don't open an issue:
follow [SECURITY.md](SECURITY.md).

By contributing you agree that your contribution is licensed under the
[Apache License 2.0](LICENSE), and you agree to follow the
[code of conduct](CODE_OF_CONDUCT.md).
