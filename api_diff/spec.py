"""Read the parts of an OpenAPI document that affect the comparison."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from decimal import Decimal, DecimalException
from pathlib import Path
from urllib.parse import unquote

from .multiples import Step


class SpecError(ValueError):
    """The input cannot be compared reliably."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise SpecError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _decimal(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except (ValueError, DecimalException) as exc:
        raise SpecError(f"invalid or out-of-range JSON number {text!r}") from exc
    if not value.is_finite():
        raise SpecError(f"invalid or out-of-range JSON number {text!r}")
    return value


def is_number(value) -> bool:
    # Direct users of Document may supply floats. A JSON boolean is never a number.
    if isinstance(value, Decimal):
        return value.is_finite()
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _count(value, minor: int) -> bool:
    if not is_number(value) or value < 0:
        return False
    if type(value) is int:
        return True
    if not minor:
        return False
    if isinstance(value, Decimal):
        return value == value.to_integral_value()
    return value.is_integer()


def load(path: Path) -> dict:
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(
            stream,
            object_pairs_hook=_unique_object,
            parse_constant=_decimal,
            parse_float=_decimal,
        )


def _object(value, where: str) -> dict:
    if not isinstance(value, dict):
        raise SpecError(f"{where} must be an object")
    return value


def _strings(value, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(s, str) for s in value):
        raise SpecError(f"{where} must be an array of strings")
    return value


def _flag(obj: dict, key: str, where: str) -> bool:
    value = obj.get(key, False)
    if not isinstance(value, bool):
        raise SpecError(f"{where}.{key} must be a boolean")
    return value


METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
METHODS_32 = (*METHODS, "query")
RESERVED_METHODS = frozenset(key.upper() for key in METHODS_32)
TYPES = frozenset(("array", "boolean", "integer", "null", "number", "object", "string"))
LENGTHS = {
    "minLength": "string",
    "maxLength": "string",
    "minItems": "array",
    "maxItems": "array",
    "minProperties": "object",
    "maxProperties": "object",
}
ANNOTATIONS = {"title", "description", "examples", "example", "default", "deprecated"}
# Known validation and applicator keywords that the comparison would otherwise skip.
UNSUPPORTED = frozenset(
    {
        "not",
        "if",
        "then",
        "else",
        "dependentRequired",
        "dependentSchemas",
        "dependencies",
        "patternProperties",
        "propertyNames",
        "unevaluatedProperties",
        "contains",
        "minContains",
        "maxContains",
        "unevaluatedItems",
        "additionalItems",
        "$dynamicRef",
        "$recursiveRef",
    }
)


@dataclass(eq=False)
class Schema:
    """One node per resolved schema. References may form a graph with cycles."""

    raw: dict = field(default_factory=dict)
    types: frozenset[str] = TYPES
    properties: dict[str, Schema] = field(default_factory=dict)
    required: frozenset[str] = frozenset()
    items: Schema | None = None
    prefix: list[Schema] = field(default_factory=list)
    step: Step | None = None
    additional: Schema | None = None
    branches: dict[str, list[Schema]] = field(default_factory=dict)
    reductions: dict[str, frozenset[str]] = field(default_factory=dict)


ANY = Schema()
NEVER = Schema(types=frozenset())


@dataclass(frozen=True)
class Media:
    schema: Schema
    item_schema: Schema


Content = dict[str, Media]


def _combine_types(keyword: str, branches: list[Schema]) -> frozenset[str] | None:
    """Reduce simple alternatives to the same representation as a 3.1 type array."""
    if any(b.raw.keys() - ANNOTATIONS - {"type", "nullable"} for b in branches):
        return None
    if keyword == "allOf":
        return TYPES.intersection(*(b.types for b in branches))
    result = frozenset()
    for branch in branches:
        if keyword == "oneOf" and result & branch.types:
            # Exclusive alternatives may interact, e.g. integer overlaps number.
            return None
        result = result | branch.types
    return result


@dataclass
class Field:
    required: bool
    schema: Schema | None
    content: Content


@dataclass
class Response:
    content: Content
    headers: dict[str, Field]


@dataclass
class Operation:
    parameters: dict[tuple[str, str], Field]
    body: Field | None
    responses: dict[str, Response]


