# Dataset provenance

The included corpus.json is an unmodified-text subset of NVIDIA's
[TechQA-RAG-Eval](https://huggingface.co/datasets/nvidia/TechQA-RAG-Eval),
revision `0b5bbc84b7f07d6d09d063130e90b716d8d4a32a`, under Apache-2.0.
The source questions and documents originate from IBM technical support material.
See the accompanying LICENSE-APACHE-2.0.txt and the upstream dataset card.

experiments/prepare_data.py selects the first 23 answerable rows with contexts
and questions shorter than 2500 characters, plus the first two genuinely
unanswerable rows with empty contexts and short questions. The manifest records
every source row ID. Five answerable questions are repeated with an explicit
mock-operation request. Source text is not presented as a new dataset authored
by this project. Gold answer text is never sent to the application.

The repository stores 23 reference documents and a 30-request manifest. The raw
910-row train.json download is ignored by Git. The corpus byte checksum is
embedded in the manifest and checked before every run. prepare_data is
idempotent and refuses to replace a changed derived fixture. Text files use LF
newlines so the checksum is portable across checkouts.

Retrieval is deliberately scoped to each row's supplied document IDs. A local
SHA-256 feature-hashed, IDF-weighted bag-of-words embedding ranks that scope
using LangChain's InMemoryVectorStore. Empty scopes return no documents without
consulting answerability labels. This isolates the two application faults;
it is an oracle document-scope fixture, not a full-corpus retrieval benchmark.
No neural embedding API or downloaded model is required. Context sent to the
writer is limited to 2500 characters per document and two documents; truncation
can omit an answer and is a limitation of this inexpensive experiment.
