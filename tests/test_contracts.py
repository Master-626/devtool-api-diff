"""Exercise the full JSON loader and CLI, one direction at a time."""

import json
from decimal import Decimal

import pytest

from .support import BASE, BREAK, OK, PASS, REQUEST, RESPONSE, Q, document, exchange


def test_referenced_delete_removed(check):
    components = {"pathItems": {"Base": {"get": OK}}}
    check(
        document({**BASE, "delete": OK}, components),
        document(BASE, components),
        ("DELETE", "/x", "", "operation.removed", BREAK, None, None),
    )


def test_inherited_get_requires_local_query(check):
    components = {"pathItems": {"Base": {"get": OK}}}
    check(
        document(BASE, components),
        document({**BASE, "parameters": [Q]}, components),
        ("GET", "/x", "/parameters/query/q", "parameter.added", BREAK, None, None),
    )


def test_chained_paths_are_independent_and_overrides_apply_last(check):
    local = {**Q, "required": False}
    components = {
        "pathItems": {
            "Base": {"get": {**OK, "parameters": [local]}},
            "Next": {**BASE, "post": OK},
        }
    }
    chain = {"$ref": "#/components/pathItems/Next"}
    old = document(chain, components)
    old["paths"]["/y"] = chain
    new = document({**chain, "parameters": [Q]}, components)
    new["paths"]["/y"] = chain
    check(old, new, ("POST", "/x", "/parameters/query/q", "parameter.added", BREAK, None, None))
    inline = document({"get": {**OK, "parameters": [local]}, "post": {**OK, "parameters": [Q]}})
    inline["paths"]["/y"] = {"get": {**OK, "parameters": [local]}, "post": OK}
    check(new, inline)


@pytest.mark.parametrize(
    "item,targets,problem",
    [
        (BASE, {}, "unresolved"),
        (BASE, {"Base": BASE}, "cyclic"),
        (BASE, {"Base": []}, "must be an object"),
        ({**BASE, "get": OK}, {"Base": {"get": OK}}, "get"),
        ({**BASE, "parameters": [Q]}, {"Base": {"parameters": []}}, "parameters"),
        (
            {**BASE, "additionalOperations": {}},
            {"Base": {"additionalOperations": {}}},
            "additionalOperations",
        ),
    ],
)
def test_invalid_path_chains(check, item, targets, problem):
    new = document(item, {"pathItems": targets}, version="3.2.0")
    check(document({"get": OK}), new, error=("new spec", "/x", problem))


def named_key(before, after=None, *, required=False):
    schema = {"type": "object", "additionalProperties": before}
    if after is not None:
        schema["properties"] = {"n": after}
    if required:
        schema["required"] = ["n"]
    return schema


@pytest.mark.parametrize("response", [False, True])
@pytest.mark.parametrize(
    "before,after,change,request_severity,response_severity",
    [
        ("string", "integer", "changed", BREAK, BREAK),
        ("number", "integer", "narrowed", BREAK, PASS),
        ("integer", "number", "widened", PASS, BREAK),
    ],
)
def test_new_name_in_typed_map(
    check, response, before, after, change, request_severity, response_severity
):
    method, root, severity = (
        ("GET", RESPONSE, response_severity) if response else ("POST", REQUEST, request_severity)
    )
    rule = {"type": before}
    check(
        exchange(response, named_key(rule)),
        exchange(response, named_key(rule, {"type": after})),
        (
            method,
            "/x",
            root + "/properties/n/type",
            f"schema.type.{change}",
            severity,
            before,
            after,
        ),
    )


@pytest.mark.parametrize("response", [False, True])
@pytest.mark.parametrize("rule", [True, {}, {"description": "any"}, False, {"type": "integer"}])
def test_new_property_in_open_closed_or_equivalent_map(check, response, rule):
    method, root = ("GET", RESPONSE) if response else ("POST", REQUEST)
    severity = BREAK if response and rule is False else PASS
    check(
        exchange(response, named_key(rule)),
        exchange(response, named_key(rule, {"type": "integer"})),
        (method, "/x", root + "/properties/n", "property.added", severity, None, None),
    )


def test_required_key_and_referenced_array_value_change_independently(check):
    ref = {"$ref": "#/components/schemas/Values"}
    values = {"type": "array", "items": {"type": "integer"}}
    components = {"schemas": {"Values": values}}
    prop = {"type": "array", "items": {"type": "number"}}
    check(
        exchange(False, named_key(ref), components),
        exchange(False, named_key(ref, prop, required=True), components),
        ("POST", "/x", REQUEST + "/properties/n", "property.added", BREAK, None, None),
        (
            "POST",
            "/x",
            REQUEST + "/properties/n/items/type",
            "schema.type.widened",
            PASS,
            "integer",
            "number",
        ),
    )