class Document:
    def __init__(self, data: dict, *, strict: bool = False):
        self.data = _object(data, "document")
        version = data.get("openapi")
        if not isinstance(version, str) or not re.fullmatch(r"3\.[012]\.\d+", version):
            raise SpecError("expected an OpenAPI 3.0.x, 3.1.x or 3.2.x 'openapi' version")
        self.minor = int(version[2])
        self.strict = strict
        self.schemas: dict[int, Schema] = {}
        self.operations = self._operations()

    def _pointer(self, ref: str, where: str):
        if not isinstance(ref, str) or not ref.startswith("#"):
            raise SpecError(f"{where} needs a local JSON Pointer, got {ref!r}")
        pointer = unquote(ref[1:], errors="strict")
        if pointer and not pointer.startswith("/"):
            raise SpecError(f"{where} unsupported reference {ref!r}")
        target = self.data
        for part in pointer.split("/")[1:]:
            if re.search(r"~(?![01])", part):
                raise SpecError(f"{where} invalid JSON Pointer {ref!r}")
            key = part.replace("~1", "/").replace("~0", "~")
            if isinstance(target, dict) and key in target:
                target = target[key]
            elif (
                isinstance(target, list)
                and re.fullmatch(r"0|[1-9][0-9]*", key)
                and int(key) < len(target)
            ):
                target = target[int(key)]
            else:
                raise SpecError(f"{where} unresolved reference {ref!r}")
        return target

    def _resolve(self, value, where: str, *, schema: bool = False):
        seen = set()
        while isinstance(value, dict) and "$ref" in value:
            ref = value["$ref"]
            if id(value) in seen:
                raise SpecError(f"{where} cyclic reference chain at {ref!r}")
            seen.add(id(value))
            if schema and self.minor:
                siblings = value.keys() - ANNOTATIONS - {"$ref"}
                unsupported = sorted(key for key in siblings if not key.startswith("x-"))
                if unsupported:
                    raise SpecError(
                        f"{where} unsupported schema keywords alongside $ref: "
                        + ", ".join(unsupported)
                    )
            value = self._pointer(ref, where)
        if schema and isinstance(value, bool):
            return value
        return _object(value, where)

    def _path_item(self, value, where: str) -> dict:
        """A Path Item can contribute fields at every link of its reference chain."""
        item = {}
        seen = set()
        while True:
            layer = _object(value, where)
            if id(layer) in seen:
                raise SpecError(f"{where} cyclic Path Item reference")
            seen.add(id(layer))
            for key, field_value in layer.items():
                if key == "$ref":
                    continue
                if key in item:
                    raise SpecError(f"{where} conflicting Path Item field {key!r} across $ref")
                item[key] = field_value
            if "$ref" not in layer:
                return item
            value = self._pointer(layer["$ref"], where)

    def _schema(self, value, where: str) -> Schema:
        raw = self._resolve(value, where, schema=True)
        if isinstance(raw, bool):
            return ANY if raw else NEVER
        if id(raw) in self.schemas:
            return self.schemas[id(raw)]

        if self.strict:
            skipped = sorted(UNSUPPORTED.intersection(raw))
            if self.minor == 0 and "prefixItems" in raw:
                skipped.append("prefixItems")
            if skipped:
                raise SpecError(f"{where} unsupported schema keywords: {', '.join(skipped)}")

        types = TYPES
        if "type" in raw:
            names = raw["type"]
            if isinstance(names, str):
                names = [names]
            types = frozenset(_strings(names, where + ".type"))
            if not types or not types <= TYPES:
                raise SpecError(f"{where} invalid schema type {names!r}")
            if "number" in types:
                types = types | {"integer"}
            if not self.minor and _flag(raw, "nullable", where):
                types = types | {"null"}

        for key in ("readOnly", "writeOnly", "uniqueItems"):
            _flag(raw, key, where)
        for key in ("pattern", "format"):
            if key in raw and not isinstance(raw[key], str):
                raise SpecError(f"{where}.{key} must be a string")
        for key in LENGTHS:
            if key in raw and not _count(raw[key], self.minor):
                raise SpecError(f"{where}.{key} must be a non-negative integer")
        for key in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
            if key.startswith("exclusive") and not self.minor:
                _flag(raw, key, where)
            elif key in raw and not is_number(raw[key]):
                raise SpecError(f"{where}.{key} must be a number")
        if "enum" in raw and (not isinstance(raw["enum"], list) or not raw["enum"]):
            raise SpecError(f"{where}.enum must be a nonempty array")

        node = Schema(raw, types)
        if "multipleOf" in raw:
            step = raw["multipleOf"]
            if not is_number(step) or step <= 0:
                raise SpecError(f"{where}.multipleOf must be a positive number")
            node.step = Step.from_number(step)
        # Intern before descending so a self-referencing property can reuse this node.
        self.schemas[id(raw)] = node
        node.required = frozenset(_strings(raw.get("required", []), where + ".required"))
        props = _object(raw.get("properties", {}), where + ".properties")
        node.properties = {
            key: self._schema(prop, f"{where}.properties[{key!r}]") for key, prop in props.items()
        }
        if "items" in raw:
            node.items = self._schema(raw["items"], where + ".items")
        if self.minor and "prefixItems" in raw:
            prefix = raw["prefixItems"]
            if not isinstance(prefix, list) or not prefix:
                raise SpecError(f"{where}.prefixItems must be a nonempty array")
            node.prefix = [
                self._schema(entry, f"{where}.prefixItems[{i}]") for i, entry in enumerate(prefix)
            ]
        if "additionalProperties" in raw:
            node.additional = self._schema(
                raw["additionalProperties"], where + ".additionalProperties"
            )
        for key in ("allOf", "anyOf", "oneOf"):
            if key not in raw:
                continue
            if not isinstance(raw[key], list) or not raw[key]:
                raise SpecError(f"{where}.{key} must be a nonempty array")
            branches = [
                self._schema(branch, f"{where}.{key}[{i}]") for i, branch in enumerate(raw[key])
            ]
            node.branches[key] = branches
            reduced = _combine_types(key, branches)
            if reduced is not None:
                node.reductions[key] = reduced
        return node

    def _content(self, obj: dict, where: str) -> Content:
        content = {}
        for name, value in _object(obj.get("content", {}), where + ".content").items():
            if name.startswith("x-"):
                continue
            label = f"{where}.content[{name!r}]"
            media = self._resolve(value, label)
            # The type and subtype are case insensitive. Preserve parameter values.
            base, sep, params = name.partition(";")
            key = base.lower() + sep + params
            if key in content:
                raise SpecError(f"{where} duplicate media type {key!r}")
            whole = self._schema(media.get("schema", True), label + ".schema")
            item = ANY
            if self.minor == 2 and "itemSchema" in media:
                item = self._schema(media["itemSchema"], label + ".itemSchema")
            content[key] = Media(whole, item)
        return content

    def _field(self, obj: dict, where: str) -> Field:
        required = _flag(obj, "required", where)
        if "content" in obj:
            if "schema" in obj:
                raise SpecError(f"{where} has both schema and content")
            return Field(required, None, self._content(obj, where))
        return Field(required, self._schema(obj.get("schema", True), where + ".schema"), {})

    def _parameters(self, obj: dict, where: str) -> dict[tuple[str, str], Field]:
        values = obj.get("parameters", [])
        if not isinstance(values, list):
            raise SpecError(f"{where}.parameters must be an array")
        parameters = {}
        for index, value in enumerate(values):
            label = f"{where}.parameters[{index}]"
            param = self._resolve(value, label)
            name, location = param.get("name"), param.get("in")
            if not isinstance(name, str) or not name:
                raise SpecError(f"{label} needs a parameter name")
            if location not in ("query", "header", "path", "cookie") and not (
                location == "querystring" and self.minor == 2
            ):
                raise SpecError(f"{label} invalid parameter location {location!r} for {name!r}")
            label += f" ({location} {name!r})"
            if location == "header":
                name = name.lower()
                if name in ("accept", "content-type", "authorization"):
                    continue
            key = (location, name)
            if key in parameters:
                raise SpecError(f"{label} duplicate parameter")
            if ("schema" in param) == ("content" in param):
                raise SpecError(f"{label} must have exactly one of schema or content")
            if location == "querystring" and "content" not in param:
                raise SpecError(f"{label} must use content")
            field = self._field(param, label)
            if location == "path" and not field.required:
                raise SpecError(f"{label} path parameters must be required (required: true)")
            if "content" in param and (len(param["content"]) != 1 or not field.content):
                raise SpecError(f"{label}.content must have exactly one media type")
            parameters[key] = field
        return parameters

    def _responses(self, op: dict, where: str) -> dict[str, Response]:
        responses = {}
        for status, value in _object(op.get("responses", {}), where + ".responses").items():
            if status.startswith("x-"):
                continue
            if not re.fullmatch(r"default|[1-5](?:[0-9]{2}|XX)", status):
                raise SpecError(f"{where} invalid response status {status!r}")
            label = f"{where} response {status}"
            response = self._resolve(value, label)
            headers = {}
            for name, header in _object(response.get("headers", {}), label + ".headers").items():
                if name.lower() == "content-type":
                    continue
                if name.lower() in headers:
                    raise SpecError(f"{label} duplicate header {name!r}")
                place = f"{label} header {name}"
                headers[name.lower()] = self._field(self._resolve(header, place), place)
            responses[status] = Response(self._content(response, label), headers)
        return responses

    def _operations(self) -> dict[tuple[str, str], Operation]:
        operations = {}
        for path, value in _object(self.data.get("paths"), "paths").items():
            if path.startswith("x-"):
                continue
            if not path.startswith("/"):
                raise SpecError(f"invalid path {path!r}")
            item = self._path_item(value, path)
            inherited = self._parameters(item, path)
            fixed = METHODS_32 if self.minor == 2 else METHODS
            methods = {key.upper(): item[key] for key in fixed if key in item}
            if self.minor == 2:
                extra = _object(
                    item.get("additionalOperations", {}), path + ".additionalOperations"
                )
                for method, op in extra.items():
                    if method in RESERVED_METHODS or not method:
                        raise SpecError(f"{path} invalid additional operation {method!r}")
                    methods[method] = op
            for method, raw in methods.items():
                label = f"{method} {path}"
                op = _object(raw, label)
                parameters = inherited | self._parameters(op, label)
                locations = [location for location, _ in parameters]
                if "querystring" in locations and (
                    locations.count("querystring") > 1 or "query" in locations
                ):
                    raise SpecError(f"{label} querystring conflicts with other query parameters")
                body = None
                if "requestBody" in op:
                    place = label + ".requestBody"
                    obj = self._resolve(op["requestBody"], place)
                    body = Field(_flag(obj, "required", place), None, self._content(obj, place))
                operations[path, method] = Operation(parameters, body, self._responses(op, label))
        return operations
