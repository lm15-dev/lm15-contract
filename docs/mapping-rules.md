# Canonical mapping rules

Normative rules for mapping between provider wires and the canonical lm15
representation (MAP-1..MAP-9 mostly the response side; MAP-10 the request
side of message content; MAP-16 where a schema goes on the Gemini wire; MAP-17 a tool with no description; MAP-18 the class of a refused key; MAP-19 what a usage counter means; MAP-20 a stream's fragments and final copies; MAP-21 an error body with only `detail`; MAP-22 a stop sequence the server returns; MAP-23 a catalog entry naming its base model; MAP-24 a part with nothing for the wire it is sent to; MAP-12 the reverse direction, a foreign request
body read INTO a canonical Request). Companion to `serde-rules.md` (which governs the JSON wire
format); these govern WHAT becomes a canonical part. Goldens and conformance
fixtures cite these rules by number.

## MAP-1 — Parts are what the application must act on

A canonical message part is something the application must handle or display:
text, thinking, citations, media, a client-side tool call (which obligates the
caller to execute it and return a tool_result), or a tool result.

Provider-executed builtin tool activity is **not** represented as parts. This
includes Anthropic `server_tool_use` / `code_execution_tool_result` blocks and
container metadata, OpenAI `code_interpreter_call` / `web_search_call` items,
and Gemini `executableCode` / `codeExecutionResult` parts. The user-relevant
*outputs* of such tools (answer text, citations, generated media) are mapped
to parts as usual; the execution mechanics remain available verbatim in
`provider_data`.

**Why:** a `tool_call` part is a contract — "the caller must execute this."
Agent loops iterate tool_call parts and run them. Surfacing provider-executed
calls as tool_call parts would cause every agent loop to re-execute work the
provider already performed. If canonical access to execution traces is needed
later, it must be a NEW part type (additive), never a reinterpretation of
tool_call.

## MAP-2 — A response message is never empty

When a provider response yields no canonical parts (e.g. the model spent its
entire output budget on hidden reasoning and was truncated), the canonical
message is a single empty `TextPart` (`text: ""`).

**Why:** `Message.parts` is non-empty by invariant, everywhere, for every
producer — relaxing it for one edge case would weaken a guarantee all ports
and consumers rely on. Erroring would turn a legitimate provider response into
a crash. With the empty part, `response.text == ""` plus the finish_reason
(e.g. `"length"`) reads as exactly what happened.

(2026-11-11) Kept in a history and sent on, that message has nothing to
write: no wire is sent an empty text block, and a message left with
nothing is not written (MAP-24). The canonical message keeps its part.

## MAP-3 — A stream yields exactly one end event, and it is final

An lm15 stream yields EXACTLY ONE `StreamEndEvent`, as the final event of the
stream, carrying the `finish_reason` and `usage` accumulated across all of the
provider's terminal frames.

