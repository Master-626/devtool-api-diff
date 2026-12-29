"""Directional comparison of request and response schemas."""

from dataclasses import replace

from .changes import Scope
from .multiples import Step
from .spec import ANNOTATIONS, ANY, LENGTHS, NEVER, TYPES, Schema, is_number


def _constraint(scope: Scope, key: str, old, new, narrower: bool | None):
    # Older requests must still be accepted. New responses must still be readable.
    # Neither set includes the other for a replacement (e.g. string -> integer).
    if narrower is None:
        effect, breaking = "changed", True
    else:
        effect = "narrowed" if narrower else "widened"
        breaking = narrower != scope.response
    scope.at(key).emit(f"schema.{key}.{effect}", breaking, f"Schema {key} {effect}", old, new)


def _subset(old, new) -> bool | None:
    if old is None or (new is not None and new < old):
        return True
    if new is None or old < new:
        return False
    return None


def _types(values: frozenset[str]):
    if values == TYPES:
        return "any"
    if not values:
        return "never"
    if "number" in values:
        values = values - {"integer"}
    return sorted(values) if len(values) > 1 else next(iter(values))


def _value_key(value):
    """JSON equality distinguishes true from 1, but 1 and 1.0 are equal."""
    if isinstance(value, dict):
        return "object", tuple((k, _value_key(v)) for k, v in sorted(value.items()))
    if isinstance(value, list):
        return "array", tuple(map(_value_key, value))
    if is_number(value):
        return "number", value
    return type(value).__name__, value


def _enum(raw: dict):
    if "const" in raw:
        return [raw["const"]]
    if "enum" in raw:
        return sorted(raw["enum"], key=_value_key)
    return None


def _values(scope: Scope, a: dict, b: dict, types: frozenset[str]):
    old, new = _enum(a), _enum(b)
    left = None if old is None else set(map(_value_key, old))
    right = None if new is None else set(map(_value_key, new))
    if left != right:
        _constraint(scope, "enum", old, new, _subset(left, right))

    for key in ("format", "pattern"):
        if key == "pattern" and "string" not in types:
            continue
        before, after = a.get(key), b.get(key)
        if before == after:
            continue
        narrower = None
        if before is None or after is None:
            narrower = before is None
        elif key == "format" and {before, after} in ({"int32", "int64"}, {"float", "double"}):
            narrower = after in ("int32", "float")
        _constraint(scope, key, before, after, narrower)


def _bound(raw: dict, key: str):
    """Return the tighter bound, normalizing 3.0 flags and 3.1 numeric bounds."""
    inclusive = raw.get(key)
    exclusive = raw.get("exclusive" + key.title())
    if isinstance(exclusive, bool):
        return None if inclusive is None else (inclusive, exclusive)
    if exclusive is not None and (
        inclusive is None
        or (exclusive >= inclusive if key == "minimum" else exclusive <= inclusive)
    ):
        return exclusive, True
    return None if inclusive is None else (inclusive, False)


def _multiple_of(scope: Scope, old: Schema, new: Schema, types: frozenset[str]):
    left, right = old.step, new.step
    if left == right:
        return
    if "number" not in types:
        # An unconstrained integer is already a multiple of 1.
        left = left.on_integers() if left else Step(1, 0)
        right = right.on_integers() if right else Step(1, 0)
        if left == right:
            return

    if left is None or (right is not None and left.divides(right)):
        narrower = True
    elif right is None or right.divides(left):
        narrower = False
    else:
        narrower = None
    _constraint(scope, "multipleOf", old.raw.get("multipleOf"), new.raw.get("multipleOf"), narrower)


def _size(scope: Scope, key: str, before, after):
    if before == after:
        return
    if key.startswith("min"):
        narrower = after > before
    else:
        narrower = before is None or (after is not None and after < before)
    _constraint(scope, key, before, after, narrower)


