"""Positional array validation through the JSON loader, CLI and report writers."""

from decimal import Decimal

import pytest

from .support import BREAK, PASS, REQUEST, RESPONSE, exchange

NUMBER = {"type": "number"}
INTEGER = {"type": "integer"}
STRING = {"type": "string"}
ARRAY = {"type": "array"}
LIST = {**ARRAY, "items": NUMBER}
TUPLE = {**LIST, "prefixItems": [INTEGER]}


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("response", [False, True])
@pytest.mark.parametrize("adding", [False, True])
def test_prefix_and_items_trade_responsibility(check, strict, response, adding):
    old, new = (LIST, TUPLE) if adding else (TUPLE, LIST)
    before, after = ("number", "integer") if adding else ("integer", "number")
    method, root = ("GET", RESPONSE) if response else ("POST", REQUEST)
    code = "schema.type.narrowed" if adding else "schema.type.widened"
    severity = BREAK if adding != response else PASS
    check(
        exchange(response, old),
        exchange(response, new),
        (method, "/x", root + "/prefixItems/0/type", code, severity, before, after),
        strict=strict,
        markdown="schema › prefixItems › 0 › type",
    )


@pytest.mark.parametrize(
    "old,new",
    [
        (LIST, {**LIST, "prefixItems": [NUMBER, NUMBER]}),
        (ARRAY, {**ARRAY, "prefixItems": [True, {}], "items": True}),
        ({**ARRAY, "maxItems": 0}, {**ARRAY, "items": False}),
        ({**ARRAY, "prefixItems": [True, False]}, {**ARRAY, "maxItems": 1}),
        (
            {**ARRAY, "maxItems": 1, "items": INTEGER},
            {**ARRAY, "prefixItems": [INTEGER], "items": False},
        ),
        (
            {**TUPLE, "maxItems": 1, "uniqueItems": True},
            {**TUPLE, "maxItems": 1, "items": STRING},
        ),
        (
            {**ARRAY, "prefixItems": [STRING, False, NUMBER]},
            {**ARRAY, "prefixItems": [STRING], "items": False, "maxItems": 8},
        ),
        ({"type": "string"}, {"type": "string", "prefixItems": [INTEGER]}),
    ],
)
def test_unchanged_effective_positions(check, old, new):
    check(exchange(True, old), exchange(True, new), strict=True)
    check(exchange(False, new), exchange(False, old), strict=True)


def test_order_matters_even_when_both_positions_appear_on_each_side(check):
    old = {**ARRAY, "prefixItems": [INTEGER, STRING]}
    new = {**ARRAY, "prefixItems": [STRING, INTEGER]}
    check(
        exchange(False, old),
        exchange(False, new),
        (
            "POST",
            "/x",
            REQUEST + "/prefixItems/0/type",
            "schema.type.changed",
            BREAK,
            "integer",
            "string",
        ),
        (
            "POST",
            "/x",
            REQUEST + "/prefixItems/1/type",
            "schema.type.changed",
            BREAK,
            "string",
            "integer",
        ),
    )


def test_new_position_uses_old_tail_and_residual_tail_is_compared_once(check):
    old = {**ARRAY, "prefixItems": [STRING], "items": {"type": "number", "multipleOf": 0.1}}
    new = {
        **ARRAY,
        "prefixItems": [STRING, INTEGER],
        "items": {"type": "number", "multipleOf": 0.05},
    }
    check(
        exchange(False, old),
        exchange(False, new),
        (
            "POST",
            "/x",
            REQUEST + "/prefixItems/1/type",
            "schema.type.narrowed",
            BREAK,
            "number",
            "integer",
        ),
        (
            "POST",
            "/x",
            REQUEST + "/items/multipleOf",
            "schema.multipleOf.widened",
            PASS,
            Decimal("0.1"),
            Decimal("0.05"),
        ),
        strict=True,
    )


def test_removed_position_uses_candidate_tail_even_when_the_tail_changes(check):
    old = {**ARRAY, "prefixItems": [INTEGER], "items": True}
    check(
        exchange(True, old),
        exchange(True, LIST),
        (
            "GET",
            "/x",
            RESPONSE + "/prefixItems/0/type",
            "schema.type.widened",
            BREAK,
            "integer",
            "number",
        ),
        ("GET", "/x", RESPONSE + "/items/type", "schema.type.narrowed", PASS, "any", "number"),
    )


def test_prefix_does_not_require_presence(check):
    old = {**ARRAY, "prefixItems": [STRING], "items": False}
    check(
        exchange(False, old),
        exchange(False, {**old, "minItems": 1}),
        ("POST", "/x", REQUEST + "/minItems", "schema.minItems.narrowed", BREAK, 0, 1),
    )