def test_hidden_property_was_not_an_extra_map_key(check):
    rule = {"type": "string"}
    hidden = {"type": "integer", "readOnly": True}
    check(
        exchange(False, named_key(rule, hidden)),
        exchange(False, named_key(rule, {"type": "integer"})),
        ("POST", "/x", REQUEST + "/properties/n", "property.added", PASS, None, None),
    )


def stream(response, item, *, whole=None, components=None, version="3.2.0"):
    media = {}
    if whole is not None:
        media["schema"] = whole
    if item is not None:
        media["itemSchema"] = item
    return exchange(response, media, components, version=version, stream=True)


@pytest.mark.parametrize("response", [True, False])
@pytest.mark.parametrize("widen", [True, False])
def test_stream_and_complete_payload_are_independent(check, response, widen):
    before, after = ("integer", "number") if widen else ("number", "integer")
    method, root = ("GET", "/responses/200") if response else ("POST", "/requestBody")
    location = root + "/content/application~1json-seq/itemSchema/type"
    severity = BREAK if response == widen else PASS
    code = "schema.type.widened" if widen else "schema.type.narrowed"
    for whole in (None, {"type": "array"}):
        check(
            stream(response, {"type": before}, whole=whole),
            stream(response, {"type": after}, whole=whole),
            (method, "/x", location, code, severity, before, after),
        )


def test_stream_slots_resolve_at_use_site_and_are_version_gated(check):
    ref = {"$ref": "#/components/schemas/Entry"}
    integer = {"type": "integer"}
    inline = stream(True, integer)
    check(inline, stream(True, ref, components={"schemas": {"Entry": integer}}))
    check(inline, stream(True, ref), error=("new spec", "GET /x", "itemSchema", "unresolved"))
    check(stream(True, integer, version="3.1.1"), stream(True, ref, version="3.1.1"))
    check(
        inline,
        stream(True, None),
        (
            "GET",
            "/x",
            "/responses/200/content/application~1json-seq/itemSchema/type",
            "schema.type.widened",
            BREAK,
            "integer",
            "any",
        ),
    )


def test_stream_added_media_does_not_emit_a_change_per_slot(check):
    check(
        document({"get": OK}, version="3.2.0"),
        stream(True, {"type": "integer"}, whole={"type": "array"}),
        (
            "GET",
            "/x",
            "/responses/200/content/application~1json-seq",
            "media_type.added",
            PASS,
            None,
            None,
        ),
    )


@pytest.mark.parametrize("response", [True, False])
@pytest.mark.parametrize("narrow", [True, False])
@pytest.mark.parametrize("reorder", [True, False])
def test_mixed_anyof_reductions_keep_branch_detail(check, response, narrow, reorder):
    broad = {"type": "string"}
    restricted = {**broad, "minLength": 1}
    integer = {"type": "integer"}
    before, after = (broad, restricted) if narrow else (restricted, broad)
    candidate = [integer, after] if reorder else [after, integer]
    method, root = ("GET", RESPONSE) if response else ("POST", REQUEST)
    location = root + f"/anyOf/{int(reorder)}/minLength"
    code = "schema.minLength.narrowed" if narrow else "schema.minLength.widened"
    severity = PASS if response == narrow else BREAK
    check(
        exchange(response, {"anyOf": [before, integer]}),
        exchange(response, {"anyOf": candidate}),
        (method, "/x", location, code, severity, int(not narrow), int(narrow)),
    )


def test_simple_to_overlapping_exclusive_branches_stays_conservative(check):
    string = {"type": "string"}
    old = {"oneOf": [string, {"type": "integer"}]}
    new = {"oneOf": [string, {"minLength": 1}]}
    check(
        exchange(True, old),
        exchange(True, new),
        (
            "GET",
            "/x",
            RESPONSE + "/oneOf",
            "schema.oneOf.changed",
            BREAK,
            {"unmatched": [1]},
            {"unmatched": [1]},
        ),
    )


def parameter_spec(param, *, referenced=False, version="3.1.1"):
    if referenced:
        components = {"parameters": {"P": param}}
        item = {"parameters": [{"$ref": "#/components/parameters/P"}], "get": OK}
    else:
        components = {}
        item = {"get": {**OK, "parameters": [param]}}
    return document(
        item, components, version=version, path="/x/{id}" if param["in"] == "path" else "/x"
    )


PATH_ID = {"in": "path", "name": "id", "schema": {"type": "string"}}
ENCODED = {"in": "query", "name": "q", "content": {"application/json": {"schema": {}}}}


