# Round 4 · Numeric steps and positional arrays

Round 1 supplied the CLI. Round 2 identified missed contracts and proposed repairs. [Round 3](CHANGES.md) implemented those repairs, including exact decimal loading and a strict mode for skipped assertions. This extension uses that loader to compare `multipleOf` and adds index-specific array checks for `prefixItems`. Both run by default and in strict mode on the versions that support them. The command line, exit codes, report fields and standard-library runtime are unchanged.

## What changed in CI

I ran four isolated JSON comparisons against an unmodified copy of round 3 and repeated them with this version. Each previously returned an empty report and exit `0` by default, or an unsupported-keyword error and exit `2` with `--strict`. **Each now returns exit `1` with exactly one breaking finding in either mode.**

| Single edit | Value that exposes the break | New rule |
| --- | --- | --- |
| Require multiples of 2 in an integer request | An old request can send `3`. | `schema.multipleOf.narrowed` |
| Change a numeric response step from `0.3` to `0.1` | The server can now send `0.1`. | `schema.multipleOf.widened` |
| In a numeric array request, require an integer at index 0 | An old request can send `[1.5]`. | `schema.type.narrowed` at `/prefixItems/0/type` |
| In a numeric array response, remove the integer rule at index 0 | The server can now send `[1.5]`. | `schema.type.widened` at `/prefixItems/0/type` |

The [numeric regressions](tests/test_multiple_of.py) and [array regressions](tests/test_prefix_items.py) exercise requests and responses separately. The [CLI checks](tests/conftest.py) verify the exit, both output streams, counts, locations, codes, values and severities.

## Read the frame report

Run from the project root. Exit `1` is expected.

```sh
python3 -B -S -m api_diff fixtures/frames/baseline.json fixtures/frames/candidate.json --strict -f both -o artifacts/frames
```

The [baseline](fixtures/frames/baseline.json) and [candidate](fixtures/frames/candidate.json) describe `POST /frames`. Round 3's default comparison saw only the compatible response length limit. The current [Markdown](examples/frames/report.md) and [JSON](examples/frames/report.json) reports explain six changes.

| Contract | Example | Verdict |
| --- | --- | --- |
| Query parameter `blockSize` | `3` used to work. The candidate accepts only even values. | Breaking |
| Request index 1 | `["A", 0.1]` used to work. The candidate requires an integer in the second position. | Breaking |
| Response index 1 | `["A", 1.5]` becomes possible when the second position falls back to `items`. | Breaking |
| Response header `X-Period` | `0.1` becomes possible. It is outside the old step of `0.3`. | Breaking |
| Remaining request elements | `["A", 1, 0.05]` becomes valid. Every old multiple of `0.1` remains valid there. | Non-breaking |
| Response length | The server now returns at most three elements. Old readers already allowed that length. | Non-breaking |

Substitute [compatible.json](fixtures/frames/compatible.json) for three non-breaking findings and exit `0`. Adding an integer step of `0.5` and spelling out the previous fallback at index 1 are both silent. [Invalid input](fixtures/frames/invalid.json) gives exit `2` before the CLI writes a report. The diagnostic identifies `prefixItems[1].multipleOf`.

## Exact numeric steps

The [validation rule](https://json-schema.org/draft/2020-12/json-schema-validation#section-6.2.1) requires a positive step and an integral quotient. For positive steps `a` and `b`, every multiple of `b` is a multiple of `a` exactly when `b / a` is an integer. The value `b` itself proves necessity. Multiplying that quotient by any integer proves sufficiency.

- Test both directions. An edit from `0.2` to `0.3` loses `0.2` and gains `0.3`, so it breaks either direction. Merely ranking the two steps by size would miss one break.
- On integers, a reduced step `p/q` admits exactly multiples of `p`. For integer `x`, the quotient `xq/p` is integral exactly when `p` divides `x`, since `p` and `q` share no factors. Thus `1.5` and `3` agree on integers. The report keeps the declared steps when a finding is needed.
- [Step](api_diff/multiples.py) stores a coefficient without trailing zeros and a base-ten exponent. For divisibility, a negative exponent difference cannot yield an integer quotient. For a nonnegative difference, [modular powers](https://docs.python.org/3.13/library/functions.html#pow) let the code check the remainder without expanding the exponent. This avoids both rounded division and building huge powers of ten. The tests cross-check 81 modest pairs using [Fraction](https://docs.python.org/3.13/library/fractions.html) and separately check large exponent gaps.

## Which array rule applies

The [loader](api_diff/spec.py) resolves each prefix entry using the existing local reference machinery. The [comparator](api_diff/schema.py) applies the [positional rules](https://json-schema.org/draft/2020-12/json-schema-core#section-10.3.1) independently on each side. It visits the longer prefix in order and uses each side's own `items` for missing entries. It compares the remaining elements once, even when both prefixes and the fallback change together. Prefix entries can be reordered only at the risk of changing which values are valid at each index.

A [false schema](https://json-schema.org/draft/2020-12/json-schema-core#section-4.3.2) at index `i` prevents arrays longer than `i`. The CLI combines that cap, a closed tail and any explicit [length limit](https://json-schema.org/draft/2020-12/json-schema-validation#section-6.4). This gives a single `schema.maxItems.*` finding for opening or closing positions. It also applies to homogeneous arrays. For example, changing `items: false` to `maxItems: 0` is now quiet. The tool still checks the structure of all visited schemas, including unreachable entries.

## Boundaries and verification

[OpenAPI 3.0](https://spec.openapis.org/oas/v3.0.4.html#schema-object) supports `multipleOf`. The CLI skips `prefixItems` there by default and rejects it in strict mode. [3.1](https://spec.openapis.org/oas/v3.1.1.html#schema-object) and [3.2](https://spec.openapis.org/oas/v3.2.0.html#schema-object) support both checks. The [strict-mode regression](tests/test_contracts.py) now uses `not` as its unsupported keyword.

The rules inspect individual constraints. An unchanged enum or a tight interval may make a reported step change immaterial. Array caps cover explicit maxima and literal or referenced `false`. They do not solve arbitrary contradictions across composed schemas. See [remaining omissions](README.md#strict-mode) and [source research](REFERENCES.md).

Run `python3 -B -m pytest -q` with pytest installed. The 99 new cases comprise 56 numeric cases, 39 positional array cases and four [frame fixture checks](tests/test_cli.py). The [verification matrix](SUMMARY.md#verification) includes both earlier report pairs.
