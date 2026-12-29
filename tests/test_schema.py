import pytest

from api_diff import Document, SpecError, compare


def contract(schema, *, version="3.1.0", components=None):
    """Reuse one model in both directions to catch asymmetric regressions."""
    content = {"application/json": {"schema": schema}}
    operation = {
        "requestBody": {"content": content},
        "responses": {"200": {"description": "Success", "content": content}},
    }
    return Document(
        {
            "openapi": version,
            "paths": {"/inventory": {"post": operation}},
            "components": {"schemas": components or {}},
        }
    )


def signatures(changes):
    return [
        ("response" if c.location.startswith("/responses/") else "request", c.code, c.severity)
        for c in changes
    ]


@pytest.mark.parametrize(
    "broad,narrow,key",
    [
        ({"type": "number"}, {"type": "integer"}, "type"),
        ({"type": ["null", "string"]}, {"type": "string"}, "type"),
        ({"type": ["number", "string"]}, {"type": ["integer", "string"]}, "type"),
        ({}, {"type": "boolean"}, "type"),
        (True, False, "type"),
        ({}, {"enum": ["a", "b"]}, "enum"),
        ({"enum": [1, 2, 3]}, {"enum": [3, 1]}, "enum"),
        ({"enum": [1, 2]}, {"const": 1}, "enum"),
        ({"format": "int64"}, {"format": "int32"}, "format"),
        ({}, {"format": "date-time"}, "format"),
        ({}, {"pattern": "^[a-z]+$"}, "pattern"),
        ({"minimum": 5}, {"exclusiveMinimum": 5}, "minimum"),
        ({"maximum": 6}, {"maximum": 5}, "maximum"),
        ({}, {"minLength": 1}, "minLength"),
        ({"maxLength": 8}, {"maxLength": 5}, "maxLength"),
        ({}, {"maxItems": 0}, "maxItems"),
        ({"minItems": 1}, {"minItems": 2}, "minItems"),
        ({}, {"uniqueItems": True}, "uniqueItems"),
        ({"maxProperties": 2}, {"maxProperties": 1}, "maxProperties"),
        ({}, {"additionalProperties": False}, "additionalProperties"),
    ],
)
def test_narrowing_and_widening_in_both_directions(broad, narrow, key):
    larger, smaller = contract(broad), contract(narrow)
    assert signatures(compare(larger, smaller)) == [
        ("request", f"schema.{key}.narrowed", "breaking"),
        ("response", f"schema.{key}.narrowed", "non_breaking"),
    ]
    assert signatures(compare(smaller, larger)) == [
        ("response", f"schema.{key}.widened", "breaking"),
        ("request", f"schema.{key}.widened", "non_breaking"),
    ]


@pytest.mark.parametrize(
    "old,new,key",
    [
        ({"type": "string"}, {"type": "integer"}, "type"),
        ({"type": ["string", "null"]}, {"type": ["number", "null"]}, "type"),
        ({"enum": ["old", "shared"]}, {"enum": ["new", "shared"]}, "enum"),
        ({"enum": [True]}, {"enum": [1]}, "enum"),
        ({"pattern": "a"}, {"pattern": "b"}, "pattern"),
        ({"format": "date"}, {"format": "uuid"}, "format"),
    ],
)
def test_incompatible_replacements_break_both_ways(old, new, key):
    assert signatures(compare(contract(old), contract(new))) == [
        ("request", f"schema.{key}.changed", "breaking"),
        ("response", f"schema.{key}.changed", "breaking"),
    ]


def test_converting_30_to_equivalent_31_types_and_bounds_is_quiet():
    old = contract(
        {
            "type": "number",
            "nullable": True,
            "minimum": 0,
            "exclusiveMinimum": True,
        },
        version="3.0.3",
    )
    new = contract({"type": ["null", "number"], "exclusiveMinimum": 0})
    assert compare(old, new) == []


def test_30_nullable_removed():
    old = contract({"type": "string", "nullable": True}, version="3.0.3")
    new = contract({"type": "string"}, version="3.0.3")
    request, response = compare(old, new)
    assert request.before == ["null", "string"]
    assert request.after == "string"
    assert (request.severity, response.severity) == ("breaking", "non_breaking")


def test_order_defaults_and_annotations_do_not_change_the_contract():
    old = {
        "title": "Inventory",
        "required": ["x", "y"],
        "properties": {"x": {"enum": [1, False, {"a": 1, "b": 2}]}, "y": {"type": "number"}},
    }
    new = {
        "description": "Updated",
        "required": ["y", "x"],
        "additionalProperties": True,
        "properties": {
            "y": {"type": ["number", "integer"]},
            "x": {"enum": [{"b": 2, "a": 1}, False, 1.0]},
        },
    }
    assert compare(contract(old), contract(new)) == []


