"""Record consumer-visible changes at their effective operation locations."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .spec import Schema

Pair = tuple[Schema, Schema, bool]


@dataclass
class SchemaPairs:
    """Traversal state shared by all use sites and branch probes in one comparison."""

    active: set[Pair] = field(default_factory=set)
    equal: set[Pair] = field(default_factory=set)
    cycle_hits: int = 0


@dataclass(frozen=True)
class Change:
    severity: str
    code: str
    method: str
    path: str
    location: str
    message: str
    before: object
    after: object


@dataclass(frozen=True)
class Scope:
    changes: list[Change]
    method: str
    path: str
    parts: tuple[str, ...] = ()
    pairs: SchemaPairs = field(default_factory=SchemaPairs)

    @property
    def response(self) -> bool:
        return bool(self.parts) and self.parts[0] == "responses"

    def at(self, *parts: str) -> Scope:
        return replace(self, parts=self.parts + parts)

    def emit(self, code: str, breaking: bool, message: str, before=None, after=None):
        location = "".join("/" + part.replace("~", "~0").replace("/", "~1") for part in self.parts)
        self.changes.append(
            Change(
                "breaking" if breaking else "non_breaking",
                code,
                self.method,
                self.path,
                location,
                message,
                before,
                after,
            )
        )

    def requirement(self, kind: str, name: str, old: bool, new: bool):
        if old != new:
            state = "required" if new else "optional"
            self.emit(f"{kind}.{state}", new != self.response, f"{name} became {state}", old, new)
