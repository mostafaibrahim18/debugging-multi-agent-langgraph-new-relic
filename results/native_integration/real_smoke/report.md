# First real application smoke: stopped after connection failure

Exactly one application request (req-21, fixed looping_tool_worker) was attempted.
Requested model: gpt-5.4-mini-2026-03-17. No model response or completed completion
was returned. Provider input/output tokens and actual estimated cost are unknown;
the zero totals in request_result.json are partial application counters, not
verified zero usage. No specialist ran, and per-agent token attribution could
not be established. No paid retry or additional application request was executed.

The first transport attempt failed with ConnectError, surfaced by OpenAI as
APIConnectionError. Credential-free TLS diagnostics sent zero HTTP requests:
certifi failed certificate validation (code 20), while the system trust store
completed TLS 1.3 with verification enabled. The isolated runner now prepares a
verified system-trust SSL context; this fix has not been used for a paid attempt.

A secondary summary error (missing response.usage.total_tokens on the native
error event) was fixed. summary.json was rebuilt offline from the raw captures.
The raw provider, event, span, request and collector files remain unchanged.

New Relic accepted the failed request's telemetry: 9 events and 6 spans,
both HTTP 202. Registration/settings/shutdown returned HTTP 200; no collector
errors were observed. The native events include one failed completion summary,
two completion-message events and one supervisor agent event; there are no tools.

Service: TechQA Integrated Main - Real GPT-5.4 Mini Smoke
Trace: 7e9c47a817d445cd85a9f7250bb788c8
Account: 8826605
Time: December 8, 2026, 14:31 UTC (16:31 Cairo).

The $0.25 estimated-cost guard was enforced before transmission. One attempt
reserved $0.03153; that reservation is not an actual charge. The maximum across
seven attempts is $0.22071, using uncached standard rates and a conservative
input-byte/framing estimate. No usage-based cost is reported without a response.

All pre-existing source, manifest, results and synthetic evidence hashes match.
No credentials were printed or saved. The runner refuses to reuse real_smoke/.
A separately approved attempt must use a fresh directory; do not remove or
replace this failure evidence. The full experiment remains unapproved.
