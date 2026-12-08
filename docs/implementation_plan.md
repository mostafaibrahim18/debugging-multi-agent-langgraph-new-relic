# Inspection and implementation plan

Initial workspace: empty, no Git repository, no AGENTS.md in the workspace or its
parent chain. No project files were overwritten. Windows PowerShell, uv 0.13.10,
CPython 3.13.7 available through `py`; `python` was not on PATH. The global Python
environment contains many unrelated packages, so use an isolated `.venv`.
No OPENAI or NEW_RELIC credential environment variables were present.

Proposed compatibility baseline: LangChain 1.2.16, LangGraph 1.1.10,
langchain-openai 1.2.1 (versions already present in the global environment),
New Relic 14.3.0 (current documented agent release). Resolve and freeze all
transitive dependencies in requirements.txt, then verify imports and behavior.

Implementation order:
1. Resolve dependencies; inspect installed instrumentation and public APIs.
2. Download pinned NVIDIA TechQA-RAG-Eval revision, validate fields, select
   answerable and unanswerable examples, build a local in-memory vector index.
3. Implement a stateful supervisor that selects specialist tools at runtime;
   implement researcher, worker and writer; validate a normal offline request.
4. Add a nested worker graph with deterministic ambiguous-response retries and
   a hard recursion limit. Add answerable-only retrieval fault injection.
5. Add New Relic background transactions, named spans, provider LLM recording,
   explicit custom usage/tool/retrieval/request events and grounding feedback.
6. Freeze a 30-request manifest (20 normal including unanswerable controls,
   5 looping, 5 empty retrieval); replay both modes and compare paired results.
7. Test limits, fault fixes, accounting and replay invariants; execute the offline
   experiments and notebook; document exact commands and evidence limits.

Risks: LangChain native instrumentation changes across versions; built-in schema
must be checked in installed source and then in an account. Windows agent support
and native hooks require direct verification. A lexical vector retriever and
lexical grounding heuristic are intentionally lightweight, not semantic quality
benchmarks. Model behavior remains variable even at temperature zero. Offline
responses and token estimates are simulations, never live financial evidence.
Provider usage may be missing on OpenAI-compatible services; reject missing usage
rather than reporting zero. New Relic ingestion and alert firing cannot be
verified without credentials. Never run paid workload automatically.
