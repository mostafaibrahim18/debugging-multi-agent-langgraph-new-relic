# Integration follow-up

The user subsequently confirmed the prototype's live entity map and waterfall,
including supervisor, researcher, tool_worker and writer. This is user-verified
UI evidence supplied with the integration request; the historical capture below
retains the narrower verification status recorded at that time.

The main application now uses the same native factory/transaction/tool nesting
mechanism, with a bounded model adapter to preserve the original experiment's
prompts and usage. See [current instrumentation](instrumentation.md) and
[integration validation](validation.md). No live telemetry was sent during the
integration. Every file in `prototypes/native_agents/` remains unchanged.

---

# Native agent prototype

**Live follow-up:** one synthetic transaction was submitted on December 8, 2026.
The collector acknowledged all 50 AI events and 25 spans. Queryable account
ingestion and the rendered Service Map remain unverified. See the live-test
section below; the original local-only findings are preserved here.

Tested December 8, 2026. **The isolated prototype produces four native agent
events and four native AI-agent span markers when all four `create_agent` calls
execute inside an active New Relic transaction.** Each specialist is recognized
as an agent as well as having a separate delegation tool. Local span ancestry
correctly represents delegation through those tools. Actual Agents Service Map
entities, grouping and rendered edges remain **unverified**.

## 1. What was tested

[Prototype runner](../prototypes/native_agents/run.py) uses the installed Python
agent 14.3.0, LangChain 1.2.16, langchain-core 1.9.2, LangGraph 1.1.10,
langchain-openai 1.2.1 and OpenAI 2.54.0 on CPython 3.13.7.

New Relic initializes before framework imports. Developer mode, distributed
tracing and AI telemetry are enabled; content recording is enabled for these
synthetic fixtures. Real ChatOpenAI/OpenAI code receives deterministic responses
from `httpx.MockTransport`. Socket `connect` and `connect_ex` are blocked for the
whole process, including agent startup and shutdown. Tracing environment settings
are cleared in the child process; no `.env` or real API credentials are loaded.
There are **zero paid calls and no collector delivery**.

Observers copy calls made by the installed hooks to
`Transaction.record_custom_event`, forwarding them unchanged, and copy the SDK's
serialized spans at `Application.record_transaction` before reservoir sampling.
The prototype does not construct native events, set subcomponent attributes, or
install its own agent proxy. These captures prove local SDK emission, not sampled
payload delivery or backend entity synthesis. JSON contains synthetic content,
full event attributes, full serialized spans, versions and computed ancestry.

Three fresh-process variants were executed:

| Capture | Construction | Explicit completion labels |
|---|---|---|
| [inside.json](../prototypes/native_agents/inside.json) | Inside request transaction | No |
| [outside.json](../prototypes/native_agents/outside.json) | Before request transaction | No |
| [labeled.json](../prototypes/native_agents/labeled.json) | Inside request transaction | Per-model-call `WithLlmCustomAttributes` |

The runner asserts event counts, tool ownership, completion trace linkage,
agent/tool nesting, usage attribution and label scope. A fresh existing-application
control is saved as [stategraph.json](../prototypes/native_agents/stategraph.json):
the unchanged `looping_tool_worker` request in fixed mode, exercising all workers.

## 2. Architecture