Providers split their terminal data across multiple frames: OpenAI-compatible
servers (vLLM, SGLang, ollama, Groq) send a `finish_reason`-bearing chunk,
then — with `stream_options.include_usage` — a usage-only chunk, then
`[DONE]`; Anthropic sends `message_delta` (stop_reason + usage) followed by a
bare `message_stop`. Adapters stay stateless and may emit one per-frame end
event for each such terminal frame, but that is an internal detail: a
provider-agnostic coalescer (`lm15.result.coalesce_stream`) absorbs every
adapter end event — later non-`None` fields fill gaps, a non-`None` field is
never overwritten by `None` — and emits the single merged end event once the
underlying iterator is exhausted. The canonical event trace (goldens, the vet
shim's `replay_stream`, conformance `parse_stream`) is the POST-coalesce
trace.

**Why:** multiple end events made every consumer's merge semantics
load-bearing, and they failed in live testing. `Result` treated the first end
event as terminal (`break` on `type == "end"`), so the post-finish usage-only
chunk that vLLM/SGLang/ollama send was never applied and the materialized
`Response.usage` came out all zeros (pinned as a known-bug baseline in the
streaming_vllm/streaming_sglang draft goldens before this rule). With exactly
one final end event, "the end event" and "the stream's finish_reason and
usage" are the same thing by construction, in every port.

**Terminal frames that say nothing say nothing.** A bare terminator (`[DONE]`
on either OpenAI dialect, Anthropic `message_stop`) maps to an end event with
`finish_reason=None` and `usage=None`. It must not claim `stop`: the merge
rule lets a later non-`None` value replace an earlier one, so a `[DONE]`
carrying `stop` would overwrite the `tool_call` that `response.completed`
had already established. The event trace would then contradict the
materialized `Response`.

**`StreamEndEvent.provider_data` is the wire frame that supplied `usage`,
verbatim (the JSON object of that frame; when several frames carry usage,
the last one — the coalescer's later-fills reading); if no frame supplied
usage, the frame that supplied `finish_reason`. Bare terminators contribute nothing.
It is an escape hatch, not a canonical fact: the harness compares it for
presence and JSON type only.** Chat: the usage chunk. Anthropic: the
`message_delta` frame. Responses: `response.completed` (the event
payload's `response` object, as today). Gemini: the last chunk. xAI: same
as its wire. (Ratified 2026-09-06,
lm15-contract/changes/2026-09-06-ratification.md D9.)

**The consumer side of "final" (2026-09-11,
`changes/2026-09-11-stream-completion-and-error-metadata.md`).** The
stream-to-Response wrappers (`materialize_response`, `ResponseStream`,
async mirrors) hold the stream to this rule: a stream that is exhausted
without an end event (or closed by the caller before it), and a stream
that yields anything after its end event, raise `StreamAssemblyError` with
`partial`. Neither is returned as a
Response. Conversely, once the end event has been yielded the Response is
complete and is never withheld: a source that raises while being drained,
or a `close()` that raises, is reported on the language's warning channel
(Python `StreamCleanupWarning`, recorded on `ResponseStream.cleanup_errors`),
not raised from the response accessor. The boundary is the *yielded* end
event: the coalescer emits it only after the raw source is exhausted, so a
raw read failure — even after a finish-reason frame — is before completion
and keeps its own class (a retryable `TransportError`).

**Usage counters at the wire boundary (INV-029).** An adapter never invents
`0` for a counter the provider did not send; absent stays `None`. What
each counter means, and how each wire's numbers become it, is MAP-19.

---

## MAP-4 — A stream opens with exactly one start event

An lm15 stream that yields any delta or end event yields EXACTLY ONE
`StreamStartEvent`, before all of them. Dialects with a real start frame
(OpenAI Responses `response.created`, Anthropic `message_start`) pass it
through with its `id` and `model`; dialects without one (chat completions,
Gemini SSE) get a synthesized start carrying the request's model, added by
the same coalescer that enforces MAP-3. Duplicate starts collapse to the
first. Error events never force a start: a stream that fails to open has no
start.

**Why:** live testing (dspy-greenfield `tests/live`, 2026-08-16) showed the
event vocabulary split by dialect — Responses API streams began with a start
event, chat-completions and Gemini streams began with a bare delta — so any
consumer that keyed on the start event worked on one provider and broke on
the next. One vocabulary means the trace shape is provider-independent.

## MAP-5 — Explicit reasoning-off reaches the wire or fails loudly

`Config(reasoning=Reasoning(effort="off"))` is an explicit instruction, not
a default (the tri-state is defined in spec/types.md §Reasoning). Every
adapter must translate it into the provider's native disable mechanism:

- OpenAI Responses dialect: `reasoning: {"effort": "none"}`
- Chat Completions `reasoning_effort` servers (incl. Groq, vLLM, SGLang, Ollama):
  `reasoning_effort: "none"` (or `false` on switch-only servers like Tinker)
- OpenRouter: `reasoning: {"enabled": false}`
- DeepSeek, Z.AI, Moonshot (Kimi): `thinking: {"type": "disabled"}`
- Qwen/DashScope: `enable_thinking: false`
- Gemini 2.5: `thinkingConfig: {"thinkingBudget": 0}`
- Anthropic and Claude Code: omit `thinking` — thinking is opt-in there,
  so absence IS the native off switch.
- Models/providers that cannot stop reasoning and silently ignore a disable
  field (xAI Grok reasoning models, Gemini 3.x, Together/DeepInfra gpt-oss):
  amended 2026-09-14 by MAP-13 — send the model's lowest supported effort
  level and record a `substituted` adaptation on `config.reasoning.effort`
  (refused under `adaptations="refuse"`). Servers with no reasoning dial
  (`thinking_format="none"` / `reasoning_format="none"`) drop `config.reasoning`
  and record a `dropped` adaptation (refused under `adaptations="refuse"`).

When the selected model cannot honor the disable (gpt-5-mini's floor is
`"minimal"`; gemini-2.5-pro rejects budget 0), the provider's 400 surfaces
unchanged. An adapter must never omit the field and let the model reason at
its default — that is a silent paid no-op.

**Why:** live testing (2026-09-01) showed omission was not off:
gpt-5-mini spent 64 hidden reasoning tokens, Groq gpt-oss-20b spent 45,
and grok-4.6 spent 158 while accepting `thinking: {"type": "disabled"}`
without effect. Reasoning tokens are billed output; an explicit off that
silently does nothing charges the caller for what they disabled.

## MAP-6 — Caching: one model for every provider

Every provider caches prompt prefixes in up to three tiers; 13 providers
were studied on 2026-09-01, six of them measured live (OpenAI both
dialects, Anthropic, Gemini, xAI, Groq) and seven from documentation only
(lm15-contract/research/caching/):

- **automatic** — nothing to send, best-effort, no user-visible state
  (OpenAI all classes, Gemini implicit, xAI, Groq, DeepSeek, Fireworks,
  vLLM, SGLang);
- **breakpoint** — a mark on a block, guaranteed above a per-model
  minimum, 1.25x write price (Anthropic; OpenAI gpt-5.6 and later);
- **resource** — a stored, named object with a lifetime and a storage
  price per token-hour, pinned to one model (Gemini `cachedContents`,
  Vertex; any future provider with the same shape).

`CacheConfig` names INTENTS. Each adapter maps an intent to the best tier
it has; the outcome is always visible in `Usage.cache_read_tokens` /
`cache_write_tokens`.

1. **No `config.cache`: send nothing.** Automatic tiers apply server-side.
2. **`mode="off"`: send nothing, and disable cache WRITES where a switch
   exists** — OpenAI gpt-5.6+ `prompt_cache_options: {"mode":
   "explicit"}` with no marks. Pre-5.6 OpenAI models reject the option and
   write for free, so they get nothing (option 2, ratified 2026-09-01).
3. **`mode="auto"` with no prefix: the cheapest safe instruction.**
   Anthropic marks the system block; every other provider sends nothing.
   Never the trailing marker: with a changing last message it wrote the
   full prefix at 1.25x on every call and read nothing (measured on both
   Anthropic top-level `cache_control` and OpenAI implicit mode).
4. **Prefix intents are marks where marks exist, and fall back to the
   automatic tier where they do not.** `prefix="stable"` marks the end of
   system + tools (Anthropic: the system block; OpenAI: the system prompt
   is rendered as the first developer/system message with the mark,
   because top-level `instructions` cannot carry one). `prefix="history"`
   marks the last block of the last message (Anthropic); on OpenAI 5.6+
   implicit mode already does exactly that, so nothing is sent.
   `prefix_until_index=N` marks the last block of message N (Anthropic:
   any block; OpenAI: a text block — amended 2026-09-14 by MAP-13: if message
   N is not a user/developer message ending with text, moves to the nearest
   earlier one or drops with a recorded adaptation; refuses under
   `adaptations="refuse"`). On the OpenAI 5.6+ class
   a placed mark travels with `prompt_cache_options: {mode: "explicit"}`:
   without the mode the warm call still wrote the volatile suffix at
   1.25x (pinned 18 tokens after reading 3066); with it the warm call
   writes 0 and the cold write shrinks to exactly the marked prefix
   (3088 → 3070). Amended 2026-09-02 on the independent review's probe
   3; no mark, no mode (explicit mode with no mark caches nothing).
   Providers without marks
   (Gemini, xAI, Groq, older OpenAI, compat servers with
   `cache_control="none"`) send nothing. The fallback is permitted by two
   conditions, both required: it spends nothing, and its outcome is
   observable in usage. It must not be extended to fields that fail
   either condition.
5. **`retention="long"`** names a specific mechanism: Anthropic `ttl:
   "1h"` (2x write); OpenAI, every class, `prompt_cache_retention:
   "24h"`; on providers without an in-request cache lifetime knob (Gemini,
   servers with `cache_control="none"`), amended 2026-09-14 by MAP-13:
   `dropped` with a recorded adaptation on `config.cache.retention`
   (refused under `adaptations="refuse"`). The
   5.6+ class used to RAISE on a doc line about `prompt_cache_options.ttl`
   (30m only) — a different field. Every pinned 5.6 body already echoes
   `prompt_cache_retention: "24h"` as its default, and sending it answers
   200 with the same echo (review probe 2, 2026-09-02). Amended.
6. **`key`** is a best-effort affinity hint: OpenAI and OpenRouter
   `prompt_cache_key`; on providers without a cache affinity field
   (Anthropic, Gemini, servers with `cache_control="none"`), amended
   2026-09-14 by MAP-13: `dropped` with a recorded adaptation on
   `config.cache.key` (refused under `adaptations="refuse"`).
7. **`resource`** is a `CacheInfo.id` from the resource tier. The adapter
   references the object and sends only what the object does not hold —
   Gemini: `cachedContent` + the messages after `prefix_until_index`, no
   `systemInstruction`/`tools`/`toolConfig` (the server rejects them next
   to a cache). Providers without the tier RAISE.
8. **The resource tier is a surface**, shaped like files: `cache_create
   (prefix: Request, ttl_seconds, label)`, `cache_get`, `cache_list`,
   `cache_delete`, `cache_update(id, ttl_seconds)`, pure hooks, async
   mirrors, the `cache` harness direction, `EndpointSupport.caches`.
   `lm.cache(prefix)` returns a `CachedPrefix`: on the resource tier it
   creates the object (one explicit, billed call); elsewhere it is pure.
   `cached + messages` builds the Request with the boundary at the seam.
9. **No hidden network calls.** An adapter's `build_request` never
   creates cache state. (Removed 2026-09-02: the Gemini adapter's
   per-request `cachedContents` POST, which made a billed object per
   turn and reused none.)
10. **Docs state the fan-out trap**: on OpenAI 5.6+ with no config, one
    document and many questions writes at 1.25x every time and never
    reads; `prefix="stable"` or `lm.cache(prefix)` is the one-line fix.
    A tools change is a miss everywhere.

**Why:** the caching design pass (lm15-contract/changes/2026-09-01-caching-design.md,
research/caching/). Provider agnosticism is defined as: the same code
runs everywhere, does the best thing the provider offers, and shows the
result — not identical bytes saved everywhere.

## MAP-7 — Reasoning: one dial, two spellings, no silent drops

Measured 2026-09-02 across OpenAI, Anthropic, Gemini, xAI, Groq (134
cells) and 17 sources (lm15-contract/research/reasoning/).

1. **Absent `config.reasoning` sends nothing**: the model decides. Every
   provider's default is adaptive now; "adaptive" is not a level.
2. **`effort` is the one dial**, required, vocabulary `off, minimal, low,
   medium, high, xhigh, max`. Providers with levels get the word
   verbatim (OpenAI; Anthropic adaptive class as `output_config.effort`;
   Gemini 3.x as `thinkingLevel`; xAI and Groq as `reasoning_effort`).
   Model-unsupported words fail with the server's 400. Amended 2026-09-14 by
   MAP-13: words with no native level on a provider or server are `clamped`
   to the nearest supported level (Anthropic `minimal` → `low`, Gemini 3.x
   `xhigh`/`max` → `high`, servers with a declared `reasoning_efforts` list)
   or `substituted` to `"on"` on boolean-only thinking switches (`qwen`,
   `qwen_chat_template`, `reasoning_effort_switch`) with a recorded
   adaptation (refused under `adaptations="refuse"`).
3. **Budget-only model classes express effort as a budget** through one
   grading table — minimal 1024, low 2048, medium 8192, high 16384,
   xhigh 24576, max 32768 — Anthropic's manual class (4.5 and earlier:
   `budget_tokens`) and Gemini 2.5 (`thinkingBudget`). The design's one
   invented mapping; stated, receipted on both. (amended 2026-10-10) The
   same table read the other way fills `effort` when a caller gives only
   a `thinking_budget`: the highest level at or below the budget,
   `minimal` below 1024 (`spec/types.md` §Reasoning).
4. **`effort="off"`** sends the native disable (OpenAI `none`; Anthropic
   omits `thinking`; Gemini 2.5 `thinkingBudget: 0`; compat disable
   forms). Amended 2026-09-14 by MAP-13: where the provider cannot disable
   or accepts the disable without honouring it (xAI, Gemini 3.x — 3.7 Flash
   took `thinkingBudget: 0` and spent 58 tokens — and servers with
   `reasoning_off="lowest"`), the adapter sends the lowest supported level
   and records a `substituted` adaptation on `config.reasoning.effort`
   (refused under `adaptations="refuse"`). MAP-5, extended.
5. **`thinking_budget`** maps where the wire has a budget (Anthropic
   manual class; Gemini, both classes). Amended 2026-09-14 by MAP-13: on
   wires without a thinking token budget (OpenAI, Anthropic adaptive class,
   xAI, the chat dialect), `effort` carries the intent and `thinking_budget`
   is `dropped` with a recorded adaptation (refused under
   `adaptations="refuse"`). On budget classes
   the budget is the spelling and `effort` stays the intent; they are
   not a conflict.
6. **`total_budget` is gone.** `Config.max_tokens` is the ceiling: on
   Anthropic's manual class the adapter adds the thinking budget to it;
   on the adaptive class it is the total (provider semantics).
   **Unset on the Messages API**, which requires the field (amended
   2026-09-30, changes/2026-09-30-claude-code-client-version.md D5): a
   Claude model is sent its own output ceiling, the value OpenAI and
   Gemini apply when their field is omitted — 128000 for the 4.6
   generation and every later Claude, including a Claude name the table
   has not met (a lower real ceiling is a loud 400 naming it); 64000 for
   the 4.5 generation; 8192 for `claude-3-5`; 4096 for `claude-3`. On the
   manual class that ceiling is the WIRE value and the visible part is
   what the thinking budget leaves (a budget at or above the ceiling
   keeps 16384 visible, and the server's 400 names the limit). Any other
   model name on an Anthropic-dialect server (DeepSeek, Kimi, Muse) is
   sent 16384 visible: those servers publish their own ceilings. The
   visible value is recorded `defaulted` (MAP-13). Evidence: Anthropic's
   Models API `max_tokens` (receipts 2026-09-01, 2026-09-30) and models
   overview; the ceiling is not a rate-limit cost (OTPM counts tokens
   produced, `scrapes/anthropic/pages/rate-limits.md`). A table by name
   (rule 10). Until 2026-09-30 every 4.x and later model got 16384, which
   a reply with reasoning on routinely exhausted.
7. **`summary`** is visibility: `None` = provider default; `"auto"` =
   show the thinking where a knob exists (OpenAI `summary: auto`; Gemini
   `includeThoughts: true`; Groq preset `reasoning_format: parsed` —
   receipted 2026-09-02 on qwen3.6-27b: the default leaks a raw
   `<think>` block into `content`, `parsed` returns `message.reasoning`
   and clean content; Anthropic `thinking.display: "summarized"` —
   amended 2026-11-07, below) and
   is satisfied silently where thinking is always returned (xAI; the
   servers of the Messages wire whose `thinking_format` is not
   `anthropic`: DeepSeek, Meta, Moonshot); `"concise"`/`"detailed"`
   verbatim on OpenAI Responses, and (amended 2026-09-14 by MAP-13)
   `substituted` to `"auto"` with a recorded adaptation elsewhere (refused
   under `adaptations="refuse"`). Gemini gets
   `includeThoughts` only when asked. **Anthropic (amended 2026-11-07,
   `changes/2026-11-07-anthropic-thinking-display.md`):** `display`
   defaults to `"omitted"` (a thinking block with empty text and its
   signature) on Opus 4.7, Opus 4.8 and every Claude 5 model, and to
   `"summarized"` on earlier ones (live, 14 models). Any `summary` adds
   `"display": "summarized"` to the `thinking` object the request sends
   (`adaptive` or `enabled`), on every model, where the compat's
   `thinking_format` is `anthropic`; no `summary` sends no `display` (the
   model's default). Every Claude model accepted it (live 2026-11-07).
   `"omitted"` and the beta `"updates"` stay `extensions` (INV-049).
8. **Replay.** Native when the continuation state is present: Anthropic
   signed blocks, Gemini signatures (required on 3.x function calls —
   400 without), OpenAI reasoning items (`openai:reasoning_item` with
   `id` and `encrypted_content`, replayed as `{"type": "reasoning",
   "summary": [...]}` — `summary` is required even when empty, 400
   without). Without state, a `ThinkingPart` is replayed as assistant
   text on every provider (decision G); the chat dialect's
   `thinking_replay` default is `as_text`. **`ContinuationState.provider`
   names the dialect that consumes the state (`openai`, `anthropic`,
   `gemini`, `xai` where xAI has its own wire), never the door. A Meta or
   Azure reasoning item is `openai:reasoning_item`. State replays
   verbatim on any door of that dialect; the server judges.** (Ratified
   2026-09-06, D7.)
   **(Amended 2026-11-11, MAP-24,
   `changes/2026-11-11-empty-parts.md`.)** "State is present" means
   state of the dialect being written. A history that changes model holds
   state for one dialect on its way to another; that is an ordinary
   input, and the other dialect's builder reads only its own kinds: for
   it the part is "without state". With text, it is replayed as assistant
   text (decision G, unchanged). With empty text (rules 9 and 11: hidden
   thinking) there is nothing to replay natively and no text to replay as
   text: the part writes nothing on that wire (MAP-24 rule 1). Before
   this amendment the Messages and generateContent builders wrote the
   empty text as a block, which the Messages API refuses.
9. **An OpenAI reasoning item with no summary is an empty `ThinkingPart`**
   carrying its replay state, never dropped. `Usage.reasoning_tokens`
   comes from every provider's exact field.
10. **Model-class detection** (Anthropic adaptive vs manual; Gemini 2.5
    vs 3.x) is by model-name table — a table that rots; the server 400s
    loudly when wrong; `extensions` overrides.
11. **Hidden thinking is a `ThinkingPart` with empty `text` and
    continuation state. There is no flag and no placeholder text.**
    Anthropic `redacted_thinking` → `ThinkingPart(text="",
    continuation=[anthropic:redacted_thinking {"data": <blob>}])`. In a
    stream: `ThinkingDelta(text="")` at `content_block_start`,
    `ContinuationDelta(part_index=i)` at `content_block_stop`. Replay is
    unchanged (the blob goes back as `redacted_thinking`). A Responses
    reasoning item with no summary is already "empty text + state" (rule
    9): one concept, not two. `[redacted]` was English presentation text,
    not provider text. (Ratified 2026-09-06, D5; `ThinkingPart.redacted`
    removed.)
12. **Thinking comes only from a typed wire field. lm15 never parses
    delimiters (`<think>`, `<reasoning>`, …) out of provider text. Where
    a server knob separates reasoning (Groq `reasoning_format: parsed`,
    rule 7), the preset sends the knob.** Bedrock runtime gpt-oss inline
    tags stay literal text; a live cell (does the runtime accept a
    parsed-reasoning knob?) is a follow-up, not done here. (Ratified
    2026-09-06, D10.)

**Why:** the reference knew one Anthropic class and one Gemini class, so
every `Reasoning` on Sonnet 5 was a 400 and every one on Gemini 3.x used
a deprecated field; it silently dropped budgets, summaries, and OpenAI
reasoning items; and it downgraded `xhigh` to `high`. The design pass
record: lm15-contract/changes/2026-09-02-reasoning-design.md.

## MAP-8 — Tool choice and structured output: no silent cells, one shape

Measured 2026-09-02 (141 cells; lm15-contract/research/tool-choice/,
research/structured-output/). The 2026-09-01 kind-aware `ToolChoice`
mapping holds; three cells were silent, and `response_format` had no
canonical shape.

1. **xAI ignores allowlists.** The single cell of 2026-09-02 was repeated
   five times with fresh nonces on the review's request: 5/5 called the
   disallowed tool (`research/review-2026-09-02/`). A single name with
   `mode="required"` maps to the forced-function form, which held; amended
   2026-09-14 by MAP-13, proper `tool_choice.allowed` subsets on xAI (and
   Anthropic) are enforced `client_side` by sending only the allowed tools,
   with a recorded adaptation (refused under `adaptations="refuse"`).
2. **Gemini has no parallel knob.** Two calls came back regardless of
   `parallel=False`. Amended 2026-09-14 by MAP-13: `parallel=False` is
   `dropped` with a recorded adaptation on `config.tool_choice.parallel`
   on Gemini and other servers without a parallel switch (refused under
   `adaptations="refuse"`).
3. **xAI drops a forced tool next to a `response_format`** (JSON text,
   no call): the pair RAISES on xAI. Elsewhere the server decides —
   Gemini and Groq 400, OpenAI and Anthropic let the call win.
4. **INV-050: `response_format` is `{"type": "json_object"}` or
   `{"type": "json_schema", "schema", "name"?, "strict"?}`**, validated at
   `Config` construction. Provider-native spellings belong in
   `extensions`. `schema` is verbatim: lm15 never rewrites a keyword to
   make a request pass (Anthropic rejects `minimum`; OpenAI and Groq
   strict mode need every property required — their 400s are the
   contract).
5. Mapping: OpenAI Responses `text.format` (`name` defaults to
   `"response"`); chat dialect, xAI, Groq, compat `response_format
   .json_schema {name, schema, strict}`; Anthropic `output_config.format
   {type: json_schema, schema}` — `json_object` RAISES (no any-JSON
   mode); Gemini `responseMimeType` + `responseJsonSchema` or
   `responseSchema` by MAP-16 (until 2026-09-26: by the presence of
   `additionalProperties`).
6. `strict` goes verbatim where the wire has it and is satisfied where
   enforcement is always on (Anthropic, Gemini). `name` is a label, not
   a control: dropped where there is no slot.

**Why:** two canonical spellings for one intent, with the wire deciding
which, violates principle 2 of types.py; and a restriction that widens
silently is the worst failure a tool-using loop can have.

---

## MAP-9 — Stream assembly never invents a tool-call name

When a stream's tool-call fragments for one part index never carry a
`name`, the assembler (`lm15.result.StreamAccumulator.response`) does not
guess. It raises `StreamAssemblyError` (ErrorCode `stream_assembly`) whose
`partial` is the Response assembled from everything else that arrived —
text, thinking, media, citations, named calls, usage, the provider's finish
reason — with the unnamed call(s) left out, and whose `part_index` is the
first offending part. Wrappers surface it at the earliest point the defect
is known: `materialize_response` when called, `ResponseStream` at the end
of iteration (text already yielded stays yielded).

What lm15 does mint: a missing `id` becomes `tool_call_<index>`. That is an
lm15-owned correlator, stated, needed because Gemini sends no call ids; it
is not a guess about what the model meant.

**The complete path is the same rule** (2026-09-07,
`changes/2026-09-07-complete-tool-call-no-guess.md`). A non-streaming body
whose tool call carries no name — a Responses `function_call` item, a chat
`tool_calls[i].function`, an Anthropic `tool_use` block, a Gemini
`functionCall` part — is refused at `parse_response` with `ProviderError`
(ErrorCode `provider`): the provider's reply is not actionable, and there
is nothing to salvage from a body the caller never saw stream by. Before
this date the reference substituted the literal `"tool"` — the guess the
stream path had already refused, made on the complete path, so the same
turn answered differently under `stream=True` (INV-051). Pinned by the
four `<dialect>.tool_call_unnamed_complete` cases.

**Completed live calls follow the same boundary** (clarified 2026-11-22).
A Gemini Live `toolCall.functionCalls`, supported
`serverContent.modelTurn.parts[].functionCall`, or OpenAI Realtime
`response.output_item.done` `function_call` item without a non-empty string
name raises `ProviderError` before a completed `LiveServerToolCallEvent` is
returned. The live-completion stream instead preserves the absence in its
`ToolCallDelta`; MAP-9 assembly raises `StreamAssemblyError` with the partial
response. Missing, null, empty and non-string names are never replaced with
`"tool"`. A real, explicitly supplied name `"tool"` remains valid. Synthetic
negative controls in `mapping/live-tool-names.json` exercise this boundary;
they are not claims of observed provider failures. Previously delivered frames
are not undone; a malformed completed frame is refused as a unit.

**Assembly algorithm** (the same in every port; written down 2026-09-02
after the independent review found it lived only in code):

1. `part_index` names a **slot**, not a part. A slot may accumulate
   several kinds at once, because the chat dialect indexes text, thinking,
   and tool calls independently (a text delta and a tool-call delta both
   arrive at index 0 — pinned by `openai_chat.tool_call_unnamed` and
   `xai.streaming`).
2. Per slot, per kind, fragments concatenate in arrival order: text and
   thinking by string, audio by base64 chunk, tool-call input by string
   (parsed as JSON at the end, best-effort), tool-call `id`/`name` last
   non-`None` wins, image and citation parts replace.
3. At materialization, slots are visited in ascending index; within one
   slot the parts are emitted in this fixed kind order: **thinking, text,
   image, audio, citations, tool call**. Continuation state attached to
   the slot goes on every part emitted from it.
4. A slot that received only continuation state (no content of any kind)
   emits one empty `TextPart` carrying that state, so the state is not
   lost. A message with no parts at all emits one empty `TextPart`
   (MAP-2).
5. `finish_reason`: the end event's word wins; `None` becomes `tool_call`
   when a tool call was assembled, else `stop`; a provider `stop` next to
   an assembled tool call becomes `tool_call`.
6. The stream's `id` is the start event's id when the dialect has a start
   frame (Anthropic `message_start`, Responses `response.created`); the
   chat dialect has no start frame and its per-chunk `id` is **not**
   lifted into the Response (pinned by the reviewed `openai_chat.streaming`
   and by `xai.streaming`; a wire fact dropped by rule, stated here).
   The fields the wire withholds on the stream path (INV-051), per
   dialect, today: chat dialect — `id` (this rule) and the served `model`
   snapshot (a chunk's `model` may be the dated snapshot while the complete
   body's is the alias; the stream keeps the request's model, MAP-4);
   Gemini — `id` (no start frame carries one). Nothing else. A minted
   tool-call id is `tool_call_<index>` on both paths (parity verified
   2026-09-06 over every pinned stream body; the complete Gemini path
   used to mint `fc_<index>`, corrected the same day with the three
   frozen Gemini goldens re-reviewed). Continuation state
   is never withheld: state known at start is emitted immediately after
   `start` as a message-level `ContinuationDelta`; state known at a
   part's end is emitted at that end. No dialect emits
   `openai:response_id`, `gemini:response_id`, or `anthropic:message_id`
   continuation: `Response.id` (and `StreamStartEvent.id`) carry the id;
   server-side chaining knobs (`previous_response_id`, `conversation`)
   stay `extensions` per INV-049. (Ratified 2026-09-06, D8.)

**Why:** an unnamed call is not actionable (MAP-1), and every shipped
dialect names a call on its first fragment — pinned 2026-09-02 as four
stream cases, `<dialect>.streaming_tool_call` on OpenAI Responses, OpenAI
Chat, Anthropic, and Gemini — so a missing name is an adapter defect, not
model behaviour. The previous rule filled the name from
`Request.tools` by position — one declared tool, else the tool at the
part's rank among all parts, else the literal `"tool"`. That guess flipped
when the model emitted text before the call, and an agent loop dispatching
on the guessed name would run the wrong function with no error. That is the
silent failure MAP-8 refuses on the wire; MAP-9 refuses it in assembly.
`partial` exists so a caller who wants the turn's text can still have it,
on the same principle as the MAP-3 coalescer: never fabricate, never
discard what arrived.

Pinned by `lm15-contract/cases/openai_chat/tool_call_unnamed.json`, a
hand-built degraded OpenAI-compatible stream (arguments and id, no
`function.name`), whose golden pins the raise, the salvaged partial, and
the event trace. The `partial.finish_reason` is the provider's `tool_call`,
kept as reported even though the partial holds no call: the caller is
holding the error and knows why.

---

## MAP-10 — Message content reaches the wire natively or raises

Measured 2026-09-07 (≈220 cells over 31 bindings; `lm15-contract/research/
tool-result-content/`, receipts `receipts/2026-09-07-tool-result-media/`).
Before this rule every dialect except Anthropic rendered
`ToolResultPart.content` through a lossy text join: an image returned by a
tool became a caption or the literal string `[{"type": "image"}]`, the
request got HTTP 200, and the model answered as if the tool had returned
less. MAP-5..8 forbade silent drops for *knobs*; nobody had applied the
same rule to *parts inside messages*. This rule does.

1. **Every part reaches the wire as a native block, or the adapter raises
   before any wire.** A part in any message — including inside
   `ToolResultPart.content` — maps to the dialect's own block for that
   kind (image, document, …) inside the same wire item, or
   `build_request` raises `UnsupportedFeatureError`. There is no
   `extensions` door for a part: a part is not a knob.
   (2026-11-11) A part with nothing for the wire (MAP-24: empty text, or
   hidden thinking whose state is another dialect's) is not a part the
   wire fails to carry: it writes nothing and nothing raises.
2. **No lossy rendering of a non-text part.** A caption, a type name, a
   placeholder, a data URI as prose, or base64 as text is a silent
   substitution and is forbidden. `parts_to_text` (and its port
   equivalents) renders only text-bearing parts and is used only on the
   cells this document names; passing a media part to it is a bug.
3. **The threshold is "the model received it", not HTTP 200.** A server
   that accepts the bytes and shows the model a marker
   (`[Unsupported Image]`, DeepSeek; a silently ignored `image_url` on
   an OpenAI Chat tool row) is *unsupported* for that part kind. The
   preset says `reject`; the raise names the mechanism ("server silently
   drops" vs "server rejects") and the sibling door that carries it.
4. **A wire slot that exists is used, whatever its shape.** Gemini nests
   media under `functionResponse.parts`; Responses turns `output` into an
   array; Anthropic takes blocks in `tool_result.content`. Refusing a part
   the wire carries is a missing mapping, not caution. Model gating that
   fails loudly server-side (Gemini 2.5: HTTP 400 "Multimodal function
   responses are not supported for this model") is left to the server;
   lm15 keeps no model allowlist for message content.
5. **Order, association and status survive.** Blocks keep the caller's
   order inside the result item; each result rides under its own call id;
   `is_error` maps to the wire's flag (`is_error`, Gemini
   `response.error`) or, where the wire has none (Responses, Chat), the
   text of the result is prefixed `[error] ` — stated here so a port
   produces the same bytes.
6. **Names are resolved, never invented.** Where the wire requires the
   function name on a result (Gemini `functionResponse.name`): the
   caller's `ToolResultPart.name` if given; else the name of the nearest
   preceding assistant `ToolCallPart` with the same id in the transcript;
   else raise. `"tool"` as a default name is forbidden.
7. **Text-only content is a string where the wire takes a string.** That
   is not lossy and is the ratified cell for every binding.
8. **The verdict per (preset, part kind) is data**, a typed compat knob
   (`tool_result_media: native | reject` on the Chat, Responses and
   Anthropic compat tables; `spec/types.md`), pinned by
   `cases/<provider>/tool_result_*.json` (native) and `expect_lm15.raises`
   cases (reject). A blank cell is drift (`tools/check_content_coverage.py`).

Measured verdicts (2026-09-07; the ledger is
`research/tool-result-content/20-results.md`):

- native for images: openai (Responses; gpt-5.4 exact at a readable
  oracle), openai-codex, meta (Responses), moonshotai-responses,
  anthropic, claude-code, meta-anthropic, moonshotai-anthropic, gemini
  (3.x; 2.5 answers 400), xai, moonshotai, zai.
- native for documents: openai (Responses), anthropic, claude-code,
  meta-anthropic, gemini.
- reject (server 400): groq, meta-chat, bedrock-chat; documents on xai
  (its own 400 names /v1/responses), moonshotai (all three doors),
  openai-chat, zai.
- reject (200, model did not receive): openai-chat and azure-chat
  (control passed on the same model), deepseek, deepseek-anthropic.
- reject until a receipt exists: openrouter (401 during the pass), ollama
  (source drops the call id on image rows; live timeouts), vllm, sglang
  (no server reachable), the blocked cloud hosts.

Stated deviation: Gemini's documented `$ref`-by-`displayName` interleave is
not emitted; lm15 puts text in `response` and media in `parts`, in order.

## MAP-11 — A provider id placed in a URL path is percent-encoded

An id the provider handed back (`FileInfo.id`, `BatchJobInfo.id`,
`CacheInfo.id`, `VideoJobInfo.id`) is an opaque string. When an adapter
places it in a URL path (`…/files/{id}`, `…/batches/{id}/cancel`,
`…/videos/{id}/content`, `…/{resource}:download`), it is percent-encoded
per RFC 3986 over its UTF-8 bytes: every byte outside the unreserved set
(`A–Z a–z 0–9 - . _ ~`) becomes `%XX` (uppercase hex).

1. **Resource-name dialects keep `/`.** Where the wire's ids are resource
   names whose segments are part of the route (Gemini: `files/abc`,
   `cachedContents/abc`, `batches/abc`, `models/m/operations/abc`), `/` is
   left literal and everything else is encoded (the reference's
   `quote(id, safe="/")`). A `:` inside such an id is encoded: the
   dialect appends its own `:download` / `:cancel` after the id.
2. **Flat-id dialects encode `/` too** (OpenAI, Anthropic, xAI:
   `quote(id, safe="")`). A literal slash there would turn one operation
   into another on the same route table — `file_get("x/content")` would
   download `x`.
3. **Never decode first.** An id is sent as given; a provider that returned
   a pre-encoded id would be double-encoded and answer 404 — loud. The
   alternative, sending reserved bytes raw, misroutes silently (`?` starts
   a query string, `#` a fragment). Every failure mode of this rule is
   loud; that is the point.
4. **Server-provided URLs are not ids.** A full URL the provider returned
   (Anthropic's `results_url`, a Gemini file `uri`, a Sora content URL) is
   used verbatim; only the id-to-path placement encodes.
5. Ids in JSON bodies (`input_file_id`, a batch `custom_id`) and in query
   parameters are JSON / query-encoded by the ordinary rules; MAP-11 is
   about the path.

Pinned by one hand-authored case per surface and dialect
(`cases/<provider>/{files,batch,cache,video}_id_escaping.json`): an id
carrying a space, `?`, `#`, `%` and, on the resource-name dialect, a `:`.

## MAP-12 — A Chat Completions request body reads into a canonical Request, or refuses

Status: RATIFIED 2026-09-08 (`changes/2026-09-08-openai-chat-ingest.md`).
Provisional surface (`spec/SCOPE.md`).

MAP-1..11 map lm15's canonical types OUT to a wire and a wire's response
back IN. This rule is the one place lm15 reads a *foreign request* — the
JSON object a client would POST to `/chat/completions`, the format every
litellm / OpenAI-SDK caller, log file and framework adapter already holds —
into a canonical `Request`. It exists so that migration to lm15 has one
correct converter with stated refusals instead of one lossy converter per
caller.

1. **One function, one preset.** `request_from_openai_chat(body, compat)`
   (`playbooks/api-family.md`) reads the spellings of ONE Chat Completions
   dialect: the same resolved compat policy the dialect adapter writes
   with (`OpenAIChatCompat` preset, per-model overrides applied). On the
   adapter, `lm.request_from_openai_chat(body)` is the same function under
   that adapter's policy. Another server's spelling of a knob (DeepSeek's
   `thinking` on the OpenAI preset, `user_id` where the server spells it
   `user`) is REFUSED: it would be sent and ignored, the silent paid no-op
   MAP-5 forbids.
2. **Every key has exactly one verdict**, recorded as data in
   `tools/openai-chat-ingest-verdicts.json` and enforced two ways by
   `tools/audit.py` (every key, content-block type, tool type and
   tool_choice form in a chat-dialect case body has a row; every top-level
   body parameter the scraped OpenAI reference documents has a row):
   - **map** — reads into the named canonical field (including, as amended
     2026-09-14 under MAP-13, `seed`, `presence_penalty`, `frequency_penalty`,
     `top_k`, and the deprecated top-level `functions` / `function_call`
     spellings translated into `Request.tools` / `Config.tool_choice`).
   - **extensions** — passes verbatim into `config.extensions[key]`
     (`logit_bias`, `metadata`, `verbosity`, `moderation`, `prediction`,
     OpenRouter's `provider`):
     generation knobs the wire documents, no canonical field expresses,
     and a chat server receives unchanged. The builder re-emits
     `extensions` verbatim, so they round-trip.
   - **refuse** — `UnsupportedFeatureError` (`unsupported_feature`) naming
     the key and what the canonical model cannot carry: `n` (lm15 reads one
     choice; the others would be lost silently), the deprecated
     `role: function` and `assistant.function_call` message shapes, `audio`,
     `modalities`, `web_search_options`, a
     per-message `name`, a `custom` tool, `strict: true` on a tool, a
     content block with no canonical part. A key with NO verdict is
     refused too: lm15 never drops a key it did not decide about.
   - **call-mode** — `stream` and `stream_options` say HOW a request is
     sent, not WHAT is asked; a `Request` has no stream flag
     (`stream=` is an argument of `complete()` / `stream()`). They are
     read and dropped. This bucket is closed at these two keys and is
     the only drop this rule makes.
   - **default** — a value equal to the wire's default reads as absent
     because the bytes an adapter would send are identical:
     `response_format {type: text}`, `function.strict: false`,
     `logprobs: false`, and a `json_schema.name` of exactly `"response"`
     (the builder's default label for an unnamed schema, MAP-8 rule 5).
3. **Rows.** The first row, when `system` or `developer`, is
   `Request.system` (a lone text block reads as the string form); a later
   `system` / `developer` row is a `developer` Message at that position.
   Consecutive `tool` rows form ONE tool Message (the builder writes one
   row per `ToolResultPart`; this is its inverse). An assistant row's parts
   come out in a fixed order — `reasoning_content` (ThinkingPart, a typed
   field, read on every preset), `content` (text / refusal blocks),
   `refusal`, `tool_calls` — and an assistant row with `content: null` and
   nothing else is one empty TextPart (MAP-2, applied to history).
   `tool_calls[].function.arguments` is `json.loads`-ed exactly; a string
   that is not a JSON object is malformed (the lenient parse of provider
   output, MAP-9's `parse_json_object`, is not used on caller input).
4. **Content blocks.** `text` → TextPart; `image_url` → ImagePart (a
   data URI becomes inline data with the URI's media type; another URL
   stays a URL with the media type guessed from its path, else the
   default — the wire carries none); `input_audio` → AudioPart, its
   `format` read as the true media type (`wav` → `audio/wav`, `mp3` |
   `mpeg` → `audio/mpeg`, `ogg`, `opus`, `flac`, `aac`, `aiff`, `webm` →
   `audio/<format>`; any other format is malformed, rule 6; amended
   2026-09-29, `changes/2026-09-29-input-audio-formats.md`); `file` →
   DocumentPart by `file_id` or by
   the `file_data` data URI (`filename` refused: no slot); `refusal` →
   RefusalPart. A `prompt_cache_breakpoint` on the system row's text
   block is `CacheConfig(prefix="stable")`; on the last text block of
   message N it is `prefix_until_index=N`; anywhere else it is malformed
   (the builder places it nowhere else). A block whose canonical part the
   chat BUILDER cannot carry back out (`input_audio`, MAP-10) still reads
   in: the Request is faithful and the SEND raises loudly — ingest is not
   where a wire gap is hidden.
5. **Nothing is parsed out of prose.** MAP-7 rule 12 applies in this
   direction too: a `[error] ` prefix on a tool row (MAP-10 rule 5) reads
   back as text with `is_error=false`; a `<think>` block reads back as
   text. Reversing a prose marker would be a guess.
6. **Malformed is not unsupported.** A wrong JSON type, a missing required
   key, an unparsable arguments string, two spellings of one knob that
   disagree (`max_tokens` ≠ `max_completion_tokens`; `user` next to
   `safety_identifier`) raise `ValueError` / `TypeError`, as serde does
   (INV-046). The contract pins refusals (rule 2) across ports; malformed
   input is a reference-test concern and its exception class is not pinned.
7. **The round trip is the test, and its lossy cells are pinned, not
   skipped.** For every chat-dialect wire case in the corpus (118 on
   2026-09-08, across ten doors), the harness `ingest` direction reads the
   recorded body back and requires `canonical_request` exactly — except
   where the WIRE lost information on the way out, in which case the case
   declares the class under `ingest.lossy` and pins what ingest DOES
   produce under `ingest.canonical_request`. The closed lossy vocabulary,
   each class wire-determined:
   - `thinking_as_text` — `compat.thinking_replay="as_text"` (decision G,
     MAP-7 rule 8) folds a ThinkingPart into assistant text; it reads back
     as a TextPart (rule 5).
   - `tool_result_name_omitted` — `compat.tool_result_name="omit"` drops
     `ToolResultPart.name`; the wire has no other slot.
   - `leading_developer_as_system` — the builder writes `Request.system`
     and a leading developer Message to the same instruction row; it
     reads back as `Request.system`.
   - `data_part_as_text` — a user DataPart goes out as its compact JSON
     in a text slot (changes/2026-09-19-jev-state.md D3); the wire has no
     data marker, so it reads back as a TextPart holding that JSON.
   - `nothing_written` — (added 2026-11-11, MAP-24) a part with nothing
     for the wire wrote nothing, and a message left with nothing was not
     written; neither is on the wire, so neither reads back. (Where a
     preset writes `reasoning_content` on every assistant row, an empty
     one reads back as an empty ThinkingPart with no state.)
   21 of the 118 cases carry a declaration (17 one class, 4 two — the xai
   tool-result cases). Adding a class is an additive change to this rule
   and to the registry's `lossy` table; `tools/audit.py` fails a
   declaration whose pin equals `canonical_request` (stale).
8. **Foreign shapes are pinned by ingest-surface cases**
   (`cases/<door>/ingest_*.json`, `surface: "ingest"`): the body, and
   either the hand-authored canonical request or the pinned refusal
   (`expect_lm15.raises {op: ingest_openai_chat}`). 42 on 2026-09-08,
   including the exact bodies DSPy's `ChatAdapter` produces (the first
   consumer) and the OpenAI SDK's and litellm's message objects dumped
   back into history (rule 3: their null-valued keys and empty
   `annotations` read as absent; non-empty `annotations` are
   CitationParts; litellm's own `provider_specific_fields` /
   `thinking_blocks` / `images` read as absent only when empty).

9. **The reading side is the adapter's own reader, exposed** (added
   2026-09-08, `changes/2026-09-08-openai-chat-response-door.md`).
   `response_from_openai_chat(body, model=None, choice=None)` reads a Chat
   Completions *response* body — a server's, or a client library's
   imitation of one (litellm's `ModelResponse.model_dump()`, a cache
   entry) — into a canonical `Response` with the SAME reader
   `OpenAIChatLM.parse_response` runs on provider traffic. It therefore
   needs no verdict table and no new direction: what it maps and what it
   records as unmapped (`_lm15_unmapped`) are already pinned by the
   `response` direction over every recorded chat body, and the reference
   test suite requires the door and `parse_response` to agree byte for
   byte on each of them (a stop sequence the server returned excepted:
   MAP-22 rule 4). The whole body is `provider_data`; a key the
   reader does not know is neither refused nor lost. An error envelope
   raises the typed provider error. `model` fills `Response.model` when
   the body carries none. **A body with more than one choice is refused
   unless `choice` names one** — a `Response` is one message, and reading
   `choices[0]` of three silently is the loss rule 2 refuses on the
   request side as `n`. This applies to `parse_response` too: before this
   date a caller who smuggled `n` through `config.extensions` got the
   first choice silently; now the adapter refuses at parse time. No
   `compat` parameter: the response shape does not vary by server the
   way the request shape does, and a parameter with no effect would
   misdescribe the function.

**What this rule does not do.** It does not turn a `Response` back into
a Chat Completions response body for serving behind an OpenAI-compatible
endpoint (a separate, later row, when a server on lm15 exists to need
it). It does not read streaming chunks. It does not read the Responses
API, Anthropic or Gemini formats; each would be its own rule with its
own verdict table if ever wanted. It does not add a `Request.from_*` or
`Response.from_*` constructor: the canonical types stay vendor-free; the
converters are dialect-module functions (`playbooks/api-family.md` rule 3).

**Why.** The DSPy integration (2026-09-08) needed `LMRequest.from_call(
model, messages, **kwargs)` — OpenAI-format messages in, canonical request
out — and every other litellm migration needs the same thing. Written in
DSPy it would be one converter per caller, each deciding silently what to
do with `n`, `name`, `input_audio` and a stray `thinking`; written once
here it is data-checked in every port. The verdict-registry pattern is
INV-049's (`tools/extensions-verdicts.json`): a mapping nobody decided is
an audit failure, not a hope.

---

## MAP-13 — Adapt freely, never invisibly; refuse only when a guess could hurt

Ratified in session 2026-09-14 ("brilliant, I agree so");
`changes/2026-09-14-adapt-visibly.md` holds the audit that applied it to
every refusal in the reference and the mechanism's types. It ranks the
two promises lm15 makes: **first**, change the model or provider string
and the program keeps working; **second**, never change what the caller
asked for. The second is subordinate and is satisfied by VISIBILITY, not
refusal. It supersedes the refusal sentences of MAP-5, MAP-7 and MAP-8
where those refusals fail the test below; the findings behind them (a
billed silent no-op) stand and are what the record makes visible.

1. **The question is intent, not field names.** For every canonical
   setting the adapter asks: what did the caller mean, and can this
   provider deliver it? Not: does this wire have a field with this name?
2. **Translate silently.** Delivering the same meaning under a different
   spelling (`stop` → `stop_sequences`, effort → budget by the MAP-7
   table) is the adapter's ordinary job and is never recorded.
3. **Adapt and record.** When the wire cannot take the setting as asked,
   the adapter does the obvious thing and records it: `dropped` (a hint
   with no home: `seed` on Anthropic), `clamped` (a dial to its nearest
   level: `temperature=1.5` → `1.0` on Anthropic, `effort=xhigh` →
   `high`), `substituted` (the closest spelling: `summary=concise` →
   `auto`), `client_side` (lm15 does it after the wire: `stop` on the
   Responses wire — streamed and closed at the cut, on a plain call too;
   usage is then not reported, and whether the provider stops generating
   on a closed connection is its own behaviour;
   `tool_choice.allowed` by sending only those tools),
   `satisfied` (the provider's default already is what was asked:
   `store=False` on Anthropic), `defaulted` (the wire requires a value the
   caller did not set: Anthropic `max_tokens`). Never rescale a number;
   clamp it.
4. **Refuse only under one of four conditions**, and name it in the
   message: (a) a real choice is needed — two reasonable answers, and
   picking one is presumptuous; (b) the program depends on it —
   continuing fails later, further from the cause (a part with no wire
   slot, MAP-10; a stored cache object absent here; a builtin tool the
   wire cannot run; `n > 1`); (c) no sensible adaptation exists; (d) a
   wrong guess would cost money, leak data, or be hard to notice (an
   unbounded `max_tokens`; a lost privacy setting). A refusal is
   `UnsupportedFeatureError` before the wire with `feature` = the config
   path (`config.top_k`, `messages[0].parts[1]`), so the caller's own
   policy layer can act without parsing prose.
5. **The record.** `Adaptation(field, action, asked, applied, reason)`,
   carried as `Response.adaptations` and `StreamStartEvent.adaptations`
   (omitted when empty). `plan(request)` returns what a call WOULD
   record, with no network, and raises what the call would raise.
6. **The switch.** `adaptations="note"` (default), `"silent"` (adapt,
   record nothing), `"refuse"` (every deviation — `dropped`, `clamped`,
   `substituted`, `client_side` — is a refusal, the pre-2026-09-14
   behaviour; `satisfied` and `defaulted` change nothing the caller asked
   for and are recorded, not refused). Nothing prints, on any port, ever; a
   consumer that logs adaptations logs each distinct one once per
   process. A server known to swallow a setting silently is handled by
   this rule, not by a special refusal: the adapter omits the setting
   and records `dropped` with the server fact as the reason.  `"silent"`
   hides the record and changes nothing else: what goes to the wire and
   what lm15 does after it are decided from the full record under every
   policy; `plan()` returns the full record under every policy.
7. **A preset field without a receipt is a hypothesis.** No refusal, no
   `raises` case and no `changes/` decision may rest on a compat-preset
   value that lacks a live receipt cited in the case (`tools/audit.py`
   fails such a case). The 2026-09-11 ollama refusal was ratified on
   "no reasoning dial (no receipt)"; Ollama has one
   (`research/tool-result-content/sources/ollama.txt:536`).

**Why:** the 2026-09-13 DSPy gauntlet (`cmpnd-ai/breaka-your-lm`) listed
lm15's refusals as "engine parity gaps": `seed`, `top_k`, `store=False`,
`logprobs`, a summary level, a cache hint — each crashed a program on a
model switch to protect it from a change it did not depend on. The
first promise is the reason lm15 exists; the second is kept by the
record, and by `"refuse"` for those who want the old strictness.
## MAP-14 — Judgments: declared keys in, a distribution out, the method on the number

Ratified 2026-09-17 (`changes/2026-09-17-judgments.md`). A judgment is a
question whose answer is one of a set of keys the caller declared, with
optionally a probability per key. The request is an ordinary
`json_schema` `response_format`; the answer is a `DataPart`.

1. **What the schema declares** (the convention; plain JSON Schema). A
   top-level property of the schema is a judgment when it is:
   - `{"type": "boolean"}` — a yes/no judgment; keys `true`, `false`;
   - a string `enum`, or `anyOf` of `{"const": <string>, "description"?,
     "title"?}` (the property may carry `type: string`) — a choice; keys
     are the strings, descriptions are the option descriptions;
   - an integer `enum` `[0, …, n-1]` or `anyOf` of `{"const": <int>,
     "title"?, "description"?}` in that order — an **ordered** judgment
     (levels); keys `"0"…"n-1"`, `title` is the level name, `description`
     the level description;
   - an object schema (`type: "object"` or none) whose `properties` are
     exactly `top`, `bottom`, `left`, `right`, each `type: "number"` — a
     **bounding box** (changes/2026-10-15-bounding-box.md D1): the
     smallest rectangle around what the description names in the
     request's image, each edge a fraction of the image from its top-left
     corner (`top`/`bottom` of its height, `left`/`right` of its width).
     A box declares no keys: it is answered, never scored.
   The property's own `description` is the question. Any other property
   is ordinary structured output: it is answered, never scored. A schema
   with no judgment property is not a judgment request and answers with a
   `TextPart` as before.
2. **Per wire.** typesafe: boolean → `noul`, string → `choice`
   (`criteria` = key → description or null), ordered → `score`
   (`criteria` = the descriptions in order; `title` is not sent); the
   property description is `instructions` (a missing one is `defaulted`
   to the property name); every question in one call over the state,
   which is the one user part verbatim — a text's string or a data
   part's value (object, array, scalar); a `system`, a second message
   or a second part is refused with the native place named
   (changes/2026-09-19-jev-state.md D1/D2; the 09-17 `{system,
   messages}` wrapper is withdrawn). An image part is the reference
   string `<lm15-image-N>` (N counts the message's image parts from 1,
   in order) and its bytes the top-level `assets` entry under that
   key, `{"type": "image", "format": "png"|"jpg", "data_base64"}`;
   a message holding an image beside other parts is the array of its
   parts in order; a request whose body carries `assets` sends
   `TypeSafe-Danger-Zone-Images: true`; a URL- or file-id-addressed
   image, a format other than PNG/JPEG, and every other media kind are
   refused at the part (changes/2026-10-14-jev-images.md D1–D4). A box
   → `box` (`instructions` only, no `criteria`); the opt-in header goes
   with an image **or** a box question (changes/2026-10-15-bounding-box.md
   D2: live, a box without an image needs it too).
   openai (both dialects): the schema goes verbatim (receipted:
   `strict` honours `anyOf`/`const`/`title`). anthropic: a judgment
   property carrying both `type` and `anyOf` has its `type` moved into
   every branch (the wire 400s on the combination; receipted). gemini: a
   judgment property is sent as `enum` of its keys with the descriptions
   folded into the property description as `key = description; …` (the
   wire ignores `const` and answered `"Bordeaux-blend"`; receipted, thinking
   off). These two rewrites are the INV-050 exception and are
   translations (MAP-13 rule 2), not adaptations; a box is never
   rewritten (it uses no `anyOf`), and on a server that scores named
   tokens (§4) a box is answered by the generated-JSON call beside the
   measured keyed judgments.
3. **The answer.** `DataPart.value` is the model's JSON object (typesafe:
   `{name: key | level index | bool | box}` assembled from the answers;
   a box is Jev's `box` object verbatim, checked to be exactly the four
   edges, each a finite number in `[0, 1]`).
   `probabilities` and `method` follow `config.probabilities`: typesafe
   always delivers `provider_classification` (a noul becomes
   `{"true": p, "false": 1-p}`); a wire that measures nothing delivers
   none — `if_available` records `dropped` on `config.probabilities`,
   `required` refuses before the wire (condition b). The policy concerns
   only judgments with declared keys: a box never has a distribution, and
   a request whose judgments are all boxes records and refuses nothing
   (changes/2026-10-15-bounding-box.md D3). Jev's `confidence`
   and `score` stay verbatim in `provider_data.typesafe.answers`; the
   expected level is Σ p·i and is computed, never stored.
4. **Candidate-sequence likelihood** (openai-chat on a server that
   honours `logprob_token_ids`: vLLM ≥ 0.29 receipted; SGLang's native
   `token_ids_logprob` exists but its OpenAI-compatible spelling is
   unreceipted, so its preset stays `token_scoring="none"` — §3.17). For each judgment,
   every key is rendered as the assistant's answer after a prefill
   (`continue_final_message`) and tokenized by the server's `/tokenize`
   so the chat template is honoured; the terminator token is appended so
   the paths are prefix-free. Every trie node with children is one prompt
   of ONE batched `/v1/completions` call (`max_tokens: 1`,
   `logprob_token_ids` = union of child tokens, `return_tokens_as_token_ids`).
   Raw log-probs sum along each path; one normalisation over the key set;
   `coverage` (raw mass on the key set) goes to `provider_data`. A 200
   whose `top_logprobs` lack a requested id means the server dropped the
   field (receipted on vLLM 0.25.1): `required` → refuse, `if_available`
   → `dropped`. Questions are scored independently; on the generated-JSON
   wires (rule 2) they are answered jointly — documented, not recorded.
5. **What is never done.** No one-hot from a pick; no number the model
   wrote in prose; no repeated sampling behind the caller's back; no
   silent fallback from a distribution to a pick under `required`.

Evidence: `receipts/2026-09-17-judgments/`; measurements in
`lm15-dev/architecture-review/jev-judgments-2026-09-17/`.


## MAP-15 — A provider's "no such model" is `unsupported_model`

**Written 2026-09-24 at the maintainer's request** (`changes/2026-09-24-model-not-found.md`); ratified 2026-09-24 (`changes/2026-09-24-ratification.md`).

When a provider answers that the requested model does not exist, or is not
available to the caller, the error is `UnsupportedModelError`
(`unsupported_model`), whichever status the provider used (404 or 400). A
program catches one class for a wrong model name, on every provider; before
this rule, the same mistake was `UnsupportedModelError` on OpenAI and
`InvalidRequestError` on Anthropic.

Recognized, first match wins, on every path that turns an HTTP reply into a
`ProviderError` (complete, stream, and the auxiliary endpoints):

1. **A model-specific code** the dialect already names: `model_not_found`,
   `model_not_available`, `unsupported_model`, `DeploymentNotFound`.
2. **A not-found class about a model**: a not-found code or type
   (`not_found_error`, `resource_not_found_error`, Gemini `NOT_FOUND`, a
   Chat/Responses HTTP 404) whose message names a model and says it is
   missing (the dialect's existing marker test).
3. **A pinned form** from `spec/model-not-found.json`: the error's
   `provider_code` equals the form's `code`, and its message passes each
   text test the form gives (`prefix`, `contains`, `suffix`; exact,
   case-sensitive). Ports carry the table as data, verbatim; matching does
   not depend on which provider answered.

A form enters the table only with a live receipt, and is never widened
beyond the answer it was captured from. Rule 2's markers are not extended to
400 replies: "this model does not support image input" names a model and a
refusal, and is an `InvalidRequestError`, not a missing model.

Stated trade-off: forms match a provider's wording. A provider that rewords
its answer falls back to `InvalidRequestError`, the parent class, which is
still true and less precise, until a new receipt adds the new form. Code
that catches `InvalidRequestError` sees no change; code that catches
`UnsupportedModelError` now sees every provider in the table.

## MAP-16 — A schema reaches Gemini in the field that can carry it

**Written 2026-09-26 at the maintainer's request**
(`changes/2026-09-26-gemini-schema-fields.md`); not yet ratified.

Gemini carries a JSON schema in one of two fields: an OpenAPI field that
parses only its own Schema object (`responseSchema`;
`functionDeclarations[].parameters`), and a JSON Schema field
(`responseJsonSchema`; `functionDeclarations[].parametersJsonSchema`).
The schema is sent verbatim in exactly one of them (INV-002); the rule
picks which, the same way for a response format and for a tool's
parameters, on every Gemini wire that carries one (generateContent, a
cached prefix's tools, a Live session's tools).

1. **The JSON Schema field** when a schema node uses something only JSON
   Schema can say. The nodes are the root, each value of `properties`,
   `items`, and each element of `anyOf` (or `anyOf` itself when it is one
   object). A node decides when it is a boolean (a boolean schema); has a
   key that is not a field of Gemini's Schema object (`type`, `format`,
   `title`, `description`, `nullable`, `enum`, `maxItems`, `minItems`,
   `properties`, `required`, `minProperties`, `maxProperties`,
   `minLength`, `maxLength`, `pattern`, `example`, `anyOf`,
   `propertyOrdering`, `default`, `items`, `minimum`, `maximum`); has a
   list `type`; or has an `enum` list with an element that is not a
   string. `example` and `default` are values: their contents are never
   read as keywords, nor are the property names under `properties`.
2. **The OpenAPI field** otherwise: where lm15 always sent these schemas.
   It also reads spellings the JSON Schema field refuses (a count or bound
   written as a string, `null` for a field, one string where a list is
   expected, `nullable` that is not a boolean), so a schema that works
   there today keeps working.

Every clause of rule 1 is a case where the OpenAPI field answered 400 and
the JSON Schema field accepted the same schema; every spelling in rule 2
is one the OpenAPI field accepted and the JSON Schema field refused (live,
2026-09-26, 29 schemas × 4 fields,
`receipts/2026-09-26-gemini/probe-*`). A schema neither field accepts
goes where rule 2 sends it, and the provider's 400 is the contract.
`mapping/gemini-schema-field.json` holds the vectors; the harness's
`mapping` direction grades them.

Stated trade-off: the rule is written from what Gemini's parser does, not
from a published contract. A keyword Google later adds to the Schema
object would still go to the JSON Schema field, which accepts it; a
spelling the OpenAPI field starts refusing would need a new receipt.

## MAP-17 — A tool's absent description is left off the wire

**Written 2026-10-02 at the maintainer's request**
(`changes/2026-10-02-tool-description-absent.md`); not yet ratified.

1. **A `FunctionTool` whose `description` is `null` or `""` reaches every
   wire with no description key at all — never `"description": null`.**
   This holds wherever a function tool is declared: Anthropic
   `tools[]`, OpenAI Responses `tools[]`, Chat Completions
   `tools[].function`, Gemini `functionDeclarations[]` (generateContent,
   a cached prefix's tools, a Live setup), and the OpenAI Realtime
   `session.update`. The other keys keep their documented order.
2. **`""` is the same value as `null`.** Canonical JSON drops both
   (`spec/types.md` FunctionTool, omit-empty), so a request and its
   serde round trip must build the same wire; an empty string is never
   sent as an empty description.
3. **A description that is present is sent verbatim**, in the slot the
   dialect documents.

Why: the references document the field as an optional string
(Anthropic, Chat Completions), as optional string-or-null (OpenAI
Responses), or as required (Gemini, whose servers nevertheless accept a
declaration without one). Two servers enforce the type and refuse `null`
with a 400 —
Anthropic (`tools.0.custom.description: Input should be a valid string`)
and Groq (`'tools.0.function.description' : Value is not nullable`) —
while leaving the key out was accepted by every server probed (live
2026-10-02, 11 HTTP wires including Vertex, and both live sessions,
`receipts/2026-10-02-tool-description/`). Before this rule every SDK
copied the reference's `null`, so a tool built with only a name and a
schema — the shape `FunctionTool(name=..., parameters=...)` invites, and
the shape MAP-12 ingest produces from a Chat Completions tool whose
description is `null` — failed on Anthropic and Groq and nowhere else.

Scope: this rule is about one field. The other `null`s in the corpus
are meanings a wire defines (a Chat Completions assistant row's
`content: null` beside its tool calls; a TypeSafe criterion with no
description), not absent optional values; an audit of every dialect's
build of a minimal tool request on 2026-10-02 found the tool description
was the only `null` lm15 put on a wire.

Pinned by `cases/{anthropic,openai,openai-chat,gemini}/tool_no_description.json`
and `cases/{openai,gemini}/live_tool_no_description.json`.

## MAP-18 — A provider's "this key is not valid" is `auth`

**Written 2026-10-10 at the maintainer's request**
(`changes/2026-10-10-bad-key-and-misplaced-key.md`); not yet ratified.

When a provider answers that the credential it was sent is not valid, the
error is `AuthError` (`auth`), whichever status the provider used (401, 403
or 400). A program catches one class for a wrong or expired key, on every
provider; before this rule, the same mistake was `AuthError` on seventeen
providers and `InvalidRequestError` on Gemini and xAI, which answer it with
HTTP 400.

Recognized, first match wins, before every other test (context length,
not-found, the dialect's code table), on every path that turns an HTTP
reply into a `ProviderError` (complete, stream, and the auxiliary
endpoints):

1. **HTTP 401**, as before.
2. **A pinned form** from `spec/auth-failed.json`: the error's
   `provider_code` equals the form's `code`, its message passes each text
   test the form gives (`prefix`, `contains`, `suffix`; exact,
   case-sensitive), and, when the form gives `reason`, the body carries that
   reason in a Google `google.rpc.ErrorInfo` detail (an `error.details[]`
   entry whose `@type` ends with `google.rpc.ErrorInfo`). Ports carry the
   table as data, verbatim; matching does not depend on which provider
   answered.

A form enters the table only with a live receipt and is never widened
beyond the answer it was captured from. Google's form matches the
machine-readable reason, not the sentence: `API_KEY_INVALID` is what
Google's error model documents as stable, and it also covers its
expired-key answer, which shares the reason. xAI sends no reason; its form
matches the sentence.

Stated trade-off: as with MAP-15, a provider that rewords a form without a
reason falls back to `InvalidRequestError`, the parent class it had before
this rule, until a new receipt adds the new form.

Evidence: `receipts/2026-10-10-auth-failed/`, one request with a fixed fake
key to each of 18 HTTP routes reachable from the lab. Sixteen answered 401;
Gemini answered 400 `INVALID_ARGUMENT` with reason `API_KEY_INVALID`; xAI
answered 400 `invalid-argument` (on 2026-09-01 its keyless answer was 401
`unauthenticated:no-credentials`, which rule 1 already maps).

Pinned by `errors/cases/gemini.json` `gemini.auth_api_key_invalid` and
`gemini.invalid_argument_other_reason` (a 400 with another reason stays
`InvalidRequestError`), and `errors/cases/xai.json` `xai.auth_incorrect_key`.

---

## MAP-19 — A usage counter means one thing on every provider

**Written 2026-10-31 at the maintainer's request** ("not have the illusion
of standardization, but be truly standardized"; "I agree, go do it all";
`changes/2026-10-31-usage-one-meaning.md`); ratified 2026-11-01.
Supersedes `changes/2026-09-02-usage-semantics.md`.

The meanings are in `spec/types.md` § Usage: `input_tokens` is everything
the model read (cache reads, cache writes and provider tool tokens
included), `output_tokens` everything it generated (reasoning and audio
included), the other counters are parts of one of the two, and
`total_tokens` is their sum.

1. **The provider's numbers stay.** `Response.provider_data` (and a stream
   end event's, MAP-3) holds the provider's own usage object, verbatim. A
   bill reconciles against it; the canonical counters are for programs.
2. **Exact or absent.** A canonical counter is one provider count or an
   exact sum of provider counts. When a count it needs is not reported, it
   is absent: never a partial sum, never a guess.
3. **Withhold what the numbers do not determine.** After mapping, when a
   part exceeds its whole (cache read + write, or input audio, above input;
   reasoning or output audio above output), the wire is not counting the
   way its rule below declares, and the whole is absent. When the provider
   reports a total that is not input + output, the provider counted tokens
   the rule does not place: input and output are both absent and the
   provider's total stays. Never an error: the parts and `provider_data`
   stay visible. This is the alarm that catches a wrong declaration;
   `tools/audit.py` fails any golden that withholds.
4. **Chat Completions.** `input_tokens` = `prompt_tokens`;
   `cache_read_tokens` = `prompt_tokens_details.cached_tokens`, else a flat
   `usage.cached_tokens` (Together); `cache_write_tokens` =
   `prompt_tokens_details.cache_write_tokens`; `reasoning_tokens` =
   `completion_tokens_details.reasoning_tokens`; audio from the two
   breakdowns' `audio_tokens`. `prompt_tokens` includes the cached tokens
   (the details object is its breakdown). `output_tokens` follows the
   preset's `reasoning_usage`: `in_completion`, the dialect's rule
   (`completion_tokens`, which already includes reasoning), or `separate`
   (`completion_tokens + reasoning_tokens`; when the body reports no
   reasoning count, `completion_tokens` if the body's total is
   `prompt_tokens + completion_tokens`, else absent). Only `xai` is
   `separate` today.
5. **Anthropic Messages** (every server on the wire). The wire's
   `input_tokens` is only the tokens after the last cache breakpoint; the
   two cache counters are counted beside it. `input_tokens` =
   `input_tokens + cache_read_input_tokens + cache_creation_input_tokens`,
   absent unless all three are reported. `cache_read_tokens` /
   `cache_write_tokens` are the two counters; `output_tokens` is the wire's
   (thinking included); `reasoning_tokens` =
   `output_tokens_details.thinking_tokens`. A server's `total_tokens` is
   read when present (Moonshot sends one) and checked by rule 3.
6. **Gemini** (generateContent, streams, Live, batch). `input_tokens` =
   `promptTokenCount + toolUsePromptTokenCount`; `output_tokens` =
   `candidatesTokenCount` (Live: `responseTokenCount`) +
   `thoughtsTokenCount`; `reasoning_tokens` = `thoughtsTokenCount`;
   `cache_read_tokens` = `cachedContentTokenCount` (part of the prompt);
   `cache_write_tokens` absent (Gemini reports none). Audio: the `AUDIO`
   entries of the prompt and tool-use breakdowns (input) and of the
   candidates or response breakdown (output), absent when there is no such
   entry. The wire is proto3 JSON, which omits zero-valued fields: inside a
   present `usageMetadata` an absent counter is `0`. When `usageMetadata`
   is absent, every counter is absent.
7. **OpenAI Responses and Realtime.** Already one meaning: `input_tokens`
   includes `input_tokens_details.cached_tokens` and `cache_write_tokens`,
   `output_tokens` includes `output_tokens_details.reasoning_tokens`
   (Realtime spells the details `*_token_details`). Rule 3 applies.
8. **TypeSafe.** `input_tokens` and `output_tokens` as sent; the wire
   reports nothing else.
9. **OpenRouter Extractions.** `input_tokens` and `output_tokens` as sent,
   settled through rule 3 (`total_tokens` checked if present, otherwise
   absent/computed from exact sum); `provider_data["openrouter-extractions"]`
   keeps the verbatim usage object (`state_tokens`, `image_tokens`,
   `schema_tokens`, `passes`, `cost`).

Evidence (all in the corpus; counts are recorded usage objects):

| Wire / server | Rule | Receipt |
|---|---|---|
| Anthropic, DeepSeek, Meta (Anthropic wire) | cache beside `input_tokens` | 3, 6 and 9 objects where a cache counter exceeds `input_tokens` (`anthropic.cache_history`: input 3, written 3275) |
| Moonshot (Anthropic wire) | same, and its total = all four | 15 objects whose own `prompt_tokens` = `input_tokens + cache_read_input_tokens` and `total_tokens` = that + `output_tokens` |
| OpenAI (both wires), Fireworks, Parasail, Meta, Moonshot, DeepSeek, Bedrock, xAI | `prompt_tokens` includes cached | the same prompt reports the same count cached and uncached (`openai.prompt_cache_breakpoint`: 3087 both turns; `parasail.basic_text` / `.streaming`: 38 with 0 and 16 cached; `deepseek.tools` / `.streaming_tool_call`: 363 with 0 and 256); DeepSeek's `prompt_cache_hit_tokens + prompt_cache_miss_tokens` = `prompt_tokens`; xAI's `text_tokens` = `prompt_tokens` with `cached_tokens` within it |
| Z.AI, Together, Azure | `prompt_tokens` includes cached | documentation, not a receipt (Z.AI computes `cached_tokens / prompt_tokens` as the cache ratio, `scrapes/zai/pages/guide--cache.md`; Together: "how many prompt tokens came from the cache", `scrapes/together/pages/prompt-caching.md`; Azure serves OpenAI's schema) |
| Chat servers with reasoning, except xAI | reasoning inside `completion_tokens` | every object with reasoning > 0 has `total_tokens = prompt_tokens + completion_tokens` (DeepSeek, Fireworks, Groq, Meta, Moonshot, Parasail, Together, Z.AI, Azure, OpenAI) |
| xAI | reasoning beside `completion_tokens` | all 8 objects: `total_tokens = prompt + completion + reasoning` (`xai.structured_output`: 254 + 9 + 111 = 374) |
| Gemini, Vertex | thoughts and tool use beside prompt and answer | all 151 objects with a total and a count: `totalTokenCount = prompt + toolUse + candidates + thoughts`; 6 with tool use (`gemini.code_execution`) |
| Gemini, proto3 zeros | absent = 0 | `gemini.max_output_tokens` (no `candidatesTokenCount`, total = prompt + thoughts); `gemini.reasoning_off` (no `thoughtsTokenCount`, total = prompt + answer) |

Presets with no recorded reasoning count (`bedrock`, `bedrock_mantle`,
`deepinfra`, `ollama`, `vllm`, `sglang`, `lmstudio`, `qwen`, `openrouter`)
take the dialect's `in_completion` rule as a hypothesis (THEORY §3.17):
rule 3 withholds output the day one of them counts reasoning beside the
completion and reports a total.

Pinned by every golden carrying usage (migrated by
`tools/migrate_goldens_2026_10_31.py`, which reads each from its recorded
body and imports no implementation) and by the `parse` vectors of
`mapping/usage.json` (rules 3 to 7 on hand-authored edge bodies).

---

## MAP-20 — A stream's final copy completes its fragments, and never contradicts them

**Written 2026-11-05** after a user's coding agent found every SDK
assembling parallel tool calls on the Codex backend with input `{}`
(`changes/2026-11-05-stream-final-copy.md`; maintainer, in session: "ok
perfect, go do it completely"); ratified 2026-11-05 ("i approve").

A provider streams a value in **fragments** (pieces in arrival order) and
may restate it whole in a **final copy**. Nothing guarantees the two
overlap: the Codex backend sent two parallel calls' arguments only in
their final copies and no fragment at all, while the same backend sent a
single call's arguments in five fragments and then the final copy.

1. **The final copy is the truth; fragments are its preview.** At an
   item's final copy the stream reader emits what the item's fragments did
   not deliver: the whole value when no fragment came, the rest when the
   fragments are its beginning, nothing when they are all of it. A
   streaming caller therefore sees every character once, and the stream's
   Response equals the complete call's (INV-051).
2. **Final copies, per dialect.**
   - **OpenAI Responses** (every door that speaks it: OpenAI, Azure,
     Codex, Meta, Moonshot): `response.output_item.done` is each item's
     final copy, and the only one read. It restates a `function_call`'s
     `arguments` (with its `call_id` and `name`, which the completion
     fragment carries), a `message`'s text (its `output_text` and
     `refusal` contents, in order: both stream as text into the item's
     slot), and a `reasoning` item's summary (its parts joined with a
     newline, as the complete path joins them). The per-run restatements
     — `function_call_arguments.done`, `output_text.done`,
     `refusal.done`, `content_part.done`, `reasoning_summary_text.done`,
     `reasoning_summary_part.done` — duplicate it and are not read for
     content; reading them too counted the arguments twice, which the
     realtime completion path did (three times over) until this rule.
     `response.completed` / `response.incomplete` restate the whole
     response; adapters read their finish reason and usage, and the
     harness reads their output to check INV-051 (PROTOCOL.md § Stream
     checks).
   - **Anthropic Messages, Chat Completions, Gemini**: no final copy. The
     fragments are the whole value (`content_block_stop` and a chat
     chunk's `finish_reason` restate nothing).
   - **OpenAI Realtime** (the live completion path and live sessions):
     `response.output_item.done` as on Responses; live sessions already
     emitted their tool call there and only there.
3. **Fragments that contradict their final copy are refused.** When the
   fragments delivered are not the beginning of the final copy, the
   stream raises `StreamAssemblyError` (ErrorCode `stream_assembly`) with
   `part_index` the item's slot: lm15 does not choose between two things
   the provider said. Arguments are compared as JSON when their text
   differs: the same value, its object members in the same order (INV-002),
   is not a contradiction and adds nothing. No live stream has
   contradicted itself; the rule exists so that one never assembles a
   value nobody sent. The reader finds it before assembly, so the error
   carries no `partial`; the fragments a streaming caller already received
   stay received.
4. **A reasoning summary's parts are joined with a newline on both paths.**
   The complete path joins `summary[*].text` with `\n`; the stream reader
   emits the newline before the first fragment of each later part
   (`summary_index`), and a part with no fragment is completed from the
   final copy, newline included. Before this rule a streamed summary of
   several parts ran together (`**First idea****Second idea**`) where the
   complete call gave `**First idea**\n**Second idea**`
   (`openai-codex.streaming_reasoning_summary`, 13 summary parts over 6
   reasoning items).
5. **State.** A dialect's per-event mapping keeps no state; a stream
   reader keeps what one stream needs (what each slot's fragments
   delivered) and nothing across streams. Every path that reads a stream
   goes through the reader: the sync and async streams, the realtime
   completion path, and the vet shim. (MAP-3's "adapters stay stateless"
   is the per-event mapping; the coalescer and the reader are the two
   per-stream stages.)

**Two neighbours fixed under the same evidence (2026-11-05):**

- **A Responses stream that ends with `response.incomplete`** (the output
  limit, a content filter) ends the turn: its end event's finish reason
  reads `status` and `incomplete_details` as the complete path does
  (`length` for `max_output_tokens`), with its usage. Four SDKs ignored
  it: a stream that then closed without `[DONE]` had no end event and
  raised `StreamAssemblyError` (MAP-3); one that sent `[DONE]` ended `stop`
  with no usage. Pinned by `meta.streaming_incomplete`.
- **A Gemini part's slot is its place in the stream, not in its chunk.**
  Every chunk numbers its parts from 0. The first part of a chunk
  continues the previous chunk's last part when both are text, or both
  thought text: that is how a long text arrives. Every other part opens
  the next slot, in arrival order. gemini-2.5-pro and
  gemini-3-flash-preview send each parallel call in a chunk of its own,
  and every call landed in slot 0, their arguments run together into one
  unreadable input. Pinned by `gemini.streaming_parallel_tool_calls_chunked`
  and the `rechunk` stream variant.

**Verified without a hand-written answer** (PROTOCOL.md § Stream checks):
the harness reads each OpenAI Responses stream's final copy of the whole
response with `parse_response` and requires the stream's Response to equal
it (`<case>~final-copy`), and replays legal re-shapings of every pinned
stream (`split`, `merge`, `rechunk`, `final-only`, `contradict`), which must
assemble to the case's own outcome, or, for `contradict`, raise
`stream_assembly`. `tools/check_stream_events.py` fails when a pinned stream
carries an event, delta, part or key `mapping/stream-events.json` has not
classified as read, duplicate (of what) or ignored (why).

**What this rule does not cover, stated:** a message item's annotations
(citations stream as whole `annotation.added` events and are not completed
from the final copy); `reasoning_text` content (the complete path reads
only the summary); a Responses message with several content parts (one
TextPart on the stream, one per part on the complete path); a streamed
refusal (text on the stream, a RefusalPart on the complete path; there is
no refusal delta); Gemini's `groundingMetadata` on the stream path (read
by the complete path only; `gap` in the table). Each is an INV-051
difference that predates this rule; none is pinned by a recorded stream.

## MAP-21 — An error body in FastAPI's shape carries its message in `detail`

**Written 2026-11-09** with the Tinker provider (`changes/2026-11-09-tinker-live.md`;
maintainer, in session: "support tinker fully and most excellently"); ratified 2026-11-10 ("yes i approve the rules").

A server built on FastAPI answers errors as `{"detail": "<text>"}`, with no
`error` envelope (Tinker on both its doors, for 401, 404, 400 and 422;
the Codex backend's `{"detail": …}` was already read, by that adapter
only). Every OpenAI-family and Anthropic-family dialect read the envelope
alone and raised an error whose message was empty: "invalid_request
(tinker, HTTP 400)", with the provider's explanation ("This model accepts
true or false") lost.

1. **When the body has no `error` member and its message would be empty**,
   the message is read from `detail`:
   - `detail` a non-empty string: that string, trimmed; when the body also
     has `errors`, a list of `{loc, msg}` (Tinker's validation errors),
     `": "` and the entries follow;
   - `detail` a list of `{loc, msg}` (FastAPI's default 422): the entries.
   An entry reads `<loc>: <msg>`; a list `loc` is joined with `" -> "`;
   entries are joined with `"; "`; an entry without a string `msg` is
   skipped. Example: `Validation Error: body -> messages -> 0 -> role:
   Input should be 'system', 'user', 'assistant' or 'tool'`.
2. **No provider code is invented.** Such an error has `provider_code`
   null; classification proceeds as for any other body: the status (MAP
   class table), MAP-15 (forms may name `code: null`, matching an error
   with no code), MAP-18.
3. **Pinned** by `errors/cases/tinker.json` and
   `errors/cases/tinker-anthropic.json`, whose `expected.message` is the
   detail as read.

## MAP-22 — `Config.stop` means one thing: the text ends before the sequence

**Written 2026-11-09** with the Tinker provider; ratified 2026-11-10 ("yes i approve the rules"), rule 4 included.

The dialects' own rule is that a reply stopped by a stop sequence does not
contain it (OpenAI, Anthropic), and lm15's client-side stop (MAP-13) cuts
before it. Tinker stops at the sequence on both doors and returns it at
the end of the text (stop `[" 7"]` → `"1 2 3 4 5 6 7"`, `finish_reason`
stop, Anthropic `stop_reason` end_turn — live 2026-11-09).

1. A compat preset says which: `stop_in_text` `"excluded"` (the default,
   the dialects' rule) or `"included"`, on `OpenAIChatCompat` (overridable
   per model) and `AnthropicCompat`.
2. **Under `"included"`, with `Config.stop` set**, the text is cut at the
   first stop sequence exactly as for a client-side stop: on the complete
   path in `parse_response`, on the stream path in the stream reader (text
   after the cut is dropped; every other event passes, because the server
   has already stopped). The stop sequences are still sent: the server
   stops there and no token past them is paid for. Nothing is recorded on
   `response.adaptations`: the reply is made to mean what `Config.stop`
   means, nothing the caller asked for is changed.
3. Pinned by `tinker.stop_sequence`, `tinker.streaming_stop_sequence` and
   the `tinker-anthropic` pair (goldens: `1 2 3 4 5 6`).
4. **The response door reads the text as returned** (stated and ratified
   2026-11-10). `response_from_openai_chat` (MAP-12 rule 9) is given a body and
   no request, so it has no `Config.stop` to cut with: under `"included"`
   its text ends with the sequence the server stopped at
   (`1 2 3 4 5 6 7`). This is the one place the door and `parse_response`
   differ on a recorded body; the reference suite requires that the same
   cut applied to the door's reading gives `parse_response`'s answer byte
   for byte. No SDK's door takes the stop sequences today. Open for the
   maintainer: an optional `stop` on the adapter's door, as
   `response_format` is (additive in Python and TypeScript; a new function
   or a breaking signature in Go and Rust, whose doors take positional
   arguments); not decided by the ratification.

## MAP-23 — A catalog entry that names its base model is a fine-tune

**Written 2026-11-09** with the Tinker provider; ratified 2026-11-10 ("yes i approve the rules").

Tinker's `GET /models` lists the account's sampler checkpoints, each with
a non-standard `base_model` (`"Qwen/Qwen3.5-4B"`). A model list entry
(Chat Completions or any dialect sharing its catalog reader) whose
`base_model` is a non-empty string different from its own id becomes
`ModelInfo.origin = {type: "fine-tune", base_model: <it>}`; the verbatim
entry stays in `origin.provider_data` as always. No other provider's
catalog carried the field on 2026-11-09 (every pinned models body was
searched). The entry is still ADVISORY metadata (`docs/model-hydration.md`):
it never changes what `build_request` produces by itself. A caller who
wants a fine-tune to follow its base model's per-model rules says so
(`RouterConfig(base_models=...)`, `harness/PROTOCOL.md` `base_models`).
Pinned by `tinker.models` (golden: three checkpoints and their bases).

## MAP-24 — A part with nothing for a wire writes nothing

**Written 2026-11-11** (`changes/2026-11-11-empty-parts.md`; lm15-contract
issue #3); decided in session ("Okay, so let's build it"), to ratify.
Measured that day: 18 wire shapes (and six more that only one wire has)
on 14 server and model pairs over the four dialects, then ten recorded
replies replayed through the reference into the same servers
(`receipts/2026-11-11-empty-parts/`, `research/empty-parts/`).

A conversation answered by an OpenAI Responses model and continued on
Claude failed on every later request with HTTP 400 `messages: text
content blocks must be non-empty`, and, the history being stored, on
every retry. lm15 reads hidden reasoning as a `ThinkingPart` with empty
text and its replay state (MAP-7 rules 9 and 11), reads a reply with no
parts as one empty `TextPart` (MAP-2), and reads a Chat Completions
assistant row with null content the same way (MAP-12). Each is a part
lm15 makes on purpose. MAP-7 rule 8 said what such a part becomes on its
own dialect and "as assistant text" elsewhere, without saying what the
text is when there is none; two builders wrote it as an empty text block.

1. **A part writes its state or its content; with neither, it writes
   nothing.** In a message of any role a part is written, in this order:
   (a) in the dialect's native form when it carries continuation state
   that dialect consumes (MAP-7 rule 8: a signed or redacted thinking
   block, a Gemini part with its `thoughtSignature`, a Responses
   reasoning item), whatever its text; (b) else as its content, by the
   rules that already say how (text as a text block, thinking as
   assistant text, MAP-10 for media); (c) and where (b) would be a text
   block with no characters, as nothing. **No wire is sent a text block
   with no characters**: not in a message, not as a system prompt, not
   inside a tool result that has another block. Stated as an
   equivalence, which is how the vectors check it: the wire request is
   exactly the one built from the same request without that part
   (`mapping/empty-parts.json`, `same_as`). So an empty part also leaves
   no trace: no newline where a wire joins text into one string, no
   array where a lone text part is a string, no `[developer]` prefix
   with nothing after it. Only text can have no characters: a tool call,
   a media part and a data part always have content (a data part is its
   value in compact JSON on every wire, in an assistant message too:
   `changes/2026-09-19-jev-state.md` D3), and continuation state with no
   value (a signature that is the empty string) is no state.
2. **State of another dialect is not state here** (MAP-7 rule 8,
   amended). Callers change model in the middle of a conversation, so a
   part carrying state for dialect A arriving at dialect B's builder is
   an expected input, never an error and never a reason to refuse.
3. **A message left with nothing to write is not written.** The messages
   around it keep their order; lm15 writes no filler turn and repairs no
   role sequence. Every server probed accepted two user messages in a
   row, two assistant messages in a row and a conversation that starts
   with an assistant message (14 of 14); the shapes a wire has for "a
   message with nothing in it" were refused by Gemini on Vertex, by
   DeepSeek and by Moonshot (an empty block list; an assistant row with
   null content and no call). The Messages reference says consecutive
   turns of one role are combined. A message index the caller gave
   (`CacheConfig.prefix_until_index`) still names the caller's message:
   a message left out before it does not move the mark. A request left
   with no message at all is sent as it is, and the provider's own
   refusal names the missing input (13 of the 14; with a system prompt
   and no message, seven answered).
4. **A tool result is always written.** An empty output is an answer
   (INV-014: one empty `TextPart`) and reaches every wire as the empty
   string under its call id, as before (accepted by all 14). Inside a
   result that has another block, an empty text part writes no block
   (rule 1; Moonshot's Messages door refuses one there).
5. **Nothing is recorded, and the history is not touched.** This is
   translation (MAP-13 rule 2), not an adaptation: no character the
   caller or a model wrote is withheld, and state only its issuer can
   read was never the other provider's to receive. There is no
   `Adaptation`, under any policy, and `plan()` lists none. The
   canonical message keeps the part (MAP-7 rules 9 and 11: never dropped
   on read), so the same history sent back to dialect A replays the
   state natively.
6. **Every recorded reply is also a history.** The harness's `mapping`
   direction puts each golden's message (what lm15 read from a real
   server) in a history and builds it for every dialect: the build must
   succeed and the body must hold no text block with no characters and
   no message with nothing in it (`mapping/history-replay.json`;
   `harness/PROTOCOL.md`). No answer is written by hand, so a reply shape
   nobody thought of is covered when its golden lands. A reply holding a
   part a wire has no slot for (MAP-10) is listed there with its pinned
   refusal.

Not decided here, stated so nobody reads them as covered:

- **Whitespace is content.** Text that is only spaces or line breaks is
  written. The Messages API refuses a message whose only text is
  whitespace ("text content blocks must contain non-whitespace text",
  Anthropic's own door only; the two other Messages servers and every
  other wire accepted it). Leaving such text out would withhold
  characters a model wrote, so it would be a recorded adaptation
  (MAP-13), not this rule.
- **State of the same dialect from another server.** MAP-7 rule 8 stands:
  it replays verbatim and the server judges. On 2026-11-11 the servers
  judged against it: Anthropic refused a signature issued by DeepSeek's
  Messages door and a redacted block issued by Meta's; the Codex door
  refused reasoning items issued by Azure and by Meta; Gemini 3.7 on
  Vertex refused a signature recorded on the Gemini API. A
  `ContinuationState` names its dialect, not its issuer, so the builder
  cannot tell them apart.
- **A turn in progress moved to another provider.** A history that ends
  in a tool result whose call another model made is refused by servers
  that require their own reasoning for the current turn (Gemini 3.x: a
  `thoughtSignature` on the call, for which Google documents the
  placeholder `skip_thought_signature_validator`; DeepSeek's Messages
  door: the turn's thinking). Claude and the others answered.
- **What a citation in a history should be.** Pinned here: a history
  holding citations builds on every wire (the history replay), and a
  citation that quotes nothing writes nothing anywhere. Left as the
  reference has it: the Responses and Chat builders write no citation at
  all, the Messages and generateContent builders write the text it
  quotes as assistant text. Whether a quote the model never spoke
  belongs in its turn is open.

**Why:** lm15's first promise is that changing the model string keeps the
program working (MAP-13). A part lm15 reads on purpose and cannot write
breaks it in the worst way: the refusal comes from history, so every retry
repeats it. The parts in question carry nothing the next model can use,
so writing nothing loses nothing; a placeholder would be lm15 writing
model input nobody wrote (MAP-7 rule 11), and a refusal would leave the
conversation as stuck as the server's 400 did. Before this rule no case
sent one dialect's reply to another: the six SDKs passed 2,266 checks
while five of them wrote hidden thinking as an empty block, and
replaying the recorded replies found 87 failing builds in the reference.

Pinned by `mapping/empty-parts.json` (17 vectors, 72 checks), the history
replay (every golden in four dialects), and the live cases
`anthropic.foreign_reasoning_history`, `anthropic.empty_message_history`,
`anthropic.empty_text_history`, `anthropic.omitted_thinking_replay`,
`vertex.foreign_reasoning_history`, `vertex.empty_message_history`,
`deepseek.foreign_reasoning_history`, `deepseek.empty_message_history`,
`moonshotai.empty_text_history` and
`moonshotai-responses.empty_text_history`.

## MAP-25 — OpenRouter Extractions (`openrouter-extractions`, `POST /api/alpha/extractions`)

**Drafted 2026-12-10** (`changes/2026-12-10-openrouter-extractions.md`, DRAFT pending maintainer ratification).

OpenRouter's typed-field extraction models speak a distinct JSON wire at `POST /api/alpha/extractions` (model catalog at `GET /api/v1/models?endpoints=/api/alpha/extractions`). Per `playbooks/provider.md` §4 it is its own provider and dialect (`openrouter-extractions`), sharing `OPENROUTER_API_KEY`.

1. **Single user message.** `Request.messages` must contain exactly one `user` message; `system`, multi-turn histories, `tools`, `tool_choice`, `response_format`, and `stream=true` are refused before sending.
2. **State and assets.**
   - `TextPart` and `DataPart` (rendered via `data_part_text`, compact canonical JSON, `spec/types.md`) build `state`. Multiple text/data chunks without an intervening asset join with `"\n"`; an inline asset placeholder is placed where the part appears.
   - Inline `ImagePart` (`image/png`, `image/jpeg`, `image/jpg`, `image/webp`) and `DocumentPart` (`application/pdf`) become entries in top-level `assets` (`{"type": "image"|"document", "format": "png"|"jpeg"|"webp"|"pdf", "data_base64": <raw base64>}`), normalizing `data:` URI prefixes and whitespace per INV-012. `ImagePart.detail` is ignored (no wire slot, matching TypeSafe).
   - Asset keys are deterministic `<lm15-asset-N>` (starting at 1). If any user text chunk already contains `<lm15-asset-N>`, `N` increments until unused so untrusted document text cannot collide with or inject asset placeholders.
   - When the user message contains only media assets and no text/data chunks, `state` is omitted (OpenRouter file-only mode, receipted by `openrouter-extractions.extractions_pdf`).
   - Remote URLs, `file_id`, unsupported MIME types, audio, video, and binary parts are refused with `feature = "messages[0].parts[<i>]"`.
3. **Request config and extensions.**
   - `config.extensions["fields"]` (non-empty object of field specs) is required; missing or empty refuses `config.extensions.fields`. Allowed extra extension keys are `reference_date`, `provider`, `session_id`, and `trace`; unknown keys refuse `config.extensions`.
   - `Config.user_id` maps to wire `"user"` (INV-049; `"user"` is not accepted as a duplicate extension key).
   - Sampling hints (`temperature`, `top_p`, `top_k`, `seed`, `stop`, `frequency_penalty`, `presence_penalty`) are adapted via MAP-13 `dropped` (canonical JSON `asked` values, never language reprs). `Config.probabilities="required"` refuses `config.probabilities` (MAP-14 / MAP-13 4(b)); `"if_available"` records `dropped`. Non-sampling/contractual knobs refuse with `config.<field>` naming their MAP-13 condition: `store` and `max_tokens` (4(d), privacy/cost; live-probed HTTP 400 `Unrecognized key: "max_tokens"` on 2026-12-10), `cache`/`logprobs`/`service_tier`/`tool_choice`/`response_format` (4(b), program depends on it), and `reasoning` (4(c), no sensible adaptation).
4. **Response and `provider_data`.**
   - Every requested field must appear in `answers` as an object with a `type` matching the requested field's `type` (or non-empty string if unspecified) and a required `"value"` key; missing/extra/mismatched fields raise `ProviderError`.
   - `Response.message` holds one assistant `DataPart(value={field: answer["value"]})`.
   - `truncated: true` maps to `finish_reason = "length"`; `false` or absent maps to `"stop"`; non-boolean `truncated` raises `ProviderError`.
   - `Response.provider_data` preserves the verbatim wire body under `"openrouter-extractions"` (MAP-19 rule 1 / `spec/vocabularies.md`). No cross-provider `"extractions"` envelope is minted until a multi-provider design pass (`playbooks/design-pass.md`) settles one.
5. **Errors.** `normalize_error` checks MAP-18 (`is_pinned_auth_failure`) and MAP-15 (`is_pinned_model_not_found`, including `code="400", prefix="Model ", suffix=" does not exist"`, receipted 2026-12-10), then delegates to `map_http_error` with AUTH-1 credential provenance (`_with_login_hint`).

---

History: MAP-1 and MAP-2 were implicit in the reference adapters; they were
ratified as written rules on 2026-06-10 after the adversarial golden review
flagged anthropic.container, openai.code_interpreter (MAP-1) and
gemini.max_output_tokens (MAP-2) — see
`lm15-contract/goldens/REVIEW-2026-06-10.md`. MAP-3 was written on 2026-06-10
after live vLLM/SGLang/ollama testing showed the multi-end merge losing usage.
MAP-5 was written on 2026-09-01 after a reasoning-off audit found four
adapters silently omitting the disable (see
`lm15-contract/changes/2026-09-01-reasoning-off.md`). MAP-6 was written on
2026-09-01/02 from the first design pass, MAP-7 and MAP-8 on 2026-09-02 from the second, third, and fourth (`lm15-contract/playbooks/design-pass.md`).
MAP-9 was first written on 2026-09-02 as a transcription of the
positional name guess that had lived in the accumulator since its first
version, then replaced the same day by the refusal rule after the
maintainer chose it over the guess
(`lm15-contract/changes/2026-09-02-stream-assembly-no-guess.md`).
On 2026-09-06 the ratification session added the MAP-3 `provider_data`
rule, MAP-7 rules 11–12 and the MAP-7.8 dialect sentence, and the
MAP-9.6 withheld-field list with INV-051
(`lm15-contract/changes/2026-09-06-decisions.md`,
`lm15-contract/changes/2026-09-06-ratification.md`).
MAP-10 was written on 2026-09-07 from the tool-result-content design pass
after the Rust port review probed a cell the corpus did not cover
(`lm15-contract/changes/2026-09-07-tool-result-content.md`).
MAP-11 was written on 2026-09-08 after the Rust port's surfaces probe found
both implementations interpolating ids raw into paths
(`lm15-contract/changes/2026-09-08-id-path-escaping.md`).
MAP-12 was drafted on 2026-09-08 when the DSPy integration needed
OpenAI-format messages read into a canonical Request and the alternative
was one silent converter per caller
(`lm15-contract/changes/2026-09-08-openai-chat-ingest.md`, pending).
MAP-13 was written on 2026-09-14 after the DSPy gauntlet and a
first-principles review reranked the two promises; it reversed roughly
twenty refusals into recorded adaptations
(`lm15-contract/changes/2026-09-14-adapt-visibly.md`).
MAP-15 was written on 2026-09-24 when the documentation showed Anthropic's
unknown model as a different class from OpenAI's; the Anthropic case in the
corpus had been a synthetic body, not the provider's own words
(`lm15-contract/changes/2026-09-24-model-not-found.md`).
MAP-16 was written on 2026-09-26 after lm15-go's first live smoke found a
tool schema with `additionalProperties` refused by Gemini in every SDK,
while the same schema as a response format was already routed to the JSON
Schema field (`lm15-contract/changes/2026-09-26-gemini-schema-fields.md`).
MAP-17 was written on 2026-10-02 after a user report that a tool with no
description made Anthropic refuse the request in Python and Julia; every SDK
sent `null` because every port had copied the reference
(`lm15-contract/changes/2026-10-02-tool-description-absent.md`).
MAP-18 was written on 2026-10-10 after a coding-agent benchmark found every
LM15 program that classified a bad Gemini key calling it an invalid
request, where the vendor SDKs and LiteLLM said authentication; the corpus
pinned a 403 that Gemini does not send for a bad key
(`lm15-contract/changes/2026-10-10-bad-key-and-misplaced-key.md`).
MAP-19 was written on 2026-10-31 after a cost check found the estimate
charging OpenAI's cached tokens twice, and the maintainer chose one meaning
per counter over the provider-verbatim rule of 2026-09-02
(`lm15-contract/changes/2026-10-31-usage-one-meaning.md`).
MAP-20 was written on 2026-11-05 after a user's coding agent found parallel
tool calls arriving with empty inputs on the Codex backend in every SDK;
the corpus had no stream with two calls, and no harness check compared a
stream with its own final copy
(`lm15-contract/changes/2026-11-05-stream-final-copy.md`).
MAP-21, MAP-22 and MAP-23 were written on 2026-11-09 with the Tinker
provider: its FastAPI error bodies lost their message in every dialect, it
returns the stop sequence it stopped at, and its catalog names each
checkpoint's base model (`lm15-contract/changes/2026-11-09-tinker-live.md`).
