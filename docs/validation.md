# Native-agent integration validation ? December 8, 2026

**Complete offline validation passed:** 31 tests, two 30-request CLI runs,
real New Relic SDK hook checks, and all 8 notebook code cells. No paid LLM calls
or live New Relic telemetry were made during this integration.

## Implementation and changed files

- `src/graph.py`: four create_agent graphs constructed/invoked inside the request
  transaction; runtime specialist delegation; native local_lookup and the existing
  ambiguity controller. The custom supervisor and retry StateGraphs are replaced.
- `src/models.py`: AgentModel adapts the existing bounded Model.call contract to
  create_agent. Existing prompts, model configuration and usage accounting remain.
- `experiments/instrumentation_smoke.py`: active factory context, native agent/tool
  ancestry, trace/label/usage reconciliation, no-results guard coverage and safe
  new output defaults. Both socket connection APIs are blocked.
- `tests/test_native_instrumentation.py`: replaces obsolete zero-agent expectations
  with native identities/hierarchy checks and adds guarded-writer coverage.
- `tests/test_experiment.py`: adds six recursion/confirmation boundary cases.
- `experiments/validate_notebook.py`: saves the executed notebook separately and
  refuses overwrites; supports --output for repeat validation.
- `notebooks/tutorial.ipynb`: integrated architecture and an offline SDK check.
- README, instrumentation/validation/prototype/map-history documentation and query
  documentation: current architecture, evidence and limits. `native_agents.nrql`
  added; `trace_spans.nrql` accepts both serialized and account trace field forms.

The prototype directory, manifest, prompts/settings, dataset, comparison method,
pricing/dependency lock, .env loading, .env.example and .gitignore were not changed.
A 77-file rollback snapshot and original SHA-256 manifest are available under
`backups/native_integration_before/`; `.env` was deliberately excluded.

Final review verified **39 preserved files** byte-for-byte, including every
original result and every prototype source/evidence file. Both new runs match the
final source fingerprint. The [preservation report](../results/native_integration/preservation.json)
lists all files checked and all 14 changed existing files. One query file was
added; no new application module was needed.

## Test results

`python -m pytest -q -p no:cacheprovider`: **31 passed**. All original test cases
remain, with native tests updated for the authorized architecture change.
Coverage includes runtime worker-first supervisor routing, required-operation
prerequisites, all specialist responsibilities, both faults/fixes, missing usage,
cached tokens, absolute safety/model budgets, deterministic replay, incompatible
comparison rejection, environment precedence and no-credential output.

The saved-workload compatibility test passes for **all 60 rows**, comparing every
field except latency and generated local/real trace IDs against the preserved
original faulty/fixed artifacts. Answers, routes, total/per-agent token proxies,
call counts, fault classifications and grounding results are identical.

The six new boundary cases preserve observed legacy behavior: stopping exactly
at a recursion boundary still reports exhaustion; stopping below it does not.
The default fixed worker stops after two ambiguous attempts versus ten and
GraphRecursionError in faulty mode. This remains ambiguity-driven looping, not a
new fixed-retry experiment. The new graph uses two steps per old attempt.

Native subprocess checks use installed New Relic 14.3.0 with developer mode,
MockTransport and blocked sockets. All four factory calls have an active
transaction. A request visiting every specialist yields four LlmAgent events and
four APM-AI_AGENT spans. Supervisor ? delegation tool ? specialist ancestry and
tool_worker ? local_lookup ancestry are asserted. Normal requests invoke three
agents, and a guarded writer has a native invocation without a billed completion.

The same looping request produces **13 native tool events faulty / 5 fixed**
(three delegations plus ten/two lookups), and **15/7 native completion summaries**.
Native/custom usage is one-to-one, trace IDs match, labels are scoped to model
calls, and the worker's native error event matches recursion failure. The raw
summaries and ancestry are in the new SDK captures; no native events are fabricated.

## New 30-request experiment results

Both CLI modes completed all 30 requests with no unexpected errors. The original
20 normal / 5 looping / 5 empty-retrieval manifest is unchanged.

