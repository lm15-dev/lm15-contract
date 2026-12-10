# lm15 canonical types

The written schema for every public canonical dataclass in the lm15 model
(`lm15-python/lm15/types.py` is the reference; this document is the spec).
Wire-format rules (omission, Number rule) are normative in
[`docs/serde-rules.md`](../docs/serde-rules.md);
response-mapping rules in
[`docs/mapping-rules.md`](../docs/mapping-rules.md).
Construction-time invariants are numbered in [invariants.md](invariants.md)
(cited as INV-###). Closed value sets are in
[vocabularies.md](vocabularies.md).

**Managed-auth ratified core (2026-09-22):** Connection and BoundClient are
specified in [AUTH-12–26](auth-managed.md), Python and TypeScript first. Resumable
LoginAttempt and serialized ModelSelection details remain reserved. None becomes
a message/request field or credential-bearing canonical payload. The private
store's [versioned schema](auth-store.schema.json) remains a design artifact,
never public status serialization.

Conventions used in the tables:

- **JSON type** is the declared wire type per the Number rule (serde-rules.md
  "Number rule"): a float field is ALWAYS a JSON float (`1.0`), an int field
  ALWAYS a JSON int (`2`), regardless of the literal the caller typed.
- **Req** — `yes` means the constructor requires it; `shape` means the field
  is optional at construction (has a default) but is ALWAYS EMITTED on the
  wire, even when empty, because it is part of the type's shape
  (serde-rules.md: "Required fields are always emitted, even when empty").
- **Omission** — `omit-empty` means the field is dropped from this object's
  JSON when `null`/`""`/`[]`/`{}` (the one omission rule); `omit-default`
  means dropped only at its specific default (e.g. `false`); `always` means
  always emitted; `never` means never serialized (in-memory only).
- All tuples serialize as JSON arrays. All dataclasses are frozen + slotted;
  fields cannot be rebound after construction.
- `type` rows are the wire discriminator: a constant string, not a
  constructor argument, always emitted.
- `continuation` is `[ContinuationState]` on every Part and on Message:
  optional, default `[]`, emitted only when non-empty.

## Required-with-shape fields (the empty-part question, answered)

Derived from `serde.part_to_dict` / sibling serializers — these fields are
emitted even when empty:

- `TextPart.text` — an empty text part serializes as
  `{"type": "text", "text": ""}`, never `{"type": "text"}`.
- `ThinkingPart.text` — same: `{"type": "thinking", "text": ""}`.
- `RefusalPart.text` — always emitted (and non-empty by INV-016 anyway).
- `ToolCallPart.input` — always emitted, `{}` when empty (opaque payload).
- `DataPart.value` — always emitted, whatever the JSON value (opaque payload; `null` is a value).
- `FunctionTool.parameters` — always emitted; an explicit `{}` round-trips
  verbatim as `{}` (opaque JSON-Schema payload — INV-033).
- `ToolResultPart.id` and `ToolResultPart.content` — always emitted;
  `content` would serialize as `[]` if empty (unreachable through the
  constructor, which requires non-empty content — INV-014 — but the
  serializer's contract is `[]`, not omission).
- Media parts' `media_type` — always emitted (non-empty by INV-010).
- `Message.role` and `Message.parts` — always emitted, no cleaning.
- `Delta.part_index` — always emitted (an int, never empty).
- `Response.model`, `Response.message`, `Response.finish_reason` — always.
- `Request.model`, `Request.messages` — always.
- Live events serialized without `_clean_mapping` emit ALL their fields
  verbatim, including `LiveClientTurnEvent.turn_complete` when `false`.

Everything else follows the omission rule: omitted when empty, at the top
level of its own object only; opaque payloads are never touched.

---

## Parts

### TextPart

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"text"` | — | `"text"` | always | discriminator |
| `text` | string | shape | — (required arg) | always (even `""`) | must be a string; empty allowed (INV-015) |
| `continuation` | array of ContinuationState | no | `[]` | omit-empty | INV-005 |

Factory: `text(content, *, continuation=None) -> TextPart`.

### ThinkingPart

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"thinking"` | — | `"thinking"` | always | discriminator |
| `text` | string | shape | — (required arg) | always (even `""`) | empty allowed (INV-015) |
| `continuation` | array | no | `[]` | omit-empty | INV-005 |

Factory: `thinking(content, *, continuation=None)`.

Hidden thinking is a ThinkingPart with empty `text` and continuation
state (MAP-7 rule 11). The `redacted` field was removed 2026-09-06
(changes/2026-09-06-ratification.md D5): there is no flag and no
placeholder text.

On a wire whose dialect does not consume that state (a history that
changed model), hidden thinking writes nothing; an empty TextPart writes
nothing on any wire. The part stays in the canonical message
(MAP-24, docs/mapping-rules.md).

### RefusalPart

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"refusal"` | — | `"refusal"` | always | discriminator |
| `text` | string | yes | — | always | NON-empty (INV-016) |
| `continuation` | array | no | `[]` | omit-empty | INV-005 |

Factory: `refusal(content, *, continuation=None)`.

### CitationPart

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"citation"` | — | `"citation"` | always | discriminator |
| `url` | string | no | `null` | omit-empty | non-empty when present |
| `title` | string | no | `null` | omit-empty | non-empty when present |
| `text` | string | no | `null` | omit-empty | non-empty when present |
| `continuation` | array | no | `[]` | omit-empty | INV-005 |

At least one of `url`/`title`/`text` required (INV-017).
Factory: `citation(*, url=None, title=None, text=None, continuation=None)`.

### ImagePart

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"image"` | — | `"image"` | always | discriminator |
| `media_type` | string | shape | `"image/png"` | always | non-empty (INV-010) |
| `data` | string | one-of | `null` | omit-empty | valid base64 / data-URI (INV-011, INV-012) |
| `url` | string | one-of | `null` | omit-empty | non-empty |
| `file_id` | string | one-of | `null` | omit-empty | non-empty |
| `path` | string (local path) | one-of | `null` | omit-empty | `pathlib.Path` in memory, string on the wire; str input coerced (INV-009) |
| `detail` | string | no | `null` | omit-empty | one of `low`/`high`/`auto` |
| `continuation` | array | no | `[]` | omit-empty | INV-005 |

Exactly one of `data`/`url`/`file_id`/`path` (INV-011).
Factory: `image(*, url=None, data=None, path=None, file_id=None, media_type=None, detail=None, continuation=None)` — bytes `data` is base64-encoded; `path` infers `media_type` via mimetypes; default media type fills when unresolved.

### AudioPart

Same fields/constraints as ImagePart minus `detail`; `type: "audio"`,
default `media_type` `"audio/wav"`.

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"audio"` | — | `"audio"` | always |
| `media_type` | string | shape | `"audio/wav"` | always |
| `data` | string | one-of | `null` | omit-empty |
| `url` | string | one-of | `null` | omit-empty |
| `file_id` | string | one-of | `null` | omit-empty |
| `path` | string | one-of | `null` | omit-empty |
| `continuation` | array | no | `[]` | omit-empty |

Factory: `audio(...)` (same signature family as `image` minus `detail`).

### VideoPart

As AudioPart with `type: "video"`, default `media_type` `"video/mp4"`.

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"video"` | — | `"video"` | always |
| `media_type` | string | shape | `"video/mp4"` | always |
| `data` | string | one-of | `null` | omit-empty |
| `url` | string | one-of | `null` | omit-empty |
| `file_id` | string | one-of | `null` | omit-empty |
| `path` | string | one-of | `null` | omit-empty |
| `continuation` | array | no | `[]` | omit-empty |

Factory: `video(...)`.

### DocumentPart

As AudioPart with `type: "document"`, default `media_type`
`"application/pdf"`.

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"document"` | — | `"document"` | always |
| `media_type` | string | shape | `"application/pdf"` | always |
| `data` | string | one-of | `null` | omit-empty |
| `url` | string | one-of | `null` | omit-empty |
| `file_id` | string | one-of | `null` | omit-empty |
| `path` | string | one-of | `null` | omit-empty |
| `continuation` | array | no | `[]` | omit-empty |

Factory: `document(...)`.

### BinaryPart

As AudioPart with `type: "binary"`, default `media_type`
`"application/octet-stream"`.

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"binary"` | — | `"binary"` | always |
| `media_type` | string | shape | `"application/octet-stream"` | always |
| `data` | string | one-of | `null` | omit-empty |
| `url` | string | one-of | `null` | omit-empty |
| `file_id` | string | one-of | `null` | omit-empty |
| `path` | string | one-of | `null` | omit-empty |
| `continuation` | array | no | `[]` | omit-empty |

Factory: `binary(...)`.

### ToolCallPart

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"tool_call"` | — | `"tool_call"` | always | discriminator |
| `id` | string | yes | — | always | non-empty |
| `name` | string | yes | — | always | non-empty |
| `input` | object (opaque) | yes | — | always (even `{}`) | strict JSON object (INV-002); named `input` everywhere, never `arguments` |
| `continuation` | array | no | `[]` | omit-empty | INV-005 |

Factory: `tool_call(id, name, input, *, continuation=None)`.

### ToolResultPart

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"tool_result"` | — | `"tool_result"` | always | discriminator |
| `id` | string | yes | — | always | non-empty |
| `content` | array of Part | yes | — | always (`[]` if ever empty) | non-empty; presentational parts only (INV-013, INV-014) |
| `name` | string | no | `null` | omit-empty | non-empty when present |
| `is_error` | boolean | no | `false` | omit-default (only when `true`) | exactly bool |
| `continuation` | array | no | `[]` | omit-empty | INV-005 |

Factory: `tool_result(id, content, *, name=None, is_error=False, continuation=None)` — `content` accepts a string, a single part, or a sequence (INV-021).

**Content policy (MAP-10, 2026-09-07).** Every part in `content` reaches
the wire as a native block inside the result item, or `build_request`
RAISES `UnsupportedFeatureError` before any wire. No text rendering of a
media part, no placeholder. The verdict per (preset, part kind) is the
typed compat knob `tool_result_media` (`"native"` | `"reject"`) on the
Chat, Responses and Anthropic compat tables; the Gemini dialect is
`native` on every model (Gemini 2.5 answers HTTP 400 itself). `is_error`
maps to the wire's flag where one exists (Anthropic `is_error`, Gemini
`response.error`) and to an `[error] ` text prefix on Responses and Chat.
Where a wire requires the function name on the result (Gemini),
`name` is resolved from the matching `ToolCallPart` in the transcript
when the caller gave none; never defaulted to `"tool"` (MAP-10.6).
Presets measured 2026-09-07: `research/tool-result-content/30-model.md`.

### DataPart

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"data"` | — | `"data"` | always | discriminator |
| `value` | any JSON value (opaque) | yes | — | always (even `null`, `""`, `{}`) | strict JSON, verbatim (INV-002); the part's shape |
| `probabilities` | object `{field: {key: float}}` | no | `null` | omit-empty | assistant messages only (INV-052); inner keys are declared answer keys as strings; each inner map sums to 1 within the provider's rounding; floats in `[0, 1]` |
| `method` | string (JudgmentMethod) | no | `null` | omit-empty | assistant messages only (INV-052); present iff `probabilities` is |
| `continuation` | array | no | `[]` | omit-empty | INV-005 |

Factory: `data(value, *, probabilities=None, method=None, continuation=None)`.

Non-streamable. Added 2026-09-17 (changes/2026-09-17-judgments.md, D2). In
a `user`/`system` message it is structured input: a JSON value the
provider reads as such (TypeSafe's `state`, verbatim — 2026-09-19 D1) or,
on a wire that takes only text, its compact canonical JSON in a text slot
(Responses `input_text`, Chat `text`, Anthropic `text`, Gemini `text`;
2026-09-19 D3, receipted `cases/*/data_part_text.json`). Nothing is added
around it. In an `assistant` message it is the answer to a
`json_schema` request whose schema declares at least one judgment
(MAP-14) — a bounding box counts, and its entry in `value` is the
`{top, bottom, left, right}` object with no `probabilities` entry
(changes/2026-10-15-bounding-box.md) — or the answer to an
`openrouter-extractions` request (`config.extensions["fields"]`,
changes/2026-12-10-openrouter-extractions.md), where `value` holds
`{field_name: extracted_value}` with no `probabilities` entry; a
`json_schema` request without judgments still answers with a `TextPart`,
unchanged.

## Messages

### Message

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `role` | string (Role) | yes | — | always | closed vocabulary |
| `parts` | array of Part | yes | — | always | non-empty; role/part compatibility (INV-022..024); bare Part coerced to 1-tuple (INV-020) |
| `continuation` | array | no | `[]` | omit-empty | INV-005 |

Factories (each normalizes strings to TextPart, single part to tuple —
INV-021):

- `Message.user(content)` — prompt parts only.
- `Message.developer(content)` — prompt parts only; high-authority
  instructions; providers without a native developer role receive a prefixed
  user message (adapter concern).
- `Message.assistant(content)` — assistant parts (no ToolResultPart).
- `Message.tool(results)` — a ToolResultPart, a sequence of them, or a dict
  `{call_id: output}` where output is str/Part/list (INV-025).

Convenience: `parts_of(cls)`, `first(cls)`, `.text` (non-`null` only when
ALL parts are TextPart, joined with `\n`).

## ContinuationState

### ContinuationState

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `provider` | string | yes | — | always | non-empty; dialect id, not the access-route provider string (MAP-7.8) |
| `kind` | string | yes | — | always | non-empty (open string namespace, NOT a closed vocabulary) |
| `data` | object (opaque) | no | `{}` | always | strict JSON object, required (may be empty) |

Helper: `continuation_data(value, provider, kind)` returns the first
matching state's `data` from a Message/Part/tuple.

## Deltas

All deltas carry `part_index` (JSON int, default `0`, `>= 0`, float-coerced
per the Number rule — INV-007). `delta_to_dict` drops only `null` fields —
empty strings ARE emitted, and `part_index` is always emitted (exception:
`ContinuationDelta.part_index` is `null`-able and omitted when `null`).

### TextDelta

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"text"` | — | `"text"` | always |
| `text` | string | yes | — | always (even `""`) |
| `part_index` | int | no | `0` | always |
| `logprobs` | array of TokenLogprob | no | `[]` | omit-empty |
| `logprobs_complete` | bool | no | `true` | omit when true; emit false |

`logprobs` carries the token logprobs for exactly the tokens in this
fragment, when requested via `Config.logprobs` and streamed per chunk by
the provider (verified live for OpenAI Responses 2026-09-01).
Materialization concatenates fragment logprobs in arrival order into
`Response.logprobs`. `logprobs_complete=false` means local text editing left
retained text without corresponding original scores. Materialization ANDs this
flag across text events; a later true never erases false. True does not promise
that the provider supplied scores. See Response below for the cut rule.

### ThinkingDelta

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"thinking"` | — | `"thinking"` | always |
| `text` | string | yes | — | always (even `""`) |
| `part_index` | int | no | `0` | always |

### AudioDelta

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"audio"` | — | `"audio"` | always | |
| `data` | string | no | `null` | omit-null | may be UNALIGNED partial base64 (chunk, not final media) |
| `url` | string | no | `null` | omit-null | at most one of data/url/file_id (INV-018) |
| `file_id` | string | no | `null` | omit-null | |
| `part_index` | int | no | `0` | always | `>= 0` |
| `media_type` | string | no | `null` | omit-null | non-empty when present |

### ImageDelta

Same shape as AudioDelta with `type: "image"`.

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"image"` | — | `"image"` | always |
| `data` | string | no | `null` | omit-null |
| `url` | string | no | `null` | omit-null |
| `file_id` | string | no | `null` | omit-null |
| `part_index` | int | no | `0` | always |
| `media_type` | string | no | `null` | omit-null |

### ToolCallDelta

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"tool_call"` | — | `"tool_call"` | always | |
| `input` | string | yes | — | always (even `""`) | raw JSON-text fragment |
| `part_index` | int | no | `0` | always | `>= 0` |
| `id` | string | no | `null` | omit-null | non-empty when present |
| `name` | string | no | `null` | omit-null | non-empty when present |

### CitationDelta

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"citation"` | — | `"citation"` | always | |
| `text` | string | no | `null` | omit-null | at least one of text/url/title (INV-019) |
| `url` | string | no | `null` | omit-null | |
| `title` | string | no | `null` | omit-null | |
| `part_index` | int | no | `0` | always | `>= 0` |

### ContinuationDelta

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"continuation"` | — | `"continuation"` | always | |
| `provider` | string | yes | — | always | non-empty |
| `kind` | string | yes | — | always | non-empty |
| `data` | object (opaque) | no | `{}` | always | strict JSON object |
| `part_index` | int or null | no | `null` | omit-null | `null` = attaches to the Message; int = attaches to that completed part |

Method: `to_state() -> ContinuationState`.

## Stream events

### StreamStartEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"start"` | — | `"start"` | always |
| `id` | string | no | `null` | omit-empty |
| `model` | string | no | `null` | omit-empty |
| `adaptations` | array of Adaptation | no | `[]` | omit-empty | MAP-13 (2026-09-14): what the wire got that differs from what was asked, known before the first byte and carried by the first event; the coalesced Response carries the same list |

### StreamDeltaEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"delta"` | — | `"delta"` | always |
| `delta` | object (Delta) | yes | — | always |

### StreamEndEvent

Exactly one per stream, final (MAP-3, mapping-rules.md).

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"end"` | — | `"end"` | always | |
| `finish_reason` | string (FinishReason) | no | `null` | omit-empty | closed vocabulary |
| `usage` | object (Usage) | no | `null` | omit-empty (also omitted when Usage serializes to `{}`) | |
| `provider_data` | object (opaque) | no | `null` | omit-empty | strict JSON object |

### StreamErrorEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"error"` | — | `"error"` | always |
| `error` | object (ErrorDetail) | yes | — | always |

### ErrorDetail

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `code` | string (ErrorCode) | yes | — | always | closed vocabulary |
| `message` | string | yes | — | omit-empty | empty allowed |
| `provider_code` | string | no | `null` | omit-empty | non-empty when present |
| `http_response` | object | no | `{}` | omit-empty | handshake diagnostics only: optional `request_id` (non-empty string), `retry_after` (finite nonnegative float seconds), `rate_limit_headers` (bounded lowercase name → string arrays); reject unknown keys; see [error diagnostics](../docs/error-diagnostics.md), amended 2026-09-19 |

## Tools

### FunctionTool

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"function"` | — | `"function"` | always | discriminator |
| `name` | string | yes | — | always | non-empty |
| `description` | string | no | `null` | omit-empty | on every provider wire too: absent (`null` or `""`) means no description key, never `null` (MAP-17) |
| `parameters` | object (opaque JSON Schema) | shape | `{"type": "object", "properties": {}}` | always (even `{}`) | strict JSON object, required; opaque payload — an explicit `{}` round-trips verbatim; absent on input deserializes to the default schema (INV-033); on Gemini it goes as `parameters` or `parametersJsonSchema` by MAP-16 |

### BuiltinTool

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"builtin"` | — | `"builtin"` | always | discriminator |
| `name` | string | yes | — | always | non-empty; canonical builtin names (`web_search`, `code_execution`, ...) mapped per adapter |
| `config` | object (opaque) | no | `null` | omit-empty | strict JSON object |

Deserialization dispatch: `"type": "builtin"` → BuiltinTool; anything else
(including absent `type`) → FunctionTool (INV-034).

**Chat dialect policy (2026-09-01).** The base Chat Completions wire
carries function/custom tools only, and unproven compat servers may
silently IGNORE unknown tool types (OpenRouter, verified live) — so the
openai_chat dialect RAISES on BuiltinTool by default (it previously
dropped them silently). The typed compat knob `builtin_tools` maps where
execution is proven: `"groq"` → `web_search` → `{"type":
"browser_search"}`, `code_execution` → `{"type": "code_interpreter"}`
(server-executed, live-captured 2026-09-01; the `executed_tools` trace
stays in provider_data per MAP-1). Named builtin forcing still raises on
the dialect; plain `mode="required"` flows through.

## Configuration

### ToolChoice

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `mode` | string (ToolChoiceMode) | no | `"auto"` | always (non-empty string) | closed vocabulary |
| `allowed` | array of string | no | `[]` | omit-empty | non-empty names; bare string coerced to 1-tuple (INV-020); must be ⊆ Request.tools names (INV-031) |
| `parallel` | boolean or null | no | `null` | omit-empty | tri-state: `null` = no preference |

`mode="none"` forbids `allowed`/`parallel` (INV-028).
Factory: `ToolChoice.from_tools(allowed, *, mode="auto", parallel=None)` —
accepts Tool objects or names.

**Kind-aware name resolution (2026-09-01).** `allowed` entries may name
tools of either kind; adapters resolve each name against `Request.tools`
(INV-031 guarantees presence, tool names are unique) and emit the
kind-correct wire form, or raise when the wire cannot express it:

- **openai (Responses)**: single name + `mode="required"` →
  `{"type": "function", "name"}` or the hosted-tool form
  `{"type": "web_search_preview"}` (live-captured 2026-09-01); any other
  allowlist (multi-name, or single with `mode="auto"`) →
  `{"type": "allowed_tools", "mode", "tools"}` — mixed kinds supported.
  A single allowed name with `mode="auto"` no longer forces the call.
- **anthropic**: single name + `mode="required"` →
  `{"type": "tool", "name"}` — works for server tools too
  (live-captured 2026-09-01; the API reference is silent). Allowlist
  covering ALL declared tools → plain `any`/`auto` (no restriction).
  Proper-subset allowlists are enforced by sending only the allowed tools,
  with a `client_side` adaptation (MAP-13, amended 2026-09-14).
- **gemini**: function-name allowlists ride `allowedFunctionNames` with
  mode `ANY` (`required`) or `VALIDATED` (`auto` — the doc-required mode;
  `allowedFunctionNames` is illegal under `AUTO`). Builtin names RAISE —
  `googleSearch`/`codeExecution` have no tool_choice form.
- **openai_chat dialect**: function forcing and the nested
  `allowed_tools` form; builtin names RAISE — the dialect wire has no
  hosted-tool tool_choice (offering builtins is a separate per-server
  policy — see BuiltinTool, chat dialect policy).
- **xAI** (MAP-8, live 2026-09-02; amended by MAP-13): `allowed` subsets
  are enforced by filtering the sent tools, recorded as `client_side` — api.x.ai
  accepts `allowed_tools` and ignores it (the excluded tool was called);
  a single name with `required` maps to the forced-function form, which
  held. A forced tool together with `response_format` RAISES (JSON text
  came back, no call).
- **Gemini `parallel=false`** is dropped with an adaptation (MAP-13): no
  wire knob; two calls came back with the preference set on 2.5 and 3.7.

These adaptations are refused under `adaptations="refuse"`.

### Reasoning

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `effort` | string (ReasoningEffort) | yes | — | always | closed vocabulary; the one dial (MAP-7 rule 2). Required since 2026-09-02: `Reasoning()` no longer means off. (amended 2026-10-10) A constructor given only `thinking_budget` fills `effort` from MAP-7 rule 3's table: the highest level whose budget is at or below the given one, `minimal` below 1024; the field is always present once built |
| `thinking_budget` | int | no | `null` | omit-empty | `> 0`; float-coerced (INV-007); a token cap on budget wires only (Anthropic manual class `budget_tokens`, floor 1024 server-side; Gemini `thinkingBudget`); dropped with a recorded adaptation where no budget knob exists; effort still carries the intent (MAP-13) |
| `summary` | string (ReasoningSummary) | no | `null` | omit-empty | closed vocabulary; visibility: `null` = provider default, `auto` = show the thinking where a knob exists (OpenAI `summary: auto`, Gemini `includeThoughts`, Anthropic `thinking.display: "summarized"`, MAP-7 rule 7 amended 2026-11-07; satisfied silently where thinking is always shown), `concise`/`detailed` = OpenAI detail levels, substituted to `auto` with an adaptation elsewhere (MAP-13) |

`effort="off"` forbids `thinking_budget` and `summary` (INV-026). Tri-state at
the Config level: `reasoning` absent = the model decides (every
provider's default); `Reasoning(effort="off")` = explicitly off (MAP-5:
the native disable where supported; MAP-13 records a substitution to the
lowest effort where disabling is impossible, or a drop where no dial exists;
strict mode refuses those adaptations). Property: `is_off`.

`total_budget` was removed 2026-09-02 (MAP-7 rule 6): `Config.max_tokens`
is the ceiling. On Anthropic's manual class the adapter adds the thinking
budget to it (the wire's `max_tokens` includes thinking); on the adaptive
class `max_tokens` is the total — provider semantics.

**Per-provider mapping (MAP-7, receipted 2026-09-02).** OpenAI: `reasoning.effort`
verbatim (`off` → `none`). Anthropic adaptive class (Sonnet/Opus 4.6+,
Sonnet 5, Opus 5, Fable, Mythos): `thinking: {type: adaptive}` +
`output_config.effort` (`minimal` clamps to `low` with an adaptation). Anthropic manual class (4.5 and
earlier): `thinking: {type: enabled, budget_tokens}` from the shared
grading table (minimal 1024 · low 2048 · medium 8192 · high 16384 · xhigh
24576 · max 32768) unless `thinking_budget` is given. Gemini 2.5: the same
table into `thinkingBudget` (`off` → 0). Gemini 3.x: `thinkingLevel`
verbatim for minimal/low/medium/high; `xhigh`/`max` clamp to `high`, and
`off` substitutes the lowest supported effort (no honoured off switch),
with adaptations. xAI: `reasoning_effort` verbatim; `off` substitutes the
lowest effort with an adaptation. Groq/compat: per `thinking_format`; the `groq` preset adds
`reasoning_format: "parsed"` so a `<think>` block never leaks into text.
Model classes are detected by name (a stated, rotting table; the server
400s loudly when wrong; `extensions` overrides).

### CacheConfig

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `mode` | string (CacheMode) | no | `"auto"` | always | closed vocabulary |
| `retention` | string (CacheRetention) | no | `null` | omit-empty | closed vocabulary. `long`: Anthropic `ttl: 1h`; OpenAI every class `prompt_cache_retention: 24h` (5.6+ amended 2026-09-02, review probe 2); Gemini drops this request knob with an adaptation (lifetime belongs to the stored object, MAP-13) |
| `key` | string | no | `null` | omit-empty | |
| `prefix_until_index` | int | no | `null` | omit-empty | `>= 0`; float-coerced; index of the last message of the reusable prefix, clamped to the last message; mutually exclusive with `prefix` |
| `prefix` | string (CachePrefix) | no | `null` | omit-empty | closed vocabulary: `stable` = the end of system + tools, `history` = the end of the last message; mutually exclusive with `prefix_until_index` (MAP-6 A2) |
| `resource` | string | no | `null` | omit-empty | non-empty; a `CacheInfo.id` (opaque, provider-owned format) naming a stored cache object to reference; providers without the resource tier RAISE (MAP-6) |

`mode="off"` forbids `retention`, `key`, `prefix`, `prefix_until_index`, and `resource` (INV-027, widened 2026-09-01: an explicit off carries no other intent).

**Prefix breakpoint mapping (2026-09-01).** `prefix_until_index` marks
the end of the reusable prefix and rides on the last block of that
message: Anthropic `cache_control: {"type": "ephemeral"}` on any block;
OpenAI Responses and the openai_chat dialect `prompt_cache_breakpoint:
{"mode": "explicit"}` on a TEXT block only (gpt-5.6+, live-captured
2026-09-01; pre-5.6 models reject with HTTP 400 — the loud failure is the
contract). On OpenAI, a prefix message that is assistant/tool or does not
end with text moves the boundary to the nearest earlier eligible message,
or drops it if none exists, with an adaptation (MAP-13; strict mode refuses).
The mapping is gated
on the compat policy's `cache_control` (`"openai"`), like
`prompt_cache_key`; compat servers declaring `"none"` get nothing. Gemini
has no in-request breakpoint (see changes/2026-09-01-provider-refresh.md
§6 for the cache-tier picture).

### Config

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `max_tokens` | int | no | `null` | omit-empty | `> 0`; float-coerced (INV-007) |
| `temperature` | float | no | `null` | omit-empty | in `[0, 2]` (the canonical range, 2026-09-14: OpenAI's and Gemini's); int-coerced (INV-008). A wire whose ceiling is 1 (Anthropic) CLAMPS a value above it to 1.0 and records it (MAP-13) — never rescales: both scales default to 1.0 and 0–1 is the same cool half |
| `top_p` | float | no | `null` | omit-empty | in `[0, 1]`; int-coerced |
| `top_k` | int | no | `null` | omit-empty | `> 0`; float-coerced. Anthropic `top_k`, Gemini `topK`; the OpenAI wires have no field and DROP it with a record (MAP-13) |
| `stop` | array of string | no | `[]` | omit-empty | non-empty strings; bare string coerced to 1-tuple (INV-020) |
| `response_format` | object (opaque) | no | `null` | omit-empty | strict JSON object; exactly two shapes (INV-050): `{"type": "json_object"}` or `{"type": "json_schema", "schema", "name"?, "strict"?}`. Mapping (MAP-8): OpenAI Responses `text.format` (`name` defaults to `response`); chat dialect/xAI/Groq `response_format.json_schema`; Anthropic `output_config.format` (`json_object` RAISES: no any-JSON mode; `strict` satisfied, `name` dropped as a label); Gemini `responseMimeType` + `responseJsonSchema`/`responseSchema` (MAP-16) |
| `tool_choice` | object (ToolChoice) | no | `null` | omit-empty | |
| `reasoning` | object (Reasoning) | no | `null` | omit-empty | |
| `cache` | object (CacheConfig) | no | `null` | omit-empty | |
| `seed` | int | no | `null` | omit-empty EXCEPT `0` (0 is a seed) | float-coerced; best-effort sampling determinism. Promoted from extensions 2026-09-14 (MAP-13 audit §3f). openai_chat dialect and every OpenAI-compatible preset `seed`; Gemini `generationConfig.seed`; OpenAI Responses and Anthropic have no field and DROP it with a record |
| `frequency_penalty` | float | no | `null` | omit-empty EXCEPT `0` (0.0 is "explicitly none") | in `[-2, 2]`; int-coerced. openai_chat dialect `frequency_penalty`; Gemini `generationConfig.frequencyPenalty`; OpenAI Responses and Anthropic DROP with a record |
| `presence_penalty` | float | no | `null` | omit-empty EXCEPT `0` | in `[-2, 2]`; int-coerced. openai_chat dialect `presence_penalty`; Gemini `generationConfig.presencePenalty`; OpenAI Responses and Anthropic DROP with a record |
| `service_tier` | string | no | `null` | omit-empty | non-empty; OPEN namespace — the tier concept is canonical, the value vocabulary provider-owned (OpenAI `default`/`flex`/`priority`/`auto`; Anthropic `auto`/`standard_only`; Gemini `unspecified`/`standard`/`flex`/`priority` → top-level `serviceTier`, echoed in `usageMetadata.serviceTier`, live-captured 2026-09-01). A wire without the field DROPS it with a record (MAP-13) |
| `user_id` | string | no | `null` | omit-empty | non-empty; opaque end-user identifier for abuse attribution — OpenAI `safety_identifier`, openai_chat dialect `user`, Anthropic `metadata.user_id`; Gemini has no field and DROPS it with a record (MAP-13, 2026-09-14; was a raise) |
| `store` | bool | no | `null` | omit-empty EXCEPT `false` (false is the opt-out, data not emptiness) | provider-side response storage opt-in/out — OpenAI and Gemini `store` verbatim; Anthropic has no stored-response object: `false` is SATISFIED by construction and `true` is DROPPED, both recorded (MAP-13, 2026-09-14; was a raise) |
| `logprobs` | int | no | `null` | omit-empty EXCEPT `0` (0 is data: chosen tokens only) | `>= 0`; float-coerced; `null` = do not request, `0` = chosen-token logprobs only, `n > 0` = also top-n alternatives per position. OpenAI Responses → `top_logprobs` + `include: ["message.output_text.logprobs"]`; openai_chat dialect → `logprobs: true` (+ `top_logprobs` when `n > 0`); Gemini → `responseLogprobs` (+ `logprobs` when `n > 0`, doc-based — every currently served model rejects it live); Anthropic and xAI (grok-4.20+ silently ignore the field — docs.x.ai, live 2026-09-01) have no logprobs and DROP the request with a record; `Response.logprobs` is then absent (MAP-13, 2026-09-14; was a raise). Provider caps (currently 0–20) are provider-owned, not encoded |
| `probabilities` | string (ProbabilityPolicy) | no | `null` | omit-empty | `null` = off. `off`: spend nothing extra; `if_available`: a wire that cannot measure a distribution over declared keys records `dropped`; `required`: such a wire refuses before sending (`UnsupportedFeatureError`, `feature="config.probabilities"`). Only meaningful with a `json_schema` `response_format` that declares judgments with declared keys (MAP-14); a bounding box has none, so a request whose judgments are all boxes records and refuses nothing (2026-10-15). Added 2026-09-17 |
| `extensions` | object (opaque) | no | `null` | omit-empty | strict JSON object; `{}` normalized to `null` (INV-004) |

An all-default `Config` serializes to `{}` and is omitted from the enclosing
Request entirely. On read, a present non-object `tool_choice`/`reasoning`/
`cache` is malformed canonical JSON and raises `TypeError` (INV-042).

## Request / Response

### Request

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `model` | string | yes | — | always | non-empty |
| `messages` | array of Message | yes | — | always | non-empty; bare Message coerced to 1-tuple (INV-020) |
| `system` | string OR array of prompt Part | no | `null` | omit-empty | non-empty string; no protocol parts (INV-024); strings/parts normalized (INV-021) |
| `tools` | array of Tool | no | `[]` | omit-empty | unique names (INV-030) |
| `config` | object (Config) | no | `Config()` | omit-empty (when `{}`) | tool_choice.allowed ⊆ tool names (INV-031) |

### Usage

Every counter means the same thing on every provider (MAP-19,
`docs/mapping-rules.md`; ratified 2026-11-01,
`changes/2026-10-31-usage-one-meaning.md`). Counters are `int | null`;
`null` means "not reported", distinct from a reported `0`. `Usage()`
serializes to `{}` and is omitted by enclosing serializers.

| Field | JSON type | Req | Default | Omission | Meaning |
|---|---|---|---|---|---|
| `input_tokens` | int | no | `null` | omit-empty | every token the model read for this response: the prompt, the parts of it read from or written to the prompt cache, and tokens the provider added for its own tools. `>= 0`; float-coerced |
| `output_tokens` | int | no | `null` | omit-empty | every token the model generated: text, tool calls, audio, and reasoning (shown or hidden). `>= 0` |
| `total_tokens` | int | no | `null` (computed: INV-029) | omit-empty | `input_tokens + output_tokens`. `>= 0` |
| `cache_read_tokens` | int | no | `null` | omit-empty | the part of `input_tokens` read from the prompt cache. `>= 0` |
| `cache_write_tokens` | int | no | `null` | omit-empty | the part of `input_tokens` written to the prompt cache (Anthropic `cache_creation_input_tokens`; OpenAI `input_tokens_details.cache_write_tokens` / chat `prompt_tokens_details.cache_write_tokens`). `>= 0` |
| `reasoning_tokens` | int | no | `null` | omit-empty | the part of `output_tokens` spent reasoning; only when the provider reports an exact count. `>= 0` |
| `input_audio_tokens` | int | no | `null` | omit-empty | the part of `input_tokens` that is audio (OpenAI `*_tokens_details.audio_tokens`; Gemini `AUDIO` modality entries). `>= 0` |
| `output_audio_tokens` | int | no | `null` | omit-empty | the part of `output_tokens` that is audio. `>= 0` |

**Parts within wholes (INV-029).** `cache_read_tokens + cache_write_tokens`
and `input_audio_tokens` never exceed `input_tokens`; `reasoning_tokens` and
`output_audio_tokens` never exceed `output_tokens`; an explicit
`total_tokens` equals `input_tokens + output_tokens` when both are present.
Construction refuses a value that breaks one; relations are checked only
between present counters. The billing buckets follow: uncached input is
`input_tokens - cache_read_tokens - cache_write_tokens`.

**Exact or absent.** An adapter fills each counter with the provider's own
count or an exact sum of the provider's counts (MAP-19). A counter whose
parts the provider did not all report is absent, never a partial sum. When
the provider's numbers contradict the declared rule (a part larger than its
whole, or a provider total that is not input + output), the adapter
withholds the affected whole: `input_tokens` and/or `output_tokens` are
absent and the provider's total stays. The provider's own numbers are always
in `Response.provider_data`, verbatim; that is what a bill reconciles
against.

**Changed in 2.0.** Until 2026-10-31 the counters were each provider's own
(`changes/2026-09-02-usage-semantics.md`, superseded): `input_tokens`
excluded cached tokens on Anthropic and `output_tokens` excluded reasoning on
Gemini and xAI, so the same field meant different things. Records written
under that rule are not valid 2.0 Usage when they break INV-029 (a 1.x
Anthropic record whose cache counters exceed its input is refused, with a
message naming this change); one that happens to satisfy it reads with the
new meaning. Stated trade-off: an old record that satisfies INV-029 is not
detectable as old.

### Response

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `id` | string | yes (positional, nullable) | — | omit-empty | non-empty when present |
| `model` | string | yes | — | always | non-empty |
| `message` | object (Message) | yes | — | always | role MUST be `assistant`; never empty (MAP-2) |
| `finish_reason` | string (FinishReason) | yes | — | always | closed vocabulary |
| `usage` | object (Usage) | yes | — | omit-empty (when `{}`) | |
| `logprobs` | array of TokenLogprob | no | `null` | omit-empty | `null` = provider did not report, or local editing removed all usable scores (`logprobs_complete=false`); never `[]` on parse |
| `logprobs_complete` | bool | no | `true` | omit when true; emit false | false means local editing left retained text without corresponding original scores; true does not promise that the provider supplied scores |
| `provider_data` | object (opaque) | no | `null` | never by default (`response_to_dict` emits it only with `include_provider_data=True`; the vet protocol serializes WITHOUT it, surfacing only the `_lm15_unmapped` canary) | strict JSON object |
| `adaptations` | array of Adaptation | no | `[]` | omit-empty | MAP-13 (2026-09-14): what the wire got that differs from what was asked — a dropped hint, a clamped dial, a client-side stop, a defaulted required field. Empty when the request went out as written. Data, never printed; under `adaptations="silent"` always empty |

### Adaptation

One record of MAP-13 (`docs/mapping-rules.md`): the wire got something
other than what was asked, and this says what.  Produced by request
building; `plan(request)` returns the list with no network.  Translations
(the adapter's ordinary job) are never recorded.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `field` | string | yes | — | always | the config path: `config.seed`, `config.reasoning.summary`, `config.tool_choice.allowed`, `config.max_tokens`, `label` |
| `action` | string (AdaptationAction) | yes | — | always | closed vocabulary |
| `reason` | string | yes | — | always | one sentence naming the provider fact; the adapter's own wording — never pinned by a case (ports word their own) |
| `asked` | any JSON | no | `null` | omit-empty | what the caller set; absent for `defaulted` |
| `applied` | any JSON | no | `null` | omit-empty | what went to the wire; absent for `dropped` and `satisfied` |

`logprobs` is decoding telemetry — the same category as `usage` and
`finish_reason`, never re-sent in history. Per-block provider lists
(OpenAI Responses attaches them per `output_text` block) concatenate in
document order; the block boundary survives in the stream
(`TextDelta.part_index`) and in `provider_data`, not here.

Convenience: `.text` (text + citation/thinking treated as metadata),
`.tool_calls`, `.citations`, `.parse_json(default=...)`, `.json`.
(amended 2026-10-10) When the answer is a `DataPart` and the message holds
no `TextPart`, `.text` is that part's value as compact canonical JSON (the
rendering of changes/2026-09-19-jev-state.md D3), so `.text`,
`.parse_json()` and `.json` read a structured answer whichever form the
wire gave it (MAP-14 answers a schema with a judgment property as a
`DataPart`). `.data` is unchanged: the `DataPart`'s value, else `.json`.

#### Scores after a client-side stop

Ratified 2026-09-15; see `changes/2026-09-15-stop-filter-score-preservation.md`.
Keep original scores for whole tokens entirely before the stop. If the stop
cuts inside a token, preserve the visible text prefix but omit that token's
score and set `logprobs_complete=false`. Never invent a score for shortened
text. Use token bytes for alignment, or token spellings only when their UTF-8
bytes exactly reconstruct the original text. If alignment cannot be established,
omit scores for the shortened event and mark coverage incomplete. Unmatched
stops preserve original events and their fields. False survives canonical JSON
serialization even with no scores. Response-to-events conversion carries the
flag on the first text delta; without a TextPart it refuses rather than losing
false. This adds no score requirement for providers that report none.

### TokenLogprob

The chosen token at one decoding step, with ranked alternatives. Two flat
types instead of one recursive type: the wire never nests alternatives
inside alternatives, and the type system says so.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `token` | string | yes | — | always (even `""`) | |
| `logprob` | float | yes | — | always (even `0.0`) | float-coerced (int input accepted) |
| `bytes` | array of int | no | `null` | omit-empty | token UTF-8 bytes when reported (OpenAI); each `>= 0` |
| `token_id` | int | no | `null` | omit-empty | vocabulary id when reported (Gemini) |
| `top` | array of TopLogprob | no | `[]` | omit-empty | provider-reported ranked list, descending logprob |

No guarantee the chosen token appears in `top`. Providers also differ on
whether the requested alternative count includes the chosen token (Gemini
documents that it does; OpenAI counts alternatives only) — the reported
list is preserved as-is, never adjusted.

### TopLogprob

One scored alternative token at a decoding step — `TokenLogprob` without
the nested `top`.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `token` | string | yes | — | always (even `""`) | |
| `logprob` | float | yes | — | always (even `0.0`) | float-coerced |
| `bytes` | array of int | no | `null` | omit-empty | each `>= 0` |
| `token_id` | int | no | `null` | omit-empty | |

## Other endpoints

### FileUploadRequest

Files are an ACCOUNT-scoped resource on every provider — there is no
`model` field. OpenAI's `purpose` storage classification is NOT part of
the portable surface: the reference defaults to `user_data`, sets
`batch` itself for batch inputs, and honors `extensions["purpose"]`.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `filename` | string | yes | — | always | non-empty |
| `bytes_data` | string (base64 on the wire; raw bytes in memory) | one-of | `null` | omit-empty | non-empty; bytearray coerced to bytes |
| `media_type` | string | no | `"application/octet-stream"` | always (truthy) | non-empty |
| `extensions` | object | no | `null` | omit-empty | `{}` → `null` |
| `path` | string (local path) | one-of | `null` | omit-empty | str coerced to Path (INV-009); lazy read; serialized as a plain string per the media-part precedent (meaningful only where the filesystem is shared) |

Exactly one of `bytes_data`/`path` (INV-011 family).

### FileInfo

The snapshot of one provider-side stored file; replaces the former
`FileUploadResponse` and is returned by upload, get, and list. `id` is
the canonical reference to place in a media Part's `file_id`: OpenAI
and Anthropic file ids verbatim; Gemini the file URI VERBATIM (model
requests address files by URI, not resource name — verified live
2026-08-31; adapters derive the REST resource from the URI).

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `id` | string | yes | — | always | non-empty; provider reference verbatim |
| `filename` | string | no | `null` | omit-empty | non-empty when present |
| `media_type` | string | no | `null` | omit-empty | OpenAI reports no MIME type → `null` |
| `size_bytes` | int | no | `null` | omit-empty | `>= 0`; Gemini's int64-as-string normalized |
| `created_at` | string | no | `null` | omit-empty | ISO-8601 UTC `YYYY-MM-DDTHH:MM:SSZ`, normalized from epoch/ISO forms |
| `expires_at` | string | no | `null` | omit-empty | same normalization; Gemini always (~48h), OpenAI on some purposes, Anthropic when set |
| `readiness` | string (FileReadiness) | no | `"ready"` | always (truthy) | closed vocabulary |
| `downloadable` | bool | no | `null` | omit-empty EXCEPT `false` (false is data, not emptiness) | tri-state: provider-stated capability or `null` when unreported. Anthropic states it (`downloadable`); Gemini derives it: `source: UPLOADED` → `false` (input-only files), else `null` — changes/2026-08-31-files-lifecycle.md, made spec text 2026-09-02 |
| `provider_data` | object (opaque) | no | `null` | omit-empty | raw file object verbatim |

Convenience: `.ready` (`readiness == "ready"`).

### FilePage

One page of stored files. Listing is a CORE operation (the provider is
the system of record; a lost id is recovered by listing). `next_cursor`
is provider-issued and opaque (OpenAI `last_id` when `has_more`;
Anthropic `next_page` token; Gemini `nextPageToken`); pass it back to
`file_list`, `null` means the listing is complete.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `items` | array of FileInfo | no | `[]` | omit-empty | |
| `next_cursor` | string | no | `null` | omit-empty | non-empty when present; opaque |

### CacheInfo

A snapshot of one provider-side stored cache object — the resource tier
of MAP-6 (changes/2026-09-01-caching-design.md). A stored cache belongs
to one model on every provider that has the tier (a KV state is
model-specific by nature), so `model` is required. Nothing in this table
names a provider: id formats, TTL spellings, and what the wire does with
`CacheConfig.resource` are adapter concerns.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `id` | string | yes | — | always | non-empty; the provider's reference verbatim; place it in `CacheConfig.resource` |
| `model` | string | yes | — | always | non-empty; the model the object was created for |
| `tokens` | int | no | `null` | omit-empty | `>= 0`; stored token count when reported (storage cost = tokens × hours × rate) |
| `created_at` | string | no | `null` | omit-empty | ISO-8601 UTC `YYYY-MM-DDTHH:MM:SSZ`, normalized |
| `expires_at` | string | no | `null` | omit-empty | same normalization |
| `label` | string | no | `null` | omit-empty | non-empty when present |
| `provider_data` | object (opaque) | no | `null` | omit-empty | raw object verbatim |

Created by `cache_create(prefix: Request, ttl_seconds=None, label=None)`;
the prefix's `model`, `system`, `tools`, and `messages` form the object; a
non-default `config` on the prefix RAISES. Verbs: `cache_get(id)`,
`cache_list(limit, cursor)`, `cache_delete(id)`,
`cache_update(id, ttl_seconds)`. Support is declared by
`EndpointSupport.caches`; adapters without it RAISE on every verb.

### CachePage

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `items` | array of CacheInfo | no | `[]` | omit-empty | |
| `next_cursor` | string | no | `null` | omit-empty | non-empty when present; opaque |

### CachedPrefix

The ergonomic over the resource tier: `cached = lm.cache(prefix)`, then
`cached.request(messages)` (Python sugar: `cached + messages`). On
providers with the resource tier `lm.cache` creates the object; on
marker and automatic providers it is pure. The built Request and its
wire bytes are what the contract pins; the sugar is per-language.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `prefix` | object (Request) | yes | — | always | `config` must be default (a cached object has no generation settings) |
| `resource` | object (CacheInfo) | no | `null` | omit-empty | when present, `resource.model == prefix.model` |
| `provider` | string | no | `null` | omit-empty | optional canonical router destination; non-empty, no whitespace/colon/slash; underscore input aliases normalize to hyphens (2026-09-20 source repair, see change entry) |

`prefix.model` and `resource.model` remain wire model identifiers. A router-created
CachedPrefix retains its resolved provider separately, including router-local
declarations. When `provider` is present, a suffix request uses
`provider:prefix.model`; otherwise it keeps the previous bare-model behavior.
A Request suffix may name the wire model or the identical qualified destination,
not another provider. This metadata survives canonical serialization; it contains
no credentials, endpoint or account binding. Reuse requires the same router
configuration/account. Direct bare-model cache helpers do not invent a route.
The addition and its review status are recorded in
`changes/2026-09-20-source-parity-repairs.md`.

`request(messages, config=None)` appends `messages` (a string → one user
message, a Message, a sequence, or a Request with the same model and no
system/tools) and sets `config.cache =
CacheConfig(prefix_until_index=len(prefix.messages) - 1, resource=resource.id)`;
a `config` that already carries `cache` RAISES. Convenience: `id`,
`expires_at`, `cache_config()`.

### BatchRequest

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `model` | string | no | `null` → inferred from `requests[0].model` (INV-032) | always after inference | routing convenience only |
| `requests` | array of Request | yes | `[]` (but empty rejected) | always | non-empty |
| `label` | string | no | `null` | omit-empty | non-empty when present; providers without a wire label field REJECT labeled submits (no silent drop) |
| `extensions` | object (opaque) | no | `null` | omit-empty | |

### BatchJobInfo

The ticket: a snapshot of one provider-side batch job. `id` is a plain
string — store it anywhere; enumerability (`batch_list`) is the recovery
path for a lost id, never client-side care.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `id` | string | yes | — | always | non-empty; the provider's job identifier verbatim |
| `status` | string (BatchStatus) | yes | — | always | closed vocabulary |
| `label` | string | no | `null` | omit-empty | non-empty when present |
| `created_at` | string | no | `null` | omit-empty | ISO-8601 UTC `YYYY-MM-DDTHH:MM:SSZ`, normalized from the provider's epoch/ISO form |
| `provider_data` | object (opaque) | no | `null` | omit-empty | raw job object verbatim |

### BatchEntry

The fate of one request, in submission order. Partial failure is a
first-class outcome: a `completed` job may mix `succeeded` and `errored`
entries. Implementations re-sort provider results so entry order always
equals submission order (providers return results out of order —
observed live, Anthropic, 2026-08-31).

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `index` | int | yes | — | always | non-negative; submission position |
| `outcome` | string (BatchOutcome) | yes | — | always | closed vocabulary |
| `response` | object (Response) | outcome-dependent | `null` | omit-empty | required iff `outcome="succeeded"`; parsed by the frozen chat response mapping |
| `error` | object (ErrorDetail) | outcome-dependent | `null` | omit-empty | required iff `outcome="errored"`; `cancelled`/`expired` carry neither |

### ImageGenerationRequest

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `model` | string | yes | — | always | non-empty |
| `prompt` | string | yes | — | always | non-empty |
| `size` | string | no | `null` | omit-empty | non-empty when present; provider's own sizing vocabulary (OpenAI pixels, Gemini aspect ratios); raises where no wire slot exists (xAI) |
| `images` | array of ImagePart | no | `()` | omit-empty | input images for edits; any Part addressing mode; adapters route to the provider's edit door and raise where none exists |
| `extensions` | object (opaque) | no | `null` | omit-empty | |

### ImageGenerationResponse

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `images` | array of ImagePart | yes | — | always | non-empty; `media_type` from the wire, never assumed |
| `text` | string | no | `null` | omit-empty | narration returned next to images (Gemini); never fabricated |
| `id` | string | no | `null` | omit-empty | non-empty when present |
| `model` | string | no | `null` | omit-empty | non-empty when present |
| `usage` | object (Usage) | no | `Usage()` | omit-empty | |
| `provider_data` | object (opaque) | no | `null` | omit-empty | |

### SpeechGenerationRequest

Renamed from `AudioGenerationRequest` (2026-09-01): both wires that
implement the endpoint sell text-to-speech and nothing more; "audio
generation" promised music and sound effects no wire offers.  Omitted
`voice`/`format` mean the SERVER's defaults — the reference
implementation injects none of its own.  `format` raises on providers
whose wire has no slot for it (Gemini: always PCM).

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `model` | string | yes | — | always | non-empty |
| `prompt` | string | yes | — | always | non-empty |
| `voice` | string | no | `null` | omit-empty | non-empty when present; provider's own voice vocabulary |
| `format` | string | no | `null` | omit-empty | non-empty when present; raises where no wire slot exists |
| `extensions` | object (opaque) | no | `null` | omit-empty | |

### SpeechGenerationResponse

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `audio` | object (AudioPart) | yes | — | always | `media_type` from the wire verbatim, including parameterized MIME (`audio/L16;codec=pcm;rate=24000`) |
| `id` | string | no | `null` | omit-empty | |
| `model` | string | no | `null` | omit-empty | |
| `usage` | object (Usage) | no | `Usage()` | omit-empty | |
| `provider_data` | object (opaque) | no | `null` | omit-empty | |

### VideoGenerationRequest

Video is job-shaped on every wire that sells it (Sora, Veo,
grok-imagine): submission returns a ticket (`VideoJobInfo`), not bytes.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `model` | string | yes | — | always | non-empty |
| `prompt` | string | yes | — | always | non-empty |
| `seconds` | int | no | `null` | omit-empty | `> 0`; maps Sora `seconds` (string enum) and Veo `durationSeconds`; raises where no wire slot exists (xAI) |
| `images` | array of ImagePart | no | `()` | omit-empty | input frames (image-to-video); raises until the provider mapping is live-receipted |
| `extensions` | object (opaque) | no | `null` | omit-empty | |

### VideoJobInfo

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `id` | string | yes | — | always | non-empty; the ticket (on xAI the only copy — no list endpoint) |
| `status` | string (VideoStatus) | yes | — | always | closed vocabulary: `queued`/`running`/`completed`/`failed`/`cancelled`; provider wire words stay in provider_data |
| `progress` | int | no | `null` | omit-empty | 0–100 when the provider reports one |
| `created_at` | string | no | `null` | omit-empty | ISO-8601 UTC normalized |
| `model` | string | no | `null` | omit-empty | |
| `provider_data` | object (opaque) | no | `null` | omit-empty | verbatim job state |

The result of a completed job is a `VideoPart` in the provider's own
delivery mode: bytes for Sora (content endpoint) and Veo (the file URI
is key-bound — 403 without the header, verified live), a public URL for
xAI.

## Audio / Live (realtime)

### AudioFormat

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `encoding` | string (AudioEncoding) | yes | — | always | closed vocabulary |
| `sample_rate` | int | yes | — | always | `> 0`; float-coerced |
| `channels` | int | no | `1` | always (truthy int) | `> 0`; float-coerced |

### LiveConfig

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `model` | string | yes | — | always | non-empty |
| `system` | string OR array of prompt Part | no | `null` | omit-empty | as Request.system |
| `tools` | array of Tool | no | `[]` | omit-empty | unique names |
| `voice` | string | no | `null` | omit-empty | non-empty when present |
| `input_format` | object (AudioFormat) | no | `null` | omit-empty | |
| `output_format` | object (AudioFormat) | no | `null` | omit-empty | |
| `extensions` | object (opaque) | no | `null` | omit-empty | |

### LiveClientTurnEvent

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"turn"` | — | `"turn"` | always | |
| `parts` | array of prompt Part | yes | — | always | non-empty; no protocol parts; bare Part coerced |
| `turn_complete` | boolean | no | `true` | always (even `false`) | exactly bool |

### LiveClientAudioEvent

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"audio"` | — | `"audio"` | always | |
| `data` | string | yes | — | always | non-empty valid base64 |
| `media_type` | string | no | `"audio/pcm;rate=16000"` | always | must start with `audio/` |

### LiveClientImageEvent

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"image"` | — | `"image"` | always | |
| `data` | string | yes | — | always | non-empty valid base64 |
| `media_type` | string | no | `"image/jpeg"` | always | must start with `image/` |

### LiveClientTextEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"text"` | — | `"text"` | always |
| `text` | string | yes | — | always (even `""`) |

### LiveClientToolResultEvent

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"tool_result"` | — | `"tool_result"` | always | |
| `id` | string | yes | — | always | non-empty |
| `content` | array of Part | yes | — | always | non-empty; presentational parts only (as ToolResultPart) |

### LiveClientInterruptEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"interrupt"` | — | `"interrupt"` | always |

### LiveClientEndAudioEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"end_audio"` | — | `"end_audio"` | always |

### LiveServerAudioEvent

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"audio"` | — | `"audio"` | always | |
| `data` | string | yes | — | always | non-empty valid base64 |
| `media_type` | string | no | `null` | omit-empty | starts with `audio/` when present |

### LiveServerTextEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"text"` | — | `"text"` | always |
| `text` | string | yes | — | always (even `""`) |

### LiveServerToolCallEvent

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"tool_call"` | — | `"tool_call"` | always | |
| `id` | string | yes | — | always | non-empty |
| `name` | string | yes | — | always | non-empty |
| `input` | object (opaque) | yes | — | always (even `{}`) | strict JSON object |

### LiveServerToolCallDeltaEvent

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string `"tool_call_delta"` | — | `"tool_call_delta"` | always | |
| `input_delta` | string | yes | — | omit-empty | empty allowed |
| `id` | string | no | `null` | omit-empty | non-empty when present |
| `name` | string | no | `null` | omit-empty | non-empty when present |

### LiveServerInterruptedEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"interrupted"` | — | `"interrupted"` | always |

### LiveServerTurnEndEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"turn_end"` | — | `"turn_end"` | always |
| `usage` | object (Usage) | yes | — | omit-empty (when `{}`) |

### LiveServerUsageEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"usage"` | — | `"usage"` | always |
| `usage` | object (Usage) | yes | — | omit-empty (when `{}`) |

Billed usage for a response that did not end the turn (added 2026-09-02,
independent review §4 item 6): OpenAI Realtime emits it for a
function-call `response.done` (the turn stays open; pinned 75 tokens in
`openai.live_tools`) and, before `interrupted`, for a cancelled
`response.done` (pinned 143 in `openai.live_interrupt`); Gemini emits it
when a non-`turnComplete` frame carries `usageMetadata` (a rule, no
pinned frame does today). Never a turn boundary: dispatch loops that
break on `turn_end`/`interrupted`/`error` ignore it. A session's bill is
the sum over every `usage` and `turn_end` event.

**A turn, as every implementation materializes it** (LIVE-1, LIVE-2;
`changes/2026-09-11-job-handles-live-turns-profiles.md`, pending): the
turn's iterator ends after `turn_end` / `interrupted` / `error`; a
`tool_call` is yielded mid-turn and does not end iteration, but the
materialized `Turn` returns at it (`ended_by = tool_call`) because the
caller must answer. `Turn.usage` is the field-wise sum of every `usage`
and `turn_end` the turn saw, absent-on-either-side stays absent
(INV-029); a tool-call response's `usage` lands on the continuation turn
it opens, a cancelled response's on the interrupted turn.

### LiveServerErrorEvent

| Field | JSON type | Req | Default | Omission |
|---|---|---|---|---|
| `type` | string `"error"` | — | `"error"` | always |
| `error` | object (ErrorDetail) | yes | — | always |

## Model metadata

Optional, advisory metadata a catalog supplies (lm15 names no catalog and
ships no prices; `lm15-python/docs/model-hydration.md` is the hydration
protocol). It never changes what a request builds. Normative from
2026-10-31; before, these tables lived in that document only.

### ModelInfo

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `id` | string | yes | — | always | non-empty |
| `provider` | string | yes | — | always | non-empty |
| `api_family` | string | yes | — | always | non-empty |
| `aliases` | array of string | no | `[]` | omit-empty | non-empty strings |
| `origin` | object (ModelOrigin) | no | `{"type": "provider"}` | omitted at the default | |
| `inference` | object (InferenceModelInfo) | no | `null` | omit-empty | |
| `compat` | — | no | `null` | never | runtime-only configuration; never serialized, always reads as `null` |
| `extensions` | object (opaque) | no | `null` | omit-empty | strict JSON object |

### ModelOrigin

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `type` | string | no | `"provider"` | always | non-empty (`provider`, `fine-tune`, `distillation`, …) |
| `id` | string | no | `null` | omit-empty | non-empty when present |
| `base_model` | string | no | `null` | omit-empty | non-empty when present |
| `provider_data` | object (opaque) | no | `null` | omit-empty | strict JSON object |

### InferenceModelInfo

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `input_modalities` | array of string | no | `["text"]` | always | non-empty strings |
| `output_modalities` | array of string | no | `["text"]` | always | non-empty strings |
| `context_window` | int | no | `null` | omit-empty | `> 0` |
| `max_output_tokens` | int | no | `null` | omit-empty | `> 0` |
| `supports_reasoning` | bool | no | `false` | omit-default | |
| `reasoning_efforts` | array of string | no | `[]` | omit-empty | non-empty strings |
| `pricing` | object (InferencePricing) | no | `null` | omit-empty | |
| `extensions` | object (opaque) | no | `null` | omit-empty | strict JSON object |

### InferencePricing

List prices per million tokens of each billing bucket of a call (Usage,
"Parts within wholes"): uncached input, cache reads, cache writes, output
(reasoning included).

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `input_per_million` | float | no | `null` | omit-empty | `>= 0`; the uncached-input rate |
| `output_per_million` | float | no | `null` | omit-empty | `>= 0` |
| `cache_read_per_million` | float | no | `null` | omit-empty | `>= 0` |
| `cache_write_per_million` | float | no | `null` | omit-empty | `>= 0` |
| `currency` | string | no | `"USD"` | always | non-empty |
| `dimensions` | object (opaque) | no | `null` | omit-empty | strict JSON object; catalog data `estimate` does not read |
| `tiers` | array of PricingTier | no | `[]` | omit-empty | strictly ascending `above_input_tokens` (INV-057) |

**An absent rate is unknown.** Never zero, and never the input rate: a
catalog that knows a bucket costs the same as plain input (no cache-write
surcharge, no cache-read discount) states that rate.

**`estimate(usage)` — exact or unknown (normative, 2026-10-31).** Every SDK
exposes it under its own idiom (Python `pricing.estimate(usage) -> float |
None`, TypeScript `InferencePricing.estimate(p, usage) -> number |
undefined`, Rust `Option<f64>`, Go `(float64, bool)`, Julia `nothing`, R
`NULL`). Given a Usage it returns:

1. unknown when `input_tokens` or `output_tokens` is absent;
2. unknown when `input_audio_tokens` or `output_audio_tokens` is above 0
   (audio has its own prices, which these rates do not carry);
3. the rates: the base fields, or those of the highest tier whose
   `above_input_tokens` is strictly less than `input_tokens` (the whole
   call is repriced, not only the tokens past the threshold);
4. an absent `cache_read_tokens` (or `cache_write_tokens`) is read as 0 when
   its rate is present and equal to the input rate (the split cannot change
   the price); otherwise the result is unknown;
5. the buckets in this order: uncached input, cache reads, cache writes,
   output. A bucket with 0 tokens contributes nothing and needs no rate; a
   bucket with tokens and no rate makes the result unknown;
6. otherwise the sum, starting from `0.0` and adding, in that order, each
   bucket's `tokens × rate / 1000000` (IEEE-754 double arithmetic, so every
   implementation agrees to the bit; `mapping/usage.json` compares exactly).

Not covered, never guessed: price differences `Usage` cannot show (service
tiers such as flex, priority and batch; regional multipliers; a longer cache
lifetime's write rate; server-side tool fees). The number is the standard
list price of the reported tokens. Replaced 2026-10-31: the 1.x
`estimate` summed `input × input rate` with the cache products, which charged
the cached tokens twice wherever `input_tokens` already included them,
skipped unknown counters (so it was neither a bound nor exact), and took
its counts as separate arguments in Python and Rust.

### PricingTier

The rates of a call whose prompt is longer than a threshold (OpenAI "Long
context: >272K input tokens"; Anthropic Haiku 5.5 "a request whose prompt
is over 100,000 tokens pays higher prices", counting cache reads and
writes). `input_tokens` is the whole prompt (MAP-19), which is what both
count.

| Field | JSON type | Req | Default | Omission | Constraints |
|---|---|---|---|---|---|
| `above_input_tokens` | int | yes | — | always | `> 0`; the tier applies when `input_tokens` is greater |
| `input_per_million` | float | no | `null` | omit-empty | `>= 0` |
| `output_per_million` | float | no | `null` | omit-empty | `>= 0` |
| `cache_read_per_million` | float | no | `null` | omit-empty | `>= 0` |
| `cache_write_per_million` | float | no | `null` | omit-empty | `>= 0` |

A rate absent from a tier is unknown at that tier; it is not taken from the
base rates.

## Callback view

### ToolCallInfo

In-memory callback payload — same identity/input shape as ToolCallPart
without the `type` discriminator; no canonical JSON serializer.

| Field | JSON type | Req | Default | Constraints |
|---|---|---|---|---|
| `id` | string | yes | — | non-empty |
| `name` | string | yes | — | non-empty |
| `input` | object (opaque) | yes | — | strict JSON object |

Factories: `ToolCallInfo.from_part(part)`, `to_part()`.

---

Status: RATIFIED — Maxime Rivest, 2026-06-11 (session assent, transcribed; canonical-facts authority now includes spec/ per AUTHORITY.md).
Amended 2026-06-11 by maintainer delegation: FunctionTool.parameters is
required-with-shape (INV-033 resolution); Config read-side nest rule noted
(INV-042 resolution). See changes/2026-06-11-inv033-parameters-always-emitted.md
and changes/2026-06-11-inv042-config-nests-reject.md.
Amended 2026-09-06 (ThinkingPart loses `redacted`, D5; ContinuationState
`provider` is the dialect id, D7) — ratified in session ("perfect,
implement it all!"); see changes/2026-09-06-decisions.md and
changes/2026-09-06-ratification.md.
