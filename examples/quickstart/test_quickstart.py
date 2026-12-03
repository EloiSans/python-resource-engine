"""docs/quickstart.md works as written: its app runs, and each ``curl`` in it
answers what the page shows (the shown JSON is part of the answer)."""

from __future__ import annotations

import itertools
import json
import re
import shlex
import sys
import types
from pathlib import Path
from typing import Any

import httpx

DOC = Path(__file__).resolve().parents[2] / "docs/quickstart.md"
FENCE = re.compile(r"```(\w+)\n(.*?)```", re.S)


def _blocks() -> list[tuple[str, str]]:
    return [(lang, body) for lang, body in FENCE.findall(DOC.read_text(encoding="utf-8"))]


def _app() -> Any:
    [source] = [body for lang, body in _blocks() if lang == "python"]
    module = types.ModuleType("quickstart_app")
    sys.modules[module.__name__] = module  # dataclasses look their module up
    exec(compile(source, str(DOC), "exec"), module.__dict__)  # noqa: S102 - the doc's own code
    return module.app


def _requests() -> list[tuple[str, str, Any, Any]]:
    """(method, path, body, expected) for each curl followed by a JSON block."""
    blocks, found = _blocks(), []
    for (lang, body), (next_lang, expected) in itertools.pairwise(blocks):
        if lang != "bash" or not body.startswith("curl") or next_lang != "json":
            continue
        args = shlex.split(body)
        method = args[args.index("-X") + 1] if "-X" in args else "GET"
        data = json.loads(args[args.index("-d") + 1]) if "-d" in args else None
        url = next(a for a in args if a.startswith("localhost"))
        found.append((method, url.removeprefix("localhost:8000"), data, json.loads(expected)))
    return found


def _contains(actual: Any, expected: Any) -> bool:
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            k in actual and _contains(actual[k], v) for k, v in expected.items()
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(_contains(a, e) for a, e in zip(actual, expected, strict=True))
        )
    return actual == expected


async def test_the_quickstart_runs_as_written():
    steps = _requests()
    assert len(steps) == 4
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8000") as api:
        for method, path, body, expected in steps:
            response = await api.request(method, path, json=body)
            assert _contains(response.json(), expected), (method, path, response.json())


def test_the_install_names_the_packages_it_imports():
    install = next(body for lang, body in _blocks() if lang == "bash" and "pip install" in body)
    for package in ("resource-engine", "resource-engine-fastapi", "uvicorn"):
        assert package in install
    for subdirectory in ("packages/resource-engine", "packages/resource-engine-fastapi"):
        assert (DOC.parents[1] / subdirectory / "pyproject.toml").is_file()