@pytest.mark.parametrize("response", [True, False])
def test_opening_and_closing_a_position_changes_effective_maximum(check, response):
    closed = {**TUPLE, "items": False}
    longer = {**closed, "prefixItems": [INTEGER, STRING]}
    method, root = ("GET", RESPONSE) if response else ("POST", REQUEST)
    check(
        exchange(response, closed),
        exchange(response, longer),
        (
            method,
            "/x",
            root + "/maxItems",
            "schema.maxItems.widened",
            BREAK if response else PASS,
            1,
            2,
        ),
    )
    check(
        exchange(response, longer),
        exchange(response, closed),
        (
            method,
            "/x",
            root + "/maxItems",
            "schema.maxItems.narrowed",
            PASS if response else BREAK,
            2,
            1,
        ),
    )


def test_false_prefix_entry_reached_through_reference_hides_subsequent_entries(check):
    stop = {"$ref": "#/components/schemas/Stop"}
    old = {**ARRAY, "prefixItems": [STRING, stop, NUMBER], "items": STRING}
    new = {**ARRAY, "prefixItems": [STRING], "items": INTEGER}
    check(
        exchange(True, old, {"schemas": {"Stop": False}}),
        exchange(True, new),
        ("GET", "/x", RESPONSE + "/maxItems", "schema.maxItems.widened", BREAK, 1, None),
        strict=True,
    )


def test_new_cap_accounts_for_tail_even_when_old_and_new_types_conflict(check):
    old = {**ARRAY, "prefixItems": [INTEGER, STRING], "items": STRING}
    new = {**TUPLE, "maxItems": 1}
    check(
        exchange(True, old),
        exchange(True, new),
        ("GET", "/x", RESPONSE + "/maxItems", "schema.maxItems.narrowed", PASS, None, 1),
    )


def test_shared_recursive_tuple_reports_each_changed_index(check):
    ref = {"$ref": "#/components/schemas/Frame"}
    sample = {"$ref": "#/components/schemas/Sample"}

    def graph(step):
        frame = {**ARRAY, "prefixItems": [ref, sample, sample], "items": False}
        components = {"schemas": {"Frame": frame, "Sample": {**INTEGER, "multipleOf": step}}}
        return exchange(False, ref, components)

    check(
        graph(2),
        graph(4),
        *[
            (
                "POST",
                "/x",
                REQUEST + f"/prefixItems/{i}/multipleOf",
                "schema.multipleOf.narrowed",
                BREAK,
                2,
                4,
            )
            for i in (1, 2)
        ],
        strict=True,
    )


def test_streamed_tuple_composition_uses_zero_based_candidate_position(check):
    def stream(choices):
        media = {"itemSchema": {**ARRAY, "prefixItems": [STRING, {"anyOf": choices}]}}
        return exchange(True, media, stream=True, version="3.2.0")

    root = "/responses/200/content/application~1json-seq/itemSchema"
    check(
        stream([{**INTEGER, "multipleOf": 4}, STRING]),
        stream([STRING, {**INTEGER, "multipleOf": 2}]),
        (
            "GET",
            "/x",
            root + "/prefixItems/1/anyOf/1/multipleOf",
            "schema.multipleOf.widened",
            BREAK,
            4,
            2,
        ),
        strict=True,
    )


@pytest.mark.parametrize("prefix", [[], {}, None, 0, True, "integer"])
def test_prefix_requires_a_nonempty_array(check, prefix):
    check(
        exchange(False, ARRAY),
        exchange(False, {**ARRAY, "prefixItems": prefix}),
        error=("new spec", "POST /x", ".prefixItems", "nonempty array"),
    )


@pytest.mark.parametrize(
    "entry,diagnostic",
    [
        (None, "object"),
        ([], "object"),
        ({"$ref": "#/components/schemas/Missing"}, "unresolved"),
        ({"$ref": "other.json#/Thing"}, "local JSON Pointer"),
        ({"multipleOf": -1}, "positive number"),
        ({"contains": STRING}, "unsupported schema keywords: contains"),
    ],
)
def test_bad_entries_fail_at_their_use_site_even_beyond_a_cap(check, entry, diagnostic):
    old = {**ARRAY, "maxItems": 1, "prefixItems": [STRING, entry]}
    check(
        exchange(True, old),
        exchange(True, ARRAY),
        strict=True,
        error=("old spec", "GET /x", ".prefixItems[1]", diagnostic),
    )


def test_prefix_is_version_gated_and_migration_uses_old_items(check):
    old = exchange(False, LIST, version="3.0.4")
    unsupported = exchange(False, TUPLE, version="3.0.4")
    check(old, unsupported)
    check(old, unsupported, strict=True, error=("new spec", "unsupported", "prefixItems"))
    check(
        old,
        exchange(False, TUPLE, version="3.1.1"),
        (
            "POST",
            "/x",
            REQUEST + "/prefixItems/0/type",
            "schema.type.narrowed",
            BREAK,
            "number",
            "integer",
        ),
        strict=True,
    )
