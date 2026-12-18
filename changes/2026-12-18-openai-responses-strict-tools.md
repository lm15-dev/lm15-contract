# 2026-12-18 — OpenAI/Azure Responses function tools send `"strict": false`

**Status: PROPOSED (awaiting maintainer ratification). Issue: lm15-contract #13.
Wire evidence: live receipts under `receipts/2026-12-18-openai-responses-strict-tools/`
and OpenAI's documented Responses behavior (`scrapes/openai/pages/guide--function-calling.md:1027–1034`).**

## The finding

`OPENAI_RESPONSES_PRESETS["openai"]` (inherited by `openai`, `azure`,
`openai-codex`, and unknown `base_url`s) set `strict_tools="omit"`, matching the
Chat Completions presets. On Chat Completions, omitting `strict` keeps
non-strict function calling (`strict: false`). On the OpenAI / Azure OpenAI
**Responses API**, omitting `strict` does the opposite:

> If you omit `strict`, the default depends on the API: Responses requests will
> attempt to normalize your schema into strict mode when possible, and will fall
> back to non-strict, best-effort function calling if the schema cannot be made
> compatible with strict mode. When fallback happens, the response tool will show
> `strict: false`. Chat Completions requests remain non-strict by default. To opt
> out of strict mode in Responses and keep non-strict, best-effort function
> calling, explicitly set `strict: false`.
> — `scrapes/openai/pages/guide--function-calling.md:1027–1034`

Because canonical `FunctionTool` treats `strict: false` as the default (MAP-12
ingest refuses `strict: true` and treats `strict: false` as default —
`cases/openai_chat/ingest_tool_strict_true_refused.json`,
`tools/openai-chat-ingest-verdicts.json`), omitting `strict` on Responses causes
the server to silently rewrite `required: []` to require every property in
`properties` and add `additionalProperties: false`. Models are then forced by
constrained decoding to supply placeholder values (e.g. `cursor: ""`) for
optional parameters that must be omitted.

## Live probe (`receipts/2026-12-18-openai-responses-strict-tools/`)

`probe.py` sent a single function tool `list_items` with optional `limit` and
`cursor` (`required: []`) to Azure OpenAI Responses (`/openai/v1/responses`,
`gpt-6.3-astra`) twice, differing only in whether `"strict": false` is present:

| Variant | Receipt | Status | Echoed `tools[0].strict` | Echoed `required` | Model arguments |
|---|---|---|---|---|---|
| `strict` omitted | `probe-omitted-2026-12-18T22-26-00Z.json` | 200 | `true` | `["limit", "cursor"]` | `{"limit":50,"cursor":""}` |
| `"strict": false` | `probe-strict-false-2026-12-18T22-26-02Z.json` | 200 | `false` | `[]` | `{}` |

### Scope of live evidence and trade-offs

- **Probed live:** Azure OpenAI Responses (`gpt-6.3-astra`).
- **Not separately live-probed in this change:**
  - `api.openai.com` direct (documented directly by
    `scrapes/openai/pages/guide--function-calling.md:1027–1034`; Azure OpenAI v1
    Responses shares the same OpenAI Responses wire).
  - `openai-codex` (`chatgpt.com/backend-api/codex/responses`), which inherits
    the `openai` Responses preset.
  - Custom / unknown `base_url`s using `OpenAILM(base_url=...)` without an
    explicit `compat=` preset: `lm15` falls back to the `"openai"` Responses
    preset for unrecognized URLs, so they now emit `"strict": false` unless
    explicitly overridden with `OpenAIResponsesCompat(strict_tools="omit")`.
- **Existing cases (23 total: 15 `live-capture`, 7 `migrated-apr29`, 1
  `hand-authored`):** The 23 existing fixtures under `cases/openai/`,
  `cases/azure/`, and `cases/openai-codex/` have `"strict": false` added to
  `request.body.tools[*]` and their `provenance.evidence` annotated rather than
  re-capturing all 15 live-capture bodies; their pinned `bodies/` remain from
  the original captures (which echoed `"strict": true`). Re-capturing
  `openai/tools`, `azure/tools`, and `openai-codex/streaming_tool_call` can
  replace those annotations when desired.

## Changes

- `tables/providers.json`: `compat.responses.openai.strict_tools` changed from
  `"omit"` to `"include"`. Non-OpenAI Responses presets (`openrouter`, `ollama`,
  `lmstudio`, `vllm`, `sglang`, `qwen`, `deepseek`, `zai`, `meta`, `moonshotai`)
  and all Chat Completions presets remain `"omit"`.
- `cases/openai/*.json` (17 files), `cases/azure/*.json` (4 files),
  `cases/openai-codex/*.json` (2 files): add `"strict": false` to each
  `type: "function"` entry in `request.body.tools[]` and annotate
  `provenance.evidence` noting the wire difference from the original capture.
- Reference/port compat fallback: `resolve_openai_responses_compat()` (when
  `strict_tools` is `None` or `"auto"`) and `ResolvedOpenAIResponsesCompat.strict_tools`
  default also change from `"omit"` to `"include"` so every OpenAI Responses
  fallback remains consistent with `OPENAI_RESPONSES_PRESETS["openai"]`.

## Implementations

Paired with `lm15-python` (`fix/openai-responses-strict-tools`), which flips the
OpenAI Responses `strict_tools` preset and fallback from `"omit"` to `"include"`.
Other ports (`lm15-ts`, `lm15-rs`, `lm15-go`, `LanguageModel15.jl`, `lm15-r`)
apply the same preset/fallback flip when moving their `CONTRACT_PIN`.
