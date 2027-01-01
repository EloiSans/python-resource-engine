"""``resource-engine`` command line. Every command accepts ``--json`` for agents and CI."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from resource_engine import HookPoint, ResourceRegistry

from resource_engine_devtools.check import check_domain_imports
from resource_engine_devtools.documentation import introspect, validate
from resource_engine_devtools.documentation.generators import (
    render_ai_context,
    render_json,
    render_markdown,
)
from resource_engine_devtools.loader import find_config, load_authz, load_registry

if TYPE_CHECKING:
    from resource_engine_devtools.i18n import I18nConfig


def _emit(args: argparse.Namespace, data: Any, text: str) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str) if args.json else text)


def _registry(args: argparse.Namespace) -> ResourceRegistry:
    return load_registry(args.app, Path.cwd())


def _consumers(args: argparse.Namespace) -> list[Any]:
    """The ``EventRouter`` consumers: ``--consumer`` or ``[tool.resource-engine] consumers``."""
    from resource_engine_devtools.loader import load_consumers

    return load_consumers(getattr(args, "consumer", None), Path.cwd())


def _optional_registry(args: argparse.Namespace) -> ResourceRegistry | None:
    """The registry when one is configured; hook lints are skipped without it."""
    try:
        return _registry(args)
    except SystemExit:
        if args.app:
            raise
        return None


def _describe_process(cls: type) -> dict[str, Any] | None:
    """What a process reacts to and how events find its instances; ``None`` for
    other resources."""
    from resource_engine.processes import Process

    from resource_engine_devtools.documentation.introspector import _qualname, _reaction_doc

    if not issubclass(cls, Process):
        return None
    reacts = []
    for on in cls.reacts:
        doc = _reaction_doc(on)
        # only classes have a name of their own: ``A | B`` and ``list[A]`` don't
        payload = on.payload.__name__ if isinstance(on.payload, type) else on.payload
        reacts.append(
            {
                "event": doc.event,
                "resource": on.resource,
                "transition": on.transition,
                "action": on.action,
                "key": doc.key,
                "start": doc.start,
                "payload": None if payload is None else str(payload),
                "handler": _qualname(on.handler),
                "description": doc.description,
            }
        )
    return {"correlation": getattr(cls, "correlation", None), "reacts": reacts}


def _describe(registry: ResourceRegistry, name: str | None) -> list[dict[str, Any]]:
    from resource_engine.authz import Catalog

    from resource_engine_devtools.documentation.introspector import _duration

    out = []
    for d in registry:
        if name and d.name != name:
            continue
        hooks: dict[str, list[str]] = {}
        for point in HookPoint:  # contractual order
            for key, fns in d.hooks.items():
                if key.point is point:
                    hooks.setdefault(str(key), []).extend(
                        f"{fn.__module__}.{fn.__qualname__}" for fn in fns
                    )
        out.append(
            {
                "name": d.name,
                "resource": f"{d.resource_cls.__module__}.{d.resource_cls.__qualname__}",
                "model": f"{d.model.__module__}.{d.model.__qualname__}",
                "id": {"field": d.id_field, "type": d.id_type.__name__},
                "operations": list(d.operations),
                "schemas": {role: s.__name__ for role, s in d.schemas.items()},
                "filterable": list(d.filterable),
                "sortable": list(d.sortable),
                "state_machines": [
                    {
                        "name": m.name,
                        "class": m.machine_cls.__qualname__,
                        "field": m.state_field,
                        "since_field": m.since_field,
                        "initial": m.info.initial.id if m.info.initial else None,
                        "transitions": [
                            {
                                "event": t.event,
                                "source": t.source,
                                "target": t.target,
                                "input": getattr(
                                    d.transition_schemas.get(t.event), "__name__", None
                                ),
                            }
                            for t in m.info.transitions
                        ],
                        "timers": [
                            {
                                "event": timer.event,
                                "after": _duration(timer.after),
                                "after_seconds": timer.after.total_seconds(),
                                "since": timer.since,
                                "states": list(timer.states),
                                "data": timer.data,
                                "description": timer.description,
                            }
                            for timer in d.timers
                            if timer.field == m.state_field
                        ],
                    }
                    for m in d.machines.values()
                ],
                "actions": [
                    {
                        "name": a.name,
                        "instance": a.instance,
                        "input": getattr(a.input_schema, "__name__", None),
                        "output": getattr(a.output_schema, "__name__", None),
                    }
                    for a in d.actions.values()
                ],
                "process": _describe_process(d.resource_cls),
                "permissions": [
                    a.name
                    for a in Catalog.from_registry(registry).actions.values()
                    if a.resource == d.name and a.kind not in ("read", "write")
                ],
                "restricted_fields": list(d.restricted_fields),
                "tenant_field": d.tenant_field,
                "version_field": d.version_field,
                "require_version": d.require_version,
                "audit": {
                    "enabled": d.audited,
                    "reads": d.audit_reads,
                    "exclude": list(d.audit_exclude),
                },
                "documents": [
                    {
                        "slot": s.name,
                        "content_types": list(s.content_types),
                        "extensions": list(s.extensions),
                        "max_bytes": s.max_bytes,
                        "multiple": s.multiple,
                        "upload": s.upload,
                        "required_for": list(s.required_for),
                        "processing": s.processing,
                    }
                    for s in d.document_slots.values()
                ],
                "hooks": hooks,
            }
        )
    if name and not out:
        raise SystemExit(f"Resource {name!r} is not registered")
    return out


def cmd_inspect(args: argparse.Namespace) -> int:
    """``resource-engine inspect``: the registered resources, their operations and settings."""
    data = _describe(_registry(args), args.resource)
    lines = []
    for r in data:
        lines.append(f"{r['name']}  ({r['resource']})")
        lines.append(f"  operations: {', '.join(r['operations']) or '-'}")
        lines.append(f"  schemas:    {r['schemas']}")
        for sm in r["state_machines"]:
            lines.append(
                f"  state:      {sm['name']}: {sm['class']} on '{sm['field']}' "
                f"(initial {sm['initial']})"
            )
            for t in sm["transitions"]:
                lines.append(f"    {t['source']} --{t['event']}--> {t['target']}")
            for timer in sm["timers"]:
                lines.append(
                    f"    timer: {timer['event']} after {timer['after']} in "
                    f"{', '.join(map(str, timer['states']))} (since {timer['since']})"
                )
        for a in r["actions"]:
            lines.append(f"  action:     {a['name']} (input {a['input']})")
        if process := r["process"]:
            lines.append(f"  process:    one instance per {process['correlation']}")
            for on in process["reacts"]:
                only = [f"{k} {on[k]}" for k in ("resource", "transition", "action") if on[k]]
                notes = [f"key {on['key']}"]
                notes += [f"payload {on['payload']}"] if on["payload"] else []
                notes += ["starts it"] if on["start"] else []
                lines.append(
                    f"    on {on['event']}{' [' + ', '.join(only) + ']' if only else ''}: "
                    f"{on['handler']} ({', '.join(notes)})"
                )
        lines.append(f"  permissions: {', '.join(r['permissions'])}")
        if r["tenant_field"]:
            lines.append(f"  tenant field: {r['tenant_field']}")
        if r["version_field"]:
            strict = " (required)" if r["require_version"] else ""
            lines.append(f"  version field: {r['version_field']}{strict}")
        if r["restricted_fields"]:
            lines.append(f"  restricted fields: {', '.join(r['restricted_fields'])}")
        audit = r["audit"]
        if not audit["enabled"] or audit["reads"] or audit["exclude"]:
            parts = ["off"] if not audit["enabled"] else []
            parts += ["reads"] if audit["reads"] else []
            parts += [f"exclude {', '.join(audit['exclude'])}"] if audit["exclude"] else []
            lines.append(f"  audit:      {'; '.join(parts)}")
        for s in r["documents"]:
            required = f", required for {'/'.join(s['required_for'])}" if s["required_for"] else ""
            names = f"; {', '.join(s['extensions'])}" if s["extensions"] else ""
            lines.append(
                f"  document:   {s['slot']} ({', '.join(s['content_types'])}{names}{required})"
            )
        for point, fns in r["hooks"].items():
            lines.append(f"  hook {point}: {', '.join(fns)}")
    _emit(args, data, "\n".join(lines))
    return 0


def _asyncapi(args: argparse.Namespace, registry: ResourceRegistry) -> dict[str, Any]:
    """The AsyncAPI document with ``[tool.resource-engine.asyncapi]`` options."""
    from resource_engine.messaging import asyncapi_document

    from resource_engine_devtools.loader import load_consumers

    options = dict(find_config(Path.cwd()).get("asyncapi") or {})
    allowed = {
        "title",
        "version",
        "description",
        "resources",
        "servers",
        "channels",
        "format",
        "source",
        "type_prefix",
    }
    unknown = sorted(set(options) - allowed)
    if unknown:
        raise SystemExit(
            f"Unknown [tool.resource-engine.asyncapi] keys: {', '.join(unknown)} "
            f"(allowed: {', '.join(sorted(allowed))})"
        )
    consumers = load_consumers(getattr(args, "consumer", None), Path.cwd())
    return asyncapi_document(registry, consumers=consumers, **options)


def cmd_docs_asyncapi(args: argparse.Namespace) -> int:
    """``resource-engine docs asyncapi``: write the AsyncAPI document, or check it is up to date."""
    document = _asyncapi(args, _registry(args))
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        from resource_engine_devtools.contracts import breaking_changes
        from resource_engine_devtools.scaffold import ScaffoldError

        try:
            problems = breaking_changes(Path(args.check), document)
        except ScaffoldError as exc:
            _emit(args, {"error": exc.message}, f"error: {exc.message}")
            return 2
        published = Path(args.check).read_text(encoding="utf-8")
        current = json.loads(published) == document
        report = "\n".join(f"BREAKING {p}" for p in problems) or (
            "Same as the published document."
            if current
            else "Compatible changes only: publish the new document."
        )
        data = {
            "breaking": [p.to_dict() for p in problems],
            "changed": not current,
        }
        _emit(args, data, report)
        return 1 if problems else 0
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(json.dumps({"written": [str(target)]}) if args.json else f"wrote {target}")
    else:
        sys.stdout.write(text)
    return 0


def cmd_docs_openapi(args: argparse.Namespace) -> int:
    """``resource-engine docs openapi``: write the application's OpenAPI document."""
    from resource_engine_devtools.loader import add_paths

    add_paths(find_config(Path.cwd()), Path.cwd())
    document = _api_documents().get("openapi")
    if document is None:
        _emit(
            args,
            {"error": "no app"},
            "error: set [tool.resource-engine] app (a FastAPI app or a factory)",
        )
        return 2
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        from resource_engine_devtools.contracts import openapi_breaking_changes

        problems = openapi_breaking_changes(Path(args.check), document)
        current = json.loads(Path(args.check).read_text(encoding="utf-8")) == document
        report = "\n".join(f"BREAKING {p}" for p in problems) or (
            "Same as the published document."
            if current
            else "Compatible changes only: publish the new document."
        )
        _emit(args, {"breaking": [p.to_dict() for p in problems], "changed": not current}, report)
        return 1 if problems else 0
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(json.dumps({"written": [str(target)]}) if args.json else f"wrote {target}")
    else:
        sys.stdout.write(text)
    return 0