@pytest.mark.parametrize("role,referenced", [("old", True), ("new", False)])
@pytest.mark.parametrize(
    "bad,problem",
    [
        (PATH_ID, "required"),
        ({**PATH_ID, "required": False}, "required"),
        ({**PATH_ID, "required": 1}, "boolean"),
        ({"name": "q", "in": "query"}, "exactly one of"),
        ({**ENCODED, "schema": {}}, "exactly one of"),
        ({**ENCODED, "content": {}}, "exactly one media"),
        ({**ENCODED, "content": {"text/plain": {}, "application/json": {}}}, "exactly one media"),
    ],
)
def test_reject_bad_parameters_on_either_side(check, role, referenced, bad, problem):
    good = {**PATH_ID, "required": True} if bad["in"] == "path" else ENCODED
    docs = {"old": parameter_spec(good), "new": parameter_spec(good)}
    docs[role] = parameter_spec(bad, referenced=referenced)
    check(**docs, error=(role + " spec", "/x", "parameters[0]", repr(bad["name"]), problem))


def test_valid_content_and_ignored_header_parameters(check):
    check(parameter_spec(ENCODED), parameter_spec(ENCODED, referenced=True))
    old = document({"get": OK})
    check(old, parameter_spec({"in": "header", "name": "Authorization"}))
    body = {"content": {"text/plain": {}, "application/json": {}}}
    doc = document({"post": {**OK, "requestBody": body}})
    check(doc, doc)


def test_querystring_is_one_content_parameter_in_32(check):
    param = {**ENCODED, "in": "querystring"}
    valid = parameter_spec(param, version="3.2.0")
    check(valid, valid)
    check(valid, parameter_spec(param), error=("new spec", "querystring", "location"))
    invalid = parameter_spec({**Q, "in": "querystring"}, version="3.2.0")
    check(valid, invalid, error=("new spec", "querystring", "must use content"))
    conflict = parameter_spec(param, version="3.2.0")
    conflict["paths"]["/x"]["parameters"] = [Q]
    check(valid, conflict, error=("new spec", "GET /x", "conflicts"))


def numeric_request(key, token, *, version="3.1.1"):
    raw = json.dumps(exchange(False, {key: "TOKEN"}, version=version))
    return raw.replace('"TOKEN"', token)


def test_precision_survives_both_renderers(check):
    check(
        numeric_request("minimum", "1.0"),
        numeric_request("minimum", "1.0000000000000001"),
        (
            "POST",
            "/x",
            REQUEST + "/minimum",
            "schema.minimum.narrowed",
            BREAK,
            {"exclusive": False, "value": Decimal("1.0")},
            {"exclusive": False, "value": Decimal("1.0000000000000001")},
        ),
        markdown='{"exclusive": false, "value": 1.0000000000000001}',
    )


@pytest.mark.parametrize("version", ["3.1.1", "3.2.0"])
@pytest.mark.parametrize("token", ["1.0", "1e0", "10e-1"])
def test_integral_count_literals_are_equal(check, version, token):
    check(
        numeric_request("minLength", "1", version=version),
        numeric_request("minLength", token, version=version),
    )


@pytest.mark.parametrize("token", ["1.5", "true", "-1", "0.0000000000000000001"])
def test_invalid_counts_are_rejected(check, token):
    check(
        numeric_request("maxItems", "1"),
        numeric_request("maxItems", token),
        error=("new spec", "POST /x", "maxItems", "non-negative integer"),
    )


@pytest.mark.parametrize("token", ["NaN", "-Infinity", "Infinity", "1e9999999999999999999999999"])
def test_invalid_numbers_are_rejected(check, token):
    check(
        numeric_request("maximum", token),
        numeric_request("maximum", "1"),
        error=("old spec", "JSON number"),
    )


def test_nested_enum_values_retain_numeric_equality_and_boolean_identity(check):
    baseline = numeric_request("enum", '[{"n":[1, 1e400]}]')
    check(baseline, numeric_request("enum", '[{"n":[1.0, 10e399]}]'))
    check(
        baseline,
        numeric_request("enum", '[{"n":[true, 1e400]}]'),
        (
            "POST",
            "/x",
            REQUEST + "/enum",
            "schema.enum.changed",
            BREAK,
            [{"n": [1, Decimal("1e400")]}],
            [{"n": [True, Decimal("1e400")]}],
        ),
        markdown='[{"n": [true, 1E+400]}]',
    )


def response_spec(responses):
    return document({"get": {"responses": responses}})


def json_response(kind):
    return {"description": "Result", "content": {"application/json": {"schema": {"type": kind}}}}


@pytest.mark.parametrize(
    "fallback,status", [("2XX", "200"), ("default", "200"), ("default", "2XX")]
)
def test_status_overrides_compare_against_effective_baseline(check, fallback, status):
    integer, number = json_response("integer"), json_response("number")
    baseline = {fallback: integer}
    old = response_spec(baseline)
    check(old, response_spec({**baseline, status: integer}))
    check(
        old,
        response_spec({**baseline, status: number}),
        (
            "GET",
            "/x",
            f"/responses/{status}/content/application~1json/schema/type",
            "schema.type.widened",
            BREAK,
            "integer",
            "number",
        ),
    )