def _limits(scope: Scope, old: Schema, new: Schema, types: frozenset[str]):
    a, b = old.raw, new.raw
    if "integer" in types:
        _multiple_of(scope, old, new, types)
        for key in ("minimum", "maximum"):
            before, after = _bound(a, key), _bound(b, key)
            if before == after:
                continue
            if before is None or after is None:
                narrower = before is None
            elif before[0] == after[0]:
                narrower = after[1]
            else:
                narrower = after[0] > before[0] if key == "minimum" else after[0] < before[0]
            _constraint(scope, key, _display_bound(before), _display_bound(after), narrower)

    for key, kind in LENGTHS.items():
        if kind not in types or key == "maxItems":
            continue
        default = 0 if key.startswith("min") else None
        _size(scope, key, a.get(key, default), b.get(key, default))


def _display_bound(bound):
    if bound is None:
        return None
    return {"value": bound[0], "exclusive": bound[1]}


def _array_maximum(schema: Schema):
    """A false schema at index i prevents the array from exceeding length i."""
    maximum = schema.raw.get("maxItems")
    for index, entry in enumerate(schema.prefix):
        if entry is NEVER:
            return index if maximum is None else min(maximum, index)
    if schema.items is NEVER:
        length = len(schema.prefix)
        return length if maximum is None else min(maximum, length)
    return maximum


def _array(scope: Scope, old: Schema, new: Schema):
    before, after = _array_maximum(old), _array_maximum(new)
    _size(scope, "maxItems", before, after)
    # Length changes already account for positions only one side can reach.
    limit = min((n for n in (before, after) if n is not None), default=None)
    if limit is None or limit >= 2:
        unique = new.raw.get("uniqueItems", False)
        if old.raw.get("uniqueItems", False) != unique:
            _constraint(scope, "uniqueItems", not unique, unique, unique)

    left, right = old.items or ANY, new.items or ANY
    length = max(len(old.prefix), len(new.prefix))
    for i in range(length):
        if limit is not None and i >= limit:
            return
        a = old.prefix[i] if i < len(old.prefix) else left
        b = new.prefix[i] if i < len(new.prefix) else right
        compare_schema(scope.at("prefixItems", str(i)), a, b)
    if left is not right and (limit is None or length < limit):
        compare_schema(scope.at("items"), left, right)


def _visible(schema: Schema, response: bool):
    excluded = "writeOnly" if response else "readOnly"
    hidden = {key for key, value in schema.properties.items() if value.raw.get(excluded)}
    return schema.properties.keys() - hidden, schema.required - hidden


def _added_property(scope: Scope, old: Schema, name: str, value: Schema, required: bool):
    # Only a previously unnamed key was governed by the map's value schema.
    fallback = old.additional or ANY
    previous = len(scope.changes)
    if name not in old.properties and fallback is not NEVER:
        rules = fallback.raw.keys() - ANNOTATIONS - {"readOnly", "writeOnly"}
        if any(not key.startswith("x-") for key in rules):
            compare_schema(scope, fallback, value)

    # A value change explains the addition unless presence also breaks a request.
    if len(scope.changes) == previous or (required and not scope.response):
        state = "Required" if required else "Optional"
        breaking = fallback is NEVER if scope.response else required
        scope.emit("property.added", breaking, f"{state} property added")


def _object(scope: Scope, old: Schema, new: Schema):
    left, was_required = _visible(old, scope.response)
    right, now_required = _visible(new, scope.response)
    for name in left | right | was_required | now_required:
        prop = scope.at("properties", name)
        before, after = name in was_required, name in now_required
        if name in left and name not in right and not after:
            prop.emit("property.removed", True, "Property removed")
        elif name in right and name not in left and not before:
            _added_property(prop, old, name, new.properties[name], after)
        else:
            prop.at("required").requirement("property", "Property", before, after)
            if name in left or name in right:
                # A required name may rely on additionalProperties for its schema.
                a = old.properties.get(name, old.additional or ANY)
                b = new.properties.get(name, new.additional or ANY)
                compare_schema(prop, a, b)

    a, b = old.additional or ANY, new.additional or ANY
    if (a is NEVER) != (b is NEVER):
        _constraint(scope, "additionalProperties", a is not NEVER, b is not NEVER, b is NEVER)
    elif a is not b:
        compare_schema(scope.at("additionalProperties"), a, b)


