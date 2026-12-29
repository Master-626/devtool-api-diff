# OpenAPI changes

**8 breaking** · **4 non-breaking**

## Breaking changes

- `POST /bins` — Schema enum narrowed (`["bulk", "dry"]` → `["dry"]`)
  - `requestBody › content › application/json › schema › properties › tags › items › enum`
- `POST /bins` — Request body became required (`false` → `true`)
  - `requestBody › required`
- `DELETE /bins/{id}` — Operation removed
- `GET /bins/{id}` — Parameter became required (`false` → `true`)
  - `parameters › query › depth › required`
- `GET /bins/{id}` — Schema type narrowed (`"number"` → `"integer"`)
  - `parameters › query › depth › schema › type`
- `GET /bins/{id}` — Property became optional (`true` → `false`)
  - `responses › 200 › content › application/json › schema › properties › label › required`
- `GET /bins/{id}` — Schema enum widened (`["full", "open"]` → `["full", "open", "retired"]`)
  - `responses › 200 › content › application/json › schema › properties › state › enum`
- `GET /bins/{id}` — Response removed
  - `responses › 404`

## Non-breaking changes

- `GET /bins/{id}` — Optional parameter added
  - `parameters › query › verbose`
- `GET /bins/{id}` — Optional property added
  - `responses › 200 › content › application/json › schema › properties › zone`
- `GET /bins/{id}` — Response added
  - `responses › 410`
- `GET /health` — Operation added
