# Historical StateGraph validation (superseded for current application)

The report below describes the preserved pre-integration StateGraph, not the
current `create_agent` application. The integration now produces native agent
spans and supervisor ? delegation tool ? specialist ancestry. See
[instrumentation](instrumentation.md) and [validation](validation.md).
The user subsequently confirmed the isolated prototype's live map/waterfall;
the integrated application is verified offline only pending separate live authorization.

---

# Agents Service Map validation

**Verdict (2026-12-07): do not retain the proposed four-agent Agents Service Map
demonstration for this implementation.** With Python agent 14.3.0, these custom
StateGraph nodes are not recognized native agent entities. The real SDK emits
tool subcomponents for the three specialist wrappers, but no AI-agent
subcomponents or LlmAgent events. Use the APM trace waterfall and per-agent NRQL.
The account UI has not been tested, and a tool node must not be presented as an
agent node.

## Findings

### What the map requires, and what is not publicly specified

New Relic's [agent monitoring documentation](https://docs.newrelic.com/docs/ai-monitoring/explore-ai-data/view-ai-agents/)
describes AI agents and tools as entity-map nodes and delegation as directed
relationships. It refers to supported framework instrumentation. It does not
publish an exhaustive server-side entity-synthesis schema or say that arbitrary
custom events become agents. Consequently, a list of Llm* event names alone is
not a sufficient map integration contract.

