# Real 512-token-cap validation

Exactly one integrated main-application request ran on 2026-12-08 at 14:52:09–14:52:31 UTC (16:52 Cairo): req-21, fixed looping_tool_worker. It invoked the supervisor and all three specialists using gpt-5.4-mini-2026-03-17. Seven provider completions returned HTTP 200. No additional request or automatic retry ran.

The root .env was loaded before New Relic initialization. The shared output cap was 512 tokens, TLS certificate/hostname verification remained enabled using system trust, and SDK and transport retries were zero. The $0.25 total estimate guard reserved $0.231168 conservatively across the seven calls.

## Answer quality

The writer returned a complete paragraph describing the documented workaround, with the full citation [swg21996508.txt], followed by: "Mock external operation status: **unconfirmed / manual verification required**." The cited ID matches this request's source document scope. The writer used 138 output tokens and finished normally, rather than reaching the 512-token limit.

The unchanged grounding heuristic passed: lexically_supported, groundingFailure=false, lexicalSupport=0.6779661016949152 (threshold 0.65 plus valid document citation). This establishes the requested completion/citation and heuristic checks for this one answer; the lexical heuristic is not independent semantic verification. This response was shorter than the earlier 180-token response, so the result does not prove that increasing the cap alone caused the improved answer.

## Actual provider usage

| Agent | Completions | Input | Output | Estimated USD |
|---|---:|---:|---:|---:|
| supervisor | 3 | 1,904 | 39 | 0.00160350 |
| researcher | 1 | 184 | 37 | 0.00030450 |
| tool_worker | 2 | 435 | 79 | 0.00068175 |
| writer | 1 | 637 | 138 | 0.00109875 |
| Total | 7 | 3,160 | 293 | 0.00368850 |

Total tokens: 3,453; cached input tokens: zero. Estimate uses the recorded standard pricing of $0.75/million input and $4.50/million output, excluding taxes and New Relic fees. Raw provider usage and finish reasons are in provider_calls.json.

## New Relic evidence

- Service: TechQA Integrated Main - Real GPT-5.4 Mini Smoke
- Run: real-smoke-9a58d445-67f9-4329-9f2d-e821ba68f7a0
- Trace: ae2aba1f6ae71ae7343844437e45ba50
- Collector acknowledged 70 events and 41 spans with HTTP 202; registration/control requests returned HTTP 200. No collector diagnostics or application exceptions were recorded.
- Native counts: four LlmAgent, five LlmTool, seven LlmChatCompletionSummary and 18 LlmChatCompletionMessage events.
- Provider usage reconciles with per-agent custom usage and native summaries. Each specialist agent descends through its delegation tool from the supervisor; completion ancestry, request/run labels and trace correlation checks all passed.
- Collector acceptance is verified. Queryable account ingestion and the Agents Service Map visualization were not independently verified for this run.

All protected existing source/results hashes matched. Prior evidence and the request manifest were not overwritten. Full evidence is in summary.json, preflight.json, provider_calls.json, request_result.json, native_and_custom_events.json, spans.json and collector_submission.json.

No full experiment ran. Execution stopped after this single request. Further paid requests require user approval.
