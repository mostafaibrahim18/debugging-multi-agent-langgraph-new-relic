"""Download a pinned public dataset and build the immutable tutorial fixture."""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REVISION = '0b5bbc84b7f07d6d09d063130e90b716d8d4a32a'
URL = f'https://huggingface.co/datasets/nvidia/TechQA-RAG-Eval/resolve/{REVISION}/train.json'


def prepare():
    raw = ROOT/'data/raw/train.json'
    raw.parent.mkdir(parents=True, exist_ok=True)
    if not raw.exists():
        with urllib.request.urlopen(URL, timeout=60) as response:
            raw.write_bytes(response.read())
    rows = json.loads(raw.read_text(encoding='utf-8'))
    answerable = [r for r in rows if not r['is_impossible'] and r['contexts']
                  and len(r['question']) < 2500][:23]
    unanswerable = [r for r in rows if r['is_impossible'] and not r['contexts']
                    and len(r['question']) < 2500][:2]
    if len(answerable) != 23 or len(unanswerable) != 2:
        raise ValueError('Dataset no longer matches fixture selection assumptions')
    requests, corpus = [], {}
    selected = [(r,'normal',False) for r in answerable[:18]+unanswerable]
    selected += [(r,'looping_tool_worker',True) for r in answerable[:5]]
    selected += [(r,'empty_retrieval',False) for r in answerable[18:23]]
    for i,(row,scenario,operation) in enumerate(selected, 1):
        scope = []
        for ctx in row['contexts']:
            doc_id = ctx['filename']
            if doc_id in corpus and corpus[doc_id] != ctx['text']:
                raise ValueError('Conflicting document text')
            corpus[doc_id] = ctx['text']
            scope.append(doc_id)
        question = row['question'].strip()
        if operation:
            question += '\nAlso perform a mock external operation to refresh the support ticket.'
        requests.append(dict(request_id=f'req-{i:02}', dataset_id=row['id'],
                             question=question, scenario=scenario,
                             answerable=not row['is_impossible'], source_scope=scope))
    docs = [{'id':k,'text':v} for k,v in sorted(corpus.items())]
    corpus_text = json.dumps(docs, indent=2, ensure_ascii=False)+'\n'
    corpus_path = ROOT/'data/corpus.json'
    manifest = dict(dataset='nvidia/TechQA-RAG-Eval', revision=REVISION,
                    license='Apache-2.0', retrieval_design='dataset_context_scoped_lexical_vectors',
                    corpus_sha256=hashlib.sha256(corpus_text.encode()).hexdigest(), requests=requests)
    manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False)+'\n'
    for path, text in [(corpus_path, corpus_text), (ROOT/'experiments/request_manifest.json',manifest_text)]:
        if path.exists() and path.read_text(encoding='utf-8') != text:
            raise ValueError(f'Refusing to overwrite changed fixture: {path}')
        path.write_bytes(text.encode('utf-8'))
    print(f'Prepared {len(requests)} requests and {len(docs)} documents at revision {REVISION}')


if __name__ == '__main__':
    prepare()
