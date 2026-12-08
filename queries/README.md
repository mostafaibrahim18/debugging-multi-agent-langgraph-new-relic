# Tutorial NRQL

Replace `REPLACE_RUN_ID` with a live run's metadata.json runId and
`REPLACE_TRACE_ID` with a request's actual New Relic traceId. Run each line of
discover_schema.nrql separately. The read-only `python -m experiments.verify_newrelic`
helper saves live keysets when a user key and account ID are configured.

| File | Measurement |
|---|---|
| tokens_per_agent | Sum of provider-reported input + output tokens by named agent |
| tokens_per_trace | Same canonical usage, grouped by request trace |
| tool_calls | Calls of retrieve and mock_external_api; specialist delegations are separate |
| most_expensive_requests | Request token totals, descending by aggregate by default |
| retrieval_failures | Zero documents, separated by answerability and injection status |
| grounding_failures | Application heuristic failures; not New Relic correctness judgments |
| latency_and_failures | Mean/p95 wall time, recursion failures and incomplete accounting |
| builtin_tokens | Native OpenAI completion summary usage for one trace |
| builtin_feedback | Documented feedback API events for the same trace |
| builtin_tokens_per_agent | Native provider usage grouped by application-added llm.agentName; uses per-call WithLlmCustomAttributes |
| trace_spans | Actual span IDs, ancestry and SDK subcomponent metadata for one trace |
| native_agents | Native agent invocation counts and tool ownership for one trace |
| delegations | Logical supervisor selections from custom TutorialDelegation events |

All `Tutorial*` events and camelCase attributes are CUSTOM application telemetry,
defined in src/monitoring.py, src/models.py, src/graph.py and src/experiment.py.
They are checked by offline tests against actual emitted event dictionaries.
Built-in `Llm*` names and snake_case/dotted fields were checked against the
installed New Relic 14.3.0 source. They still require account keyset verification.
Do not sum native and custom token events together: that double-counts usage.
Named `create_agent` invocations now produce native LlmAgent events and marked
agent spans. Idle specialists emit no invocation. FunctionTrace spans and
TutorialActivity remain additional custom application detail.

Every custom event carries runId, requestId, scenario, mode, backend,
answerable and localTraceId. traceId is added only when a real New Relic
transaction supplies it. Offline runs send nothing to New Relic.
Native summaries link with `trace_id`; custom events use `traceId` explicitly.
Spans and custom events can be sampled or dropped; reconcile event counts and
totals with local results.json before using account charts as evidence.

`llm.agentName`, `llm.requestId`, `llm.runId` and `llm.tutorialSpanId` are custom
attributes attached to native events through WithLlmCustomAttributes. They are
not native agent identities. Native `request_id` is the provider's request ID;
it is not the manifest's requestId. Completion `span_id` links to its SDK span in the same trace. In 14.3.0,
LlmAgent.span_id points to the invocation's parent, so do not use it as the agent
span GUID. Span parent links describe execution ancestry. llm.tutorialSpanId
points directly to the enclosing TechQA/llm span for investigation.

`native_agents.nrql` lists invoked agent names and native tool ownership.
`trace_spans.nrql` inspects marked span ancestry. The SDK now marks agent
invocations as APM-AI_AGENT and delegation/lookup tools as APM-AI_TOOL.
Native LlmTool count is delegations plus lookup attempts; TutorialToolCall count
is retrieval plus mock API attempts. They measure different operations.
Neither a query nor LlmAgent alone proves a correctly rendered Service Map.
The user confirmed the prior isolated prototype's map; account queries and UI
verification for the integrated application await a separately authorized live run.
Canonical TutorialLlmUsage and native completion usage are independent views of
the same calls: reconcile them, never sum them together.

## Static high-token alert

Use high_tokens_alert.nrql. One TutorialRequest is emitted after each request,
so `max(totalTokens) FACET traceId` evaluates the whole request even when its
LLM calls cross aggregation windows. Do not use a windowed sum of per-call
events as a surrogate for whole-trace usage. The completion event means this
alert detects the bounded expensive request after completion, not mid-flight.

Configuration: static, critical ABOVE the integer threshold in comparison.json
under alert.threshold; derive it as ceil(1.2 * maximum normal workload tokens).
Use a complete live baseline with the same model, prompts, fixture and limits.
An offline threshold is explicitly marked SIMULATION_ONLY_DO_NOT_DEPLOY.
Set aggregation window 60 seconds, event timer 60 seconds, threshold duration
60 seconds, occurrence AT_LEAST_ONCE, no gap filling, no loss-of-signal alert,
and auto-close violation time limit 3600 seconds. Each trace is a short-lived
facet; use this only for the bounded tutorial workload, not unbounded production
cardinality. Add a fixed application/run filter if sharing the event type.
The alert query intentionally has no SINCE, TIMESERIES or LIMIT clauses.

The condition is prepared only: no alert policy was created or notification
sent. To validate, create the condition using a live baseline threshold, replay
the same faulty workload while it is active, wait for aggregation, confirm the
incident links to the high-token trace, and archive evidence. Then replay fixed
mode and inspect the same trace totals. Do not claim it fired without that test.

References: [custom events](https://docs.newrelic.com/docs/apm/agents/python-agent/python-agent-api/recordcustomevent-python-agent-api/),
[NRQL alert conditions](https://docs.newrelic.com/docs/alerts/create-alert/create-alert-condition/create-nrql-alert-conditions/),
[aggregation](https://docs.newrelic.com/docs/alerts/create-alert/fine-tune/choose-your-aggregation-method/),
[NerdGraph NRQL](https://docs.newrelic.com/docs/apis/nerdgraph/examples/nerdgraph-nrql-tutorial/).