| Metric | Faulty | Fixed |
|---|---:|---:|
| Simulated total tokens | 67,385 | 65,222 |
| Supervisor tokens | 29,695 | 32,686 |
| Researcher tokens | 7,038 | 7,038 |
| Tool-worker tokens | 9,933 | 1,900 |
| Writer tokens | 20,719 | 23,598 |
| Mock API calls | 50 | 10 |
| Retrieval + mock API calls | 80 | 40 |
| Recursion failures | 5 | 0 |
| Empty retrievals | 7 | 2 |
| Grounding failures | 7 | 0 |
| Unexpected errors | 0 | 0 |
| Mean local latency (ms) | 37.61 | 32.86 |
| p95 local latency (ms) | 68.50 | 48.43 |
| Actual estimated LLM cost | null | null |

These are **character-based simulation estimates** and local timings, not real
provider measurements. Latency varies and these runs shared a validation host;
this is not a throughput/latency benchmark. Pricing arithmetic illustrations are
$0.08524875/$0.08138775, never claimed as money spent. The unchanged simulated
alert threshold is 3,813 and remains SIMULATION_ONLY_DO_NOT_DEPLOY.

Five injected answerable misses plus two genuinely unanswerable controls explain
seven faulty empty retrievals. Fixed mode restores the five injected retrievals
and abstains on both controls; an independent natural-miss guard test also passes.
The grounding heuristic and its recorded outcomes are unchanged. Worker savings
are not inflated: restoring useful retrieval increases other agents' context.

New evidence (original results are preserved):

- [Comparison](../results/native_integration/comparison.json)
- [Faulty results](../results/native_integration/offline_faulty/results.json)
- [Fixed results](../results/native_integration/offline_fixed/results.json)
- [Faulty SDK capture](../results/native_integration/native_faulty.json)
- [Fixed SDK capture](../results/native_integration/native_fixed.json)
- [Executed notebook](../results/native_integration/tutorial.executed.ipynb)

## Reproduction

Use fresh paths when repeating these commands; run directories and SDK/notebook
outputs deliberately reject overwrites. The comparison command requires an
explicit new --output to avoid its historical default path.

```powershell
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider
.venv/Scripts/python.exe -m experiments.run_faulty --output results/recheck_faulty
.venv/Scripts/python.exe -m experiments.run_fixed --output results/recheck_fixed
.venv/Scripts/python.exe -m experiments.compare_results results/recheck_faulty results/recheck_fixed --output results/recheck_comparison.json
.venv/Scripts/python.exe -m experiments.instrumentation_smoke --scenario looping_tool_worker --mode faulty --output results/recheck_native_faulty.json
.venv/Scripts/python.exe -m experiments.instrumentation_smoke --scenario looping_tool_worker --mode fixed --output results/recheck_native_fixed.json
.venv/Scripts/python.exe -m experiments.validate_notebook --output results/recheck_notebook.ipynb
```

All **8 notebook code cells executed**, with no cell errors. They run the paired
offline workload and one synthetic SDK subprocess. Live commands are markdown
only. The original executed notebook remains byte-for-byte intact. The notebook
kernel emitted a local TCP-encryption warning; it did not prevent execution and
is not a collector ingestion error.

## Remaining limits and evidence provenance

The user confirmed the prior isolated prototype's live map/waterfall. This
integration's native agents, relationships and token labels are verified through
SDK output, but its actual New Relic UI, account sampling/ingestion and real model
behavior await separately authorized testing. No paid calls or live telemetry
were made here. Serial synchronous execution is tested, not parallel/async/streaming.
The public model adapter is an integration difference from the minimal prototype;
it preserves experimental semantics and is covered by real-SDK synthetic tests.

Historical reports and results are retained in the rollback snapshot and original
result locations. Never compare original and integrated runs as a new paired
experiment: their source fingerprints differ even though stable outputs match.
The comparison guard still rejects such mixed pairs. Native and custom usage
remain alternate views of the same calls and must never be summed together.