def test_recursive_references_are_checked_at_each_independent_use_site():
    node = {"$ref": "#/components/schemas/A~1B~0C%20D"}

    def graph(kind):
        tree = {
            "properties": {
                "left": node,
                "right": node,
                "weight": {"type": kind},
            }
        }
        return contract(
            {"properties": {"first": node, "second": node}}, components={"A/B~C D": tree}
        )

    changes = compare(graph("number"), graph("integer"))
    assert [c.severity for c in changes] == ["breaking"] * 2 + ["non_breaking"] * 2
    assert [c.location.split("/schema/")[1] for c in changes] == [
        "properties/first/properties/weight/type",
        "properties/second/properties/weight/type",
    ] * 2


def test_required_names_apply_even_without_a_property_schema():
    old = contract({"type": "object"})
    new = contract({"type": "object", "required": ["token"]})
    assert signatures(compare(old, new)) == [
        ("request", "property.required", "breaking"),
        ("response", "property.required", "non_breaking"),
    ]
    assert signatures(compare(new, old)) == [
        ("response", "property.optional", "breaking"),
        ("request", "property.optional", "non_breaking"),
    ]


def test_new_declaration_does_not_mask_a_lost_response_guarantee():
    old = contract({"required": ["code"]})
    new = contract({"properties": {"code": {"type": "integer"}}})
    assert signatures(compare(old, new)) == [
        ("request", "schema.type.narrowed", "breaking"),
        ("response", "property.optional", "breaking"),
        ("request", "property.optional", "non_breaking"),
        ("response", "schema.type.narrowed", "non_breaking"),
    ]


def test_constraints_for_unrelated_types_do_not_produce_changes():
    old = contract({"type": "integer"})
    new = contract({"type": "integer", "minItems": 2, "pattern": "x"})
    assert compare(old, new) == []


def test_added_properties_and_directional_visibility():
    old = contract({"type": "object"})
    new = contract(
        {
            "type": "object",
            "properties": {
                "id": {"readOnly": True},
                "input": {"writeOnly": True},
                "hint": {"type": "string"},
            },
            "required": ["id", "input"],
        }
    )
    changes = compare(old, new)
    assert [(c.location.split("/")[-1], c.severity) for c in changes] == [
        ("input", "breaking"),
        ("hint", "non_breaking"),
        ("hint", "non_breaking"),
        ("id", "non_breaking"),
    ]
    assert all(c.code == "property.added" for c in changes)
    removed = compare(new, old)
    assert len(removed) == 4
    assert all(c.code == "property.removed" and c.severity == "breaking" for c in removed)


def test_closed_response_rejects_a_new_property():
    old = {"additionalProperties": False}
    new = {**old, "properties": {"count": {"type": "integer"}}}
    assert signatures(compare(contract(old), contract(new))) == [
        ("response", "property.added", "breaking"),
        ("request", "property.added", "non_breaking"),
    ]


def test_array_and_map_values_have_nested_locations():
    def mapping(kind):
        return contract({"additionalProperties": {"type": "array", "items": {"type": kind}}})

    changes = compare(mapping("integer"), mapping("number"))
    assert len(changes) == 2
    assert all(c.location.endswith("/additionalProperties/items/type") for c in changes)
    assert changes[0].location.startswith("/responses/200/")


@pytest.mark.parametrize("keyword", ["oneOf", "anyOf"])
def test_type_only_alternatives_compare_to_explicit_unions(keyword):
    choices = contract({keyword: [{"type": "string"}, {"type": "null"}]})
    assert compare(choices, contract({"type": ["null", "string"]})) == []
    assert signatures(compare(choices, contract({"type": "string"}))) == [
        ("request", "schema.type.narrowed", "breaking"),
        ("response", "schema.type.narrowed", "non_breaking"),
    ]


def test_reordered_allof_still_finds_changes_in_a_reference():
    fixed = {"properties": {"tag": {"type": "string"}}}
    ref = {"$ref": "#/components/schemas/Base"}
    base = {"properties": {"weight": {"type": "number"}}}
    old = contract({"allOf": [fixed, ref]}, components={"Base": base})
    assert compare(old, contract({"allOf": [base, fixed]})) == []
    new = contract({"allOf": [ref, fixed]}, components={"Base": {**base, "required": ["weight"]}})
    changes = compare(old, new)
    assert signatures(changes) == [
        ("request", "property.required", "breaking"),
        ("response", "property.required", "non_breaking"),
    ]
    assert all(c.location.endswith("/allOf/0/properties/weight/required") for c in changes)


