# Writer truncation investigation and offline validation

The real-smoke evidence in ../real_smoke_attempt_2/ shows the writer's provider response ended with finish_reason=length at exactly 180 completion tokens, with zero reasoning tokens. Its answer spends the allowance describing the error and workaround, including a quoted error and command, then ends at an opening citation bracket. It never supplies the complete document ID or final mock-operation status. This is the configured output cap, not a transport failure or an input limit.

The writer prompt already requires concise document-only answers, exact [document IDs], and the actual mock operation status. The grounding implementation requires lexical support >= 0.65 AND an exact citation to a retrieved document. This answer scored 0.8166666666666667 but had no complete valid citation, correctly yielding unsupported_heuristic. The heuristic is a lexical approximation, not proof of semantic entailment or completeness.

## Changes

- src/config.py: increase the shared max_output_tokens from 180 to 512. This provides bounded room for the existing concise answer, citation and operation status without changing prompts, routing or fault controls. All agents and both modes retain identical settings. This is additional headroom, not a guarantee that a future model response will finish or pass grounding.
- experiments/real_integration_smoke.py: derive the output reservation from Settings, so the guard matches the actual cap. Seven conservative reservations now total $0.231168, still below $0.25. Retry and TLS settings remain unchanged. No real smoke was executed.
- experiments/instrumentation_smoke.py: use the shared cap for its mocked provider; also correct a diagnosed pre-existing assertion that demanded local_lookup even in requests with no tool-worker invocation. It now requires the native local_lookup span count to equal the actual mock call count, including zero.
- tests/test_writer_grounding.py: replay the actual truncated answer in both modes with a fake client, preserve provider usage accounting, and verify that its high lexical score cannot bypass the citation requirement. A locally completed fixture passes; unknown citations, unsupported text with a citation, and missing evidence still fail. Verify that the shared cap reaches ChatOpenAI and the smoke guard.
- Update budget guard boundary tests and README cap documentation.

The writer prompt, grounding implementation, model ID, reasoning effort, temperature, two injected faults and their fixes remain unchanged. No saved answer was repaired, no citation was inserted into production output, and no continuation/retry call was added.

## Validation

Both standalone 30-request synthetic experiments ran with outbound socket connections blocked, live=False and no New Relic agent supplied. Their settings and prompt hashes match. Token counts are simulation estimates, not provider measurements.

| Metric | Faulty | Fixed |
|---|---:|---:|
| Requests | 30 | 30 |
| Request errors | 0 | 0 |
| Recursion failures | 5 | 0 |
| Empty retrievals | 7 | 2 |
| Grounding failures | 7 | 0 |
| Mock operation calls | 50 | 10 |

The two fixed empty retrievals are genuinely unanswerable requests and use the existing abstention path. Original saved-workload compatibility is also covered by the test suite. The first suite run had 46 passes and four failures, all caused by the unconditional local_lookup harness assertion described above; see pytest.txt. The final suite output is saved separately in pytest_final.txt.

The final full suite passed: **50 tests in 48.52 seconds**, including original workload compatibility, native instrumentation, new truncation/grounding regressions and budget checks.

All prior results and the request manifest match their pre-validation SHA-256 hashes (preserved_before.json and validation.json). New experiment outputs are in faulty/ and fixed/, with comparison.json. No previous results were overwritten. The standalone run metadata predates only the harness assertion correction; application settings and behavior were unchanged by that correction.

No paid LLM calls or live New Relic telemetry were made. Offline fixtures cannot establish real-model answer quality under the higher cap. Another real request requires user approval; the full live experiment has not been run.
