# OpenAPI compatibility detector · Round 4

The [offline CLI](api_diff/__main__.py) now compares exact `multipleOf` steps across OpenAPI 3.0–3.2 and positional arrays using `prefixItems` in 3.1 and 3.2. The [extension notes](EXTENSION.md) explain the decisions and show the four isolated changes that used to pass undetected. All four now exit `1` with one breaking finding each in both default and strict mode.

The [README](README.md) covers usage, CI and remaining limits. [Research notes](REFERENCES.md) link to GitHub implementations, standards and edge cases from the JSON Schema Test Suite. The [frame fixtures](fixtures/frames/) include a baseline and three candidates. The [Markdown](examples/frames/report.md) and [JSON](examples/frames/report.json) reports show the same six findings.

## Key conclusions

- **Divisibility determines compatibility.** A response step changing from `0.3` to `0.1` admits `0.1`, which an old reader can reject. Integer fields require a separate check because `1.5` and `3` admit the same integers. See [exact numeric steps](EXTENSION.md#exact-numeric-steps) and the [validation rule](https://json-schema.org/draft/2020-12/json-schema-validation#section-6.2.1).
- **A position can change when its declaration disappears.** The new frame response allows `["A", 1.5]` because [the remaining item rule](https://json-schema.org/draft/2020-12/json-schema-core#section-10.3.1) now covers the second element. The old contract required an integer there.
- A clean comparison covers the [documented policy](README.md#compatibility-policy). Interactions with enums, bounds or complex compositions can still require human review. In OpenAPI 3.0, `prefixItems` remains skipped by default and rejected in strict mode.

## Verification

**283 pytest cases passed** on Python 3.13.5 with pytest 9.2.0. The suite includes 99 new cases. One inherited strict-mode test now uses the still-unsupported `not` keyword. Ruff lint and formatting checks passed.

Separate CLI runs with site packages disabled (`-B -S`) gave the results below on **Python 3.10.22 and 3.13.5**. The review and frame comparisons used `--strict`. All three checked-in report pairs matched byte for byte on both interpreters. Python 3.10 was verified through the CLI only.

| Fixture pair | Breaking | Non-breaking | Exit |
| --- | ---: | ---: | ---: |
| Storage → mixed | 8 | 4 | 1 |
| Storage → compatible | 0 | 4 | 0 |
| Storage → identical | 0 | 0 | 0 |
| Review → candidate | 6 | 1 | 1 |
| Review → invalid | — | — | 2 |
| Frames → candidate | 4 | 2 | 1 |
| Frames → compatible | 0 | 3 | 0 |
| Frames → identical | 0 | 0 | 0 |
| Frames → invalid | — | — | 2 |

## Recommended next actions

1. Validate and bundle both contracts, then run the [CI command](README.md#cli-and-ci) with the released contract first. Retain reports on exit `0` or `1` and discard them on exit `2`.
2. For the frame candidate, keep the old request forms and response guarantees if existing clients must continue working. The [compatible variant](fixtures/frames/compatible.json) shows how to allow finer input steps without widening response values.
3. For the next extension, prioritize [dependentRequired](https://json-schema.org/draft/2020-12/json-schema-validation#section-6.5.4) if it occurs in contracts rejected by strict mode. Test conditional presence independently in requests and responses.
