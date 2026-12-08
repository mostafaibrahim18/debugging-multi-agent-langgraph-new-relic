# Debugging a multi-agent LangGraph app with New Relic AI Monitoring

Runnable tutorial foundation with a supervisor, researcher, tool worker and
writer; two deterministic faults; a pinned TechQA workload; offline tests;
and opt-in live model/New Relic execution. This repository is implementation
material, not the blog article.

**Evidence status:** the integrated application passes 31 offline tests, both
30-request modes and all 8 notebook code cells. The real New Relic 14.3.0 hooks
recognize four agents on requests that visit all specialists. The earlier isolated
prototype's live entity map/waterfall was confirmed by the user; this integration
has not sent live telemetry or made paid LLM calls. See
[validation](docs/validation.md) and [instrumentation](docs/instrumentation.md).

## Setup

Tested on Windows with **CPython 3.13.7**. From this directory in PowerShell:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m pytest -q
```

On Linux/macOS use Python 3.13 and `.venv/bin/python` in place of the executable
above. Those platforms have not been run here. requirements.txt freezes the
complete resolved environment, including notebook/test dependencies.

| Package | Tested version |
|---|---|
| langchain | 1.2.16 |
| langgraph | 1.1.10 |
| langchain-core | 1.9.2 |
| langchain-openai | 1.2.1 |
| openai | 2.54.0 |
| newrelic | 14.3.0 |
| numpy | 2.5.5 |
| pytest | 9.2.0 |

The repository includes the small dataset fixture. Rebuilding it downloads only
the pinned public train.json; it does not call an LLM:

```powershell
.venv\Scripts\python.exe -m experiments.prepare_data
```

The upstream dataset is Apache-2.0. Provenance, selection rules, document-scope
limitations and license are in [data/NOTICE.md](data/NOTICE.md). First-run setup
needs internet for packages; the included offline workload then needs no network.

## Run the experiment without paid calls

Use new output directories; existing experiment folders are never overwritten.

```powershell
.venv\Scripts\python.exe -m experiments.run_faulty --output results/my_faulty
.venv\Scripts\python.exe -m experiments.run_fixed --output results/my_fixed
.venv\Scripts\python.exe -m experiments.compare_results results/my_faulty results/my_fixed --output results/my_comparison.json
```

Each run writes metadata.json, results.json, results.csv, requests.jsonl and
events.jsonl. Metadata fingerprints the manifest, corpus, prompts, source,
dependency lock, model settings and endpoint. Comparison refuses incompatible,
incomplete or failed pairs. Per-request rows survive a later request failure;
unexpected errors stop the workload to avoid repeated failed paid calls.

Offline mode executes the real LangGraph and vector-store code with scripted
AIMessage responses. Its token proxy is ceil(character count / 4), including
the synthetic response representation. It is **not provider usage or a model
tokenizer**. Wall times measure local graph execution, not LLM/network latency.
Offline cost is stored only as simulatedCostIllustrationUsd; estimatedCostUsd
is null. UUIDs and timings vary on replay; routes, responses and proxy counts do
not. The tests replay the complete workload and check this property.

Integrated evidence: [comparison](results/native_integration/comparison.json),
[faulty run](results/native_integration/offline_faulty/results.json),
[fixed run](results/native_integration/offline_fixed/results.json), and
[native SDK smoke](results/native_integration/native_faulty.json).
Original `results/offline_*`, `results/comparison.json`, historical SDK captures
and `notebooks/tutorial.executed.ipynb` are preserved. A pre-integration rollback
snapshot (excluding `.env`) is in `backups/native_integration_before/`.

## Architecture and fault controls

```mermaid
flowchart LR
    Q[Question] --> S[Supervisor]
    S -->|runtime tool selection| R[Researcher]
    S -->|runtime tool selection| T[Tool worker]
    S -->|runtime tool selection| W[Writer]
    R --> V[In-memory document retrieval]
    V --> R
    R --> S
    T --> A[Mock external API]
    A -->|ambiguous response: bounded retry| T
    T --> S
    W --> O[Answer or abstention]
