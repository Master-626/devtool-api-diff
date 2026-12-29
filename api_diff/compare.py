"""Compare the effective contract of each operation."""

from collections import Counter

from .changes import Change, SchemaPairs, Scope
from .schema import compare_schema
from .spec import Content, Document, Field, Operation, Response


def _content(scope: Scope, old: Content, new: Content):
    for media in old.keys() - new.keys():
        scope.at(media).emit("media_type.removed", True, "Media type removed")
    for media in new.keys() - old.keys():
        scope.at(media).emit("media_type.added", False, "Media type added")
    for media in old.keys() & new.keys():
        a, b = old[media], new[media]
        compare_schema(scope.at(media, "schema"), a.schema, b.schema)
        compare_schema(scope.at(media, "itemSchema"), a.item_schema, b.item_schema)


def _field(scope: Scope, old: Field | None, new: Field | None, kind: str, name: str):
    if old is None and new is None:
        return
    if new is None:
        scope.emit(f"{kind}.removed", True, f"{name} removed")
    elif old is None:
        state = "Required" if new.required else "Optional"
        scope.emit(
            f"{kind}.added", new.required and not scope.response, f"{state} {name.lower()} added"
        )
    else:
        scope.at("required").requirement(kind, name, old.required, new.required)
        if old.schema is None and new.schema is None:
            _content(scope.at("content"), old.content, new.content)
        elif old.schema is not None and new.schema is not None:
            compare_schema(scope.at("schema"), old.schema, new.schema)
        else:
            scope.emit(f"{kind}.encoding", True, f"{name} switched between schema and content")


def _statuses(keys: set[str]) -> set[str]:
    """Partition the union of the two response maps, skipping fully shadowed rules."""
    result = {key for key in keys if key.isdigit()}
    explicit = Counter(code[0] for code in result)
    for digit in "12345":
        if explicit[digit] == 100:
            continue
        group = digit + "XX"
        if group in keys:
            result.add(group)
        elif "default" in keys:
            result.add("default")
    return result


def _effective(responses: dict[str, Response], status: str) -> Response | None:
    if status in responses:
        return responses[status]
    if status.isdigit() and status[0] + "XX" in responses:
        return responses[status[0] + "XX"]
    return responses.get("default")


def _response(scope: Scope, old: Response | None, new: Response | None):
    if new is None:
        scope.emit("response.removed", True, "Response removed")
    elif old is None:
        scope.emit("response.added", False, "Response added")
    else:
        _content(scope.at("content"), old.content, new.content)
        for name in old.headers.keys() | new.headers.keys():
            _field(
                scope.at("headers", name),
                old.headers.get(name),
                new.headers.get(name),
                "response_header",
                "Response header",
            )


def _operation(scope: Scope, old: Operation, new: Operation):
    for key in old.parameters.keys() | new.parameters.keys():
        _field(
            scope.at("parameters", *key),
            old.parameters.get(key),
            new.parameters.get(key),
            "parameter",
            "Parameter",
        )
    _field(scope.at("requestBody"), old.body, new.body, "request_body", "Request body")
    for status in _statuses(old.responses.keys() | new.responses.keys()):
        _response(
            scope.at("responses", status),
            _effective(old.responses, status),
            _effective(new.responses, status),
        )


def compare(old: Document, new: Document) -> list[Change]:
    changes = []
    pairs = SchemaPairs()
    for key in old.operations.keys() | new.operations.keys():
        path, method = key
        scope = Scope(changes, method, path, pairs=pairs)
        if key not in new.operations:
            scope.emit("operation.removed", True, "Operation removed")
        elif key not in old.operations:
            scope.emit("operation.added", False, "Operation added")
        else:
            _operation(scope, old.operations[key], new.operations[key])
    return sorted(changes, key=lambda c: (c.severity, c.path, c.method, c.location, c.code))