def test_status_precedence_and_removal_revealing_a_fallback(check):
    integer, number = json_response("integer"), json_response("number")
    responses = {"default": number, "2XX": integer}
    before = response_spec(responses)
    override = response_spec({**responses, "200": number})
    check(
        before,
        override,
        ("GET", "/x", RESPONSE + "/type", "schema.type.widened", BREAK, "integer", "number"),
    )
    check(
        override,
        before,
        ("GET", "/x", RESPONSE + "/type", "schema.type.narrowed", PASS, "number", "integer"),
    )
    check(
        response_spec({"2XX": number, "200": integer}),
        response_spec({"2XX": number}),
        ("GET", "/x", RESPONSE + "/type", "schema.type.widened", BREAK, "integer", "number"),
    )


def test_status_header_contract_and_genuinely_new_status(check):
    result = json_response("integer")
    headers = {"X-Id": {"schema": {"type": "integer"}, "required": True}}
    baseline = {"2XX": {**result, "headers": headers}}
    check(
        response_spec(baseline),
        response_spec({**baseline, "200": result, "400": result}),
        ("GET", "/x", "/responses/200/headers/x-id", "response_header.removed", BREAK, None, None),
        ("GET", "/x", "/responses/400", "response.added", PASS, None, None),
    )


def test_fully_shadowed_default_is_ignored(check):
    groups = {status: json_response("integer") for status in ("1XX", "2XX", "3XX", "4XX", "5XX")}
    check(response_spec(groups), response_spec({**groups, "default": json_response("string")}))


def test_strict_rejects_known_omissions_at_visited_use_sites_only(check):
    old = exchange(False, {"type": "integer"})
    assertion = {"type": "integer", "not": {"const": 0}}
    components = {"schemas": {"Nonzero": assertion}}
    new = exchange(False, {"$ref": "#/components/schemas/Nonzero"}, components)
    check(old, new)
    check(old, new, strict=True, error=("new spec", "POST /x", "keywords: not"))
    check(new, old, strict=True, error=("old spec", "POST /x", "keywords: not"))
    check(old, exchange(False, {"type": "integer"}, components), strict=True)
    stream_rule = {"anyOf": [{"type": "string"}, {"not": {"type": "object"}}]}
    check(
        old,
        stream(True, stream_rule),
        strict=True,
        error=("new spec", "GET /x", "itemSchema.anyOf[1]", "not"),
    )


@pytest.mark.parametrize("key", ["readOnly", "writeOnly", "minLength"])
def test_unsupported_schema_ref_siblings_are_explicit(check, key):
    components = {"schemas": {"S": {"type": "string"}}}
    ref = {"$ref": "#/components/schemas/S"}
    old = exchange(False, {"type": "string"})
    allowed = {**ref, "description": "text", "x-label": "label", "examples": ["abc"]}
    check(old, exchange(False, allowed, components), strict=True)
    sibling = {**ref, key: 1 if key == "minLength" else True}
    check(old, exchange(False, sibling, components), error=("new spec", "POST /x", "$ref", key))


def test_reserved_methods_cannot_hide_in_additional_operations(check):
    old = document({"get": OK}, version="3.2.0")
    new = document({"additionalOperations": {"GET": OK}}, version="3.2.0")
    check(old, new, error=("new spec", "/x", "invalid additional operation", "GET"))


def test_new_key_and_remaining_map_are_checked_separately(check):
    old = named_key({"type": "integer"})
    new = named_key({"type": "number"}, {"type": "string"})
    check(
        exchange(True, old),
        exchange(True, new),
        (
            "GET",
            "/x",
            RESPONSE + "/additionalProperties/type",
            "schema.type.widened",
            BREAK,
            "integer",
            "number",
        ),
        (
            "GET",
            "/x",
            RESPONSE + "/properties/n/type",
            "schema.type.changed",
            BREAK,
            "integer",
            "string",
        ),
    )


def test_changed_and_unchanged_stream_slots_can_coexist(check):
    before, after = {"type": "integer"}, {"type": "number"}
    root = "/responses/200/content/application~1json-seq"
    check(
        stream(True, before, whole={"type": "array", "maxItems": 3}),
        stream(True, after, whole={"type": "array", "maxItems": 2}),
        ("GET", "/x", root + "/itemSchema/type", "schema.type.widened", BREAK, "integer", "number"),
        ("GET", "/x", root + "/schema/maxItems", "schema.maxItems.narrowed", PASS, 3, 2),
    )
