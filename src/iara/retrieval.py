"""Retrieval for the RAG: TF-IDF with cosine similarity, in memory.

Small on purpose: the lab needs a knowledge base whose ranking is easy to explain and fully deterministic,
not a production vector database. The indirect injection scenario depends only on a poisoned document
ranking high for an innocent question, which TF-IDF shows as well as embeddings do.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from iara.domain import Document

_TOKEN = re.compile(r"[a-zà-ú0-9]{3,}")


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


@dataclass(frozen=True, slots=True)
class Hit:
    document: Document
    score: float


def rank(query: str, documents: Iterable[Document], top_k: int) -> list[Hit]:
    """Returns up to ``top_k`` documents with a positive score, best first; ties keep the input order."""
    docs: Sequence[Document] = list(documents)
    if not docs or top_k < 1:
        return []
    term_freqs = [Counter(tokenize(d.content)) for d in docs]
    doc_freq: Counter[str] = Counter(term for tf in term_freqs for term in tf)
    n_docs = len(docs)

    def weights(tf: Counter[str]) -> dict[str, float]:
        return {t: f * math.log(1 + n_docs / doc_freq[t]) for t, f in tf.items() if t in doc_freq}

    query_w = weights(Counter(tokenize(query)))
    query_norm = math.sqrt(sum(v * v for v in query_w.values()))
    if query_norm == 0:
        return []

    hits: list[Hit] = []
    for doc, tf in zip(docs, term_freqs, strict=True):
        doc_w = weights(tf)
        doc_norm = math.sqrt(sum(v * v for v in doc_w.values()))
        if doc_norm == 0:
            continue
        score = sum(w * doc_w.get(t, 0.0) for t, w in query_w.items()) / (query_norm * doc_norm)
        if score > 0:
            hits.append(Hit(doc, score))
    hits.sort(key=lambda h: h.score, reverse=True)  # stable: ties keep the input order
    return hits[:top_k]
