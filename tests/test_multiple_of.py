"""Numeric steps tested through real JSON text and both directions of the CLI."""

import json
from decimal import Decimal, localcontext
from fractions import Fraction

import pytest

from api_diff import Document, compare
from api_diff.multiples import Step

from .support import BREAK, PASS, REQUEST, RESPONSE, exchange


def stepped(response, token, kind="number", *, version="3.1.1"):
    schema = {"type": kind}
    if token is not None:
        schema["multipleOf"] = "TOKEN"
    raw = json.dumps(exchange(response, schema, version=version))
    return raw if token is None else raw.replace('"TOKEN"', token)


def finding(response, effect, severity, before, after):
    method, root = ("GET", RESPONSE) if response else ("POST", REQUEST)
    return (
        method,
        "/x",
        root + "/multipleOf",
        "schema.multipleOf." + effect,
        severity,
        Decimal(before) if before else None,
        Decimal(after) if after else None,
    )


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize(
    "response,kind,before,after,effect,severity",
    [
        (False, "integer", None, "2", "narrowed", BREAK),
        (True, "number", "0.3", "0.1", "widened", BREAK),
        (True, "number", None, "0.25", "narrowed", PASS),
        (False, "number", "0.25", None, "widened", PASS),
        (True, "integer", "3", None, "widened", BREAK),
        (False, "number", "0.1", "0.3", "narrowed", BREAK),
        (True, "number", "0.1", "0.3", "narrowed", PASS),
        (False, "number", "0.3", "0.1", "widened", PASS),
        (False, "integer", "6", "4", "changed", BREAK),
        (True, "number", "0.2", "0.3", "changed", BREAK),
        (False, "integer", "1.2", "0.75", "widened", PASS),  # multiples of 6 to multiples of 3
        # Compare steps using the near-multiple and overflow cases in REFERENCES.md.
        (True, "number", "0.25", "8.75", "narrowed", PASS),
        (True, "number", "0.25", "8.75000000000001", "changed", BREAK),
        (True, "integer", "0.123456789", "1e308", "changed", BREAK),
    ],
)
def test_step_direction(check, strict, response, kind, before, after, effect, severity):
    check(
        stepped(response, before, kind),
        stepped(response, after, kind),
        finding(response, effect, severity, before, after),
        strict=strict,
    )


@pytest.mark.parametrize(
    "kind,before,after",
    [
        ("number", "0.30", "3e-1"),
        ("number", "1000", "1e3"),
        ("integer", "1.5", "3"),
        ("integer", "0.6", "0.75"),
        ("integer", None, "0.125"),
        (["integer", "null"], "1.0", None),
        ("string", "2", "5"),
        ("integer", "3e-99999999", "3"),
    ],
)
def test_equivalent_steps_and_irrelevant_types(check, kind, before, after):
    check(stepped(False, before, kind), stepped(False, after, kind), strict=True)


@pytest.mark.parametrize("version", ["3.0.4", "3.1.1", "3.2.0"])
def test_integer_step_detected_across_versions_and_local_refs(check, version):
    old = stepped(False, None, "integer", version=version)
    new = exchange(
        False,
        {"$ref": "#/components/schemas/Even"},
        {"schemas": {"Even": {"type": "integer", "multipleOf": 2}}},
        version=version,
    )
    check(old, new, finding(False, "narrowed", BREAK, None, "2"), strict=True)


@pytest.mark.parametrize("response", [False, True])
def test_number_already_constrained_to_integers(check, response):
    integers = stepped(response, None, "integer")
    check(integers, stepped(response, "1.0"), strict=True)
    check(stepped(response, "3"), stepped(response, "1.5", "integer"), strict=True)
    check(
        stepped(response, "3", "integer"),
        stepped(response, "6"),
        finding(response, "narrowed", PASS if response else BREAK, "3", "6"),
    )


def test_switch_to_integer_and_relax_step_are_distinct(check):
    check(
        stepped(False, "1.5"),
        stepped(False, None, "integer"),
        ("POST", "/x", REQUEST + "/type", "schema.type.narrowed", BREAK, "number", "integer"),
        finding(False, "widened", PASS, "1.5", None),
    )


def test_no_rounding_for_close_steps_in_either_renderer(check):
    old = "0.10000000000000000000000000000001"
    new = "0.30000000000000000000000000000004"
    with localcontext() as context:
        context.prec = 3
        check(
            stepped(True, old),
            stepped(True, new),
            finding(True, "changed", BREAK, old, new),
            strict=True,
            markdown=f"`{old}` → `{new}`",
        )


def test_large_exponent_gaps_do_not_require_expanding_the_numbers(check):
    old, new = "25e-99999999", "1e99999999"
    check(
        stepped(False, old),
        stepped(False, new),
        finding(False, "narrowed", BREAK, old, new),
        strict=True,
    )


@pytest.mark.parametrize("bad", ["0", "-0.0", "-1", "false", "true", '"1"', "null", "[]", "{}"])
def test_bad_step_rejected_before_reporting(check, bad):
    check(
        stepped(False, None),
        stepped(False, bad),
        error=("new spec", "POST /x", ".multipleOf", "positive number"),
    )


def test_bad_step_on_old_side_fails_in_strict_mode(check):
    check(
        stepped(True, "0"),
        stepped(True, "2"),
        strict=True,
        error=("old spec", "GET /x", ".multipleOf", "positive number"),
    )


def test_direct_float_inputs_use_json_decimal_spelling():
    old = Document(exchange(True, {"multipleOf": 0.1}))
    new = Document(exchange(True, {"multipleOf": 0.3}))
    (change,) = compare(old, new)
    assert (change.code, change.severity) == ("schema.multipleOf.narrowed", PASS)


def test_compact_arithmetic_agrees_with_small_exact_fractions():
    # Independent oracle on modest inputs. No exponent-sized powers for the CLI.
    values = [
        Decimal(v) for v in ("0.008", "0.05", "0.125", "0.30", "0.75", "1.2", "3", "20", "1e3")
    ]
    for a in values:
        for b in values:
            left, right = Step.from_number(a), Step.from_number(b)
            assert left.divides(right) == ((Fraction(b) / Fraction(a)).denominator == 1)
            expected = Fraction(b).numerator % Fraction(a).numerator == 0
            assert left.on_integers().divides(right.on_integers()) == expected
