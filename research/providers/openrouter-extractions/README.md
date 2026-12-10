# Provider Dossier — `openrouter-extractions`

| State | Status | Evidence |
|---|---|---|
| candidate | yes | OpenRouter `POST /api/alpha/extractions` (`stanfordnlp/dspy#11044`) |
| researched | partial | Official OpenRouter Extractions docs & OpenAPI reference (`2026-12-10`); alpha endpoint ("the shape is not stable") |
| surveyed | partial | Live probes across `cloudflare/clairic`, `perplexity/pplx-decider-v1.3:free`, `scaledown/extract` (`max_tokens` 400, `null_threshold` 422, `"jpeg"` 200, unknown model 400) |
| implemented | yes | `lm15-python`: `OpenRouterExtractionsLM` / `AsyncOpenRouterExtractionsLM`, `OPENROUTER_EXTRACTIONS`, registry & auth |
| offline-conformant | Python only | `spec/support-matrix.json`, `tables/providers.json`, `auth/resolution.json`, `router/resolution.json`; non-Python ports not yet ported (pending Kind C ratification) |
| live-verified | yes | 8 SHA-256 live receipts under `receipts/2026-12-10-openrouter-extractions/` and `changes/2026-12-10-openrouter-extractions.md` |
| supported | pending | Draft PR awaiting maintainer ratification of Kind C scope for an alpha wire and independent golden review (`README.md`) |

## Notes

- Because `/api/alpha/extractions` is alpha, field specifications remain in `config.extensions["fields"]` (`tools/extensions-verdicts.json` -> `deferred`) and `Response.provider_data` carries only the verbatim wire body under `"openrouter-extractions"` until a multi-provider design pass (`playbooks/design-pass.md`) settles canonical extraction types.
