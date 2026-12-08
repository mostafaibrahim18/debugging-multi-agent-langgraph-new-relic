# Integrated native instrumentation

Validated offline on December 8, 2026 with New Relic Python **14.3.0**,
LangChain 1.2.16, LangGraph 1.1.10 and CPython 3.13.7. The isolated prototype's
live map/waterfall was subsequently confirmed by the user. The integrated
application has not sent live telemetry; its current evidence is from the real
SDK hooks with synthetic HTTP and a developer-mode collector.

## Architecture and transaction scope

`src.monitoring.initialize` loads the root `.env` with `override=False` before
importing/initializing New Relic. The CLI also loads it before checking model
credentials. Existing process variables retain precedence. `.env` remains
ignored and `.env.example` contains only empty placeholders. No configuration
or dependency changes were needed for this integration.

`run_request` enters `Monitor.transaction` (`BackgroundTask`) before `Team.run`.
Inside that scope, `Team.build_agents` creates four named `create_agent` objects:
researcher, tool_worker, writer and supervisor. The supervisor is invoked in the
same transaction. Its StructuredTools invoke the corresponding specialist agent.
This is the factory/proxy path used by the prototype: no private New Relic
wrappers, manually assigned subcomponents or fabricated native events.

The small `AgentModel` public BaseChatModel adapter delegates to the existing
bounded `Model.call` and responsibility methods. It preserves the exact provider
prompts, model parameters, payloads, simulated responses and accounting rather
than adding a supervisor synthesis call or changing the experiment's token load.
The adapter itself records no telemetry and does not fabricate provider usage.
The supervisor's actual model response selects one available specialist. Only
completed specialists and prerequisite constraints restrict that choice; the
worker-first routing tests prove the sequence is not hardcoded.

```text
BackgroundTask
  supervisor [native agent, entire invocation stays open]
    researcher [native delegation tool]
      researcher [native agent]
        bounded model call + existing TechQA retrieval
    tool_worker [native delegation tool]
      tool_worker [native agent]
        bounded model call
        local_lookup [native tool] -> mock external API
        ... repeat while ambiguous, until guard or recursion exhaustion
    writer [native delegation tool]
      writer [native agent]
        bounded model call OR no-results abstention with no model call
```

The worker's direct-return local_lookup ends on confirmation or the fixed guard.
A tool middleware Command routes unresolved ambiguity back to its model node.
Each old one-node attempt becomes a model/tool pair; the unchanged attempt setting
10 maps to an actual 20-step LangGraph recursion limit. The mock responses,
per-tool limit, absolute safety cap and per-request model budgets are unchanged.
The prior exact-boundary exhaustion behavior is preserved, including if a stop
coincides exactly with the recursion budget. Default fixed mode stops after two
attempts well below that boundary. Both graphs run serially (`max_concurrency=1`).

## Signals and accounting

| Signal | Meaning |
|---|---|
| LlmAgent + APM-AI_AGENT subcomponent | Native invocation of a named create_agent graph |
| LlmTool + APM-AI_TOOL subcomponent | Specialist delegation or local_lookup invocation |
| LlmChatCompletionSummary / Message | Native provider SDK operations and message records |
| TutorialLlmUsage | One custom accounting event per Model.call; canonical experiment usage |
| TutorialActivity / Delegation / ToolCall | Application spans, logical routing and retrieval/mock attempts |
| FunctionTrace | Additional APM detail around application work and model calls |
| LlmFeedbackMessage | Grounding feedback through the documented New Relic API |

Creating four agents does not invoke all of them. Normal requests use three
agents; requests requiring a mock operation use all four. An unused tool worker
has no invocation event. A guarded writer still emits native agent activity but
has no completion and zero provider tokens. No idle model calls were added just
to populate a map.

The unchanged `WithLlmCustomAttributes` scope surrounds each provider invocation,
attaching `llm.agentName`, `llm.requestId`, `llm.runId`, request dimensions and
`llm.tutorialSpanId`. Provider usage_metadata supplies input, output and cached
input counts; missing usage still fails closed. The native completion fields
`response.usage.*` are reconciled with TutorialLlmUsage. Never add native and
custom streams: they describe the same calls. Token attribution uses the nearest
agent, not every ancestor (which would charge worker calls to the supervisor too).
No token callback or duplicate usage event was added for the adapter.