The [Python release notes](https://docs.newrelic.com/docs/release-notes/agent-release-notes/python-release-notes/2/)
identify span `subcomponent` metadata as part of agentic entity mapping. In the
installed Python 14.3.0 implementation:

| SDK output | Identity / relationship information | Meaning |
|---|---|---|
| Native agent invocation span | `subcomponent` JSON string with `type: APM-AI_AGENT` and agent `name` | Recognized agent subcomponent, produced by the supported framework hook |
| Native local tool span | `subcomponent` with `type: APM-AI_TOOL` and tool `name` | Tool subcomponent, not an agent |
| Span tree | `guid`, `parentId`, `traceId`, within the monitored application | Execution ancestry; input to trace/entity relationship processing |
| LlmAgent | Invocation UUID `id`, `name`, `span_id`, `trace_id`, vendor, duration/error | Native invocation event; not a declaration of an entity GUID or explicit parent agent |
| LlmTool | Invocation `id`, `run_id`, tool `name`, optional `agent_name`, `span_id`, `trace_id` | Native tool invocation; agent_name depends on framework metadata |
| LlmChatCompletionSummary | `id`, `span_id`, `trace_id`, model and usage fields | LLM operation, not an agent registration |
| LlmFeedbackMessage | `trace_id`, rating/category/message | Feedback, not agent identity |

Agent names identify logical components; invocation UUIDs identify individual
calls. They are not interchangeable with a New Relic entity GUID. Actual entity
GUID generation, entity grouping and edge rendering occur in New Relic and
remain unverified here. We do not assert that LlmAgent or LlmTool alone is either
necessary or sufficient for every map ingestion path. The supported Python
framework path couples invocation events with specially marked spans and
trace context. Normal FunctionTrace spans lack that AI-agent marker.

The SDK contains no `parent_agent_id` in this LangChain LlmAgent event builder.
Invocation ancestry is in spans. Also, `_construct_base_agent_event_dict` is
called **before** the AgentObjectProxy invocation span is entered in this
version: do not assume every LlmAgent.span_id is the invocation span itself.
The completion-span linkage described below was directly verified separately.

### Exact framework coverage

Installed versions are New Relic 14.3.0, LangChain 1.2.16, langchain-core 1.9.2,
LangGraph 1.1.10, langchain-openai 1.2.1 and OpenAI 2.54.0 on Python 3.13.7.
The [compatibility table](https://docs.newrelic.com/docs/ai-monitoring/compatibility-requirements-ai-monitoring/)
lists LangGraph >=1.0.7 with LangChain >=1.2.4; this stack meets those floors.
The table's Python-agent >=9.8 statement is a general AI-monitoring minimum,
not proof that every newer framework feature existed in 9.8. We tested 14.3.0.
Distributed tracing is enabled and high-security mode is off in the local test.

`instrument_langchain_agents_factory` wraps `langchain.agents.factory.create_agent`.
Its `wrap_create_agent` returns AgentObjectProxy only when called inside an
active AI-enabled transaction. Proxy invocation methods emit LlmAgent and mark
their spans as APM-AI_AGENT. Our application never calls that factory.

The Python LangGraph hooks handle executor context propagation, ToolNode
metadata and stream completion callbacks. They do **not** wrap arbitrary
StateGraph.add_node/compile operations as native agents. Giving graph nodes
names or enabling AI monitoring again does not activate the factory proxy.
This is version/language-specific; Node.js instrumentation behavior must not
be assumed to apply to Python.

StructuredTool invokes BaseTool.run, whose native hook emits LlmTool and marks
the span APM-AI_TOOL. Therefore our researcher/tool_worker/writer wrappers have
**tool** metadata. The loop's mock API and retrieval calls are separately
instrumented custom activities, not additional native LlmTool invocations.
The supervisor has no native agent/tool wrapper.

### Existing application telemetry

| Existing signal | What it provides | Native agent map node? |
|---|---|---|
| FunctionTrace (`TechQA/agent/*`, `TechQA/llm/*`, `TechQA/tool/*`) | APM timing and nested execution spans | No AI-agent metadata |
| TutorialActivity | Named agent/activity, duration, outcome, request/trace correlation | No |
| TutorialDelegation | Explicit logical supervisor -> specialist selections | No |
| TutorialToolCall | Retrieval/mock call names, attempts and status | No |
| TutorialLlmUsage | Provider usage with application-assigned agentName | No |

These Tutorial* records are queryable custom events, as documented by the
[custom-event API](https://docs.newrelic.com/docs/apm/agents/python-agent/python-agent-api/recordcustomevent-python-agent-api/).
Queryable is not equivalent to entity-producing. The
[FunctionTrace API](https://docs.newrelic.com/docs/apm/agents/python-agent/python-agent-api/functiontrace-python-agent-api/)
provides transaction trace segments; its reference to UI nodes does not promise
AI-agent entity-map nodes.

There is a second hierarchy limitation: the supervisor decision span closes
before the graph dispatches a specialist. Specialist spans are not descendants
of that supervisor span. The tests confirm this. The waterfall shows execution
order and each agent's nested LLM calls; logical delegation is provided by
TutorialDelegation. Neither should be misrepresented as an automatically
discovered supervisor-to-specialist native agent hierarchy.

## Token attribution, independently of map support

Before this change, native summaries had usage and trace/span IDs but no usable
application agent label. Their `request_id` is the provider's HTTP request ID,
not the manifest's requestId. A trace contains several workers, so trace ID
alone cannot attribute calls. The original TutorialLlmUsage query is reliable
for grouping emitted events because it includes runId, requestId, traceId and
agentName explicitly. runId separates replays of identical request IDs.

Native summary `span_id` was verified to resolve to its actual SDK span in the
same trace, with ancestors `TechQA/llm/<agent>` and `TechQA/agent/<agent>`.
That permits waterfall investigation when spans survive sampling; it is not
a direct native event field suitable for a simple per-agent FACET.

We added the documented
[WithLlmCustomAttributes API](https://docs.newrelic.com/docs/apm/agents/python-agent/python-agent-api/withllmcustomattributes-python-agent-api/)
(available since Python agent 10.1.0). It attaches application labels to native
completion/message events: `llm.agentName`, `llm.requestId`, `llm.runId` and the
other request dimensions. `llm.tutorialSpanId` identifies the enclosing tutorial
LLM span, obtained with the public
[get_linking_metadata API](https://docs.newrelic.com/docs/apm/agents/python-agent/python-agent-api/getlinkingmetadata-python-agent-api/).
These fields are **custom attributes on native events**, not automatically
inferred agent identities or map registrations.

The context encloses one synchronous invoke. It ends before other activities;
tests confirm that native tool/feedback events do not inherit a stale label.
14.3.0 stores this context on the transaction, so this is appropriate for the
existing serial graph, not a general solution for concurrent/nested LLM calls.

Keep TutorialLlmUsage as the canonical experiment measurement. It also works
without native monitoring and supports local reconciliation. With the new labels,
`builtin_tokens_per_agent.nrql` is a supported alternate view of native usage;
the separate custom event is no longer the only way to group monitored
completions. **Never add the two streams together.**

Completeness is separate from attribution. Native Llm* and custom Tutorial*
events both go through the SDK custom-event reservoir in this implementation;
spans have their own sampling/limits. Agent limits, attribute filtering,
server-side configuration, dropped uploads and failed requests can leave holes.
See [Python agent configuration](https://docs.newrelic.com/docs/apm/agents/python-agent/configuration/python-agent-configuration/).
The configured 10,000-event/10,000-span capacities are not a delivery guarantee.
Local tests inspect event emission before the collector and SDK-serialized span
trees, not account ingestion. Reconcile per-run call counts and token sums with
local JSON, and check actual account keysets before publishing screenshots.

## Recommended implementation

**Option C: retain custom spans/events, with the supported native-event labeling
improvement above.** Option A cannot expose four native agents by changing
configuration alone: the required framework entry point is absent. Replacing
our controllers with create_agent would change the architecture and is outside
this task. Option B was not found as a documented public Python 14.3 API for
declaring custom AI agents and their entity-map relationships. The API index,
agent exports and relevant installed sources were inspected; this is not a
claim that no future or other-language API can support it.

We did not call internal AgentObjectProxy/_add_agent_attribute APIs, manually
write subcomponent metadata, or emit fake LlmAgent events. `wrap_mlmodel` targets
fitted machine-learning models, and feedback/custom-attribute APIs do not
register agent entities.

Changed application files: src/monitoring.py adds llm_attributes; src/models.py
scopes it around invoke. No graph, prompts, model settings, faults, limits,
retrieval, grounding, manifest or comparison behavior changed.

Other changes: experiments/instrumentation_smoke.py observes native span trees
and can replay existing scenarios/modes; tests/test_native_instrumentation.py
adds four parameterized cases while preserving the original test. New queries:
builtin_tokens_per_agent.nrql, trace_spans.nrql and delegations.nrql. Schema
discovery, query documentation, README and instrumentation/validation docs were
updated. The original token queries remain unchanged.

## Verification results

`python -m pytest -q`: **21 passed** (all original 17 retained).
Each SDK subprocess initializes before framework imports, uses developer mode
and httpx.MockTransport, clears tracing credentials internally, and blocks
socket connections. No paid calls, account writes or alert actions occurred.

For the same existing faulty looping request, both
[before](../results/service_map_before.json) and
[after](../results/service_map_after.json) contain:

- 15 LlmChatCompletionSummary and 42 LlmChatCompletionMessage emissions.
- 3 LlmTool and 1 LlmFeedbackMessage emissions.
- **0 LlmAgent and 0 APM-AI_AGENT spans**.
- APM-AI_TOOL spans named researcher, tool_worker and writer.
- 15 TutorialLlmUsage, 41 TutorialActivity, 3 TutorialDelegation,
  11 TutorialToolCall, 10 TutorialWorkerDecision, and one each of
  TutorialRetrieval, TutorialFailure, TutorialGrounding and TutorialRequest.

Synthetic HTTP usage is fixed at 120 tokens per call solely for hook tests.
After labeling, native and custom attribution both give supervisor 360,
researcher 120, tool_worker 1,200, writer 120. Before labeling, the native events
have no application agent/request/run labels. These fixture counts are **not**
the offline workload's character estimates or a live token/cost measurement.

| Capability | Local SDK verified | Live account verified |
|---|---|---|
| Native LLM completion events | Yes | Not tested |
| Native tool events | Yes | Not tested |
| Native agent events | No; zero observed | Not tested |
| Agent relationships (native agent hierarchy) | No | Not tested |
| Logical delegation (custom events) | Yes | Not tested |
| Per-agent token attribution | Yes; custom events and custom labels on native events | Not tested |
| Trace correlation / LLM span ancestry | Yes | Not tested |
| Agents Service Map visualization | Not tested | Not tested |

Reproduce without overwriting earlier evidence:

```powershell
.venv\Scripts\python.exe -m experiments.instrumentation_smoke --scenario looping_tool_worker --mode faulty --output results/service_map_check.json
.venv\Scripts\python.exe -m pytest -q
```

The before report was captured after adding the span observer but before adding
native-event labels. The old results/instrumentation_smoke.json remains intact.
Original offline outputs and notebook artifacts were preserved byte-for-byte;
[baseline hashes](service_map_baseline_hashes.json) record their initial state.
Source fingerprints in those historical outputs correctly refer to the earlier
implementation. Do not mix an old run with a new run in comparison; the existing
comparison guard still rejects differing code fingerprints.

## Article recommendation and pending account checks

Replace the original Agents Service Map screenshot with a per-agent NRQL table
and a trace waterfall showing repeated worker/LLM/tool spans. Describe the four
components as application agents with custom function spans. Use the native AI
Responses view for LLM operations after live verification. Describe native
per-agent totals as native usage **tagged by application attributes**; describe
Tutorial* queries as custom instrumentation.

The four agents cannot honestly be claimed as four native map nodes with this
preserved architecture and tested SDK. The three recognized tool subcomponents
may appear as tool entities in a live account, but even that UI outcome remains
pending and is not a substitute for the proposed hierarchy.

A later authorized account test must verify ingestion, run/trace keysets,
native-versus-custom usage reconciliation, actual span availability, AI Responses
navigation and any visible tool entities/relationships. A claim of four native
agent nodes would require a supported implementation change and a real UI test.
No such claim is justified by these local tests.

## Installed source references

These links target the inspected local 14.3.0 package; reinstall requirements.txt
if the virtual environment is absent. They describe SDK behavior, not a public
manual entity-creation API.

- [hooks/mlmodel_langchain.py](../.venv/Lib/site-packages/newrelic/hooks/mlmodel_langchain.py): `_construct_base_agent_event_dict`, AgentObjectProxy, wrap_create_agent, wrap_tool_sync_run, _capture_tool_info, _record_tool_success, instrument_langchain_agents_factory.
- [hooks/mlmodel_langgraph.py](../.venv/Lib/site-packages/newrelic/hooks/mlmodel_langgraph.py): ToolNode metadata, executor propagation, stream callbacks; no generic StateGraph-node agent wrapper.
- [hooks/mlmodel_openai.py](../.venv/Lib/site-packages/newrelic/hooks/mlmodel_openai.py): completion fields, provider token counts and _get_llm_attributes.
- [api/ml_model.py](../.venv/Lib/site-packages/newrelic/api/ml_model.py): feedback and token-callback APIs; wrap_mlmodel scope.
- [api/function_trace.py](../.venv/Lib/site-packages/newrelic/api/function_trace.py) and [api/background_task.py](../.venv/Lib/site-packages/newrelic/api/background_task.py): generic span and transaction behavior.
- [api/llm_custom_attributes.py](../.venv/Lib/site-packages/newrelic/api/llm_custom_attributes.py): prefixing and transaction-local scope.
- [core/transaction_node.py](../.venv/Lib/site-packages/newrelic/core/transaction_node.py) and [core/node_mixin.py](../.venv/Lib/site-packages/newrelic/core/node_mixin.py): actual span serialization, guid/parentId/traceId.
- [api/transaction.py](../.venv/Lib/site-packages/newrelic/api/transaction.py) and [core/custom_event.py](../.venv/Lib/site-packages/newrelic/core/custom_event.py): event filtering and reservoir path.
- [config.py](../.venv/Lib/site-packages/newrelic/config.py) and [agent.py](../.venv/Lib/site-packages/newrelic/agent.py): registered hooks and public API exports.
