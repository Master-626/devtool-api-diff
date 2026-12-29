"""Run with python -m api_diff."""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from . import Document, SpecError, compare, load
from .report import counts, render_json, render_markdown


def _read(path: Path, role: str, *, strict: bool) -> Document:
    try:
        return Document(load(path), strict=strict)
    except (ValueError, OSError, RecursionError) as exc:
        raise SpecError(f"{role} spec {path}: {exc}") from exc


def _write(reports: dict[Path, str], inputs: tuple[Path, Path]):
    existing = []
    for path in reports:
        if path.is_symlink():
            raise OSError(f"refusing symbolic link as output file: {path}")
        if path.is_dir():
            raise OSError(f"expected an output file, got a directory: {path}")
        if not path.exists():
            continue
        if not path.is_file():
            raise OSError(f"expected a regular output file: {path}")
        if any(path.samefile(source) for source in inputs):
            raise OSError(f"refusing to overwrite an input spec: {path}")
        if any(path.samefile(other) for other in existing):
            raise OSError(f"report destinations refer to the same file: {path}")
        existing.append(path)

    # Complete and close all staged writes before replacing even one destination.
    # Each replacement is independent. Exit 2 invalidates the whole set.
    staged = {}
    try:
        for path, text in reports.items():
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=path.parent,
                prefix=".api-diff-",
                delete=False,
            ) as stream:
                staged[path] = Path(stream.name)
                stream.write(text)
        for path in reports:
            os.replace(staged[path], path)
            del staged[path]
    finally:
        for temporary in staged.values():
            temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="api-diff",
        description="Compare two local OpenAPI 3 JSON files from an existing client's perspective.",
        epilog="Exit status: 0 compatible, 1 breaking changes, 2 input or output error.",
        allow_abbrev=False,
    )
    parser.add_argument("old", type=Path, help="baseline API contract")
    parser.add_argument("new", type=Path, help="candidate API contract")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="reject known unsupported assertions in visited schemas",
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=("markdown", "json", "both"),
        default="markdown",
        help="report format (default: markdown)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="file instead of stdout, or a directory for --format both (report.md and report.json)",
    )
    args = parser.parse_args(argv)
    if args.format == "both" and args.output is None:
        parser.error("--format both requires --output DIRECTORY")
    try:
        changes = compare(
            _read(args.old, "old", strict=args.strict),
            _read(args.new, "new", strict=args.strict),
        )
        if args.format == "both":
            args.output.mkdir(parents=True, exist_ok=True)
            reports = {
                args.output / "report.md": render_markdown(changes),
                args.output / "report.json": render_json(changes),
            }
            _write(reports, (args.old, args.new))
        else:
            render = render_json if args.format == "json" else render_markdown
            text = render(changes)
            if args.output is None:
                sys.stdout.write(text)
            else:
                _write({args.output: text}, (args.old, args.new))
        return 1 if counts(changes)["breaking"] else 0
    except (ValueError, OSError, RecursionError) as exc:
        print(f"api-diff: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
