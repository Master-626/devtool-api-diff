"""Render one ordered set of changes for reviewers and for CI."""

import json
import re
from dataclasses import asdict
from decimal import Decimal

from .changes import Change


def counts(changes: list[Change]) -> dict[str, int]:
    breaking = sum(c.severity == "breaking" for c in changes)
    return {"breaking": breaking, "non_breaking": len(changes) - breaking, "total": len(changes)}


def _json(value, *, pretty: bool = False, depth: int = 0) -> str:
    """Keep decimals as unquoted JSON numbers, including inside enum values."""
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("non-finite decimal in report")
        return str(value)
    if not isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, allow_nan=False)

    def child(item):
        return _json(item, pretty=pretty, depth=depth + 1)

    if isinstance(value, dict):
        left, right = "{", "}"
        keys = value if pretty else sorted(value)
        entries = [json.dumps(k, ensure_ascii=False) + ": " + child(value[k]) for k in keys]
    else:
        left, right = "[", "]"
        entries = [child(item) for item in value]
    if not pretty or not entries:
        return left + ", ".join(entries) + right
    end = "\n" + "  " * depth
    start = end + "  "
    return left + start + ("," + start).join(entries) + end + right


def render_json(changes: list[Change]) -> str:
    report = {"summary": counts(changes), "changes": [asdict(c) for c in changes]}
    return _json(report, pretty=True) + "\n"


def _code(text: str) -> str:
    """Keep spec-supplied text inside a single Markdown code span."""
    text = text.replace("\r", r"\r").replace("\n", r"\n")
    fence = "`" * (1 + max((len(s) for s in re.findall(r"`+", text)), default=0))
    pad = " " if text.startswith(("`", " ")) or text.endswith(("`", " ")) else ""
    return fence + pad + text + pad + fence


def _value(value) -> str:
    if value is None:
        return "unconstrained"
    return _code(_json(value))


def _location(pointer: str) -> str:
    parts = pointer.split("/")[1:]
    return " › ".join(p.replace("~1", "/").replace("~0", "~") for p in parts)


def render_markdown(changes: list[Change]) -> str:
    summary = counts(changes)
    lines = [
        "# OpenAPI changes",
        "",
        f"**{summary['breaking']} breaking** · **{summary['non_breaking']} non-breaking**",
    ]
    if not changes:
        lines.extend(["", "No changes detected."])
    for severity, heading in (("breaking", "Breaking"), ("non_breaking", "Non-breaking")):
        if not summary[severity]:
            continue
        lines.extend(["", f"## {heading} changes", ""])
        for change in changes:
            if change.severity != severity:
                continue
            operation = _code(f"{change.method} {change.path}")
            line = f"- {operation} — {change.message}"
            if change.before is not None or change.after is not None:
                line += f" ({_value(change.before)} → {_value(change.after)})"
            lines.append(line)
            if change.location:
                lines.append(f"  - {_code(_location(change.location))}")
    return "\n".join(lines) + "\n"
