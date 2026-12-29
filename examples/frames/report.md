# OpenAPI changes

**4 breaking** · **2 non-breaking**

## Breaking changes

- `POST /frames` — Schema multipleOf narrowed (unconstrained → `2`)
  - `parameters › query › blockSize › schema › multipleOf`
- `POST /frames` — Schema type narrowed (`"number"` → `"integer"`)
  - `requestBody › content › application/json › schema › prefixItems › 1 › type`
- `POST /frames` — Schema type widened (`"integer"` → `"number"`)
  - `responses › 200 › content › application/json › schema › prefixItems › 1 › type`
- `POST /frames` — Schema multipleOf widened (`0.3` → `0.1`)
  - `responses › 200 › headers › x-period › schema › multipleOf`

## Non-breaking changes

- `POST /frames` — Schema multipleOf widened (`0.1` → `0.05`)
  - `requestBody › content › application/json › schema › items › multipleOf`
- `POST /frames` — Schema maxItems narrowed (unconstrained → `3`)
  - `responses › 200 › content › application/json › schema › maxItems`