The [official LangChain subagents pattern](https://docs.langchain.com/oss/python/langchain/multi-agent/subagents)
exposes a specialist's invocation as a tool and returns its final message to the
supervisor. This prototype follows that pattern with named `create_agent`
instances. The supervisor calls researcher, tool_worker and writer sequentially,
then returns a final answer. Each specialist receives a fresh message list.
The tool worker also calls a local `local_lookup` tool. The mock responses drive
tool selection; this is an instrumentation test, not a model-reasoning evaluation.

```text
BackgroundTask
└─ supervisor [APM-AI_AGENT; four model calls]
   ├─ researcher [APM-AI_TOOL]
   │  └─ researcher [APM-AI_AGENT; one model call]
   ├─ tool_worker [APM-AI_TOOL]
   │  └─ tool_worker [APM-AI_AGENT; two model calls]
   │     └─ local_lookup [APM-AI_TOOL]
   └─ writer [APM-AI_TOOL]
      └─ writer [APM-AI_AGENT; one model call]
```

These are observed component relationships, not a screenshot of the live map.
Concurrency is capped at one. Async, streaming, parallel delegations, failures,
retries, cached-agent reuse across transactions and production load were not tested.

## 3. Native events observed

| Signal | Inside | Outside | Inside + labels | Existing StateGraph control |
|---|---:|---:|---:|---:|
| `LlmAgent` | 4 | 0 | 4 | 0 |
| `APM-AI_AGENT` span markers | 4 | 0 | 4 | 0 |
| `LlmTool` | 4 | 4 | 4 | 3 |
| `APM-AI_TOOL` span markers | 4 | 4 | 4 | 3 |
| `LlmChatCompletionSummary` | 8 | 8 | 8 | 7 |
| `LlmChatCompletionMessage` | 34 | 34 | 34 | 18 |

Each successful prototype invocation emits native agent events named supervisor,
researcher, tool_worker and writer, with `vendor=langchain`, `ingest_source=Python`,
invocation UUID `id`, `duration`, `span_id` and `trace_id`. There is no explicit
`parent_agent_id` in these events. A UUID identifies an invocation, not an entity.

The negative control is consequential: simply replacing StateGraph nodes with
startup-created `create_agent` objects does **not** activate agent recognition in
this version. The installed `wrap_create_agent` returns the unwrapped graph when
no active AI-enabled transaction exists. Construction inside the transaction
returns New Relic's `AgentObjectProxy`; its invocation creates the marked span
and native event. No manual proxy workaround was used.

## 4. Attributes, relationships and token attribution

Native agent spans have names such as
`Llm/agent/LangChain/invoke/researcher` and a `subcomponent` JSON string:
`{"type":"APM-AI_AGENT","name":"researcher"}`. Delegation tools carry
`APM-AI_TOOL` instead. Their names intentionally match the worker names, but
their types and span IDs differ. The specialists are therefore not merely tools.

All observed native events share one trace ID per run. Every completion's
`span_id` resolves to a serialized SDK span with the same `traceId`; following
`parentId` reaches the correct nearest agent. Each specialist agent is directly
parented by its delegation tool, whose parent is the supervisor agent. The
local lookup is directly parented by the tool-worker agent. `LlmTool.agent_name`
is `supervisor` for the three delegation tools and `tool_worker` for the lookup.

**Important event-linkage caveat:** in 14.3.0, `_construct_base_agent_event_dict`
captures linking metadata before the invocation span is entered. Observed
`LlmAgent.span_id` equals the agent span's **parentId**, not its own GUID. For a
specialist it points at the delegation tool; for the supervisor it points at the
transaction root. Use span subcomponents and ancestry to establish the agent
hierarchy; joining agent-event `span_id` to an agent span directly is incorrect.

The `relationships`, `events` and `spans` arrays in `inside.json` retain the actual
IDs for inspecting these joins. IDs change on each run. The runner explicitly
asserts the parent-span linkage for all four agent events.

| Nearest native agent | Model calls | Fixture tokens per call | Exclusive total |
|---|---:|---:|---:|
| supervisor | 4 | 15 | 60 |
| researcher | 1 | 25 | 25 |
| tool_worker | 2 | 35 | 70 |
| writer | 1 | 45 | 45 |

Totals sum to 200 synthetic tokens. Native summaries contain
`response.usage.prompt_tokens`, `response.usage.completion_tokens` and
`response.usage.total_tokens` from the mock provider response. These are fixture
values, not real usage or cost. Counting a completion against every ancestor
would double-count worker usage under the supervisor; the table uses the nearest
agent only.

Without explicit labels the summaries do not include `llm.agentName`.
`create_agent` provides ancestry but does not provide that direct query facet.
The labeled variant adds middleware around each individual model call using the
public `WithLlmCustomAttributes` API. All eight native summaries then carry the
correct `llm.agentName`, matching nearest-agent attribution, and tool/agent events
do not retain the label. These remain application-supplied attributes on native
events. The context is transaction-local in this SDK, so these serial results do
not establish correctness for concurrent model calls or nested label scopes.

## 5. Comparison with the existing implementation

The unchanged StateGraph control still emits native completions, three native
specialist tools, custom agent spans/events and correctly attributed token labels.
It emits zero native agent events or AI-agent subcomponents. Its supervisor
decision span closes before specialist dispatch, so worker spans are not nested
under a supervisor agent span; `TutorialDelegation` expresses the logical edges.

The prototype adds genuine native agent identification and nested delegation
ancestry. It also adds tool-wrapper nodes and a supervisor reasoning loop that
continues after each worker. The extra model call in this fixture (8 versus 7)
illustrates different control flow; it is not a performance or cost benchmark.
It does not reproduce the application's fault scenarios, retrieval behavior,
termination rules or experiment semantics. See the existing
[StateGraph validation](agents_service_map_validation.md) for those boundaries.

## 6. Adoption recommendation

**Worth a live map-validation trial; not yet worth replacing the main application
solely for a screenshot.** The local recognition objective succeeds, with the
construction-time constraint above. This is materially better agent evidence
than the StateGraph approach, but entails a different control flow, graph
construction/lifecycle considerations and additional tool entities. Explicit
token labels remain useful for NRQL.

No production code, dependencies, existing tests, experiment manifest or existing
results were changed. Baseline SHA-256 hashes are retained in
[preserved_hashes.json](../prototypes/native_agents/preserved_hashes.json).
All **22 existing tests passed** unchanged. All 35 baseline files matched their
pre-test hashes. The prototype's assertions passed in its isolated entry point
for all three variants. Any adoption should follow the live checks below and a
separate decision about preserving fault-experiment behavior.

## 7. Remaining live New Relic verification

The [official agent monitoring documentation](https://docs.newrelic.com/docs/ai-monitoring/explore-ai-data/view-ai-agents/)
describes agent/tool entities and directed delegation relationships, but does not
provide a complete backend synthesis contract. Four `LlmAgent` events alone do
not prove that four correctly connected agent nodes will appear. Local span
markers and ancestry provide stronger evidence, still short of UI verification.

A separate account-enabled trial must:

1. Retain mocked model transport and send only synthetic telemetry from a uniquely
   named test application; the current runner deliberately blocks ingestion.
2. Verify ingestion of agent, tool and completion events plus marked spans for
   the same trace, including effects of sampling and attribute limits.
3. Open the AI Responses trace, waterfall and Agents Service Map. Confirm four
   distinct agent entities and separate delegation-tool entities. Check whether
   the UI renders supervisor → tool → worker or collapses it into supervisor →
   worker, and whether both representations convey the intended delegation.
4. Verify entity identity across repeated traces, especially agent and tool names
   that match, and investigate the observed parent-span event linkage if UI
   attribution is wrong. Ensure workers are not merged into their wrapper tools.
5. Compare per-worker UI token totals with the exclusive fixture totals and with
   `sum(response.usage.total_tokens) FACET llm.agentName` on the labeled run.
   Confirm supervisor totals do not unexpectedly include workers twice.

Account ingestion, actual entity GUIDs, map hierarchy, UI token allocation and
navigation are **unverified**. No live account access was attempted.

## Reproduction and inspected sources

Run from the repository root in fresh processes:

```powershell
.venv/Scripts/python.exe -m prototypes.native_agents.run --output prototypes/native_agents/inside.json
.venv/Scripts/python.exe -m prototypes.native_agents.run --construction outside --output prototypes/native_agents/outside.json
.venv/Scripts/python.exe -m prototypes.native_agents.run --labels --output prototypes/native_agents/labeled.json
.venv/Scripts/python.exe -m experiments.instrumentation_smoke --scenario looping_tool_worker --mode fixed --output prototypes/native_agents/stategraph.json
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider
```

Inspected installed sources:

- `newrelic/hooks/mlmodel_langchain.py`: factory registration,
  `wrap_create_agent`, `AgentObjectProxy.invoke`, `_construct_base_agent_event_dict`,
  `_capture_tool_info` and tool event/span recording.
- `newrelic/hooks/mlmodel_langgraph.py`: executor context propagation and tool
  metadata; it does not turn arbitrary StateGraph nodes into native agents.
- `newrelic/hooks/mlmodel_openai.py`: completion event usage and custom attributes.
- `newrelic/api/llm_custom_attributes.py`: transaction-local label scope.

Official documentation checked on the test date: the LangChain subagents and New
Relic agent-monitoring pages linked above, plus
[Python 14.3.0 release notes](https://docs.newrelic.com/docs/release-notes/agent-release-notes/python-release-notes/python-agent-14-03-00/),
which document default AI telemetry and the LangChain StructuredTool fix. The
construction-time behavior and event-linkage caveat are installed-source and
runtime findings, not promises inferred from general framework support.

## First live test: December 8, 2026

The original documented command was:

```powershell
.venv/Scripts/python.exe -m prototypes.native_agents.run --labels --output prototypes/native_agents/labeled.json
```

That entry point deliberately disables external traffic and uses developer mode.
It cannot submit telemetry just because a license key exists. An isolated live
entry point was added, leaving the main application and experiment unchanged.
The **single live execution** used:

```powershell
.venv/Scripts/python.exe -m prototypes.native_agents.live --labels --output prototypes/native_agents/live_capture.json
```

The live wrapper calls `load_dotenv` on the root `.env` before importing and
initializing New Relic. It retains only the ingest license setting for New Relic,
uses a dedicated app name, disables developer mode and removes OpenAI credentials
from the child environment. ChatOpenAI still receives `synthetic-not-a-key` and
an `httpx.MockTransport`; all eight model responses are synthetic. Network DNS
resolution and collector destinations are restricted to New Relic hosts. No
30-request experiment, paid model calls or account-query API calls were made.
The wrapper refuses another run while its first submission evidence file exists.

### Recorded execution and collector evidence

- Application: **Native Agent Prototype - Synthetic Live**.
- Account returned by collector registration: **8826605**.
- Execution: **2026-12-08 09:05:46–09:05:57 UTC**, or **11:05:46–11:05:57 Cairo**.
- Trace ID: **`d40006af2eb6cdcba1182a0b01b25a1f`**.
- Application entity GUID: `ODgyNjYwNXxBUE18QVBQTElDQVRJT058NTcxMTYwNzg1`.
- Collector `preconnect`, `connect` and `agent_settings`: HTTP **200**.
- `custom_event_data`: HTTP **202**; acknowledged batch of **50 events**.
- `span_event_data`: HTTP **202**; acknowledged batch of **25 spans** sharing
  the trace ID above.
- Transaction analytics and metrics: HTTP **202**; shutdown: HTTP **200**.
- No failed HTTP responses, transport exceptions, prototype assertion failures,
  or warning/error diagnostics were observed.

The observer calls the installed SDK transport and session methods unchanged.
It retains only response status codes, hostnames, method names, batch counts and
safe registration metadata. Raw SDK log messages, request headers, request URLs,
response bodies and exception text are not printed or saved. Warning/error
diagnostics record only logger name and level. These checks do not establish
absence of backend processing errors after acceptance.

Evidence: [collector acknowledgements](../prototypes/native_agents/live_submission.json)
and [native events, spans and assertions](../prototypes/native_agents/live_capture.json).
All **32** baseline files under `src`, `experiments` and `results` matched their
[pre-run SHA-256 hashes](../prototypes/native_agents/live_preserved_hashes.json).

| Native event | Acknowledged count | Identity / ownership |
|---|---:|---|
| `LlmAgent` | 4 | supervisor, researcher, tool_worker, writer |
| `LlmTool` | 4 | researcher/tool_worker/writer owned by supervisor; local_lookup owned by tool_worker |
| `LlmChatCompletionSummary` | 8 | Four supervisor calls; one researcher; two tool_worker; one writer |
| `LlmChatCompletionMessage` | 34 | Synthetic prompt/response messages |

All 50 locally observed native events shared the recorded trace ID. Every
completion resolved to its SDK span and correct nearest agent. Native summaries'
`llm.agentName` matched that ancestry. Exclusive fixture token totals were
**supervisor 60, researcher 25, tool_worker 70, writer 45** (200 total). The same
native component nesting and agent-event parent-linkage caveat described above
were verified in this live execution before submission.

### Verification status and UI instructions

| Claim | Status |
|---|---|
| Real collector registration and telemetry submission | Confirmed by HTTP acknowledgements |
| Native events, trace correlation and worker labels in submitted data | Confirmed locally and in acknowledged batch counts |
| Events/spans queryable in the account | Unverified; no configured user API key |
| Four agent entities with expected Service Map edges | Unverified; browser inspection failed |
| UI per-worker token allocation | Unverified |

HTTP 202 means the collector accepted the batch; it is not proof of subsequent
NRDB availability or correct visualization. Browser extension access was
unavailable. Desktop browser inspection was stopped after an incorrect-window
capture, without reaching the New Relic application data.

To inspect the data without executing the prototype again:

1. Open [New Relic](https://one.newrelic.com/) and select account **8826605**.
2. In **All entities** or **APM & services**, search for
   **Native Agent Prototype - Synthetic Live** and open it. The process was
   short-lived, so it may no longer show as actively reporting.
3. Set a custom time range to **December 8, 2026, 09:00–09:15 UTC**
   (**11:00–11:15 Cairo**). Check the UI's displayed timezone.
4. Open **AI monitoring → AI responses** (or AI monitoring from the global
   navigation and filter by this application). Open the response trace matching
   `d40006af2eb6cdcba1182a0b01b25a1f`. The official documentation describes
   [response traces opening the waterfall and entity map](https://docs.newrelic.com/docs/ai-monitoring/explore-ai-data/view-ai-agents/).
5. Inspect the **waterfall** and **entity map / Agents Service Map**. Verify four
   distinct agent nodes, separate delegation-tool nodes, and supervisor →
   delegation tool → specialist ancestry (or an equivalent collapsed delegation
   edge). Verify local_lookup belongs to tool_worker. The rendered result has
   not been observed in this test.
6. Use **Query your data / NRQL** in the same account with the queries in
   [live_queries.nrql](../prototypes/native_agents/live_queries.nrql). They use an
   absolute UTC window, so they remain useful after the default time range moves.
   Start with event counts, then agent names, tool owners, tokens and spans.
   The supplied integration-error query is an account-side check, not a claim
   that no ingestion errors exist there.

### Credential exposure during UI verification

The script never printed or logged the license key. However, the computer-use
tool returned a screenshot of VS Code with `.env` open despite targeting Brave.
The key was visible in that tool-generated screenshot. UI inspection was stopped,
the value was not repeated, and the user was informed that it should be rotated.
No screenshot or credential was copied into the prototype evidence files.
