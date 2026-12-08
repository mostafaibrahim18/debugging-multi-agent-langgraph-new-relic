# Approved real smoke attempt 2

On 2026-12-08 at 14:38:33–14:38:55 UTC (16:38 Cairo), exactly one integrated main application request ran: req-21, fixed looping_tool_worker. All three specialists were invoked by the native supervisor. No additional request or retry was executed.

Command used (historical record; do not rerun without approval):

```powershell
.venv/Scripts/python.exe -c "from pathlib import Path; import experiments.real_integration_smoke as smoke; smoke.OUTPUT=Path('results/native_integration/real_smoke_attempt_2').resolve(); smoke.main()"
```

The root .env was loaded before New Relic initialization. OpenAI used system trust through ssl.create_default_context(), retaining certificate and hostname verification. SDK max_retries=0 and transport retries=0. The execution guard reserved at most $0.22071 across seven bounded completions, below the $0.25 limit. No credentials are included in evidence.

## Provider usage and cost

All seven provider requests returned HTTP 200 and reported model gpt-5.4-mini-2026-03-17. Provider-reported usage totals 3,160 input and 350 output tokens (3,510 total), with zero cached input tokens.

| Agent | Completions | Input | Output | Estimated USD |
|---|---:|---:|---:|---:|
| supervisor | 3 | 1,904 | 39 | 0.00160350 |
| researcher | 1 | 184 | 39 | 0.00031350 |
| tool_worker | 2 | 435 | 92 | 0.00074025 |
| writer | 1 | 637 | 180 | 0.00128775 |
| Total | 7 | 3,160 | 350 | 0.00394500 |

Estimate uses standard input $0.75/million and output $4.50/million; cached input is $0.075/million but none occurred. Source: https://developers.openai.com/api/docs/models/gpt-5.4-mini . This is a token-based estimate, excluding taxes and New Relic fees.

## Instrumentation

- Service: TechQA Integrated Main - Real GPT-5.4 Mini Smoke
- Run: real-smoke-c9ba7cd0-81c7-4e6c-a76c-b3b4c66c06c4
- Trace: 1b2fdc888c35ca5d5746026ede270b42
- Collector accepted 70 native/custom events and 41 spans with HTTP 202. Registration and control requests returned HTTP 200. No collector diagnostics or application exception was recorded.
- Native events include four LlmAgent, five LlmTool, seven LlmChatCompletionSummary and 18 LlmChatCompletionMessage events. Seven TutorialLlmUsage events reconcile with provider usage; do not double-count these with native summaries.
- Each specialist's native agent span descends from its delegation tool and the supervisor. Request/run labels, trace correlation, completion ancestry and per-agent attribution checks passed.
- Collector acceptance is verified. Queryable account ingestion and Agents Service Map visualization were not independently verified for this run.

## Application quality limitation

The writer reached the existing 180-output-token cap (finish_reason=length), leaving the answer truncated. The existing grounding heuristic reported unsupported_heuristic and groundingFailure=true. Thus execution and instrumentation succeeded, but this is not a successful answer-quality validation. No changes or additional paid calls were made in response.

All protected source and prior results hashes matched, including the failed real attempt and synthetic smoke evidence. No manifest, architecture, experiment logic or original results were changed. The 30-request experiment was not run. Further paid requests require user approval.

Evidence: summary.json, provider_calls.json, collector_submission.json, native_and_custom_events.json, spans.json, request_result.json and preflight.json in this directory.
