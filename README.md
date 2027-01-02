# OpenAPI compatibility check

[![CI](https://github.com/Master-626/devtool-api-diff/actions/workflows/ci.yml/badge.svg)](https://github.com/Master-626/devtool-api-diff/actions/workflows/ci.yml)

Compare two local OpenAPI 3 JSON contracts from the perspective of clients built against the first one. The CLI reports breaking and non-breaking changes in Markdown and JSON. It runs offline with the Python 3.10+ standard library.

## Quick start

Run from the project root. Pass the released contract first and the proposed contract second.

```sh
python3 -m api_diff fixtures/old.json fixtures/compatible.json
python3 -m api_diff fixtures/old.json fixtures/new.json -f json
python3 -m api_diff fixtures/review/baseline.json fixtures/review/candidate.json --strict -f both -o artifacts
python3 -m api_diff fixtures/frames/baseline.json fixtures/frames/candidate.json --strict -f both -o artifacts/frames
```

| Example | Breaking | Non-breaking | Exit | Reports |
| --- | ---: | ---: | ---: | --- |
| Compatible additions | 0 | 4 | 0 | Markdown on stdout |
| Mixed storage changes | 8 | 4 | 1 | [Markdown](examples/report.md) · [JSON](examples/report.json) |
| Path references, typed maps and streams | 6 | 1 | 1 | [Markdown](examples/review/report.md) · [JSON](examples/review/report.json) |
| Numeric steps and positional arrays | 4 | 2 | 1 | [Markdown](examples/frames/report.md) · [JSON](examples/frames/report.json) |

The last three commands intentionally exit `1`. In the storage example an existing client can omit `depth` or pass `1.5`. The candidate requires `depth` and accepts only integers. Each edit gets its own finding.

In the [frame example](EXTENSION.md#read-the-frame-report), an old client can submit `["A", 0.1]`. The candidate requires an integer at index 1. Try [compatible.json](fixtures/frames/compatible.json) or [invalid.json](fixtures/frames/invalid.json) in place of the frame candidate to exercise exits `0` and `2`.

## CLI and CI

```text
python3 -m api_diff OLD NEW [--strict] [-f {markdown,json,both}] [-o OUTPUT]
```

| Option | Behavior |
| --- | --- |
| `-f markdown` or `--format markdown` | Default. Group changes by severity and show the operation and affected field. |
| `-f json` | Write one machine-readable JSON document. |
| `-o FILE` or `--output FILE` | Write a single format to a UTF-8 file. Otherwise use stdout. |
| `-f both -o DIRECTORY` | Create the directory if needed. Write `report.md` and `report.json` from the same ordered list. |
| `--strict` | Reject [known unsupported keywords](#strict-mode) in schemas the loader visits. |
| `-h` or `--help` | Show usage. |

Use the CLI's exit code as the job status. Diagnostics go to stderr.

| Exit | Meaning | CI action |
| --- | --- | --- |
| `0` | No breaking findings under the selected rules | Pass and retain reports if useful. |
| `1` | At least one breaking finding | Fail the compatibility check and retain reports for review. |
| `2` | Usage, input, reference or output error | Fail the job and **discard both reports**, including any from an earlier run. |

A typical CI step after validating and bundling both contracts is

```sh
python3 -m api_diff baseline.json candidate.json --strict --format both --output artifacts
```

Use a separate output directory for each job. The CLI checks existing files for aliases to either input or each other and refuses symbolic links at report filenames, including dangling links. It stages and closes every output in its destination directory before replacing any previous file. A staging failure leaves existing files intact. Each [replacement](https://docs.python.org/3.13/library/os.html#os.replace) affects one file. A failure during the second replacement can leave one fresh report and one stale report.

### JSON contract

`summary` contains integer counts named `breaking`, `non_breaking` and `total`. The `changes` array is sorted by severity, path, method, location and rule code. It is empty for identical contracts. Use `code` and `severity` for automation. One entry in the [mixed report](examples/report.json) is

```json
{
  "severity": "breaking",
  "code": "schema.type.narrowed",
  "method": "GET",
  "path": "/bins/{id}",
  "location": "/parameters/query/depth/schema/type",
  "message": "Schema type narrowed",
  "before": "number",
  "after": "integer"
}
```

`location` describes the effective contract within the operation. An empty location denotes the operation itself. Names use [JSON Pointer escaping](https://www.rfc-editor.org/rfc/rfc6901#section-3), so `application/json` appears as `application~1json`. Parameters use location and name in place of array indexes. References, inherited fields and status overrides appear at their use sites. These locations may differ from pointers into the original file.

`before` and `after` hold normalized values where applicable and otherwise use `null`. Numeric bounds include `value` and `exclusive`. Steps retain the supplied `multipleOf` values. Array lengths use the effective maximum, including a cap implied by `false`. JSON decimals and exponents are read with [Decimal](https://docs.python.org/3.13/library/json.html#json.load) and reported as JSON numbers. Use a decimal-aware reader such as `json.loads(text, parse_float=Decimal)` when exact comparisons matter downstream.

## Compatibility policy

Every old request should still be acceptable. Every new response should stay within the values old clients can read. Reversing the files changes the compatibility question. The table gives the project's default verdicts for individual edits.

| Edit | Request | Response |
| --- | --- | --- |
| Narrow a type, shrink an enum or tighten a bound | Breaking | Non-breaking |
| Widen a type, expand an enum or relax a bound | Non-breaking | Breaking |
| Replace a type or enum with an incompatible set | Breaking | Breaking |
| Make an existing field required | Breaking | Non-breaking |
| Make an existing field optional | Non-breaking | Breaking |
| Add an optional field to an unrestricted object | Non-breaking | Non-breaking |
| Add a required field to an unrestricted object | Breaking | Non-breaking |
| Remove a documented field, even an optional one | Breaking | Breaking |

### Operations and parameters

- Match a literal path and HTTP method. Removing an operation breaks clients. Adding one is compatible. A template rename appears as a removal and an addition. Whole-operation changes suppress child findings.
- Combine disjoint fields from each local [Path Item](https://spec.openapis.org/oas/v3.1.1.html#path-item-object) reference. A field repeated across layers has undefined behavior in the specification, so this CLI rejects the overlap. Operations override inherited parameters by `in` and `name`. Header names ignore case.
- A [parameter](https://spec.openapis.org/oas/v3.1.1.html#parameter-object) needs exactly one of `schema` or single-entry `content`. Path parameters require explicit `required: true`. The loader ignores `Accept`, `Content-Type` and `Authorization` header parameters. Adding a required parameter or request body breaks clients. Removing a parameter or body also breaks clients.
- OpenAPI 3.2 supports [QUERY and additional methods](https://spec.openapis.org/oas/v3.2.0.html#path-item-object) and a single [querystring parameter](https://spec.openapis.org/oas/v3.2.0.html#parameter-object) using `content` in an operation with no individual query parameters.

### Responses and media types

- Compare an exact status first, then its range, then `default` on **both** sides, following [response precedence](https://spec.openapis.org/oas/v3.1.1.html#responses-object). An override equivalent to its fallback is quiet. Adding `200` returning numbers under an integer `2XX` is breaking because `1.5` becomes possible. Removing an override can also expose a different contract. Ranges and defaults represent the remaining codes.
- Losing status coverage, removing a response header or dropping a supported media type is breaking. Adding previously uncovered statuses, headers or media types is compatible by policy. Switching a parameter or header between `schema` and `content` is breaking.
- The media type and subtype are case-insensitive. Media parameters are compared literally. For OpenAPI 3.2 the complete payload's `schema` and each [stream item's `itemSchema`](https://spec.openapis.org/oas/v3.2.0.html#complete-vs-streaming-content) are compared independently. A missing slot is unrestricted.

### Schemas

- Compare nested properties, array items, map values, type sets, 3.0 `nullable`, `enum`, `const`, numeric bounds, length and size limits, `uniqueItems`, `pattern` and `format`. Treat `int32` as narrower than `int64` and `float` as narrower than `double`. Other format replacements and pattern replacements are breaking by policy.
- A new named key can replace an existing [map value constraint](https://json-schema.org/draft/2020-12/json-schema-core#section-10.3.2.3). Changing `n` from a string-map entry to an integer property breaks both directions. Old requests could send `{"n":"7"}` and new responses could contain `{"n":7}`. The detector compares the key and the remaining map separately. A newly required request key also gets a presence finding. A new response property in a previously closed object (`additionalProperties: false`) is breaking.
- Read-only properties are excluded from requests and write-only properties from responses. This policy uses the annotations on the property schema after reference resolution.
- Simplify type-only unions, intersections and disjoint exclusive alternatives when the two forms allow it. Otherwise match unchanged branches across reorderings. Compare one changed `anyOf` or `allOf` branch in detail using the candidate's zero-based index. Ambiguous pairings and changes to complex multi-branch `oneOf` alternatives are conservatively breaking.

### Numeric steps

All supported OpenAPI versions compare [`multipleOf`](https://json-schema.org/draft/2020-12/json-schema-validation#section-6.2.1) in default and strict mode. A step must be a positive number. The detector tests exact divisibility in both directions. For a field that accepts integers only, a step of `1.5` accepts the same integers as `3`, and `0.5` admits every integer. On a `number` field, `multipleOf: 1` already excludes fractions.

| Edit on a `number` field | Finding | Request | Response |
| --- | --- | --- | --- |
| `0.1` to `0.3` | `schema.multipleOf.narrowed` | Breaking | Non-breaking |
| `0.3` to `0.1` | `schema.multipleOf.widened` | Non-breaking | Breaking |
| `0.2` to `0.3` | `schema.multipleOf.changed` | Breaking | Breaking |
| `0.30` to `3e-1` | None | Equivalent | Equivalent |

### Positional arrays

In OpenAPI 3.1 and 3.2, [`prefixItems` and `items`](https://json-schema.org/draft/2020-12/json-schema-core#section-10.3.1) describe a sequence of positions and the remaining elements. Each prefix must be a nonempty list of schemas. Compare the old and new rules at each index. When one prefix is shorter, use that side's `items` or accept any value if absent. Compare the remaining elements once under `/items`. Equivalent declarations stay quiet.

- A prefix entry alone does not require the position to be present. Use `minItems` for that.
- The first `false` entry caps the array at its zero-based index. With `items: false`, the maximum is the prefix length. The smaller of this cap and an explicit `maxItems` wins. Changes in possible lengths appear under `/maxItems`.
- Compare element schemas only where both arrays can reach that position. Check `uniqueItems` only when both allow a length of at least two under these caps. A removed position-specific rule can still produce a finding at `/prefixItems/1/type` if the fallback changes what the second element may contain.

## Scope and limits

Supply UTF-8 JSON with an `openapi` version of `3.0.x`, `3.1.x` or `3.2.x` and a `paths` object. Run a separate OpenAPI validator for full conformance. The CLI checks the structures it uses, including duplicate JSON keys, parameter identities, types and numeric constraints.

- Bundle external references first. The loader supports local JSON Pointers, chains and recursive models. Encountered external pointers, unresolved targets and reference-only cycles produce exit `2`. Resolution assumes a single document root. Custom schema dialects, resource scopes and anchors are outside the comparison.
- In 3.1 and 3.2, the only allowed siblings of a **schema** `$ref` here are `title`, `description`, `example`, `examples`, `default`, `deprecated` and `x-*`. Other adjacent keys, including `readOnly` and `writeOnly`, produce exit `2` even where the [specification](https://spec.openapis.org/oas/v3.1.1.html#schema-object) allows them. In 3.0 the loader ignores schema reference siblings.
- The rules compare individual constraints. They cannot prove equivalence across arbitrary regular expressions or composition rewrites. For example, a step change can be reported even when an unchanged enum leaves only `0` possible. The array checks recognize literal and referenced `false` as caps and do not infer every impossible combination of constraints. The tool assumes clients can ignore extra open-object fields and handle new statuses. Review those assumptions for strict decoders.
- Documentation, examples, unused components, operation IDs, security requirements, servers, callbacks, webhooks, media negotiation and parameter serialization settings are outside the comparison.

### Strict mode

By default unsupported assertions may be skipped. For example, adding `"not": {"const": 0}` to an integer request can exclude `0` without a default finding. With `--strict`, either input containing a listed keyword in a visited schema produces exit `2`, even if the keyword is unchanged.

| Group | Rejected keywords |
| --- | --- |
| Negation and conditionals | `not`, `if`, `then`, `else` |
| Object rules | `dependentRequired`, `dependentSchemas`, `dependencies`, `patternProperties`, `propertyNames`, `unevaluatedProperties` |
| Array rules | `contains`, `minContains`, `maxContains`, `additionalItems`, `unevaluatedItems` |
| OpenAPI 3.0 only | `prefixItems` |
| Other reference forms | `$dynamicRef`, `$recursiveRef` |

This is a finite list. Unknown extensions and unvisited components may still go unchecked. A clean result applies only to the rules above.

## Verification

With pytest installed, run `python3 -B -m pytest -q`. The suite exercises JSON loading, directionality, references, status fallbacks, numeric steps, positional arrays, CLI errors, output collisions, staged-write failures and all three sets of example reports. See [round 4 changes](EXTENSION.md), [earlier fixes](CHANGES.md) and [GitHub research and standards](REFERENCES.md).
