# 2026-12-10 — OpenRouter Extractions (`openrouter-extractions`, `POST /api/alpha/extractions`)

Status: DRAFT for maintainer review.

## Motivation

OpenRouter serves typed-field extraction models (`cloudflare/clairic`, `liquid/d1.2`,
`perplexity/pplx-decider-v1.3`, `inference-net/schematron-v2-*`, `scaledown/extract`)
at `POST /api/alpha/extractions`, with model discovery at
`GET /api/v1/models?endpoints=/api/alpha/extractions`.

## Options Considered

1. **Separate provider & dialect `openrouter-extractions` (chosen).** Matches
   `playbooks/provider.md` §4 ("One provider string, one wire: the same service on
   a second wire is a second row, never a mode of the first"), reuses
   `OPENROUTER_API_KEY`, and keeps OpenAI Chat Completions (`openrouter`) clean.
2. **Mode flag on `openrouter` (rejected).** Violates one-provider-per-wire, forces
   branching across request/response/error/models paths, and conflates two distinct
   model catalogs and error formats (`" is not a valid model ID"` vs
   `"Model <id> does not exist"`).
3. **Canonical `Config` extraction schema now (deferred).** `/api/alpha/extractions`
   is explicitly alpha and other extraction APIs (Inception Mercury Extract, Vercel
   AI Gateway, Levanto Sage2) are still diverging. Keeping field specs in
   `config.extensions["fields"]` (tracked in `tools/extensions-verdicts.json` under
   `deferred`) avoids freezing a premature canonical schema while pinning wire
   behavior now.

## Decisions (Normative Rules in `docs/mapping-rules.md` MAP-19 §9 & MAP-25)

1. **Provider & dialect (`openrouter-extractions`).** Adapter-owned dialect
   (`OpenRouterExtractionsLM` / `AsyncOpenRouterExtractionsLM`), `complete=True`,
   `stream=False`, `models=True`, `auth_modes=("bearer",)`,
   `env_keys=("OPENROUTER_API_KEY",)`, `base_url="https://openrouter.ai"`.
2. **State & assets.** One `user` message only. `TextPart` and `DataPart`
   (`data_part_text`, compact JSON) form `state`. Inline `ImagePart` (`png`,
   `jpeg`, `webp`; `image/jpg` normalizes to `jpeg`; `ImagePart.detail` ignored
   as in `typesafe`) and
   `DocumentPart` (`pdf`) populate top-level `assets` keyed by collision-safe
   deterministic `<lm15-asset-N>` placeholders, normalizing `data:` URIs and
   whitespace per INV-012. Media-only requests omit `state` (file-only mode,
   receipted by `openrouter-extractions.extractions_pdf`). Remote URLs, `file_id`,
   unsupported MIME types, audio, video, binary parts, `system`, multi-turn
   messages, `tools`, `tool_choice`, `stream`, and `response_format` refuse before
   sending.
3. **Config & MAP-13 table.**
   - Mapped natively: `Config.user_id` -> wire `"user"` (INV-049; `"user"` is not
     accepted as a duplicate extension key); `config.extensions` allowlist
     `{"fields", "reference_date", "provider", "session_id", "trace"}` (unknown
     keys refuse `config.extensions`).
   - Adapted (`dropped` under `note`/`silent`, refused under `refuse`): sampling
     hints (`temperature`, `top_p`, `top_k`, `seed`, `stop`, `frequency_penalty`,
     `presence_penalty`) and `probabilities="if_available"`.
   - Refused unconditionally (citing MAP-13 rule 4 conditions): `probabilities="required"`
     (MAP-14 / 4(b)), `store` and `max_tokens` (4(d), privacy/cost; live-probed HTTP 400
     `Unrecognized key: "max_tokens"` on `cloudflare/clairic` and `scaledown/extract` on
     2026-12-10), `cache`, `logprobs`, `service_tier`, `tool_choice`, `response_format`
     (4(b), program depends on it), and `reasoning` (4(c), no sensible adaptation).
4. **Response, `provider_data`, and usage.** `Response.message` holds one assistant
   `DataPart(value={field: value})` (amendment in `spec/types.md`).
   `Response.provider_data` preserves only the verbatim wire body under
   `"openrouter-extractions"` (MAP-19 rule 1); no cross-provider `"extractions"`
   envelope is frozen before a multi-provider design pass (`playbooks/design-pass.md`).
   `Usage` settles through `wire_count`/`settle_usage` (MAP-19 §9). `truncated: true`
   maps to `finish_reason="length"`.
5. **Errors & MAP-15.** `/api/alpha/extractions` returns HTTP 400
   `{"error": {"message": "Model <id> does not exist", "code": 400}}` for unknown
   models (different from `openrouter`'s `" is not a valid model ID"`). Added as a
   live-receipted form in `spec/model-not-found.json`.
6. **Live gotcha captured.** `cloudflare/clairic` returned HTTP 422 on
   `null_threshold: 0.5` (`unknown options ['null_threshold']`), contradicting docs.
   Consumers should evaluate `null_threshold` locally against returned `p_null`.

## Live Receipts (2026-12-10, `receipts/2026-12-10-openrouter-extractions/`)

| Case / Probe | Model | Status | Bytes | Receipt |
|---|---|---|---|---|
| `openrouter-extractions.extractions_text` | `cloudflare/clairic` | 200 | 1,094 | `exchange-2026-12-10T08-52-46Z-c9c294179c20eb13d6d6dc3165512597.json` |
| `openrouter-extractions.extractions_image` | `cloudflare/clairic` | 200 | 399 | `exchange-2026-12-10T08-52-48Z-73e9c553d7759e9f5443558d7978a12c.json` |
| `openrouter-extractions.extractions_pdf` | `scaledown/extract` | 200 | 295 | `exchange-2026-12-10T09-57-28Z-e34fbb284e5ad97a1272d966d024a80a.json` |
| `openrouter-extractions.models` | (catalog) | 200 | 14,595 | `exchange-2026-12-10T08-53-02Z-f72adb3da021185d07881ed828532e2f.json` |
| `openrouter-extractions.unsupported_field_type` | `perplexity/pplx-decider-v1.3:free` | 400 | 101 | `exchange-2026-12-10T08-53-03Z-7e3c0d28f53b22126af1f43c6732474d.json` |
| `openrouter-extractions.clairic_null_threshold` | `cloudflare/clairic` | 422 | 104 | `exchange-2026-12-10T08-53-03Z-4bb2876533a2ef609227d0290a2852bd.json` |
| `openrouter-extractions.unauthenticated` | `perplexity/pplx-decider-v1.3:free` | 401 | 50 | `exchange-2026-12-10T08-53-04Z-68beffc9a749439863ca7df1646aa667.json` |
| `openrouter-extractions.model_not_found` | `nonexistent/model` | 400 | 73 | `exchange-2026-12-10T09-57-42Z-0b7c65bc9576b4d9506f09f44a4681d1.json` |