def cmd_client_typescript(args: argparse.Namespace) -> int:
    """``resource-engine client typescript``: a TypeScript client of the API,
    from its OpenAPI document and the resources (docs/typescript-client.md)."""
    from resource_engine_devtools.client import render_typescript
    from resource_engine_devtools.loader import add_paths

    add_paths(find_config(Path.cwd()), Path.cwd())
    document = _api_documents().get("openapi")
    if document is None:
        _emit(
            args,
            {"error": "no app"},
            "error: set [tool.resource-engine] app (a FastAPI app or a factory)",
        )
        return 2
    text = render_typescript(document, introspect(_registry(args)))
    if args.check:
        target = Path(args.check)
        current = target.is_file() and target.read_text(encoding="utf-8") == text
        _emit(
            args,
            {"current": current, "file": str(target)},
            f"{target} is up to date."
            if current
            else f"{target} is out of date: run resource-engine client typescript --out {target}",
        )
        return 0 if current else 1
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(json.dumps({"written": [str(target)]}) if args.json else f"wrote {target}")
    else:
        sys.stdout.write(text)
    return 0


def _dependencies(root: Path) -> list[str]:
    """The requirements of the project at ``root``: dependencies and extras."""
    import tomllib

    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return []
    project = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("project", {})
    found = list(project.get("dependencies", []))
    for extra in (project.get("optional-dependencies") or {}).values():
        found.extend(extra)
    return [str(r) for r in found]


def _upgrade_ranges(
    args: argparse.Namespace, packages: list[str], root: Path
) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """Each package's ``(from, to)``, and the packages left out, with why."""
    from resource_engine_devtools.upgrade import declared_versions, installed_versions

    given: dict[str, str] = {}
    everyone = None
    for value in args.from_ or []:
        name, sep, version = value.rpartition("=")
        if sep:
            given[name.strip()] = version.strip()
        else:
            everyone = value.strip()
    declared = declared_versions(_dependencies(root))
    installed = installed_versions(packages)
    ranges, skipped = {}, []
    for package in packages:
        start = given.get(package) or everyone or declared.get(package)
        end = args.to or installed.get(package)
        if start is None:
            skipped.append(f"{package}: no --from and no version in pyproject.toml")
        elif end is None:
            skipped.append(f"{package}: not installed; pass --to")
        else:
            ranges[package] = (start, end)
    return ranges, skipped


