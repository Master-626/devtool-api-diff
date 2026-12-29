# OpenAPI changes

**6 breaking** · **1 non-breaking**

## Breaking changes

- `POST /labels` — Schema type changed (`"string"` → `"integer"`)
  - `requestBody › content › application/json › schema › properties › n › type`
- `POST /labels` — Schema type changed (`"string"` → `"integer"`)
  - `responses › 200 › content › application/json › schema › properties › n › type`
- `DELETE /readings` — Operation removed
- `GET /readings` — Schema minimum narrowed (`{"exclusive": false, "value": 1.0}` → `{"exclusive": false, "value": 1.0000000000000001}`)
  - `parameters › query › floor › schema › minimum`
- `GET /readings` — Required parameter added
  - `parameters › query › q`
- `GET /readings` — Schema type widened (`"integer"` → `"number"`)
  - `responses › 200 › content › application/json-seq › itemSchema › type`

## Non-breaking changes

- `GET /readings` — Schema minLength narrowed (`0` → `1`)
  - `responses › 404 › content › application/json › schema › anyOf › 1 › minLength`