@pytest.mark.parametrize(
    "keyword,breaking_direction,change",
    [("anyOf", "response", "widened"), ("allOf", "request", "narrowed")],
)
def test_adding_a_composite_branch(keyword, breaking_direction, change):
    first = {"enum": ["a", "b"]}
    second = {"pattern": "z"}
    changes = compare(contract({keyword: [first]}), contract({keyword: [second, first]}))
    assert len(changes) == 2
    assert signatures(changes)[0] == (breaking_direction, f"schema.{keyword}.{change}", "breaking")


def test_complex_exclusive_alternatives_are_flagged_for_review():
    old = contract({"oneOf": [{"enum": ["x"]}, {"enum": ["y"]}]})
    new = contract({"oneOf": [{"enum": ["x"]}, {"enum": ["x", "y"]}]})
    changes = compare(old, new)
    assert signatures(changes) == [
        ("request", "schema.oneOf.changed", "breaking"),
        ("response", "schema.oneOf.changed", "breaking"),
    ]
    assert all(c.location.endswith("/oneOf") for c in changes)


@pytest.mark.parametrize(
    "bad",
    [
        {"type": []},
        {"type": "int"},
        {"enum": "a"},
        {"required": True},
        {"properties": []},
        {"items": []},
        {"maxItems": -1},
        {"minimum": False},
        {"$ref": "#/components/schemas/x", "minLength": 1},
    ],
)
def test_unusable_schema_has_a_use_site(bad):
    with pytest.raises(SpecError, match="POST /inventory"):
        contract(bad)


def test_equal_acyclic_references_are_checked_once_per_direction(monkeypatch):
    from api_diff import schema

    def ref(index):
        return {"$ref": f"#/components/schemas/Level{index}"}

    models = {
        f"Level{i}": {"properties": {"left": ref(i + 1), "right": ref(i + 1)}} for i in range(4)
    }
    models["Level4"] = {"type": "integer"}
    old, new = contract(ref(0), components=models), contract(ref(0), components=models)
    calls = []
    original = schema._values

    def count(scope, a, b, types):
        calls.append((scope.response, a.get("type")))
        original(scope, a, b, types)

    monkeypatch.setattr(schema, "_values", count)
    for _ in range(2):
        calls.clear()
        assert compare(old, new) == []
        assert len(calls) == 10
        assert calls.count((False, "integer")) == calls.count((True, "integer")) == 1


def test_equal_request_does_not_mask_a_changed_read_only_response():
    def model(kind):
        return contract({"properties": {"id": {"readOnly": True, "type": kind}}})

    assert signatures(compare(model("integer"), model("number"))) == [
        ("response", "schema.type.widened", "breaking")
    ]


def test_cycle_shortcut_is_not_reused_outside_its_ancestors():
    a = {"$ref": "#/components/schemas/A"}
    b = {"$ref": "#/components/schemas/B"}

    def spec(kind):
        # The parameter visits A -> B -> A. B has no local change on that path,
        # but the body starting at B must still compare the field in A.
        schemas = {
            "A": {"properties": {"b": b, "value": {"type": kind}}},
            "B": {"properties": {"a": a}},
        }
        op = {
            "parameters": [{"in": "query", "name": "q", "schema": a}],
            "requestBody": {"content": {"application/json": {"schema": b}}},
            "responses": {"200": {"description": "OK"}},
        }
        return Document(
            {"openapi": "3.1.1", "paths": {"/x": {"post": op}}, "components": {"schemas": schemas}}
        )

    changes = compare(spec("number"), spec("integer"))
    assert [c.location for c in changes] == [
        "/parameters/query/q/schema/properties/value/type",
        "/requestBody/content/application~1json/schema/properties/a/properties/value/type",
    ]
    assert all(c.code == "schema.type.narrowed" and c.severity == "breaking" for c in changes)


def test_pair_views_do_not_mutate_a_shared_union():
    union = {"anyOf": [{"type": "integer"}, {"type": "string"}]}
    ref = {"$ref": "#/components/schemas/Value"}
    old = contract({"properties": {"a": ref, "b": ref}}, components={"Value": union})
    new = contract(
        {
            "properties": {
                "a": {"type": ["integer", "string"]},
                "b": {"anyOf": [{"type": "integer"}, {"type": "string", "minLength": 1}]},
            }
        }
    )
    changes = compare(old, new)
    assert signatures(changes) == [
        ("request", "schema.minLength.narrowed", "breaking"),
        ("response", "schema.minLength.narrowed", "non_breaking"),
    ]
    assert all(c.location.endswith("/properties/b/anyOf/1/minLength") for c in changes)