def cmd_upgrade(args: argparse.Namespace) -> int:
    """``resource-engine upgrade``: what changes for the application between two
    versions of the engine; ``--fix`` rewrites the mechanical part (docs/upgrading.md)."""
    from resource_engine_devtools.loader import add_paths
    from resource_engine_devtools.upgrade import RULES, Project, upgrade

    config = find_config(Path.cwd())
    root = Path(config.get("_root", Path.cwd()))
    add_paths(config, Path.cwd())
    packages = sorted({r.package for r in RULES})
    ranges, skipped = _upgrade_ranges(args, packages, root)
    paths = [Path(p) for p in args.paths] or [root]
    registry = _optional_registry(args)
    project = Project.read(paths, root, registry)
    findings = upgrade(project, ranges, fix=args.fix, rules=RULES)
    written: list[str] = []
    if args.fix:
        written = project.write()
        for _ in range(5):  # edits that overlapped wait for a fresh read
            again = Project.read(paths, root, registry)
            upgrade(again, ranges, fix=True, rules=RULES)
            more = again.write()
            if not more:
                break
            written = sorted({*written, *more})
    pending = [] if args.fix else [f for f in findings if f.fixed]
    if args.json:
        print(
            json.dumps(
                {
                    "ranges": {k: list(v) for k, v in ranges.items()},
                    "skipped": skipped,
                    "findings": [f.to_json(args.fix) for f in findings],
                    "written": written,
                    "unreadable": project.unreadable,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        print(_upgrade_text(ranges, skipped, findings, written, project.unreadable, args.fix))
    return 1 if args.check and pending else 0


def _upgrade_text(
    ranges: dict[str, tuple[str, str]],
    skipped: list[str],
    findings: list[Any],
    written: list[str],
    unreadable: list[str],
    fixing: bool,
) -> str:
    lines = [f"{package} {start} → {end}" for package, (start, end) in sorted(ranges.items())]
    lines += [f"skipped {reason}" for reason in skipped]
    if not findings:
        lines.append("Nothing to change.")
    for finding in findings:
        rule = finding.rule
        kind = "review" if not rule.fixable else ("fixed" if fixing else "fixable")
        lines.append("")
        lines.append(f"[{kind}] {rule.id} ({rule.package} {rule.version})")
        lines.append(f"  {rule.summary}")
        if rule.link:
            lines.append(f"  {rule.link}")
        lines += [f"  - {where}" for where in finding.fixed]
        lines += [f"  - by hand: {where}" for where in finding.manual]
    if written:
        lines.append("")
        lines.append("rewrote " + ", ".join(written))
    elif not fixing and any(f.fixed for f in findings):
        lines.append("")
        lines.append("run resource-engine upgrade --fix to rewrite the fixable ones")
    lines += [f"couldn't read {file}" for file in unreadable]
    return "\n".join(lines)


def cmd_docs_graphql(args: argparse.Namespace) -> int:
    """``resource-engine docs graphql``: write the GraphQL schema (SDL), or
    compare it with the published one (``--check``)."""
    from resource_engine_devtools.loader import add_paths

    add_paths(find_config(Path.cwd()), Path.cwd())
    sdl = _api_documents().get("graphql")
    if sdl is None:
        _emit(
            args,
            {"error": "no graphql"},
            "error: set [tool.resource-engine] graphql (a GraphQLSchema or a factory)",
        )
        return 2
    text = sdl.rstrip("\n") + "\n"
    if args.check:
        from resource_engine_devtools.contracts import (
            graphql_breaking_changes,
            graphql_dangerous_changes,
        )

        published = Path(args.check).read_text(encoding="utf-8")
        problems = graphql_breaking_changes(published, text)
        warnings = graphql_dangerous_changes(published, text)
        current = published.strip() == text.strip()
        lines = [f"BREAKING {p.message}" for p in problems]
        lines += [f"WARNING {w.message}" for w in warnings]
        if not problems:
            lines.append(
                "Same as the published schema."
                if current
                else "Compatible changes only: publish the new schema."
            )
        data = {
            "breaking": [p.to_dict() for p in problems],
            "dangerous": [w.to_dict() for w in warnings],
            "changed": not current,
        }
        _emit(args, data, "\n".join(lines))
        return 1 if problems else 0
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(json.dumps({"written": [str(target)]}) if args.json else f"wrote {target}")
    else:
        sys.stdout.write(text)
    return 0


def _templates() -> dict[str, Any]:
    """The renderer named in ``[tool.resource-engine] templates``, for the docs."""
    config = find_config(Path.cwd())
    if not config.get("templates"):
        return {}
    from resource_engine_devtools.loader import load_object

    return {
        "templates": load_object(config["templates"]),
        "email_prefix": config.get("email_prefix", "email/"),
    }


def _i18n_config() -> I18nConfig | None:
    from resource_engine_devtools.i18n import load_config

    config = find_config(Path.cwd())
    return load_config(config, Path(str(config.get("_root", Path.cwd()))))


def _docs_locale(args: argparse.Namespace) -> str | None:
    """``--locale``, else the application's source language (if configured)."""
    config = _i18n_config()
    return args.locale or (config.source_locale if config else None)


def _api_documents() -> dict[str, Any]:
    """The application's OpenAPI (``[tool.resource-engine] app``: a FastAPI app or
    a factory) and GraphQL SDL (``graphql``: a ``GraphQLSchema`` or a factory),
    when configured. Building the app runs nothing (no lifespan)."""
    from resource_engine_devtools.loader import load_object

    config = find_config(Path.cwd())
    out: dict[str, Any] = {}
    if config.get("app"):
        app = load_object(str(config["app"]))
        if callable(app) and not hasattr(app, "openapi"):
            app = app()
        out["openapi"] = app.openapi()
    if config.get("graphql"):
        from graphql import GraphQLSchema, print_schema

        schema = load_object(str(config["graphql"]))
        if not isinstance(schema, GraphQLSchema) and callable(schema):
            schema = schema()
        out["graphql"] = print_schema(schema)
    return out


def _docs_model(args: argparse.Namespace, registry: Any) -> Any:
    """The documentation model for ``docs generate`` and ``docs site``: with
    the worker's jobs and, given a ``source_url``, links to the code."""
    config = find_config(Path.cwd())
    root = Path(str(config.get("_root", Path.cwd()))).resolve()
    model = introspect(
        registry,
        load_authz(Path.cwd()),
        consumers=_consumers(args),
        root=root,
        runner=_docs_runner(config),
        source_url=getattr(args, "source_url", None) or config.get("source_url"),
        **_seed(config),
        **_templates(),
    )
    application = config.get("asyncapi") or {}
    model.title = getattr(args, "title", None) or application.get("title")
    model.description = application.get("description")
    return model


def _seed(config: dict[str, Any]) -> dict[str, Any]:
    """The seed policies and the tables of ``[tool.resource-engine]``, for the
    access sentences of the docs and the graph's "access" edges."""
    from resource_engine_devtools.gates_check import load_policies
    from resource_engine_devtools.related_check import load_metadata

    seed = config.get("policies")
    if not seed:
        return {}
    return {"policies": load_policies(seed), "metadata": load_metadata(config.get("metadata"))}


def _docs_runner(config: dict[str, Any]) -> Any:
    """The ``JobRunner`` of ``[tool.resource-engine] worker``, for the jobs
    page. Building it connects to nothing; if it fails anyway (a missing
    setting), the docs go without the page and say why on stderr."""
    if not config.get("worker"):
        return None
    import asyncio

    from resource_engine_devtools.worker import _resolve, load_runner

    try:
        return asyncio.run(_resolve(load_runner(None, Path.cwd())))
    except (Exception, SystemExit) as exc:
        sys.stderr.write(f"warning: the jobs page is left out: the worker failed to build: {exc}\n")
        return None


def cmd_docs_generate(args: argparse.Namespace) -> int:
    """``resource-engine docs generate``: the Markdown documentation of the application."""
    from resource_engine_devtools.documentation.generators.api import (
        api_pages,
        documents_section,
    )
    from resource_engine_devtools.documentation.i18n import docs_locale, translate_model
    from resource_engine_devtools.i18n import po_gettext

    registry = _registry(args)
    model = _docs_model(args, registry)
    locale = _docs_locale(args)
    config = _i18n_config()
    gettext = po_gettext(config, locale) if locale and config else None
    if gettext:
        model = translate_model(model, gettext)
    out = Path(args.out)
    asyncapi = _asyncapi(args, registry)
    with docs_locale(locale):
        if args.format == "json":
            files = {"documentation.json": render_json(model)}
        else:
            files = render_markdown(model)
        pages, documents = api_pages(asyncapi, **_api_documents(), gettext=gettext)
        section = documents_section(documents)
    if args.format != "json":
        files.update(pages)
        if section and "index.md" in files:
            files["index.md"] += section
    files.update(documents)
    for rel, content in files.items():
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _emit(
        args,
        {"written": sorted(str(out / f) for f in files)},
        "\n".join(f"wrote {out / f}" for f in sorted(files)),
    )
    return 0


def cmd_docs_site(args: argparse.Namespace) -> int:
    """``resource-engine docs site``: the static HTML documentation site."""
    from resource_engine_devtools.documentation.generators.site import render_site
    from resource_engine_devtools.i18n import iter_docs_locales, po_gettext

    registry = _registry(args)
    model = _docs_model(args, registry)
    asyncapi = _asyncapi(args, registry)
    config = _i18n_config()
    locales = list(iter_docs_locales(config, args.locale))
    missing: dict[str, set[str]] = {}
    files = render_site(
        model,
        asyncapi=asyncapi,
        title=args.title,
        mermaid_url=args.mermaid_url,
        locales=locales or None,
        translate=(
            (lambda locale: po_gettext(config, locale, missing.setdefault(locale, set())))
            if config
            else None
        ),
        **_api_documents(),
    )
    out = Path(args.out)
    for rel, content in files.items():
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    untranslated = {locale: sorted(texts) for locale, texts in missing.items() if texts}
    for locale, texts in untranslated.items():
        print(f"{len(texts)} texts not translated to {locale}:", file=sys.stderr)
        for text in texts:
            print(f"  - {text.splitlines()[0][:100]}", file=sys.stderr)
    if untranslated:
        print(
            "Add them with `resource-engine i18n extract` and translate the .po files.",
            file=sys.stderr,
        )
    _emit(
        args,
        {
            "written": sorted(str(out / f) for f in files),
            "index": str(out / "index.html"),
            "untranslated": untranslated,
        },
        f"wrote {len(files)} files to {out}; open {out / 'index.html'}",
    )
    return 1 if args.strict and untranslated else 0


def cmd_docs_validate(args: argparse.Namespace) -> int:
    """``resource-engine docs validate``: report missing documentation (errors fail with
    ``--strict``)."""
    findings = validate(introspect(_registry(args), load_authz(Path.cwd())))
    errors = [f for f in findings if f.level == "error"]
    warnings = [f for f in findings if f.level == "warning"]
    failed = bool(errors) or (args.strict and bool(warnings))
    labels = {"ok": "OK  ", "warning": "WARN", "error": "ERR "}
    text = (
        "Documentation validation\n\n"
        + "\n".join(
            f"{labels[f.level]} {f.code} {f.target}: {f.message}"
            for f in findings
            if args.verbose or f.level != "ok"
        )
        + f"\n\n{len(errors)} errors, {len(warnings)} warnings"
    )
    _emit(args, {"passed": not failed, "findings": [f.to_dict() for f in findings]}, text)
    return 1 if failed else 0


def cmd_graph(args: argparse.Namespace) -> int:
    """``resource-engine graph``: how the resources depend on each other, on
    events, consumers and templates (docs/dependencies.md)."""
    from resource_engine_devtools.documentation.generators.mermaid import render_dependencies

    registry = _registry(args)
    graph = introspect(
        registry, consumers=_consumers(args), **_seed(find_config(Path.cwd()))
    ).dependencies
    if args.around:
        if graph.node(f"resource:{args.around}") is None:
            raise SystemExit(f"Unknown resource {args.around!r}")
        graph = graph.around(args.around, args.depth)
    if args.json or args.format == "json":
        data = dataclasses.asdict(graph)
        if args.around:
            data["uses"] = [dataclasses.asdict(e) for e in graph.uses(args.around)]
            data["used_by"] = [dataclasses.asdict(e) for e in graph.used_by(args.around)]
        print(json.dumps(data, indent=2, ensure_ascii=False))
    elif args.format == "mermaid":
        print(render_dependencies(graph, focus=args.around))
    else:
        print(_graph_text(graph, args.around))
    return 0


def _graph_text(graph: Any, around: str | None) -> str:
    """One line per edge, grouped by where it starts: ``invoices → customers
    (references customer_id, restrict)``; ``[code]`` when read from code."""
    lines: list[str] = []
    if around:
        for title, edges, incoming in (
            (f"{around} uses:", graph.uses(around), False),
            (f"{around} is used by:", graph.used_by(around), True),
        ):
            lines.append(title)
            for e in edges:
                other = (e.source if incoming else e.target).removeprefix("resource:")
                lines.append(f"  {other}  ({_edge_text(e)})")
            if not edges:
                lines.append("  -")
        return "\n".join(lines)
    current = None
    for e in sorted(graph.edges, key=lambda e: e.source):
        if e.source != current:
            current = e.source
            lines.append(current.removeprefix("resource:"))
        lines.append(f"  → {e.target.removeprefix('resource:')}  ({_edge_text(e)})")
    return "\n".join(lines) or "No dependencies."


def _edge_text(edge: Any) -> str:
    text = f"{edge.kind} {edge.label}".strip()
    return f"{text} [code]" if edge.origin == "code" else text


def cmd_ai_context(args: argparse.Namespace) -> int:
    """``resource-engine ai context``: the compact description of the application for AI
    assistants."""
    model = introspect(_registry(args), load_authz(Path.cwd()), consumers=_consumers(args))
    content = render_ai_context(model)
    if not args.out:
        print(content, end="")
        return 0
    target = Path(args.out)
    if args.check:
        current = target.read_text(encoding="utf-8") if target.exists() else None
        up_to_date = current == content
        _emit(
            args,
            {"up_to_date": up_to_date, "path": str(target)},
            f"{target}: up to date"
            if up_to_date
            else f"{target}: OUT OF DATE (run resource-engine ai context --out {target})",
        )
        return 0 if up_to_date else 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    _emit(args, {"written": str(target)}, f"wrote {target}")
    return 0


def _project_context(args: argparse.Namespace) -> str | None:
    registry = _optional_registry(args)
    if registry is None:
        return None
    return render_ai_context(
        introspect(registry, load_authz(Path.cwd()), consumers=_consumers(args))
    )


def cmd_ai_install(args: argparse.Namespace) -> int:
    """``resource-engine ai install``: install the skill, context and MCP configuration for
    assistants."""
    from resource_engine_devtools.ai import installer

    targets = installer.parse_targets(args.target)
    root = Path(args.root)
    command = None
    if args.mcp or args.mcp_command:
        command = (
            args.mcp_command.split() if args.mcp_command else installer.default_mcp_command(root)
        )
    result = installer.install(root, targets, _project_context(args), mcp_command=command)
    lines = [f"installed resource-engine skill {result['version']} → {result['skill_path']}"]
    lines += [f"  wrote {name}" for name in result["written"]]
    lines += [f"  removed {name}" for name in result["removed"]]
    if command and not any(t in installer.MCP_CONFIGS for t in targets):
        lines.append(
            "  note: no target with an MCP configuration (claude, cursor, copilot); "
            "the server was not registered"
        )
    _emit(args, result, "\n".join(lines))
    return 0


def cmd_ai_sync(args: argparse.Namespace) -> int:
    """``resource-engine ai sync``: report or refresh installed AI files that drifted."""
    from resource_engine_devtools.ai import installer

    root = Path(args.root)
    context = _project_context(args)
    lock, findings = installer.check(root, context)
    if args.check or lock is None:
        up_to_date = not findings
        text = (
            "AI skill and project context are up to date."
            if up_to_date
            else (
                installer.summary(findings) + "\nRun: resource-engine ai sync"
                if lock is not None
                else installer.summary(findings)
            )
        )
        _emit(args, {"up_to_date": up_to_date, "findings": [f.to_dict() for f in findings]}, text)
        return 0 if up_to_date else 1
    result = installer.install(root, lock["targets"], context, mcp_command=lock.get("mcp_command"))
    lines = [f"synced resource-engine skill {result['version']} → {result['skill_path']}"]
    lines += [f"  wrote {name}" for name in result["written"]] or ["  nothing to update"]
    lines += [f"  removed {name}" for name in result["removed"]]
    _emit(args, result | {"findings": [f.to_dict() for f in findings]}, "\n".join(lines))
    return 0


def cmd_db_init(args: argparse.Namespace) -> int:
    """``resource-engine db init``: create the application's and the engine's tables."""
    from resource_engine_devtools import db

    config = find_config(Path.cwd())
    metadata = args.metadata or config.get("metadata")
    if not metadata:
        raise SystemExit(
            "No metadata given. Pass --metadata pkg.persistence:metadata or set "
            '[tool.resource-engine] metadata = "pkg.persistence:metadata" in pyproject.toml'
        )
    sys_path = [str(p) for p in config.get("paths", [])] or ["."]
    written = db.init(
        Path.cwd(), str(metadata), directory=args.dir, sys_path=sys_path, force=args.force
    )
    lines = [f"wrote {path}" for path in written]
    lines += [
        "",
        "Next:",
        '  alembic revision --autogenerate -m "initial schema"',
        "  alembic upgrade head   # with DATABASE_URL set",
        "  alembic check          # in CI: fails when the code has changes without a migration",
    ]
    _emit(args, {"written": [str(p) for p in written]}, "\n".join(lines))
    return 0


PARTS = ("hook", "event", "slot", "reference", "policy")


def _scaffold_part(args: argparse.Namespace, root: Path, fields: list[Any]) -> Any:
    from resource_engine_devtools import scaffold_parts as parts

    common = {"dry_run": args.dry_run}
    match args.scaffold_command:
        case "hook":
            return parts.hook(
                root, args.package, args.resource, args.function, args.on or [],
                effect=args.effect, **common,
            )  # fmt: skip
        case "event":
            return parts.event(
                root, args.package, args.resource, args.event_class, fields, **common
            )
        case "slot":
            return parts.slot(
                root, args.package, args.resource, args.slot,
                content_types=args.content_type, extensions=args.extension, max_mb=args.max_mb,
                multiple=args.multiple,
                upload=args.upload, required_for=args.required_for, processing=args.processing,
                **common,
            )  # fmt: skip
        case "reference":
            return parts.reference(
                root, args.package, args.resource, args.field_name, args.to,
                relation=args.relation, on_delete=args.on_delete, required=args.required,
                related_name=args.related_name, **common,
            )  # fmt: skip
        case _:
            return parts.policy(
                root, args.package, args.resource, args.role, read_only=args.read_only,
                name=args.name, variable=args.variable, **common,
            )  # fmt: skip


def cmd_scaffold(args: argparse.Namespace) -> int:
    """``resource-engine scaffold``: write a resource, a state machine, an action or another
    part."""
    from resource_engine_devtools import scaffold

    root = Path(args.root) if args.root else _default_root()
    try:
        fields = scaffold.parse_fields(getattr(args, "field", None))
        if args.scaffold_command == "resource":
            machine = (
                scaffold.parse_machine(args.states, args.transitions)
                if args.state_machine or args.states or args.transitions
                else None
            )
            result = scaffold.resource(
                root,
                args.package,
                args.name,
                fields,
                entity=args.entity,
                machine=machine,
                versioned=args.versioned,
                force=args.force,
                dry_run=args.dry_run,
            )
        elif args.scaffold_command == "consumer":
            from resource_engine_devtools.consumer_scaffold import consumer

            result = consumer(
                root,
                args.package,
                args.name,
                Path(args.asyncapi),
                channels=args.channel or (),
                messages=args.message or (),
                type_prefix=args.type_prefix or "",
                force=args.force,
                dry_run=args.dry_run,
            )
        elif args.scaffold_command == "action":
            result = scaffold.action(
                root,
                args.package,
                args.resource,
                args.action_class,
                fields,
                collection=args.collection,
                dry_run=args.dry_run,
            )
        elif args.scaffold_command in PARTS:
            result = _scaffold_part(args, root, fields)
        else:
            states, transitions = scaffold.parse_machine(args.states, args.transitions)
            result = scaffold.state_machine(
                root,
                args.package,
                args.entity,
                states,
                transitions,
                force=args.force,
                dry_run=args.dry_run,
            )
    except scaffold.ScaffoldError as exc:
        _emit(args, {"error": exc.message}, f"error: {exc.message}")
        return 2
    verb = "would write" if args.dry_run else "wrote"
    lines = [f"{verb} {path}" for path in result.written]
    lines += [f"kept {path} (exists; --force to replace)" for path in result.skipped]
    lines += ["", "Next:"] + [f"  - {step}" for step in result.next_steps]
    _emit(args, result.to_dict() | {"dry_run": args.dry_run}, "\n".join(lines))
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    """``resource-engine mcp``: serve the development tools over MCP (stdio)."""
    try:
        import mcp  # noqa: F401
    except ImportError:
        raise SystemExit(
            "The development MCP server needs the mcp extra: "
            "pip install 'resource-engine-devtools[mcp]'"
        ) from None
    import asyncio

    from resource_engine_devtools.mcp_server import DevServer

    asyncio.run(DevServer(Path(args.project) if args.project else None).run_stdio())
    return 0


def _default_root() -> Path:
    config = find_config(Path.cwd())
    paths = config.get("paths") or []
    if paths:
        return Path(str(config["_root"])) / str(paths[0])
    return Path.cwd()


def cmd_check(args: argparse.Namespace) -> int:
    """``resource-engine check``: the architecture and declaration checks (RE-C001 to RE-C014),
    less the findings ``[tool.resource-engine.check.ignore]`` accepts."""
    from resource_engine_devtools.ignores import IgnoreConfigError, apply_ignores, load_ignores

    try:
        ignores = load_ignores(find_config(Path.cwd()))
    except IgnoreConfigError as exc:
        _emit(args, {"error": str(exc)}, f"error: {exc}")
        return 2
    violations = []
    for raw in args.paths or ["."]:
        violations += check_domain_imports(Path(raw))
    from resource_engine.errors import ResourceEngineError

    from resource_engine_devtools import gates_check
    from resource_engine_devtools.declarations_check import check_declarations
    from resource_engine_devtools.events_check import check_events
    from resource_engine_devtools.hooks_check import check_hooks
    from resource_engine_devtools.logic_check import check_logic

    try:
        registry = _optional_registry(args)
    except ResourceEngineError as exc:  # the engine refused a declaration
        registry = None
        violations.append(gates_check.load_error(exc))
    if registry is not None:
        violations += check_hooks(registry)
        violations += check_events(registry)
        violations += check_declarations(registry)
        violations += check_logic(registry)
        config = find_config(Path.cwd())
        from resource_engine_devtools.logic_check import check_repositories

        violations += check_repositories(registry)
        if config.get("templates"):
            from resource_engine_devtools.loader import load_object
            from resource_engine_devtools.templates_check import check_templates

            violations += check_templates(
                registry,
                load_object(config["templates"]),
                prefix=config.get("email_prefix", "email/"),
            )
        else:
            from resource_engine_devtools.templates_check import check_unchecked_templates

            violations += check_unchecked_templates(registry)
        if config.get("metadata"):
            from resource_engine_devtools.listing_check import check_listing
            from resource_engine_devtools.related_check import load_metadata

            violations += check_listing(registry, load_metadata(config["metadata"]))
        seed = args.policies or config.get("policies")
        if seed:
            from resource_engine_devtools.related_check import check_related, load_metadata

            policies = gates_check.load_policies(seed)
            violations += gates_check.check_gates(registry, load_authz(Path.cwd()), policies)
            violations += check_related(
                registry,
                policies,
                load_metadata(config.get("metadata")),
                source=str(seed if isinstance(seed, str) else ", ".join(seed)),
            )
    outcome = apply_ignores(violations, ignores)
    violations = outcome.violations
    lines = [f"{v.code} {v.path}:{v.line}: {v.message}\n    {v.hint}" for v in violations]
    if not violations:
        lines.append("No violations.")
    if outcome.ignored:
        lines.append(f"Ignored ({len(outcome.ignored)}, [tool.resource-engine.check.ignore]):")
        lines += [f"  {v.code} {v.target}: {i.reason}" for v, i in outcome.ignored]
    if outcome.unused:
        lines.append(
            "Ignores that matched nothing (fixed since, or their rule didn't run): "
            + ", ".join(f"{i.code} {i.target!r}" for i in outcome.unused)
        )
    data = {
        "passed": not violations,
        "violations": [v.to_dict() for v in violations],
        "ignored": [{**v.to_dict(), "reason": i.reason} for v, i in outcome.ignored],
        "unused_ignores": [i.to_dict() for i in outcome.unused],
    }
    _emit(args, data, "\n".join(lines))
    return 1 if violations else 0


def cmd_i18n(args: argparse.Namespace) -> int:
    """``resource-engine i18n``: extract, update, compile and report the translations."""
    from resource_engine_devtools import i18n

    config = _i18n_config()
    if config is None:
        _emit(
            args,
            {"error": "no [tool.resource-engine.i18n] section"},
            "error: add [tool.resource-engine.i18n] (directory, source_locale, locales)",
        )
        return 2
    command = args.i18n_command
    if command == "extract":
        project = find_config(Path.cwd())
        root = Path(str(project.get("_root", Path.cwd())))
        paths = [root / str(p) for p in project.get("paths", ["."])]
        model = None
        try:
            registry = _registry(args)
            model = introspect(registry, load_authz(Path.cwd()), consumers=_consumers(args))
            model.description = (project.get("asyncapi") or {}).get("description")
        except SystemExit:
            pass  # no registry configured: code and templates only
        catalog = i18n.extract(config, paths, model=model)
        if args.check:
            new, gone = i18n.stale(config, catalog)
            lines = [f"new: {text}" for text in new] + [f"gone: {text}" for text in gone]
            summary = (
                f"{config.pot} is out of date; run resource-engine i18n extract, update, "
                "translate and compile"
                if lines
                else f"{config.pot} is up to date"
            )
            _emit(
                args,
                {"passed": not lines, "new": new, "gone": gone},
                "\n".join([*lines, summary]),
            )
            return 1 if lines else 0
        path = i18n.write_template(config, catalog)
        count = len([m for m in catalog if m.id])
        _emit(args, {"template": str(path), "messages": count}, f"wrote {path} ({count} messages)")
        return 0
    if command == "update":
        done = i18n.update(config)
        _emit(args, {"locales": done}, "\n".join(f"{loc}: {what}" for loc, what in done.items()))
        return 0
    if command == "compile":
        written = i18n.compile_catalogues(config)
        _emit(
            args,
            {"written": {k: str(v) for k, v in written.items()}},
            "\n".join(f"wrote {v}" for v in written.values()) or "no catalogues",
        )
        return 0
    if command == "export":
        files = i18n.export(config, Path(args.out))
        _emit(args, {"written": [str(f) for f in files]}, "\n".join(f"wrote {f}" for f in files))
        return 0
    report = i18n.status(config)
    lines = [
        f"{s.locale}: {s.translated}/{s.total} translated, {s.fuzzy} fuzzy, "
        f"{len(s.missing)} missing{'' if s.compiled else ' (not compiled)'}"
        for s in report
    ]
    failed = args.strict and any(s.missing or s.fuzzy or not s.compiled for s in report)
    _emit(args, {"passed": not failed, "locales": [s.to_dict() for s in report]}, "\n".join(lines))
    return 1 if failed else 0


def cmd_authz(args: argparse.Namespace) -> int:
    """Artefacts for external policy engines: a Cedar schema, an OPA bundle."""
    registry = _registry(args)
    if args.authz_command == "cedar-schema":
        try:
            from resource_engine_cedar import cedar_schema, validate
        except ImportError:
            _emit(
                args,
                {"error": "install resource-engine-cedar"},
                "error: needs resource-engine-cedar",
            )
            return 2
        types = dict(item.split("=", 1) for item in args.entity_type or [])
        schema = cedar_schema(registry, entity_types=types)
        text = json.dumps(schema, indent=2, sort_keys=True) + "\n"
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
        if args.check:
            problems = validate(Path(args.check), schema)
            _emit(
                args,
                {"passed": not problems, "problems": problems},
                "\n".join(problems) or f"{args.check}: every policy fits the schema",
            )
            return 1 if problems else 0
        if args.out:
            _emit(args, {"written": args.out}, f"wrote {args.out}")
        else:
            sys.stdout.write(text)
        return 0
    try:
        from resource_engine_opa import opa_bundle
    except ImportError:
        _emit(args, {"error": "install resource-engine-opa"}, "error: needs resource-engine-opa")
        return 2
    bundle = opa_bundle(registry, load_authz(Path.cwd()), policies=args.policies)
    Path(args.out).write_bytes(bundle)
    _emit(
        args, {"written": args.out, "bytes": len(bundle)}, f"wrote {args.out} ({len(bundle)} bytes)"
    )
    return 0


def cmd_qa_generate(args: argparse.Namespace) -> int:
    """``resource-engine qa generate``: write the tests generated from the
    declarations, or with ``--check`` fail when the committed ones are out of date."""
    import asyncio

    from resource_engine_devtools.loader import add_paths, find_config
    from resource_engine_devtools.qa import default_kinds, generate

    config = find_config(Path.cwd())
    add_paths(config, Path.cwd())
    qa = config.get("qa") or {}
    directory = Path(args.out or qa.get("directory") or "tests/generated")
    kinds = args.type or default_kinds(config)
    results = asyncio.run(generate(kinds, config, directory, registry_spec=args.app))
    data = [r.to_dict() for r in results]
    if args.check:
        stale = [r for r in results if r.status() in ("new", "changed")]
        lines = [f"{r.path}: {r.status()}" for r in stale]
        lines += [f"{r.kind}: skipped, {r.skipped}" for r in results if r.skipped]
        lines.append(
            "Run: resource-engine qa generate" if stale else "Generated tests are up to date."
        )
        _emit(args, {"up_to_date": not stale, "files": data}, "\n".join(lines))
        return 1 if stale else 0
    lines = []
    for result in results:
        if result.skipped:
            lines.append(f"{result.kind}: skipped, {result.skipped}")
            continue
        status = result.status()
        if status != "unchanged":
            result.path.parent.mkdir(parents=True, exist_ok=True)
            result.path.write_text(result.source, encoding="utf-8")
        lines.append(f"{result.path}: {'unchanged' if status == 'unchanged' else 'written'}")
        lines += [f"  {note}" for note in result.notes]
    _emit(args, {"files": data}, "\n".join(lines))
    return 0


def _qa_files(config: dict[str, Any], out: str | None) -> tuple[dict[str, Path], Path]:
    """The generated test files (kind → path) and the reports directory."""
    from resource_engine_devtools.qa import GENERATORS, default_kinds

    qa = config.get("qa") or {}
    directory = Path(out or qa.get("directory") or "tests/generated")
    files = {kind: directory / GENERATORS[kind].FILENAME for kind in default_kinds(config)}
    return files, Path(qa.get("reports") or "build/qa")


def cmd_qa_run(args: argparse.Namespace) -> int:
    """``resource-engine qa run``: run the generated tests (and ``paths``) with
    pytest; write ``junit.xml`` and ``report.json``; report what was executed
    and what was not checked."""
    import json as _json

    from resource_engine_devtools.loader import find_config
    from resource_engine_devtools.qa.report import add_not_checked, build, read_junit, run_pytest

    root = Path.cwd()
    files, reports = _qa_files(find_config(root), args.out)
    reports = Path(args.reports or reports)
    junit = reports / "junit.xml"
    present = [str(p) for p in files.values() if p.exists()]
    junit.unlink(missing_ok=True)
    code = run_pytest([*present, *args.paths], junit, args.pytest_arg or (), quiet=args.json)
    cases = read_junit(junit) if junit.exists() else []
    report = build(files, cases, junit, root=root)
    report.exit_code = code
    if junit.exists():
        add_not_checked(junit, report.groups, root=root)
    data = report.to_dict(strict=args.strict)
    (reports / "report.json").parent.mkdir(parents=True, exist_ok=True)
    (reports / "report.json").write_text(
        _json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    text = report.text(strict=args.strict) + f"\nReports: {junit}, {reports / 'report.json'}"
    _emit(args, data, text)
    return 0 if report.passed(strict=args.strict) else 1


def cmd_qa_report(args: argparse.Namespace) -> int:
    """``resource-engine qa report``: the report of a JUnit file already written
    (``qa run``'s, or CI's), with the not-checked entries of the generated files."""
    from resource_engine_devtools.loader import find_config
    from resource_engine_devtools.qa.report import build, read_junit

    root = Path.cwd()
    files, reports = _qa_files(find_config(root), args.out)
    junit = Path(args.junit or reports / "junit.xml")
    if not junit.exists():
        _emit(
            args,
            {"error": f"{junit} not found"},
            f"{junit} not found. Run: resource-engine qa run",
        )
        return 2
    report = build(files, read_junit(junit), junit, root=root)
    _emit(args, report.to_dict(strict=args.strict), report.text(strict=args.strict))
    return 0 if report.passed(strict=args.strict) else 1


def build_parser() -> argparse.ArgumentParser:
    """The ``resource-engine`` command's argument parser, with every subcommand."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    common.add_argument("--app", help="registry as module:attribute (default: pyproject config)")

    parser = argparse.ArgumentParser(prog="resource-engine", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("inspect", parents=[common], help="show the resolved resource definitions")
    p.add_argument("resource", nargs="?")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("check", parents=[common], help="architecture, hook/effect and gate lints")
    p.add_argument("paths", nargs="*")
    p.add_argument(
        "--policies",
        help="seed policies as module:attribute (default: pyproject policies); "
        "enables the operations-without-a-gate rule",
    )
    p.set_defaults(func=cmd_check)

    docs = sub.add_parser("docs", help="functional documentation").add_subparsers(
        dest="docs_command", required=True
    )
    p = docs.add_parser("generate", parents=[common])
    p.add_argument("--out", default="docs/functional")
    p.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p.add_argument(
        "--locale", help="language of the docs (default: the i18n source_locale, else English)"
    )
    p.add_argument(
        "--source-url",
        help="links to the code: https://host/repo/blob/main/{path}#L{line} "
        "(default: [tool.resource-engine] source_url)",
    )
    p.set_defaults(func=cmd_docs_generate)
    p = docs.add_parser(
        "asyncapi", parents=[common], help="AsyncAPI 3.0 document of published and consumed events"
    )
    p.add_argument("--out", help="file to write (default: standard output)")
    p.add_argument(
        "--check",
        metavar="PUBLISHED",
        help="compare with the published document; exit 1 on changes that break consumers",
    )
    p.add_argument(
        "--consumer",
        action="append",
        help="EventRouter as module:attribute (repeatable; default: pyproject consumers)",
    )
    p.set_defaults(func=cmd_docs_asyncapi)
    p = docs.add_parser(
        "openapi", parents=[common], help="OpenAPI document of the app ([tool.resource-engine] app)"
    )
    p.add_argument("--out", help="file to write (default: standard output)")
    p.add_argument(
        "--check",
        metavar="PUBLISHED",
        help="compare with the published document; exit 1 on changes that break clients",
    )
    p.set_defaults(func=cmd_docs_openapi)
    p = docs.add_parser(
        "graphql",
        parents=[common],
        help="GraphQL schema (SDL) of the app ([tool.resource-engine] graphql)",
    )
    p.add_argument("--out", help="file to write (default: standard output)")
    p.add_argument(
        "--check",
        metavar="PUBLISHED",
        help="compare with the published schema; exit 1 on changes that break clients",
    )
    p.set_defaults(func=cmd_docs_graphql)
    from resource_engine_devtools.documentation.generators.site import MERMAID_URL

    p = docs.add_parser(
        "site", parents=[common], help="the functional documentation as a static HTML site"
    )
    p.add_argument("--out", default="site")
    p.add_argument("--title", help="site title (default: the AsyncAPI title)")
    p.add_argument(
        "--locale",
        action="append",
        help="a language of the site (repeatable; default: every i18n locale). With several, "
        "each gets its own folder and a language switcher",
    )
    p.add_argument(
        "--mermaid-url",
        default=MERMAID_URL,
        help="Mermaid ES module for the diagrams (self-hosted copy; empty: no diagrams)",
    )
    p.add_argument(
        "--consumer",
        action="append",
        help="EventRouter as module:attribute (repeatable; default: pyproject consumers)",
    )
    p.add_argument(
        "--source-url",
        help="links to the code: https://host/repo/blob/main/{path}#L{line} "
        "(default: [tool.resource-engine] source_url)",
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="fail when a text of the application has no translation in a language of the site",
    )
    p.set_defaults(func=cmd_docs_site)
    p = docs.add_parser("validate", parents=[common])
    p.add_argument("--strict", action="store_true", help="fail on warnings too")
    p.add_argument("-v", "--verbose", action="store_true", help="also list passing checks")
    p.set_defaults(func=cmd_docs_validate)

    p = sub.add_parser(
        "graph",
        parents=[common],
        help="how resources depend on each other, on events, consumers and templates",
    )
    p.add_argument("--around", metavar="RESOURCE", help="only the part near this resource")
    p.add_argument("--depth", type=int, default=1, help="steps from --around (default 1)")
    p.add_argument("--format", choices=["text", "mermaid", "json"], default="text")
    p.add_argument(
        "--consumer",
        action="append",
        help="EventRouter as module:attribute (repeatable; default: pyproject consumers)",
    )
    p.set_defaults(func=cmd_graph)

    client = sub.add_parser("client", help="clients of the HTTP API").add_subparsers(
        dest="client_command", required=True
    )
    p = client.add_parser(
        "typescript",
        parents=[common],
        help="a TypeScript client from the OpenAPI document and the resources",
    )
    p.add_argument("--out", help="file to write (default: standard output)")
    p.add_argument(
        "--check",
        metavar="FILE",
        help="compare with a generated file; exit 1 when it is out of date",
    )
    p.set_defaults(func=cmd_client_typescript)

    p = sub.add_parser(
        "upgrade",
        parents=[common],
        help="what changes for the app between two engine versions; --fix rewrites it",
    )
    p.add_argument("paths", nargs="*", help="files or folders to read (default: the project)")
    p.add_argument(
        "--from",
        dest="from_",
        action="append",
        metavar="VERSION",
        help="the version upgraded from, or PACKAGE=VERSION (repeatable; "
        "default: the lowest version pyproject.toml allows)",
    )
    p.add_argument(
        "--to",
        help="the version upgraded to (default: the installed one; "
        "'unreleased' for changes not released yet)",
    )
    p.add_argument("--fix", action="store_true", help="rewrite what can be rewritten")
    p.add_argument(
        "--check",
        action="store_true",
        help="exit 1 while something --fix would rewrite remains",
    )
    p.set_defaults(func=cmd_upgrade)

    ai = sub.add_parser("ai", help="context for AI coding agents").add_subparsers(
        dest="ai_command", required=True
    )
    p = ai.add_parser("context", parents=[common], help="generate the project catalogue")
    p.add_argument("--out")
    p.add_argument("--check", action="store_true", help="fail if --out is out of date")
    p.set_defaults(func=cmd_ai_context)
    p = ai.add_parser("install", parents=[common], help="install the skill and agent instructions")
    p.add_argument(
        "--target",
        help="comma-separated: claude, agents, cursor, copilot (default: claude,agents)",
    )
    p.add_argument("--root", default=".", help="project root (default: current directory)")
    p.add_argument(
        "--mcp",
        action="store_true",
        help="also register the development MCP server (.mcp.json, .cursor/mcp.json, "
        ".vscode/mcp.json for the targets)",
    )
    p.add_argument(
        "--mcp-command",
        help='command for the MCP server (default: "uv run resource-engine mcp" with a '
        'uv.lock, else "resource-engine mcp")',
    )
    p.set_defaults(func=cmd_ai_install)
    p = ai.add_parser(
        "sync", parents=[common], help="update the installed skill and project context"
    )
    p.add_argument("--check", action="store_true", help="fail if anything is out of date")
    p.add_argument("--root", default=".", help="project root (default: current directory)")
    p.set_defaults(func=cmd_ai_sync)

    db = sub.add_parser("db", help="database migrations (Alembic)").add_subparsers(
        dest="db_command", required=True
    )
    p = db.add_parser("init", help="write alembic.ini and migrations/ for your MetaData")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--metadata", help="MetaData as module:attribute (default: pyproject metadata)")
    p.add_argument("--dir", default="migrations", help="migrations folder (default: migrations)")
    p.add_argument("--force", action="store_true", help="replace existing files")
    p.set_defaults(func=cmd_db_init)

    scaffold = sub.add_parser(
        "scaffold", help="generate a module or one of its parts (action, hook, event, slot...)"
    ).add_subparsers(dest="scaffold_command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--json", action="store_true", help="machine-readable output")
    shared.add_argument("--package", required=True, help="dotted package of the module")
    shared.add_argument(
        "--root", help="directory the package lives in (default: first pyproject path, or .)"
    )
    shared.add_argument("--dry-run", action="store_true", help="show what would be written")
    p = scaffold.add_parser("resource", parents=[shared], help="a new module with one resource")
    p.add_argument("name", help="resource name, plural snake_case (orders)")
    p.add_argument("--entity", help="entity class (default: singular PascalCase of the name)")
    p.add_argument(
        "--field",
        action="append",
        help="name:type[?], type in str text int bool Decimal date "
        "datetime; ? makes it optional (repeatable)",
    )
    p.add_argument("--state-machine", action="store_true", help="add a state machine")
    p.add_argument("--states", help="comma-separated states (default: draft,active,closed)")
    p.add_argument("--transitions", help="event:source>target,... (default: one per step)")
    p.add_argument("--versioned", action="store_true", help="optimistic concurrency")
    p.add_argument("--force", action="store_true", help="overwrite existing files")
    p.set_defaults(func=cmd_scaffold)
    p = scaffold.add_parser("action", parents=[shared], help="an action in an existing module")
    p.add_argument("resource", help="resource name (for the permission and the route)")
    p.add_argument("action_class", metavar="ActionClass")
    p.add_argument("--input", action="append", dest="field", help="input field name:type[?]")
    p.add_argument("--collection", action="store_true", help="not tied to one record")
    p.set_defaults(func=cmd_scaffold)
    p = scaffold.add_parser(
        "consumer",
        parents=[shared],
        help="a typed consumer and its contract tests from a provider's AsyncAPI document",
    )
    p.add_argument("name", help="consumer name, snake_case (payments)")
    p.add_argument("--asyncapi", required=True, help="the provider's AsyncAPI file (JSON or YAML)")
    p.add_argument("--channel", action="append", help="only this provider channel (repeatable)")
    p.add_argument("--message", action="append", help="only this event type (repeatable)")
    p.add_argument("--type-prefix", help="CloudEvents type prefix to strip (com.example.)")
    p.add_argument("--force", action="store_true", help="overwrite existing files")
    p.set_defaults(func=cmd_scaffold)
    p = scaffold.add_parser(
        "state-machine", parents=[shared], help="a state machine in an existing module"
    )
    p.add_argument("entity", help="entity class name (Order)")
    p.add_argument("--states", help="comma-separated states (default: draft,active,closed)")
    p.add_argument("--transitions", help="event:source>target,... (default: one per step)")
    p.add_argument("--force", action="store_true", help="overwrite an existing state machine")
    p.set_defaults(func=cmd_scaffold)
    p = scaffold.add_parser(
        "hook", parents=[shared], help="a hook function, registered on the resource"
    )
    p.add_argument("resource", help="resource name (orders)")
    p.add_argument("function", help="hook function name, snake_case (check_credit)")
    p.add_argument(
        "--on",
        action="append",
        help="hook point: before_create, after_update, before_transition:place, after_commit... "
        "(repeatable)",
    )
    p.add_argument("--effect", action="store_true", help="an external effect (after_commit, async)")
    p.set_defaults(func=cmd_scaffold)
    p = scaffold.add_parser(
        "event", parents=[shared], help="a domain event, declared on the resource"
    )
    p.add_argument("resource", help="resource name (orders)")
    p.add_argument(
        "event_class", metavar="EventClass", help="PascalCase, past tense (OrderShipped)"
    )
    p.add_argument("--field", action="append", help="payload field name:type[?] (repeatable)")
    p.set_defaults(func=cmd_scaffold)
    p = scaffold.add_parser("slot", parents=[shared], help="a document slot on the resource")
    p.add_argument("resource", help="resource name (orders)")
    p.add_argument("slot", help="slot name, snake_case (delivery_note)")
    p.add_argument("--content-type", action="append", help="accepted MIME type (repeatable)")
    p.add_argument(
        "--extension", action="append", help="accepted file name ending, .pdf (repeatable)"
    )
    p.add_argument("--max-mb", type=int, help="size limit in MiB (default 25)")
    p.add_argument("--multiple", action="store_true", help="several documents at once")
    p.add_argument("--upload", choices=["api", "presigned", "any"], help="how bytes arrive")
    p.add_argument(
        "--required-for", action="append", help="transition that needs a document (repeatable)"
    )
    p.add_argument("--processing", action="store_true", help="run the processing pipeline")
    p.set_defaults(func=cmd_scaffold)
    p = scaffold.add_parser("reference", parents=[shared], help="a reference to another resource")
    p.add_argument("resource", help="resource name (orders)")
    p.add_argument("field_name", metavar="field", help="the id field (customer_id)")
    p.add_argument("--to", required=True, help="the referenced resource (customers)")
    p.add_argument("--relation", help="relation name for expand (default: field without _id)")
    p.add_argument("--on-delete", default="restrict", choices=["restrict", "set_null", "cascade"])
    p.add_argument("--required", action="store_true", help="the field can't be empty")
    p.add_argument("--related-name", help="reverse relation on the referenced resource")
    p.set_defaults(func=cmd_scaffold)
    p = scaffold.add_parser(
        "policy", parents=[shared], help="a seed policy granting a role the resource"
    )
    p.add_argument("resource", help="resource name (orders)")
    p.add_argument("--role", required=True, help="the role the policy grants (clerk)")
    p.add_argument("--read-only", action="store_true", help="list, get and downloads only")
    p.add_argument("--name", help="policy name (default: '<Role> manages <resource>')")
    p.add_argument(
        "--variable", default="SEED_POLICIES", help="list in <package>/authz.py to append to"
    )
    p.set_defaults(func=cmd_scaffold)

    qa = sub.add_parser("qa", help="tests generated from the declarations").add_subparsers(
        dest="qa_command", required=True
    )
    p = qa.add_parser(
        "generate", parents=[common], help="write the generated tests (tests/generated)"
    )
    p.add_argument(
        "--type",
        action="append",
        choices=["permissions", "lifecycle", "properties", "api", "pact"],
        help="only this kind of test (repeatable; default: all)",
    )
    p.add_argument(
        "--out", help="directory (default: [tool.resource-engine.qa] directory or tests/generated)"
    )
    p.add_argument("--check", action="store_true", help="fail if a generated test is out of date")
    p.set_defaults(func=cmd_qa_generate)
    strict_help = "fail while generated files list scenarios or properties not checked"
    p = qa.add_parser(
        "run",
        parents=[common],
        help="run the generated tests; write junit.xml and report.json",
    )
    p.add_argument("paths", nargs="*", help="other tests to run and report (as 'other')")
    p.add_argument("--out", help="the generated tests' directory (as for qa generate)")
    p.add_argument(
        "--reports", help="directory (default: [tool.resource-engine.qa] reports or build/qa)"
    )
    p.add_argument(
        "--pytest-arg", action="append", help="pass this argument to pytest (repeatable)"
    )
    p.add_argument("--strict", action="store_true", help=strict_help)
    p.set_defaults(func=cmd_qa_run)
    p = qa.add_parser(
        "report", parents=[common], help="report on a JUnit file qa run (or CI) wrote"
    )
    p.add_argument("--junit", help="the file (default: build/qa/junit.xml)")
    p.add_argument("--out", help="the generated tests' directory (as for qa generate)")
    p.add_argument("--strict", action="store_true", help=strict_help)
    p.set_defaults(func=cmd_qa_report)
    authz = sub.add_parser(
        "authz", help="artefacts for external policy engines (Cedar, OPA)"
    ).add_subparsers(dest="authz_command", required=True)
    p = authz.add_parser(
        "cedar-schema", parents=[common], help="the Cedar schema of the resources and actions"
    )
    p.add_argument("--out", help="write it to this file (default: print it)")
    p.add_argument(
        "--entity-type",
        action="append",
        help="resource=EntityType, as CedarEngine(entity_types=...) (repeatable)",
    )
    p.add_argument("--check", help="validate the .cedar policies in this file or directory")
    p.set_defaults(func=cmd_authz)
    p = authz.add_parser(
        "opa-bundle", parents=[common], help="an OPA bundle: the catalogue and your Rego"
    )
    p.add_argument("--out", default="bundle.tar.gz")
    p.add_argument("--policies", help="a .rego file or a directory of them to include")
    p.set_defaults(func=cmd_authz)

    i18n = sub.add_parser(
        "i18n", help="translation catalogues ([tool.resource-engine.i18n])"
    ).add_subparsers(dest="i18n_command", required=True)
    p = i18n.add_parser(
        "extract", parents=[common], help="messages.pot from code, templates and docs texts"
    )
    p.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 when messages.pot lacks texts of the code or keeps old ones",
    )
    p.set_defaults(func=cmd_i18n)
    p = i18n.add_parser("update", parents=[common], help="create or update each locale's .po")
    p.set_defaults(func=cmd_i18n)
    p = i18n.add_parser("compile", parents=[common], help=".po → .mo for the runtime")
    p.set_defaults(func=cmd_i18n)
    p = i18n.add_parser("status", parents=[common], help="translated, fuzzy, missing per locale")
    p.add_argument("--strict", action="store_true", help="fail on missing or fuzzy texts")
    p.set_defaults(func=cmd_i18n)
    p = i18n.add_parser("export", parents=[common], help="JSON catalogues for front ends")
    p.add_argument("--out", default="locale-json")
    p.set_defaults(func=cmd_i18n)

    p = sub.add_parser("mcp", help="serve these commands as MCP tools for coding agents (stdio)")
    p.add_argument("--project", help="project directory (default: the current one)")
    p.set_defaults(func=cmd_mcp)

    p = sub.add_parser("worker", help="run the application's background jobs and services")
    p.add_argument("--runner", help="JobRunner as module:attribute (default: pyproject worker)")
    p.add_argument("--once", action="store_true", help="run every job once and exit")
    p.add_argument(
        "--job",
        action="append",
        metavar="NAME",
        help="with --once: run only this job (repeat for several), for an outside scheduler",
    )
    p.add_argument("--log-level", default="info", choices=["debug", "info", "warning", "error"])
    p.add_argument(
        "--log-format",
        default="text",
        choices=["text", "json"],
        help="json: one object per line with the job, consumer and correlation id",
    )
    p.set_defaults(func=_worker)
    return parser


def _worker(args: argparse.Namespace) -> int:
    from resource_engine_devtools.worker import cmd_worker

    return cmd_worker(args)


def main(argv: list[str] | None = None) -> int:
    """Run the ``resource-engine`` command; returns its exit code."""
    args = build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
