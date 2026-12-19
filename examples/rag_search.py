"""The BM25 vs hybrid search example from the guide.

    git clone https://github.com/Aditya13956/rag-doc-assistant
    pip install -r rag-doc-assistant/requirements.txt
    python examples/rag_search.py rag-doc-assistant
"""
import sys
import time

from evalstop import compare

sys.path[:0] = [sys.argv[1] + "/eval", sys.argv[1] + "/src"]
from rag.embedders import make_embedder  # noqa: E402
from rag.retrievers import BM25Retriever, DenseRetriever, HybridRetriever  # noqa: E402
from squad import load  # noqa: E402

passages, questions = load(None, answerable_only=True)
texts = [f"{p['title'].replace('_', ' ')}. {p['text']}" for p in passages]
bm25 = BM25Retriever(texts)
hybrid = HybridRetriever([bm25, DenseRetriever(texts, make_embedder("lsa"))])


def found(retriever):
    return lambda q: q["pid"] in [i for i, _ in retriever.search(q["q"], 5)]


start = time.time()
result = compare(questions, found(hybrid), found(bm25), margin=0.05)
print(result.verdict, f"after {result.used} of {len(questions)} questions, {time.time() - start:.0f} s")
start = time.time()
gap = sum(found(bm25)(q) - found(hybrid)(q) for q in questions) / len(questions)
print(f"Everything: BM25 ahead by {100 * gap:.2f} points, {time.time() - start:.0f} s")
