# Research notes

## Round 4 · Exact steps and positional arrays

Before editing the code, I searched [GitHub repositories for `openapi diff breaking changes`](https://github.com/search?q=openapi+diff+breaking+changes&type=repositories), then searched source files for [`multipleOf`](https://github.com/search?q=repo%3Aoasdiff%2Foasdiff+multipleOf&type=code) and [`prefixItems`](https://github.com/search?q=repo%3Aoasdiff%2Foasdiff+prefixItems&type=code). The findings below refer to the linked revisions. I read the rules without running the projects.

| Source | Observation | Decision for this CLI |
| --- | --- | --- |
| OpenAPI Diff · [ChangedMultipleOf](https://github.com/OpenAPITools/openapi-diff/blob/3111b297b8a64b16112c1d3c9e027f4e6a0e9103/core/src/main/java/org/openapitools/openapidiff/core/model/schema/ChangedMultipleOf.java) | This individual method treats removal as compatible and a different non-null candidate as incompatible. | Distinguish request and response. Removing a step can introduce unreadable responses. A request going from multiples of 6 to multiples of 3 still accepts 6. |
| oasdiff · [request checks](https://github.com/oasdiff/oasdiff/blob/b5074e7c2022a8d5c00060393b69ac9c0a5081c1/checker/check_request_property_multiple_of_updated.go) and [response checks](https://github.com/oasdiff/oasdiff/blob/b5074e7c2022a8d5c00060393b69ac9c0a5081c1/checker/check_response_property_multiple_of_updated.go) | The checks reverse the arguments of the integer-multiple test between input and output. | Test divisibility both ways using exact decimal input. Distinguish widening, narrowing and steps that each exclude some of the other's values. |
| oasdiff · [positional array check](https://github.com/oasdiff/oasdiff/blob/b5074e7c2022a8d5c00060393b69ac9c0a5081c1/checker/internal/values/prefix_items.go) | The check filters out edits that preserve validation when an entry and its fallback are equivalent. | Match the effective schemas by index. Compare the remaining `items` once and account for length limits. |

- [OpenAPI 3.0.4 Schema Object](https://spec.openapis.org/oas/v3.0.4.html#schema-object) lists `multipleOf` and uses one schema for `items`. [OpenAPI 3.1.1](https://spec.openapis.org/oas/v3.1.1.html#schema-object) and [3.2.0](https://spec.openapis.org/oas/v3.2.0.html#schema-object) build on JSON Schema Draft 2020-12, which defines `prefixItems`.
- [JSON Schema Validation §6.2.1](https://json-schema.org/draft/2020-12/json-schema-validation#section-6.2.1) requires a positive step and an integral quotient. [Integer membership](https://json-schema.org/draft/2020-12/json-schema-validation#section-6.1.1) restricts which multiples remain when the field admits integers only.
- [JSON Schema Core §10.3.1](https://json-schema.org/draft/2020-12/json-schema-core#section-10.3.1) describes positional and remaining elements. A prefix by itself allows shorter arrays. A [false schema](https://json-schema.org/draft/2020-12/json-schema-core#section-4.3.2) rejects every value, so an array cannot reach a position governed by it. [Validation §6.4](https://json-schema.org/draft/2020-12/json-schema-validation#section-6.4) defines explicit length and uniqueness checks.
- I used the JSON Schema Test Suite's [multipleOf cases](https://github.com/json-schema-org/JSON-Schema-Test-Suite/blob/5010d028b8ad1ae1cce4ee85e495730cd38f374a/validation/tests/multipleOf.json) and [items cases](https://github.com/json-schema-org/JSON-Schema-Test-Suite/blob/5010d028b8ad1ae1cce4ee85e495730cd38f374a/validation/tests/items.json) to design paired comparisons. An instance close to a valid multiple becomes the candidate step. A prefix of `[true, false]` becomes an equivalence check against `maxItems: 1`. These are local regression tests. I did not run the full external suite.
- Python's [Decimal.as_tuple](https://docs.python.org/3.13/library/decimal.html#decimal.Decimal.as_tuple) gives the digits and exponent separately. [Three-argument pow](https://docs.python.org/3.13/library/functions.html#pow) computes a remainder without first building a full power of ten. See [the derivation and test cases](EXTENSION.md#exact-numeric-steps).

## Earlier GitHub research

The earlier [repository search](https://github.com/search?q=openapi+diff+breaking+changes&type=repositories) and documentation review informed the CLI and report design.

| Project and source | Finding | Design choice here |
| --- | --- | --- |
| [oasdiff](https://github.com/oasdiff/oasdiff/blob/main/docs/BREAKING-CHANGES.md) | Separates a breaking check from a broader changelog, offers configurable failure levels and can match endpoints across path parameter renames. | Give reviewers a single report with both severities. Match literal paths so template changes remain visible. Document conservative findings that need review. |
| [OpenAPI Diff](https://github.com/OpenAPITools/openapi-diff#readme) | Supports JSON and Markdown exports and a flag to fail specifically on incompatible changes. | Use one exit code for incompatibility and a separate one for comparisons that failed. Check destinations before replacing reports. |
| [openapi-changes](https://github.com/pb33f/openapi-changes#readme) | Presents the same change model in multiple formats and supports file and Git revision comparisons. | Render both artifacts from one ordered list. Keep the CLI offline and let CI choose which two snapshots to supply. |

## Which contract applies?

- The [OpenAPI 3.1.1 Path Item Object](https://spec.openapis.org/oas/v3.1.1.html#path-item-object) leaves overlapping fields across a reference undefined. The detector combines disjoint fields and rejects overlap. [Operation parameters](https://spec.openapis.org/oas/v3.1.1.html#operation-object) can then override inherited parameters. [Parameter Objects](https://spec.openapis.org/oas/v3.1.1.html#parameter-object) specify identity, requiredness, ignored headers and the choice of a schema or a single content representation.
- [OpenAPI 3.1.1 Responses](https://spec.openapis.org/oas/v3.1.1.html#responses-object) gives explicit status codes priority over ranges and defines the default for remaining codes. Compare the content and headers of the [Response Object](https://spec.openapis.org/oas/v3.1.1.html#response-object) effective for the status. [HTTP media types](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.3.1) use case-insensitive type and subtype names.
- OpenAPI 3.2 adds [further methods](https://spec.openapis.org/oas/v3.2.0.html#path-item-object) and [query string parameters](https://spec.openapis.org/oas/v3.2.0.html#parameter-object). The [complete and streaming content rules](https://spec.openapis.org/oas/v3.2.0.html#complete-vs-streaming-content) let one media type describe both the entire representation and each streamed item.
- [OpenAPI 3.0.4 Schema](https://spec.openapis.org/oas/v3.0.4.html#schema-object) defines `nullable` and directional property annotations. [OpenAPI 3.1.1 Schema](https://spec.openapis.org/oas/v3.1.1.html#schema-object) adopts a JSON Schema dialect and discusses interpreting read and write annotations. The tool's [supported reference forms](README.md#scope-and-limits) are a subset. [RFC 6901](https://www.rfc-editor.org/rfc/rfc6901#section-4) describes pointer traversal and escaping.

## Which values change?

- [JSON Schema Core §10.3.2.3](https://json-schema.org/draft/2020-12/json-schema-core#section-10.3.2.3) applies `additionalProperties` only to keys left over after named and pattern properties. Declaring a new key can replace an existing constraint on its value even when the fallback itself is unchanged.
- [Core §10.2.1](https://json-schema.org/draft/2020-12/json-schema-core#section-10.2.1) distinguishes all, any and exactly one matching branch. An edit that only restricts one `anyOf` branch cannot expand the union. The same inference is unsafe for overlapping `oneOf` branches because reducing overlap can admit values.
- [JSON Schema Validation §6](https://json-schema.org/draft/2020-12/json-schema-validation#section-6) defines validation keywords, including integer membership by value. [§4.2](https://json-schema.org/draft/2020-12/json-schema-validation#section-4.2) discusses arbitrary precision. The loader uses the [JSON decoder hooks](https://docs.python.org/3.13/library/json.html#json.load) with [Decimal](https://docs.python.org/3.13/library/decimal.html#decimal.Decimal) to avoid binary rounding.

## Output handling

[Path.samefile](https://docs.python.org/3.13/library/pathlib.html#pathlib.Path.samefile) compares file identity. [NamedTemporaryFile](https://docs.python.org/3.13/library/tempfile.html#tempfile.NamedTemporaryFile) allows staging in the destination directory. [os.replace](https://docs.python.org/3.13/library/os.html#os.replace) replaces one destination per call. Two replacements cannot guarantee that a reader sees a matched pair.

The standards describe contracts. Severity, assumptions about client behavior and treatment of incomplete comparisons are [project policy](README.md#compatibility-policy).