```

The supervisor follows the [specialists-as-tools pattern](https://docs.langchain.com/oss/python/langchain/multi-agent/subagents)
with four named LangChain `create_agent` graphs. `Team.run()` constructs and
invokes them inside the same request transaction. Each specialist is exposed
through a `StructuredTool` that invokes its native agent. The resulting hierarchy
is **supervisor agent ? delegation tool ? specialist agent**. The worker also
invokes its native `local_lookup` tool, which performs the existing mock API call.
`AgentModel` is a small public `BaseChatModel` adapter that calls the existing
bounded `Model.call`; it preserves the exact prompts, payloads and accounting
instead of adding another provider call. It creates no telemetry itself. Each live
supervisor turn binds the currently available specialist tools to ChatOpenAI,
receives a model-selected tool call, and retains completed specialist results
for its next decision. The graph does not prescribe a specialist sequence.
Completed specialists cannot be selected twice, and the writer is available
only after research and any explicitly requested mock operation. A test makes the model choose the worker before research
to verify runtime routing. The older separate langgraph-supervisor package is
not required. No fifth evaluator agent is introduced.

Researcher makes a search-query LLM call, retrieves local documents, and returns
context to the supervisor. Retrieval uses deterministic lexical embeddings and
the dataset's supplied document scope. It is a controlled failure experiment,
not a semantic retriever benchmark. Gold answers and scenario labels are never
sent to the supervisor/writer models.

Tool worker makes a real LLM call per attempt in live mode, then invokes a mock
operation. For five selected requests the mock returns an ambiguous status.
The faulty controller repeats regardless of the model's advice, making the loop
reproducible. Model-generated text and the controller decision are recorded
separately. The native worker graph hits its hard recursion limit after ten attempts,
records the failure, and returns an unconfirmed status. Each attempt now has a
model node and a tool node, so the unchanged `worker_recursion_limit=10` maps to
20 internal steps. A direct-return tool finishes when confirmed or guarded;
unresolved ambiguity routes back to the worker model via a LangGraph Command. Fixed mode sees the **same ambiguous
mock response** but stops at two attempts and requires manual verification.
An idempotency key is recorded; no real external operation occurs.

Writer uses the same prompt in both modes. Faulty mode allows generation from
general knowledge even when retrieval is empty. The five answerable
empty-retrieval cases are deliberately suppressed only in faulty mode. Fixed
mode restores retrieval and has a code-level no-results guard that bypasses
the writer LLM and returns an explicit abstention. The two genuinely
unanswerable controls also exercise that guard. Live models may independently
abstain despite the faulty prompt; inspect actual answers instead of assuming
every live zero-context answer is confident or incorrect.

The lightweight grounding check reports missing context, recognized abstention,
or lexical overlap plus document citation. It can produce false positives and
false negatives and does not establish correctness. Feedback is an application
evaluation attached to the trace, not an automatic New Relic judgment.

## Workload and limits

| Scenario | Requests |
|---|---:|
| Normal: 18 answerable + 2 genuinely unanswerable | 20 |
| Ambiguous mock operation | 5 |
| Answerable, injected empty retrieval | 5 |

The manifest fixes question text, source IDs, answerability and scenario labels.
Both modes use identical prompts, model, settings, corpus and request order.
Only the retrieval-injection switch, retry stop rule and no-results guard change.
Fixed mode is not expected to remove legitimate empty retrievals.

| Bound | Default |
|---|---:|
| Requests per run | 30 maximum |
| LLM calls per request | 24 maximum |
| Output/completion tokens per LLM call | 512 maximum (identical in faulty and fixed modes) |
| Input prompt characters per call | 14,000 maximum (plus fixed tool schema) |
| Supervisor graph steps | 16 maximum |
| Worker attempt budget / internal graph steps | 10 / 20 maximum |
| Absolute mock API calls per request | 12 maximum |
| Fixed ambiguous-operation attempts | 2 maximum |
| SDK retries | 0 |
| SDK call timeout | 45 seconds |

CLI flags: `--limit`, `--tool-safety-limit`, `--fixed-tool-limit`,
`--worker-recursion-limit`, `--max-llm-calls`, `--output`.
Use the same limits in paired runs. `--limit 1` runs only the first normal
request and is a smoke test, not a full before/after experiment. API timeout is
per call; it does not undo a billed request. Missing provider usage is marked
incomplete and stops the run; it is never treated as zero tokens.

## Explicit live execution

Copy .env.example to .env and set your own OpenAI API key. For AI Monitoring also
set NEW_RELIC_LICENSE_KEY and optionally NEW_RELIC_APP_NAME. Do not commit .env.
The default snapshot is `gpt-5.4-mini-2026-03-17`, temperature 0, reasoning effort
none, non-streaming Chat Completions. This avoids default reasoning consuming
the small output allowance. The [model documentation](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
lists the snapshot, tool calling and Chat Completions support. Temperature zero
does not guarantee identical live output.

These commands make paid calls and send telemetry only when explicitly run:

```powershell
.venv\Scripts\python.exe -m experiments.run_fixed --live --new-relic --limit 1 --output results/live_smoke
# After inspecting the smoke result, run the paired workload explicitly:
.venv\Scripts\python.exe -m experiments.run_faulty --live --new-relic --output results/live_faulty
.venv\Scripts\python.exe -m experiments.run_fixed --live --new-relic --output results/live_fixed
.venv\Scripts\python.exe -m experiments.compare_results results/live_faulty results/live_fixed --output results/live_comparison.json
```

Omit `--new-relic` to collect only local provider measurements. No paid model
calls were executed during development. Live routing/model availability and
provider behavior still require the explicit smoke check.

For another OpenAI-compatible service set OPENAI_BASE_URL, LLM_MODEL and, if
unsupported, set LLM_REASONING_EFFORT to an empty string. The endpoint must
support chat completions, tool calling and usage reporting. Provide a matching
verified pricing JSON with `--pricing` to the comparison script; do not use
OpenAI prices for another provider. The endpoint is fingerprinted, not printed
in run metadata. Rates are USD per million tokens, checked 2026-12-07:
input $0.75, cached input $0.075, output $4.50. Recheck published pricing before
the live run. Cost deducts cached input from ordinary input before applying
rates; it excludes taxes, regional uplifts and other provider charges.

## New Relic investigation

Initialization occurs before graph and model imports. Each request runs inside
a BackgroundTask. Both `create_agent` construction and invocation happen before
that transaction closes, as required by the installed SDK's factory hook.
The SDK emits `LlmAgent` and `APM-AI_AGENT` spans, and `LlmTool`/`APM-AI_TOOL`
for delegation and lookup calls. Named FunctionTrace spans retain application
activity detail; `Tutorial*` events remain custom telemetry. The process registers the application and calls shutdown_agent in finally
to allow telemetry flushing. Registration failure is explicit. Local output
is retained even if account sampling/ingestion loses events.

newrelic.ini enables content recording for this public-data tutorial. Prompts,
context and responses can be stored in New Relic. Read the exact privacy and
instrumentation boundaries in [docs/instrumentation.md](docs/instrumentation.md).

Run the local, no-network native-hook check separately:

```powershell
.venv\Scripts\python.exe -m experiments.instrumentation_smoke
```

For all four application agents, replay an existing looping scenario locally:

```powershell
.venv\Scripts\python.exe -m experiments.instrumentation_smoke --scenario looping_tool_worker --mode faulty --output results/service_map_check.json
```

The test blocks network connections. Native completions now include
application-supplied `llm.agentName`/request/run labels via the documented
WithLlmCustomAttributes API. Those labels support native-event NRQL; native agent identity comes from the
create_agent hook, not from the labels. The original custom usage queries remain valid, and
native/custom totals must never be added together. Saved baseline results remain historical artifacts. New runs are stored under
`results/native_integration/`; the updated notebook executes the integrated graph.
A normal request invokes only supervisor/researcher/writer; tool_worker is not
invented as an idle invocation. A no-results writer still has a native agent span
but makes no LLM call and consumes no provider tokens.

For account schema discovery, set NEW_RELIC_USER_KEY, NEW_RELIC_ACCOUNT_ID and
NEW_RELIC_REGION (US or EU), then run:

```powershell
.venv\Scripts\python.exe -m experiments.verify_newrelic --output results/live_schema.json
```

Use [queries/README.md](queries/README.md) to compare per-agent usage, inspect
expensive traces and repeated tools, separate injected misses from unanswerable
controls, and inspect grounding feedback. The high-token static alert query,
baseline threshold derivation and aggregation settings are there too. Native
and custom event names are explicitly separated. Keyset results and event
counts must be checked in the account before presenting them as tutorial evidence.
The alert has not been deployed or tested.

## Notebook and repository map

Open [notebooks/tutorial.ipynb](notebooks/tutorial.ipynb) in Jupyter or VS Code
with this virtual environment. Run All executes offline workloads in a temporary folder, plus one network-blocked
native SDK subprocess. It displays comparisons and documents live commands
without executing them. The validator saves the executed notebook separately
under `results/native_integration/` and refuses to overwrite an existing output;
use `--output` with a fresh path on subsequent runs. Validate it with:

```powershell
.venv\Scripts\python.exe -m experiments.validate_notebook
```

- src/: settings/prompts, models, retrieval/grounding, graph, monitoring, accounting.
- experiments/: pinned manifest, preparation, run/compare commands and verification helpers.
- data/: small corpus, dataset provenance and license.
- queries/: tutorial queries, keyset discovery and alert configuration.
- tests/: deterministic faults, guardrails, routing, accounting, replay and native-hook tests.
- results/: actual local offline outputs, clearly labeled as simulations.
- docs/: initial inspection/plan, instrumentation evidence and validation report.
