# Round 3 changes

This is a historical record. [Round 4](EXTENSION.md) adds `multipleOf` and positional arrays, including changes to the [strict-mode list](README.md#strict-mode). The original examples still reproduce the round 3 reports.

The starting point was the original implementation and its 85 tests. The second round supplied a review and repair plan. This revision implements R1–R7 and the three follow-ups while retaining the Python 3.10 floor, offline runtime, two severities, report fields, ordering and exit codes. The original [Markdown](examples/report.md) and [JSON](examples/report.json) examples are unchanged.

## What changed the CI verdict?

I ran the four blocker probes against an unchanged copy first and repeated them after the fixes. All four went from exit `0` to `1`. Each now reports exactly one breaking finding. The [CLI regressions](tests/test_contracts.py) write complete JSON files and check direction, exit code, streams, counts and ordered finding details. Keeping request and response probes separate makes either missed finding visible.

| Probe | Original result | Revised result |
| --- | --- | --- |
| R1 · Remove a local DELETE beside a referenced GET | Empty | `operation.removed` on DELETE at the operation root |
| R1 · Add local required query parameter `q` beside a referenced GET | Empty | `parameter.added` on GET at `/parameters/query/q` |
| R2 · Name integer property `n` in a string-map request | Compatible property addition | `schema.type.changed` at `/properties/n/type` within the request schema |
| R2 · Same edit in a response | Compatible property addition | `schema.type.changed` at the same suffix in the response schema |

**R1 · Path Items.** The [loader](api_diff/spec.py) builds a fresh Path Item per route, collecting disjoint fields along the local reference chain. It rejects cycles, unresolved targets, non-object targets and field overlaps. [OpenAPI leaves the overlap case undefined](https://spec.openapis.org/oas/v3.1.1.html#path-item-object). Rejecting it avoids silently choosing one contract. Operation parameters override inherited ones after the merge. A two-route test checks that local siblings stay local.

**R2 · Typed maps.** [JSON Schema's fallback rule](https://json-schema.org/draft/2020-12/json-schema-core#section-10.3.2.3) means the old map already had a contract for `n`. The [comparator](api_diff/schema.py) now uses that value schema as the baseline for a newly named key. The old request `{"n":"7"}` becomes invalid. The new response `{"n":7}` can violate the old reader's expectations. The remaining map still gets a separate comparison. A detailed value finding suppresses the generic addition unless a request also gains a presence requirement. Hidden properties, closed objects and unconstrained maps retain separate handling.

## Other review findings

| Probe repeated on both implementations | Original exit | Revised exit | Revised evidence |
| --- | ---: | ---: | --- |
| R3 · Stream response items change from integer to number | 0 | 1 | One `schema.type.widened` under `itemSchema` |
| R4 · Require a nonempty string in a string-or-integer response | 1 | 0 | One compatible `schema.minLength.narrowed` within `anyOf` |
| R5 · Remove explicit requiredness from a path parameter | 0 | 2 | Candidate, route, parameter index and name on stderr |
| R6 · Raise a request minimum from `1.0` to `1.0000000000000001` | 0 | 1 | One `schema.minimum.narrowed` with exact numeric values |
| R6 · Change `minLength` from `1` to `1.0` in 3.1 | 2 | 0 | Empty report |

- **R3 · Streams.** [Media loading](api_diff/spec.py) and [comparison](api_diff/compare.py) keep two independent schema slots for [3.2 complete and streaming content](https://spec.openapis.org/oas/v3.2.0.html#complete-vs-streaming-content). A missing stream reference fails during loading. Adding or removing an entire media type still gives one finding.
- **R4 · Composition.** A type-only baseline had been reduced to a type set while the candidate retained a branch list. That manufactured a widening to `any`. The [schema comparator](api_diff/schema.py) now makes the reduction decision for the pair and keeps original branches available. In the probe the only lost value is the empty string, which is safe for an old response reader. Reordering follows the candidate index. Complex exclusive branches stay conservative because [exactly one match](https://json-schema.org/draft/2020-12/json-schema-core#section-10.2.1) can change when alternatives overlap.
- **R5 · Input checks.** The loader enforces [parameter representation and explicit path requiredness](https://spec.openapis.org/oas/v3.1.1.html#parameter-object) after reference resolution and ignored-header filtering. The one-media limit applies to parameters. Bodies still support several media types. The loader also checks [3.2 query string parameters](https://spec.openapis.org/oas/v3.2.0.html#parameter-object) and [reserved methods](https://spec.openapis.org/oas/v3.2.0.html#path-item-object).
- **R6 · Precision.** The [loader](api_diff/spec.py) decodes fractional and exponent tokens as finite decimals, preserving integer tokens. The [renderers](api_diff/report.py) share a JSON writer that emits decimals as numbers, including inside nested enums. Equality distinguishes booleans from numbers. The 3.1 and 3.2 count checks use [integer value semantics](https://json-schema.org/draft/2020-12/json-schema-validation#section-6.1.1). For the tightened minimum, `1` is a concrete request value that stops working.
- **R7 · Artifacts.** [Output handling](api_diff/__main__.py) now checks file identity across inputs and outputs, rejects symbolic report links, and stages every file before replacing any destination. The [failure tests](tests/test_cli.py) verify exit `2` for hard-linked outputs, live and dangling symlinks, and injected second-write and second-replacement errors. A write failure preserves both old files. A replacement failure can leave a mixed pair because [each replacement covers one file](https://docs.python.org/3.13/library/os.html#os.replace). Discard all artifacts on exit `2`.

## Follow-ups beyond the seven fixes

1. **Effective response coverage.** [Response matching](api_diff/compare.py) partitions codes by the union of explicit codes, remaining ranges and remaining default coverage. Each side resolves the applicable contract by [exact code, range, then default](https://spec.openapis.org/oas/v3.1.1.html#responses-object). This checks headers and content when overrides appear or disappear. Equivalent overrides are quiet. An explicit number-valued `200` under an integer `2XX` now breaks at `200`. The tool assumes callers tolerate genuinely uncovered additions.
2. **Visible omissions in CI.** [Strict mode](README.md#strict-mode) turns known skipped schema rules into exit `2` on either side. In round 3 the tests used `multipleOf` to demonstrate an assertion skipped by default, rejected with `--strict`, and ignored in unused components. Round 4 uses `not` for this check. The [reference policy](README.md#scope-and-limits) lists all supported sibling annotations and the limitation on adjacent `readOnly` and `writeOnly`.
3. **Shared schemas.** On the same five-node unchanged graph, I counted calls to `_values` for one direction. Total calls fell from 31 to 5 and leaf calls from 16 to 1. This measures repeated work only. The [cache tests](tests/test_schema.py) cover both directions, independent comparisons and a cycle where the second entry point must rediscover a change. Only completed pairs with no findings and no active-cycle shortcut are reusable within the same direction and comparison.

## Reproduce

```sh
python3 -B -m pytest -q
python3 -B -S -m api_diff fixtures/review/baseline.json fixtures/review/candidate.json --strict -f both -o artifacts
```

The second command intentionally exits `1`. Its [example report](examples/review/report.md) contains six breaking findings and one compatible branch edit. Substituting [the invalid candidate](fixtures/review/invalid.json) exercises exit `2`. See [verification results](SUMMARY.md#verification) for the complete fixture matrix.