def _branches(scope: Scope, key: str, old: list[Schema], new: list[Schema]):
    """Match unchanged branches even when reordered or expressed via different refs."""
    remaining = dict(enumerate(new))
    unmatched = []
    details = {}
    for i, before in enumerate(old):
        for j, after in remaining.items():
            probe = replace(scope.at(key, str(j)), changes=[])
            compare_schema(probe, before, after)
            if not probe.changes:
                break
            # We only need details if there is a single unmatched pair.
            if not unmatched:
                details[j] = probe.changes
        else:
            unmatched.append(i)
            continue
        del remaining[j]

    if not unmatched and not remaining:
        return
    if len(old) == len(new) == 1 or (key != "oneOf" and len(unmatched) == len(remaining) == 1):
        # One branch changed in place. Reuse its detailed, directional findings.
        scope.changes.extend(details[next(iter(remaining))])
        return
    if not old or not new:
        # The whole keyword is a constraint on the enclosing schema.
        narrower = not old
    elif key == "oneOf" or (unmatched and remaining):
        # Overlap can change which inputs match exactly one branch. Avoid guessing
        # at pairings if several branches changed at once.
        scope.at(key).emit(
            f"schema.{key}.changed",
            True,
            f"Changed {key} branches require review",
            {"unmatched": unmatched},
            {"unmatched": list(remaining)},
        )
        return
    else:
        narrower = bool(remaining) if key == "allOf" else bool(unmatched)
    _constraint(
        scope,
        key,
        {"branches": len(old)} if old else None,
        {"branches": len(new)} if new else None,
        narrower,
    )


def _type_views(old: Schema, new: Schema):
    """Use type reductions only when neither side needs branch-level matching."""
    left, right = old.types, new.types
    detailed = []
    for key in old.branches.keys() | new.branches.keys():
        if (key in old.branches and key not in old.reductions) or (
            key in new.branches and key not in new.reductions
        ):
            detailed.append(key)
        else:
            left &= old.reductions.get(key, TYPES)
            right &= new.reductions.get(key, TYPES)
    # In a number/integer comparison an integral step already excludes fractions.
    # If both declare number, the step comparison alone explains the difference.
    if "integer" in left & right and ("number" in left) != ("number" in right):
        if old.step and old.step.exponent >= 0:
            left = left - {"number"}
        if new.step and new.step.exponent >= 0:
            right = right - {"number"}
    return left, right, detailed


def compare_schema(scope: Scope, old: Schema, new: Schema):
    pairs = scope.pairs
    pair = (old, new, scope.response)
    if old is new or pair in pairs.equal:
        return
    if pair in pairs.active:
        pairs.cycle_hits += 1
        return
    start, cycles = len(scope.changes), pairs.cycle_hits
    pairs.active.add(pair)
    try:
        _compare_pair(scope, old, new)
    finally:
        pairs.active.remove(pair)
    # A back edge makes equality dependent on the current ancestors. A changed
    # pair must be visited again to emit findings at each independent location.
    if len(scope.changes) == start and pairs.cycle_hits == cycles:
        pairs.equal.add(pair)


def _compare_pair(scope: Scope, old: Schema, new: Schema):
    left, right, detailed = _type_views(old, new)
    if left != right:
        _constraint(scope, "type", _types(left), _types(right), _subset(left, right))
    common = left & right
    if not common:
        return
    _values(scope, old.raw, new.raw, common)
    _limits(scope, old, new, common)
    if "object" in common:
        _object(scope, old, new)
    if "array" in common:
        _array(scope, old, new)
    for key in detailed:
        _branches(scope, key, old.branches.get(key, []), new.branches.get(key, []))
