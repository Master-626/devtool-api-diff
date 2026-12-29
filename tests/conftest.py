"""Exercise the full JSON loader and CLI, one direction at a time."""

import json
from decimal import Decimal

import pytest

from api_diff.__main__ import main

from .support import BREAK


@pytest.fixture
def check(tmp_path, capsys):
    def run(old, new, *expected, error=(), strict=False, markdown=None):
        args = []
        for role, spec in (("old", old), ("new", new)):
            path = tmp_path / f"{role}.json"
            path.write_text(spec if isinstance(spec, str) else json.dumps(spec), encoding="utf-8")
            args.append(str(path))
        if strict:
            args.append("--strict")
        status = main([*args, "-f", "json"])
        out, err = capsys.readouterr()
        if error:
            assert status == 2 and out == ""
            assert "Traceback" not in err
            for fragment in error:
                assert fragment in err
            reports = tmp_path / "artifacts"
            assert main([*args, "-f", "both", "-o", str(reports)]) == 2
            assert capsys.readouterr() == ("", err)
            assert not reports.exists()
            return

        assert err == ""
        broken = sum(row[4] == BREAK for row in expected)
        assert status == int(broken > 0)
        report = json.loads(out, parse_float=Decimal)
        assert report["summary"] == {
            "breaking": broken,
            "non_breaking": len(expected) - broken,
            "total": len(expected),
        }
        keys = ("method", "path", "location", "code", "severity", "before", "after")
        assert tuple(tuple(c[k] for k in keys) for c in report["changes"]) == expected
        if markdown is not None:
            assert main(args) == status
            md, err = capsys.readouterr()
            assert not err and markdown in md

    return run
