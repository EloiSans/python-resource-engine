"""JSON Schema (as in an OpenAPI 3.1 document) → TypeScript types.

Covers what Pydantic and FastAPI write: ``$ref``, ``anyOf``/``oneOf``/``allOf``,
``null``, ``enum``/``const``, objects with ``required`` and
``additionalProperties``, arrays and tuples, and the scalar types. Formats
(``date``, ``date-time``…) stay ``string`` and are noted in the JSDoc."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

_IDENTIFIER = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
_REF = "#/components/schemas/"

#: words a TypeScript type may not be named
RESERVED = frozenset({
    "break", "case", "catch", "class", "const", "continue", "debugger", "default", "delete",
    "do", "else", "enum", "export", "extends", "false", "finally", "for", "function", "if",
    "import", "in", "instanceof", "new", "null", "return", "super", "switch", "this", "throw",
    "true", "try", "typeof", "var", "void", "while", "with", "implements", "interface", "let",
    "package", "private", "protected", "public", "static", "yield", "any", "boolean", "number",
    "string", "symbol", "never", "unknown", "object", "undefined",
})  # fmt: skip


def type_name(name: str) -> str:
    """A component name as a TypeScript type name."""
    cleaned = re.sub(r"[^A-Za-z0-9_$]", "_", name)
    if not cleaned or cleaned[0].isdigit() or cleaned in RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned


def property_key(name: str) -> str:
    """An object key, quoted unless it is a plain identifier."""
    return name if _IDENTIFIER.match(name) else json.dumps(name)


def ref_name(ref: str) -> str:
    """The component a ``$ref`` points to."""
    return ref.removeprefix(_REF)


def jsdoc(lines: list[str], indent: str = "") -> str:
    """A JSDoc comment, or nothing for no lines."""
    lines = [line.replace("*/", "*\\/") for line in lines if line]
    if not lines:
        return ""
    if len(lines) == 1:
        return f"{indent}/** {lines[0]} */\n"
    body = "".join(f"{indent} * {line}\n" for line in lines)
    return f"{indent}/**\n{body}{indent} */\n"


def describe(schema: Mapping[str, Any]) -> list[str]:
    """The JSDoc lines of a schema: its description and its format."""
    lines = [" ".join(str(schema["description"]).split())] if schema.get("description") else []
    fmt = _format(schema)
    if fmt:
        lines.append(f"Format: {fmt}.")
    return lines


def _format(schema: Mapping[str, Any]) -> str | None:
    if schema.get("format"):
        return str(schema["format"])
    for part in schema.get("anyOf") or schema.get("oneOf") or ():
        if isinstance(part, Mapping) and part.get("format"):
            return str(part["format"])
    return None


class Converter:
    """Turns schemas into TypeScript, collecting the components they refer to.

    ``overrides`` replaces a property's type: ``{("InvoiceRead", "status"):
    "InvoiceStatus"}``. A nullable property keeps its ``| null``."""

    def __init__(
        self,
        components: Mapping[str, Any],
        overrides: Mapping[tuple[str, str], str] | None = None,
        taken: frozenset[str] = frozenset(),
    ) -> None:
        self.components = components
        self.overrides = dict(overrides or {})
        self.taken = taken  # names the surrounding code declares itself
        self.used: list[str] = []  # components to declare, in first-use order

    def name_of(self, component: str) -> str:
        """The type name of a component, renamed if the code around it took it."""
        name = type_name(component)
        return f"{name}Schema" if name in self.taken else name

    def ref(self, name: str) -> str:
        """The type of a component, which then gets declared."""
        if name not in self.used:
            self.used.append(name)
        return self.name_of(name)

    def type_of(self, schema: Any, indent: str = "") -> str:
        """The TypeScript type of ``schema``."""
        if schema is True or schema is None or schema == {}:
            return "unknown"
        if schema is False:
            return "never"
        if "$ref" in schema:
            return self.ref(ref_name(schema["$ref"]))
        if "const" in schema:
            return json.dumps(schema["const"], ensure_ascii=False)
        if "enum" in schema:
            return _union(json.dumps(v, ensure_ascii=False) for v in schema["enum"])
        for key in ("anyOf", "oneOf"):
            if key in schema:
                return _union(self.type_of(s, indent) for s in schema[key])
        if "allOf" in schema:
            parts = [self.type_of(s, indent) for s in schema["allOf"]]
            return parts[0] if len(parts) == 1 else " & ".join(_group(p) for p in parts)
        kind = schema.get("type")
        if isinstance(kind, list):
            return _union(self.type_of({**schema, "type": k}, indent) for k in kind)
        nullable = " | null" if schema.get("nullable") else ""  # OpenAPI 3.0
        return self._typed(kind, schema, indent) + nullable

    def _typed(self, kind: Any, schema: Mapping[str, Any], indent: str) -> str:
        if kind == "string":
            return "Blob" if schema.get("format") == "binary" else "string"
        if kind in ("integer", "number"):
            return "number"
        if kind == "boolean":
            return "boolean"
        if kind == "null":
            return "null"
        if kind == "array":
            if "prefixItems" in schema:
                return "[" + ", ".join(self.type_of(s, indent) for s in schema["prefixItems"]) + "]"
            return f"{_group(self.type_of(schema.get('items', {}), indent))}[]"
        if kind == "object" or "properties" in schema:
            return self.object_type(schema, indent)
        return "unknown"

    def object_type(self, schema: Mapping[str, Any], indent: str = "", owner: str = "") -> str:
        """An object literal type; ``owner`` is the component's name, for overrides."""
        properties = schema.get("properties") or {}
        extra = schema.get("additionalProperties")
        if not properties:
            if extra in (None, True, {}):
                return "Record<string, unknown>"
            if extra is False:
                return "Record<string, never>"
            return f"Record<string, {self.type_of(extra, indent)}>"
        required = set(schema.get("required") or ())
        inner = indent + "  "
        lines = ["{"]
        for name, prop in properties.items():
            doc = jsdoc(describe(prop) if isinstance(prop, Mapping) else [], inner)
            text = self.type_of(prop, inner)
            override = self.overrides.get((owner, name))
            if override:
                text = override + (" | null" if _allows_null(prop) else "")
            optional = "" if name in required else "?"
            lines.append(f"{doc}{inner}{property_key(name)}{optional}: {text};")
        if extra not in (None, False):
            lines.append(f"{inner}[key: string]: unknown;")
        lines.append(f"{indent}}}")
        return "\n".join(lines)

    def declarations(self) -> str:
        """``export`` declarations of every component used so far (and the ones
        they use), in first-use order."""
        out: list[str] = []
        done: set[str] = set()
        index = 0
        while index < len(self.used):
            name = self.used[index]
            index += 1
            if name in done:
                continue
            done.add(name)
            schema = self.components.get(name, {})
            doc = jsdoc(describe(schema) if isinstance(schema, Mapping) else [])
            if isinstance(schema, Mapping) and schema.get("properties"):
                body = self.object_type(schema, owner=name)
                out.append(f"{doc}export interface {self.name_of(name)} {body}\n")
            else:
                out.append(f"{doc}export type {self.name_of(name)} = {self.type_of(schema)};\n")
        return "\n".join(out)


def _allows_null(schema: Any) -> bool:
    if not isinstance(schema, Mapping):
        return False
    if schema.get("type") == "null" or schema.get("nullable"):
        return True
    if isinstance(schema.get("type"), list) and "null" in schema["type"]:
        return True
    return any(_allows_null(s) for s in schema.get("anyOf") or schema.get("oneOf") or ())


def _group(text: str) -> str:
    """Parenthesised when it is a union or intersection, so ``[]`` applies to all of it."""
    return f"({text})" if (" | " in text or " & " in text) and not text.startswith("{") else text


def _union(parts: Any) -> str:
    seen: list[str] = []
    for part in parts:
        if part not in seen:
            seen.append(part)
    if "unknown" in seen:
        return "unknown"
    # null last, as people write it
    seen.sort(key=lambda p: p == "null")
    return " | ".join(seen) or "never"