Native event `trace_id`, span `traceId` and custom `traceId` agree in the SDK
checks. Each completion span is a descendant of the correctly named native agent
and its existing application LLM span. Every specialist agent descends from its
own delegation tool and the supervisor. Every lookup descends from tool_worker.
LlmTool.agent_name identifies those owners. These relationships come from actual
SDK span parenting, not custom TutorialDelegation records.

**14.3.0 caveat:** LlmAgent.span_id points to the invocation's parent span because
the SDK captures it before entering the invocation span. Use marked spans and
parent links for ancestry, not an assumed direct agent-event-to-agent-span join.
Native completion span_id does point to its actual SDK completion span. Entity
GUID synthesis and map rendering remain backend behavior, not something proved
by event counts alone.

## Offline SDK evidence

[Faulty capture](../results/native_integration/native_faulty.json) and
[fixed capture](../results/native_integration/native_fixed.json) replay the same
existing looping request. The harness initializes before framework imports,
clears external tracing settings, supplies a dummy model key and MockTransport,
and blocks socket connect/connect_ex. It observes real emitted events and SDK
span serialization before reservoir sampling, forwarding SDK calls unchanged.
Factory observation verifies all four constructions occur in an active transaction.

| Signal | Faulty | Fixed |
|---|---:|---:|
| Native agent invocations / agent subcomponents | 4 | 4 |
| Native tool invocations | 13 | 5 |
| Delegation calls | 3 | 3 |
| local_lookup calls | 10 | 2 |
| Native completion summaries / custom usage events | 15 / 15 | 7 / 7 |
| Native completion messages | 42 | 18 |
| Feedback events | 1 | 1 |
| Native worker event error | GraphRecursionError | None |

Each synthetic HTTP response reports 100 input + 20 output tokens. Native and
custom totals agree: supervisor 360, researcher 120, writer 120; tool_worker
1,200 faulty versus 240 fixed. These are **fixture provider counts**, separate
from the 30-request offline character estimates and not real model spending.

Run with fresh output paths:

```powershell
.venv/Scripts/python.exe -m experiments.instrumentation_smoke --scenario looping_tool_worker --mode faulty --output results/check_native_faulty.json
.venv/Scripts/python.exe -m experiments.instrumentation_smoke --scenario looping_tool_worker --mode fixed --output results/check_native_fixed.json
.venv/Scripts/python.exe -m experiments.instrumentation_smoke --unanswerable --output results/check_native_guard.json
```

The old results/instrumentation_smoke.json and service_map_before/after.json
remain historical StateGraph evidence. They were not overwritten. Current
smoke defaults point into results/native_integration and refuse existing files.

## Content, limitations and live follow-up

newrelic.ini deliberately enables content recording for the tutorial. When
separately authorized for live execution, questions, documents and answers may
be sent to New Relic. Disabling native content recording does not redact custom
TutorialWorkerDecision.modelText or other custom application attributes.
The license key is never included in application telemetry.

The grounding check remains an application-supplied lexical/citation heuristic,
not a semantic correctness judgment. Native feedback records that result; New
Relic does not perform the evaluation. The two genuinely unanswerable controls
remain distinct from the five injected answerable misses.

Serial context scoping is verified; concurrent/async/streaming agent execution
is outside this integration. Native and custom events/spans may be sampled or
dropped after local observation. Live model routing/quality, billed usage, the
integrated application's account schema, ingestion and rendered hierarchy need
a separately authorized live smoke. The user-confirmed prototype UI result is
prior evidence, not a live test of the integrated controller/adapter.

References: [prototype](native_agent_prototype.md),
[New Relic agent monitoring](https://docs.newrelic.com/docs/ai-monitoring/explore-ai-data/view-ai-agents/),
[LangChain subagents](https://docs.langchain.com/oss/python/langchain/multi-agent/subagents),
[WithLlmCustomAttributes](https://docs.newrelic.com/docs/apm/agents/python-agent/python-agent-api/withllmcustomattributes-python-agent-api/).
