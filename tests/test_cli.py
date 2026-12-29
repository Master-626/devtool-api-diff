import json
import subprocess
import sys
from pathlib import Path

import pytest

from api_diff.__main__ import main

FIXTURES = Path(__file__).parent.parent / "fixtures"
OLD = str(FIXTURES / "old.json")
NEW = str(FIXTURES / "new.json")
COMPATIBLE = str(FIXTURES / "compatible.json")


def test_module_entry_point_reports_mixed_changes():
    result = subprocess.run(
        [sys.executable, "-B", "-m", "api_diff", OLD, NEW, "--format", "json"],
        cwd=FIXTURES.parent,
        check=False,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == 1
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report["summary"] == {"breaking": 8, "non_breaking": 4, "total": 12}
    assert [change["code"] for change in report["changes"]] == [
        "schema.enum.narrowed",
        "request_body.required",
        "operation.removed",
        "parameter.required",
        "schema.type.narrowed",
        "property.optional",
        "schema.enum.widened",
        "response.removed",
        "parameter.added",
        "property.added",
        "response.added",
        "operation.added",
    ]
    assert report["changes"][4] == {
        "severity": "breaking",
        "code": "schema.type.narrowed",
        "method": "GET",
        "path": "/bins/{id}",
        "location": "/parameters/query/depth/schema/type",
        "message": "Schema type narrowed",
        "before": "number",
        "after": "integer",
    }


def test_default_markdown_and_no_changes(capsys):
    assert main([OLD, NEW]) == 1
    mixed = capsys.readouterr()
    assert not mixed.err
    assert mixed.out.startswith("# OpenAPI changes\n\n**8 breaking** · **4 non-breaking**")
    assert mixed.out.index("## Breaking changes") < mixed.out.index("## Non-breaking changes")
    assert "`DELETE /bins/{id}` — Operation removed" in mixed.out
    assert "parameters › query › depth › required" in mixed.out
    assert "responses › 200 › content › application/json" in mixed.out
    assert main([OLD, OLD]) == 0
    assert "No changes detected." in capsys.readouterr().out
    assert main([OLD, OLD, "-f", "json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "summary": {"breaking": 0, "non_breaking": 0, "total": 0},
        "changes": [],
    }


def test_compatible_output_file(tmp_path, capsys):
    report = tmp_path / "diff.json"
    assert main([OLD, COMPATIBLE, "-f", "json", "-o", str(report)]) == 0
    assert capsys.readouterr() == ("", "")
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["summary"] == {"breaking": 0, "non_breaking": 4, "total": 4}
    assert all(c["severity"] == "non_breaking" for c in data["changes"])


def test_both_formats_match_stdout_byte_for_byte(tmp_path, capsys):
    output = tmp_path / "results"
    assert main([OLD, NEW, "--format", "both", "--output", str(output)]) == 1
    assert capsys.readouterr() == ("", "")
    for fmt, filename in (("markdown", "report.md"), ("json", "report.json")):
        assert main([OLD, NEW, "-f", fmt]) == 1
        expected = (FIXTURES.parent / "examples" / filename).read_text(encoding="utf-8")
        assert (output / filename).read_text(encoding="utf-8") == expected
        assert capsys.readouterr().out == expected


@pytest.mark.parametrize(
    "text,problem",
    [
        ("is: yaml", "line 1"),
        ('{"openapi":"3.1.0","paths":{},"paths":{}}', "duplicate JSON key"),
        ('{"openapi":"3.1.0","paths":{},"x":NaN}', "JSON number"),
        ("[]", "document must be an object"),
        ('{"swagger":"2.0","paths":{}}', "OpenAPI 3"),
        ('{"openapi":"3.0.3","paths":[]}', "paths must be an object"),
        ('{"openapi":"3.1.0","paths":{"/x":{"get":null}}}', "GET /x"),
    ],
)
def test_bad_spec_returns_two_without_partial_report(text, problem, tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text(text, encoding="utf-8")
    assert main([OLD, str(bad), "-f", "json"]) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert "new spec" in err and problem in err and "Traceback" not in err


def test_file_errors_and_input_overwrite_guard(tmp_path, capsys):
    missing = tmp_path / "missing.json"
    assert main([str(missing), OLD]) == 2
    assert "old spec" in capsys.readouterr().err
    assert main([OLD, NEW, "-o", str(tmp_path)]) == 2
    assert "directory" in capsys.readouterr().err
    original = tmp_path / "report.json"
    original.write_bytes(Path(OLD).read_bytes())
    assert main([str(original), NEW, "-f", "both", "-o", str(tmp_path)]) == 2
    assert "overwrite" in capsys.readouterr().err
    assert original.read_bytes() == Path(OLD).read_bytes()
    assert not (tmp_path / "report.md").exists()


def test_missing_output_for_both_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        main([OLD, NEW, "-f", "both"])
    assert exc.value.code == 2
    assert "--output" in capsys.readouterr().err


def test_hard_linked_destinations_fail_before_writing(tmp_path, capsys):
    md, report = tmp_path / "report.md", tmp_path / "report.json"
    md.write_bytes(b"previous")
    report.hardlink_to(md)
    assert main([OLD, COMPATIBLE, "-f", "both", "-o", str(tmp_path)]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "same file" in err
    assert md.read_bytes() == report.read_bytes() == b"previous"
    assert set(tmp_path.iterdir()) == {md, report}


@pytest.mark.parametrize("dangling", [True, False])
def test_symbolic_output_links_are_rejected(tmp_path, capsys, dangling):
    target = tmp_path / "target"
    if not dangling:
        target.write_bytes(b"previous")
    report = tmp_path / "report.json"
    report.symlink_to(target)
    assert main([OLD, COMPATIBLE, "-f", "both", "-o", str(tmp_path)]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "symbolic link" in err and report.is_symlink()
    assert not (tmp_path / "report.md").exists()
    if dangling:
        assert not target.exists()
    else:
        assert target.read_bytes() == b"previous"


def test_hard_link_to_input_is_rejected(tmp_path, capsys):
    source = tmp_path / "spec.json"
    source.write_bytes(Path(OLD).read_bytes())
    report = tmp_path / "out.json"
    report.hardlink_to(source)
    assert main([str(source), NEW, "-o", str(report)]) == 2
    assert "overwrite" in capsys.readouterr().err
    assert source.read_bytes() == Path(OLD).read_bytes()


@pytest.mark.parametrize("failure", ["write", "replace", None])
def test_reports_are_staged_and_cleaned_up(tmp_path, capsys, monkeypatch, failure):
    import os
    import tempfile

    md, report = tmp_path / "report.md", tmp_path / "report.json"
    for path in (md, report):
        path.write_bytes(b"previous")
    create = tempfile.NamedTemporaryFile
    replace = os.replace
    files = []

    def fail_write(_):
        raise OSError("injected write error")

    def create_file(**kwargs):
        assert kwargs["dir"] == tmp_path
        stream = create(**kwargs)
        files.append(stream)
        if failure == "write" and len(files) == 2:
            stream.write = fail_write
        return stream

    def replace_file(source, target):
        assert len(files) == 2 and all(f.closed for f in files)
        if failure == "replace" and target == report:
            raise OSError("injected replacement error")
        replace(source, target)

    monkeypatch.setattr(tempfile, "NamedTemporaryFile", create_file)
    monkeypatch.setattr(os, "replace", replace_file)
    status = main([OLD, NEW, "-f", "both", "-o", str(tmp_path)])
    out, err = capsys.readouterr()
    assert not out
    if failure:
        assert status == 2 and "injected" in err and "Traceback" not in err
    else:
        assert status == 1 and not err
    assert set(tmp_path.iterdir()) == {md, report}
    examples = FIXTURES.parent / "examples"
    expected_md = b"previous" if failure == "write" else (examples / md.name).read_bytes()
    expected_json = b"previous" if failure else (examples / report.name).read_bytes()
    assert md.read_bytes() == expected_md
    assert report.read_bytes() == expected_json


def test_review_examples_and_invalid_fixture(tmp_path, capsys):
    review = FIXTURES / "review"
    base = str(review / "baseline.json")
    args = ["--strict", "-f", "both", "-o", str(tmp_path)]
    assert main([base, str(review / "candidate.json"), *args]) == 1
    assert capsys.readouterr() == ("", "")
    data = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert data["summary"] == {"breaking": 6, "non_breaking": 1, "total": 7}
    assert [c["code"] for c in data["changes"]] == [
        "schema.type.changed",
        "schema.type.changed",
        "operation.removed",
        "schema.minimum.narrowed",
        "parameter.added",
        "schema.type.widened",
        "schema.minLength.narrowed",
    ]
    for filename in ("report.md", "report.json"):
        golden = FIXTURES.parent / "examples" / "review" / filename
        assert (tmp_path / filename).read_bytes() == golden.read_bytes()
    assert main([base, str(review / "invalid.json")]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "new spec" in err and "required" in err


@pytest.mark.parametrize("strict", [False, True])
def test_frame_examples_match_in_both_modes(tmp_path, capsys, strict):
    frames = FIXTURES / "frames"
    args = ["-f", "both", "-o", str(tmp_path)]
    if strict:
        args.append("--strict")
    assert main([str(frames / "baseline.json"), str(frames / "candidate.json"), *args]) == 1
    assert capsys.readouterr() == ("", "")
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["summary"] == {"breaking": 4, "non_breaking": 2, "total": 6}
    assert [change["code"] for change in report["changes"]] == [
        "schema.multipleOf.narrowed",
        "schema.type.narrowed",
        "schema.type.widened",
        "schema.multipleOf.widened",
        "schema.multipleOf.widened",
        "schema.maxItems.narrowed",
    ]
    for filename in ("report.md", "report.json"):
        golden = FIXTURES.parent / "examples" / "frames" / filename
        assert (tmp_path / filename).read_bytes() == golden.read_bytes()


def test_compatible_frame_does_not_flag_equivalent_positions_or_integer_step(capsys):
    frames = FIXTURES / "frames"
    args = [str(frames / "baseline.json"), str(frames / "compatible.json")]
    assert main([*args, "--strict", "-f", "json"]) == 0
    out, err = capsys.readouterr()
    assert not err
    report = json.loads(out)
    assert report["summary"] == {"breaking": 0, "non_breaking": 3, "total": 3}
    assert [c["location"] for c in report["changes"]] == [
        "/requestBody/content/application~1json/schema/items/multipleOf",
        "/responses/200/content/application~1json/schema/maxItems",
        "/responses/200/headers/x-period/schema/multipleOf",
    ]
    assert report["changes"][1]["after"] == 2


def test_invalid_frame_rejected_before_creating_report_directory(tmp_path, capsys):
    frames = FIXTURES / "frames"
    args = [str(frames / "baseline.json"), str(frames / "invalid.json")]
    output = tmp_path / "reports"
    assert main([*args, "--strict", "-f", "both", "-o", str(output)]) == 2
    out, err = capsys.readouterr()
    assert not out and not output.exists()
    assert "new spec" in err and "POST /frames" in err
    assert "prefixItems[1].multipleOf" in err and "positive number" in err
