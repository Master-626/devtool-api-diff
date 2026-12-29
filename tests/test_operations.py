import pytest

from api_diff import Document, SpecError, compare
from api_diff.report import render_markdown


def spec(item, components=None, version="3.1.0"):
    return Document(
        {"openapi": version, "paths": {"/orders": item}, "components": components or {}}
    )


def parameter(name="q", location="query", required=False, kind="string"):
    return {"in": location, "name": name, "required": required, "schema": {"type": kind}}


def diff(old, new):
    return compare(spec({"get": old}), spec({"get": new}))


def test_method_changes_stop_at_operation_and_ignore_metadata():
    old = spec(
        {
            "get": {"summary": "Before", "operationId": "read"},
            "trace": {"parameters": [parameter()], "responses": {"200": {}}},
            "servers": [],
        }
    )
    new = spec({"get": {"summary": "After"}, "options": {}, "x-note": "ignored"})
    assert [(c.method, c.code, c.severity) for c in compare(old, new)] == [
        ("TRACE", "operation.removed", "breaking"),
        ("OPTIONS", "operation.added", "non_breaking"),
    ]


def test_openapi_32_operations():
    item = {"query": {}, "additionalOperations": {"CUSTOM": {}}}
    changes = compare(spec({}, version="3.2.0"), spec(item, version="3.2.0"))
    assert [c.method for c in changes] == ["CUSTOM", "QUERY"]


def test_override_masks_path_change_for_only_one_method():
    common = {"get": {"parameters": [parameter()]}, "post": {}}
    old = spec({"parameters": [parameter()], **common})
    new = spec({"parameters": [parameter(required=True)], **common})
    (change,) = compare(old, new)
    assert (change.method, change.code, change.severity) == (
        "POST",
        "parameter.required",
        "breaking",
    )
    assert change.location == "/parameters/query/q/required"


def test_header_is_case_insensitive_and_location_is_part_of_identity():
    old = {"parameters": [parameter("Code", "header"), parameter("Code", required=True)]}
    new = {"parameters": [parameter("Code"), parameter("code", "header")]}
    (change,) = diff(old, new)
    assert change.code == "parameter.optional"
    assert change.severity == "non_breaking"
    assert change.location == "/parameters/query/Code/required"


def test_parameter_removal_and_two_kinds_of_addition():
    old = {"parameters": [parameter("q")]}
    new = {"parameters": [parameter("s", "cookie", True), parameter("z")]}
    assert [(c.location, c.code, c.severity) for c in diff(old, new)] == [
        ("/parameters/cookie/s", "parameter.added", "breaking"),
        ("/parameters/query/q", "parameter.removed", "breaking"),
        ("/parameters/query/z", "parameter.added", "non_breaking"),
    ]


def test_referenced_path_parameters_bodies_responses_and_headers_match_inline():
    components = {
        "parameters": {"Q": parameter()},
        "requestBodies": {"Body": {"content": {"application/json": {}}}},
        "headers": {"Page": {"schema": {"type": "integer"}}},
        "responses": {"List": {"headers": {"X-Page": {"$ref": "#/components/headers/Page"}}}},
        "pathItems": {
            "Orders": {
                "get": {
                    "parameters": [{"$ref": "#/components/parameters/Q"}],
                    "requestBody": {"$ref": "#/components/requestBodies/Body"},
                    "responses": {"200": {"$ref": "#/components/responses/List"}},
                }
            }
        },
    }
    referenced = spec({"$ref": "#/components/pathItems/Orders"}, components)
    inline = spec(
        {
            "get": {
                "parameters": [parameter()],
                "requestBody": {"content": {"Application/JSON": {}}},
                "responses": {"200": {"headers": {"x-page": {"schema": {"type": "integer"}}}}},
            }
        }
    )
    assert compare(referenced, inline) == []


@pytest.mark.parametrize(
    "a,b,code,severity",
    [
        (None, False, "request_body.added", "non_breaking"),
        (None, True, "request_body.added", "breaking"),
        (False, None, "request_body.removed", "breaking"),
        (False, True, "request_body.required", "breaking"),
        (True, False, "request_body.optional", "non_breaking"),
    ],
)
def test_body_presence(a, b, code, severity):
    def operation(required):
        if required is None:
            return {}
        return {"requestBody": {"required": required, "content": {"text/plain": {}}}}

    (change,) = diff(operation(a), operation(b))
    assert (change.code, change.severity) == (code, severity)


def test_media_types_and_header_guarantees_on_a_status_range():
    old = {
        "responses": {
            "2XX": {
                "content": {"text/plain": {}, "application/json": {}},
                "headers": {"X-Time": {"required": True}, "X-Next": {}},
            },
            "default": {},
        }
    }
    new = {
        "responses": {
            "2XX": {
                "content": {"text/csv": {}, "application/json": {}},
                "headers": {"x-time": {}, "X-Count": {"required": True}},
            },
            "x-note": {},
        }
    }
    changes = diff(old, new)
    assert [(c.code, c.severity) for c in changes] == [
        ("media_type.removed", "breaking"),
        ("response_header.removed", "breaking"),
        ("response_header.optional", "breaking"),
        ("response.removed", "breaking"),
        ("media_type.added", "non_breaking"),
        ("response_header.added", "non_breaking"),
    ]
    assert changes[0].location == "/responses/2XX/content/text~1plain"


def test_parameter_content_uses_request_rules():
    def encoded(kind):
        return {
            "parameters": [
                {
                    "name": "filter",
                    "in": "query",
                    "content": {"application/json": {"schema": {"type": kind}}},
                }
            ]
        }

    (change,) = diff(encoded("number"), encoded("integer"))
    assert change.severity == "breaking"
    assert change.location == "/parameters/query/filter/content/application~1json/schema/type"


def test_special_characters_are_escaped_in_json_pointer_and_markdown():
    changes = diff({}, {"parameters": [parameter("a/b~c`\n# Heading")]})
    assert changes[0].location == "/parameters/query/a~1b~0c`\n# Heading"
    markdown = render_markdown(changes)
    assert "``parameters › query › a/b~c`\\n# Heading``" in markdown
    assert "\n# Heading" not in markdown


@pytest.mark.parametrize(
    "op,problem",
    [
        ({"parameters": [parameter(), parameter()]}, "duplicate"),
        ({"parameters": [parameter(location="path")]}, "must be required"),
        ({"parameters": [parameter(required="false")]}, "boolean"),
        ({"responses": {"2xx": {}}}, "response status"),
        ({"responses": {"200": {"$ref": "#/components/responses/missing"}}}, "unresolved"),
        ({"requestBody": {"$ref": "other.json#/Body"}}, "local JSON Pointer"),
        ({"requestBody": {"$ref": "#/paths/~1orders/get/requestBody"}}, "cyclic"),
    ],
)
def test_bad_operations_are_diagnostic(op, problem):
    with pytest.raises(SpecError, match=problem):
        spec({"get": op})
