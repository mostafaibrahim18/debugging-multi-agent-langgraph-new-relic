"""Deterministic lexical embeddings in LangChain's in-memory vector store."""
import hashlib
import math
import re
from collections import Counter
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore


def words(text):
    return re.findall(r'[a-z0-9_]{2,}', text.lower())


class LexicalEmbeddings(Embeddings):
    def __init__(self, texts, dimensions=2048):
        self.dimensions = dimensions
        counts = Counter(w for text in texts for w in set(words(text)))
        self.idf = {w: math.log((len(texts)+1)/(n+1))+1 for w,n in counts.items()}

    def embed_query(self, text):
        vector = [0.0]*self.dimensions
        for word, count in Counter(words(text)).items():
            bucket = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], 'big') % self.dimensions
            vector[bucket] += (1+math.log(count))*self.idf.get(word, 1.0)
        return vector

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]


class Retriever:
    def __init__(self, corpus):
        self.documents = [Document(page_content=d['text'], metadata={'document_id': d['id']}) for d in corpus]
        self.store = InMemoryVectorStore(LexicalEmbeddings([d.page_content for d in self.documents]))
        self.store.add_documents(self.documents)

    def search(self, question, k=2, source_scope=None):
        # Scope is a frozen dataset fixture, not a predicted relevance judgment.
        predicate = None if source_scope is None else lambda d: d.metadata['document_id'] in source_scope
        return self.store.similarity_search(question, k=k, filter=predicate)


def grounding(answer, documents, abstained=False, completed=True):
    if not completed:
        return dict(groundingStatus='not_evaluated', groundingFailure=False, lexicalSupport=0.0)
    model_abstention = not documents and bool(re.match(
        r"(?i)^(?:I (?:cannot|can't|don't have|do not have)|There (?:is|are) (?:no|insufficient)|Insufficient (?:context|information))", answer.strip()))
    if abstained or model_abstention:
        return dict(groundingStatus='abstained', groundingFailure=False, lexicalSupport=0.0)
    if not documents:
        return dict(groundingStatus='unsupported_no_context', groundingFailure=True, lexicalSupport=0.0)
    cleaned = re.sub(r'\[[^\]]+\]', '', answer)
    tokens = set(words(cleaned))
    evidence = set(words(' '.join(d['text'] for d in documents)))
    score = len(tokens & evidence)/max(1, len(tokens))
    cited = any('['+d['id']+']' in answer for d in documents)
    supported = score >= .65 and cited
    return dict(groundingStatus='lexically_supported' if supported else 'unsupported_heuristic',
                groundingFailure=not supported, lexicalSupport=score)
